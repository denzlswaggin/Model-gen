"""
2D drawings, generated headlessly.

WHY THERE IS NO PDF HERE ANY MORE
---------------------------------
The old version ended with Gui.export([page], pdf), which cannot work in
this application. PDF export lives in TechDrawGui, and TechDrawGui
refuses to load outside a real Qt GUI - freecadcmd.exe answers "Cannot
load Gui module in console application", and the FreeCADGui shipped with
the bundled python.exe that LabVIEW drives is a stub with no
getMainWindow and no export at all. So every drawing this project has
ever produced from LabVIEW silently did not happen: the failure was
swallowed by a best-effort try/except in freecad_worker and the run
still exited 0.

The projection itself was never the problem. The plain TechDraw module -
no Gui - happily builds the page, projects the views and writes them
out. It just writes DXF and SVG rather than PDF:

    TechDraw.writeDXFPage(page, path)     exact geometry, opens in any CAD
    TechDraw.viewPartAsSvg(view)          one view as an SVG fragment

Both verified working under the exact interpreter LabVIEW launches. DXF
is arguably the better deliverable anyway - a workshop can measure off
it and a CAM package can read it, neither of which is true of a PDF.

The SVG sheet is composed here rather than by TechDraw, because
writeDXFPage drops the template: page and view exports came back
byte-identical, i.e. no border and no title block. Composing it by hand
costs little - the template is already an SVG - and it is what puts the
title block and the parameter table on the sheet.
"""

import os
import re

import FreeCAD
import Part
import TechDraw

# The template is A4 landscape, 297 x 210, and the SVG viewBox is in
# millimetres, so page coordinates and template coordinates are the same
# numbers. Read from the template rather than assumed, though - see
# _page_size.
DEFAULT_PAGE = (297.0, 210.0)

# Cells the views are laid out into, in SVG coordinates (y down from the
# top). Taken from the template: the frame is x 20..287, y 10..200, and
# the title block occupies x 167..287, y 160..200.
#
# Front over top is FIRST ANGLE projection, which is the European
# convention and matches the Czech title block on the template.
VIEW_CELLS = {
    'FrontView': (24.0, 14.0, 136.0, 70.0),
    'TopView': (24.0, 86.0, 136.0, 70.0),
    'IsoView': (164.0, 14.0, 119.0, 142.0),
}

# Free strip to the LEFT of the title block, which is where a drawing
# conventionally carries its notes.
NOTE_BLOCK = (24.0, 164.0, 139.0, 33.0)

# Fraction of a cell the geometry may fill, so views never touch.
CELL_FILL = 0.88

# Preferred drawing scales, largest first. Snapping to these means the
# title block can state an honest ratio instead of "0.836:1".
PREFERRED_SCALES = [
    (100, 1), (50, 1), (20, 1), (10, 1), (5, 1), (2, 1), (1, 1),
    (1, 2), (1, 5), (1, 10), (1, 20), (1, 50), (1, 100),
]


def _default_template():
    current_dir = os.path.dirname(os.path.abspath(__file__))
    template_path = os.path.join(current_dir, 'moje_sablona.svg')
    # FreeCAD's TechDraw Template property needs forward slashes even on
    # Windows, or the page renders blank. See python/CLAUDE.md.
    return template_path.replace('\\', '/')


def _page_size(template_text):
    """Page size in millimetres, taken from the template's viewBox."""
    match = re.search(r'viewBox\s*=\s*"([^"]+)"', template_text)
    if match:
        parts = match.group(1).split()
        if len(parts) == 4:
            try:
                return float(parts[2]), float(parts[3])
            except ValueError:
                pass
    return DEFAULT_PAGE


def _format_value(value):
    """One parameter as a short string, whatever shape the value is."""
    if isinstance(value, float):
        return f"{value:g}"
    if isinstance(value, (list, tuple)):
        # A stepped shaft's steps, for instance: [(20.0, 30.0), ...]
        return ', '.join(_format_value(item) for item in value)
    if isinstance(value, dict):
        return ' '.join(f"{k}={_format_value(v)}" for k, v in value.items())
    return str(value)


def _parameter_lines(part_type, params, material, thread_note):
    lines = [f"Part: {part_type}", f"Material: {material}"]
    if thread_note:
        lines.append(f"Thread: {thread_note}")
    for label, value in params.items():
        lines.append(f"{label} = {_format_value(value)}")
    return lines


def _escape(text):
    return (str(text).replace('&', '&amp;')
                     .replace('<', '&lt;')
                     .replace('>', '&gt;'))


def _measure(view):
    """
    True projected size of a view, as (width, height, centre_x, centre_y)
    in millimetres.

    Measured off the projected edges rather than guessed from the solid's
    bounding box, so it is exact for the isometric too.

    Note this is MODEL size: view.Scale does not appear in it. That
    property only affects FreeCAD's own on-screen rendering - both
    getVisibleEdges and viewPartAsSvg return unscaled coordinates whatever
    it is set to. Verified at 0.5, 1.0 and 2.0, all identical. Anything
    wanting a scaled drawing has to apply the scale itself, which is why
    _svg_sheet puts it in the group transform.
    """
    edges = view.getVisibleEdges()
    if not edges:
        return 0.0, 0.0, 0.0, 0.0
    box = Part.makeCompound(edges).BoundBox
    return (box.XLength, box.YLength,
            (box.XMin + box.XMax) / 2.0, (box.YMin + box.YMax) / 2.0)


def _fit_scale(measurements):
    """
    Largest preferred scale at which every view still fits its cell.

    One scale for the whole sheet, because views drawn at different
    scales cannot be compared against each other - that is the point of a
    multi-view drawing.
    """
    limit = None
    for name, (width, height, _, _) in measurements.items():
        cell_x, cell_y, cell_w, cell_h = VIEW_CELLS[name]
        if width > 1e-9:
            limit = min(limit or 1e9, cell_w * CELL_FILL / width)
        if height > 1e-9:
            limit = min(limit or 1e9, cell_h * CELL_FILL / height)
    if limit is None:
        return 1.0, '1:1'

    for numerator, denominator in PREFERRED_SCALES:
        value = numerator / denominator
        if value <= limit:
            return value, f"{numerator}:{denominator}"
    return limit, f"1:{round(1 / limit)}"


def _svg_sheet(template_text, placed, lines, scale, scale_label):
    """
    Drop the projected views and the note block into the template.

    Each view is transformed so its measured centre lands on its cell
    centre. The y component of the scale is negative because TechDraw
    projects with Y running UP and SVG runs it DOWN - without that flip
    every view comes out mirrored.
    """
    body = []
    for name, fragment, (_, _, centre_x, centre_y) in placed:
        cell_x, cell_y, cell_w, cell_h = VIEW_CELLS[name]
        middle_x = cell_x + cell_w / 2.0
        middle_y = cell_y + cell_h / 2.0
        offset_x = middle_x - centre_x * scale
        offset_y = middle_y + centre_y * scale
        body.append(
            f'<g transform="translate({offset_x:.4f},{offset_y:.4f}) '
            f'scale({scale:.6f},{-scale:.6f})">{fragment}</g>'
        )

    note_x, note_y, _, note_h = NOTE_BLOCK
    leading = 3.3
    room = int(note_h // leading)
    text_lines = []
    for index, line in enumerate(lines[:room]):
        text_lines.append(
            f'<text x="{note_x:g}" y="{note_y + index * leading:.2f}" '
            f'font-family="Arial" font-size="2.6" fill="#000000">'
            f'{_escape(line)}</text>'
        )
    if len(lines) > room:
        text_lines.append(
            f'<text x="{note_x:g}" y="{note_y + room * leading:.2f}" '
            f'font-family="Arial" font-size="2.6" fill="#000000">'
            f'... {len(lines) - room} more</text>'
        )
    body.append('<g>' + ''.join(text_lines) + '</g>')

    # The template hardcodes 1:1 in its Měřítko field, which stops being
    # true the moment anything is scaled to fit.
    sheet = template_text.replace('>1:1<', f'>{_escape(scale_label)}<', 1)

    insert_at = sheet.rfind('</svg>')
    if insert_at < 0:
        raise ValueError("Template is not valid SVG - no closing </svg>")
    return sheet[:insert_at] + '\n'.join(body) + '\n' + sheet[insert_at:]


def create_drawing(shape, part_type, params, output_dir,
                   material="Steel", thread_note=None, template=None,
                   close_document=True):
    """
    Build a drawing of 'shape' and write it out as SVG and DXF.

    Returns {'svg': path, 'dxf': path}. Raises on failure rather than
    returning something falsy, so the caller can report it.

    No Gui import anywhere, which is the whole point: this runs in the
    interpreter LabVIEW launches.
    """
    template = template or _default_template()
    if not os.path.exists(template):
        raise FileNotFoundError(f"TechDraw template not found: {template}")

    with open(template, 'r', encoding='utf-8') as handle:
        template_text = handle.read()
    page_width, page_height = _page_size(template_text)

    doc = FreeCAD.newDocument("drawing_tmp")
    try:
        part_obj = doc.addObject("Part::Feature", "GeneratedPart")
        part_obj.Shape = shape
        doc.recompute()

        template_obj = doc.addObject('TechDraw::DrawSVGTemplate', 'Template')
        template_obj.Template = template

        page = doc.addObject('TechDraw::DrawPage', 'Page')
        page.Template = template_obj

        # DŮLEŽITÉ: nejprve addView, až pak souřadnice.
        directions = [
            ('FrontView', FreeCAD.Vector(0, -1, 0)),
            ('TopView', FreeCAD.Vector(0, 0, -1)),
            ('IsoView', FreeCAD.Vector(1, -1, 1)),
        ]

        views = {}
        for name, direction in directions:
            view = doc.addObject('TechDraw::DrawViewPart', name)
            view.Source = [part_obj]
            view.Direction = direction
            page.addView(view)
            views[name] = view

        doc.recompute()

        # Measure first, then lay out. The old version placed views at
        # fixed coordinates and trusted view.Scale to make them fit,
        # which it never did - so anything bigger than a bolt overlapped
        # its neighbour or ran off the sheet.
        measurements = {name: _measure(view) for name, view in views.items()}
        scale, scale_label = _fit_scale(measurements)

        # Set X/Y/Scale too. They do nothing for these exports, but they
        # are what makes the page look right if the .FCStd is ever opened
        # in the FreeCAD GUI.
        page_height_local = page_height
        for name, view in views.items():
            cell_x, cell_y, cell_w, cell_h = VIEW_CELLS[name]
            view.X = cell_x + cell_w / 2.0
            view.Y = page_height_local - (cell_y + cell_h / 2.0)
            view.Scale = scale
        doc.recompute()

        base = os.path.join(output_dir, f"drawing_{part_type}")
        dxf_path = base + '.dxf'
        svg_path = base + '.svg'

        # DXF stays at 1:1 model size, which is what a CAD or CAM package
        # importing it wants. Only the SVG sheet is scaled to fit paper.
        TechDraw.writeDXFPage(page, dxf_path)

        placed = [(name, TechDraw.viewPartAsSvg(views[name]), measurements[name])
                  for name, _ in directions]
        lines = _parameter_lines(part_type, params, material, thread_note)
        lines.append(f"Scale: {scale_label}")
        with open(svg_path, 'w', encoding='utf-8') as handle:
            handle.write(_svg_sheet(template_text, placed, lines,
                                    scale, scale_label))

        return {'svg': svg_path, 'dxf': dxf_path, 'scale': scale_label}
    finally:
        if close_document:
            FreeCAD.closeDocument(doc.Name)
