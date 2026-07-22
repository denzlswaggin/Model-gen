"""
The bridge from LabVIEW to FreeCAD.

LabVIEW's Python Node calls generate_model() in its own 32-bit Python
session, which has no FreeCAD. This module launches freecad_worker.py in
FreeCAD's bundled 64-bit interpreter as a separate process and hands the
result back.
"""

import subprocess
import os

# Where FreeCAD's own 64-bit interpreter lives. Checked in order:
# the MODELGEN_FREECAD_PYTHON environment variable first, so a different
# install needs no edit here, then the usual Windows install locations.
_CANDIDATE_PATHS = [
    r'C:\Program Files\FreeCAD 1.1\bin\python.exe',
    r'C:\Program Files\FreeCAD 1.0\bin\python.exe',
    r'C:\Program Files\FreeCAD 0.21\bin\python.exe',
    os.path.expandvars(r'%LOCALAPPDATA%\Programs\FreeCAD 1.1\bin\python.exe'),
]


def find_freecad_python():
    """
    The FreeCAD interpreter to run the worker in.

    Returns the first candidate that exists. Falls back to the newest
    expected location so the error message names a real path rather than
    an empty string.
    """
    override = os.environ.get('MODELGEN_FREECAD_PYTHON')
    if override:
        return override

    for candidate in _CANDIDATE_PATHS:
        if os.path.isfile(candidate):
            return candidate

    return _CANDIDATE_PATHS[0]


FREECAD_PYTHON = find_freecad_python()


def generate_model(part_type, args, drawing=True):
    """
    Called directly by LabVIEW through the Python Node.
    'args' is the list of strings from the Measurements array.

    'drawing' turns drawing generation (SVG + DXF) on. It is a third,
    OPTIONAL parameter, so an existing Python Node wired with two inputs
    keeps working unchanged and still gets its drawing. Wire a Boolean to
    it for control: a drawing costs 1 to 5 seconds extra.

    Ask for the drawing paths through labview_api.query("drawing_paths",
    part_id) - stdout is reserved for the path to the model.

    Returns the model path, or a string starting "ERROR: " that the UI can
    show as-is.
    """
    if not os.path.isfile(FREECAD_PYTHON):
        return (f"ERROR: FreeCAD's Python was not found at {FREECAD_PYTHON}. "
                f"Set the MODELGEN_FREECAD_PYTHON environment variable to "
                f"its bin\\python.exe.")

    # The script that does the actual modelling.
    worker_script = os.path.join(os.path.dirname(__file__), 'freecad_worker.py')

    # Build the command: freecad_python.exe freecad_worker.py part_type arg1 arg2...
    cmd = [FREECAD_PYTHON, worker_script, str(part_type)] + args

    # The switch travels in the environment rather than as another
    # argument: sys.argv[2:] is the Measurements array, and coerce_args
    # would silently ignore anything extra.
    env = dict(os.environ)
    env['MODELGEN_DRAWING'] = '1' if drawing else '0'

    try:
        # Run the separate 64-bit process.
        result = subprocess.run(cmd, capture_output=True, text=True, check=True,
                                env=env)
        # The output (the path to the file) goes back to LabVIEW.
        return result.stdout.strip()

    except subprocess.CalledProcessError as e:
        error_msg = e.stderr.strip() or e.stdout.strip()
        return f"ERROR: {error_msg}"
    except OSError as e:
        return f"ERROR: could not start {FREECAD_PYTHON}: {e}"
