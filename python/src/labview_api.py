"""
Thin string API over parts_catalog.py, called straight from LabVIEW's Python
Node. Everything returns "spreadsheet" form - rows split by newline, columns by
TAB - so one 'Spreadsheet String To Array' node turns it into an array. No JSON,
no cluster typedefs.

LabVIEW-side quirks that matter:
  * Never a trailing newline - it would make 'Spreadsheet String To Array' emit
    an extra empty row and desync the guide array from the Measurements array.
  * Tabs/newlines stripped from every field, so a stray char can't shift columns.
  * An empty result is an empty string, i.e. a 0-element array.

Imports parts_catalog only - no FreeCAD - so it loads inside LabVIEW's own
Python 3.11 session with no external process.
"""

import os
import sys
import pathlib
import urllib.parse

# LabVIEW's Python Node loads a module by file path and does NOT guarantee its
# directory is on sys.path; without this 'import parts_catalog' below fails with
# ModuleNotFoundError even though the files sit side by side.
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import parts_catalog
import paths

ROW = '\n'
COL = '\t'


def _clean(value):
    """Strip the delimiters out of a field so columns can never shift."""
    return str(value).replace('\t', ' ').replace('\r', ' ').replace('\n', ' ')


def _table(rows):
    """Join rows of fields into a spreadsheet string with no trailing newline."""
    return ROW.join(COL.join(_clean(field) for field in row) for row in rows)


def _config():
    return parts_catalog.build_config()


# --------------------------------------------------------------------------
# UI population
# --------------------------------------------------------------------------

def list_categories():
    """Category names, one per line in display order (LabVIEW: 1D string array
    -> Category combo box Strings[])."""
    return ROW.join(_clean(c['name']) for c in _config()['categories'])


def list_parts(category):
    """Parts in one category as 'id<TAB>label' rows (col 0 = backend id, col 1 =
    display).

    Returns '' for an unknown category rather than raising, so a stale
    selection can't break the UI.
    """
    for entry in _config()['categories']:
        if entry['name'] == category:
            return _table((part['id'], part['label']) for part in entry['parts'])
    return ''


def get_part_ui(part_id):
    """One part's UI as 'guide<TAB>default' rows, one per parameter in backend
    order (col 0 = guide indicator, col 1 = prefilled Measurements; row count =
    Number of Rows on BOTH arrays). Replaces the per-part case structure."""
    spec = parts_catalog.get_part(part_id)
    rows = []
    for index, param in enumerate(spec['params']):
        rows.append((parts_catalog._guide_line(index, param), param['default']))
    return _table(rows)


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------

def validate(part_id, values):
    """
    Check the user's Measurements against the catalog BEFORE launching FreeCAD.
    'values' is the Measurements array as a newline-delimited string. Returns ''
    when valid, else a human-readable problem; LabVIEW just tests for empty.

    Runs the SAME resolve_args (incl. the derive hook) the worker runs, so the
    dialog can't disagree with the backend. coerce_args alone would miss every
    derive-hook error - exactly the ones the user can't see coming (a chain
    designation needing more teeth than asked, a bore too small for its keyway).
    """
    try:
        spec = parts_catalog.get_part(part_id)
    except ValueError as error:
        return str(error)

    raw = [line for line in values.replace('\r', '').split(ROW)] if values else []
    # Drop the single trailing blank from Array To Spreadsheet String
    if raw and raw[-1] == '':
        raw.pop()

    try:
        parts_catalog.resolve_args(spec, raw)
    except ValueError as error:
        return str(error)
    return ''


# --------------------------------------------------------------------------
# Misc
# --------------------------------------------------------------------------

def query(function, arg1='', arg2=''):
    """
    Single uniform entry point so LabVIEW needs exactly ONE Python Node: a
    Node's parameter count is fixed per instance, but these calls take 0/1/2
    args, so one 3-string-in/1-string-out signature serves the whole UI (pass
    the function name, ignore unused args).

        query("list_categories")                  -> categories, one per line
        query("list_parts", "Fasteners")          -> id<TAB>label rows
        query("get_part_ui", "hex_bolt")          -> guide<TAB>default rows
        query("validate", "hex_bolt", "M8\\n30")   -> "" when valid

    Unknown names raise, surfacing as a Python Node error - a wiring typo fails
    loudly instead of silently returning "".
    """
    routes = {
        'list_categories': lambda: list_categories(),
        'list_parts': lambda: list_parts(arg1),
        'get_part_ui': lambda: get_part_ui(arg1),
        'validate': lambda: validate(arg1, arg2),
        'drawing_paths': lambda: drawing_paths(arg1),
        'drawing_view': lambda: drawing_view(arg1),
        'part_count': lambda: str(part_count()),
        'catalog_version': lambda: str(catalog_version()),
    }
    if function not in routes:
        raise ValueError(
            f"Unknown query '{function}'. Valid: {', '.join(sorted(routes))}"
        )
    return routes[function]()


def drawing_paths(part_id):
    """
    This part's drawing files as 'svg<TAB>dxf'. Returns '' when drawings are off
    so LabVIEW can grey out its Open button.

    A separate call because the worker's stdout is reserved for the model path,
    so drawing paths can't ride along. Paths are where files WILL be written -
    generate the part first.

        query("drawing_paths", "spur_gear")
        -> C:\\...\\drawing_spur_gear.svg<TAB>C:\\...\\drawing_spur_gear.dxf
    """
    spec = parts_catalog.get_part(part_id)
    if not spec.get('drawing'):
        return ''
    base = paths.output(f"drawing_{part_id}")
    return _table([(base + '.svg', base + '.dxf')])


def drawing_view(part_id):
    """
    URL that shows this part's drawing INSIDE LabVIEW, in a front-panel .NET
    WebBrowser control (no external viewer). Returns '' when drawings are off so
    LabVIEW can grey out the preview pane. Wire straight into the control's
    Navigate method.

    Points at drawing_viewer.html (a fixed shell beside this module in src/) and
    carries the SVG's file:// URL in the FRAGMENT, not a query string: the
    control is IE, which drops a query off a file:// URL and then can't find the
    file. The control also needs one HKCU registry value set once before it
    renders SVG at all; see docs/LABVIEW_DRAWING_PREVIEW.md. SVG path is where it
    WILL be written - generate the part first; if missing the shell says so.

        query("drawing_view", "spur_gear")
        -> file:///C:/.../src/drawing_viewer.html#file%3A%2F%2F%2F...svg
    """
    spec = parts_catalog.get_part(part_id)
    if not spec.get('drawing'):
        return ''
    svg_uri = pathlib.Path(paths.output(f"drawing_{part_id}.svg")).as_uri()
    viewer_uri = pathlib.Path(os.path.join(_HERE, 'drawing_viewer.html')).as_uri()
    return viewer_uri + '#' + urllib.parse.quote(svg_uri, safe='')


def part_count():
    """Total number of parts - handy for a status bar or a smoke test."""
    return sum(len(c['parts']) for c in _config()['categories'])


def catalog_version():
    """Config schema version, so the UI can warn on a mismatch."""
    return int(parts_catalog.CONFIG_VERSION)


if __name__ == '__main__':
    # Prints exactly what LabVIEW will receive.
    print('--- list_categories() ---')
    print(list_categories())
    print('\n--- list_parts("Gears & Pulleys") ---')
    print(list_parts('Gears & Pulleys'))
    print('\n--- get_part_ui("hex_bolt") ---')
    print(get_part_ui('hex_bolt'))
    print('\n--- validate("hex_bolt", "M8\\n30") ---')
    print(repr(validate('hex_bolt', 'M8\n30')))
    print('--- validate("hex_bolt", "M3\\n30") ---')
    print(repr(validate('hex_bolt', 'M3\n30')))
    print('\n--- drawing_view("spur_gear") ---')
    print(drawing_view('spur_gear'))
