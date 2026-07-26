"""
2D drawings, generated headlessly.

No PDF: PDF export lives in TechDrawGui, which cannot load outside a real
Qt GUI, so every LabVIEW run silently no-op'd (the failure was swallowed
by freecad_worker's try/except and exited 0). Plain TechDraw (no Gui)
projects fine and writes DXF/SVG instead: writeDXFPage(page, path) for
exact geometry, viewPartAsSvg(view) for one view as an SVG fragment. DXF
is the better deliverable anyway - a shop/CAM can read it, a PDF it can't.

The SVG sheet is composed here, not by TechDraw: writeDXFPage drops the
template (page and view exports came back byte-identical - no border, no
title block), so we hand-compose to get the title block and param table.
"""

import math
import datetime
import os
import re

import FreeCAD
import Part
import TechDraw

import standards
import drawing_schemes

# A4 landscape 297 x 210; SVG viewBox is in mm, so page and template
# coordinates are the same numbers. Read from the template anyway - see _page_size.
DEFAULT_PAGE = (297.0, 210.0)

# View cells in SVG coordinates (y down), taken from the template frame.
# Front over top is FIRST ANGLE projection (European, matches the Czech
# title block). Front and top share the stacked left column; the height
# split is per-part, not fixed halves - see _layout_cells.
LEFT_COLUMN = (24.0, 14.0, 136.0, 138.0)
ISO_COLUMN = (164.0, 14.0, 119.0, 138.0)
ROW_GAP = 4.0
MIN_ROW = 26.0

# Reserved along each cell's left and bottom edge for that view's
# dimensions. Absolute, not a percentage: one dim line + text needs ~11 mm
# regardless of cell size. This is the margin for ONE line; a chain needs
# more, worked out by _margin_for (must be reserved before drawing).
DIM_MARGIN = 11.0

# First dimension line this far off the geometry; each further one on the
# same edge steps out again. ISO 129-1 spacing (>=10 off outline, >=7 between).
DIM_FIRST = 5.5
DIM_STEP = 7.0

# Below this span there is no room between extension lines for two
# arrowheads and a number, so arrows go outside pointing in.
DIM_MIN_INSIDE = 6.0

# Fallback only; the real cells come from _layout_cells per part.
VIEW_CELLS = {
    'FrontView': (24.0, 14.0, 136.0, 70.0),
    'TopView': (24.0, 86.0, 136.0, 70.0),
    'IsoView': (164.0, 14.0, 119.0, 142.0),
}

# Free strip LEFT of the title block, where a drawing carries its notes.
NOTE_BLOCK = (26.0, 182.0, 78.0, 16.0)

# Where the cutting-data table sits when a part has one.
TABLE_BOX = (196.0, 16.0, 87.0, 66.0)

# ISO 128 line widths (mm). The weight hierarchy is what tells a reader
# which lines are the part and which are annotation.
WIDTH_VISIBLE = 0.5
WIDTH_HIDDEN = 0.25
WIDTH_CENTRE = 0.18
WIDTH_THIN = 0.18

# ISO 128 line types: long-dash-dot centre lines, short-dash hidden edges.
DASH_CENTRE = '6,1.5,1,1.5'
DASH_HIDDEN = '2,1'

# Above this many hidden edges in one view the dashes become a smear, not
# information. Measured: spur gear front view 275, sprocket 224, shaft 36.
HIDDEN_EDGE_LIMIT = 80

# Dimension text stays this size in PAGE mm whatever the view scale - a
# 1:5 drawing with fifth-size numerals is unreadable.
DIM_TEXT_SIZE = 3.0
DIAMETER = '⌀'

# Drawing scales, largest first, for an honest ratio in the title block.
# ISO 5455 preferred series is 1,2,5 per decade; the intermediates are
# kept because they hold the fit loss to ~20% instead of ~40% (a part
# just missing 1:2 would otherwise drop to 1:5).
PREFERRED_SCALES = [
    (10.0, '10:1'), (5.0, '5:1'), (4.0, '4:1'), (2.5, '2.5:1'),
    (2.0, '2:1'), (1.5, '1.5:1'), (1.0, '1:1'),
    (1 / 1.5, '1:1.5'), (0.5, '1:2'), (0.4, '1:2.5'), (1 / 3.0, '1:3'),
    (0.25, '1:4'), (0.2, '1:5'), (1 / 7.5, '1:7.5'), (0.1, '1:10'),
    (1 / 15.0, '1:15'), (0.05, '1:20'), (0.04, '1:25'), (0.02, '1:50'),
    (0.01, '1:100'),
]


# Who the drawings say they came from. Change these two.
DEFAULT_COMPANY = 'Model-gen'
DEFAULT_DRAWN_BY = 'Daniel'

# Fields the template may ask for. A placeholder with no value is blanked,
# not left showing "{{MASS}}".
TITLE_BLOCK_FIELDS = (
    'TITLE', 'DRAWING_NO', 'DRAWN_BY', 'DATE', 'APPROVED_BY',
    'APPROVED_DATE', 'MATERIAL', 'MASS', 'SCALE', 'SHEET', 'COMPANY',
    'FORMAT', 'REV', 'TOLERANCE', 'ROUGHNESS',
)

GENERAL_TOLERANCE = 'ISO 2768-mK'


def _drawing_number(part_type):
    """A drawing number from the part id: SPUR-GEAR, STEPPED-SHAFT.

    Derived, not counted: a sequential number needs cross-run state, and
    two people generating the same part would get different numbers.
    """
    return str(part_type).upper().replace('_', '-')


def _fill_template(template_text, values):
    """Substitute every {{PLACEHOLDER}} in the template.

    Replaces string-matching literal template text (e.g. '>1:1<' for the
    scale field), which broke silently whenever the template was edited.
    """
    def replace(match):
        return _escape(values.get(match.group(1), ''))

    return re.sub(r'\{\{([A-Z_]+)\}\}', replace, template_text)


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
        return ', '.join(_format_value(item) for item in value)
    if isinstance(value, dict):
        return ' '.join(f"{k}={_format_value(v)}" for k, v in value.items())
    return str(value)


def _parameter_lines(part_type, params, material, thread_note,
                     scale_label=None, notes=(), include_params=False):
    """The note block, most important first.

    No parameter dump: a drawing DIMENSIONS its parameters, and the old
    dump overflowed ("... 6 more"), hiding numbers rather than stating
    them. 'include_params' restores the old behaviour if wanted. Notes
    come first so an "omitted hidden detail" note survives truncation.
    Part/material/scale live in the title block, not repeated here.
    """
    lines = []
    if thread_note:
        lines.append(f"Thread: {thread_note}")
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
    """SVG path data for a list of projected edges.

    For anything TechDraw won't hand over as SVG - chiefly hidden edges,
    which viewPartAsSvg omits even with HardHidden on. Curves discretised.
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


def _circle_groups(edges):
    """Circular features worth annotating, as {(centre_x, centre_y): radius}.

    Shared by centre marks and diameter dims so they can't disagree on
    what counts as a feature. Rule "closed, or 3+ arcs sharing a centre" -
    see _centre_marks.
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

    return {key: radius for key, (count, radius, closed) in groups.items()
            if closed or count >= 3}


def _circle_radii(edges):
    """Distinct circular features as [(centre, radius), ...], largest first.

    NOT _circle_groups: that keys by centre (right for centre marks, one
    per axis) so concentric circles on a turned part - bore, steps, OD -
    collapse into one entry and only one diameter could be dimensioned.
    """
    seen = {}
    for edge in edges:
        curve = getattr(edge, 'Curve', None)
        if type(curve).__name__ != 'Circle':
            continue
        centre = curve.Center
        key = (round(centre.x, 3), round(centre.y, 3), round(curve.Radius, 3))
        count, closed = seen.get(key, (0, False))
        try:
            is_closed = edge.isClosed()
        except Exception:
            is_closed = False
        seen[key] = (count + 1, closed or is_closed)

    # Returned with arc count; caller decides strictness. A keyed bore is
    # 1-2 arcs, so a blanket "closed or 3 arcs" rule would drop it.
    radii = [((cx, cy), radius, count, closed)
             for (cx, cy, radius), (count, closed) in seen.items()]
    return sorted(radii, key=lambda item: -item[1])


def _arrowhead(x, y, dx, dy, size=2.0):
    """Solid arrowhead at (x, y) pointing along (dx, dy). Page units."""
    length = math.hypot(dx, dy)
    if length < 1e-9:
        return ''
    ux, uy = dx / length, dy / length
    px, py = -uy, ux
    half = size * 0.16
    return (f'<polygon points="{x:.3f},{y:.3f} '
            f'{x - ux * size + px * half:.3f},{y - uy * size + py * half:.3f} '
            f'{x - ux * size - px * half:.3f},{y - uy * size - py * half:.3f}" '
            f'fill="#000000" stroke="none" />')


# White space around a masked label. Small: break the line, not punch a hole.
TEXT_MASK_PAD = 0.35


def _text_mask(x, y, text, size, anchor='middle', rotate=None, pad=TEXT_MASK_PAD):
    """An opaque patch the size of 'text', painted just before it.

    ISO 129: the LINE gives way to the number, not the reverse. Moving
    text instead needs somewhere better to put it, which a dense section
    often lacks. Sized from drawing_schemes so the patch and the collision
    test measure the same string the same way.
    """
    width = drawing_schemes.text_width(text, size)
    if anchor == 'middle':
        left = x - width / 2.0
    elif anchor == 'end':
        left = x - width
    else:
        left = x
    transform = f' transform="rotate({rotate:g},{x:.3f},{y:.3f})"' if rotate else ''
    return (f'<rect x="{left - pad:.3f}" y="{y - size - pad:.3f}" '
            f'width="{width + 2 * pad:.3f}" height="{size + 2 * pad:.3f}" '
            f'fill="#ffffff" stroke="none"{transform} />')


# A masking rect + the label it belongs to, as _text_mask/_dim_text emit
# them. Matched so both lift out together and re-lay over the strokes.
_MASK_OR_LABEL = re.compile(
    r'<rect [^>]*fill="#ffffff"[^>]*stroke="none"[^>]*/>'
    r'|<text [^>]*>[^<]*</text>')


def _text_over_strokes(fragment):
    """Move every label in a view's annotation to the end of it.

    A mask only clears what is painted BEFORE a label. Geometry is, but
    dimension strokes are emitted per dimension interleaved with text, so
    one dimension's leader lands on another's number (measured: 10 labels).
    No mask fixes a later stroke, so strokes go down first, labels over
    all. Label order is preserved, so each mask stays under its own text.
    """
    moved = []

    def lift(match):
        moved.append(match.group(0))
        return ''

    return _MASK_OR_LABEL.sub(lift, fragment) + ''.join(moved)


def _dim_text(x, y, text, anchor='middle', rotate=None, mask=True):
    transform = f' transform="rotate({rotate:g},{x:.3f},{y:.3f})"' if rotate else ''
    patch = (_text_mask(x, y, text, DIM_TEXT_SIZE, anchor, rotate)
             if mask and text.strip() else '')
    return (patch
            + f'<text x="{x:.3f}" y="{y:.3f}" font-family="Arial" '
            f'font-size="{DIM_TEXT_SIZE}" fill="#000000" '
            f'text-anchor="{anchor}"{transform}>{_escape(text)}</text>')


class _ViewFrame:
    """Where a view's model coordinates land on the page.

    One place that maps model->page, needed the moment a dimension points
    at a FEATURE (a shoulder 47 mm along a shaft, a bolt circle) rather
    than at the four overall edges. Y is flipped: TechDraw projects Y up,
    SVG runs it down.
    """

    def __init__(self, measurement, cell, scale, margin=None):
        width, height, centre_x, centre_y = measurement
        self.scale = scale
        self.model_centre_x = centre_x
        self.model_centre_y = centre_y
        self.model_width = width
        self.model_height = height
        self.middle_x, self.middle_y = _area_centre(cell, margin)
        self.half_w = width * scale / 2.0
        self.half_h = height * scale / 2.0
        self.left = self.middle_x - self.half_w
        self.right = self.middle_x + self.half_w
        self.top = self.middle_y - self.half_h
        self.bottom = self.middle_y + self.half_h

        # Projected extents, in model mm. A scheme places features as
        # offsets from these, not by model coordinate - the projection is
        # re-centred on the bounding box so absolute position is gone.
        self.u_min = centre_x - width / 2.0
        self.u_max = centre_x + width / 2.0
        self.v_min = centre_y - height / 2.0
        self.v_max = centre_y + height / 2.0

    def from_min_u(self, offset):
        """Page x of a point 'offset' mm from the view's left-hand edge."""
        return self.x(self.u_min + offset)

    def from_min_v(self, offset):
        """Page y of a point 'offset' mm up the view's vertical axis from
        its BOTTOM on the page (y() flips projected v for SVG)."""
        return self.y(self.v_min + offset)

    def x(self, model_x):
        return self.middle_x + (model_x - self.model_centre_x) * self.scale

    def y(self, model_y):
        return self.middle_y - (model_y - self.model_centre_y) * self.scale

    def point(self, model_x, model_y):
        return self.x(model_x), self.y(model_y)

    def length(self, model_length):
        return model_length * self.scale


class _DimensionStack:
    """Hands out dimension-line positions on a view's four edges.

    A chain of dimensions can't hardcode "5.5 mm below the geometry" -
    each must clear the last without knowing what the others did, so the
    edge is asked for its next free line. 'reach' reports how far the
    lines now extend past the geometry, i.e. the margin the view needed.
    """

    EDGES = ('bottom', 'left', 'top', 'right')

    def __init__(self, frame):
        self.frame = frame
        self._used = {edge: 0 for edge in self.EDGES}

    def next(self, edge):
        level = self._used[edge]
        self._used[edge] = level + 1
        offset = DIM_FIRST + level * DIM_STEP
        if edge == 'bottom':
            return self.frame.bottom + offset
        if edge == 'top':
            return self.frame.top - offset
        if edge == 'left':
            return self.frame.left - offset
        if edge == 'right':
            return self.frame.right + offset
        raise ValueError(f"unknown edge {edge!r}")

    def depth(self, edge):
        return self._used[edge]

    def reach(self, edge):
        used = self._used[edge]
        if not used:
            return 0.0
        return DIM_FIRST + (used - 1) * DIM_STEP + DIM_TEXT_SIZE


def _margin_for(depth):
    """Room to reserve along a cell edge carrying 'depth' dimension lines.

    Reserved BEFORE drawing (it comes out of the drawing area, which sets
    the scale, which places the geometry), so computed from the intended
    count, not measured after. depth=1 == DIM_MARGIN, so a schemeless
    part lays out exactly as before.
    """
    if depth <= 0:
        return 0.0
    return DIM_FIRST + (depth - 1) * DIM_STEP + DIM_TEXT_SIZE + 2.5


def _split_margin(margin):
    """A view's reservation as (left, bottom), in mm.

    The two edges are independent; conflating them wrecked view alignment.
    LEFT shifts a view's centre sideways and must match between stacked
    front and top views to line them up; BOTTOM only eats into height.
    Accepts a bare number too, meaning the same on both edges.
    """
    if margin is None:
        return DIM_MARGIN, DIM_MARGIN
    if isinstance(margin, tuple):
        return margin
    return margin, margin


def _horizontal_dimension(x0, x1, y_geometry, y_dim, text):
    """Horizontal dimension below a view: two extension lines, a dim line
    with arrows, the value above it. PAGE units, so text/arrows keep their
    size at any view scale.
    """
    if abs(x1 - x0) < 1e-6:
        return ''
    if x1 < x0:
        x0, x1 = x1, x0
    reach = y_dim + (2.0 if y_dim > y_geometry else -2.0)
    parts = [
        f'<g fill="none" stroke="#000000" stroke-width="{WIDTH_THIN}">',
        f'<path d="M {x0:.3f},{y_geometry:.3f} L {x0:.3f},{reach:.3f}" />',
        f'<path d="M {x1:.3f},{y_geometry:.3f} L {x1:.3f},{reach:.3f}" />',
    ]

    # Narrow feature: no room for two arrowheads and a number between the
    # extension lines, so arrows go outside pointing in, value to the
    # right - ISO 129-1. Inside, arrows meet nose to nose and text spills.
    if x1 - x0 < DIM_MIN_INSIDE:
        tail = 4.0
        parts.append(f'<path d="M {x0 - tail:.3f},{y_dim:.3f} '
                     f'L {x1 + tail:.3f},{y_dim:.3f}" />')
        parts.append('</g>')
        parts.extend([
            _arrowhead(x0, y_dim, x1 - x0, 0),
            _arrowhead(x1, y_dim, x0 - x1, 0),
            _dim_text(x1 + tail + 0.8, y_dim - 1.2, text, anchor='start'),
        ])
        return ''.join(parts)

    parts.append(f'<path d="M {x0:.3f},{y_dim:.3f} L {x1:.3f},{y_dim:.3f}" />')
    parts.append('</g>')
    parts.extend([
        _arrowhead(x0, y_dim, x0 - x1, 0),
        _arrowhead(x1, y_dim, x1 - x0, 0),
        _dim_text((x0 + x1) / 2.0, y_dim - 1.2, text),
    ])
    return ''.join(parts)


def _vertical_dimension(y0, y1, x_geometry, x_dim, text):
    """Vertical dimension beside a view. Text reads bottom-up, per ISO 129."""
    if abs(y1 - y0) < 1e-6:
        return ''
    if y1 < y0:
        y0, y1 = y1, y0
    reach = x_dim + (2.0 if x_dim > x_geometry else -2.0)
    parts = [
        f'<g fill="none" stroke="#000000" stroke-width="{WIDTH_THIN}">',
        f'<path d="M {x_geometry:.3f},{y0:.3f} L {reach:.3f},{y0:.3f}" />',
        f'<path d="M {x_geometry:.3f},{y1:.3f} L {reach:.3f},{y1:.3f}" />',
    ]

    # Same narrow-span rule as the horizontal case, turned on its side.
    if y1 - y0 < DIM_MIN_INSIDE:
        tail = 4.0
        parts.append(f'<path d="M {x_dim:.3f},{y0 - tail:.3f} '
                     f'L {x_dim:.3f},{y1 + tail:.3f}" />')
        parts.append('</g>')
        parts.extend([
            _arrowhead(x_dim, y0, 0, y1 - y0),
            _arrowhead(x_dim, y1, 0, y0 - y1),
            _dim_text(x_dim - 1.2, y0 - tail - 0.8, text, anchor='start',
                      rotate=-90),
        ])
        return ''.join(parts)

    parts.append(f'<path d="M {x_dim:.3f},{y0:.3f} L {x_dim:.3f},{y1:.3f}" />')
    parts.append('</g>')
    parts.extend([
        _arrowhead(x_dim, y0, 0, y0 - y1),
        _arrowhead(x_dim, y1, 0, y1 - y0),
        _dim_text(x_dim - 1.2, (y0 + y1) / 2.0, text, rotate=-90),
    ])
    return ''.join(parts)


def _diameter_dimension(cx, cy, radius, text, angle_deg=45.0, reach=9.0):
    """Diameter dimension: leader off the circle, arrow on the circle
    pointing in, value on a short horizontal shelf."""
    angle = math.radians(angle_deg)
    ux, uy = math.cos(angle), math.sin(angle)
    on_x, on_y = cx + radius * ux, cy + radius * uy
    end_x, end_y = cx + (radius + reach) * ux, cy + (radius + reach) * uy
    shelf = 5.0 if ux >= 0 else -5.0
    return ''.join([
        f'<g fill="none" stroke="#000000" stroke-width="{WIDTH_THIN}">',
        f'<path d="M {on_x:.3f},{on_y:.3f} L {end_x:.3f},{end_y:.3f} '
        f'L {end_x + shelf:.3f},{end_y:.3f}" />',
        '</g>',
        _arrowhead(on_x, on_y, ux, uy),
        _dim_text(end_x + shelf * 0.5, end_y - 1.2, text,
                  anchor='middle'),
    ])


def _radius_dimension(cx, cy, radius, text, angle_deg=45.0, reach=7.0):
    """Radius dimension: one arrow, on the arc, pointing OUT from centre.

    The single arrow distinguishes a radius from a diameter at a glance -
    why R and ⌀ are not interchangeable even at the same number.
    """
    angle = math.radians(angle_deg)
    ux, uy = math.cos(angle), math.sin(angle)
    on_x, on_y = cx + radius * ux, cy + radius * uy
    end_x, end_y = cx + (radius + reach) * ux, cy + (radius + reach) * uy
    shelf = 4.5 if ux >= 0 else -4.5
    return ''.join([
        f'<g fill="none" stroke="#000000" stroke-width="{WIDTH_THIN}">',
        f'<path d="M {cx:.3f},{cy:.3f} L {end_x:.3f},{end_y:.3f} '
        f'L {end_x + shelf:.3f},{end_y:.3f}" />',
        '</g>',
        _arrowhead(on_x, on_y, ux, uy),
        _dim_text(end_x + shelf * 0.5, end_y - 1.2, text, anchor='middle'),
    ])


def _leader_note(x, y, text, dx=1.0, dy=-1.0, reach=8.0, anchor=None):
    """Arrow on a feature, elbow, horizontal shelf, text above the shelf.

    What every non-distance callout rides on - hole patterns, thread
    designations, chamfers. They differ only in the string.
    """
    length = math.hypot(dx, dy)
    if length < 1e-9:
        return ''
    ux, uy = dx / length, dy / length
    end_x, end_y = x + reach * ux, y + reach * uy
    shelf = 4.5 if ux >= 0 else -4.5
    if anchor is None:
        anchor = 'start' if ux >= 0 else 'end'
    text_x = end_x + (1.0 if ux >= 0 else -1.0)
    return ''.join([
        f'<g fill="none" stroke="#000000" stroke-width="{WIDTH_THIN}">',
        f'<path d="M {x:.3f},{y:.3f} L {end_x:.3f},{end_y:.3f} '
        f'L {end_x + shelf:.3f},{end_y:.3f}" />',
        '</g>',
        _arrowhead(x, y, -ux, -uy),
        _dim_text(text_x, end_y - 1.2, text, anchor=anchor),
    ])


def _cross_section(shape, plane_y=None):
    """The faces where the solid meets an XZ cutting plane through its axis.

    Longitudinal section for a rotational part: bores, keyways, hub
    recesses land on the cut face. Result is exactly planar (every vertex
    at y=0), so projecting drops a coordinate rather than approximating.
    Done here, not via DrawViewSection, which hands back no cut faces to
    hatch and a frame that lines up with nothing computed separately.
    """
    box = shape.BoundBox
    reach = max(box.XLength, box.ZLength) * 2.0 + 10.0

    # Cut through the PART's middle, not y=0. Turned parts straddle zero
    # so the two coincide, but a box housing built from a corner has y=0
    # at its outside wall - its "section" came out a solid rectangle, no
    # cavity. plane_y is explicit for assemblies: every body cut on the
    # SAME plane, else a bearing's balls each cut through their own centre.
    middle = box.Center.y if plane_y is None else plane_y

    plane = Part.makePlane(
        reach * 2, reach * 2,
        FreeCAD.Vector(box.Center.x - reach, middle, box.Center.z - reach),
        FreeCAD.Vector(0, 1, 0))
    cut = shape.common(plane)
    return [face for face in cut.Faces if face.Area > 1e-6]


def _cut_through_a_tooth(shape, teeth):
    """Section a toothed part where the plane crosses a TOOTH, not a gap.

    Whether the plane lands on a tooth or a gap is an accident of build -
    a 24-tooth gear sections through a tooth, an HTD5M pulley through a
    groove (teeth vanish). Turning half a pitch swaps them; the deeper cut
    (more material) is the one through the tooth.
    """
    best = _cross_section(shape)
    if not teeth or teeth < 3:
        return best

    best_area = sum(face.Area for face in best)
    turned = shape.copy()
    turned.rotate(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 0, 1),
                  180.0 / teeth)
    other = _cross_section(turned)
    if sum(face.Area for face in other) > best_area * 1.001:
        return other
    return best


def _tooth_count(values):
    """Tooth count from a part's parameters, if it has one."""
    for key in ('num_teeth', 'teeth'):
        value = values.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return int(value)
    return None


def _is_rolling_element(solid):
    """True for a ball - a body whose whole surface is spherical.

    Rolling elements are never hatched (same convention as shafts, bolts,
    keys): hatching a ball implies it's part of the ring it turns against.
    """
    faces = solid.Faces
    if not faces:
        return False
    return all(type(getattr(face, 'Surface', None)).__name__ == 'Sphere'
               for face in faces)


def _cross_section_bodies(shape):
    """Section a shape body by body: [(faces, hatch_angle_or_None), ...].

    One entry per body. For a bearing compound the hatch angle alternates
    (convention: adjacent components hatched in OPPOSITE directions) and
    rolling elements are marked not-hatched - the drawing-side reason
    bearings are built as compounds.
    """
    solids = shape.Solids
    if len(solids) <= 1:
        return [(_cross_section(shape), 45.0)]

    # One plane for the whole assembly, from its overall centre.
    plane_y = shape.BoundBox.Center.y

    groups = []
    hatched = 0
    for solid in solids:
        faces = _cross_section(solid, plane_y=plane_y)
        if not faces:
            continue                       # the plane misses this body
        if _is_rolling_element(solid):
            groups.append((faces, None))
        else:
            groups.append((faces, 45.0 if hatched % 2 == 0 else -45.0))
            hatched += 1
    return groups


def _symmetrise_section(faces):
    """Draw a toothed section as if the plane cut a tooth on BOTH sides.

    Even tooth counts already are symmetric. Odd ones aren't (a 19-tooth
    sprocket is 41.9 mm one way, 34.3 the other) - geometrically true but
    a reader reads a lopsided section as an error. Convention rotates
    teeth into the plane, so the deeper side is mirrored across the axis.
    """
    left = [face for face in faces if face.BoundBox.XMax <= 1e-6]
    right = [face for face in faces if face.BoundBox.XMin >= -1e-6]
    if not left or not right or len(left) + len(right) != len(faces):
        return faces          # something straddles the axis; leave alone

    left_reach = max(abs(face.BoundBox.XMin) for face in left)
    right_reach = max(face.BoundBox.XMax for face in right)
    if abs(left_reach - right_reach) <= 0.01 * max(left_reach, right_reach, 1e-9):
        return faces

    keep = left if left_reach > right_reach else right
    mirrored = [face.mirror(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(1, 0, 0))
                for face in keep]
    return list(keep) + mirrored


def _section_polygons(faces, samples=64):
    """Section faces as (u, v) polygons - outer boundary first, then holes.

    Exact: faces lie in XZ, so u=x, v=z, discarding only a zero.
    """
    polygons = []
    for face in faces:
        rings = []
        outer_hash = None
        try:
            outer_hash = face.OuterWire.hashCode()
        except Exception:
            pass
        for wire in face.Wires:
            # Discretise the WIRE, not each edge: wire.Edges is not in
            # connected order nor consistent direction, so hand-stitching
            # zigzags. Survived on convex outlines, broke on the box
            # housing's concave U (36 of 55 hatch lines ran through the
            # cavity - the scrambled boundary made even-odd meaningless).
            try:
                points = [(p.x, p.z) for p in wire.discretize(Number=samples)]
            except Exception:
                continue
            if len(points) < 3:
                continue
            is_outer = (outer_hash is not None
                        and wire.hashCode() == outer_hash)
            rings.append((is_outer, points))
        if not rings:
            continue
        outer = [pts for flag, pts in rings if flag] or [rings[0][1]]
        holes = [pts for flag, pts in rings if not flag]
        polygons.append((outer[0], holes))
    return polygons


def _hatch_lines(polygons, spacing, angle_deg=45.0, limit=None):
    """Hatch clipped to the section, ISO style: parallel lines at 45.

    Even-odd rule over every ring at once, so a bore/keyway punched
    through a face is left unhatched with no special case - a hole is just
    another boundary the scanline crosses.
    """
    edges = []
    for outer, holes in polygons:
        for ring in [outer] + list(holes):
            for index in range(len(ring)):
                edges.append((ring[index], ring[(index + 1) % len(ring)]))
    if not edges:
        return []

    angle = math.radians(angle_deg)
    along = (math.cos(angle), math.sin(angle))
    across = (-math.sin(angle), math.cos(angle))

    offsets = [px * across[0] + py * across[1]
               for edge in edges for px, py in edge]
    lowest, highest = min(offsets), max(offsets)

    lines = []
    steps = int((highest - lowest) / spacing) + 1
    for step in range(steps + 1):
        offset = lowest + step * spacing
        crossings = []
        for (x0, y0), (x1, y1) in edges:
            d0 = x0 * across[0] + y0 * across[1] - offset
            d1 = x1 * across[0] + y1 * across[1] - offset
            if (d0 > 0) == (d1 > 0):
                continue
            if abs(d1 - d0) < 1e-12:
                continue
            t = d0 / (d0 - d1)
            px = x0 + t * (x1 - x0)
            py = y0 + t * (y1 - y0)
            crossings.append(px * along[0] + py * along[1])

        crossings.sort()
        # Even-odd: inside between crossings 1-2, 3-4, and so on.
        for index in range(0, len(crossings) - 1, 2):
            start, end = crossings[index], crossings[index + 1]
            if end - start < spacing * 0.05:
                continue

            # Clip the run to |u| <= limit (u = radial coordinate).
            # Solved, not stepped: u is linear along the hatch line, so
            # crossings are exact and hatch stops ON the root circle.
            if limit is not None and abs(along[0]) > 1e-12:
                a = (limit - across[0] * offset) / along[0]
                b = (-limit - across[0] * offset) / along[0]
                low, high = (a, b) if a < b else (b, a)
                start, end = max(start, low), min(end, high)
                if end - start < spacing * 0.05:
                    continue

            lines.append((
                (along[0] * start + across[0] * offset,
                 along[1] * start + across[1] * offset),
                (along[0] * end + across[0] * offset,
                 along[1] * end + across[1] * offset),
            ))
    return lines


def _section_fragment(groups, scale, hatch_spacing_page=2.6, limit=None):
    """SVG for a section view: cut outline, then hatch inside it.

    Hatch spacing converted from page mm to model units so it prints the
    same at any drawing scale.
    """
    spacing = hatch_spacing_page / max(scale, 1e-9)
    outline = []
    hatch_paths = []

    for faces, angle in groups:
        polygons = _section_polygons(faces)
        if not polygons:
            continue

        for outer, holes in polygons:
            for ring in [outer] + list(holes):
                moves = ' '.join(
                    ('M' if i == 0 else 'L') + f' {x:.4f},{y:.4f}'
                    for i, (x, y) in enumerate(ring))
                outline.append(f'<path d="{moves} Z" />')

        # angle None means a rolling element: drawn, never hatched.
        if angle is None:
            continue
        for (x0, y0), (x1, y1) in _hatch_lines(polygons, spacing,
                                               angle_deg=angle, limit=limit):
            hatch_paths.append(
                f'<path d="M {x0:.4f},{y0:.4f} L {x1:.4f},{y1:.4f}" />')

    if not outline:
        return ''

    # The axis. ISO 128 wants a centre line on every axis of symmetry;
    # the projected views get theirs from _centre_marks, but a section
    # replaces the projection so never reaches it. Built in model
    # coordinates so the group transform scales it with everything else.
    axis = ''
    all_v = [y for faces, _ in groups for face in faces
             for vertex in face.Vertexes for y in (vertex.Point.z,)]
    if all_v:
        overshoot = 3.0 / max(scale, 1e-9)
        low, high = min(all_v) - overshoot, max(all_v) + overshoot
        dashes = ','.join(f'{float(part) / max(scale, 1e-9):.3f}'
                          for part in DASH_CENTRE.split(','))
        axis = (
            f'<g fill="none" stroke="#000000" '
            f'stroke-width="{WIDTH_CENTRE / max(scale, 1e-9):.4f}" '
            f'stroke-dasharray="{dashes}">'
            f'<path d="M 0,{low:.4f} L 0,{high:.4f}" /></g>'
        )

    return (
        f'<g fill="none" stroke="#000000" stroke-width="{WIDTH_VISIBLE}">'
        + ''.join(outline) + '</g>'
        + f'<g fill="none" stroke="#000000" stroke-width="{WIDTH_THIN}">'
        + ''.join(hatch_paths) + '</g>'
        + axis
    )


def _section_measure(groups):
    """(width, height, centre_u, centre_v) over every body's cut faces."""
    us, vs = [], []
    for face in [f for faces, _ in groups for f in faces]:
        box = face.BoundBox
        us.extend([box.XMin, box.XMax])
        vs.extend([box.ZMin, box.ZMax])
    if not us:
        return 0.0, 0.0, 0.0, 0.0
    return (max(us) - min(us), max(vs) - min(vs),
            (max(us) + min(us)) / 2.0, (max(vs) + min(vs)) / 2.0)


def _surface_finish(x, y, ra, machined=True, text_size=2.5, mirror=False):
    """ISO 1302 surface finish symbol: open V, a bar across it when
    material removal is required, Ra value on the tail.

    On the feature, not only the notes: general roughness covers
    everything unmarked, so "bore Ra 1.6" needs the symbol at the bore.
    """
    label = f"Ra {ra:g}"

    # ISO 1302 sizes the mark FROM the text (symbol ~2.9h tall for text
    # height h). Driving it the other way left the triangle a stray tick
    # next to floating text.
    s = text_size * 0.28
    tail = len(label) * text_size * 0.55 + 0.8

    # 'mirror' runs the whole mark to the LEFT of its apex. Needed where
    # the right side is taken - on a keyed bore the keyway owns the top
    # and the datum the bottom, and an unmirrored 12 mm tail crossed the bore.
    way = -1.0 if mirror else 1.0
    tail = way * tail

    apex_x, apex_y = x, y
    left_x, left_y = x - way * 3.0 * s, y - 5.2 * s
    right_x, right_y = x + way * 6.0 * s, y - 10.4 * s

    # class="finish-mark" is how a test finds the mark again: it used to
    # locate one by "Ra" text within 400 chars of a four-point path, and
    # _text_over_strokes broke that adjacency. Name it, don't guess.
    parts = [f'<g fill="none" stroke="#000000" stroke-width="{WIDTH_THIN}">',
             f'<path class="finish-mark" '
             f'd="M {left_x:.2f},{left_y:.2f} L {apex_x:.2f},{apex_y:.2f} '
             f'L {right_x:.2f},{right_y:.2f} L {right_x + tail:.2f},{right_y:.2f}" />']
    if machined:
        # Bar closes the V into a triangle: material removal REQUIRED
        # (open V permits any process).
        bar_y = left_y
        bar_x = apex_x + (bar_y - apex_y) / (right_y - apex_y) * (right_x - apex_x)
        parts.append(f'<path d="M {left_x:.2f},{bar_y:.2f} L {bar_x:.2f},{bar_y:.2f}" />')
    parts.append('</g>')

    # On the tail, reading from its start (ISO 1302). A mirrored tail runs
    # left, so its label hangs off the far end and is anchored there.
    anchor = 'end' if mirror else 'start'
    label_x = right_x + way * 0.6 * s
    label_y = right_y - 0.8 * s
    attr = f' text-anchor="{anchor}"' if mirror else ''
    parts.append(_text_mask(label_x, label_y, label, text_size, anchor))
    parts.append(
        f'<text x="{label_x:.2f}" y="{label_y:.2f}" '
        f'font-family="Arial" font-size="{text_size:.2f}" fill="#000000"'
        f'{attr}>{_escape(label)}</text>')
    return ''.join(parts)


def _datum_label(x, y, letter, size=1.0, downward=False):
    """ISO 1101 datum feature symbol - filled triangle and lettered box a
    control frame refers back to.

    (x, y) is the triangle's TIP, the point touching the feature.
    'downward' mirrors the symbol so the triangle points up from below and
    the box hangs clear underneath; without it, anchoring the tip on the
    bottom of a bore drew the triangle inside the hole.
    """
    s = size
    box = 4.4 * s

    if downward:
        # Triangle points UP from below; stem and box hang underneath.
        base_y = y + 2.8 * s
        stem_end = base_y + 4.0 * s
        box_y = stem_end
    else:
        # Triangle above the tip, box below it.
        base_y = y - 2.8 * s
        stem_end = y + 4.0 * s
        box_y = stem_end

    # Box is FILLED, not open, so what it sits on can't run through the
    # letter - same reasoning as the mask behind a dimension value.
    return ''.join([
        f'<g fill="none" stroke="#000000" stroke-width="{WIDTH_THIN}">',
        f'<path d="M {x:.2f},{base_y:.2f} L {x:.2f},{stem_end:.2f}" />',
        '</g>',
        f'<rect x="{x - box / 2:.2f}" y="{box_y:.2f}" '
        f'width="{box:.2f}" height="{box:.2f}" fill="#ffffff" '
        f'stroke="#000000" stroke-width="{WIDTH_THIN}" />',
        f'<polygon points="{x:.2f},{y:.2f} '
        f'{x - 1.6 * s:.2f},{base_y:.2f} '
        f'{x + 1.6 * s:.2f},{base_y:.2f}" fill="#000000" stroke="none" />',
        _dim_text(x, box_y + box - 1.1 * s, letter, anchor='middle'),
    ])


def _control_frame(x, y, characteristic, tolerance, datum, size=1.0):
    """ISO 1101 feature control frame: |characteristic|tolerance|datum|.

    Here it's circular runout of the teeth about the bore axis: a gear cut
    true but bored off-centre still runs out, and general tolerance is silent.
    """
    s = size
    height = 5.0 * s
    widths = [5.0 * s, 10.0 * s, 5.0 * s]
    # Filled white like the datum box - a symbol on the drawing, not a window.
    parts = [f'<g fill="#ffffff" stroke="#000000" stroke-width="{WIDTH_THIN}">']
    left = x
    for width in widths:
        parts.append(f'<rect x="{left:.2f}" y="{y:.2f}" '
                     f'width="{width:.2f}" height="{height:.2f}" />')
        left += width
    parts.append('</g>')

    middle_y = y + height - 1.5 * s
    parts.append(_dim_text(x + widths[0] / 2, middle_y, characteristic,
                           anchor='middle'))
    parts.append(_dim_text(x + widths[0] + widths[1] / 2, middle_y, tolerance,
                           anchor='middle'))
    parts.append(_dim_text(x + widths[0] + widths[1] + widths[2] / 2, middle_y,
                           datum, anchor='middle'))
    return ''.join(parts)


def _format_dimension(value):
    """Dimension values to one decimal, trailing zero dropped."""
    text = f"{value:.1f}"
    return text[:-2] if text.endswith('.0') else text


def _parameter_values(params):
    """Every number the part was built from, flattened.

    Tells a controlling diameter from an incidental one (a fillet-tangent
    circle, a chamfer edge). Software usually can't, which is why auto-
    dimensioning has a poor reputation; here a diameter matching a named
    parameter is one somebody chose.
    """
    found = set()

    def walk(value):
        if isinstance(value, bool):
            return
        if isinstance(value, (int, float)):
            found.add(round(float(value), 3))
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                walk(item)

    walk(params)
    return found


def _is_controlling(diameter, values, tolerance=0.05):
    return any(abs(diameter - value) <= tolerance for value in values)


def _fit_index(params, fits):
    """{rounded value: ISO 286 class} for parameters that have a fit.

    Keyed by VALUE, not name: a dimension is recovered from projected
    geometry, which knows a feature's size but not its parameter. A bore
    measured at 20.0 finds the H7 that bore_diameter declared.
    """
    if not fits:
        return {}
    index = {}
    for name, fit_class in fits.items():
        value = params.get(name)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            index[round(float(value), 3)] = fit_class
    return index


def _fit_for(value, index, tolerance=0.05):
    for known, fit_class in index.items():
        if abs(value - known) <= tolerance:
            return fit_class
    return None


def _match_circle(circles, value, as_diameter=True, tolerance=0.05):
    """The measured circle a scheme's diameter or radius refers to.

    Matched by SIZE (the renderer recovers circles from the projection,
    not their parameter). Closest match inside tolerance wins, so a bore
    and a counterbore 0.5 mm apart still resolve correctly.
    """
    best = None
    for centre, radius, _count, _closed in circles or []:
        measured = 2.0 * radius if as_diameter else radius
        delta = abs(measured - value)
        if delta <= tolerance and (best is None or delta < best[0]):
            best = (delta, centre, radius)
    return (best[1], best[2]) if best else None


def _unplaceable(scheme, circles_by_view):
    """Scheme entries whose feature is not on the view they name.

    Reported, not skipped: a dimension that silently fails to appear is
    the hardest fault to notice - the sheet looks finished.
    """
    missing = []
    for item in scheme:
        if item['kind'] not in ('diameter', 'radius'):
            continue
        circles = circles_by_view.get(item['view']) or []
        found = _match_circle(circles, item['value'],
                              as_diameter=(item['kind'] == 'diameter'))
        if found is None:
            missing.append(item)
    return missing


def _scheme_linear(item, frame, stack):
    """One scheme-declared distance, in page units."""
    if item['axis'] == 'u':
        if item.get('from_axis'):
            # From the centreline, not the left edge - a diameter across a
            # section, whose width is not a diameter nor half-width the axis.
            x0 = frame.middle_x + item['start'] * frame.scale
            x1 = frame.middle_x + item['end'] * frame.scale
        else:
            x0 = frame.from_min_u(item['start'])
            x1 = frame.from_min_u(item['end'])
        edge = item['edge'] if item['edge'] in ('bottom', 'top') else 'bottom'
        anchor = frame.bottom if edge == 'bottom' else frame.top
        y_dim = stack.next(edge)
        parts = [_horizontal_dimension(x0, x1, anchor, y_dim, item['text'])]

        # A bore dimensioned across the axis carries its datum/finish here.
        # ISO 5459 puts the datum triangle on the dimension line at the
        # left wall, in place of the arrowhead, when the datum feature is
        # the one being dimensioned.
        if item.get('datum'):
            below = (edge == 'bottom')
            parts.append(_datum_label(x0, y_dim, item['datum'], size=0.9,
                                      downward=below))
        if item.get('roughness'):
            # In the bore channel, the one empty part of a hatched section.
            # Above the section overflowed the sheet top on a pulley whose
            # bore opens near it; the channel is always within the part.
            half = item.get('diameter_value', 0.0) / 2.0 * frame.scale
            parts.append(_surface_finish(
                frame.middle_x - half, frame.middle_y,
                item['roughness'], text_size=1.9))
        return ''.join(parts)
    y0 = frame.from_min_v(item['start'])
    y1 = frame.from_min_v(item['end'])
    edge = item['edge'] if item['edge'] in ('left', 'right') else 'left'
    anchor = frame.left if edge == 'left' else frame.right
    return _vertical_dimension(y0, y1, anchor, stack.next(edge), item['text'])


def _scheme_dimensions(scheme, name, frame, stack, circles):
    """Render the entries of a scheme that belong to one view."""
    pieces = []
    angles = (45.0, 215.0, 135.0)
    circular_seen = 0
    for item in scheme:
        if item['view'] != name:
            continue
        kind = item['kind']

        if kind == 'linear':
            pieces.append(_scheme_linear(item, frame, stack))

        elif kind in ('diameter', 'radius'):
            found = _match_circle(circles, item['value'],
                                  as_diameter=(kind == 'diameter'))
            if found is None:
                continue          # reported by _unplaceable, not hidden
            (mx, my), measured = found
            page_x, page_y = frame.point(mx, my)
            angle = item.get('angle')
            if angle is None:
                angle = angles[circular_seen % len(angles)]
            circular_seen += 1
            draw = (_diameter_dimension if kind == 'diameter'
                    else _radius_dimension)
            pieces.append(draw(page_x, page_y, measured * frame.scale,
                               item['text'], angle_deg=angle))

            # A functional surface carries its finish and, if lettered, its
            # datum. Both sit OUTSIDE the circle on opposite sides; earlier
            # they landed inside, on top of the keyway and each other on a
            # keyed gear. Standoff never drops below a symbol's own height,
            # or a small bore at small scale pulls the two marks together.
            reach = max(measured * frame.scale, 6.0)
            if item.get('roughness'):
                # LEFT of the feature, tail running further left. The top
                # of a bore belongs to its keyway (DIN 6885 cuts +Y, up)
                # and the bottom to the datum; on top, it printed through
                # the V-belt pulley's keyway callout.
                pieces.append(_surface_finish(
                    page_x - reach, page_y,
                    item['roughness'], text_size=2.2, mirror=True))
            if item.get('datum'):
                # Triangle pointing up at the surface from below.
                pieces.append(_datum_label(page_x, page_y + reach,
                                           item['datum'], size=0.9,
                                           downward=True))

        elif kind == 'note':
            # 'from_axis' measures u from the centreline, not the left
            # edge - the only anchor that works on a section.
            if item.get('from_axis'):
                at_x = frame.middle_x + item['u'] * frame.scale
            else:
                at_x = frame.from_min_u(item['u'])
            at_y = frame.from_min_v(item['v'])
            towards = item.get('towards') or (1.0, -1.0)
            pieces.append(_leader_note(at_x, at_y, item['text'],
                                       dx=towards[0], dy=towards[1]))

        elif kind == 'bolt_circle':
            # Chain-dash circle at the PCD, centred on the view axis - the
            # holes sit on it but nothing in the projection draws it.
            r = item['diameter'] / 2.0 * frame.scale
            pieces.append(
                f'<g fill="none" stroke="#000000" '
                f'stroke-width="{WIDTH_CENTRE}" '
                f'stroke-dasharray="{DASH_CENTRE}">'
                f'<circle cx="{frame.middle_x:.3f}" cy="{frame.middle_y:.3f}" '
                f'r="{r:.3f}" /></g>')

    return pieces


def _view_dimensions(name, measurement, circles, cell, scale, is_round,
                     values=(), fit_index=None, runout=None,
                     sectioned=False, front_width=None,
                     projected_width=None, margin=None, scheme=None):
    """Dimensions for one view, in page coordinates.

    Restrained: overall extents plus the significant diameters. Every
    dimension is harder to read than the controlling few, and these parts
    are defined by their catalog parameters anyway.
    """
    if name == 'IsoView':
        return ''            # pictorial views are never dimensioned

    width, height, centre_x, centre_y = measurement
    if width <= 1e-6 or height <= 1e-6:
        return ''

    frame = _ViewFrame(measurement, cell, scale, margin)
    stack = _DimensionStack(frame)

    middle_x, middle_y = frame.middle_x, frame.middle_y
    half_w, half_h = frame.half_w, frame.half_h
    left, right = frame.left, frame.right
    top, bottom = frame.top, frame.bottom

    pieces = []
    fit_index = fit_index or {}

    # A part with a scheme is dimensioned entirely by it - the two must
    # not mix, or the generic pass restates half the scheme's diameters a
    # second time, elsewhere, with no guarantee the two agree.
    if scheme:
        pieces.extend(_scheme_dimensions(scheme, name, frame, stack, circles))

    # Overall width, below. On a turned part this IS the diameter, so it
    # gets the symbol (a bare "25" on a shaft is ambiguous). Dropped on a
    # round part's axial view where it repeats the front view's diameter -
    # but NOT when the front view is a section cut through a tooth gap
    # (narrower than the tip circle), where this view is the only one
    # carrying the diameter.
    same_as_front = (front_width is not None
                     and abs(front_width - width) < 0.01 * max(width, 1e-9))
    duplicate = is_round and name == 'TopView' and same_as_front

    # A section spans a real diameter only when the cut crosses the full
    # silhouette. A sprocket's plane lands in a tooth gap (76.1 across on
    # an 83.7 part) - not any diameter, so not dimensioned as one. The tip
    # circle is on the axial view and in the cutting data instead.
    partial_cut = (sectioned and name == 'FrontView' and is_round
                   and projected_width is not None
                   and abs(projected_width - width) > 0.01 * max(width, 1e-9))

    if not scheme and not duplicate and not partial_cut:
        width_text = _format_dimension(width)
        overall_fit = _fit_for(width, fit_index) if is_round else None
        if is_round:
            width_text = DIAMETER + width_text
        if overall_fit:
            width_text += ' ' + overall_fit
        pieces.append(_horizontal_dimension(left, right, bottom,
                                            stack.next('bottom'), width_text))

    # Overall height, left. Skipped on a round part's axial view where it
    # repeats the diameter. Relative tolerance, not exact: an odd-tooth
    # sprocket isn't perfectly symmetric, so width/height differ in the
    # third decimal and an exact test let a duplicate diameter through.
    same_both_ways = abs(width - height) < 0.005 * max(width, height, 1e-9)
    if not scheme and not (is_round and same_both_ways):
        pieces.append(_vertical_dimension(top, bottom, left,
                                          stack.next('left'),
                                          _format_dimension(height)))

    # A section must caption where it was cut, and the view it was cut
    # from must show the plane, or a reader can't tell which way it looks.
    if sectioned and name == 'FrontView':
        # Clear of the bottom edge's dimensions (floor 11.5 = the old
        # fixed value). stack.reach counts dim LINES, but a datum triangle
        # hangs its box ~10 mm below the innermost bore line - past the
        # reach - and the centred caption must clear it too, else 'A' and
        # 'SECTION A-A' overprint (measured: 1 mm apart on the gear).
        has_bottom_datum = bool(scheme) and any(
            item['kind'] == 'linear' and item.get('from_axis')
            and item['view'] == name
            and item.get('edge', 'bottom') == 'bottom'
            and item.get('datum')
            for item in scheme)
        datum_clearance = (DIM_FIRST + 10.1 + DIM_TEXT_SIZE + 1.5
                           if has_bottom_datum else 0.0)
        pieces.append(_dim_text(
            middle_x,
            bottom + max(stack.reach('bottom') + 3.0, datum_clearance, 11.5),
            'ŘEZ A-A / SECTION A-A', anchor='middle'))
    if sectioned and name == 'TopView':
        span = max(half_w, half_h) * 1.15
        pieces.append(
            f'<g fill="none" stroke="#000000" stroke-width="{WIDTH_CENTRE}" '
            f'stroke-dasharray="{DASH_CENTRE}">'
            f'<path d="M {middle_x - span:.2f},{middle_y:.2f} '
            f'L {middle_x + span:.2f},{middle_y:.2f}" /></g>')
        for side in (-1.0, 1.0):
            tip_x = middle_x + side * span
            pieces.append(_arrowhead(tip_x, middle_y + 4.0, 0, -1, size=2.6))
            pieces.append(
                f'<g fill="none" stroke="#000000" stroke-width="{WIDTH_THIN}">'
                f'<path d="M {tip_x:.2f},{middle_y:.2f} '
                f'L {tip_x:.2f},{middle_y + 4.0:.2f}" /></g>')
            pieces.append(_dim_text(tip_x + side * 3.5, middle_y + 8.0, 'A',
                                    anchor='middle'))

    if runout and name == 'TopView':
        pieces.append(_control_frame(
            middle_x + half_w * 0.30,
            bottom + max(stack.reach('bottom'), 8.5),
            '↗', str(runout), 'A', size=0.85))

    # Diameters: the largest bore/boss and the smallest (usually the shaft
    # bore, the one that matters for fit).
    if circles and not scheme:
        # radius*scale >= 1.0 mm still prints ~2 mm legible; the earlier
        # 2.0 dropped an 18 mm bolt hole from a 250 mm flange at 1:5.
        # Strict for the general pick (a lone arc is usually a fillet),
        # permissive for anything with a fit (it mates, so must be dimensioned).
        candidates = []
        for centre, radius, count, closed in circles:
            if radius * scale < 1.0 or abs(2.0 * radius - width) <= 0.01:
                continue
            fitted = _fit_for(2.0 * radius, fit_index) is not None
            if closed or count >= 3 or fitted:
                candidates.append((centre, radius))

        # Prefer diameters the part was specified with; fall back to all
        # so parts with computed features (a gear's tip/root circles) keep
        # their dimensions.
        controlling = [item for item in candidates
                       if _is_controlling(2.0 * item[1], values)]
        chosen = controlling or candidates

        # Anything with a fit is dimensioned regardless: it mates, so it
        # must be machined to a class. The gear's bore was being dropped
        # for its tip/root circles, which is backwards (tip is reference).
        must = [item for item in candidates
                if _fit_for(2.0 * item[1], fit_index)]

        picks = list(must)
        for item in chosen:
            if len(picks) >= 3:
                break
            if not any(abs(item[1] - kept[1]) < 1e-6 for kept in picks):
                picks.append(item)

        for index, ((mx, my), radius) in enumerate(picks):
            page_x, page_y = frame.point(mx, my)
            diameter = radius * 2.0
            text = DIAMETER + _format_dimension(diameter)
            fit_class = _fit_for(diameter, fit_index)
            if fit_class:
                # A mating feature can't fall back on ISO 2768 - without
                # its class a machinist has nothing to work to.
                text += ' ' + fit_class
            pieces.append(_diameter_dimension(
                page_x, page_y, radius * scale, text,
                angle_deg=(45.0, 215.0, 135.0)[index % 3]))

            if fit_class:
                # A fitted bore is a functional surface: its own roughness,
                # and it becomes the datum everything else is measured from.
                pieces.append(_surface_finish(
                    page_x + radius * scale * 0.7,
                    page_y + radius * scale * 0.7,
                    standards.roughness('bore'), text_size=2.2))
                pieces.append(_datum_label(
                    page_x, page_y + radius * scale, 'A', size=0.9))

    return ''.join(pieces)


def _centre_marks(edges, overshoot=2.0, limit=12):
    """Centre marks on circular features (ISO 128: every circle and axis
    of symmetry).

    Which circles qualify takes care: "every circular edge" marks each
    tooth fillet (50 spurious crosses on a gear); "only closed circles"
    marks nothing (a gear's bore and tip circle are interrupted - measured
    146 circular edges, none closed). So: a full circle OR enough separate
    arcs sharing a centre to make an axis (fillets come in ones/twos, a
    tip circle in dozens).
    """
    circles = _circle_groups(edges)
    if not circles:
        return ''

    # Biggest first, so trimming keeps the significant axes.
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
    """Bring TechDraw's SVG down to the ISO 128 visible-outline weight.

    It emits a flat 0.7 for everything, leaving no room for the outline to
    stand out from the annotation.
    """
    return re.sub(r'stroke-width="[^"]*"', f'stroke-width="{WIDTH_VISIBLE}"',
                  fragment)


def _projection_symbol(x, y, scale=1.0):
    """First-angle projection symbol - the truncated cone from both ends.

    Mandatory, not decorative: without a declared convention a drawing is
    ambiguous about which side every view belongs on.
    """
    s = scale
    return (
        f'<g transform="translate({x:g},{y:g}) scale({s:g})" fill="none" '
        f'stroke="#000000" stroke-width="{WIDTH_THIN}">'
        # Small and large end circles, seen from the left.
        f'<circle cx="4" cy="0" r="2.2" /><circle cx="4" cy="0" r="4" />'
        # The cone in section, to the right.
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
    """True projected size of a view, as (width, height, centre_x, centre_y) mm.

    Measured off the projected edges, not the solid's bounding box, so
    exact for the isometric too. This is MODEL size: view.Scale does not
    appear (it only affects FreeCAD's on-screen render; getVisibleEdges
    and viewPartAsSvg return unscaled coords, verified at 0.5/1.0/2.0).
    _svg_sheet applies the scale itself in the group transform.
    """
    edges = view.getVisibleEdges()
    if not edges:
        return 0.0, 0.0, 0.0, 0.0
    box = Part.makeCompound(edges).BoundBox
    return (box.XLength, box.YLength,
            (box.XMin + box.XMax) / 2.0, (box.YMin + box.YMax) / 2.0)


def _drawing_area(cell, margin=None):
    """The part of a cell the geometry may occupy, after reserving room
    along the left and bottom edges for that view's dimensions.

    'margin' lets a chained-dimension part reserve more than the single-
    line default. It must be identical for a given view across
    _drawing_area, _area_centre and _fit_scale, or the geometry is centred
    on one rectangle and scaled to fit another.
    """
    x, y, width, height = cell
    left, bottom = _split_margin(margin)
    return (x + left, y, width - left, height - bottom)


def _area_centre(cell, margin=None):
    x, y, width, height = _drawing_area(cell, margin)
    return x + width / 2.0, y + height / 2.0


def _layout_cells(measurements, with_table=False, margins=None, dense=False):
    """Split the left column between front and top views in proportion to
    each one's actual height.

    Fixed halves waste the sheet: a sprocket's 84 mm top view squeezed
    into 70 mm forces 1:2 while its 22 mm front view leaves 48 mm empty.
    Proportional sharing lets both reach the same, far larger scale.

    'dense' gives the orthographic views the isometric's column too and
    drops the isometric - a heavily dimensioned part needs room more than
    a picture nobody measures off.
    """
    column_x, column_y, column_w, column_h = LEFT_COLUMN
    if dense:
        # Out to the isometric column's right edge, or to the cutting-data
        # table if the part has one.
        right_edge = ISO_COLUMN[0] + ISO_COLUMN[2]
        if with_table:
            right_edge = min(right_edge, TABLE_BOX[0] - ROW_GAP)
        column_w = right_edge - column_x

    front_h = max(measurements.get('FrontView', (0, 0, 0, 0))[1], 1e-9)
    top_h = max(measurements.get('TopView', (0, 0, 0, 0))[1], 1e-9)

    available = column_h - ROW_GAP

    # Only the BOTTOM component of each margin eats into column height;
    # the left component shifts views sideways, irrelevant to the split.
    margins = margins or {}
    front_margin = _split_margin(margins.get('FrontView'))[1]
    top_margin = _split_margin(margins.get('TopView'))[1]

    # Split so both views reach the SAME usable height per unit of
    # geometry. Dividing raw height proportionally fails - the margin is a
    # bigger bite out of the short row. Solving
    #   (front - Mf) / h_front == (top - Mt) / h_top,  front + top == A
    # gives the split below, and both views reach the same scale.
    usable_total = available - front_margin - top_margin
    if usable_total > 0:
        per_unit = usable_total / (front_h + top_h)
        share = front_margin + per_unit * front_h
    else:
        share = available / 2.0

    # Neither row may collapse: even a flat view needs room for its dimensions.
    share = max(MIN_ROW, min(available - MIN_ROW, share))

    cells = {
        'FrontView': (column_x, column_y, column_w, share),
        'TopView': (column_x, column_y + share + ROW_GAP,
                    column_w, available - share),
    }
    if not dense:
        iso = ISO_COLUMN
        if with_table:
            iso = (ISO_COLUMN[0], 90.0, ISO_COLUMN[2], 62.0)
        cells['IsoView'] = iso
    return cells


def _fit_scale(measurements, cells=None, margins=None):
    """Largest preferred scale at which every view still fits its cell.

    One scale for the whole sheet - views at different scales can't be
    compared, which is the point of a multi-view drawing.
    """
    cells = cells or VIEW_CELLS
    margins = margins or {}
    limit = None
    for name, (width, height, _, _) in measurements.items():
        # The isometric is pictorial and gets its own scale, not allowed
        # to shrink the measured views. With a cutting-data table its cell
        # is small and held the gear to 1:1 when the ortho views fit 1.5:1.
        if name == 'IsoView' or name not in cells:
            continue
        _, _, usable_w, usable_h = _drawing_area(cells[name],
                                                 margins.get(name))
        if width > 1e-9:
            limit = min(limit if limit is not None else 1e9, usable_w / width)
        if height > 1e-9:
            limit = min(limit if limit is not None else 1e9, usable_h / height)
    if limit is None:
        return 1.0, '1:1'

    for value, label in PREFERRED_SCALES:
        if value <= limit:
            return value, label
    return limit, f"1:{round(1 / limit)}"


def _svg_sheet(template_text, placed, lines, scale,
               cells=None, table_rows=None,
               is_round=False, values=(), scales=None, fields=None,
               fit_index=None, runout=None, sectioned=False,
               front_width=None, projected_width=None, margins=None,
               scheme=None):
    """Drop the projected views and annotation into the template.

    Each view is transformed so its measured centre lands on its cell
    centre. The scale's y component is negative because TechDraw projects
    Y up and SVG runs it down - without the flip every view is mirrored.
    """
    cells = cells or VIEW_CELLS
    margins = margins or {}
    body = []
    for entry in placed:
        name, fragment, measurement = entry[0], entry[1], entry[2]
        circles = entry[3] if len(entry) > 3 else {}
        _, _, centre_x, centre_y = measurement

        view_scale = scales.get(name, scale) if scales else scale
        middle_x, middle_y = _area_centre(cells[name], margins.get(name))
        offset_x = middle_x - centre_x * view_scale
        offset_y = middle_y + centre_y * view_scale
        body.append(
            f'<g transform="translate({offset_x:.4f},{offset_y:.4f}) '
            f'scale({view_scale:.6f},{-view_scale:.6f})">{fragment}</g>'
        )

        # Dimensions go OUTSIDE that group, in page units, so text and
        # arrowheads keep their size at any drawing scale.
        dims = _view_dimensions(name, measurement, circles, cells[name],
                                scale, is_round, values, fit_index, runout,
                                sectioned, front_width, projected_width,
                                margin=margins.get(name), scheme=scheme)
        if dims:
            body.append(f'<g>{_text_over_strokes(dims)}</g>')

    note_x, note_y, note_w, note_h = NOTE_BLOCK
    leading = 3.3
    room = int(note_h // leading)

    # Clip to box width as well as height: an overrunning note doesn't
    # wrap, it runs across the sheet into the title block.
    font = 2.6
    columns = max(int(note_w / (font * 0.55)), 8)
    lines = [line if len(line) <= columns else line[:columns - 1] + '…'
             for line in lines]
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

    # General roughness is a NOTE, written in the template's {{ROUGHNESS}}
    # line. Drawn as a floating ISO 1302 mark it read as a stray tick -
    # structurally, its label sits ~7 mm above the apex it's placed by, so
    # it aligned with the note line above its caption. A finish mark needs
    # a surface, and this one applies to everything unmarked, so: words.

    sheet = _fill_template(template_text, fields or {})

    insert_at = sheet.rfind('</svg>')
    if insert_at < 0:
        raise ValueError("Template is not valid SVG - no closing </svg>")
    return sheet[:insert_at] + '\n'.join(body) + '\n' + sheet[insert_at:]


def create_drawing(shape, part_type, params, output_dir,
                   material="Steel", thread_note=None, template=None,
                   close_document=True, table_rows=None, title=None,
                   drawn_by=None, approved_by='', company=None,
                   revision='A', issue_date=None, fits=None, runout=None,
                   section=False, hatch_limit=None, dim_depth=None,
                   dense=None, scheme=None):
    """Build a drawing of 'shape' and write it out as SVG and DXF.

    Returns {'svg': path, 'dxf': path, ...}. Raises on failure rather than
    returning something falsy. No Gui import - runs in LabVIEW's interpreter.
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

        if scheme:
            scheme = drawing_schemes.validate(scheme)

        # Reserve each view's left and bottom edges separately (left for
        # dimensions stacking up its side, bottom for those along its
        # foot). Declared up front because the reservation sets the scale,
        # which places the geometry - too late once the dimensions exist.
        # A schemeless view reserves DIM_MARGIN both ways, as before.
        edge_depth = (drawing_schemes.depth_by_edge(scheme) if scheme else {})

        def _reserve(view):
            if dim_depth and view in dim_depth:
                deep = dim_depth[view]
                return _margin_for(deep), _margin_for(deep)
            left = _margin_for(max(edge_depth.get((view, 'left'), 0), 1))
            bottom = _margin_for(max(edge_depth.get((view, 'bottom'), 0), 1))
            return left, bottom

        margins = {name: _reserve(name) for name in ('FrontView', 'TopView')}

        # Front and top share a vertical centreline (first-angle: top sits
        # below front, features project straight down). The LEFT margin
        # sets that line, so they share the larger. Only the left -
        # sharing the bottom shrank the quieter view enough to drop a step.
        shared_left = max(margins['FrontView'][0], margins['TopView'][0])
        margins['FrontView'] = (shared_left, margins['FrontView'][1])
        margins['TopView'] = (shared_left, margins['TopView'][1])

        # All three are always projected, even if the isometric is later
        # dropped: that decision needs the measurements, and an unmade
        # view can't be measured.
        #
        # FrontView Direction is (0,1,0) - looking from -Y. Do NOT use
        # (0,-1,0): it's a mirrored projection (+X right, +Z DOWNWARD),
        # neither view a viewer can stand in. It shipped every unsectioned
        # part upside down and disagreed with the section views (built in
        # model (x,z), right way up). Symmetric check shapes (a box, a
        # 30/45/30 shaft) can't tell one end from the other, so it slipped.
        directions = [
            ('FrontView', FreeCAD.Vector(0, 1, 0)),
            ('TopView', FreeCAD.Vector(0, 0, -1)),
            ('IsoView', FreeCAD.Vector(1, -1, 1)),
        ]

        # addView first, X/Y only afterwards: TechDraw silently discards
        # coordinates set before the view is on the page.
        views = {}
        for name, direction in directions:
            view = doc.addObject('TechDraw::DrawViewPart', name)
            view.Source = [part_obj]
            view.Direction = direction
            page.addView(view)
            # Hidden detail on the orthographic views, off by default
            # (which is why bores weren't on the sheet). Off for the iso,
            # where dashes through a pictorial view only add noise.
            if 'HardHidden' in view.PropertiesList and name != 'IsoView':
                view.HardHidden = True
            views[name] = view

        doc.recompute()

        # Measure first, then lay out. Fixed coordinates + view.Scale never
        # fit - anything bigger than a bolt overlapped or ran off the sheet.
        measurements = {name: _measure(view) for name, view in views.items()}
        projected = dict(measurements)

        # A sectioned part measures its front view off the real cut face
        # rather than off the outside silhouette.
        section_faces = None
        if section:
            if hatch_limit:
                # Toothed: cut through a tooth, rotated into the plane so
                # the section is symmetric.
                faces = _cut_through_a_tooth(shape, _tooth_count(params))
                section_faces = [(_symmetrise_section(faces), 45.0)]
            else:
                section_faces = _cross_section_bodies(shape)
            if not any(faces for faces, _ in section_faces):
                section_faces = None
        if section_faces:
            measurements['FrontView'] = _section_measure(section_faces)

        # Whether to merge the isometric's column into the ortho views is
        # decided by trying it, not counting dimensions. Counting was wrong:
        # the merged column is WIDER not taller, so it only helps a width-
        # limited part - a 25x105 shaft trips any dimension threshold but
        # gains nothing. So keep the iso unless dropping it buys a bigger drawing.
        if dense is None:
            trial = {name: _layout_cells(measurements, bool(table_rows),
                                         margins, dense=option)
                     for name, option in (('normal', False), ('dense', True))}
            normal_scale, _ = _fit_scale(measurements, trial['normal'], margins)
            dense_scale, _ = _fit_scale(measurements, trial['dense'], margins)
            dense = dense_scale > normal_scale * 1.001

        cells = _layout_cells(measurements, with_table=bool(table_rows),
                              margins=margins, dense=dense)
        scale, scale_label = _fit_scale(measurements, cells, margins)

        # A dropped isometric is dropped everywhere downstream, not just
        # from the layout - not placed, measured, or scaled.
        if dense:
            views.pop('IsoView', None)
            measurements.pop('IsoView', None)
            projected.pop('IsoView', None)
            directions = [item for item in directions if item[0] != 'IsoView']

        # Isometric fits its own cell but never larger than the views it
        # illustrates - a bigger pictorial reads as the more important one.
        scales = {}
        if 'IsoView' in cells and 'IsoView' in measurements:
            iso_w, iso_h, _, _ = measurements['IsoView']
            _, _, iso_room_w, iso_room_h = _drawing_area(cells['IsoView'])
            iso_scale = scale
            if iso_w > 1e-9 and iso_h > 1e-9:
                iso_scale = min(scale, iso_room_w / iso_w, iso_room_h / iso_h)
            scales['IsoView'] = iso_scale

        # Set X/Y/Scale: they do nothing for these exports, but make the
        # page look right if the .FCStd is ever opened in the FreeCAD GUI.
        page_height_local = page_height
        for name, view in views.items():
            cell_x, cell_y, cell_w, cell_h = cells[name]
            view.X = cell_x + cell_w / 2.0
            view.Y = page_height_local - (cell_y + cell_h / 2.0)
            view.Scale = scale

        # NO recompute here, deliberately. Setting .Scale marks views dirty
        # and a recompute would re-run hidden-line removal a SECOND time -
        # the entire cost of a gear sheet (measured: 15.3s HLR, doubled).
        # X/Y/Scale don't affect the exports (DXF is 1:1, viewPartAsSvg
        # reads the earlier recompute, we scale the SVG in _svg_sheet), so
        # dropping it leaves SVG and DXF byte-identical. A caller that saves
        # the .FCStd should recompute there, not on this hot path.
        base = os.path.join(output_dir, f"drawing_{part_type}")
        dxf_path = base + '.dxf'
        svg_path = base + '.svg'

        # DXF stays at 1:1 model size (what a CAD/CAM import wants); only
        # the SVG sheet is scaled to fit paper.
        TechDraw.writeDXFPage(page, dxf_path)

        placed = []
        omitted = {}
        circle_groups = {}
        for name, _ in directions:
            view = views[name]

            if name == 'FrontView' and section_faces:
                # Hatched cut face instead of the outside view; nothing
                # hidden on a section, so no dashed lines.
                placed.append((name, _section_fragment(section_faces, scale,
                                                       limit=hatch_limit),
                               measurements[name], []))
                continue

            visible = _restyle_visible(TechDraw.viewPartAsSvg(view))

            # Hidden edges have to be drawn by hand: viewPartAsSvg omits
            # them even with HardHidden on.
            hidden = ''
            if name != 'IsoView':
                try:
                    edges = view.getHiddenEdges()
                    # Past a density limit hidden lines obscure rather than
                    # inform (a spur gear front view has 275, a grey smear).
                    # Noted on the sheet, not silently dropped - real gear
                    # drawings use a section instead.
                    if len(edges) > HIDDEN_EDGE_LIMIT:
                        omitted[name] = len(edges)
                    else:
                        hidden = _edges_as_paths(edges, WIDTH_HIDDEN, DASH_HIDDEN)
                except Exception:
                    hidden = ''

            centres = ''
            if name != 'IsoView':
                try:
                    circle_groups[name] = _circle_radii(view.getVisibleEdges())
                    centres = _centre_marks(view.getVisibleEdges())
                except Exception:
                    centres = ''

            placed.append((name, visible + hidden + centres,
                           measurements[name], circle_groups.get(name, {})))

        # A turned part shows its diameter as the front view's width (so
        # that dimension needs the ⌀ symbol). Detected by the top view
        # being as wide as tall and matching the front width. Judged on
        # the PROJECTED front view, not the section: a cut through a tooth
        # gap is narrower than the tip circle, so a sectioned sprocket
        # would otherwise stop counting as round.
        front_w = projected['FrontView'][0]
        top_w, top_h = measurements['TopView'][0], measurements['TopView'][1]
        is_round = (abs(top_w - top_h) < 0.05 * max(top_w, 1e-9)
                    and abs(top_w - front_w) < 0.05 * max(front_w, 1e-9))

        notes = [f"{name}: {count} hidden edges omitted"
                 for name, count in omitted.items()]

        # A scheme entry whose feature is not on its named view can't be
        # drawn. Noted on the sheet, not dropped - a silent miss leaves a
        # drawing that looks finished.
        if scheme:
            for item in _unplaceable(scheme, circle_groups):
                notes.append(f"{item['text']} not placed on {item['view']}")
        # Title block. DATE is the issue day (the old template baked one in,
        # so every sheet claimed the same). Mass from volume x density.
        issued = issue_date or datetime.date.today().strftime('%d.%m.%Y')
        fields = {
            'TITLE': title or part_type,
            'DRAWING_NO': _drawing_number(part_type),
            'DRAWN_BY': DEFAULT_DRAWN_BY if drawn_by is None else drawn_by,
            'DATE': issued,
            'APPROVED_BY': approved_by,
            'APPROVED_DATE': issued if approved_by else '',
            'MATERIAL': material,
            'MASS': standards.format_mass(shape.Volume, material),
            'SCALE': scale_label,
            'SHEET': '1 / 1',
            'COMPANY': DEFAULT_COMPANY if company is None else company,
            'FORMAT': 'A4',
            'REV': revision,
            'TOLERANCE': GENERAL_TOLERANCE,
            'ROUGHNESS': f"Ra {standards.roughness('general'):g}",
        }

        lines = _parameter_lines(part_type, params, material, thread_note,
                                 scale_label=scale_label, notes=notes,
                                 include_params=False)
        with open(svg_path, 'w', encoding='utf-8') as handle:
            handle.write(_svg_sheet(
                template_text, placed, lines, scale,
                cells=cells, table_rows=table_rows, is_round=is_round,
                values=_parameter_values(params), scales=scales,
                fields=fields, fit_index=_fit_index(params, fits),
                runout=runout, sectioned=bool(section_faces),
                front_width=measurements['FrontView'][0],
                projected_width=projected['FrontView'][0],
                margins=margins, scheme=scheme))

        return {'svg': svg_path, 'dxf': dxf_path, 'scale': scale_label,
                'fields': fields}
    finally:
        if close_document:
            FreeCAD.closeDocument(doc.Name)
