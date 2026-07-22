import FreeCAD
import Part
import math
from core_tools import EPS

import lib_common
import standards


# ==========================================================================
# Involute spur gear (ISO 53 / DIN 867)
# ==========================================================================

def _polar_angle(point):
    return math.atan2(point.y, point.x)


def _rotate_2d(point, angle):
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    return FreeCAD.Vector(point.x * cos_a - point.y * sin_a,
                          point.x * sin_a + point.y * cos_a, 0)


def _mirror_x(point):
    """Reflect across the X axis - turns a left flank into a right flank."""
    return FreeCAD.Vector(point.x, -point.y, 0)


def _left_flank(geometry, flank_start_radius, samples):
    """
    One tooth flank, for a tooth whose centreline is the +X axis.

    involute_flank_points generates the curve in its natural frame, where
    it leaves the base circle at polar angle 0 and sweeps anticlockwise by
    inv(alpha_r). A tooth flank has to do the opposite - the tooth gets
    THINNER as the radius grows, at angle psi(r) = psi_base - inv(alpha_r)
    - so the generated curve is mirrored and then swung out to the tooth's
    half thickness at the base circle.
    """
    raw = lib_common.involute_flank_points(
        geometry['base_radius'], flank_start_radius, geometry['tip_radius'], samples)
    beta = geometry['half_thickness_base']
    return [_rotate_2d(_mirror_x(point), beta) for point in raw]


def _flank_start_tangent(geometry, flank_start_radius):
    """
    Unit tangent of the flank at its lower end, pointing outward.

    d/dt of the involute is rb*t*(cos t, sin t), so the unit tangent at
    roll angle t is simply (cos t, sin t) - and at t = 0 that is RADIAL.
    The involute leaves the base circle along the radius, which is what
    makes the root fillet below solvable in closed form.
    """
    base_radius = geometry['base_radius']
    t = math.sqrt(max((flank_start_radius / base_radius) ** 2 - 1.0, 0.0))
    tangent = FreeCAD.Vector(math.cos(t), math.sin(t), 0)
    return _rotate_2d(_mirror_x(tangent), geometry['half_thickness_base'])


def _root_fillet(geometry, flank_start, tangent):
    """
    Circular fillet tangent to BOTH the flank at its lower end and the
    root circle. Returns (centre, radius, root_contact_point), or None
    when no positive-radius fillet exists.

    Solved in closed form rather than by chasing tangency numerically.
    The centre must sit at rho from the flank, so C = P0 + rho*N for a
    unit normal N, and at rr + rho from the gear axis for the root circle,
    so |C| = rr + rho. Expanding the second with the first gives

        rho = (rr^2 - r0^2) / (2 * (P0 . N - rr))

    with r0 = |P0|. Both normals are tried and the one that puts the
    fillet in the tooth GAP wins; the other mirrors it into the tooth.

    Note what this implies: with the flank starting at the base circle the
    fillet radius is not a free choice at all, it is forced by tangency.
    Above roughly 41 teeth the base circle falls inside the root circle,
    the flank reaches the root on its own, and rho comes out as zero - so
    _flank_start_radius lifts the start slightly to leave room for one.
    """
    root_radius = geometry['root_radius']
    r0 = flank_start.Length

    best = None
    for sign in (1.0, -1.0):
        normal = FreeCAD.Vector(-tangent.y * sign, tangent.x * sign, 0)
        denominator = 2.0 * (flank_start.dot(normal) - root_radius)
        if abs(denominator) < 1e-12:
            continue
        radius = (root_radius ** 2 - r0 ** 2) / denominator
        if radius <= 1e-9:
            continue

        centre = flank_start + normal * radius
        # Keep the fillet on the gap side, i.e. further round than the
        # flank itself. The other root lies inside the tooth body.
        if _polar_angle(centre) <= _polar_angle(flank_start):
            continue
        if best is None or radius < best[1]:
            contact = centre * (root_radius / centre.Length)
            best = (centre, radius, contact)

    return best


def _flank_start_radius(geometry, module, root_fillet_factor):
    """
    Radius at which the involute flank begins.

    Normally the base circle, because the involute does not exist inside
    it. Past about 41 teeth the base circle sinks below the root circle
    and the flank would run all the way down and meet the root at a sharp
    corner - a stress raiser a real hobbed gear never has, because the
    hob's rounded tip cuts a trochoid there. Lifting the start a little
    leaves room for a fillet to be fitted instead.
    """
    base_radius = geometry['base_radius']
    root_radius = geometry['root_radius']

    if base_radius > root_radius:
        return base_radius
    return min(root_radius + root_fillet_factor * module * 0.5,
               geometry['tip_radius'] * 0.99)


def _gear_outline_wire(geometry, module, root_fillet_factor, samples):
    """
    The COMPLETE outer profile of the gear as one closed wire.

    This is the whole point of the rewrite. create_spur_gear below cuts a
    trapezoid per tooth with a boolean, so a 100 tooth gear costs 100
    boolean operations and every one of them is a chance to fail. Here
    the entire outline is one wire, turned into one face and extruded
    once, so tooth count costs almost nothing.

    Anticlockwise, per tooth: right fillet, right flank out to the tip,
    tip arc, left flank back down, left fillet, then the root arc across
    the gap to the next tooth.
    """
    tip_radius = geometry['tip_radius']
    root_radius = geometry['root_radius']
    angular_pitch = geometry['angular_pitch']

    flank_start_radius = _flank_start_radius(geometry, module, root_fillet_factor)
    left_flank = _left_flank(geometry, flank_start_radius, samples)
    tangent = _flank_start_tangent(geometry, flank_start_radius)
    fillet = _root_fillet(geometry, left_flank[0], tangent)

    if fillet is None:
        # No fillet fits: the flank meets the root circle directly.
        left_root_contact = left_flank[0] * (root_radius / left_flank[0].Length)
        left_flank = [left_root_contact] + left_flank
        fillet_centre = fillet_radius = None
        has_root_arc = True
    else:
        fillet_centre, fillet_radius, left_root_contact = fillet

        # Where the fillet reaches the root circle beyond the gap
        # centreline, the fillets from the two teeth either side of the
        # gap run into each other. That is not an error - it is a
        # FULL FILLET ROOT, which is what a real gear has whenever the
        # dedendum is deep relative to the tooth spacing, i.e. at low
        # tooth counts. There is simply no flat root left between the
        # teeth, so the two fillets are trimmed where they cross the
        # centreline and the root arc is dropped.
        half_pitch = angular_pitch / 2.0
        if _polar_angle(left_root_contact) >= half_pitch:
            crossing = _fillet_centreline_crossing(
                fillet_centre, fillet_radius, half_pitch)
            if crossing is None:
                raise ValueError(
                    f"Root fillet at {int(round(2 * math.pi / angular_pitch))} "
                    f"teeth cannot be closed - add profile shift or teeth"
                )
            left_root_contact = crossing
            has_root_arc = False
        else:
            has_root_arc = True

    right_flank = [_mirror_x(point) for point in left_flank]
    right_root_contact = _mirror_x(left_root_contact)

    edges = []
    for tooth in range(int(round(2 * math.pi / angular_pitch))):
        offset = tooth * angular_pitch

        def place(point, extra=0.0):
            return _rotate_2d(point, offset + extra)

        # 1. Right fillet, from the root circle up to the flank.
        if fillet_radius is not None:
            centre = place(_mirror_x(fillet_centre))
            start = place(right_root_contact)
            end = place(right_flank[0])
            middle = centre + (
                (start - centre) + (end - centre)).normalize() * fillet_radius
            edges.append(Part.Arc(start, middle, end).toShape())

        # 2. Right flank, root to tip.
        edges.append(_flank_edge([place(p) for p in right_flank]))

        # 3. Tip arc, across the top of the tooth through the centreline.
        tip_right = place(right_flank[-1])
        tip_left = place(left_flank[-1])
        tip_middle = place(FreeCAD.Vector(tip_radius, 0, 0))
        edges.append(Part.Arc(tip_right, tip_middle, tip_left).toShape())

        # 4. Left flank, tip back down to the root.
        edges.append(_flank_edge([place(p) for p in reversed(left_flank)]))

        # 5. Left fillet, back down onto the root circle.
        if fillet_radius is not None:
            centre = place(fillet_centre)
            start = place(left_flank[0])
            end = place(left_root_contact)
            middle = centre + (
                (start - centre) + (end - centre)).normalize() * fillet_radius
            edges.append(Part.Arc(start, middle, end).toShape())

        # 6. Root arc across the gap. Its midpoint is on the gap
        #    centreline, half an angular pitch from the tooth centreline.
        #    Skipped on a full fillet root, where the two fillets already
        #    meet on that centreline and there is no flat root to draw.
        if has_root_arc:
            gap_start = place(left_root_contact)
            gap_end = place(right_root_contact, angular_pitch)
            gap_middle = place(FreeCAD.Vector(root_radius, 0, 0), angular_pitch / 2.0)
            edges.append(Part.Arc(gap_start, gap_middle, gap_end).toShape())

    wire = Part.Wire(Part.__sortEdges__(edges))
    if not wire.isClosed():
        raise ValueError(
            "Gear outline did not close - a tooth profile arc is degenerate"
        )
    return wire


def _fillet_centreline_crossing(centre, radius, angle):
    """
    Where the fillet circle crosses the ray at 'angle' from the origin -
    the point at which a full fillet root meets its mirror image from the
    neighbouring tooth.

    Substituting P = s * direction into |P - C| = radius gives a
    quadratic in s. The smaller positive root is the crossing nearer the
    gear axis, which is the bottom of the root; the larger one is on the
    far side of the fillet circle and would turn the profile inside out.
    """
    direction = FreeCAD.Vector(math.cos(angle), math.sin(angle), 0)
    projection = direction.dot(centre)
    discriminant = projection ** 2 - centre.Length ** 2 + radius ** 2
    if discriminant < 0:
        return None

    root = math.sqrt(discriminant)
    for distance in sorted((projection - root, projection + root)):
        if distance > 1e-9:
            return direction * distance
    return None


def _flank_edge(points):
    """One flank as a single B-spline edge through its sampled points."""
    curve = Part.BSplineCurve()
    curve.interpolate(points)
    return curve.toShape()


def _finish_gear_body(body, geometry, module, bore_diameter, hub_diameter,
                      hub_length, lightening_holes, keyway_width, keyway_depth,
                      face_width):
    """
    Everything a gear blank needs once its teeth exist: hub, lightening
    holes, bore and keyway.

    Shared by the spur and helical gears, which differ only in how the
    toothed body is made - one extrudes its transverse profile, the other
    twists it.
    """
    total_length = face_width + hub_length
    if hub_diameter > 0 and hub_length > 0:
        body = body.fuse(Part.makeCylinder(hub_diameter / 2.0, total_length))

    if lightening_holes:
        body = _cut_lightening_holes(body, geometry, module, bore_diameter,
                                     hub_diameter, lightening_holes, face_width)

    bore = Part.makeCylinder(bore_diameter / 2.0, total_length + 2 * EPS,
                             FreeCAD.Vector(0, 0, -EPS))
    if keyway_width > 0 and keyway_depth > 0:
        bore = bore.fuse(lib_common.keyway_tool(
            bore_diameter, total_length, width=keyway_width,
            hub_depth=keyway_depth, origin=FreeCAD.Vector(0, 0, -EPS)))
    return body.cut(bore)


def create_helical_gear(normal_module, num_teeth, helix_angle, face_width,
                        bore_diameter, hand='right', hub_diameter=0.0,
                        hub_length=0.0, pressure_angle=20.0, profile_shift=0.0,
                        lightening_holes=0, keyway_width=0.0, keyway_depth=0.0,
                        root_fillet_factor=0.38, flank_samples=16):
    """
    Involute helical gear to ISO 53.

    The tooth is the same involute as a spur gear's, drawn in the
    TRANSVERSE plane - see standards.helical_gear_geometry for why that
    means the transverse module and not the normal one - and then twisted
    along the face width instead of extruded straight.

    The twist follows from the helix angle: a helix at angle beta on the
    pitch cylinder advances b axially while turning through

        theta = b * tan(beta) / r_pitch

    and the profile is lofted through enough intermediate sections to
    follow that rather than shearing linearly between the two ends.

    hand - 'right' or 'left'. A right-hand gear meshes with a left-hand
    one of the same helix angle on a parallel shaft, so the hand is not
    cosmetic and belongs on the drawing.
    """
    geometry = standards.helical_gear_geometry(
        normal_module, num_teeth, helix_angle, pressure_angle, profile_shift)
    transverse_module = geometry['transverse_module']

    if face_width <= 0:
        raise ValueError("Face width must be positive")
    if bore_diameter <= 0:
        raise ValueError("Bore diameter must be positive")
    if bore_diameter / 2.0 >= geometry['root_radius']:
        raise ValueError(
            f"A {bore_diameter:g} mm bore breaks through the tooth roots "
            f"(root diameter is {2 * geometry['root_radius']:.2f} mm)")
    if hub_diameter and hub_diameter <= bore_diameter:
        raise ValueError("Hub diameter must be larger than the bore")
    if str(hand).lower() not in ('right', 'left'):
        raise ValueError("hand must be 'right' or 'left'")

    profile = _gear_outline_wire(geometry, transverse_module,
                                 root_fillet_factor, flank_samples)

    twist = face_width * math.tan(geometry['helix_angle_rad']) \
        / geometry['pitch_radius']
    if str(hand).lower() == 'left':
        twist = -twist

    # One section per few degrees of twist: enough to follow the helix
    # rather than shear straight between the ends, without lofting
    # through more wires than the shape needs.
    sections = max(3, int(abs(math.degrees(twist)) / 4.0) + 2)

    wires = []
    for index in range(sections):
        fraction = index / (sections - 1)
        wire = profile.copy()
        wire.rotate(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 0, 1),
                    math.degrees(twist * fraction))
        wire.translate(FreeCAD.Vector(0, 0, face_width * fraction))
        wires.append(wire)

    body = Part.makeLoft(wires, True, False)
    if not body.isValid():
        raise ValueError(
            "The helical body did not loft cleanly - try a smaller helix "
            "angle or a narrower face width")

    body = _finish_gear_body(body, geometry, transverse_module, bore_diameter,
                             hub_diameter, hub_length, lightening_holes,
                             keyway_width, keyway_depth, face_width)
    return lib_common.finish(body)


def create_involute_spur_gear(module, num_teeth, face_width, bore_diameter,
                              hub_diameter=0.0, hub_length=0.0,
                              pressure_angle=20.0, profile_shift=0.0,
                              lightening_holes=0,
                              keyway_width=0.0, keyway_depth=0.0,
                              root_fillet_factor=0.38, flank_samples=16):
    """
    Involute spur gear to ISO 53 / DIN 867.

    Replaces create_spur_gear, whose teeth are trapezoids: an approximation
    that looks like a gear and will not mesh like one, because the constant
    velocity ratio a real gear drive depends on comes specifically from the
    involute flank shape.

    module            - tooth size; pitch diameter = module * num_teeth
    num_teeth         - tooth count
    face_width        - thickness of the gear body
    bore_diameter     - shaft bore, cut through body and hub
    hub_diameter      - 0 for a plain disc gear
    hub_length        - how far the hub stands proud of the +Z face
    pressure_angle    - degrees; 20 is standard, 14.5 is legacy
    profile_shift     - x in modules; positive shifts the tooth outward and
                        is how a gear with few teeth avoids undercutting
    lightening_holes  - holes through the web; 0 for none, skipped
                        automatically when the web is too narrow to take them
    keyway_width/_depth - 0 for none; normally filled in from DIN 6885 by
                        standards.derive_spur_gear
    root_fillet_factor - hob tip rounding in modules, used only where the
                        fillet is not already forced by tangency
    flank_samples     - points interpolated along each involute flank
    """
    geometry = standards.gear_geometry(module, num_teeth, pressure_angle, profile_shift)

    if face_width <= 0:
        raise ValueError("Face width must be positive")
    if bore_diameter <= 0:
        raise ValueError("Bore diameter must be positive")
    if bore_diameter / 2.0 >= geometry['root_radius']:
        raise ValueError(
            f"A {bore_diameter:g} mm bore breaks through the tooth roots "
            f"(root diameter is {2 * geometry['root_radius']:.2f} mm)"
        )
    if hub_diameter and hub_diameter <= bore_diameter:
        raise ValueError("Hub diameter must be larger than the bore")

    # 1. The teeth: one wire, one face, one extrude.
    body = Part.Face(_gear_outline_wire(
        geometry, module, root_fillet_factor, flank_samples)
    ).extrude(FreeCAD.Vector(0, 0, face_width))

    # 2. Hub, standing proud of the +Z face. Overlaps into the body rather
    #    than sitting flush on it, so the fuse has a clean intersection.
    total_length = face_width + hub_length
    if hub_diameter > 0 and hub_length > 0:
        body = body.fuse(Part.makeCylinder(hub_diameter / 2.0, total_length))

    # 3. Lightening holes, before the bore so the web width is measured
    #    against solid material.
    if lightening_holes:
        body = _cut_lightening_holes(body, geometry, module, bore_diameter,
                                     hub_diameter, lightening_holes, face_width)

    # 4. Bore and keyway, cut through body and hub together as one tool.
    bore = Part.makeCylinder(bore_diameter / 2.0, total_length + 2 * EPS,
                             FreeCAD.Vector(0, 0, -EPS))
    if keyway_width > 0 and keyway_depth > 0:
        bore = bore.fuse(lib_common.keyway_tool(
            bore_diameter, total_length, width=keyway_width,
            hub_depth=keyway_depth, origin=FreeCAD.Vector(0, 0, -EPS)))
    body = body.cut(bore)

    return lib_common.finish(body)


def _cut_lightening_holes(body, geometry, module, bore_diameter,
                          hub_diameter, count, face_width):
    """
    Ring of holes through the web, or the body untouched when there is no
    room for them. Silently skipping is deliberate: the hole count is a
    convenience, and refusing to build an otherwise valid gear because a
    cosmetic feature does not fit would be the wrong trade.
    """
    inner = max(hub_diameter, bore_diameter) / 2.0
    # Leave a rim of one module under the tooth roots.
    outer = geometry['root_radius'] - module

    web = outer - inner
    if web < 3.0 * module or count < 1:
        return body

    pitch_radius = (inner + outer) / 2.0
    # Fit the hole to the web, and to the space between neighbours.
    by_web = web * 0.55
    by_spacing = 2.0 * pitch_radius * math.sin(math.pi / count) * 0.6
    hole_diameter = min(by_web, by_spacing)
    if hole_diameter < module:
        return body

    return body.cut(lib_common.bolt_circle_tool(
        2.0 * pitch_radius, hole_diameter, count, face_width,
        origin=FreeCAD.Vector(0, 0, 0)))


# ==========================================================================
# Synchronous (timing) belt pulley
# ==========================================================================

def _pulley_outline_wire(groove, teeth):
    """
    Complete outer profile of a timing pulley as one closed wire.

    Same construction as the gear: build the whole outline once and
    extrude it, rather than cutting a groove per tooth.

    Anticlockwise, per tooth: the groove, then the land arc across to the
    next one. Everything is laid out for a groove centred on +X and then
    rotated into place, so there is only one groove shape to get right.
    """
    angular_pitch = 2.0 * math.pi / teeth
    outside_radius = groove['outside_radius']
    breakout = groove['breakout_x']
    half_width = groove['half_width']

    # Where the groove breaks out of the outside diameter, for a groove
    # centred on the +X axis.
    right = FreeCAD.Vector(breakout, -half_width, 0)
    left = FreeCAD.Vector(breakout, half_width, 0)

    if groove['form'] == 'curvilinear':
        # One arc, bottoming out on the tooth centreline. Passing the
        # deepest point to a three-point arc picks the major arc for
        # free - the minor one would bulge outward into the belt.
        deepest = FreeCAD.Vector(groove['root_radius'], 0, 0)
        groove_edges = [Part.Arc(right, deepest, left).toShape()]
    else:
        bottom_half = groove['bottom_half_width']
        bottom_right = FreeCAD.Vector(groove['root_radius'], -bottom_half, 0)
        bottom_left = FreeCAD.Vector(groove['root_radius'], bottom_half, 0)
        groove_edges = [
            Part.LineSegment(right, bottom_right).toShape(),
            Part.LineSegment(bottom_right, bottom_left).toShape(),
            Part.LineSegment(bottom_left, left).toShape(),
        ]

    edges = []
    for tooth in range(teeth):
        offset = tooth * angular_pitch

        for edge in groove_edges:
            edges.append(_rotate_shape(edge, offset))

        # Land: the arc of untouched outside diameter carrying on to the
        # next groove. Its midpoint sits half a pitch further round.
        land_start = _rotate_2d(left, offset)
        land_end = _rotate_2d(right, offset + angular_pitch)
        land_middle = _rotate_2d(
            FreeCAD.Vector(outside_radius, 0, 0), offset + angular_pitch / 2.0)
        edges.append(Part.Arc(land_start, land_middle, land_end).toShape())

    wire = Part.Wire(Part.__sortEdges__(edges))
    if not wire.isClosed():
        raise ValueError("Pulley outline did not close")
    return wire


def _rotate_shape(shape, angle):
    copy = shape.copy()
    copy.rotate(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 0, 1),
                math.degrees(angle))
    return copy


def create_timing_pulley(profile, teeth, belt_width, bore_diameter,
                         hub_diameter=0.0, hub_length=0.0,
                         flange_style='both', flange_diameter=0.0,
                         flange_thickness=0.0, keyway_width=0.0,
                         keyway_depth=0.0):
    """
    Synchronous (timing) belt pulley - HTD, GT or T profile.

    The dimension that decides whether this is a real pulley or a
    convincing-looking wrong one is the PITCH LINE DIFFERENTIAL. A timing
    belt's pitch line runs through its steel cords, above the root of its
    teeth, so it sits OUTSIDE the pulley. The pulley's outside diameter is
    therefore SMALLER than its pitch diameter:

        pitch diameter   = pitch * teeth / pi
        outside diameter = pitch diameter - 2 * PLD

    Get that backwards and the belt still fits, the drive still turns, and
    the ratio and centre distance are both quietly wrong. See
    standards.pulley_diameters.

    profile        - 'HTD3M' | 'HTD5M' | 'HTD8M' | 'GT2' | 'T5' | 'T10'
    teeth          - tooth count
    belt_width     - width of the toothed rim
    flange_style   - 'both' | 'one' | 'none'; flanges keep the belt on
    keyway_*       - normally from DIN 6885 via the derive hook

    Everything else is filled in by standards.derive_timing_pulley.
    """
    groove = standards.pulley_groove(profile, int(teeth))

    if belt_width <= 0:
        raise ValueError("Belt width must be positive")
    if bore_diameter <= 0:
        raise ValueError("Bore diameter must be positive")
    if bore_diameter / 2.0 >= groove['root_radius']:
        raise ValueError(
            f"A {bore_diameter:g} mm bore breaks through the groove roots "
            f"(root diameter is {2 * groove['root_radius']:.2f} mm)"
        )
    if hub_diameter and hub_diameter <= bore_diameter:
        raise ValueError("Hub diameter must be larger than the bore")
    if flange_style not in ('both', 'one', 'none'):
        raise ValueError("flange_style must be 'both', 'one' or 'none'")

    # 1. Toothed rim: one wire, one face, one extrude.
    body = Part.Face(_pulley_outline_wire(groove, int(teeth))).extrude(
        FreeCAD.Vector(0, 0, belt_width))

    # 2. Flanges. 'one' puts it on the -Z side, leaving the hub face
    #    clear, which is how a single-flanged pulley is normally fitted.
    flanges = {'both': (True, True), 'one': (True, False), 'none': (False, False)}
    bottom_flange, top_flange = flanges[flange_style]

    if (bottom_flange or top_flange) and flange_diameter > 0:
        if flange_diameter <= groove['outside_diameter']:
            raise ValueError(
                "Flange diameter must exceed the pulley outside diameter")
        if bottom_flange:
            body = body.fuse(Part.makeCylinder(
                flange_diameter / 2.0, flange_thickness + EPS,
                FreeCAD.Vector(0, 0, -flange_thickness)))
        if top_flange:
            body = body.fuse(Part.makeCylinder(
                flange_diameter / 2.0, flange_thickness + EPS,
                FreeCAD.Vector(0, 0, belt_width - EPS)))

    bottom = -flange_thickness if bottom_flange else 0.0
    top = belt_width + (flange_thickness if top_flange else 0.0)

    # 3. Hub, standing proud of the +Z face past any flange there.
    if hub_diameter > 0 and hub_length > 0:
        top = belt_width + hub_length
        body = body.fuse(Part.makeCylinder(
            hub_diameter / 2.0, top - bottom, FreeCAD.Vector(0, 0, bottom)))

    # 4. Bore and keyway, through rim, flanges and hub as one tool.
    length = top - bottom
    bore = Part.makeCylinder(bore_diameter / 2.0, length + 2 * EPS,
                             FreeCAD.Vector(0, 0, bottom - EPS))
    if keyway_width > 0 and keyway_depth > 0:
        bore = bore.fuse(lib_common.keyway_tool(
            bore_diameter, length, width=keyway_width, hub_depth=keyway_depth,
            origin=FreeCAD.Vector(0, 0, bottom - EPS)))
    body = body.cut(bore)

    return lib_common.finish(body)


# ==========================================================================
# Legacy
# ==========================================================================

def create_spur_gear(module, num_teeth, thickness, bore_diameter):
    """
    Generates a professional spur gear based on standard metric module.

    SUPERSEDED by create_involute_spur_gear. The teeth here are
    trapezoids, so this will not mesh correctly with anything. Kept
    because test_model.py and the ad-hoc scripts still call it.
    """
    if num_teeth < 3:
        raise ValueError("A gear must have at least 3 teeth.")
        
    # Standardní výpočty ozubeného kola
    pitch_radius = (module * num_teeth) / 2.0
    outer_radius = pitch_radius + module
    root_radius = pitch_radius - (1.25 * module)
    
    # 1. Vytvoření základního disku (polotovaru)
    gear = Part.makeCylinder(outer_radius, thickness)
    
    # 2. Vyříznutí středové díry (Bore) pro hřídel
    if bore_diameter > 0:
        bore = Part.makeCylinder(bore_diameter / 2.0, thickness + 2 * EPS)
        bore.translate(FreeCAD.Vector(0, 0, -EPS))
        gear = gear.cut(bore)
        
    # 3. Vytvoření nástroje pro vyříznutí mezery mezi zuby (Cutter)
    # Pro zjednodušení používáme aproximaci evolventy pomocí lichoběžníku,
    # což pro 3D tisk a vizualizaci naprosto dostačuje.
    tooth_angle_rad = (2 * math.pi) / num_teeth
    gap_angle_rad = tooth_angle_rad / 2.0
    
    gap_bottom_half_angle = gap_angle_rad * 0.4
    gap_top_half_angle = gap_angle_rad * 0.75
    cut_outer = outer_radius + module
    
    p1 = FreeCAD.Vector(root_radius * math.cos(-gap_bottom_half_angle), root_radius * math.sin(-gap_bottom_half_angle), 0)
    p2 = FreeCAD.Vector(cut_outer * math.cos(-gap_top_half_angle), cut_outer * math.sin(-gap_top_half_angle), 0)
    p3 = FreeCAD.Vector(cut_outer * math.cos(gap_top_half_angle), cut_outer * math.sin(gap_top_half_angle), 0)
    p4 = FreeCAD.Vector(root_radius * math.cos(gap_bottom_half_angle), root_radius * math.sin(gap_bottom_half_angle), 0)
    
    boundary = Part.makePolygon([p1, p2, p3, p4, p1])
    face = Part.Face(boundary)
    cutter_base = face.extrude(FreeCAD.Vector(0, 0, thickness + 2 * EPS))
    cutter_base.translate(FreeCAD.Vector(0, 0, -EPS))
    
    # 4. Odečtení všech mezer po obvodu
    for i in range(int(num_teeth)):
        c = cutter_base.copy()
        c.rotate(FreeCAD.Vector(0,0,0), FreeCAD.Vector(0,0,1), i * (360.0 / num_teeth))
        gear = gear.cut(c)
        
    return lib_common.finish(gear)

def create_v_belt_pulley(d_out, w_pulley, v_angle, v_depth, v_width, d_hub, l_hub, d_bore, key_w, key_h):
    """
    Vygeneruje klínovou řemenici s nábojem a drážkou pro pero.
    
    Parametry:
    d_out    - Vnější průměr řemenice
    w_pulley - Šířka hlavní části řemenice
    v_angle  - Úhel klínové drážky ve stupních (obvykle 34 nebo 38)
    v_depth  - Hloubka klínové drážky
    v_width  - Šířka klínové drážky na horním okraji
    d_hub    - Průměr náboje
    l_hub    - Přesah náboje (o kolik mm náboj vystupuje z řemenice)
    d_bore   - Průměr vnitřní díry pro hřídel
    key_w    - Šířka drážky pro pero
    key_h    - Výška drážky pro pero (měřeno od stěny vnitřní díry)
    """
    
    # 1. Základní tělo (hlavní válec + válec náboje)
    body = Part.makeCylinder(d_out / 2.0, w_pulley)
    hub = Part.makeCylinder(d_hub / 2.0, w_pulley + l_hub)
    pulley_solid = body.fuse(hub)
    
    # 2. Vyřezání klínové drážky (Rotace 2D profilu drážky a následný Boolean Cut)
    alpha = math.radians(v_angle / 2.0)
    bot_w_half = (v_width / 2.0) - (v_depth * math.tan(alpha))
    
    z_center = w_pulley / 2.0
    r_outer = (d_out / 2.0) + 5.0  # Přesah pro čistý řez
    
    p1 = FreeCAD.Vector(r_outer, 0, z_center - v_width/2.0)
    p2 = FreeCAD.Vector((d_out/2.0) - v_depth, 0, z_center - bot_w_half)
    p3 = FreeCAD.Vector((d_out/2.0) - v_depth, 0, z_center + bot_w_half)
    p4 = FreeCAD.Vector(r_outer, 0, z_center + v_width/2.0)
    
    # Uzavření řezáku z vnější strany
    p5 = FreeCAD.Vector(r_outer + 10, 0, z_center + v_width/2.0)
    p6 = FreeCAD.Vector(r_outer + 10, 0, z_center - v_width/2.0)
    
    wire = Part.makePolygon([p1, p2, p3, p4, p5, p6, p1])
    face = Part.Face(wire)
    
    # Ortočení profilu kolem osy Z (vytvoří kruhový prstenec drážky)
    groove_cut = face.revolve(FreeCAD.Vector(0,0,0), FreeCAD.Vector(0,0,1), 360)
    pulley_solid = pulley_solid.cut(groove_cut)
    
    # 3. Vyřezání středové díry a drážky pro pero s využitím bezpečné tolerance (EPS)
    total_length = w_pulley + l_hub + (2 * EPS)
    bore = Part.makeCylinder(d_bore / 2.0, total_length)
    bore.translate(FreeCAD.Vector(0, 0, -EPS))
    
    # Drážka pro pero (Keyway) jako hranol
    keyway = Part.makeBox(key_w, (d_bore / 2.0) + key_h, total_length)
    # Vycentrování hranolu na osu X a posun po ose Z
    keyway.translate(FreeCAD.Vector(-key_w / 2.0, 0, -EPS))
    
    # Spojení díry a drážky pro pero do jednoho nástroje
    center_hole = bore.fuse(keyway)
    pulley_solid = pulley_solid.cut(center_hole)
    
    return lib_common.finish(pulley_solid)