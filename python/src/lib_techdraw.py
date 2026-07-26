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

import math
import datetime
import os
import re

import FreeCAD
import Part
import TechDraw

import standards
import drawing_schemes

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
# The front and top views share the left column, stacked. How the height
# is split between them is worked out per part rather than fixed at half
# each - see _layout_cells.
LEFT_COLUMN = (24.0, 14.0, 136.0, 138.0)
ISO_COLUMN = (164.0, 14.0, 119.0, 138.0)
ROW_GAP = 4.0
MIN_ROW = 26.0

# Reserved along the left and bottom edge of every cell for that view's
# dimensions. An absolute margin, not a percentage: a dimension line and
# its text need about the same 11 mm whether the cell is 30 mm tall or
# 110, so scaling the allowance with the cell just wastes the big ones.
#
# This is the margin for ONE dimension line. A part carrying a chain of
# them needs more, which is what _margin_for works out - see the note
# there about why the reservation has to be made before anything is
# drawn.
DIM_MARGIN = 11.0

# The first dimension line sits this far off the geometry, and each
# further one on the same edge steps out by this much again.
#
# ISO 129-1 asks for the first line at least 10 mm off the outline and
# at least 7 between the rest. The earlier 5.5/5.5 was tighter than that
# and it read as cramped - dimension lines almost touching the part and
# each other. 10/8 is the standard spacing, and there was room for it:
# the sheets were only half filled, so the wider margin comes out of
# dead space rather than out of the drawing scale.
DIM_FIRST = 5.5
DIM_STEP = 7.0

# Below this span there is no room between the extension lines for two
# arrowheads and a number, so the arrows go outside pointing in. Two
# 2 mm arrowheads plus a little air.
DIM_MIN_INSIDE = 6.0

# Fallback only; the real cells come from _layout_cells per part.
VIEW_CELLS = {
    'FrontView': (24.0, 14.0, 136.0, 70.0),
    'TopView': (24.0, 86.0, 136.0, 70.0),
    'IsoView': (164.0, 14.0, 119.0, 142.0),
}

# Free strip to the LEFT of the title block, which is where a drawing
# conventionally carries its notes.
NOTE_BLOCK = (26.0, 182.0, 78.0, 16.0)

# Where the cutting-data table sits when a part has one.
TABLE_BOX = (196.0, 16.0, 87.0, 66.0)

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

# Dimension text stays this size in PAGE millimetres whatever the view
# is scaled to. A 1:5 drawing with fifth-size numerals is unreadable.
DIM_TEXT_SIZE = 3.0
DIAMETER = '⌀'

# Drawing scales, largest first, so the title block can state an honest
# ratio instead of "0.836:1".
#
# ISO 5455's preferred series is 1, 2, 5 per decade, but it permits the
# intermediates and they are worth having: with 1:2 and 1:5 as the only
# neighbours, a part that just misses 1:2 drops to 1:5 and gets drawn at
# forty per cent of the size that would have fitted. The intermediates
# hold the loss to about twenty per cent.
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

# Fields the template may ask for. A placeholder with no value is blanked
# rather than left showing its own name - a sheet reading "{{MASS}}" is
# worse than one with an empty mass box.
TITLE_BLOCK_FIELDS = (
    'TITLE', 'DRAWING_NO', 'DRAWN_BY', 'DATE', 'APPROVED_BY',
    'APPROVED_DATE', 'MATERIAL', 'MASS', 'SCALE', 'SHEET', 'COMPANY',
    'FORMAT', 'REV', 'TOLERANCE', 'ROUGHNESS',
)

GENERAL_TOLERANCE = 'ISO 2768-mK'


def _drawing_number(part_type):
    """
    A drawing number from the part id: SPUR-GEAR, STEPPED-SHAFT.

    Deliberately derived rather than counted. A sequential number would
    need state kept between runs, and two people generating the same part
    would get different numbers for the same drawing.
    """
    return str(part_type).upper().replace('_', '-')


def _fill_template(template_text, values):
    """
    Substitute every {{PLACEHOLDER}} in the template.

    Replaces the old approach of string-matching the literal text that
    happened to be in the template - looking for '>1:1<' to find the
    scale field worked only until somebody edited the template, and it
    silently did nothing when they did.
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
        # A stepped shaft's steps, for instance: [(20.0, 30.0), ...]
        return ', '.join(_format_value(item) for item in value)
    if isinstance(value, dict):
        return ' '.join(f"{k}={_format_value(v)}" for k, v in value.items())
    return str(value)


def _parameter_lines(part_type, params, material, thread_note,
                     scale_label=None, notes=(), include_params=False):
    """
    The note block, most important first.

    No parameter dump. The block used to end with a list of
    "step1_diameter = 20" lines, which is not something a drawing
    carries - a drawing DIMENSIONS its parameters - and it overflowed:
    the V-belt pulley's ran off the end with "... 6 more", so the sheet
    was hiding numbers rather than stating them.

    That list was worth keeping only while parts had no dimension scheme
    and the sheet genuinely could not show where the numbers went. All
    sixteen carry one now, and everything the dump used to hold is
    either a dimension, a cutting-data row, or a relief the part's own
    standard specifies - checked parameter by parameter across the whole
    catalog. 'include_params' stays for anything that wants the old
    behaviour back.

    Order still matters for what remains: a note saying hidden detail
    was omitted has to survive, so notes come first.
    """
    # Part, material and scale live in the title block now, so repeating
    # them here just crowds a box that only holds about five lines.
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


def _circle_groups(edges):
    """
    Circular features worth annotating, as {(centre_x, centre_y): radius}.

    Shared by the centre marks and the diameter dimensions so the two can
    never disagree about what counts as a feature. See _centre_marks for
    why the rule is "closed, or three arcs sharing a centre".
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
    """
    Distinct circular features as [(centre, radius), ...], largest first.

    Deliberately NOT _circle_groups. That one keys by centre and keeps
    the largest radius there, which is right for centre marks - one mark
    per axis - and useless for diameters: every concentric circle on a
    turned part shares the axis, so a shaft's bore, its steps and its
    outside diameter all collapsed into a single entry and only one
    diameter could ever be dimensioned.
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

    # Everything is returned with its arc count; the caller decides how
    # strict to be. A bore broken by a keyway is one or two arcs, so a
    # blanket "closed, or three arcs" rule drops the single most
    # important feature on a keyed gear.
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


# White space kept around a label when the drawing is masked out from
# behind it. Small: the point is to break the line, not to punch a hole.
TEXT_MASK_PAD = 0.35


def _text_mask(x, y, text, size, anchor='middle', rotate=None, pad=TEXT_MASK_PAD):
    """
    An opaque patch the size of 'text', to be painted just before it.

    This is how a drawing is meant to handle a line running behind a
    number: the LINE gives way, not the number. ISO 129 has dimension
    text sit in a break in its own dimension line, and every CAD package
    extends the same idea to whatever else happens to pass underneath.

    Moving the text instead only works when there is somewhere better to
    put it, and often there is not - a bore diameter belongs at the bore,
    which on a sectioned part is exactly where the geometry is densest.
    Chasing those labels around the sheet trades a legible number in the
    right place for a legible number in the wrong one.

    Sized from the shared metric in drawing_schemes, so the patch and the
    collision test measure the same string the same way.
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


# A masking rect and the label it belongs to, as _text_mask and
# _dim_text emit them. Matched so both can be lifted out together and
# re-laid over the strokes - see _text_over_strokes.
_MASK_OR_LABEL = re.compile(
    r'<rect [^>]*fill="#ffffff"[^>]*stroke="none"[^>]*/>'
    r'|<text [^>]*>[^<]*</text>')


def _text_over_strokes(fragment):
    """
    Move every label in a view's annotation to the end of it.

    The mask only clears what is painted BEFORE a label, and geometry
    always is - it goes down in its own group first. Dimension strokes do
    not: they are emitted per dimension, interleaved with the text, so
    the leader belonging to the seventh dimension lands on top of the
    third one's number. Measured across the sheets, ten labels were
    struck this way - three on the stepped shaft, and the datum letter on
    every geared part.

    No amount of masking fixes that, because the stroke is simply later.
    So the strokes are laid down first and the labels go over all of
    them, which is the order a draughtsman works in anyway.

    Relative order among the labels is preserved, so each mask still sits
    directly under its own text and cannot swallow the previous one -
    and in any case the pair detector holds neighbouring labels a
    millimetre apart, against a mask that reaches 0.35 mm past its text.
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
    """
    Where a view's model coordinates land on the page.

    Every dimension needs this mapping, and until now each one rebuilt it
    inline from (measurement, cell, scale). That was survivable while the
    only dimensions were the overall extents, which need nothing but the
    four edges. It stops being survivable the moment a dimension has to
    point at a FEATURE - the shoulder 47 mm along a shaft, the bolt
    circle - because that means going from a model coordinate to a page
    coordinate, and there was no one place that knew how.

    Y is flipped: TechDraw projects with Y running up, SVG runs it down.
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

        # Projected extents, in model millimetres. A scheme places
        # features as offsets from these rather than by naming a model
        # coordinate, because the projection has already been re-centred
        # on the solid's bounding box and the absolute position is gone.
        self.u_min = centre_x - width / 2.0
        self.u_max = centre_x + width / 2.0
        self.v_min = centre_y - height / 2.0
        self.v_max = centre_y + height / 2.0

    def from_min_u(self, offset):
        """Page x of a point 'offset' mm from the view's left-hand edge."""
        return self.x(self.u_min + offset)

    def from_min_v(self, offset):
        """
        Page y of a point 'offset' mm along the view's vertical axis,
        measured from its BOTTOM on the page.

        Projected v increases with the model axis and y() then flips it
        for SVG, so offset 0 is the bottom of the view and it counts
        upwards - which is how somebody reading a shaft thinks about it.
        """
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
    """
    Hands out dimension-line positions on the four edges of a view.

    A part with one dimension per edge can hardcode "5.5 mm below the
    geometry". A part with a chain of them cannot: the second has to
    clear the first, the third has to clear the second, and whoever adds
    the fourth should not have to know what the other three did. So the
    edge is asked for its next free line instead.

    'reach' reports how far the lines now extend past the geometry, which
    is what tells the layout how much margin the view actually needed.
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
    """
    Room to reserve along a cell edge carrying 'depth' dimension lines.

    The reservation has to happen BEFORE anything is drawn, because it
    comes out of the drawing area, which sets the scale, which decides
    where the geometry lands. So it is computed from the number of
    dimensions the part intends to place rather than measured afterwards.

    depth=1 gives back exactly DIM_MARGIN, so a part that has not
    declared a scheme lays out precisely as it always did.
    """
    if depth <= 0:
        return 0.0
    return DIM_FIRST + (depth - 1) * DIM_STEP + DIM_TEXT_SIZE + 2.5


def _split_margin(margin):
    """
    A view's reservation as (left, bottom), in millimetres.

    The two edges are independent and were being conflated into one
    number, which is what wrecked view alignment. The LEFT reservation
    shifts a view's centre sideways and is what has to match between the
    stacked front and top views for them to line up; the BOTTOM
    reservation only eats into the view's height. Forcing the top view
    to carry the front view's deep bottom margin as the price of aligning
    it shrank it enough to drop a whole scale step.

    Accepts a bare number too, meaning the same on both edges - which is
    what an undeclared view still wants.
    """
    if margin is None:
        return DIM_MARGIN, DIM_MARGIN
    if isinstance(margin, tuple):
        return margin
    return margin, margin


def _horizontal_dimension(x0, x1, y_geometry, y_dim, text):
    """
    Horizontal dimension below a view: two extension lines, a dimension
    line with arrows, and the value above it.

    Everything is in PAGE units, deliberately. Dimension text and arrows
    have to be the same size whatever the view is scaled to - a 1:5
    drawing with 1/5-size numerals on it would be unreadable.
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

    # A narrow feature has no room between its extension lines for two
    # arrowheads and a number, so both go outside pointing in and the
    # value sits off to the right - ISO 129-1. Drawn inside regardless,
    # the arrows meet nose to nose and the text spills over the
    # neighbouring dimensions.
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
    """
    Diameter dimension as a leader off the circle, arrow on the circle
    pointing in, value on a short horizontal shelf.
    """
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
    """
    Radius dimension: one arrow, on the arc, pointing OUT from the centre.

    The single arrow is the whole point - it is what distinguishes a
    radius from a diameter at a glance, and why R and ⌀ are not
    interchangeable even when the number would be the same.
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
    """
    Arrow on a feature, elbow, horizontal shelf, text above the shelf.

    This is what every callout that is not a plain distance rides on -
    hole patterns, thread designations, chamfers. They differ only in the
    string, so they are formatted elsewhere and drawn here.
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
    """
    The faces where the solid meets a cutting plane through its axis.

    The plane is XZ, so the section runs along the part's axis - a
    longitudinal section, which is what a rotational part needs. Anything
    internal (a bore, a keyway, a hub recess) is on the cut face rather
    than hidden behind the outside.

    The result is exactly planar: every vertex comes back at y = 0, so
    projecting it is dropping a coordinate rather than an approximation.
    That is the whole reason for doing the cut here instead of asking
    TechDraw for a DrawViewSection - that projects, but it hands back no
    cut faces, so there is nothing to hatch, and its own frame does not
    line up with anything computed separately.
    """
    box = shape.BoundBox
    reach = max(box.XLength, box.ZLength) * 2.0 + 10.0

    # Cut through the middle of the PART, not through y = 0. Most of
    # these are turned about the Z axis and sit symmetrically either side
    # of zero, so the two used to coincide - but a box housing is built
    # from a corner, so y = 0 is its outside wall. Its "section" came out
    # as a solid 80 x 40 rectangle of hatching with the cavity nowhere in
    # it, which is a picture of the outside face.
    # Explicit when sectioning an assembly body by body: each body must
    # be cut on the SAME plane, not on its own centre. Taking each body's
    # own centre put the plane through every ball of a bearing at once,
    # so all eight came back cut through their great circle instead of
    # the two the plane actually crosses.
    middle = box.Center.y if plane_y is None else plane_y

    plane = Part.makePlane(
        reach * 2, reach * 2,
        FreeCAD.Vector(box.Center.x - reach, middle, box.Center.z - reach),
        FreeCAD.Vector(0, 1, 0))
    cut = shape.common(plane)
    return [face for face in cut.Faces if face.Area > 1e-6]


def _cut_through_a_tooth(shape, teeth):
    """
    Section a toothed part where the plane crosses a TOOTH, not a gap.

    Whether the cutting plane lands on a tooth or between two is an
    accident of how the part happens to be built. A 24 tooth gear has a
    tooth on the axis and sections through it; an HTD5M pulley has a
    groove there and sections through that, so its teeth vanish from the
    section entirely while the gear's are shown. Same drawing set, two
    different conventions, for no reason a reader could work out.

    Turning the part half a tooth pitch swaps the two, so both are cut
    and the deeper one - more material - is the one through the tooth.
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
    """
    True for a ball - a body whose whole surface is spherical.

    Rolling elements are never sectioned, by the same convention that
    leaves shafts, bolts and keys unhatched: hatching a ball suggests it
    is part of the ring it sits between, when the whole point of it is
    that it turns freely against both.
    """
    faces = solid.Faces
    if not faces:
        return False
    return all(type(getattr(face, 'Surface', None)).__name__ == 'Sphere'
               for face in faces)


def _cross_section_bodies(shape):
    """
    Section a shape body by body: [(faces, hatch_angle_or_None), ...].

    One entry for a plain solid. For a compound - a bearing - one entry
    per body, with the hatch angle alternating between them because
    drafting convention hatches adjacent components in OPPOSITE
    directions, and with rolling elements marked as not hatched at all.
    Both are impossible to express if the assembly is one lump, which is
    the drawing-side reason bearings are built as compounds.
    """
    solids = shape.Solids
    if len(solids) <= 1:
        return [(_cross_section(shape), 45.0)]

    # One plane for the whole assembly, taken from its overall centre.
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
    """
    Draw a toothed section as if the plane cut a tooth on BOTH sides.

    With an even tooth count it already does - a 24 tooth gear has a
    tooth at 0 and at 180, so the cut is symmetric and this changes
    nothing. With an ODD count it cannot: a 19 tooth sprocket has a tooth
    on one side of the axis and a roller seat on the other, so the honest
    section is 41.9 mm one way and 34.3 mm the other. Geometrically true,
    and wrong on a drawing - the part is symmetric and a reader will take
    a lopsided section as a mistake.

    The convention is that teeth are rotated into the cutting plane, so
    the deeper side is mirrored across the axis. That is what a draughtsman
    does by hand and what this does here.
    """
    left = [face for face in faces if face.BoundBox.XMax <= 1e-6]
    right = [face for face in faces if face.BoundBox.XMin >= -1e-6]
    if not left or not right or len(left) + len(right) != len(faces):
        # Something straddles the axis; leave it alone.
        return faces

    left_reach = max(abs(face.BoundBox.XMin) for face in left)
    right_reach = max(face.BoundBox.XMax for face in right)
    if abs(left_reach - right_reach) <= 0.01 * max(left_reach, right_reach, 1e-9):
        return faces

    keep = left if left_reach > right_reach else right
    mirrored = [face.mirror(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(1, 0, 0))
                for face in keep]
    return list(keep) + mirrored


def _section_polygons(faces, samples=64):
    """
    Section faces as (u, v) polygons - outer boundary first, then holes.

    Projection is exact: the faces lie in the XZ plane, so u = x and
    v = z with nothing discarded but a zero.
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
            # Discretise the WIRE, not each edge in turn. wire.Edges is
            # not guaranteed to come back in connected order, nor each
            # edge in a consistent direction, so stitching them together
            # by hand produces a polygon that zigzags across itself.
            #
            # That survived on convex outlines - a gear's L, a plain
            # rectangle - and fell apart on the first concave one: the
            # box housing's U-shaped section had 36 of its 55 hatch lines
            # running straight through the cavity, because the scrambled
            # boundary made the even-odd test meaningless.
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
    """
    Hatch clipped to the section, ISO style: parallel lines at 45.

    Uses the even-odd rule over every ring at once, so a bore or a keyway
    punched through a face comes out unhatched without being special-
    cased - a hole is just another boundary the scanline crosses.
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
        # Even-odd: inside between the 1st and 2nd crossing, the 3rd and
        # 4th, and so on.
        for index in range(0, len(crossings) - 1, 2):
            start, end = crossings[index], crossings[index + 1]
            if end - start < spacing * 0.05:
                continue

            # Clip the run to |u| <= limit, where u is the radial
            # coordinate. Solved rather than stepped: u is linear along
            # the hatch line, so the crossing points are exact and the
            # hatch stops ON the root circle instead of a fraction of a
            # step past it.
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
    """
    SVG for a section view: the cut outline, then the hatch inside it.

    Hatch spacing is converted from page millimetres into model units so
    it comes out the same on paper whatever the drawing scale is.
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

    # The axis. A section through a turned part is symmetric about it,
    # and without it drawn there is nothing on the view saying so - and
    # nothing for the diameters to be measured from. ISO 128 wants a
    # centre line on every axis of symmetry; the projected views get
    # theirs from _centre_marks, which a section never reaches because
    # it replaces the projection rather than annotating it.
    #
    # Built in model coordinates like the rest of the fragment, so the
    # group transform scales it with everything else.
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
    """
    ISO 1302 surface finish symbol: the open V, with a bar across it when
    material removal is required, and the Ra value on its tail.

    Placed on the feature rather than only in the notes, because a
    general roughness applies to everything unmarked - saying a bore is
    Ra 1.6 needs the symbol at the bore.
    """
    label = f"Ra {ra:g}"

    # ISO 1302 sizes the mark FROM the text, not the other way round: for
    # lettering of height h the symbol stands about 2.9h tall, which puts
    # the closing bar about 1.7h wide. Driving it the other way - a size
    # factor with the text derived from it - left the triangle 2.7 mm
    # wide against an 8.6 mm tail, so it read as a stray tick next to
    # some floating text rather than as a symbol.
    s = text_size * 0.28
    tail = len(label) * text_size * 0.55 + 0.8

    # 'mirror' runs the whole mark - V, bar and tail - to the LEFT of its
    # apex instead of the right. Needed wherever the space to the right
    # of a feature is already taken: on a keyed bore the keyway callout
    # owns the top and the datum owns the bottom, so the finish mark has
    # only the left side left, and unmirrored its 12 mm tail reached back
    # across the bore.
    way = -1.0 if mirror else 1.0
    tail = way * tail

    apex_x, apex_y = x, y
    left_x, left_y = x - way * 3.0 * s, y - 5.2 * s
    right_x, right_y = x + way * 6.0 * s, y - 10.4 * s

    # The class is not decoration: it is how the mark can be found again.
    # The test that keeps these symbols out of the bore used to locate one
    # by looking for its "Ra" text within 400 characters of a four-point
    # path, and that adjacency stopped being true the moment labels were
    # re-laid over the strokes. Naming the thing beats guessing at it.
    parts = [f'<g fill="none" stroke="#000000" stroke-width="{WIDTH_THIN}">',
             f'<path class="finish-mark" '
             f'd="M {left_x:.2f},{left_y:.2f} L {apex_x:.2f},{apex_y:.2f} '
             f'L {right_x:.2f},{right_y:.2f} L {right_x + tail:.2f},{right_y:.2f}" />']
    if machined:
        # The bar closes the V into a triangle: material removal REQUIRED,
        # as opposed to the open V which permits any process.
        bar_y = left_y
        bar_x = apex_x + (bar_y - apex_y) / (right_y - apex_y) * (right_x - apex_x)
        parts.append(f'<path d="M {left_x:.2f},{bar_y:.2f} L {bar_x:.2f},{bar_y:.2f}" />')
    parts.append('</g>')

    # Sat on the tail, reading from its start, as ISO 1302 places it.
    # A mirrored mark's tail runs left, so its label hangs off the far
    # end of it and is anchored there.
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
    """
    ISO 1101 datum feature symbol - the filled triangle and lettered box
    that a control frame refers back to.

    (x, y) is the triangle's TIP, which is the point that touches the
    feature. 'downward' mirrors the whole symbol so the triangle points
    up at a surface from below and the box hangs clear underneath;
    without it the triangle is drawn above its own tip, so anchoring the
    tip on the bottom of a bore put the triangle inside the hole.
    """
    s = size
    box = 4.4 * s

    if downward:
        # Triangle points UP at the surface from below; stem and box
        # hang underneath, clear of whatever the tip is sitting on.
        base_y = y + 2.8 * s
        stem_end = base_y + 4.0 * s
        box_y = stem_end
    else:
        # The original arrangement: triangle above the tip, box below it.
        base_y = y - 2.8 * s
        stem_end = y + 4.0 * s
        box_y = stem_end

    # The lettered box is FILLED, not open: it is a symbol laid on the
    # drawing, and an open one lets whatever it sits on run through the
    # letter. Same reasoning as the mask behind a dimension value.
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
    """
    ISO 1101 feature control frame: |characteristic|tolerance|datum|.

    For these parts the one that matters is circular runout of the teeth
    with respect to the bore axis. A gear cut true but bored off-centre
    still runs out, and no amount of general tolerance says how much is
    allowed.
    """
    s = size
    height = 5.0 * s
    cells = [2.0, 1.0, 1.0]
    widths = [5.0 * s, 10.0 * s, 5.0 * s]
    # Filled white for the same reason as the datum box - a control frame
    # is a symbol on top of the drawing, not a window through it.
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
    """
    Every number the part was actually built from, flattened.

    Used to tell a controlling diameter from an incidental one. A
    projection is full of circles that are real geometry but nothing
    anybody would dimension - the tangent circle where a shoulder fillet
    meets a step, the edge of an end chamfer. On a stepped shaft those
    come out as 22 and 18 mm and sit right next to the 25 and 20 that
    the part is actually defined by.

    Software normally cannot tell these apart, which is why automatic
    dimensioning has a poor reputation. Here it can: the part was built
    from named parameters, so a diameter that matches one of them is a
    diameter somebody chose.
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
    """
    {rounded value: ISO 286 class} for the parameters that have a fit.

    Keyed by VALUE rather than by name because a dimension is recovered
    from the projected geometry, which knows what size a feature is and
    not which parameter it came from. A bore measured at 20.0 finds the
    H7 that bore_diameter declared.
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
    """
    The measured circle a scheme's diameter or radius refers to.

    Matched by SIZE, because the renderer recovers circles from the
    projection - which knows how big each one is but not which parameter
    it came from. The closest match inside the tolerance wins, so a part
    with a bore and a counterbore half a millimetre apart still picks the
    right one.
    """
    best = None
    for centre, radius, _count, _closed in circles or []:
        measured = 2.0 * radius if as_diameter else radius
        delta = abs(measured - value)
        if delta <= tolerance and (best is None or delta < best[0]):
            best = (delta, centre, radius)
    return (best[1], best[2]) if best else None


def _unplaceable(scheme, circles_by_view):
    """
    Scheme entries whose feature is not on the view they name.

    Reported rather than skipped. A dimension that quietly fails to
    appear is the hardest fault on a drawing to notice - the sheet looks
    finished, and only measuring against the model finds it.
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
            # Measured out from the centreline rather than from the left
            # edge - a diameter across a section, whose own width is not
            # a diameter and whose half-width is not the axis.
            x0 = frame.middle_x + item['start'] * frame.scale
            x1 = frame.middle_x + item['end'] * frame.scale
        else:
            x0 = frame.from_min_u(item['start'])
            x1 = frame.from_min_u(item['end'])
        edge = item['edge'] if item['edge'] in ('bottom', 'top') else 'bottom'
        anchor = frame.bottom if edge == 'bottom' else frame.top
        y_dim = stack.next(edge)
        parts = [_horizontal_dimension(x0, x1, anchor, y_dim, item['text'])]

        # A bore dimensioned across the axis carries its datum and finish
        # here. The datum triangle sits on the dimension line at the left
        # wall, which is where ISO 5459 puts it when the datum feature is
        # the one being dimensioned - in place of the arrowhead.
        if item.get('datum'):
            below = (edge == 'bottom')
            parts.append(_datum_label(x0, y_dim, item['datum'], size=0.9,
                                      downward=below))
        if item.get('roughness'):
            # Inside the bore channel, which is the one part of a hatched
            # section that is empty. Above the section overflowed the
            # top of the sheet on a pulley whose bore opens near it; the
            # channel is always within the part and always clear.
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

            # A functional surface carries its finish and, if the scheme
            # letters it, its datum.
            #
            # Both sit OUTSIDE the circle, on opposite sides of it. The
            # first version put the roughness apex at 0.7 of the radius -
            # inside the bore - and the datum triangle on the circle,
            # where it was drawn pointing down from above and so landed
            # inside as well. On a keyed gear the two then sat on top of
            # the keyway and each other.
            #
            # The standoff never drops below a symbol's own height, or a
            # small bore on a small scale pulls the two marks into each
            # other even once they are outside the circle.
            reach = max(measured * frame.scale, 6.0)
            if item.get('roughness'):
                # LEFT of the feature, tail running further left.
                #
                # The top of a bore belongs to its keyway - DIN 6885 cuts
                # it in +Y, which projects straight up - and the bottom
                # to the datum. Putting the finish mark on top of the
                # feature printed it through the keyway callout on the
                # V-belt pulley, the two sitting 2.6 mm apart on the same
                # line.
                pieces.append(_surface_finish(
                    page_x - reach, page_y,
                    item['roughness'], text_size=2.2, mirror=True))
            if item.get('datum'):
                # Triangle pointing up at the surface from below.
                pieces.append(_datum_label(page_x, page_y + reach,
                                           item['datum'], size=0.9,
                                           downward=True))

        elif kind == 'note':
            # 'from_axis' measures u out from the view's centreline
            # instead of from its left edge - the only anchor that works
            # on a section, whose width is not a diameter.
            if item.get('from_axis'):
                at_x = frame.middle_x + item['u'] * frame.scale
            else:
                at_x = frame.from_min_u(item['u'])
            at_y = frame.from_min_v(item['v'])
            towards = item.get('towards') or (1.0, -1.0)
            pieces.append(_leader_note(at_x, at_y, item['text'],
                                       dx=towards[0], dy=towards[1]))

        elif kind == 'bolt_circle':
            # Chain-dash circle at the PCD, centred on the view axis. The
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
    """
    Dimensions for one view, in page coordinates.

    Deliberately restrained: overall extents plus the significant
    diameters. A drawing carrying every dimension it could is harder to
    read than one carrying the controlling few, and these parts are
    defined by their catalog parameters anyway - the overall sizes and
    the bores are what somebody checks.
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

    # A part that declares a scheme is dimensioned entirely by it. The
    # two must not be mixed: the generic pass picks its circles by size
    # off the projection, so running both would restate half the
    # scheme's diameters a second time, in a different place, with no
    # guarantee the two agree.
    if scheme:
        pieces.extend(_scheme_dimensions(scheme, name, frame, stack, circles))

    # Overall width, below. On a turned part this IS the diameter, so it
    # gets the symbol - a bare "25" on a shaft would be ambiguous.
    #
    # Skipped on the axial view of a round part, where it would repeat
    # the diameter the front view already gives. A dimension stated twice
    # is a dimension that can disagree with itself.

    # Normally the axial view's overall width repeats the diameter the
    # front view already gives. Not when the front view is a SECTION: a
    # cut through a tooth gap is narrower than the tip circle, so the
    # diameter has to come from this view instead.
    # The axial view's width normally repeats the diameter the front
    # view gives, so it is dropped. Only when the two really agree,
    # though: a section cut through a tooth gap is narrower than the tip
    # circle, and then this view is the only one carrying the diameter.
    same_as_front = (front_width is not None
                     and abs(front_width - width) < 0.01 * max(width, 1e-9))
    duplicate = is_round and name == 'TopView' and same_as_front

    # A section only spans a real diameter when the cut crosses the full
    # silhouette. On a sprocket the plane lands in a tooth gap, so the
    # section is 76.1 across on an 83.7 part - a number that is not any
    # diameter of anything and must not be dimensioned as one. The tip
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

    # Overall height, to the left. Skipped on an axial view of a round
    # part, where it repeats the diameter already given.
    #
    # Compared with a relative tolerance, not exactly: a sprocket with an
    # odd tooth count is not perfectly symmetric about both axes, so its
    # width and height differ in the third decimal and an exact test
    # let a duplicate diameter through.
    same_both_ways = abs(width - height) < 0.005 * max(width, height, 1e-9)
    if not scheme and not (is_round and same_both_ways):
        pieces.append(_vertical_dimension(top, bottom, left,
                                          stack.next('left'),
                                          _format_dimension(height)))

    # Circular runout of the working surfaces about the bore axis. A gear
    # cut perfectly but bored off centre still runs out, and ISO 2768 has
    # nothing to say about it - it needs its own control frame.
    # A section has to say where it was cut, and the view it was cut
    # from has to show the plane. Without both, a reader cannot tell
    # which way round the section is looking.
    if sectioned and name == 'FrontView':
        # Clear of whatever the bottom edge is already carrying. The
        # floor reproduces the fixed 11.5 this used to sit at, back when
        # the bottom edge could only ever hold one dimension.
        #
        # stack.reach counts dimension LINES, but a datum triangle on the
        # innermost bore dimension hangs its lettered box about ten
        # millimetres below that line - well past the reach - and the
        # centred caption is wide enough to sit right under it. So the
        # caption also has to clear the datum box, or the 'A' and the
        # 'SECTION A-A' overprint. Measured on the gear before this: 1 mm
        # apart.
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

    # Diameters: the largest bore or boss, and the smallest, which is
    # almost always the shaft bore and the one that matters for fit.
    if circles and not scheme:
        # Big enough to be worth an arrow at this scale, and not a repeat
        # of the overall width already dimensioned above.
        # Big enough to carry a leader on paper. 1 mm of radius is
        # about 2 mm of printed circle, which is still legible - the
        # earlier 2.0 quietly dropped an 18 mm bolt hole from a 250 mm
        # flange purely because the sheet was at 1:5.
        # Strict for the general pick - a lone arc is usually a fillet -
        # but permissive for anything carrying a fit, because a fit means
        # the feature mates with something and must be dimensioned
        # whatever shape its projection happens to take.
        candidates = []
        for centre, radius, count, closed in circles:
            if radius * scale < 1.0 or abs(2.0 * radius - width) <= 0.01:
                continue
            fitted = _fit_for(2.0 * radius, fit_index) is not None
            if closed or count >= 3 or fitted:
                candidates.append((centre, radius))

        # Prefer diameters the part was actually specified with. Falling
        # back to all of them keeps parts whose features are computed
        # rather than typed - a gear's tip and root circles, say - from
        # losing their dimensions entirely.
        controlling = [item for item in candidates
                       if _is_controlling(2.0 * item[1], values)]
        chosen = controlling or candidates

        # Anything carrying a fit is dimensioned no matter what else is
        # on the view. A fit is a declaration that the feature mates with
        # something, so leaving it off is not an option - the gear's bore
        # was being dropped in favour of its tip and root circles, which
        # is exactly backwards: the bore is the feature that has to be
        # machined to a class, the tip diameter is reference.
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
                # A mating feature cannot fall back on ISO 2768; without
                # its own class a machinist has nothing to work to.
                text += ' ' + fit_class
            pieces.append(_diameter_dimension(
                page_x, page_y, radius * scale, text,
                angle_deg=(45.0, 215.0, 135.0)[index % 3]))

            if fit_class:
                # A fitted bore is a functional surface: it gets its own
                # roughness and becomes the datum everything else is
                # measured from.
                pieces.append(_surface_finish(
                    page_x + radius * scale * 0.7,
                    page_y + radius * scale * 0.7,
                    standards.roughness('bore'), text_size=2.2))
                pieces.append(_datum_label(
                    page_x, page_y + radius * scale, 'A', size=0.9))

    return ''.join(pieces)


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
    circles = _circle_groups(edges)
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


def _drawing_area(cell, margin=None):
    """
    The part of a cell the geometry may occupy, after reserving room
    along the left and bottom edges for that view's dimensions.

    'margin' lets a part that carries a chain of dimensions reserve more
    than the single-line default. It must be the same value everywhere
    for a given view - _drawing_area, _area_centre and _fit_scale all
    have to agree, or the geometry is centred on one rectangle and
    scaled to fit a different one.
    """
    x, y, width, height = cell
    left, bottom = _split_margin(margin)
    return (x + left, y, width - left, height - bottom)


def _area_centre(cell, margin=None):
    x, y, width, height = _drawing_area(cell, margin)
    return x + width / 2.0, y + height / 2.0


def _layout_cells(measurements, with_table=False, margins=None, dense=False):
    """
    Split the left column between the front and top views in proportion
    to how tall each one actually is.

    Fixed halves waste most of the sheet. A sprocket's top view is 84 mm
    tall and its front view 22, so an even split squeezed the top view
    into 70 mm - forcing 1:2 - while the front view left 48 mm empty
    directly above it. A shaft is the same story the other way up.
    Sharing the height in proportion lets both views reach the same
    scale, and that scale is far larger.

    'dense' gives the orthographic views the isometric's column as well
    and drops the isometric. A heavily dimensioned part needs the room
    far more than it needs a picture, and the pictorial view is the one
    thing on the sheet nobody measures off.
    """
    column_x, column_y, column_w, column_h = LEFT_COLUMN
    if dense:
        # Out to the right-hand edge of the isometric column, or up to
        # the cutting-data table if the part has one.
        right_edge = ISO_COLUMN[0] + ISO_COLUMN[2]
        if with_table:
            right_edge = min(right_edge, TABLE_BOX[0] - ROW_GAP)
        column_w = right_edge - column_x

    front_h = max(measurements.get('FrontView', (0, 0, 0, 0))[1], 1e-9)
    top_h = max(measurements.get('TopView', (0, 0, 0, 0))[1], 1e-9)

    available = column_h - ROW_GAP

    # Only the BOTTOM component of each margin eats into the column
    # height; the left component shifts the views sideways and is
    # irrelevant to how the height is shared.
    margins = margins or {}
    front_margin = _split_margin(margins.get('FrontView'))[1]
    top_margin = _split_margin(margins.get('TopView'))[1]

    # Split so both views end up at the SAME usable height per unit of
    # geometry. Each row loses its own margin to its dimensions, so
    # dividing the raw height in proportion does not do it - the margin
    # is a far bigger bite out of the short row. Solving
    #   (front - Mf) / h_front == (top - Mt) / h_top,  front + top == A
    # gives the split below, and both views then reach the same scale.
    usable_total = available - front_margin - top_margin
    if usable_total > 0:
        per_unit = usable_total / (front_h + top_h)
        share = front_margin + per_unit * front_h
    else:
        share = available / 2.0

    # Neither row may collapse: even a very flat view needs somewhere to
    # put its own dimensions.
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
    """
    Largest preferred scale at which every view still fits its cell.

    One scale for the whole sheet, because views drawn at different
    scales cannot be compared against each other - that is the point of a
    multi-view drawing.
    """
    cells = cells or VIEW_CELLS
    margins = margins or {}
    limit = None
    for name, (width, height, _, _) in measurements.items():
        # The isometric is pictorial and carries no dimensions, so it is
        # given its own scale rather than being allowed to shrink the
        # views somebody actually measures off. On a part with a cutting
        # data table the iso cell is small, and it was holding the gear
        # to 1:1 when its orthographic views had room for 1.5:1.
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


def _svg_sheet(template_text, placed, lines, scale, scale_label,
               cells=None, table_rows=None, title=None, material='Steel',
               is_round=False, values=(), scales=None, fields=None,
               fit_index=None, runout=None, sectioned=False,
               front_width=None, projected_width=None, margins=None,
               scheme=None):
    """
    Drop the projected views and the annotation into the template.

    Each view is transformed so its measured centre lands on its cell
    centre. The y component of the scale is negative because TechDraw
    projects with Y running UP and SVG runs it DOWN - without that flip
    every view comes out mirrored.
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

        # Dimensions go on OUTSIDE that group, in page units, so the text
        # and arrowheads keep their size whatever the drawing scale is.
        dims = _view_dimensions(name, measurement, circles, cells[name],
                                scale, is_round, values, fit_index, runout,
                                sectioned, front_width, projected_width,
                                margin=margins.get(name), scheme=scheme)
        if dims:
            body.append(f'<g>{_text_over_strokes(dims)}</g>')

    note_x, note_y, note_w, note_h = NOTE_BLOCK
    leading = 3.3
    room = int(note_h // leading)

    # Clip to the width of the box as well as its height. A note that
    # overruns does not wrap, it just carries on across the sheet and
    # into the title block.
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

    # The general roughness is a NOTE, so it is written as one, in the
    # template's own note line - see the {{ROUGHNESS}} field.
    #
    # It used to be drawn here as an ISO 1302 mark floating in the notes
    # box, and no amount of resizing or repositioning stopped it reading
    # as a stray tick. The reason is structural: the label sits on the
    # tail at the TOP of the mark, about 7 mm above the apex it is placed
    # by, so it lined up with the note line ABOVE its own caption however
    # the apex was moved. A finish mark belongs against a surface, and
    # this one has no surface to point at - it applies to everything
    # unmarked - so it is words.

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

        # How many dimension lines each view intends to stack on its
        # margin edges. Declared up front rather than counted afterwards
        # because the reservation comes out of the drawing area, which
        # sets the scale, which decides where the geometry lands - by the
        # time the dimensions exist it is far too late to ask for room.
        if scheme:
            scheme = drawing_schemes.validate(scheme)

        # Reserve the left and bottom edges of each view separately - the
        # left for the dimensions that stack up its side, the bottom for
        # those along its foot. A view with no scheme, or one whose
        # dim_depth was passed in as a single number, reserves DIM_MARGIN
        # both ways, exactly as before.
        edge_depth = (drawing_schemes.depth_by_edge(scheme) if scheme else {})

        def _reserve(view):
            if dim_depth and view in dim_depth:
                deep = dim_depth[view]
                return _margin_for(deep), _margin_for(deep)
            left = _margin_for(max(edge_depth.get((view, 'left'), 0), 1))
            bottom = _margin_for(max(edge_depth.get((view, 'bottom'), 0), 1))
            return left, bottom

        margins = {name: _reserve(name) for name in ('FrontView', 'TopView')}

        # Front and top share a vertical axis: in first-angle projection
        # the top view sits directly below the front, and a reader
        # projects features straight down from one to the other, so the
        # two must line up on a common centreline. The LEFT margin is
        # what sets that centreline, so they share the larger of the two.
        # Only the left - sharing the bottom as well is what shrank the
        # quieter view enough to drop a scale step.
        shared_left = max(margins['FrontView'][0], margins['TopView'][0])
        margins['FrontView'] = (shared_left, margins['FrontView'][1])
        margins['TopView'] = (shared_left, margins['TopView'][1])

        # IMPORTANT: addView first, coordinates only afterwards. TechDraw
        # silently discards X and Y set before the view is on the page.
        #
        # All three are always projected, even when the isometric ends up
        # dropped: whether to drop it is decided from the measurements,
        # and there is no way to measure a view that was never made.
        # FrontView looks from -Y, NOT +Y.
        #
        # (0,-1,0) is a mirrored projection: measured, it puts +X to the
        # right and +Z DOWNWARD, which is neither of the two views a
        # viewer can physically stand in. Every non-sectioned part came
        # out upside down - the pillow block stood on its bearing boss
        # with its mounting foot in the air, and the flanged shaft's
        # 2 mm flange dimension pointed at the far end of the shaft.
        #
        # It also disagreed with the SECTION views, which are built
        # directly in model (x, z) and so were the right way up all
        # along. Sectioned and unsectioned parts were being drawn in
        # opposite orientations on the same sheet series.
        #
        # Nothing caught it because the check shapes were symmetric: a
        # box, and a shaft whose steps are 30/45/30. Neither can tell
        # one end from the other.
        directions = [
            ('FrontView', FreeCAD.Vector(0, 1, 0)),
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
        measurements = {name: _measure(view) for name, view in views.items()}
        projected = dict(measurements)

        # A sectioned part measures its front view off the real cut face
        # rather than off the outside silhouette.
        section_faces = None
        if section:
            if hatch_limit:
                # Toothed: cut through a tooth, then show it rotated into
                # the plane so the section is symmetric.
                faces = _cut_through_a_tooth(shape, _tooth_count(params))
                section_faces = [(_symmetrise_section(faces), 45.0)]
            else:
                section_faces = _cross_section_bodies(shape)
            if not any(faces for faces, _ in section_faces):
                section_faces = None
        if section_faces:
            measurements['FrontView'] = _section_measure(section_faces)

        # Whether to give the orthographic views the isometric's column
        # is decided by trying it, not by counting dimensions.
        #
        # Counting was the obvious rule and it was wrong: the merged
        # column is WIDER, not taller, so it only helps a part whose
        # scale is limited by its width. A stepped shaft is 25 across and
        # 105 long - deep enough in dimensions to trip any threshold, and
        # it gains nothing at all from the extra width. Measured: the
        # shaft and the flanged shaft both stay at 1:1.5 either way,
        # while a wide flat plate goes from 1:2 to 1:1.5.
        #
        # So the isometric is kept unless dropping it genuinely buys a
        # bigger drawing.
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

        # A dropped isometric is dropped from everything downstream, not
        # merely left out of the layout - it must not be placed, measured
        # against, or scaled.
        if dense:
            views.pop('IsoView', None)
            measurements.pop('IsoView', None)
            projected.pop('IsoView', None)
            directions = [item for item in directions if item[0] != 'IsoView']

        # Isometric fits its own cell, but never larger than the views it
        # illustrates - a pictorial drawn bigger than the dimensioned
        # views reads as the more important of the two.
        scales = {}
        if 'IsoView' in cells and 'IsoView' in measurements:
            iso_w, iso_h, _, _ = measurements['IsoView']
            _, _, iso_room_w, iso_room_h = _drawing_area(cells['IsoView'])
            iso_scale = scale
            if iso_w > 1e-9 and iso_h > 1e-9:
                iso_scale = min(scale, iso_room_w / iso_w, iso_room_h / iso_h)
            scales['IsoView'] = iso_scale

        # Set X/Y/Scale too. They do nothing for these exports, but they
        # are what makes the page look right if the .FCStd is ever opened
        # in the FreeCAD GUI.
        page_height_local = page_height
        for name, view in views.items():
            cell_x, cell_y, cell_w, cell_h = cells[name]
            view.X = cell_x + cell_w / 2.0
            view.Y = page_height_local - (cell_y + cell_h / 2.0)
            view.Scale = scale

        # NO recompute here, deliberately. Setting .Scale marks every view
        # dirty, and a recompute would re-run the whole hidden-line removal
        # a SECOND time - which for a gear is the entire cost of the sheet
        # (measured: helical gear 15.3s HLR, then 15.3s again here, half the
        # generate). But X/Y/Scale "do nothing for these exports" exactly as
        # the note above says: writeDXFPage exports at 1:1, viewPartAsSvg
        # reads the geometry already computed by the recompute above, and we
        # scale the SVG ourselves in _svg_sheet. Dropping this recompute
        # leaves both the SVG and the DXF byte-for-byte identical. If a
        # future caller actually saves the .FCStd, recompute there, not on
        # the hot path every generate runs.
        base = os.path.join(output_dir, f"drawing_{part_type}")
        dxf_path = base + '.dxf'
        svg_path = base + '.svg'

        # DXF stays at 1:1 model size, which is what a CAD or CAM package
        # importing it wants. Only the SVG sheet is scaled to fit paper.
        TechDraw.writeDXFPage(page, dxf_path)

        placed = []
        omitted = {}
        circle_groups = {}
        for name, _ in directions:
            view = views[name]

            if name == 'FrontView' and section_faces:
                # Hatched cut face instead of the outside view. Nothing
                # is hidden on a section, so no dashed lines here.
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
                    circle_groups[name] = _circle_radii(view.getVisibleEdges())
                    centres = _centre_marks(view.getVisibleEdges())
                except Exception:
                    centres = ''

            placed.append((name, visible + hidden + centres,
                           measurements[name], circle_groups.get(name, {})))

        # A turned part shows its diameter as the front view's width, so
        # that dimension needs the diameter symbol rather than a bare
        # number. Detected by the top view being as wide as it is tall
        # and the same width as the front view.
        # Judged on the PROJECTED front view, not the section. A cut
        # through a tooth gap is narrower than the tip circle, so a
        # sectioned sprocket would otherwise stop counting as round and
        # its diameters would lose their symbol.
        front_w = projected['FrontView'][0]
        top_w, top_h = measurements['TopView'][0], measurements['TopView'][1]
        is_round = (abs(top_w - top_h) < 0.05 * max(top_w, 1e-9)
                    and abs(top_w - front_w) < 0.05 * max(front_w, 1e-9))

        notes = [f"{name}: {count} hidden edges omitted"
                 for name, count in omitted.items()]

        # A scheme entry whose feature is not on the view it names cannot
        # be drawn. Say so on the sheet rather than dropping it: a
        # dimension that silently fails to appear leaves a drawing that
        # looks finished, and only measuring against the model finds it.
        if scheme:
            for item in _unplaceable(scheme, circle_groups):
                notes.append(f"{item['text']} not placed on {item['view']}")
        # Title block. The date is the day the sheet was issued, which
        # is what a drawing is supposed to carry - the old template had
        # one baked in and every sheet claimed the same one. Mass comes
        # off the solid's own volume and the material's density.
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
                template_text, placed, lines, scale, scale_label,
                cells=cells, table_rows=table_rows, title=title,
                material=material, is_round=is_round,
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
