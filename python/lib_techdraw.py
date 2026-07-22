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


def _svg_sheet(template_text, placed_views, lines, page_height):
    """
    Drop the projected views and the parameter block into the template.

    TechDraw works in page coordinates with Y running UP from the bottom
    left; SVG runs Y DOWN from the top left. Hence the y flip on the
    group transform - without it every view lands mirrored and off the
    bottom of the sheet.
    """
    body = []
    for x, y, fragment in placed_views:
        body.append(
            f'<g transform="translate({x:g},{page_height - y:g}) scale(1,-1)">'
            f'{fragment}</g>'
        )

    text_lines = []
    for index, line in enumerate(lines):
        text_lines.append(
            f'<text x="24" y="{24 + index * 4.5:g}" font-family="sans-serif" '
            f'font-size="3.2" fill="#000000">{_escape(line)}</text>'
        )
    body.append('<g>' + ''.join(text_lines) + '</g>')

    insert_at = template_text.rfind('</svg>')
    if insert_at < 0:
        raise ValueError("Template is not valid SVG - no closing </svg>")
    return template_text[:insert_at] + '\n'.join(body) + '\n' + template_text[insert_at:]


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

        # Scale every view so the part fits the sheet, instead of the old
        # hardcoded 1.0 which ran anything bigger than a bolt straight off
        # the page. The sprocket at 120 teeth is nearly half a metre.
        box = shape.BoundBox
        largest = max(box.XLength, box.YLength, box.ZLength, 1e-6)
        scale = min(1.0, 70.0 / largest)

        # DŮLEŽITÉ: nejprve addView, až pak souřadnice.
        placements = [
            ('FrontView', FreeCAD.Vector(0, -1, 0), 80.0, 120.0),
            ('TopView', FreeCAD.Vector(0, 0, -1), 80.0, 45.0),
            ('IsoView', FreeCAD.Vector(1, -1, 1), 200.0, 100.0),
        ]

        views = []
        for name, direction, x, y in placements:
            view = doc.addObject('TechDraw::DrawViewPart', name)
            view.Source = [part_obj]
            view.Direction = direction
            page.addView(view)
            view.X, view.Y, view.Scale = x, y, scale
            views.append((view, x, y))

        doc.recompute()

        base = os.path.join(output_dir, f"drawing_{part_type}")
        dxf_path = base + '.dxf'
        svg_path = base + '.svg'

        TechDraw.writeDXFPage(page, dxf_path)

        placed = [(x, y, TechDraw.viewPartAsSvg(view)) for view, x, y in views]
        lines = _parameter_lines(part_type, params, material, thread_note)
        lines.append(f"Scale: {scale:g}")
        with open(svg_path, 'w', encoding='utf-8') as handle:
            handle.write(_svg_sheet(template_text, placed, lines, page_height))

        return {'svg': svg_path, 'dxf': dxf_path}
    finally:
        if close_document:
            FreeCAD.closeDocument(doc.Name)
