"""
Per-part dimension schemes.

WHY THESE EXIST
---------------
Until now one function dimensioned all sixteen parts: overall width,
overall height, and up to three circles picked off the projection by
size. That is about as far as recovering dimensions from geometry can
go, and it produces sheets with real gaps - a flange with no bolt circle
diameter, a stepped shaft with no step lengths, a bracket whose holes
have no position at all. None of those can be inferred from a projection,
because a projection does not know which of its circles is a bolt
pattern and which is a fillet.

The part does know. It was built from named parameters, so 'step2_length'
is an exact number somebody chose. A scheme states which of those
numbers belong on the drawing and where they go; the renderer places
them. Dimensions come from the parameters and are only *positioned*
using the geometry, rather than being guessed from it entirely.

COORDINATES
-----------
Schemes work in PROJECTED view coordinates, as offsets from the view's
own minimum, never in model coordinates. TechDraw re-centres every view
on the solid's bounding box, so the absolute model position is gone by
the time anything can be drawn - see python/CLAUDE.md. Offset 0 is the
left edge for 'u' and the bottom edge for 'v'.

Measured axis mapping: FrontView is u<-X, v<-Z. TopView is u<-X, v<-Y.

This module must never import FreeCAD: it also has to load inside
LabVIEW's own Python session, which has none.
"""

DIAMETER = '⌀'


# Which edge of a view a dimension goes on if the scheme does not say.
# Distances across the view read below it, distances along it read to the
# left, which is the ordinary convention.
DEFAULT_EDGE = {'u': 'bottom', 'v': 'left'}

VALID_EDGES = ('bottom', 'left', 'top', 'right')
VALID_AXES = ('u', 'v')


def step_starts(steps):
    """
    Where each step begins along the axis, and the total length.

    Steps run from z=0 upward, so these are also the offsets a front-view
    dimension uses directly - projected v counts from the bottom of the
    view, which is the z=0 end.
    """
    starts, total = [], 0.0
    for _, length in steps:
        starts.append(total)
        total += length
    return starts, total


def format_value(value):
    """
    A dimension as it should read: enough decimals to be true, no more.

    Two places, then trailing zeros stripped - NOT one place. A DIN 471
    groove for a 20 mm shaft is 1.35 wide, and rounding that to '1.4' on
    the sheet asks for a groove the retaining ring does not fit. Whole
    millimetres still come out whole: 30, not 30.00.
    """
    text = f"{float(value):.2f}".rstrip('0').rstrip('.')
    return text or '0'


def linear(view, axis, start, end, text=None, edge=None, ref=False):
    """
    A distance between two positions on one view.

    'start' and 'end' are offsets in millimetres from the view's minimum
    along 'axis' - 0 is the left edge for 'u', the bottom edge for 'v'.
    """
    if axis not in VALID_AXES:
        raise ValueError(f"axis must be one of {VALID_AXES}, got {axis!r}")
    edge = edge or DEFAULT_EDGE[axis]
    if edge not in VALID_EDGES:
        raise ValueError(f"edge must be one of {VALID_EDGES}, got {edge!r}")
    if text is None:
        text = format_value(abs(end - start))
    if ref:
        text = f"({text})"
    return {'kind': 'linear', 'view': view, 'axis': axis,
            'start': float(start), 'end': float(end),
            'text': text, 'edge': edge}


def diameter(view, value, text=None, fit=None, ref=False, angle=None):
    """
    A diameter, anchored by matching 'value' against a measured circle.

    Anchored by value rather than by position because the renderer
    recovers circles from the projection and knows what size each one is,
    not which parameter it came from.
    """
    if text is None:
        text = DIAMETER + format_value(value)
        if fit:
            text += ' ' + fit
    if ref:
        text = f"({text})"
    return {'kind': 'diameter', 'view': view, 'value': float(value),
            'text': text, 'angle': angle}


def radius(view, value, text=None, angle=None):
    """A radius. One arrow, and an R rather than a diameter symbol."""
    if text is None:
        text = 'R' + format_value(value)
    return {'kind': 'radius', 'view': view, 'value': float(value),
            'text': text, 'angle': angle}


def note(view, u, v, text, towards=(1.0, -1.0)):
    """
    A leader with text on it, pointing at (u, v) offsets in the view.

    Everything that is a callout rather than a distance rides on this -
    hole patterns, thread designations, chamfers. They differ only in
    what the string says.
    """
    return {'kind': 'note', 'view': view, 'u': float(u), 'v': float(v),
            'text': text, 'towards': towards}


# --- callout text, formatted the way a drawing states it ---------------

def hole_pattern(count, hole_diameter, pitch_circle=None):
    """'4x ⌀9 EQ SP on ⌀75 PCD' - how a bolt pattern is actually called."""
    text = f"{count}× {DIAMETER}{format_value(hole_diameter)}"
    if pitch_circle:
        text += (f" EQ SP on {DIAMETER}"
                 f"{format_value(pitch_circle)} PCD")
    return text


def thread_callout(designation, length=None):
    """'M10×1.5', or 'M10×1.5 - 26 LONG' when the thread is partial."""
    if length is None:
        return designation
    return f"{designation} - {format_value(length)} LONG"


def chamfer_callout(size, angle=45.0):
    """'2×45°'."""
    return f"{format_value(size)}×{format_value(angle)}°"


# --- validation --------------------------------------------------------

REQUIRED = {
    'linear': ('view', 'axis', 'start', 'end', 'text', 'edge'),
    'diameter': ('view', 'value', 'text'),
    'radius': ('view', 'value', 'text'),
    'note': ('view', 'u', 'v', 'text'),
}


def validate(scheme):
    """
    Check a scheme is well formed, and return it.

    Worth doing eagerly: a malformed descriptor otherwise surfaces as a
    dimension silently missing from a sheet, which is the single hardest
    drawing fault to notice.
    """
    if not isinstance(scheme, (list, tuple)):
        raise TypeError(f"a scheme must be a list, got {type(scheme).__name__}")
    for index, item in enumerate(scheme):
        if not isinstance(item, dict):
            raise TypeError(f"descriptor {index} is not a dict: {item!r}")
        kind = item.get('kind')
        if kind not in REQUIRED:
            raise ValueError(
                f"descriptor {index} has unknown kind {kind!r}; "
                f"expected one of {tuple(REQUIRED)}")
        for field in REQUIRED[kind]:
            if field not in item:
                raise ValueError(
                    f"descriptor {index} ({kind}) is missing {field!r}")
        if kind == 'linear' and item['start'] == item['end']:
            raise ValueError(
                f"descriptor {index} is a zero-length dimension - "
                f"start and end are both {item['start']}")
    return list(scheme)


# --- the schemes themselves --------------------------------------------

def dimension_stepped_shaft(values, fits=None):
    """
    A turned shaft the way a turner reads one.

    The step lengths run as a CHAIN up the left of the front view, with
    the overall length outside them. That ordering is the convention and
    it is also the check: the chain has to add up to the overall, and a
    reader can see at a glance whether it does.

    Diameters go on as leaders against each step rather than as
    dimensions across the silhouette. On a shaft every step shares the
    same axis, so dimensioning them across the view stacks four lines on
    top of each other through the middle of the part; a leader points at
    the one surface it means.
    """
    fits = fits or {}
    steps = values['steps']
    starts, total = step_starts(steps)
    largest = max(d for d, _ in steps)
    axis_u = largest / 2.0          # the centreline, as a u offset

    scheme = []

    # Chain of step lengths, innermost first.
    for index, (_dia, length) in enumerate(steps):
        scheme.append(linear('FrontView', 'v',
                             starts[index], starts[index] + length))

    # Overall length on the OPPOSITE side from the chain, not stacked
    # outside it. Both are standard, but a side of its own costs no stack
    # level, and a stack level is drawing area: on the flanged shaft the
    # extra level was enough to push the sheet from 1:1 down to 1:1.5.
    scheme.append(linear('FrontView', 'v', 0.0, total, edge='right'))

    # One leader per step, onto that step's own surface.
    for index, (dia, length) in enumerate(steps):
        fit = fits.get(f'step{index + 1}_diameter')
        text = DIAMETER + format_value(dia)
        if fit:
            text += ' ' + fit
        scheme.append(note('FrontView',
                           u=axis_u + dia / 2.0,
                           v=starts[index] + length / 2.0,
                           text=text))

    # The keyway is what the shaft transmits through, so it is dimensioned
    # rather than left to the general tolerance.
    keyway = values.get('keyway')
    if keyway:
        index = int(keyway['step']) - 1
        dia, length = steps[index]
        centre = starts[index] + length / 2.0
        half = keyway['length'] / 2.0
        scheme.append(linear('FrontView', 'v', centre - half, centre + half,
                             edge='right'))
        scheme.append(note(
            'FrontView',
            u=axis_u + dia / 2.0,
            v=centre - half,
            text=(f"{format_value(keyway['width'])} × "
                  f"{format_value(keyway['depth'])} DIN 6885"),
            towards=(-1.0, 1.0)))

    # DIN 471 groove: the ring that holds the bearing on cannot be cut to
    # a general tolerance either.
    groove = values.get('retaining_groove')
    if groove:
        index = int(groove['step']) - 1
        _dia, length = steps[index]
        width = groove['groove_width']
        centre = starts[index] + length - 2.0 * width
        scheme.append(linear('FrontView', 'v', 0.0, centre, edge='right'))
        scheme.append(diameter_note_for_groove(groove, axis_u, centre))

    if values.get('end_chamfer'):
        scheme.append(note('FrontView', u=axis_u + steps[0][0] / 2.0, v=0.0,
                           text=chamfer_callout(values['end_chamfer']),
                           towards=(1.0, 1.0)))

    if values.get('centre_holes'):
        scheme.append(note('FrontView', u=axis_u, v=total,
                           text='DIN 332 - A, BOTH ENDS',
                           towards=(1.0, -1.0)))

    # The axial view carries the one diameter that is a real circle on it
    # and is worth restating: the largest.
    largest_fit = None
    for index, (dia, _length) in enumerate(steps):
        if abs(dia - largest) < 1e-9:
            largest_fit = fits.get(f'step{index + 1}_diameter')
            break
    scheme.append(diameter('TopView', largest, fit=largest_fit))

    return validate(scheme)


def dimension_spacer(values, fits=None):
    """
    A washer: two diameters and a thickness, and nothing else.

    The front view is a section, so its width is the outside diameter
    across the cut - which is where the OD is stated. The bore is a real
    circle only on the axial view, so it is stated there. Neither number
    appears twice; a dimension given on two views is one that can
    disagree with itself.
    """
    outer = values['outer_diameter']
    inner = values['inner_diameter']
    return validate([
        linear('FrontView', 'v', 0.0, values['thickness']),
        linear('FrontView', 'u', 0.0, outer,
               text=DIAMETER + format_value(outer)),
        diameter('TopView', inner, fit=(fits or {}).get('inner_diameter')),
    ])


def dimension_flanged_shaft(values, fits=None):
    """
    Flange plus plain shaft: the two lengths chained, the two diameters
    as leaders.
    """
    flange_thickness = 2.0          # lib_fasteners.FLANGE_THICKNESS
    flange_diameter = values['flange_radius'] * 2.0
    shaft_diameter = values['shaft_radius'] * 2.0
    shaft_height = values['shaft_height']
    total = flange_thickness + shaft_height
    axis_u = flange_diameter / 2.0

    return validate([
        linear('FrontView', 'v', 0.0, flange_thickness),
        linear('FrontView', 'v', flange_thickness, total),
        linear('FrontView', 'v', 0.0, total, edge='right'),
        note('FrontView', u=axis_u + flange_diameter / 2.0,
             v=flange_thickness / 2.0,
             text=DIAMETER + format_value(flange_diameter),
             towards=(1.0, 1.0)),
        note('FrontView', u=axis_u + shaft_diameter / 2.0,
             v=flange_thickness + shaft_height / 2.0,
             text=DIAMETER + format_value(shaft_diameter)),
    ])


def dimension_ball_bearing(values, fits=None):
    """
    A bearing carries exactly three dimensions: bore, outside diameter
    and width. Everything else about it is in the data table, because
    everything else about it is the manufacturer's business, not the
    fitter's.

    The tolerance classes come off the table too, so they are not
    repeated on the dimensions - ISO 15 sets them for the designation and
    a drawing restating them invites the two to drift apart.
    """
    import standards

    bearing = standards.ball_bearing(str(values['designation']).strip())
    return validate([
        linear('FrontView', 'v', 0.0, bearing['width']),
        linear('FrontView', 'u', 0.0, bearing['outside'],
               text=DIAMETER + format_value(bearing['outside'])),
        diameter('TopView', bearing['bore']),
    ])


def diameter_note_for_groove(groove, axis_u, centre):
    """The DIN 471 groove callout - its diameter and width in one note."""
    return note('FrontView',
                u=axis_u + groove['groove_diameter'] / 2.0,
                v=centre,
                text=(f"{DIAMETER}{format_value(groove['groove_diameter'])} × "
                      f"{format_value(groove['groove_width'])} DIN 471"),
                towards=(1.0, -1.0))


def depth_by_view(scheme):
    """
    How many dimension lines each view stacks on its margin edges.

    The layout has to reserve this room BEFORE anything is drawn, since
    the reservation comes out of the drawing area, which sets the scale,
    which decides where the geometry lands.

    Only the two margin edges are counted. Dimensions on the top and
    right go into the gap between views, which is not what the margin
    pays for, and counting them would shrink every drawing that used one.

    The two edges are counted separately and the LARGER wins, not the
    sum: the reservation is a single figure taken off both the left and
    the bottom of the cell, so four dimensions up the left need room for
    four, not for four plus whatever the bottom happens to carry.
    """
    per_edge = {}
    for item in scheme:
        if item['kind'] != 'linear':
            continue
        if item['edge'] not in ('bottom', 'left'):
            continue
        key = (item['view'], item['edge'])
        per_edge[key] = per_edge.get(key, 0) + 1

    depth = {}
    for (view, _edge), count in per_edge.items():
        depth[view] = max(depth.get(view, 0), count)
    return depth
