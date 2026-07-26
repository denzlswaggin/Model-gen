"""
The bridge from LabVIEW to FreeCAD.

LabVIEW's Python Node calls generate_model() in its own 32-bit Python
session, which has no FreeCAD. This module launches freecad_worker.py in
FreeCAD's bundled 64-bit interpreter as a separate process and hands the
result back.
"""

import subprocess
import os

# FreeCAD's 64-bit interpreter. MODELGEN_FREECAD_PYTHON wins (a different
# install needs no edit here), then these usual Windows install locations.
_CANDIDATE_PATHS = [
    r'C:\Program Files\FreeCAD 1.1\bin\python.exe',
    r'C:\Program Files\FreeCAD 1.0\bin\python.exe',
    r'C:\Program Files\FreeCAD 0.21\bin\python.exe',
    os.path.expandvars(r'%LOCALAPPDATA%\Programs\FreeCAD 1.1\bin\python.exe'),
]


def find_freecad_python():
    """The FreeCAD interpreter to run the worker in.

    Returns the first existing candidate; falls back to the newest expected
    location so the error message names a real path, not an empty string.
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
    """Called by LabVIEW's Python Node; 'args' is the Measurements string list.

    'drawing' (SVG + DXF) is a third OPTIONAL parameter so a Node wired with
    two inputs keeps working and still gets its drawing; a drawing costs 1-5 s
    extra. Get drawing paths via labview_api.query("drawing_paths", part_id) -
    stdout is reserved for the model path.

    Returns the model path, or a string starting "ERROR: " to show as-is.
    """
    if not os.path.isfile(FREECAD_PYTHON):
        return (f"ERROR: FreeCAD's Python was not found at {FREECAD_PYTHON}. "
                f"Set the MODELGEN_FREECAD_PYTHON environment variable to "
                f"its bin\\python.exe.")

    worker_script = os.path.join(os.path.dirname(__file__), 'freecad_worker.py')
    cmd = [FREECAD_PYTHON, worker_script, str(part_type)] + args

    # Switch travels in the environment, not as an argument: sys.argv[2:] is the
    # Measurements array and coerce_args would silently ignore anything extra.
    env = dict(os.environ)
    env['MODELGEN_DRAWING'] = '1' if drawing else '0'

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True,
                                env=env)
        return result.stdout.strip()

    except subprocess.CalledProcessError as e:
        error_msg = e.stderr.strip() or e.stdout.strip()
        return f"ERROR: {error_msg}"
    except OSError as e:
        return f"ERROR: could not start {FREECAD_PYTHON}: {e}"
