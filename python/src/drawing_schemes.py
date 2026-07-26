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


def glyph_width(char, size):
    """
    Rendered width of one character at 'size', in millimetres.

    A flat 0.55 of the font size per character was the first cut and it
    was too thin: it read the V-belt pulley's "⌀100 DATUM, 2× SPA"
    narrower than it prints. The width of a string depends on WHICH
    glyphs are in it - the diameter and multiplication signs and capitals
    are wide, a dot or an 'i' is thin - so it is summed per character
    against Arial's real proportions rather than averaged.

    This lives here, in the FreeCAD-free module, because two callers need
    the SAME answer: lib_techdraw sizes the mask it paints behind a label
    with it, and test_parts decides whether two labels collide with it. A
    mask narrower than the detector's box leaves geometry showing through
    the ends of a word that the test has already called clear.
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

    'start' and 'end' are offsets in millimetres from the view's minimum
    along 'axis' - 0 is the left edge for 'u', the bottom edge for 'v'.

    Prefer 'bottom' and 'left'. Those are the two edges the layout
    reserves room on, so stacking there is paid for; 'top' and 'right'
    borrow whatever gap happens to be next to the view and are not
    accounted for anywhere. The box housing put its length on 'top' and
    pushed the numerals to y=9.7 on a frame that starts at 10.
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

    Anchored by value rather than by position because the renderer
    recovers circles from the projection and knows what size each one is,
    not which parameter it came from.

    'datum' letters the feature so a control frame can point at it. A
    runout called against datum A with no A anywhere on the sheet is not
    a tolerance, it is a sentence with the subject missing - and that is
    exactly what a scheme produces if it forgets this, because the
    generic pass used to letter fitted bores by itself.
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

    On a section a diameter is a distance between two flanks with the
    centreline between them, not a feature to be leadered at. Pointing a
    leader at the corner where a hub meets a face says "this edge is 40",
    which is not what is meant and is not a thing that can be measured -
    the reader has to already know it is a diameter to read it as one.

    Spans -value/2 to +value/2 about the view's centreline, so it does
    not care where the section's own edges fall. That matters: a section
    cut through a tooth gap is narrower than the part, so half the view
    width is not the axis.

    'datum' and 'roughness' let a functional bore carry its class, its
    datum triangle and its finish here rather than on the axial view.
    That is the point of moving it: on a gear the bore's diameter leader
    ran outward across the teeth, unreadable; on the section the bore is
    a clean pair of walls and the marks have room.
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

    Everything that is a callout rather than a distance rides on this -
    hole patterns, thread designations, chamfers. They differ only in
    what the string says.
    """
    return {'kind': 'note', 'view': view, 'u': float(u), 'v': float(v),
            'text': text, 'towards': towards, 'from_axis': False}


def bolt_circle(view, diameter):
    """
    The chain-dash circle a bolt pattern is spaced on - its PCD.

    A construction circle, not an edge of the part, so nothing in the
    projection carries it: the holes sit ON it but it is not drawn
    anywhere. Without it the four hole crosses are just four holes, and a
    reader cannot see they lie on a circle or read the PCD off the view.
    """
    return {'kind': 'bolt_circle', 'view': view, 'diameter': float(diameter)}


def radial_note(view, radius_at, v, text, towards=(1.0, -1.0)):
    """
    A leader onto a rotational feature, with u measured from the AXIS
    rather than from the edge of the view.

    Which is the only way to point at something on a section. A section's
    width is not a diameter you can compute: a sprocket cut through a
    tooth gap is 76.1 across on an 83.7 part, so 'half the view width' is
    not the centreline and a note placed that way lands in the wrong
    place by three millimetres.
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

    # The keyway and the retaining groove keep their POSITION on the view
    # - a keyway length here, a groove centre there - but their SIZE goes
    # to the feature table now. On a shaft with a keyed step next to a
    # grooved one, "8 x 4 DIN 6885" and "d19 x 1.35 DIN 471" were two
    # 25 mm strings leadered into the same crowded middle third, piled on
    # top of the step diameters. Where a feature IS belongs on the view;
    # what it IS belongs in the table, exactly as a gear's tooth form
    # does.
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
    Flange plus plain shaft: the two lengths chained, the flange diameter
    as a leader, the shaft diameter across the axis.

    The SHAFT diameter is dimensioned rather than leadered because it is
    the locating feature and so carries an ISO 286 class and a finish to
    match; a leader with three things hanging off it says that badly.

    It cannot go on the axial view, which was the obvious first choice
    and is wrong here. TechDraw's Direction points from the part TOWARDS
    the viewer, so the (0, 0, -1) axial view looks at this part from
    UNDERNEATH - and the flange is the wider end, so it covers the shaft
    completely. Measured: that view exposes exactly one circle, r=20.
    There is no ⌀16 edge on it to anchor a diameter against.

    A fitted surface takes a finish with it. A shaft held to h7 and left
    on the general Ra 3.2 is a contradiction - that roughness is a
    sizeable fraction of the tolerance band, so the surface cannot hold
    the class it claims.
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


def _disc_stations(body_width, hub_diameter, hub_length):
    """
    A disc sitting on z=0 with its hub standing proud of the +Z face.

    The layout every gear, sprocket and V-belt pulley in the catalog
    uses: body 0..W, hub W..W+L.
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
    A timing pulley does NOT sit on z=0.

    Its bottom flange is built at z = -flange_thickness, so the view's
    minimum is one flange below the belt face. Measuring the belt width
    from the minimum would state it a flange thickness out - 14 instead
    of 15 on the shipped default. See lib_gears.create_timing_pulley.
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
    The scheme every gear, sprocket and pulley in the catalog shares.

    They differ in what their teeth are and in nothing else that a
    drawing states: each is a disc of some outside diameter and width,
    with an optional hub standing proud of one face, bored and keyed.

    What is NOT here is deliberate. Module, tooth count, pitch and root
    diameters, pressure angle, helix angle and profile shift are cutting
    data, not dimensions - you cannot put an arrow on "module 2" - and
    they belong in the table these parts already carry. The drawing
    states what a machinist turns and bores; the table states what the
    hobber needs.

    The bore is the datum. It is the surface the part is located on, so
    it is what the runout is called against, and lettering it here is
    what stops that runout referring to a datum the sheet never defines.

    'stations' are (start, end) pairs along the axis as offsets from the
    view's own minimum, and 'total' is the whole projected length. They
    are passed in rather than derived from a width and a hub because the
    parts do not all start at zero: a timing pulley's bottom flange sits
    a millimetre BELOW the belt face, so measuring its belt width from
    the view minimum would state it one flange thickness out.
    """
    scheme = [linear('FrontView', 'v', start, end) for start, end in stations]

    spanned = stations[-1][1] - stations[0][0] if stations else 0.0
    if len(stations) > 1 or abs(total - spanned) > 1e-6:
        scheme.append(linear('FrontView', 'v', 0.0, total, edge='right'))

    scheme.append(diameter('TopView', outside, text=outside_text))

    # The bore goes on the SECTION, across the axis - NOT a leader on the
    # axial view. On a gear or sprocket that leader ran from the bore
    # outward at 45 degrees straight across the tooth profile, where it
    # was lost in the teeth and crossed the pitch and root circles. On
    # the section the bore is a clean pair of walls with the centreline
    # between them, its fit, datum and finish all with room to sit.
    scheme.append(axial_diameter('FrontView', bore, fit=bore_fit, datum='A',
                                 roughness=roughness))

    # The hub goes on the SECTION, not on the axial view. The axial view
    # looks at the face the hub is not on, so the hub circle is a hidden
    # edge there and cannot be dimensioned - measured: no gear, pulley or
    # sprocket has its hub diameter among the visible circles. On the
    # section it is a plain silhouette, which is where a gear drawing
    # states it anyway.
    #
    # ACROSS the axis, not leadered at the corner where the hub meets the
    # face. A leader there says "this edge is 40", which is not a
    # measurable thing and reads as a diameter only if you already knew
    # it was one.
    if hub_diameter > 0 and len(stations) > 1:
        scheme.append(axial_diameter('FrontView', hub_diameter))

    # No keyway callout here. standards.keyway_rows already puts one in
    # the cutting-data table of every one of these parts that has a
    # table, and states it BETTER: the width with its P9 or Js9 class,
    # and bore + t2 rather than t2 alone, because t2 measured from the
    # bore wall is not something anybody can gauge on a finished part.
    # A leader repeating it in a second, weaker form is how a drawing
    # ends up contradicting itself.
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
    As the spur gear. The helix angle and hand are cutting data and stay
    in the table - a helix angle is not a distance and has no arrow.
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
    A timing pulley is dimensioned over its FLANGES, because that is the
    silhouette a caliper meets. The toothed outside diameter is smaller
    and is in the table with the pitch diameter and the PLD.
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
    A sprocket. Its tip diameter is stated for reference only - ISO 606
    fixes it from the chain and the tooth count, so it is a consequence
    of the cutting data rather than something a machinist works to.
    """
    import standards

    geometry = standards.sprocket_geometry(str(values['chain']).strip(),
                                           int(values['teeth']))
    outside = 2.0 * geometry['outside_radius']

    # Duplex is two plates a transverse pitch apart, not two plates
    # touching - see lib_sprockets.create_sprocket.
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

    The datum diameter is what the pulley is ordered by and what sets the
    drive ratio, so it is dimensioned; the outside diameter is a
    consequence of it and is stated for REFERENCE, in brackets. That is
    the way round a pulley drawing does it, and the reverse of what this
    part used to do.

    The groove itself is not called out here. It has a cutting-data
    table now - section, datum width, height above and depth below the
    datum line, angle, pitch and edge distance - which is where a groove
    is specified, exactly as a gear's tooth form is. A leader reading
    "34 degrees x 8 deep" was never enough to cut one from.

    The datum diameter is not called out on the view either, for the
    same reason: the table states it (Datum dia dw) along with the belt
    section and the groove count. It used to be a leader here reading
    "d100 DATUM, 2x SPA", 30 mm of text that landed on top of the overall
    width and the groove pitch on the right of the section - the redundant
    note restating the table in the one place it collided. The section
    plus the table are complete without it.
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

    # Groove spacing, which the table gives as a number but which reads
    # far better as a dimension between two groove centres.
    if int(values['grooves']) > 1:
        edge = values['edge_distance']
        scheme.append(linear('FrontView', 'v', edge,
                             edge + values['groove_pitch'], edge='right'))
    return validate(scheme)


def dimension_hex_bolt(values, fits=None):
    """
    An ISO 4014 hex bolt.

    The length that matters is UNDER THE HEAD - that is what a bolt is
    ordered by and what decides whether it reaches - so the head height
    and the shank are dimensioned separately rather than as one overall.

    Its thread has to be a leader on the side view. The axial view looks
    at the bearing face of the head, so the shank is directly behind the
    hexagon and is a hidden edge there: measured, the hex bolt had no
    dimensionable circle on that view at all, which is why the sheet had
    none.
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
        # Across flats is the spanner size, so it is stated on the view
        # that actually shows the flats - and it is the whole height of
        # that view, the hexagon being built with its flats normal to Y.
        linear('TopView', 'v', 0.0, thread['across_flats'],
               text=f"{format_value(thread['across_flats'])} A/F"),
    ])


def dimension_socket_screw(values, fits=None):
    """
    A DIN 912 socket head cap screw.

    Unlike the hex bolt, both its circles are on the axial view: the head
    is the larger diameter and stands clear of the shank in silhouette
    even though it is behind it. The socket is not - it is machined into
    the far face - so the key size is a note.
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
        # A quarter of the way up, not half: the overall length on
        # the opposite edge prints its value at the middle of its span,
        # and a leader level with it lands straight on top. A third was
        # not far enough - it cleared the socket screw and collided on
        # the hex bolt, whose head is a larger share of its length.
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

    The shoulder is the reason the part exists - it is the ground
    bearing surface a lever or roller turns on - so its diameter and its
    length are the two dimensions that matter, and they are stated
    before anything about the head.

    The thread designation is NOT here: the catalog already carries a
    thread_note of 'M{d} - 6g', which is printed on the sheet with its
    tolerance class. Stating it a second time without the class would be
    the weaker of two contradictory callouts.

    z=0 is the underside of the head, so the part runs from -l-b up to
    +k and the view's bottom is the thread end.

    The shoulder is a fitted surface, so it carries a finish to match its
    f9 class: a running shoulder ground to a general Ra 3.2 is a
    contradiction, since you cannot hold f9 on a surface that rough.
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

    The bolt circle is the dimension the part exists for and the one the
    sheet did not have. It cannot be a diameter dimension: a PCD is a
    construction circle with no edge anywhere in the geometry, so there
    is nothing for a diameter arrow to touch. It is a hole-pattern
    callout instead - '4x ⌀9 EQ SP on ⌀75 PCD' - which is how a flange
    drawing states it anyway, and which carries the hole count too.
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

    Centre height is the whole point of the component - it is what sets
    where the shaft runs - and the sheet did not state it. Nor did it
    state the bolt spacing, without which the part cannot be mounted.

    Its bore axis is Y, so unlike every other bored part here the bore
    is a circle on the FRONT view and not on the axial one. The block
    is also not sectioned, for the same reason: the cut plane is XZ and
    would slice across the bore rather than along it.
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

    Its extents were already on the sheet; its THICKNESS was not, and
    without that the part cannot be made - the extents alone describe a
    solid block. Both legs are dimensioned, because they are separate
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

    Same gap as the bracket: the sheet gave three extents and no wall
    thickness, which describes a solid block rather than a box. The
    front view is a section, so the wall and the floor are both plainly
    there to be dimensioned.
    """
    wall = values['wall_thickness']
    return validate([
        linear('FrontView', 'u', 0.0, wall),
        linear('FrontView', 'u', 0.0, values['outer_length']),
        linear('FrontView', 'v', 0.0, wall),
        linear('FrontView', 'v', 0.0, values['total_height'], edge='right'),
        linear('TopView', 'v', 0.0, values['outer_width']),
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
    per_view = {}
    for (view, _edge), count in depth_by_edge(scheme).items():
        per_view[view] = max(per_view.get(view, 0), count)
    return per_view


def depth_by_edge(scheme):
    """
    How many dimension lines each (view, edge) stacks, for the two margin
    edges only.

    The left and the bottom are reserved independently - the left shifts
    a view sideways, the bottom eats its height - so they have to be
    counted apart. Rolling them together and taking the max, which
    depth_by_view still does for the dense-layout decision, over-reserves
    the quieter edge and was dropping scale steps.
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
