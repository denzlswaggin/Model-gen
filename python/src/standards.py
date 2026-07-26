"""
Dimension tables from the engineering standards this generator builds to.

DELIBERATELY FreeCAD-FREE. parts_catalog.py promises it can be imported by
plain CPython (that is what lets labview_api.py run inside LabVIEW's own
Python session with no external process), and derive hooks are resolved
through parts_catalog, so anything a derive hook touches must import
cleanly without FreeCAD. Keep this module to data plus arithmetic.

Every lookup raises ValueError with the valid options listed, rather than
returning None. A derive hook runs AFTER coerce_args has done its min/max
checking, so it is the last thing standing between a bad input and
nonsense geometry - it has to fail loudly.

--------------------------------------------------------------------------
On the numbers
--------------------------------------------------------------------------
Values are nominal dimensions transcribed from the published standards and
are good for modelling, visualisation and 3D printing. They are NOT a
substitute for the standard itself: tolerance classes, fits and material
condition are not represented here at all. Check against the actual
standard or a supplier catalogue before anything gets manufactured.

Entries marked APPROX are tooth-form details that vary between belt
manufacturers. They produce a correct-looking and correctly-pitched
pulley, but verify against your belt supplier's pulley specification
before cutting metal.
"""

import math


# --------------------------------------------------------------------------
# ISO 4014 / ISO 4032 - metric coarse thread, hex bolt and nut dimensions
#   size -> (nominal diameter d, coarse pitch P,
#            width across flats s, bolt head height k)
# Supersedes the M4-M10 METRIC_THREADS table in lib_fasteners.py.
# --------------------------------------------------------------------------
METRIC_THREADS = {
    'M3':  (3.0,  0.5,   5.5,  2.0),
    'M4':  (4.0,  0.7,   7.0,  2.8),
    'M5':  (5.0,  0.8,   8.0,  3.5),
    'M6':  (6.0,  1.0,  10.0,  4.0),
    'M8':  (8.0,  1.25, 13.0,  5.3),
    'M10': (10.0, 1.5,  16.0,  6.4),
    'M12': (12.0, 1.75, 18.0,  7.5),
    'M14': (14.0, 2.0,  21.0,  8.8),
    'M16': (16.0, 2.0,  24.0, 10.0),
    'M18': (18.0, 2.5,  27.0, 11.5),
    'M20': (20.0, 2.5,  30.0, 12.5),
    'M22': (22.0, 2.5,  34.0, 14.0),
    'M24': (24.0, 3.0,  36.0, 15.0),
}

METRIC_SIZES = list(METRIC_THREADS)


def metric_thread(size):
    """ISO 4014 hex fastener dimensions for a coarse metric size."""
    try:
        d, pitch, across_flats, head_height = METRIC_THREADS[size]
    except KeyError:
        raise ValueError(
            f"Unknown thread size {size!r}. Known: {', '.join(METRIC_SIZES)}"
        )
    return {
        'diameter': d,
        'pitch': pitch,
        'across_flats': across_flats,
        'head_height': head_height,
        # ISO 68-1 profile: the minor diameter a tapped hole is modelled at.
        'minor_diameter': d - 1.0825 * pitch,
        'pitch_diameter': d - 0.6495 * pitch,
    }


# --------------------------------------------------------------------------
# ISO 4183 / DIN 2211 - V-belt pulley grooves
#
# A V-belt pulley is specified from its DATUM diameter, not its outside
# diameter. The datum line is where the belt's neutral layer sits, so it
# is what sets the speed ratio; the outside diameter is a consequence of
# it and of how far the groove stands proud. Quoting a pulley by its
# outside diameter - which is what this part used to do - gets the ratio
# wrong by twice the height above the datum line on every pulley.
#
# Per profile:
#   lw       datum width: the groove width AT the datum diameter
#   ha       height of the datum line above the groove's outer edge
#   hf       groove depth BELOW the datum line
#   e        centre distance between adjacent grooves
#   f        centre of the outermost groove to the end face
#   swap     datum diameter at or below which the groove is 34 rather
#            than 38 degrees. A small pulley bends the belt harder, and
#            the belt's own section widens as it bends, so the groove has
#            to close up to keep the flanks in contact.
#
# NOT VERIFIED against a supplier catalogue or a physical pulley - these
# come from the published tables, the same standing caveat as every other
# dimension table in this file. The root is modelled as a plain trapezoid
# too: a real groove has a small radius at the bottom which is not
# dimensioned here.
# --------------------------------------------------------------------------
# profile -> (lw, ha, hf, e, f, swap)
V_BELT_GROOVES = {
    # Narrow section, DIN 2211-1
    'SPZ': (8.5, 2.0, 9.0, 12.0, 8.0, 80.0),
    'SPA': (11.0, 2.75, 11.0, 15.0, 10.0, 118.0),
    'SPB': (14.0, 3.5, 14.0, 19.0, 12.5, 190.0),
    'SPC': (19.0, 4.8, 19.0, 25.5, 17.0, 315.0),
    # Classical section, DIN 2217-1. Same widths, shallower grooves.
    'Z': (8.5, 2.0, 7.0, 12.0, 7.0, 80.0),
    'A': (11.0, 2.75, 8.7, 15.0, 9.0, 118.0),
    'B': (14.0, 3.5, 10.8, 19.0, 11.5, 190.0),
    'C': (19.0, 4.8, 14.3, 25.5, 16.0, 315.0),
}

V_BELT_PROFILES = ['SPZ', 'SPA', 'SPB', 'SPC', 'Z', 'A', 'B', 'C']


def v_belt_groove(profile, datum_diameter):
    """
    Groove geometry for one V-belt profile at a given datum diameter.

    Everything a pulley drawing has to state, worked out from the two
    things a user actually chooses: which belt, and what datum diameter.
    """
    key = str(profile).strip().upper()
    try:
        lw, ha, hf, pitch, edge, swap = V_BELT_GROOVES[key]
    except KeyError:
        raise ValueError(
            f"Unknown V-belt profile {profile!r}. "
            f"Known: {', '.join(V_BELT_PROFILES)}")

    if datum_diameter <= 0:
        raise ValueError("Datum diameter must be positive")

    angle = 34.0 if datum_diameter <= swap else 38.0
    half = math.tan(math.radians(angle / 2.0))

    # The groove is a trapezoid: lw wide at the datum line, opening out
    # above it and closing in below.
    top_width = lw + 2.0 * ha * half
    root_width = lw - 2.0 * hf * half
    if root_width <= 0:
        raise ValueError(
            f"A {key} groove at {angle:g} degrees closes to nothing "
            f"{hf:g} mm below the datum line - the flanks cross"
        )

    outside = datum_diameter + 2.0 * ha
    root_diameter = datum_diameter - 2.0 * hf
    if root_diameter <= 0:
        raise ValueError(
            f"A {key} groove is {hf:g} mm deep below the datum line, which "
            f"a {datum_diameter:g} mm datum diameter cannot carry"
        )

    return {
        'profile': key,
        'datum_diameter': float(datum_diameter),
        'outside_diameter': outside,
        'root_diameter': root_diameter,
        'angle': angle,
        'datum_width': lw,
        'top_width': top_width,
        'root_width': root_width,
        'above_datum': ha,
        'below_datum': hf,
        'depth': ha + hf,
        'pitch': pitch,
        'edge_distance': edge,
    }


def v_belt_pulley_width(profile, grooves):
    """Face width for a given number of grooves: (z-1) pitches plus two edges."""
    groove = v_belt_groove(profile, 100.0)      # width does not depend on it
    count = int(grooves)
    if count < 1:
        raise ValueError("A pulley needs at least one groove")
    return (count - 1) * groove['pitch'] + 2.0 * groove['edge_distance']


# --------------------------------------------------------------------------
# DIN 912 - socket head cap screws
#
# Lived in lib_fasteners, which imports FreeCAD, so nothing running in
# LabVIEW's interpreter could read it - including the drawing schemes.
# It is a dimension table, so it belongs here with the rest of them.
# --------------------------------------------------------------------------
# size -> (thread diameter, head diameter, head height, socket across flats)
SOCKET_HEAD_SCREWS = {
    'M4': (4.0, 7.0, 4.0, 3.0),
    'M5': (5.0, 8.5, 5.0, 4.0),
    'M6': (6.0, 10.0, 6.0, 5.0),
    'M8': (8.0, 13.0, 8.0, 6.0),
    'M10': (10.0, 16.0, 10.0, 8.0),
}


def socket_head_screw(size):
    """DIN 912 socket head cap screw dimensions for a coarse metric size."""
    try:
        d, head_diameter, head_height, socket = SOCKET_HEAD_SCREWS[size]
    except KeyError:
        raise ValueError(
            f"Unknown socket head screw size {size!r}. "
            f"Known: {', '.join(sorted(SOCKET_HEAD_SCREWS))}"
        )
    return {
        'diameter': d,
        'head_diameter': head_diameter,
        'head_height': head_height,
        'socket_across_flats': socket,
        'pitch': metric_thread(size)['pitch'],
    }


# --------------------------------------------------------------------------
# DIN 6885-1 - parallel keys and their keyways
#   (shaft diameter upper bound, key width b, key height h,
#    shaft keyway depth t1, hub keyway depth t2)
#
# Bands are "over the previous bound, up to and including this one".
# t1 is measured from the shaft surface inwards; t2 from the bore surface
# outwards, which is the "depth above bore" the V-belt pulley already asks
# the user for by hand.
# --------------------------------------------------------------------------
PARALLEL_KEYS = [
    (8.0,    2.0,  2.0,  1.2, 1.0),
    (10.0,   3.0,  3.0,  1.8, 1.4),
    (12.0,   4.0,  4.0,  2.5, 1.8),
    (17.0,   5.0,  5.0,  3.0, 2.3),
    (22.0,   6.0,  6.0,  3.5, 2.8),
    (30.0,   8.0,  7.0,  4.0, 3.3),
    (38.0,  10.0,  8.0,  5.0, 3.3),
    (44.0,  12.0,  8.0,  5.0, 3.3),
    (50.0,  14.0,  9.0,  5.5, 3.8),
    (58.0,  16.0, 10.0,  6.0, 4.3),
    (65.0,  18.0, 11.0,  7.0, 4.4),
    (75.0,  20.0, 12.0,  7.5, 4.9),
    (85.0,  22.0, 14.0,  9.0, 5.4),
    (95.0,  25.0, 14.0,  9.0, 5.4),
    (110.0, 28.0, 16.0, 10.0, 6.4),
    (130.0, 32.0, 18.0, 11.0, 7.4),
]

_KEY_MIN_SHAFT = 6.0


def parallel_key(shaft_diameter):
    """
    DIN 6885-1 keyway for a shaft (or bore) of this diameter.

    'hub_depth' is what a gear, pulley or sprocket bore needs: how far the
    keyway extends beyond the bore radius.
    """
    if shaft_diameter <= _KEY_MIN_SHAFT:
        raise ValueError(
            f"DIN 6885 keyways start above {_KEY_MIN_SHAFT:g} mm shaft "
            f"diameter; got {shaft_diameter:g} mm"
        )
    for upper, width, height, shaft_depth, hub_depth in PARALLEL_KEYS:
        if shaft_diameter <= upper:
            return {
                'width': width,
                'height': height,
                'shaft_depth': shaft_depth,
                'hub_depth': hub_depth,
            }
    raise ValueError(
        f"Shaft diameter {shaft_diameter:g} mm is above the largest DIN 6885 "
        f"band in this table ({PARALLEL_KEYS[-1][0]:g} mm)"
    )


# --------------------------------------------------------------------------
# DIN 471 - external retaining rings (circlips) for shafts
#   shaft diameter -> (groove diameter d2, groove width m, ring thickness s)
# --------------------------------------------------------------------------
RETAINING_RINGS_EXTERNAL = {
    6.0:  (5.7,  0.8,  0.7),
    8.0:  (7.6,  0.9,  0.8),
    10.0: (9.6,  1.1,  1.0),
    12.0: (11.5, 1.1,  1.0),
    15.0: (14.3, 1.1,  1.0),
    16.0: (15.2, 1.1,  1.0),
    20.0: (19.0, 1.35, 1.2),
    25.0: (23.9, 1.35, 1.2),
    30.0: (28.6, 1.6,  1.5),
    35.0: (33.0, 1.85, 1.75),
    40.0: (37.5, 1.85, 1.75),
    45.0: (42.5, 1.85, 1.75),
    50.0: (47.0, 2.15, 2.0),
    55.0: (52.0, 2.15, 2.0),
    60.0: (57.0, 2.15, 2.0),
}


def retaining_ring_groove(shaft_diameter, tolerance=0.5):
    """
    DIN 471 groove for the nearest tabulated shaft size.

    Retaining rings are made for specific nominal shaft diameters, not for
    arbitrary ones, so this snaps to the nearest listed size and refuses if
    the shaft is further than 'tolerance' from any of them - a groove cut
    for the wrong ring is worse than no groove.
    """
    nearest = min(RETAINING_RINGS_EXTERNAL, key=lambda d: abs(d - shaft_diameter))
    if abs(nearest - shaft_diameter) > tolerance:
        sizes = ', '.join(f"{d:g}" for d in sorted(RETAINING_RINGS_EXTERNAL))
        raise ValueError(
            f"No DIN 471 ring for a {shaft_diameter:g} mm shaft "
            f"(nearest is {nearest:g}). Available: {sizes}"
        )
    groove_diameter, groove_width, ring_thickness = RETAINING_RINGS_EXTERNAL[nearest]
    return {
        'nominal_shaft': nearest,
        'groove_diameter': groove_diameter,
        'groove_width': groove_width,
        'ring_thickness': ring_thickness,
        'groove_depth': (shaft_diameter - groove_diameter) / 2.0,
    }


# --------------------------------------------------------------------------
# ISO 606 - roller chain
#   designation -> (pitch p, roller diameter d1, inner width b1,
#                   plate thickness)
# B series is the European/British range, A series the ANSI one.
# --------------------------------------------------------------------------
# The fifth column is the TRANSVERSE pitch: the centre distance between
# two strands of a duplex chain, and therefore between the two tooth
# plates of a duplex sprocket.
ROLLER_CHAINS = {
    '05B': (8.000,   5.00,  3.00, 0.8,  5.64),
    '06B': (9.525,   6.35,  5.72, 1.3, 10.24),
    '08B': (12.700,  8.51,  7.75, 1.6, 13.92),
    '10B': (15.875, 10.16,  9.65, 1.7, 16.59),
    '12B': (19.050, 12.07, 11.68, 1.8, 19.46),
    '16B': (25.400, 15.88, 17.02, 4.0, 31.88),
    '20B': (31.750, 19.05, 19.56, 4.5, 36.45),
    '35':  (9.525,   5.08,  4.68, 1.3, 10.13),
    '40':  (12.700,  7.92,  7.85, 1.5, 14.38),
    '50':  (15.875, 10.16,  9.40, 2.0, 18.11),
    '60':  (19.050, 11.91, 12.57, 2.4, 22.78),
}

CHAIN_SIZES = list(ROLLER_CHAINS)


def roller_chain(designation):
    """ISO 606 / ANSI B29.1 chain dimensions."""
    try:
        (pitch, roller_diameter, inner_width, plate_thickness,
         transverse_pitch) = ROLLER_CHAINS[designation]
    except KeyError:
        raise ValueError(
            f"Unknown chain {designation!r}. Known: {', '.join(CHAIN_SIZES)}"
        )
    return {
        'pitch': pitch,
        'roller_diameter': roller_diameter,
        'inner_width': inner_width,
        'plate_thickness': plate_thickness,
        'transverse_pitch': transverse_pitch,
        # ISO 606 seating curve: the pocket the roller sits in is cut
        # slightly larger than the roller so the chain can articulate.
        'seating_radius': 0.5025 * roller_diameter + 0.05,
        # Tooth is kept just inside the chain's inner width so the link
        # plates clear the sprocket body.
        'tooth_width': 0.93 * inner_width,
    }


def sprocket_pitch_diameter(pitch, teeth):
    """ISO 606 sprocket pitch diameter: the chain wraps as a polygon."""
    if teeth < 6:
        raise ValueError("A roller chain sprocket needs at least 6 teeth")
    return pitch / math.sin(math.pi / teeth)


# --------------------------------------------------------------------------
# Synchronous (timing) belt profiles
#   profile -> dict of tooth geometry
#
# 'pld' is the PITCH LINE DIFFERENTIAL, and it is the detail that separates
# a real pulley from a fake one. A timing belt's pitch line sits above the
# root of its teeth, i.e. OUTSIDE the pulley, so the pulley's outside
# diameter is SMALLER than its pitch diameter:
#
#       pitch_diameter = pitch * teeth / pi
#       outside_diameter = pitch_diameter - 2 * pld
#
# Ignore it and the drive is geometrically wrong even though it looks right.
#
# HTD and GT are curvilinear (rounded) teeth described by a radius; T
# profiles are trapezoidal and described by a flank angle.
# --------------------------------------------------------------------------
# 'groove_width' is measured across the groove where it breaks out at the
# pulley's outside diameter, i.e. the width of the belt tooth at its base.
# The arc radius of a curvilinear groove is NOT stored - it is computed
# from the depth and the width by pulley_groove() below, because those
# three are not independent and a radius quoted on its own is very easy
# to get wrong: an earlier draft of this table had 2.33 mm for HTD5M,
# which leaves a 0.25 mm land between teeth where it should be about 1.8.
#
# The curvilinear widths here are the common ~0.6 x pitch tooth-to-land
# split. APPROX, as above - correct in proportion and sane in the land it
# leaves, but check a supplier's pulley drawing before cutting metal.
TIMING_BELTS = {
    'GT2':   {'pitch': 2.0,  'pld': 0.2540, 'groove_depth': 0.76, 'form': 'curvilinear', 'groove_width': 1.20},   # APPROX width
    'HTD3M': {'pitch': 3.0,  'pld': 0.3810, 'groove_depth': 1.17, 'form': 'curvilinear', 'groove_width': 1.83},   # APPROX width
    'HTD5M': {'pitch': 5.0,  'pld': 0.5715, 'groove_depth': 2.06, 'form': 'curvilinear', 'groove_width': 3.05},   # APPROX width
    'HTD8M': {'pitch': 8.0,  'pld': 0.6858, 'groove_depth': 3.38, 'form': 'curvilinear', 'groove_width': 4.88},   # APPROX width
    'T5':    {'pitch': 5.0,  'pld': 0.5000, 'groove_depth': 1.20, 'form': 'trapezoidal', 'flank_angle': 40.0, 'groove_width': 2.65},
    'T10':   {'pitch': 10.0, 'pld': 1.0000, 'groove_depth': 2.50, 'form': 'trapezoidal', 'flank_angle': 40.0, 'groove_width': 5.30},
}

BELT_PROFILES = list(TIMING_BELTS)


def timing_belt(profile):
    """Synchronous belt tooth geometry. See the module note on APPROX."""
    try:
        return dict(TIMING_BELTS[profile])
    except KeyError:
        raise ValueError(
            f"Unknown belt profile {profile!r}. Known: {', '.join(BELT_PROFILES)}"
        )


def pulley_diameters(profile, teeth):
    """
    Pitch and outside diameter for a timing pulley, applying the PLD.

    Returned separately because the pitch diameter is what the drive
    calculation uses and the outside diameter is what actually gets cut.
    """
    if teeth < 6:
        raise ValueError("A timing pulley needs at least 6 teeth")
    belt = timing_belt(profile)
    pitch_diameter = belt['pitch'] * teeth / math.pi
    return {
        'pitch_diameter': pitch_diameter,
        'outside_diameter': pitch_diameter - 2.0 * belt['pld'],
    }


MIN_SPROCKET_TEETH = 7


def sprocket_geometry(designation, teeth):
    """
    ISO 606 / ANSI B29.1 sprocket tooth space, solved out to the points
    and centres the profile is drawn from.

    The tooth space is not one curve but three, and they matter for
    different reasons:

      seating curve  - the pocket the roller actually sits in. Radius is
                       just over half the roller so the roller beds down
                       without binding. Subtends 120 - 90/z degrees.
      working curve  - the flank the roller rides up as the chain
                       articulates off the sprocket. Much larger radius,
                       tangent to the seating curve, and it is what stops
                       a chain climbing the teeth under load.
      topping curve  - the tooth tip, at the outside diameter.

    Note the tooth tip does NOT reach the top of the roller. The outside
    diameter p(0.6 + cot(pi/z)) deliberately leaves the roller standing
    proud, because the chain has to be able to roll off.

    Returned as plain numbers with no FreeCAD anywhere, so the tangency
    can be checked arithmetically rather than by looking at the solid.
    """
    chain = roller_chain(designation)
    teeth = int(teeth)
    if teeth < MIN_SPROCKET_TEETH:
        raise ValueError(
            f"A roller chain sprocket needs at least {MIN_SPROCKET_TEETH} "
            f"teeth, got {teeth}"
        )

    pitch = chain['pitch']
    roller = chain['roller_diameter']

    half_tooth_angle = math.pi / teeth              # half of one angular pitch
    pitch_radius = pitch / (2.0 * math.sin(half_tooth_angle))
    seating_radius = chain['seating_radius']
    root_radius = pitch_radius - seating_radius
    outside_radius = pitch * (0.6 + 1.0 / math.tan(half_tooth_angle)) / 2.0

    # Seating curve spans 120 - 90/z degrees, symmetric about the line
    # from the roller centre to the sprocket axis.
    seating_half = math.radians(60.0 - 45.0 / teeth)

    # Working curve (tooth flank) radius, ANSI B29.1 maximum profile:
    #
    #   F = d1 (0.8 cos(18 - 56/z) + 1.4 cos(17 - 64/z) - 1.3025) - 0.0015 in
    #
    # It is roughly 0.8 x the roller diameter and barely moves with tooth
    # count - about 7.4 down to 6.8 mm across the whole range for 08B.
    # Worth stating because it is easy to reach for a formula that grows
    # with z instead; one that goes as z^2 produces a flank so flat that
    # the tip lands past the tooth centreline and the profile self
    # intersects above ~38 teeth, which is well inside normal use.
    working_radius = roller * (
        0.8 * math.cos(math.radians(18.0 - 56.0 / teeth))
        + 1.4 * math.cos(math.radians(17.0 - 64.0 / teeth))
        - 1.3025
    ) - 0.0381

    # Where the seating curve hands over to the working curve. The roller
    # centre sits at (pitch_radius, 0); the inward direction from it is
    # -X, so the handover point is that direction swung by seating_half.
    handover = (
        pitch_radius - seating_radius * math.cos(seating_half),
        seating_radius * math.sin(seating_half),
    )

    # Working curve centre. Tangency means it lies on the line through
    # the handover point and the roller centre, working_radius away - on
    # the same side, so both curves stay concave and the flank continues
    # the pocket outward instead of kinking back into the tooth.
    offset = working_radius - seating_radius
    centre = (
        pitch_radius + offset * math.cos(seating_half),
        -offset * math.sin(seating_half),
    )

    # Tooth tip: where the working curve reaches the outside diameter.
    distance = math.hypot(*centre)
    projection = (outside_radius ** 2 + distance ** 2 - working_radius ** 2) / (2.0 * distance)
    under_root = outside_radius ** 2 - projection ** 2
    if under_root <= 0:
        raise ValueError(
            f"{designation} at {teeth} teeth: the working curve never reaches "
            f"the outside diameter"
        )
    perpendicular = math.sqrt(under_root)

    unit = (centre[0] / distance, centre[1] / distance)
    normal = (-unit[1], unit[0])
    tip = (projection * unit[0] + perpendicular * normal[0],
           projection * unit[1] + perpendicular * normal[1])
    tip_angle = math.atan2(tip[1], tip[0])

    handover_angle = math.atan2(handover[1], handover[0])
    if not handover_angle < tip_angle < half_tooth_angle:
        # Happens on chains whose roller is small for their pitch - among
        # the tabulated ones only ANSI 35, at 0.53 against 0.60-0.67 for
        # everything else. The seat is shallow, so the flank runs out of
        # room and the tooth would overhang its own gap. Every other
        # chain here is good past 240 teeth.
        ratio = roller / pitch
        raise ValueError(
            f"{designation} at {teeth} teeth is outside the ANSI maximum "
            f"profile: its roller is small for its pitch (ratio {ratio:.2f}), "
            f"so the flanks cross before reaching the tip. Use fewer teeth."
        )

    return {
        'pitch': pitch,
        'roller_diameter': roller,
        'teeth': teeth,
        'pitch_radius': pitch_radius,
        'pitch_diameter': 2.0 * pitch_radius,
        'root_radius': root_radius,
        'outside_radius': outside_radius,
        'seating_radius': seating_radius,
        'seating_half_angle': seating_half,
        'working_radius': working_radius,
        'working_centre': centre,
        'handover': handover,
        'tip': tip,
        'tip_angle': tip_angle,
        'half_tooth_angle': half_tooth_angle,
        'tooth_width': chain['tooth_width'],
        'transverse_pitch': chain['transverse_pitch'],
    }


def pulley_groove(profile, teeth):
    """
    Everything needed to draw one groove of a timing pulley.

    For a curvilinear profile the arc radius is SOLVED here rather than
    tabulated. The groove is an arc that bottoms out at depth d on the
    tooth centreline and breaks out of the outside diameter w apart, and
    those three constrain each other. Writing

        R    = outside radius,      Rr = R - depth
        A    = sqrt(R^2 - (w/2)^2)  (how far out the breakout points sit)
        Rc   = Rr + r               (arc centre, on the tooth centreline)

    and requiring the breakout points to lie on both circles gives

        r = (R^2 + Rr^2 - 2*Rr*A) / (2*(A - Rr))

    Note this makes r depend slightly on the tooth count, through R.
    That is not an artefact - it is why belt manufacturers publish groove
    data per tooth count rather than one radius per profile.
    """
    belt = timing_belt(profile)
    sizes = pulley_diameters(profile, teeth)

    outside_radius = sizes['outside_diameter'] / 2.0
    depth = belt['groove_depth']
    width = belt['groove_width']
    root_radius = outside_radius - depth
    half = width / 2.0

    if root_radius <= 0:
        raise ValueError(
            f"{teeth} teeth is too few for a {profile} groove - the groove "
            f"would cut past the centre of the pulley"
        )
    if half >= outside_radius:
        raise ValueError(f"{profile} groove is wider than the pulley")

    # Grooves must not run into each other: some land has to survive.
    # Defensive - no shipped profile can reach this, they all leave 29% or
    # more even at the minimum of 6 teeth. It guards a profile added later
    # or a groove_width edited upward.
    arc_pitch = math.pi * sizes['outside_diameter'] / teeth
    land = arc_pitch - width
    if land <= 0.1 * arc_pitch:
        raise ValueError(
            f"{teeth} teeth leaves only {land:.2f} mm of land between "
            f"{profile} grooves - use more teeth"
        )

    result = {
        'form': belt['form'],
        'pitch': belt['pitch'],
        'pitch_diameter': sizes['pitch_diameter'],
        'outside_diameter': sizes['outside_diameter'],
        'outside_radius': outside_radius,
        'root_radius': root_radius,
        'depth': depth,
        'width': width,
        'half_width': half,
        'breakout_x': math.sqrt(outside_radius ** 2 - half ** 2),
        'land': land,
    }

    if belt['form'] == 'curvilinear':
        breakout = result['breakout_x']
        denominator = 2.0 * (breakout - root_radius)
        if denominator <= 1e-9:
            raise ValueError(
                f"{profile} groove at {teeth} teeth has no valid arc - it is "
                f"too deep for its width"
            )
        result['arc_radius'] = (
            (outside_radius ** 2 + root_radius ** 2 - 2 * root_radius * breakout)
            / denominator
        )
        result['arc_centre'] = root_radius + result['arc_radius']
    else:
        half_angle = math.radians(belt['flank_angle'] / 2.0)
        result['flank_angle'] = belt['flank_angle']
        result['bottom_half_width'] = half - depth * math.tan(half_angle)
        if result['bottom_half_width'] <= 0:
            raise ValueError(
                f"{profile} flanks meet before reaching the bottom of the groove"
            )

    return result


# --------------------------------------------------------------------------
# ISO 53 / DIN 867 - involute spur gear geometry
#
# Pure arithmetic, so it lives here rather than in lib_common: a derive
# hook can use it, and it can be checked without FreeCAD.
# --------------------------------------------------------------------------

def involute(alpha):
    """
    Involute function inv(a) = tan(a) - a, with 'alpha' in radians.

    This is what positions the tooth flank correctly. The involute curve
    is generated from the BASE circle, but tooth thickness is specified at
    the PITCH circle, and inv() is the angular difference between the two.
    """
    return math.tan(alpha) - alpha


def gear_geometry(module, teeth, pressure_angle=20.0, profile_shift=0.0,
                  addendum_factor=1.0, dedendum_factor=1.25):
    """
    Every radius and angle needed to draw one involute spur gear tooth.

    module          - tooth size; pitch diameter = module * teeth
    teeth           - tooth count
    pressure_angle  - degrees, 20 is the modern standard (14.5 is legacy)
    profile_shift   - x, in modules. Positive shifts the tooth outward and
                      is how gears with few teeth avoid undercutting.

    'angular_tooth_half_thickness' is measured at the BASE circle, which
    is where the flank is drawn from, so it already folds in inv().
    """

    if teeth < 3:
        raise ValueError("A gear must have at least 3 teeth")
    if module <= 0:
        raise ValueError("Module must be positive")
    if not 0 < pressure_angle < 45:
        raise ValueError("Pressure angle must be between 0 and 45 degrees")

    alpha = math.radians(pressure_angle)
    pitch_radius = module * teeth / 2.0
    base_radius = pitch_radius * math.cos(alpha)
    tip_radius = pitch_radius + module * (addendum_factor + profile_shift)
    root_radius = pitch_radius - module * (dedendum_factor - profile_shift)

    if root_radius <= 0:
        raise ValueError(
            f"{teeth} teeth at module {module:g} gives a negative root radius; "
            f"increase the tooth count or the profile shift"
        )
    if tip_radius <= base_radius:
        raise ValueError(
            "Tip circle falls inside the base circle - there is no involute "
            "flank to draw. Increase the profile shift."
        )

    # Tooth thickness at the pitch circle, as an angle. Profile shift adds
    # material symmetrically about the pitch point, hence the 2*x*tan term.
    half_thickness_pitch = (math.pi / 2.0 + 2.0 * profile_shift * math.tan(alpha)) / teeth

    return {
        'pitch_radius': pitch_radius,
        'base_radius': base_radius,
        'tip_radius': tip_radius,
        'root_radius': root_radius,
        'pressure_angle_rad': alpha,
        'angular_pitch': 2.0 * math.pi / teeth,
        'half_thickness_pitch': half_thickness_pitch,
        # Rotate the flank by this to put the tooth symmetric about +X.
        'half_thickness_base': half_thickness_pitch + involute(alpha),
        # Undercut warning threshold for a standard full-depth tooth.
        'undercut_risk': teeth < (2.0 * addendum_factor / (math.sin(alpha) ** 2)) - profile_shift * 2,
    }


# --------------------------------------------------------------------------
# Derive hooks
#
# These turn the handful of parameters the LabVIEW UI collects into the
# full keyword argument set a geometry function takes. Registered on a
# catalog entry as 'derive'; see parts_catalog.resolve_args.
#
# They run inside labview_api.validate as well as inside the worker, which
# is why they must stay FreeCAD-free, and why raising ValueError with a
# readable message here is what puts a useful sentence in the LabVIEW
# error dialog before FreeCAD is ever launched.
# --------------------------------------------------------------------------

def derive_spur_gear(values):
    """
    Expand the spur gear UI parameters.

    The keyway is the interesting part: the user gives a bore diameter and
    DIN 6885 decides the key, instead of the user typing a width and a
    depth by hand and nothing checking they match the shaft - which is
    exactly what create_v_belt_pulley still makes them do.

    A bore at or below the smallest keyed shaft in DIN 6885 gets no
    keyway rather than an error, so small gears still build.
    """
    bore = values['bore_diameter']
    hub = values['hub_diameter']

    if bore <= 0:
        raise ValueError("Bore diameter must be positive")
    if hub > 0 and hub <= bore:
        raise ValueError(
            f"Hub diameter {hub:g} must be larger than the bore {bore:g}, "
            f"or 0 for no hub"
        )

    if bore > _KEY_MIN_SHAFT:
        key = parallel_key(bore)
        keyway_width = key['width']
        keyway_depth = key['hub_depth']
    else:
        keyway_width = 0.0
        keyway_depth = 0.0

    # Everything below is checked HERE rather than in the geometry
    # function, because this hook also runs inside labview_api.validate.
    # A check that lives only in the factory never reaches the dialog:
    # the user gets a FreeCAD traceback after the worker launches instead
    # of a sentence before it does. The factory repeats them anyway, so
    # calling it directly is still safe.
    geometry = gear_geometry(values['module'], int(values['num_teeth']),
                             values['pressure_angle'], values['profile_shift'])
    root_diameter = 2.0 * geometry['root_radius']

    tip_half_angle = (geometry['half_thickness_base']
                      - involute(math.acos(min(
                          geometry['base_radius'] / geometry['tip_radius'], 1.0))))
    if tip_half_angle <= 0:
        raise ValueError(
            f"{int(values['num_teeth'])} teeth at {geometry['pressure_angle_rad'] * 180 / math.pi:g} "
            f"degrees gives a pointed tooth - reduce the profile shift or add teeth"
        )

    if bore >= root_diameter:
        raise ValueError(
            f"A {bore:g} mm bore breaks through the tooth roots "
            f"(root diameter is {root_diameter:.2f} mm)"
        )
    if hub >= root_diameter:
        raise ValueError(
            f"A {hub:g} mm hub would swallow the teeth "
            f"(root diameter is {root_diameter:.2f} mm)"
        )

    return {
        'module': values['module'],
        'num_teeth': int(values['num_teeth']),
        'face_width': values['face_width'],
        'bore_diameter': bore,
        'hub_diameter': hub,
        'hub_length': values['hub_length'],
        'pressure_angle': values['pressure_angle'],
        'profile_shift': values['profile_shift'],
        'lightening_holes': int(values['lightening_holes']),
        'keyway_width': keyway_width,
        'keyway_depth': keyway_depth,
    }


def derive_timing_pulley(values):
    """
    Expand the timing pulley UI parameters.

    The user picks a belt profile and a tooth count; the pitch, the PLD,
    the groove form and the whole tooth geometry follow from the tables.
    That is the point of the designation - nobody specifies a timing
    pulley by its groove radius.
    """
    profile = str(values['profile']).strip()
    teeth = int(values['teeth'])
    bore = values['bore_diameter']
    hub = values['hub_diameter']

    if bore <= 0:
        raise ValueError("Bore diameter must be positive")
    if hub > 0 and hub <= bore:
        raise ValueError(
            f"Hub diameter {hub:g} must be larger than the bore {bore:g}, "
            f"or 0 for no hub"
        )

    # Raises with a readable message on a tooth count the profile cannot
    # carry, before the worker is ever launched.
    groove = pulley_groove(profile, teeth)

    if bore / 2.0 >= groove['root_radius']:
        raise ValueError(
            f"A {bore:g} mm bore breaks through the groove roots "
            f"(root diameter is {2 * groove['root_radius']:.2f} mm)"
        )
    if hub and hub >= 2 * groove['root_radius']:
        raise ValueError(
            f"A {hub:g} mm hub would swallow the teeth "
            f"(root diameter is {2 * groove['root_radius']:.2f} mm)"
        )

    style = str(values['flange_style']).strip().lower()
    if style not in ('both', 'one', 'none'):
        raise ValueError("Flanges must be 'both', 'one' or 'none'")

    # Flanges are not a standardised dimension - they just have to stand
    # far enough proud of the belt to keep it on. Sized off the tooth
    # depth so they scale with the profile.
    flange_diameter = groove['outside_diameter'] + 5.0 * groove['depth']
    flange_thickness = max(1.0, 0.2 * groove['pitch'])

    if bore > _KEY_MIN_SHAFT:
        key = parallel_key(bore)
        keyway_width = key['width']
        keyway_depth = key['hub_depth']    # t2 - this is a hub, not a shaft
    else:
        keyway_width = 0.0
        keyway_depth = 0.0

    return {
        'profile': profile,
        'teeth': teeth,
        'belt_width': values['belt_width'],
        'bore_diameter': bore,
        'hub_diameter': hub,
        'hub_length': values['hub_length'],
        'flange_style': style,
        'flange_diameter': flange_diameter,
        'flange_thickness': flange_thickness,
        'keyway_width': keyway_width,
        'keyway_depth': keyway_depth,
    }


def derive_sprocket(values):
    """
    Expand the sprocket UI parameters.

    The chain designation carries the pitch, the roller and the tooth
    width; the tooth count does the rest. Nobody specifies a sprocket by
    its seating curve radius.
    """
    chain = str(values['chain']).strip()
    teeth = int(values['teeth'])
    strands = int(values['strands'])
    bore = values['bore_diameter']
    hub = values['hub_diameter']

    if bore <= 0:
        raise ValueError("Bore diameter must be positive")
    if hub > 0 and hub <= bore:
        raise ValueError(
            f"Hub diameter {hub:g} must be larger than the bore {bore:g}, "
            f"or 0 for no hub"
        )
    if strands not in (1, 2):
        raise ValueError("Strands must be 1 (simplex) or 2 (duplex)")

    # Raises readably on a chain/tooth-count pair the profile cannot
    # carry, before the worker is ever launched.
    geometry = sprocket_geometry(chain, teeth)
    root_diameter = 2.0 * geometry['root_radius']

    if bore >= root_diameter:
        raise ValueError(
            f"A {bore:g} mm bore breaks through the tooth roots "
            f"(root diameter is {root_diameter:.2f} mm)"
        )
    if hub and hub >= root_diameter:
        raise ValueError(
            f"A {hub:g} mm hub would swallow the teeth "
            f"(root diameter is {root_diameter:.2f} mm)"
        )

    if bore > _KEY_MIN_SHAFT:
        key = parallel_key(bore)
        keyway_width = key['width']
        keyway_depth = key['hub_depth']    # t2 - this is a hub, not a shaft
    else:
        keyway_width = 0.0
        keyway_depth = 0.0

    return {
        'chain': chain,
        'teeth': teeth,
        'strands': strands,
        'bore_diameter': bore,
        'hub_diameter': hub,
        'hub_length': values['hub_length'],
        'keyway_width': keyway_width,
        'keyway_depth': keyway_depth,
    }


# --------------------------------------------------------------------------
# Drawing data tables
#
# A gear or sprocket drawing carries a data table as a matter of course,
# because the cutting data cannot be dimensioned onto the views - you
# cannot put an arrow on "module 2" or "20 degree pressure angle". These
# return [(label, value), ...] for lib_techdraw to draw as a boxed table.
#
# FreeCAD-free like everything else here, and driven off the values the
# derive hook already produced.
# --------------------------------------------------------------------------

def helical_gear_geometry(normal_module, teeth, helix_angle,
                          pressure_angle=20.0, profile_shift=0.0):
    """
    ISO 53 helical gear, worked in the TRANSVERSE plane.

    A helical gear is cut with a normal module and a normal pressure
    angle - those are the hob's dimensions - but the shape you see in a
    section perpendicular to the axis, which is what gets extruded, is an
    involute of the TRANSVERSE module and transverse pressure angle:

        mt = mn / cos(beta)          tan(alpha_t) = tan(alpha_n)/cos(beta)

    so the pitch diameter is mn*z/cos(beta), larger than a spur gear of
    the same normal module and tooth count. Getting this the wrong way
    round is the classic helical gear error: the gear comes out the size
    of a spur gear and meshes with nothing.
    """
    if not 0.0 <= helix_angle < 45.0:
        raise ValueError(
            f"Helix angle must be between 0 and 45 degrees, got {helix_angle:g}")

    beta = math.radians(helix_angle)
    transverse_module = normal_module / math.cos(beta)
    transverse_pressure = math.degrees(
        math.atan(math.tan(math.radians(pressure_angle)) / math.cos(beta)))

    geometry = gear_geometry(transverse_module, teeth, transverse_pressure,
                             profile_shift)
    geometry.update({
        'normal_module': normal_module,
        'transverse_module': transverse_module,
        'helix_angle': helix_angle,
        'helix_angle_rad': beta,
        'normal_pressure_angle': pressure_angle,
        'transverse_pressure_angle': transverse_pressure,
        # How far the tooth advances along the axis in one full turn.
        'lead': (math.pi * transverse_module * teeth / math.tan(beta)
                 if beta > 1e-9 else float('inf')),
        'axial_pitch': (math.pi * normal_module / math.sin(beta)
                        if beta > 1e-9 else float('inf')),
    })
    return geometry


def derive_helical_gear(values):
    """Expand the helical gear UI parameters, as derive_spur_gear does."""
    bore = values['bore_diameter']
    hub = values['hub_diameter']
    hand = str(values['hand']).strip().lower()

    if bore <= 0:
        raise ValueError("Bore diameter must be positive")
    if hub > 0 and hub <= bore:
        raise ValueError(
            f"Hub diameter {hub:g} must be larger than the bore {bore:g}, "
            f"or 0 for no hub")
    if hand not in ('right', 'left'):
        raise ValueError("Hand must be 'right' or 'left'")

    geometry = helical_gear_geometry(
        values['normal_module'], int(values['num_teeth']),
        values['helix_angle'], values['pressure_angle'],
        values['profile_shift'])
    root_diameter = 2.0 * geometry['root_radius']

    tip_half_angle = (geometry['half_thickness_base']
                      - involute(math.acos(min(
                          geometry['base_radius'] / geometry['tip_radius'], 1.0))))
    if tip_half_angle <= 0:
        raise ValueError(
            f"{int(values['num_teeth'])} teeth at {values['helix_angle']:g} "
            f"degrees helix gives a pointed tooth - add teeth or profile shift")
    if bore >= root_diameter:
        raise ValueError(
            f"A {bore:g} mm bore breaks through the tooth roots "
            f"(root diameter is {root_diameter:.2f} mm)")
    if hub >= root_diameter:
        raise ValueError(
            f"A {hub:g} mm hub would swallow the teeth "
            f"(root diameter is {root_diameter:.2f} mm)")

    if bore > _KEY_MIN_SHAFT:
        key = parallel_key(bore)
        keyway_width, keyway_depth = key['width'], key['hub_depth']
    else:
        keyway_width = keyway_depth = 0.0

    return {
        'normal_module': values['normal_module'],
        'num_teeth': int(values['num_teeth']),
        'helix_angle': values['helix_angle'],
        'hand': hand,
        'face_width': values['face_width'],
        'bore_diameter': bore,
        'hub_diameter': hub,
        'hub_length': values['hub_length'],
        'pressure_angle': values['pressure_angle'],
        'profile_shift': values['profile_shift'],
        'lightening_holes': int(values['lightening_holes']),
        'keyway_width': keyway_width,
        'keyway_depth': keyway_depth,
    }


def helical_gear_drawing_data(values):
    """Cutting data for a helical gear - normal AND transverse."""
    geometry = helical_gear_geometry(
        values['normal_module'], int(values['num_teeth']),
        values['helix_angle'], values['pressure_angle'],
        values['profile_shift'])
    return [
        ('Normal module mn', f"{values['normal_module']:g}"),
        ('Teeth z', f"{int(values['num_teeth'])}"),
        ('Helix angle', f"{values['helix_angle']:g} deg"),
        ('Hand', str(values['hand']).capitalize()),
        ('Normal press. angle', f"{values['pressure_angle']:g} deg"),
        ('Transverse module', f"{geometry['transverse_module']:.4f}"),
        ('Pitch dia', f"{2 * geometry['pitch_radius']:.2f}"),
        ('Tip dia', f"{2 * geometry['tip_radius']:.2f}"),
        ('Root dia', f"{2 * geometry['root_radius']:.2f}"),
        ('Face width', f"{values['face_width']:g}"),
        ('Standard', 'ISO 53'),
    ] + keyway_rows(values)


def helical_gear_hatch_radius(values):
    return helical_gear_geometry(
        values['normal_module'], int(values['num_teeth']),
        values['helix_angle'], values['pressure_angle'],
        values['profile_shift'])['root_radius']


def gear_drawing_data(values):
    """ISO 53 spur gear cutting data."""
    module = values['module']
    teeth = int(values['num_teeth'])
    geometry = gear_geometry(module, teeth, values['pressure_angle'],
                             values['profile_shift'])
    return [
        ('Module m', f"{module:g}"),
        ('Teeth z', f"{teeth}"),
        ('Pressure angle', f"{values['pressure_angle']:g} deg"),
        ('Profile shift x', f"{values['profile_shift']:g}"),
        ('Pitch dia', f"{2 * geometry['pitch_radius']:.2f}"),
        ('Tip dia', f"{2 * geometry['tip_radius']:.2f}"),
        ('Root dia', f"{2 * geometry['root_radius']:.2f}"),
        ('Face width', f"{values['face_width']:g}"),
        ('Standard', 'ISO 53 / DIN 867'),
        ] + keyway_rows(values)


def sprocket_drawing_data(values):
    """ISO 606 sprocket data."""
    geometry = sprocket_geometry(values['chain'], int(values['teeth']))
    strands = int(values['strands'])
    return [
        ('Chain', str(values['chain'])),
        ('Teeth z', f"{int(values['teeth'])}"),
        ('Pitch p', f"{geometry['pitch']:g}"),
        ('Roller dia', f"{geometry['roller_diameter']:g}"),
        ('Pitch dia', f"{geometry['pitch_diameter']:.2f}"),
        ('Tip dia', f"{2 * geometry['outside_radius']:.2f}"),
        ('Root dia', f"{2 * geometry['root_radius']:.2f}"),
        ('Strands', 'simplex' if strands == 1 else 'duplex'),
        ('Standard', 'ISO 606'),
        ] + keyway_rows(values)


def pulley_drawing_data(values):
    """Synchronous belt pulley data."""
    profile = str(values['profile'])
    teeth = int(values['teeth'])
    belt = timing_belt(profile)
    groove = pulley_groove(profile, teeth)
    return [
        ('Belt profile', profile),
        ('Teeth z', f"{teeth}"),
        ('Pitch p', f"{belt['pitch']:g}"),
        ('PLD', f"{belt['pld']:.4f}"),
        ('Pitch dia', f"{groove['pitch_diameter']:.2f}"),
        ('Outside dia', f"{groove['outside_diameter']:.2f}"),
        ('Groove depth', f"{groove['depth']:g}"),
        ('Belt width', f"{values['belt_width']:g}"),
        ] + keyway_rows(values)


# --------------------------------------------------------------------------
# ISO 286 fits and ISO 1302 surface finish
#
# General tolerances (ISO 2768) are for non-functional features. Anything
# that mates - a bore on a shaft, a keyway on a key - needs its own class,
# and a machinist cannot work without one. These are the classes the
# catalog attaches to a part's parameters; see the 'fits' catalog key.
#
# Recommended, not mandatory: a designer may well want a different fit for
# a given application, which is why they live in the catalog per part
# rather than being hardwired into the geometry.
# --------------------------------------------------------------------------

# What each class is FOR, so the choice can be explained rather than
# just asserted.
FIT_MEANING = {
    'H7': 'locational clearance bore, standard for a keyed hub on a shaft',
    'H8': 'looser clearance bore, non-critical location',
    'G7': 'running clearance bore',
    'K7': 'transition fit bore, light interference',
    'P9': 'keyway width for a fixed key in a hub',
    'N9': 'keyway width, tighter fixed key',
    'Js9': 'keyway width for a free/sliding key',
    'h6': 'shaft to run in an H7 bore',
    'k6': 'shaft for a bearing inner race',
    'j6': 'shaft, light transition',
}

# Surface roughness, ISO 1302, in micrometres Ra.
ROUGHNESS = {
    'general': 3.2,      # everything not otherwise marked
    'bore': 1.6,         # a fitted bore has to be smoother than the rest
    'flank': 1.6,        # gear tooth / sprocket working faces
    'seat': 0.8,         # bearing seats
}


def fit_text(nominal, fit_class, symbol=''):
    """
    A dimension with its ISO 286 class: 20 H7, or 6 P9.

    The nominal is formatted the same way as any other dimension so the
    two read consistently on the sheet.
    """
    text = f"{nominal:.1f}"
    if text.endswith('.0'):
        text = text[:-2]
    if not fit_class:
        return symbol + text
    return f"{symbol}{text} {fit_class}"


def roughness(kind='general'):
    """Ra in micrometres for a class of surface."""
    return ROUGHNESS.get(kind, ROUGHNESS['general'])


# --------------------------------------------------------------------------
# DIN 625-1 / ISO 15 - deep groove ball bearings
#   designation -> (bore d, outside diameter D, width B)
#
# These three are the mounting dimensions and are exact. The BALL size
# and count are not part of the boundary standard - manufacturers choose
# them - so they are derived below and marked APPROX. They give a
# correct-looking bearing of the right proportions for a model or an
# assembly drawing; take the real values from a bearing catalogue before
# calculating a load rating.
# --------------------------------------------------------------------------
BALL_BEARINGS = {
    '6000': (10.0, 26.0, 8.0),
    '6001': (12.0, 28.0, 8.0),
    '6002': (15.0, 32.0, 9.0),
    '6003': (17.0, 35.0, 10.0),
    '6004': (20.0, 42.0, 12.0),
    '6005': (25.0, 47.0, 12.0),
    '6006': (30.0, 55.0, 13.0),
    '6007': (35.0, 62.0, 14.0),
    '6008': (40.0, 68.0, 15.0),
    '6200': (10.0, 30.0, 9.0),
    '6201': (12.0, 32.0, 10.0),
    '6202': (15.0, 35.0, 11.0),
    '6203': (17.0, 40.0, 12.0),
    '6204': (20.0, 47.0, 14.0),
    '6205': (25.0, 52.0, 15.0),
    '6206': (30.0, 62.0, 16.0),
    '6207': (35.0, 72.0, 17.0),
    '6208': (40.0, 80.0, 18.0),
    '6300': (10.0, 35.0, 11.0),
    '6301': (12.0, 37.0, 12.0),
    '6302': (15.0, 42.0, 13.0),
    '6303': (17.0, 47.0, 14.0),
    '6304': (20.0, 52.0, 15.0),
    '6305': (25.0, 62.0, 17.0),
    '6306': (30.0, 72.0, 19.0),
    '6307': (35.0, 80.0, 21.0),
    '6308': (40.0, 90.0, 23.0),
    '6310': (50.0, 110.0, 27.0),
}

BEARING_SIZES = list(BALL_BEARINGS)


def ball_bearing(designation):
    """
    DIN 625 deep groove ball bearing.

    d, D and B are the mounting dimensions and come straight from the
    standard. Ball diameter and count are APPROX - see the note on the
    table. The ball is taken as 30% of the radial section, and the count
    from the spacing that leaves, which lands within one ball of a real
    bearing across the range.
    """
    try:
        bore, outside, width = BALL_BEARINGS[designation]
    except KeyError:
        raise ValueError(
            f"Unknown bearing {designation!r}. Known: {', '.join(BEARING_SIZES)}")

    pitch_diameter = (outside + bore) / 2.0
    ball_diameter = 0.30 * (outside - bore)
    count = int(math.pi * pitch_diameter / (1.7 * ball_diameter))

    return {
        'designation': designation,
        'bore': bore,
        'outside': outside,
        'width': width,
        'pitch_diameter': pitch_diameter,
        'ball_diameter': ball_diameter,
        'ball_count': max(count, 5),
    }


def derive_ball_bearing(values):
    """Expand the bearing UI parameters from its designation."""
    bearing = ball_bearing(str(values['designation']).strip())
    shields = str(values['shields']).strip().lower()
    if shields not in ('open', 'zz', '2rs'):
        raise ValueError("Shields must be 'open', 'ZZ' or '2RS'")
    return {
        'designation': bearing['designation'],
        'shields': shields,
        'clearance': values['clearance'],
    }


def derive_v_belt_pulley(values):
    """
    Expand the V-belt pulley from its profile and datum diameter.

    This part used to make the user type the groove angle, depth and
    width by hand, with nothing checking they were a real belt section -
    the only part left in the catalog doing that, and the reason its
    drawing could state "34 degrees x 8 deep" and still not be enough to
    cut the groove from.

    The keyway comes from DIN 6885 by way of the bore now, like every
    other keyed part here. lib_common.keyway_tool's docstring has been
    complaining about this one specifically.
    """
    profile = str(values['profile']).strip().upper()
    datum = values['datum_diameter']
    grooves = int(values['grooves'])
    bore = values['bore_diameter']
    hub = values['hub_diameter']

    if bore <= 0:
        raise ValueError("Bore diameter must be positive")
    if hub > 0 and hub <= bore:
        raise ValueError(
            f"Hub diameter {hub:g} must be larger than the bore {bore:g}, "
            f"or 0 for no hub")

    groove = v_belt_groove(profile, datum)
    width = v_belt_pulley_width(profile, grooves)

    # The groove root has to leave a wall between it and the bore, or the
    # pulley is cut in half. Checked here so the LabVIEW dialog can say
    # so before the worker is launched.
    wall = (groove['root_diameter'] - max(bore, hub)) / 2.0
    if wall <= 1.0:
        raise ValueError(
            f"A {profile} groove at {datum:g} mm datum bottoms out at "
            f"{groove['root_diameter']:.1f} mm, leaving {wall:.1f} mm of wall "
            f"over a {max(bore, hub):g} mm bore or hub - raise the datum "
            f"diameter or drop to a smaller section")

    if bore > _KEY_MIN_SHAFT:
        key = parallel_key(bore)
        keyway_width, keyway_depth = key['width'], key['hub_depth']
    else:
        keyway_width = keyway_depth = 0.0

    return {
        'profile': groove['profile'],
        'grooves': grooves,
        'datum_diameter': groove['datum_diameter'],
        'outside_diameter': groove['outside_diameter'],
        'root_diameter': groove['root_diameter'],
        'groove_angle': groove['angle'],
        'datum_width': groove['datum_width'],
        'top_width': groove['top_width'],
        'above_datum': groove['above_datum'],
        'below_datum': groove['below_datum'],
        'groove_depth': groove['depth'],
        'groove_pitch': groove['pitch'],
        'edge_distance': groove['edge_distance'],
        'face_width': width,
        'bore_diameter': bore,
        'hub_diameter': hub,
        'hub_length': values['hub_length'],
        'keyway_width': keyway_width,
        'keyway_depth': keyway_depth,
    }


def v_belt_drawing_data(values):
    """
    A V-belt pulley's data table.

    The datum diameter leads, because that is what the pulley is
    specified and ordered by and what sets the drive ratio. The outside
    diameter is a consequence and is marked as such.
    """
    return [
        ('Belt section', str(values['profile'])),
        ('Grooves', f"{int(values['grooves'])}"),
        ('Datum dia dw', f"{values['datum_diameter']:.2f}"),
        ('Outside dia de', f"{values['outside_diameter']:.2f}"),
        ('Groove angle', f"{values['groove_angle']:g} deg"),
        ('Datum width lw', f"{values['datum_width']:g}"),
        ('Above datum ha', f"{values['above_datum']:g}"),
        ('Below datum hf', f"{values['below_datum']:g}"),
        ('Groove pitch e', f"{values['groove_pitch']:g}"),
        ('Edge distance f', f"{values['edge_distance']:g}"),
        ('Standard', 'ISO 4183 / DIN 2211'),
    ] + keyway_rows(values)


def shaft_drawing_data(values):
    """
    A stepped shaft's feature table.

    The keyway, the retaining groove and the centre holes were each a
    leader into the middle of the shaft, where on a shaft with a keyed
    step next to a grooved one they piled up on the diameters. Their SIZE
    goes here; their POSITION stays on the view, which is where a
    location dimension belongs.

    The keyway depth is quoted as (d - t1), the distance from the slot
    floor to the far side of the shaft, because that is what a
    micrometer can reach over the finished part - t1 measured from the
    surface cannot, the same reason the hub keyway is quoted over the
    bore.
    """
    rows = []

    keyway = values.get('keyway')
    if keyway:
        step_index = int(keyway['step']) - 1
        steps = values.get('steps') or []
        over_back = ''
        if 0 <= step_index < len(steps):
            shaft_diameter = steps[step_index][0]
            over_back = f", {shaft_diameter - keyway['depth']:g} over back"
        rows.append(('Keyway',
                     f"{keyway['width']:g} P9{over_back} DIN 6885"))

    groove = values.get('retaining_groove')
    if groove:
        rows.append(('Retaining ring',
                     f"⌀{groove['groove_diameter']:g} × "
                     f"{groove['groove_width']:g} DIN 471"))

    if values.get('centre_holes'):
        rows.append(('Centres', 'DIN 332-A, both ends'))

    return rows


def shoulder_screw_drawing_data(values):
    """
    A shoulder screw's feature table.

    Five parameters shape this part and never reached the sheet: both
    undercuts, the undercut radius, the end chamfer and the socket depth.
    All are modelled, so a shop working from the drawing alone had to
    invent them - and an undercut is not a detail, it is what lets the
    shoulder run right up to the head without a fillet fouling the
    bearing face.

    They go in a table rather than on the views because the part is
    36 mm long and drawn at 2:1 in a single column: five more leaders
    into that space is how a drawing becomes unreadable while gaining
    information. Size in the table, position on the view - the same split
    the stepped shaft uses.

    The dimensions come from the PARAMETERS, not from ISO 7379's table.
    A reference to the standard would be a lie the moment somebody
    changes a default, and these are all editable.
    """
    rows = [('Standard', 'ISO 7379')]

    socket = values.get('s')
    depth = values.get('t')
    if socket and depth:
        rows.append(('Hex socket',
                     f"{socket:g} A/F × {depth:g} deep"))

    g1, r1 = values.get('g1'), values.get('r1')
    if g1:
        under_head = f"{g1:g} wide"
        if r1:
            under_head += f", R{r1:g}"
        rows.append(('Undercut under head', under_head))

    g2 = values.get('g2')
    if g2:
        rows.append(('Thread undercut', f"{g2:g} long"))

    chamfer = values.get('chamf')
    if chamfer:
        rows.append(('Thread end chamfer', f"{chamfer:g} × 45°"))

    return rows


def bearing_drawing_data(values):
    """A bearing's data table: the mounting dimensions plus its internals."""
    bearing = ball_bearing(str(values['designation']).strip())
    seal = {'open': 'Open', 'zz': 'ZZ (metal shields)',
            '2rs': '2RS (rubber seals)'}[values['shields']]
    return [
        ('Designation', bearing['designation']),
        ('Bore d', f"{bearing['bore']:g} H7"),
        ('Outside dia D', f"{bearing['outside']:g} h7"),
        ('Width B', f"{bearing['width']:g}"),
        ('Ball pitch dia', f"{bearing['pitch_diameter']:.2f}"),
        ('Ball dia (approx)', f"{bearing['ball_diameter']:.2f}"),
        ('Balls', f"{bearing['ball_count']}"),
        ('Closure', seal),
        ('Standard', 'DIN 625-1 / ISO 15'),
    ]


# --------------------------------------------------------------------------
# Material densities, g/cm3
#
# ISO 7200 lists mass as a title block field, and it is genuinely useful:
# it is the first thing anybody checks a drawing against when the part
# arrives. The volume comes from the solid, so the only thing missing is
# a density.
# --------------------------------------------------------------------------
MATERIAL_DENSITY = {
    'Steel': 7.85,
    'Stainless steel': 7.90,
    'Cast iron': 7.20,
    'Aluminium': 2.70,
    'Brass': 8.50,
    'Bronze': 8.80,
    'Copper': 8.96,
    'Titanium': 4.51,
    'PA6 (nylon)': 1.14,
    'POM': 1.41,
    'PTFE': 2.20,
    'ABS': 1.05,
    'PLA': 1.24,
}

MATERIALS = list(MATERIAL_DENSITY)


def mass_of(volume_mm3, material='Steel'):
    """
    Mass in kilograms for a solid of this volume in the given material.

    Returns None for an unknown material rather than guessing a density -
    a wrong mass on a drawing is worse than a blank field, because
    somebody will weigh the part against it.
    """
    density = MATERIAL_DENSITY.get(material)
    if density is None or volume_mm3 <= 0:
        return None
    # mm3 -> cm3 is /1000, g -> kg is /1000.
    return volume_mm3 * density / 1.0e6


def format_mass(volume_mm3, material='Steel'):
    """Mass as it should read in a title block, with its unit."""
    kilograms = mass_of(volume_mm3, material)
    if kilograms is None:
        return '-'
    if kilograms < 0.001:
        return f"{kilograms * 1.0e6:.0f} mg"
    if kilograms < 1.0:
        return f"{kilograms * 1000.0:.1f} g"
    return f"{kilograms:.2f} kg"


# DIN 6885-1 tolerance on the keyway depth, as (shaft diameter up to,
# tolerance). It is a plus-only band: the slot may be cut deeper than
# nominal but never shallower, or the key bottoms out on the slot floor
# and the joint carries on its corners instead of its flanks.
#
# Applied to the OVER-BORE dimension (d + t2) rather than to t2, because
# that is the dimension the drawing states and the one a slip gauge can
# reach through the bore.
KEYWAY_DEPTH_TOLERANCE = ((38.0, 0.1), (130.0, 0.2), (500.0, 0.3))


def keyway_depth_tolerance(shaft_diameter):
    """The plus tolerance on a keyway's depth for this shaft size."""
    for limit, tolerance in KEYWAY_DEPTH_TOLERANCE:
        if shaft_diameter <= limit:
            return tolerance
    raise ValueError(
        f"DIN 6885-1 stops at {KEYWAY_DEPTH_TOLERANCE[-1][0]:g} mm; "
        f"{shaft_diameter:g} is past it")


def keyway_rows(values):
    """
    The two dimensions a keyway is actually made from, as table rows.

    A hub keyway is specified by its WIDTH and by the distance from the
    far side of the bore to the crest of the slot - bore + t2 - because
    that is the measurement a machinist can take with a slip gauge
    through the bore. Quoting the depth from the bore wall instead
    (1.0 mm here) cannot be measured on a finished part.

    Returns [] when the part has no keyway, so a small bore just gets
    nothing rather than a row of zeros.
    """
    width = values.get('keyway_width') or values.get('key_w')
    depth = values.get('keyway_depth') or values.get('key_h')
    bore = values.get('bore_diameter') or values.get('d_bore')
    if not width or not depth or not bore:
        return []

    fit = 'P9' if width <= 6.0 else 'Js9'

    # The over-bore dimension carries its own tolerance. Left bare it
    # falls back on ISO 2768, which for a 22.8 mm dimension is +/-0.2 -
    # symmetric, so it permits a slot 0.2 SHALLOW, and a key that
    # bottoms out on the slot floor carries the joint on its corners.
    # DIN 6885 tolerances it plus-only for exactly that reason.
    tolerance = keyway_depth_tolerance(bore)
    return [
        ('Keyway width', f"{width:g} {fit}"),
        ('Keyway over bore', f"{bore + depth:g} +{tolerance:g}/0"),
        ('Keyway std', 'DIN 6885-1'),
    ]


# --------------------------------------------------------------------------
# How far out a section may be hatched
#
# Teeth are never sectioned. Even where the cutting plane goes straight
# through them, convention draws them unhatched, and the same goes for
# keys, bolts, ribs and webs. Hatching that runs out through the teeth is
# one of the first things that marks a drawing as machine-made.
#
# These return the radius the hatch stops at: the root circle, which is
# exactly where the teeth begin.
# --------------------------------------------------------------------------

def gear_hatch_radius(values):
    geometry = gear_geometry(values['module'], int(values['num_teeth']),
                             values['pressure_angle'], values['profile_shift'])
    return geometry['root_radius']


def sprocket_hatch_radius(values):
    return sprocket_geometry(values['chain'], int(values['teeth']))['root_radius']


def pulley_hatch_radius(values):
    return pulley_groove(str(values['profile']),
                         int(values['teeth']))['root_radius']


MAX_SHAFT_STEPS = 5


def derive_stepped_shaft(values):
    """
    Expand the stepped shaft UI parameters.

    The LabVIEW Measurements array is flat, so a variable number of steps
    is collected as a fixed set of diameter/length pairs and a diameter
    of 0 means "this step is not used". Trailing unused steps are simply
    dropped; a gap in the middle is rejected, because a shaft with a
    hole in the middle of it is a typo, not a design.

    The keyway and the retaining groove are the payoff: the user picks
    WHICH step carries them, and DIN 6885 and DIN 471 supply every
    dimension from that step's diameter.
    """
    steps = []
    for index in range(1, MAX_SHAFT_STEPS + 1):
        diameter = values[f'step{index}_diameter']
        length = values[f'step{index}_length']
        if diameter <= 0:
            continue
        if steps and len(steps) != index - 1:
            raise ValueError(
                f"Step {index} is set but an earlier step is not - fill the "
                f"steps in from the first, leaving unused ones at 0"
            )
        if length <= 0:
            raise ValueError(f"Step {index} has a diameter but no length")
        steps.append((diameter, length))

    if not steps:
        raise ValueError("Set at least one step diameter and length")

    keyway = None
    keyway_step = int(values['keyway_step'])
    if keyway_step:
        if not 1 <= keyway_step <= len(steps):
            raise ValueError(
                f"Keyway is on step {keyway_step}, but only {len(steps)} "
                f"steps are in use"
            )
        diameter, length = steps[keyway_step - 1]
        key = parallel_key(diameter)

        # Checked here, not only in the geometry function, so the LabVIEW
        # dialog can say this before the worker is launched. The slot
        # drill has to stay clear of the shoulder relief at both ends of
        # the step.
        usable = length - 2.0 * values['transition_size']
        if values['keyway_length'] > usable:
            raise ValueError(
                f"A {values['keyway_length']:g} mm keyway does not fit step "
                f"{keyway_step}: it is {length:g} mm long, of which {usable:g} "
                f"is clear of the shoulders"
            )
        if values['keyway_length'] <= key['width']:
            raise ValueError(
                f"A keyway on step {keyway_step} must be longer than its "
                f"{key['width']:g} mm width"
            )

        keyway = {
            'step': keyway_step,
            'length': values['keyway_length'],
            'width': key['width'],
            # t1 - into the SHAFT. The hub gets t2, a different number.
            'depth': key['shaft_depth'],
        }

    groove = None
    groove_step = int(values['circlip_step'])
    if groove_step:
        if not 1 <= groove_step <= len(steps):
            raise ValueError(
                f"Retaining groove is on step {groove_step}, but only "
                f"{len(steps)} steps are in use"
            )
        diameter = steps[groove_step - 1][0]
        ring = retaining_ring_groove(diameter)
        groove = {
            'step': groove_step,
            'groove_diameter': ring['groove_diameter'],
            'groove_width': ring['groove_width'],
        }

    style = str(values['transition_style']).strip().lower()
    if style not in ('fillet', 'chamfer'):
        raise ValueError("Transition must be 'fillet' or 'chamfer'")

    return {
        'steps': steps,
        'transition_style': style,
        'transition_size': values['transition_size'],
        'end_chamfer': values['end_chamfer'],
        'keyway': keyway,
        'retaining_groove': groove,
        'centre_holes': str(values['centre_holes']).strip().lower() == 'yes',
    }


if __name__ == '__main__':
    # Sanity print - no FreeCAD needed, so this runs under any CPython.
    print(f"{len(METRIC_THREADS)} thread sizes, {len(PARALLEL_KEYS)} key bands, "
          f"{len(ROLLER_CHAINS)} chains, {len(TIMING_BELTS)} belt profiles")
    print('M12          ->', metric_thread('M12'))
    print('key d=25     ->', parallel_key(25.0))
    print('circlip d=20 ->', retaining_ring_groove(20.0))
    print('08B          ->', roller_chain('08B'))
    print('HTD5M z=20   ->', pulley_diameters('HTD5M', 20))
