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

# Cells when the part carries a data table: the table takes the top of
# the right column and the isometric moves below it.
VIEW_CELLS_WITH_TABLE = dict(VIEW_CELLS, IsoView=(164.0, 92.0, 119.0, 64.0))
TABLE_BOX = (196.0, 16.0, 87.0, 68.0)

# Fraction of a cell the geometry may fill, so views never touch.
CELL_FILL = 0.88

# ISO 128 line widths, in millimetres. A drawing where everything is the
# same weight reads as a picture; the hierarchy is what tells a reader
# which lines are the part and which are annotation.
WIDTH_VISIBLE = 0.5
WIDTH_HIDDEN = 0.25
WIDTH_CENTRE = 0.18
WIDTH_THIN = 0.18

# Long-dash-dot for centre lines, short dash for hidden edges - both ISO
# 128 line types.
DASH_CENTRE = '6,1.5,1,1.5'
DASH_HIDDEN = '2,1'

# Above this many hidden edges in one view the dashed lines stop being
# information and become a smear. Measured: a spur gear front view has
# 275, a sprocket 224, while a shaft has 36 and a flange 10.
HIDDEN_EDGE_LIMIT = 80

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


def _parameter_lines(part_type, params, material, thread_note,
                     scale_label=None, notes=(), include_params=True):
    """
    The note block, most important first.

    Order matters because the block holds about ten lines and anything
    past that is truncated. A note saying hidden detail was omitted is
    worth more than the fourteenth parameter, so notes come first - they
    were being pushed off the sheet by the parameter list otherwise.

    'include_params' is off for parts that carry a cutting-data table,
    where listing the same numbers twice just crowds the sheet.
    """
    lines = [f"Part: {part_type}", f"Material: {material}"]
    if thread_note:
        lines.append(f"Thread: {thread_note}")
    if scale_label:
        lines.append(f"Scale: {scale_label}")
    lines.extend(notes)
    if include_params:
        for label, value in params.items():
            lines.append(f"{label} = {_format_value(value)}")
    return lines


def _escape(text):
    return (str(text).replace('&', '&amp;')
                     .replace('<', '&lt;')
                     .replace('>', '&gt;'))


def _edges_as_paths(edges, width, dash=None, samples=24):
    """
    SVG path data for a list of projected edges.

    Used for anything TechDraw will not hand over as SVG itself -
    principally the hidden edges, which viewPartAsSvg omits entirely even
    with HardHidden switched on. Curves are discretised, which is fine at
    the line weights involved.
    """
    pieces = []
    for edge in edges:
        try:
            points = edge.discretize(Number=samples)
        except Exception:
            continue
        if len(points) < 2:
            continue
        moves = ' '.join(
            ('M' if index == 0 else 'L') + f' {p.x:.4f},{p.y:.4f}'
            for index, p in enumerate(points))
        pieces.append(f'<path d="{moves}" />')

    if not pieces:
        return ''
    dash_attr = f' stroke-dasharray="{dash}"' if dash else ''
    return (f'<g fill="none" stroke="#000000" stroke-width="{width}"'
            f'{dash_attr}>' + ''.join(pieces) + '</g>')


def _centre_marks(edges, overshoot=2.0, limit=12):
    """
    Centre marks on circular features. ISO 128 asks for these on every
    circle and every axis of symmetry, and their absence is one of the
    quicker ways to spot a drawing nobody looked at.

    Deciding WHICH circles deserve one takes a little care:

      * "every circular edge" marks each tooth fillet as well, so a gear
        picks up fifty spurious crosses;
      * "only closed circles" marks nothing at all on that same gear -
        its bore is interrupted by the keyway and its tip circle by the
        teeth, so neither closes. Measured: 146 circular edges on a gear
        top view, none of them closed.

    So a centre qualifies if a full circle sits on it, OR if enough
    separate arcs share it to make it an axis. Fillets come in ones and
    twos; a tooth tip circle comes in dozens.
    """
    groups = {}
    for edge in edges:
        curve = getattr(edge, 'Curve', None)
        if type(curve).__name__ != 'Circle':
            continue
        centre = curve.Center
        key = (round(centre.x, 3), round(centre.y, 3))
        count, radius, closed = groups.get(key, (0, 0.0, False))
        try:
            is_closed = edge.isClosed()
        except Exception:
            is_closed = False
        groups[key] = (count + 1, max(radius, curve.Radius), closed or is_closed)

    circles = {key: radius for key, (count, radius, closed) in groups.items()
               if closed or count >= 3}
    if not circles:
        return ''

    # Biggest first, so if a part is busy enough to need trimming it is
    # the significant axes that survive.
    ordered = sorted(circles.items(), key=lambda item: -item[1])[:limit]

    pieces = []
    for (cx, cy), radius in ordered:
        reach = radius + overshoot
        pieces.append(f'<path d="M {cx - reach:.4f},{cy:.4f} '
                      f'L {cx + reach:.4f},{cy:.4f}" />')
        pieces.append(f'<path d="M {cx:.4f},{cy - reach:.4f} '
                      f'L {cx:.4f},{cy + reach:.4f}" />')

    return (f'<g fill="none" stroke="#000000" stroke-width="{WIDTH_CENTRE}" '
            f'stroke-dasharray="{DASH_CENTRE}">' + ''.join(pieces) + '</g>')


def _restyle_visible(fragment):
    """
    Bring TechDraw's own SVG down to the ISO 128 visible-outline weight.

    It emits a flat 0.7 for everything, which leaves no room above it for
    the outline to stand out from the annotation.
    """
    return re.sub(r'stroke-width="[^"]*"', f'stroke-width="{WIDTH_VISIBLE}"',
                  fragment)


def _projection_symbol(x, y, scale=1.0):
    """
    First-angle projection symbol - the truncated cone seen from both
    ends. A drawing that does not declare its projection convention is
    ambiguous about which side every view belongs on, which is why the
    symbol is mandatory rather than decorative.
    """
    s = scale
    return (
        f'<g transform="translate({x:g},{y:g}) scale({s:g})" fill="none" '
        f'stroke="#000000" stroke-width="{WIDTH_THIN}">'
        # Circles: the small end and the large end, seen from the left.
        f'<circle cx="4" cy="0" r="2.2" /><circle cx="4" cy="0" r="4" />'
        # The cone itself, in section, to the right.
        f'<path d="M 11,-4 L 19,-2.2 M 11,4 L 19,2.2 '
        f'M 11,-4 L 11,4 M 19,-2.2 L 19,2.2" />'
        f'<path d="M 0,0 L 23,0" stroke-dasharray="{DASH_CENTRE}" />'
        f'</g>'
    )


def _data_table(rows, box):
    """The cutting-data table a gear or sprocket drawing is expected to carry."""
    x, y, width, height = box
    leading = min(4.4, height / max(len(rows) + 1, 1))
    pieces = [
        f'<rect x="{x:g}" y="{y:g}" width="{width:g}" '
        f'height="{leading * (len(rows) + 1):.2f}" fill="none" '
        f'stroke="#000000" stroke-width="0.35" />',
        f'<line x1="{x:g}" y1="{y + leading:.2f}" x2="{x + width:g}" '
        f'y2="{y + leading:.2f}" stroke="#000000" stroke-width="0.35" />',
        f'<line x1="{x + width * 0.55:.2f}" y1="{y:g}" '
        f'x2="{x + width * 0.55:.2f}" y2="{y + leading * (len(rows) + 1):.2f}" '
        f'stroke="#000000" stroke-width="0.35" />',
        f'<text x="{x + 1.5:g}" y="{y + leading - 1.3:.2f}" font-family="Arial" '
        f'font-size="3" font-weight="bold" fill="#000000">CUTTING DATA</text>',
    ]
    for index, (label, value) in enumerate(rows, start=1):
        row_y = y + leading * (index + 1) - 1.3
        pieces.append(
            f'<text x="{x + 1.5:g}" y="{row_y:.2f}" font-family="Arial" '
            f'font-size="2.6" fill="#000000">{_escape(label)}</text>')
        pieces.append(
            f'<text x="{x + width * 0.55 + 1.5:.2f}" y="{row_y:.2f}" '
            f'font-family="Arial" font-size="2.6" fill="#000000">'
            f'{_escape(value)}</text>')
    return ''.join(pieces)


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


def _fit_scale(measurements, cells=None):
    """
    Largest preferred scale at which every view still fits its cell.

    One scale for the whole sheet, because views drawn at different
    scales cannot be compared against each other - that is the point of a
    multi-view drawing.
    """
    cells = cells or VIEW_CELLS
    limit = None
    for name, (width, height, _, _) in measurements.items():
        cell_x, cell_y, cell_w, cell_h = cells[name]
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


def _svg_sheet(template_text, placed, lines, scale, scale_label,
               cells=None, table_rows=None, title=None, material='Steel'):
    """
    Drop the projected views and the annotation into the template.

    Each view is transformed so its measured centre lands on its cell
    centre. The y component of the scale is negative because TechDraw
    projects with Y running UP and SVG runs it DOWN - without that flip
    every view comes out mirrored.
    """
    cells = cells or VIEW_CELLS
    body = []
    for name, fragment, (_, _, centre_x, centre_y) in placed:
        cell_x, cell_y, cell_w, cell_h = cells[name]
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

    if table_rows:
        body.append(_data_table(table_rows, TABLE_BOX))

    # Projection symbol, just left of the title block. Without it the
    # sheet never says which side each view belongs on.
    body.append(_projection_symbol(120.0, 172.0, 0.9))
    body.append(
        f'<text x="120" y="182" font-family="Arial" font-size="2.6" '
        f'fill="#000000">FIRST ANGLE PROJECTION</text>')

    # General tolerance. Every dimension without its own tolerance falls
    # under this note, so a drawing that omits it is not manufacturable.
    body.append(
        f'<text x="120" y="192" font-family="Arial" font-size="2.8" '
        f'fill="#000000">Untoleranced: ISO 2768-mK</text>')
    body.append(
        f'<text x="120" y="196" font-family="Arial" font-size="2.6" '
        f'fill="#000000">Dimensions in mm</text>')

    # The template hardcodes 1:1 in its Měřítko field, which stops being
    # true the moment anything is scaled to fit, and names the project
    # that produced it rather than the part on the sheet.
    sheet = template_text.replace('>1:1<', f'>{_escape(scale_label)}<', 1)
    if title:
        sheet = sheet.replace(
            '>Generátor Lícovaných Šroubů<',
            f'>{_escape(title)}<', 1)
    sheet = sheet.replace(
        '<text x="169" y="195"',
        f'<text x="169" y="171" font-family="Arial" font-size="3" '
        f'fill="#000000">Materiál: {_escape(material)}</text>'
        f'<text x="169" y="195"', 1)

    insert_at = sheet.rfind('</svg>')
    if insert_at < 0:
        raise ValueError("Template is not valid SVG - no closing </svg>")
    return sheet[:insert_at] + '\n'.join(body) + '\n' + sheet[insert_at:]


def create_drawing(shape, part_type, params, output_dir,
                   material="Steel", thread_note=None, template=None,
                   close_document=True, table_rows=None, title=None):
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
            # Hidden detail on the orthographic views. Off by default,
            # which is why bores and internal features simply were not
            # on the sheet. Left off for the isometric, where dashed
            # lines through a pictorial view only add noise.
            if 'HardHidden' in view.PropertiesList and name != 'IsoView':
                view.HardHidden = True
            views[name] = view

        doc.recompute()

        # Measure first, then lay out. The old version placed views at
        # fixed coordinates and trusted view.Scale to make them fit,
        # which it never did - so anything bigger than a bolt overlapped
        # its neighbour or ran off the sheet.
        cells = VIEW_CELLS_WITH_TABLE if table_rows else VIEW_CELLS
        measurements = {name: _measure(view) for name, view in views.items()}
        scale, scale_label = _fit_scale(measurements, cells)

        # Set X/Y/Scale too. They do nothing for these exports, but they
        # are what makes the page look right if the .FCStd is ever opened
        # in the FreeCAD GUI.
        page_height_local = page_height
        for name, view in views.items():
            cell_x, cell_y, cell_w, cell_h = cells[name]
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

        placed = []
        omitted = {}
        for name, _ in directions:
            view = views[name]
            visible = _restyle_visible(TechDraw.viewPartAsSvg(view))

            # Hidden edges have to be drawn by hand: viewPartAsSvg omits
            # them even with HardHidden on.
            hidden = ''
            if name != 'IsoView':
                try:
                    edges = view.getHiddenEdges()
                    # Past a certain density hidden lines stop informing
                    # and start obscuring: a spur gear front view has 275
                    # of them, one per far-side tooth flank, and the
                    # result is a grey smear over the outline. Real gear
                    # drawings use a section instead, which is why the
                    # note says so rather than silently dropping them.
                    if len(edges) > HIDDEN_EDGE_LIMIT:
                        omitted[name] = len(edges)
                    else:
                        hidden = _edges_as_paths(edges, WIDTH_HIDDEN, DASH_HIDDEN)
                except Exception:
                    hidden = ''

            centres = ''
            if name != 'IsoView':
                try:
                    centres = _centre_marks(view.getVisibleEdges())
                except Exception:
                    centres = ''

            placed.append((name, visible + hidden + centres, measurements[name]))

        notes = [f"{name}: hidden detail omitted ({count} edges), "
                 f"section required"
                 for name, count in omitted.items()]
        lines = _parameter_lines(part_type, params, material, thread_note,
                                 scale_label=scale_label, notes=notes,
                                 include_params=not table_rows)
        with open(svg_path, 'w', encoding='utf-8') as handle:
            handle.write(_svg_sheet(
                template_text, placed, lines, scale, scale_label,
                cells=cells, table_rows=table_rows, title=title,
                material=material))

        return {'svg': svg_path, 'dxf': dxf_path, 'scale': scale_label}
    finally:
        if close_document:
            FreeCAD.closeDocument(doc.Name)
