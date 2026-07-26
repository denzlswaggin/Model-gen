"""
Thin string API over parts_catalog.py, designed to be called straight from
LabVIEW's Python Node.

Everything here returns a plain string in "spreadsheet" form - rows split by
newline, columns split by TAB - so LabVIEW can turn any of it into an array
with a single 'Spreadsheet String To Array' node. No JSON parsing, no cluster
typedefs.

Deliberate details that matter on the LabVIEW side:
  * Returns never have a trailing newline. A trailing newline would make
    'Spreadsheet String To Array' produce one extra empty row, which would
    then desynchronise the guide array from the Measurements array.
  * Tabs and newlines are stripped out of every field before joining, so a
    stray character in a label can never shift the columns.
  * An empty result is an empty string, which becomes a 0-element array.

This module imports parts_catalog only - no FreeCAD - so it loads inside
LabVIEW's own Python 3.11 session with no external process.
"""

import os
import sys
import pathlib
import urllib.parse

# LabVIEW's Python Node loads a module by file path, which does NOT guarantee
# that the file's own directory is on sys.path. Without this, 'import
# parts_catalog' below fails with ModuleNotFoundError even though the two
# files sit side by side.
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
    """
    One category name per line, in display order.

    LabVIEW: Spreadsheet String To Array -> 1D string array -> wire to the
    Category combo box's Strings[] property.

        Fasteners
        Shafts & Flanges
        Gears & Pulleys
        Enclosures
    """
    return ROW.join(_clean(c['name']) for c in _config()['categories'])


def list_parts(category):
    """
    Every part in one category, as 'id<TAB>label' rows.

    LabVIEW: Spreadsheet String To Array with a Tab delimiter -> 2D string
    array. Column 0 is the id you send to the backend, column 1 is what the
    user sees. Index Array on the column dimension to split them.

        hex_bolt<TAB>Hex Bolt
        socket_screw<TAB>Socket Head Cap Screw (DIN 912)

    Returns an empty string for an unknown category rather than raising, so a
    stale selection cannot break the UI.
    """
    for entry in _config()['categories']:
        if entry['name'] == category:
            return _table((part['id'], part['label']) for part in entry['parts'])
    return ''


def get_part_ui(part_id):
    """
    Everything the UI needs for one part, as 'guide<TAB>default' rows - one
    row per parameter, in the exact order the backend expects them.

        1. Thread size (M4|M5|M6|M8|M10)<TAB>M8
        2. Bolt length [mm]<TAB>30.0

    LabVIEW: Spreadsheet String To Array -> 2D string array.
      * column 0  -> Parameter guide indicator
      * column 1  -> Measurements control (prefilled, valid, correctly ordered)
      * row count -> Number of Rows on BOTH arrays

    That single call replaces the whole per-part case structure.
    """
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

    'values' is the Measurements array as a newline-delimited string
    (LabVIEW: Array To Spreadsheet String with an empty column delimiter).

    Returns an empty string when everything is valid, otherwise a human
    readable problem description. LabVIEW just tests for an empty string -
    no parsing, no error codes.

    This runs the SAME resolve_args the worker runs - including the part's
    derive hook - so the dialog can never disagree with what the backend
    would have done. Validating with coerce_args alone would miss every
    error a derive hook raises, and those are exactly the ones the user
    cannot see coming (a chain designation that needs more teeth than
    asked for, a bore too small for its keyway).
    """
    try:
        spec = parts_catalog.get_part(part_id)
    except ValueError as error:
        return str(error)

    raw = [line for line in values.replace('\r', '').split(ROW)] if values else []
    # Drop a single trailing blank produced by Array To Spreadsheet String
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
    Single uniform entry point, so LabVIEW needs exactly ONE Python Node.

    A Python Node's parameter count is fixed per instance, but the calls below
    take 0, 1 or 2 arguments. Routing everything through one 3-string-in,
    1-string-out signature means one node, in one subVI, serves the whole UI -
    you pass the function name as a string and ignore the unused arguments.

        query("list_categories")                  -> categories, one per line
        query("list_parts", "Fasteners")          -> id<TAB>label rows
        query("get_part_ui", "hex_bolt")          -> guide<TAB>default rows
        query("validate", "hex_bolt", "M8\\n30")   -> "" when valid

    Unknown function names raise, which surfaces in LabVIEW as an error on the
    Python Node - a wiring typo fails loudly instead of silently returning "".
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
    Where this part's drawing files land, as 'svg<TAB>dxf'.

    Returns an empty string for a part with drawings switched off, so
    LabVIEW can just test for empty and grey out its Open button.

    Needed as its own call because the worker's stdout is reserved for
    the model path - main_generator hands that straight back - so the
    drawing paths cannot ride along with it.

    The paths are where the files WILL be written; generate the part
    first. Wire the SVG to a browser or an image viewer and the DXF to
    whatever CAD you use:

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
    A ready-to-navigate URL that shows this part's drawing INSIDE LabVIEW,
    in a .NET WebBrowser control on the front panel - no external viewer.

    Returns an empty string for a part with drawings switched off, so
    LabVIEW can grey out the preview pane exactly as it greys out the Open
    buttons - same test, no parsing.

    The URL points at drawing_viewer.html, a fixed shell that lives beside
    this module in src/, and carries the SVG's own file:// URL in the
    fragment. The fragment - not a query string - because the WebBrowser
    control is Internet Explorer, and IE drops a query off a file:// URL
    and then fails to find the file at all. The shell just fits the sheet
    to the pane on a neutral background.

    The path is where the SVG WILL be written; generate the part first, the
    same as drawing_paths(). If the file is missing the shell says so
    rather than showing a broken image.

    LabVIEW: wire this straight into the WebBrowser control's Navigate
    method - one string in, nothing to parse. The control needs one HKCU
    registry value set once before it will render SVG at all; see
    docs/LABVIEW_DRAWING_PREVIEW.md.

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
    # Running this file directly prints exactly what LabVIEW will receive.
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
