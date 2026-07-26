"""
Per-part dimension schemes.

WHY: one generic pass dimensioned every part from geometry alone - overall
extents plus a few circles picked by size - which cannot tell a bolt circle
from a fillet, so it left real gaps (no PCD, no step lengths, no hole
positions). Parts were built from named parameters, so a scheme states which
of those numbers belong on the drawing and where; dimensions come from the
parameters and are only POSITIONED using the geometry, not guessed from it.

COORDINATES: schemes work in PROJECTED view coordinates, as offsets from the
view's own minimum, never model coordinates - TechDraw re-centres every view
on the solid's bounding box, so absolute model position is gone (see
python/CLAUDE.md). Offset 0 is the left edge for 'u', the bottom for 'v'.
Measured axis mapping: FrontView u<-X, v<-Z; TopView u<-X, v<-Y.

Must never import FreeCAD: this also loads inside LabVIEW's Python, which has
none.
"""

DIAMETER = '⌀'


# Default edge when a scheme does not say: distances across a view read below
# it, distances along it read to the left - the ordinary convention.
DEFAULT_EDGE = {'u': 'bottom', 'v': 'left'}

VALID_EDGES = ('bottom', 'left', 'top', 'right')
VALID_AXES = ('u', 'v')


def step_starts(steps):
    """
    Where each step begins along the axis, and the total length.

    Steps run from z=0 up, so these double as the offsets a front-view
    dimension uses - projected v counts from the bottom, the z=0 end.
    """
    starts, total = [], 0.0
    for _, length in steps:
        starts.append(total)
        total += length
    return starts, total


def format_value(value):
    """
    A dimension as it should read: enough decimals to be true, no more.

    Two places then strip trailing zeros, NOT one place: a DIN 471 groove is
    1.35 wide and '1.4' asks for a groove the ring won't fit. Whole
    millimetres stay whole (30, not 30.00).
    """
    text = f"{float(value):.2f}".rstrip('0').rstrip('.')
    return text or '0'


def glyph_width(char, size):
    """
    Rendered width of one character at 'size', in millimetres.

    Summed per glyph against Arial's real proportions, not averaged: a flat
    0.55 factor read wide strings (⌀, ×, capitals) too thin. Lives in this
    FreeCAD-free module so both callers get the SAME answer - lib_techdraw
    sizes its label mask with it, test_parts tests collisions with it, and a
    mask narrower than the tested box fails silently.
    """
    if char in '⌀×Ø%':
        factor = 0.78
    elif char in 'mwMW':
        factor = 0.85
    elif char.isupper():
        factor = 0.70
    elif char in 'il.,\'':
        factor = 0.30
    elif char == ' ':
        factor = 0.30
    else:
        factor = 0.56
    return factor * size


def text_width(text, size):
    """Width of a whole string at 'size', in millimetres."""
    return sum(glyph_width(char, size) for char in text)


def linear(view, axis, start, end, text=None, edge=None, ref=False):
    """
    A distance between two positions on one view.

    'start'/'end' are mm offsets from the view's minimum along 'axis' - 0 is
    the left edge for 'u', the bottom for 'v'. Prefer 'bottom'/'left': the
    layout reserves room only on those edges, so 'top'/'right' borrow an
    unaccounted gap - the box housing's 'top' length pushed numerals to y=9.7
    on a frame starting at 10.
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


def diameter(view, value, text=None, fit=None, ref=False, angle=None,
             datum=None, roughness=None):
    """
    A diameter, anchored by matching 'value' against a measured circle.

    Anchored by value, not position: the renderer recovers circles from the
    projection and knows each one's size, not which parameter it came from.
    'datum' letters the feature so a control frame can reference it - a runout
    against datum A with no A on the sheet is a subject-less sentence.
    """
    if text is None:
        text = DIAMETER + format_value(value)
        if fit:
            text += ' ' + fit
    if ref:
        text = f"({text})"
    return {'kind': 'diameter', 'view': view, 'value': float(value),
            'text': text, 'angle': angle,
            'datum': datum, 'roughness': roughness}


def axial_diameter(view, value, text=None, fit=None, ref=False, edge='bottom',
                   datum=None, roughness=None):
    """
    A diameter dimensioned ACROSS the axis, the way a section states one.

    On a section a diameter is a distance between two flanks about the
    centreline, not a leadered feature - a leader at the hub/face corner says
    "this edge is 40", unmeasurable and readable as a diameter only if you
    already knew. Spans -value/2..+value/2 about the centreline, so it ignores
    where the section's own edges fall (a cut through a tooth gap is narrower
    than the part). 'datum'/'roughness' let a functional bore carry its class
    and finish here, where a gear bore's marks have room the toothed axial
    view denied them.
    """
    if text is None:
        text = DIAMETER + format_value(value)
        if fit:
            text += ' ' + fit
    if ref:
        text = f"({text})"
    if edge not in ('bottom', 'top'):
        raise ValueError("a diameter across the axis reads above or below it")
    return {'kind': 'linear', 'view': view, 'axis': 'u',
            'start': -float(value) / 2.0, 'end': float(value) / 2.0,
            'text': text, 'edge': edge, 'from_axis': True,
            'datum': datum, 'roughness': roughness,
            'diameter_value': float(value)}


def radius(view, value, text=None, angle=None):
    """A radius. One arrow, and an R rather than a diameter symbol."""
    if text is None:
        text = 'R' + format_value(value)
    return {'kind': 'radius', 'view': view, 'value': float(value),
            'text': text, 'angle': angle}


def note(view, u, v, text, towards=(1.0, -1.0)):
    """
    A leader with text on it, pointing at (u, v) offsets in the view.

    Every callout rather than distance rides on this - hole patterns,
    threads, chamfers - differing only in the string.
    """
    return {'kind': 'note', 'view': view, 'u': float(u), 'v': float(v),
            'text': text, 'towards': towards, 'from_axis': False}


def bolt_circle(view, diameter):
    """
    The chain-dash circle a bolt pattern is spaced on - its PCD.

    A construction circle, not a part edge, so nothing in the projection
    carries it; without it the hole crosses don't read as a circle or give
    the PCD.
    """
    return {'kind': 'bolt_circle', 'view': view, 'diameter': float(diameter)}


def radial_note(view, radius_at, v, text, towards=(1.0, -1.0)):
    """
    A leader onto a rotational feature, u measured from the AXIS not the view
    edge - the only way to point at something on a section.

    A section's width is not a computable diameter: a sprocket cut through a
    tooth gap is 76.1 across an 83.7 part, so 'half the view width' misses the
    centreline by 3 mm.
    """
    return {'kind': 'note', 'view': view, 'u': float(radius_at),
            'v': float(v), 'text': text, 'towards': towards,
            'from_axis': True}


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
    'bolt_circle': ('view', 'diameter'),
}


def validate(scheme):
    """
    Check a scheme is well formed, and return it as a list.

    Eager on purpose: a malformed descriptor otherwise surfaces as a
    dimension silently missing from a sheet - the hardest fault to notice.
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

    Step lengths chain up the left of the front view with the overall outside
    them: the convention, and a check - the chain must sum to the overall.
    Diameters go on as leaders per step, not across the silhouette; every step
    shares the axis, so dimensioning across stacks four lines through the
    middle - a leader points at the one surface it means.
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

    # Overall length on its own edge, not stacked outside the chain: a side of
    # its own costs no stack level, and on the flanged shaft that level was the
    # difference between 1:1 and 1:1.5.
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

    # Keyway and groove keep their POSITION here but their SIZE goes to the
    # feature table: "8 x 4 DIN 6885" and "d19 x 1.35 DIN 471" were two 25 mm
    # strings leadered into the same crowded middle, piled on the step
    # diameters. Where a feature IS belongs on the view; what it IS, in the
    # table.
    keyway = values.get('keyway')
    if keyway:
        index = int(keyway['step']) - 1
        _dia, length = steps[index]
        centre = starts[index] + length / 2.0
        half = keyway['length'] / 2.0
        scheme.append(linear('FrontView', 'v', centre - half, centre + half,
                             edge='right'))

    groove = values.get('retaining_groove')
    if groove:
        index = int(groove['step']) - 1
        _dia, length = steps[index]
        width = groove['groove_width']
        centre = starts[index] + length - 2.0 * width
        scheme.append(linear('FrontView', 'v', 0.0, centre, edge='right'))

    if values.get('end_chamfer'):
        scheme.append(note('FrontView', u=axis_u + steps[0][0] / 2.0, v=0.0,
                           text=chamfer_callout(values['end_chamfer']),
                           towards=(1.0, 1.0)))

    # Axial view carries the one real circle worth restating: the largest.
    largest_fit = None
    for index, (dia, _length) in enumerate(steps):
        if abs(dia - largest) < 1e-9:
            largest_fit = fits.get(f'step{index + 1}_diameter')
            break
    scheme.append(diameter('TopView', largest, fit=largest_fit))

    return validate(scheme)


def dimension_spacer(values, fits=None):
    """
    A washer: two diameters and a thickness.

    The front view is a section, so its width states the OD; the bore is a
    real circle only on the axial view and is stated there. Neither number
    appears twice - a dimension on two views can disagree with itself.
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
    Flange plus plain shaft: the two lengths chained, flange diameter
    leadered, shaft diameter across the axis.

    The shaft diameter is dimensioned not leadered because it's the locating
    feature, carrying an ISO 286 class and finish. It can't go on the axial
    view: Direction points from part TOWARDS viewer, so (0,0,-1) looks from
    UNDERNEATH and the wider flange covers the shaft - that view exposes one
    circle (r=20), no ⌀16 edge to anchor. A fitted surface takes a finish: h7
    left on general Ra 3.2 is a contradiction, the roughness eating the
    tolerance band.
    """
    import standards

    fits = fits or {}
    flange_thickness = 2.0          # lib_fasteners.FLANGE_THICKNESS
    flange_diameter = values['flange_radius'] * 2.0
    shaft_diameter = values['shaft_radius'] * 2.0
    shaft_height = values['shaft_height']
    total = flange_thickness + shaft_height
    axis_u = flange_diameter / 2.0

    shaft_fit = fits.get('shaft_radius')
    shaft_finish = standards.roughness('seat') if shaft_fit else None

    return validate([
        linear('FrontView', 'v', 0.0, flange_thickness),
        linear('FrontView', 'v', flange_thickness, total),
        linear('FrontView', 'v', 0.0, total, edge='right'),
        note('FrontView', u=axis_u + flange_diameter / 2.0,
             v=flange_thickness / 2.0,
             text=DIAMETER + format_value(flange_diameter),
             towards=(1.0, 1.0)),
        axial_diameter('FrontView', shaft_diameter, fit=shaft_fit,
                       roughness=shaft_finish, edge='top'),
    ])


def dimension_ball_bearing(values, fits=None):
    """
    A bearing: bore, outside diameter, width, and nothing else.

    Everything else is the manufacturer's business, in the data table. The
    tolerance classes come off the table too, so they aren't repeated here -
    ISO 15 sets them for the designation and restating invites the two to
    drift apart.
    """
    import standards

    bearing = standards.ball_bearing(str(values['designation']).strip())
    return validate([
        linear('FrontView', 'v', 0.0, bearing['width']),
        linear('FrontView', 'u', 0.0, bearing['outside'],
               text=DIAMETER + format_value(bearing['outside'])),
        diameter('TopView', bearing['bore']),
    ])


def _disc_stations(body_width, hub_diameter, hub_length):
    """
    A disc on z=0 with its hub proud of the +Z face: body 0..W, hub W..W+L.

    The layout every gear, sprocket and V-belt pulley uses.
    """
    stations = [(0.0, body_width)]
    if hub_diameter > 0 and hub_length > 0:
        stations.append((body_width, body_width + hub_length))
    return stations


def _disc_total(body_width, hub_diameter, hub_length):
    if hub_diameter > 0 and hub_length > 0:
        return body_width + hub_length
    return body_width


def _pulley_stations(values):
    """
    Stations for a timing pulley, which does NOT sit on z=0.

    Its bottom flange is built at z=-flange_thickness, so the view minimum is
    one flange below the belt face; measuring belt width from the minimum
    states it a flange out (14 vs 15 on the default). See
    lib_gears.create_timing_pulley.
    """
    base = _pulley_base(values)
    belt = values['belt_width']
    stations = [(base, base + belt)]
    if values['hub_diameter'] > 0 and values['hub_length'] > 0:
        stations.append((base + belt, base + belt + values['hub_length']))
    return stations


def _pulley_base(values):
    style = str(values.get('flange_style', 'none')).strip().lower()
    thickness = values.get('flange_thickness', 0.0) or 0.0
    return thickness if style in ('both', 'one') else 0.0


def _pulley_total(values):
    base = _pulley_base(values)
    belt = values['belt_width']
    if values['hub_diameter'] > 0 and values['hub_length'] > 0:
        return base + belt + values['hub_length']
    style = str(values.get('flange_style', 'none')).strip().lower()
    top = values.get('flange_thickness', 0.0) if style == 'both' else 0.0
    return base + belt + (top or 0.0)


def _rotational_body(outside, stations, total, hub_diameter,
                     bore, bore_fit='H7', keyway_width=0.0, keyway_depth=0.0,
                     outside_text=None, roughness=None):
    """
    The scheme every gear, sprocket and pulley shares: a disc of some outside
    diameter and width, optional hub proud of one face, bored and keyed.

    Cutting data is deliberately absent - module, tooth count, pitch/root
    diameters, pressure/helix angle, profile shift - you can't arrow "module
    2"; it belongs in the table these parts carry. The bore is the datum: the
    located surface the runout is called against, so lettering it here stops
    that runout referring to a datum the sheet never defines.

    'stations' are (start, end) axis offsets from the view's own minimum,
    'total' the whole projected length. Passed in, not derived from width+hub,
    because the parts don't all start at zero: a pulley's bottom flange sits
    below the belt face.
    """
    scheme = [linear('FrontView', 'v', start, end) for start, end in stations]

    spanned = stations[-1][1] - stations[0][0] if stations else 0.0
    if len(stations) > 1 or abs(total - spanned) > 1e-6:
        scheme.append(linear('FrontView', 'v', 0.0, total, edge='right'))

    scheme.append(diameter('TopView', outside, text=outside_text))

    # Bore on the SECTION across the axis, NOT a leader on the axial view: on
    # a gear that leader ran outward through the tooth profile, crossing pitch
    # and root circles; on the section the bore is a clean pair of walls with
    # room for its fit, datum and finish.
    scheme.append(axial_diameter('FrontView', bore, fit=bore_fit, datum='A',
                                 roughness=roughness))

    # Hub on the SECTION, not the axial view: the axial view faces the side
    # the hub isn't on, so the hub circle is a hidden edge there (measured: no
    # gear, pulley or sprocket shows its hub diameter). ACROSS the axis, not
    # leadered at the corner - a corner leader reads as a diameter only if you
    # already knew.
    if hub_diameter > 0 and len(stations) > 1:
        scheme.append(axial_diameter('FrontView', hub_diameter))

    # No keyway callout: standards.keyway_rows already tables it, and better -
    # the width with its P9/Js9 class and bore+t2, not t2 alone (t2 from the
    # bore wall can't be gauged on a finished part). A weaker repeat would
    # contradict.
    return scheme


def dimension_spur_gear(values, fits=None):
    """A spur gear: tip diameter, face width, hub, bore. Rest is the table."""
    import standards

    geometry = standards.gear_geometry(
        values['module'], int(values['num_teeth']),
        values['pressure_angle'], values['profile_shift'])
    return validate(_rotational_body(
        outside=2.0 * geometry['tip_radius'],
        stations=_disc_stations(values['face_width'],
                                values['hub_diameter'],
                                values['hub_length']),
        total=_disc_total(values['face_width'], values['hub_diameter'],
                          values['hub_length']),
        hub_diameter=values['hub_diameter'],
        bore=values['bore_diameter'],
        bore_fit=(fits or {}).get('bore_diameter', 'H7'),
        keyway_width=values.get('keyway_width', 0.0),
        keyway_depth=values.get('keyway_depth', 0.0),
        roughness=standards.roughness('bore')))


def dimension_helical_gear(values, fits=None):
    """
    As the spur gear; helix angle and hand are cutting data, staying in the
    table - a helix angle is not a distance and has no arrow.
    """
    import standards

    geometry = standards.helical_gear_geometry(
        values['normal_module'], int(values['num_teeth']),
        values['helix_angle'], values['pressure_angle'],
        values['profile_shift'])
    return validate(_rotational_body(
        outside=2.0 * geometry['tip_radius'],
        stations=_disc_stations(values['face_width'],
                                values['hub_diameter'],
                                values['hub_length']),
        total=_disc_total(values['face_width'], values['hub_diameter'],
                          values['hub_length']),
        hub_diameter=values['hub_diameter'],
        bore=values['bore_diameter'],
        bore_fit=(fits or {}).get('bore_diameter', 'H7'),
        keyway_width=values.get('keyway_width', 0.0),
        keyway_depth=values.get('keyway_depth', 0.0),
        roughness=standards.roughness('bore')))


def dimension_timing_pulley(values, fits=None):
    """
    A timing pulley, dimensioned over its FLANGES - the silhouette a caliper
    meets. The toothed outside diameter is smaller and in the table with the
    pitch diameter and PLD.
    """
    import standards

    groove = standards.pulley_groove(str(values['profile']).strip(),
                                     int(values['teeth']))
    flanged = values.get('flange_diameter', 0.0) or groove['outside_diameter']
    return validate(_rotational_body(
        outside=flanged,
        stations=_pulley_stations(values),
        total=_pulley_total(values),
        hub_diameter=values['hub_diameter'],
        bore=values['bore_diameter'],
        bore_fit=(fits or {}).get('bore_diameter', 'H7'),
        keyway_width=values.get('keyway_width', 0.0),
        keyway_depth=values.get('keyway_depth', 0.0),
        roughness=standards.roughness('bore')))


def dimension_sprocket(values, fits=None):
    """
    A sprocket. Its tip diameter is for reference only - ISO 606 fixes it from
    the chain and tooth count, a consequence of the cutting data, not a target.
    """
    import standards

    geometry = standards.sprocket_geometry(str(values['chain']).strip(),
                                           int(values['teeth']))
    outside = 2.0 * geometry['outside_radius']

    # Duplex is two plates a transverse pitch apart, not touching - see
    # lib_sprockets.create_sprocket.
    width = geometry['tooth_width']
    if int(values['strands']) == 2:
        width = geometry['transverse_pitch'] + geometry['tooth_width']

    return validate(_rotational_body(
        outside=outside,
        stations=_disc_stations(width, values['hub_diameter'],
                                values['hub_length']),
        total=_disc_total(width, values['hub_diameter'],
                          values['hub_length']),
        hub_diameter=values['hub_diameter'],
        bore=values['bore_diameter'],
        bore_fit=(fits or {}).get('bore_diameter', 'H7'),
        keyway_width=values.get('keyway_width', 0.0),
        keyway_depth=values.get('keyway_depth', 0.0),
        outside_text=f"({DIAMETER}{format_value(outside)})",
        roughness=standards.roughness('bore')))


def dimension_v_belt_pulley(values, fits=None):
    """
    A V-belt pulley.

    The datum diameter is what the pulley is ordered by and sets the drive
    ratio, so it's dimensioned; the outside diameter is a consequence, stated
    for REFERENCE in brackets. The groove isn't called out here - it has a
    cutting-data table (section, datum width, heights, angle, pitch), where a
    groove is specified as a gear's tooth form is; a leader "34 degrees x 8
    deep" was never enough to cut one. The datum diameter isn't on the view
    either: the table gives it (Datum dia dw), and the old "d100 DATUM, 2x
    SPA" leader was 30 mm of text landing on the overall width and groove
    pitch.
    """
    import standards

    fits = fits or {}
    outside = values['outside_diameter']
    face = values['face_width']

    scheme = _rotational_body(
        outside=outside,
        stations=_disc_stations(face, values['hub_diameter'],
                                values['hub_length']),
        total=_disc_total(face, values['hub_diameter'],
                          values['hub_length']),
        hub_diameter=values['hub_diameter'],
        bore=values['bore_diameter'],
        bore_fit=fits.get('bore_diameter', 'H7'),
        outside_text=f"({DIAMETER}{format_value(outside)})",
        roughness=standards.roughness('bore'))

    # Groove spacing, which reads better as a dimension between two centres
    # than as the table's number.
    if int(values['grooves']) > 1:
        edge = values['edge_distance']
        scheme.append(linear('FrontView', 'v', edge,
                             edge + values['groove_pitch'], edge='right'))
    return validate(scheme)


def dimension_hex_bolt(values, fits=None):
    """
    An ISO 4014 hex bolt.

    The length that matters is under the head - what a bolt is ordered by and
    what decides whether it reaches - so head height and shank are dimensioned
    separately, not as one overall. The thread must be a leader on the side
    view: the axial view faces the head's bearing face with the shank hidden
    behind the hexagon, so it had no dimensionable circle at all.
    """
    import standards

    thread = standards.metric_thread(str(values['thread_size']).strip())
    head = thread['head_height']
    length = values['bolt_length']
    total = head + length

    return validate([
        linear('FrontView', 'v', 0.0, head),
        linear('FrontView', 'v', head, total),
        linear('FrontView', 'v', 0.0, total, edge='right'),
        radial_note('FrontView', thread['diameter'] / 2.0,
                    total * 0.25,
                    thread_callout(f"M{thread['diameter']:g}×"
                                   f"{format_value(thread['pitch'])}")),
        # Across flats is the spanner size, stated on the view that shows the
        # flats - the whole view height, the hexagon built with flats normal
        # to Y.
        linear('TopView', 'v', 0.0, thread['across_flats'],
               text=f"{format_value(thread['across_flats'])} A/F"),
    ])


def dimension_socket_screw(values, fits=None):
    """
    A DIN 912 socket head cap screw.

    Unlike the hex bolt, both circles show on the axial view: the head is the
    larger diameter and stands clear of the shank in silhouette. The socket is
    machined into the far face, so the key size is a note.
    """
    import standards

    screw = standards.socket_head_screw(str(values['thread_size']).strip())
    head = screw['head_height']
    length = values['screw_length']
    total = head + length

    return validate([
        linear('FrontView', 'v', 0.0, length),
        linear('FrontView', 'v', length, total),
        linear('FrontView', 'v', 0.0, total, edge='right'),
        diameter('TopView', screw['head_diameter']),
        # A quarter up, not half: the overall length prints at the middle of
        # its span and a leader level with it collides. A third cleared this
        # but hit the hex bolt, whose head is a bigger share of its length.
        radial_note('FrontView', screw['diameter'] / 2.0, total * 0.25,
                    thread_callout(f"M{screw['diameter']:g}×"
                                   f"{format_value(screw['pitch'])}")),
        radial_note('FrontView', 0.0, length + head / 2.0,
                    f"HEX SOCKET {format_value(screw['socket_across_flats'])}"
                    f" A/F",
                    towards=(-1.0, -1.0)),
    ])


def dimension_precision_shoulder_screw(values, fits=None):
    """
    An ISO 7379 shoulder screw.

    The shoulder is why the part exists - the ground bearing surface a lever
    or roller turns on - so its diameter and length come before anything about
    the head. The thread designation is not here: the catalog carries a
    thread_note 'M{d} - 6g' printed with its class, and a class-less repeat
    would be the weaker of two contradictory callouts. z=0 is the underside of
    the head, so the part runs -l-b to +k and the view bottom is the thread
    end. The shoulder is fitted, so it takes a finish to match its f9 class -
    a running shoulder at general Ra 3.2 is a contradiction.
    """
    import standards

    fits = fits or {}
    thread_length = values['b']
    shoulder = values['l']
    head = values['k']
    total = thread_length + shoulder + head

    shoulder_finish = (standards.roughness('seat')
                       if fits.get('ds') else None)

    return validate([
        linear('FrontView', 'v', 0.0, thread_length),
        linear('FrontView', 'v', thread_length, thread_length + shoulder),
        linear('FrontView', 'v', thread_length + shoulder, total),
        linear('FrontView', 'v', 0.0, total, edge='right'),
        diameter('TopView', values['ds'], fit=fits.get('ds'),
                 roughness=shoulder_finish),
        diameter('TopView', values['dk']),
        radial_note('FrontView', 0.0, total - head / 2.0,
                    f"HEX SOCKET {format_value(values['s'])} A/F",
                    towards=(-1.0, -1.0)),
    ])


def dimension_flange(values, fits=None):
    """
    A circular flange.

    The bolt circle is what the part exists for and the sheet lacked. It can't
    be a diameter dimension - a PCD is a construction circle with no edge for
    an arrow - so it's a hole-pattern callout ('4x ⌀9 EQ SP on ⌀75 PCD'),
    which carries the hole count too.
    """
    import standards

    fits = fits or {}
    outer = values['outer_diameter']
    pcd = values['bolt_circle_diameter']

    return validate([
        linear('FrontView', 'v', 0.0, values['thickness']),
        linear('FrontView', 'u', 0.0, outer,
               text=DIAMETER + format_value(outer)),
        diameter('TopView', values['bore_diameter'],
                 fit=fits.get('bore_diameter'), datum='A',
                 roughness=standards.roughness('bore')),
        bolt_circle('TopView', pcd),
        radial_note('TopView', pcd / 2.0, outer / 2.0,
                    hole_pattern(int(values['num_bolts']),
                                 values['bolt_hole_diameter'], pcd)),
    ])


def dimension_pillow_block(values, fits=None):
    """
    A pillow block.

    Centre height is the point of the component - it sets where the shaft runs
    - and was missing, as was the bolt spacing needed to mount it. Its bore
    axis is Y, so unlike every other bored part the bore is a circle on the
    FRONT view, not the axial one; it isn't sectioned either, since an XZ cut
    would slice across the bore, not along it.
    """
    import standards

    fits = fits or {}
    base = values['base_length']
    spacing = values['bolt_spacing']
    centre_height = values['center_height']
    total_height = centre_height + values['boss_diameter'] / 2.0

    return validate([
        # Height to the shaft axis, then the whole thing.
        linear('FrontView', 'v', 0.0, centre_height),
        linear('FrontView', 'v', 0.0, values['base_thickness'], edge='right'),
        linear('FrontView', 'v', 0.0, total_height, edge='right'),
        # Base length, and the mounting centres inside it.
        linear('FrontView', 'u', (base - spacing) / 2.0,
               (base + spacing) / 2.0),
        linear('FrontView', 'u', 0.0, base),
        diameter('FrontView', values['bore_diameter'],
                 fit=fits.get('bore_diameter'), datum='A',
                 roughness=standards.roughness('bore')),
        linear('TopView', 'v', 0.0, values['housing_width']),
        diameter('FrontView', values['boss_diameter']),
        linear('TopView', 'u', (base - values['pillar_width']) / 2.0,
               (base + values['pillar_width']) / 2.0),
        note('TopView', u=(base - spacing) / 2.0,
             v=values['housing_width'] / 2.0,
             text=(f"2× {format_value(values['bolt_hole_diameter'])} × "
                   f"{format_value(values['bolt_slot_length'])} SLOT"),
             towards=(-1.0, -1.0)),
    ])


def dimension_l_bracket(values, fits=None):
    """
    An L-bracket.

    Its extents were on the sheet; its thickness wasn't, and without it the
    extents describe a solid block. Both legs are dimensioned - separate
    features even where one parameter drives them.
    """
    thickness = values['thickness']
    return validate([
        linear('FrontView', 'u', 0.0, thickness),
        linear('FrontView', 'u', 0.0, values['length']),
        linear('FrontView', 'v', 0.0, thickness),
        linear('FrontView', 'v', 0.0, values['height'], edge='right'),
        linear('TopView', 'v', 0.0, values['width']),
    ])


def dimension_housing(values, fits=None):
    """
    A box housing.

    Same gap as the bracket: three extents and no wall thickness describe a
    solid block. The front view is a section, so the wall and floor are there
    to dimension.
    """
    wall = values['wall_thickness']
    return validate([
        linear('FrontView', 'u', 0.0, wall),
        linear('FrontView', 'u', 0.0, values['outer_length']),
        linear('FrontView', 'v', 0.0, wall),
        linear('FrontView', 'v', 0.0, values['total_height'], edge='right'),
        linear('TopView', 'v', 0.0, values['outer_width']),
    ])


def depth_by_view(scheme):
    """
    How many dimension lines each view stacks on its margin edges.

    The layout reserves this room before anything is drawn - the reservation
    comes off the drawing area, which sets the scale. Only the two margin
    edges count: top/right go into the gap between views, and counting them
    would shrink every drawing that used one. The two edges are taken
    separately and the LARGER wins, not the sum - the reservation is one
    figure off both the left and bottom of the cell.
    """
    per_view = {}
    for (view, _edge), count in depth_by_edge(scheme).items():
        per_view[view] = max(per_view.get(view, 0), count)
    return per_view


def depth_by_edge(scheme):
    """
    How many dimension lines each (view, edge) stacks, margin edges only.

    Left and bottom are reserved independently - the left shifts a view
    sideways, the bottom eats its height - so they're counted apart. Rolling
    them together (as depth_by_view still does for the dense-layout decision)
    over-reserves the quieter edge and dropped scale steps.
    """
    per_edge = {}
    for item in scheme:
        if item['kind'] != 'linear':
            continue
        if item['edge'] not in ('bottom', 'left'):
            continue
        key = (item['view'], item['edge'])
        per_edge[key] = per_edge.get(key, 0) + 1
    return per_edge
