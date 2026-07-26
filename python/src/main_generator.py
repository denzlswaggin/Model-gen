"""
The bridge from LabVIEW to FreeCAD.

LabVIEW's Python Node calls generate_model() in its own 32-bit Python
session, which has no FreeCAD. This module launches freecad_worker.py in
FreeCAD's bundled 64-bit interpreter as a separate process and hands the
result back.
"""

import subprocess
import os
import sys

# LabVIEW loads this module by file path, which does not guarantee its own
# directory is on sys.path - without this the 'import paths' below fails.
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import paths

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


# --------------------------------------------------------------------------
# Asynchronous generation: launch, poll, cancel.
#
# All three are STATELESS - they talk to the running job through files in the
# output dir (a one-line .progress the worker updates, a .pid for the kill), so
# they keep working even though LabVIEW opens and closes its Python session
# between calls and the launched process outlives any of them. No handle to
# hold, so nothing to lose. Poll every UI loop iteration for a live progress
# bar; Cancel kills the FreeCAD process tree a blocking subprocess.run couldn't.
# --------------------------------------------------------------------------

def _write_atomic(path, text):
    """Replace a file's contents in one step, so a concurrent poll never reads
    a half-written progress line."""
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as handle:
        handle.write(text)
    os.replace(tmp, path)


def start_generation(part_type, args, drawing=True):
    """Launch the worker WITHOUT blocking. Returns '' once launched, or an
    'ERROR: ' string. Then poll_generation(part_type) each UI iteration, and
    cancel_generation(part_type) to stop it."""
    if not os.path.isfile(FREECAD_PYTHON):
        return (f"ERROR: FreeCAD's Python was not found at {FREECAD_PYTHON}. "
                f"Set the MODELGEN_FREECAD_PYTHON environment variable to "
                f"its bin\\python.exe.")

    worker_script = os.path.join(_HERE, 'freecad_worker.py')
    cmd = [FREECAD_PYTHON, worker_script, str(part_type)] + list(args)
    env = dict(os.environ)
    env['MODELGEN_DRAWING'] = '1' if drawing else '0'

    # Stamp progress before launch so an instant poll never sees the stale
    # 'done' from a previous run of the same part.
    _write_atomic(paths.output(f"model_{part_type}.progress"),
                  'running\tStarting\t0.02')
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, env=env)
    except OSError as error:
        return f"ERROR: could not start {FREECAD_PYTHON}: {error}"
    with open(paths.output(f"model_{part_type}.pid"), 'w') as handle:
        handle.write(str(proc.pid))
    return ''


def poll_generation(part_type):
    """Status as 'state<TAB>detail<TAB>fraction'. state is one of
    running | done | error | cancelled | idle; on done, detail is the model
    path. Non-blocking - safe to call every UI loop iteration."""
    progress = paths.output(f"model_{part_type}.progress")
    if not os.path.isfile(progress):
        return 'idle\t\t0'
    try:
        with open(progress, encoding='utf-8') as handle:
            line = handle.read().strip()
    except OSError:
        return 'running\t\t0'      # caught mid-write; poll again next iteration
    return line or 'running\t\t0'


def cancel_generation(part_type):
    """Kill a running generation and its FreeCAD child tree. Returns
    'cancelled', or 'idle' if nothing was running."""
    pid_file = paths.output(f"model_{part_type}.pid")
    if not os.path.isfile(pid_file):
        return 'idle'
    try:
        with open(pid_file) as handle:
            pid = int(handle.read().strip())
    except (OSError, ValueError):
        return 'idle'
    try:
        if os.name == 'nt':
            # /T kills the FreeCAD child too; /F forces it.
            subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'],
                           capture_output=True)
        else:
            os.kill(pid, 15)
    except Exception:
        pass
    _write_atomic(paths.output(f"model_{part_type}.progress"),
                  'cancelled\tCancelled\t1.0')
    return 'cancelled'
