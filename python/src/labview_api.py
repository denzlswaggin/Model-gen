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

Imports parts_catalog, paths and standards only (all FreeCAD-free), so it loads
inside LabVIEW's own Python 3.11 session with no external process.
"""

import os
import sys
import json
import shutil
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
import standards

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


def _measurements(values):
    """Parse the Measurements string (newline-delimited) into a list, dropping
    the single trailing blank Array To Spreadsheet String adds."""
    raw = values.replace('\r', '').split(ROW) if values else []
    if raw and raw[-1] == '':
        raw.pop()
    return raw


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
    try:
        parts_catalog.resolve_args(spec, _measurements(values))
    except ValueError as error:
        return str(error)
    return ''


def validate_field(part_id, values):
    """
    Like validate(), but also says WHICH parameter is wrong, as 'row<TAB>message'.
    row is the 0-based Measurements index for LabVIEW to red, or -1 when the input
    is valid (empty message) or the error is not tied to one field (e.g. a
    derive-hook error). coerce_args messages start with the param's label, so the
    row is recovered without duplicating any validation logic.
    """
    try:
        spec = parts_catalog.get_part(part_id)
    except ValueError as error:
        return _table([('-1', str(error))])
    try:
        parts_catalog.resolve_args(spec, _measurements(values))
    except ValueError as error:
        message = str(error)
        return _table([(str(_offending_row(spec, message)), message)])
    return _table([('-1', '')])


def _offending_row(spec, message):
    """The 0-based param index a coerce_args message names ('Bore diameter: ...'),
    or -1 when no label matches (wrong count, or a derive-hook error)."""
    for index, param in enumerate(spec['params']):
        if message.startswith(param['label'] + ':'):
            return index
    return -1


def preview(part_id, values):
    """
    Derived spec for the current Measurements, computed WITHOUT FreeCAD - the
    cutting-data the drawing would carry (pitch dia, teeth, PLD, ...) as
    'label<TAB>value' rows. Empty for a part with no data table, or if the input
    does not yet resolve (validate() explains why). Lets the panel show what the
    numbers mean before paying for a generate.
    """
    try:
        spec = parts_catalog.get_part(part_id)
    except ValueError:
        return ''
    table = spec.get('data_table')
    if not table:
        return ''
    try:
        _, _, named = parts_catalog.resolve_args(spec, _measurements(values))
        rows = parts_catalog.load_hook(table)(named)
    except Exception:
        return ''
    return _table((label, value) for label, value in rows)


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
        'validate_field': lambda: validate_field(arg1, arg2),
        'preview': lambda: preview(arg1, arg2),
        'drawing_paths': lambda: drawing_paths(arg1),
        'drawing_view': lambda: drawing_view(arg1),
        'output_paths': lambda: output_paths(arg1),
        'model_info': lambda: model_info(arg1),
        'poll_generation': lambda: poll_generation(arg1),
        'cancel_generation': lambda: cancel_generation(arg1),
        'save_model': lambda: save_model(arg1, arg2),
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


def output_paths(part_id):
    """
    Every output file for a part as 'stl<TAB>step<TAB>svg<TAB>dxf', for the Open
    buttons. svg/dxf are empty when drawings are off. Paths are where the files
    WILL be written - generate the part first. Raises on an unknown part id.
    """
    spec = parts_catalog.get_part(part_id)
    stl = paths.output(f"model_{part_id}.stl")
    step = paths.output(f"model_{part_id}.step")
    if spec.get('drawing'):
        svg = paths.output(f"drawing_{part_id}.svg")
        dxf = paths.output(f"drawing_{part_id}.dxf")
    else:
        svg = dxf = ''
    return _table([(stl, step, svg, dxf)])


# Extensions save_model recognises on the Save-As path, so a base name typed
# with one ("pulley.step") is not treated as literally part of the name and
# every format still lands as <base>.<ext>.
_SAVE_EXTS = ('.step', '.stp', '.stl', '.svg', '.dxf')


def _save_base(destination):
    """The destination path without a trailing model/drawing extension, so all
    formats share one base name. Only OUR extensions are stripped - a name like
    'gear_v1.2' keeps its dot."""
    root, ext = os.path.splitext(destination)
    return root if ext.lower() in _SAVE_EXTS else destination


def save_model(part_id, destination):
    """
    Copy the last generated files for a part out of the working output/ folder
    to where the user chose, under the name they chose. Returns the saved files
    as 'label<TAB>path' rows, or an 'ERROR: ...' string LabVIEW shows as-is.

    'destination' is the Save-As file-path control's value: a folder plus a base
    name, with or without an extension. Every format is written as <base>.<ext>,
    overwriting silently. STEP and STL always; the SVG and DXF drawings only when
    they exist - and the worker deletes the sheet on a no-drawing run, so 'exists'
    means 'this model's Include-drawing was on', matching the front-panel toggle.

    FreeCAD-free: this is plain file copying, so it runs in LabVIEW's own session
    like every other query. Generate the part first - there is nothing to copy
    until the worker has written into output/.
    """
    destination = destination.strip().strip('"')
    if not destination:
        return 'ERROR: no destination chosen'
    # Validate the id the same way the other queries do, so a wiring typo fails
    # here rather than silently saving nothing.
    parts_catalog.get_part(part_id)

    base = _save_base(destination)
    parent = os.path.dirname(base)
    if parent and not os.path.isdir(parent):
        try:
            os.makedirs(parent)
        except OSError as error:
            return f"ERROR: could not create folder {parent}: {error}"

    jobs = [
        ('STEP', paths.output(f"model_{part_id}.step"), base + '.step'),
        ('STL', paths.output(f"model_{part_id}.stl"), base + '.stl'),
        ('SVG', paths.output(f"drawing_{part_id}.svg"), base + '.svg'),
        ('DXF', paths.output(f"drawing_{part_id}.dxf"), base + '.dxf'),
    ]
    # No STEP and no STL means the part was never generated - refuse loudly
    # rather than write an empty save.
    if not os.path.isfile(jobs[0][1]) and not os.path.isfile(jobs[1][1]):
        return f"ERROR: nothing to save - generate {part_id} first"

    saved = []
    for label, source, target in jobs:
        if not os.path.isfile(source):
            continue          # STL absent, or drawings were not generated
        try:
            shutil.copyfile(source, target)
        except OSError as error:
            return f"ERROR: could not write {target}: {error}"
        saved.append((label, target))
    return _table(saved)


def model_info(part_id):
    """
    Physical properties of the last generated model as 'label<TAB>value' rows
    (bounding box, volume, mass, material). Read from the JSON sidecar the worker
    writes beside the STL, so this stays FreeCAD-free. Empty until the part has
    been generated, so LabVIEW greys the panel.
    """
    info_path = paths.output(f"model_{part_id}.json")
    if not os.path.isfile(info_path):
        return ''
    try:
        with open(info_path, encoding='utf-8') as handle:
            data = json.load(handle)
        return _table(_model_info_rows(data))
    except (OSError, ValueError, KeyError):
        return ''


def _model_info_rows(data):
    """Format the worker's raw {volume, bbox, material} into display rows."""
    bx, by, bz = data['bbox']
    volume = data['volume']
    material = data.get('material', 'Steel')
    return [
        ('Bounding box', f"{bx:.1f} x {by:.1f} x {bz:.1f} mm"),
        ('Volume', f"{volume / 1000.0:.2f} cm3"),
        ('Mass', standards.format_mass(volume, material)),
        ('Material', material),
    ]


def poll_generation(part_id):
    """Status of an async generate as 'state<TAB>detail<TAB>fraction'. Thin
    pass-through to main_generator so LabVIEW can poll it through the same
    Catalog Query.vi (shared session) it already uses - no new subVI. Imported
    lazily: main_generator is FreeCAD-free, but only the async path needs it."""
    import main_generator
    return main_generator.poll_generation(part_id)


def cancel_generation(part_id):
    """Kill a running async generate. Pass-through to main_generator, so it too
    goes through Catalog Query.vi."""
    import main_generator
    return main_generator.cancel_generation(part_id)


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
