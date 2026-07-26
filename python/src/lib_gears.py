import FreeCAD
import Part
import math
from core_tools import EPS

import lib_common
import standards


# === Involute spur gear (ISO 53 / DIN 867) ===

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

    involute_flank_points sweeps anticlockwise from the base circle, but a
    tooth gets THINNER as radius grows - the opposite - so the curve is
    mirrored and swung out to the tooth's half thickness at the base circle.
    """
    raw = lib_common.involute_flank_points(
        geometry['base_radius'], flank_start_radius, geometry['tip_radius'], samples)
    beta = geometry['half_thickness_base']
    return [_rotate_2d(_mirror_x(point), beta) for point in raw]


def _flank_start_tangent(geometry, flank_start_radius):
    """
    Unit tangent of the flank at its lower end, pointing outward.

    Tangent at roll angle t is (cos t, sin t); at t = 0 it is RADIAL, so the
    involute leaves the base circle along the radius - this is what makes the
    root fillet below solvable in closed form.
    """
    base_radius = geometry['base_radius']
    t = math.sqrt(max((flank_start_radius / base_radius) ** 2 - 1.0, 0.0))
    tangent = FreeCAD.Vector(math.cos(t), math.sin(t), 0)
    return _rotate_2d(_mirror_x(tangent), geometry['half_thickness_base'])


def _root_fillet(geometry, flank_start, tangent):
    """
    Circular fillet tangent to BOTH the flank lower end and the root circle.
    Returns (centre, radius, root_contact_point), or None if none with
    positive radius exists.

    Closed-form tangency solve: centre at rho from the flank (C = P0 + rho*N)
    and rr + rho from the axis (|C| = rr + rho) gives
        rho = (rr^2 - r0^2) / (2 * (P0 . N - rr))
    with r0 = |P0|. Both normals are tried; the one placing the fillet in the
    tooth GAP wins. With the flank at the base circle rho is forced by
    tangency, not free - see _flank_start_radius for the >~41-teeth case.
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
        # Keep the fillet on the gap side (further round than the flank); the
        # other root lies inside the tooth body.
        if _polar_angle(centre) <= _polar_angle(flank_start):
            continue
        if best is None or radius < best[1]:
            contact = centre * (root_radius / centre.Length)
            best = (centre, radius, contact)

    return best


def _flank_start_radius(geometry, module, root_fillet_factor):
    """
    Radius at which the involute flank begins.

    Normally the base circle (the involute does not exist inside it). Past
    ~41 teeth the base circle sinks below the root circle and the flank would
    meet the root at a sharp corner - a stress raiser a real hobbed gear
    avoids via the hob's trochoidal tip. Lift the start to leave room for a
    fillet instead.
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

    Point of the rewrite: the old gear cut a trapezoid per tooth, so N teeth
    cost N booleans and N chances to fail. Here the whole outline is one wire,
    one face, one extrude - tooth count costs almost nothing.

    Anticlockwise, per tooth: right fillet, right flank to tip, tip arc, left
    flank down, left fillet, then the root arc across the gap to the next.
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

        # If the fillet reaches the root beyond the gap centreline, the two
        # neighbouring fillets meet: a FULL FILLET ROOT (deep dedendum / low
        # tooth count), with no flat root left. Trim both at the centreline
        # and drop the root arc.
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

        # Right fillet, root circle up to the flank.
        if fillet_radius is not None:
            centre = place(_mirror_x(fillet_centre))
            start = place(right_root_contact)
            end = place(right_flank[0])
            middle = centre + (
                (start - centre) + (end - centre)).normalize() * fillet_radius
            edges.append(Part.Arc(start, middle, end).toShape())

        # Right flank, root to tip.
        edges.append(_flank_edge([place(p) for p in right_flank]))

        # Tip arc, across the top through the centreline.
        tip_right = place(right_flank[-1])
        tip_left = place(left_flank[-1])
        tip_middle = place(FreeCAD.Vector(tip_radius, 0, 0))
        edges.append(Part.Arc(tip_right, tip_middle, tip_left).toShape())

        # Left flank, tip back down to the root.
        edges.append(_flank_edge([place(p) for p in reversed(left_flank)]))

        # Left fillet, back down onto the root circle.
        if fillet_radius is not None:
            centre = place(fillet_centre)
            start = place(left_flank[0])
            end = place(left_root_contact)
            middle = centre + (
                (start - centre) + (end - centre)).normalize() * fillet_radius
            edges.append(Part.Arc(start, middle, end).toShape())

        # Root arc across the gap, midpoint on the gap centreline. Skipped on
        # a full fillet root, where the two fillets already meet there.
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
    Where the fillet circle crosses the ray at 'angle' - where a full fillet
    root meets its mirror from the neighbouring tooth.

    P = s * direction into |P - C| = radius gives a quadratic in s. The
    smaller positive root is the bottom of the root; the larger one is on the
    far side of the circle and would turn the profile inside out.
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
    Add hub, lightening holes, bore and keyway to a toothed blank.

    Shared by spur and helical gears, which differ only in how the toothed
    body is made (extrude vs twist).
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

    Same involute as a spur gear, drawn in the TRANSVERSE plane (hence the
    transverse module, not the normal - see standards.helical_gear_geometry)
    and twisted along the face width rather than extruded straight. The twist
    theta = b * tan(beta) / r_pitch is lofted through enough sections to
    follow the helix rather than shear straight between the ends.

    hand - 'right' or 'left'. A right-hand gear meshes with a left-hand one on
    a parallel shaft, so hand is not cosmetic and belongs on the drawing.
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
    # without lofting through more wires than the shape needs.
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

    Replaces an earlier trapezoidal-tooth gear: that looks like a gear but
    will not mesh like one, since the constant velocity ratio comes from the
    involute flank shape specifically.

    module            - tooth size; pitch diameter = module * num_teeth
    pressure_angle    - degrees; 20 is standard, 14.5 is legacy
    profile_shift     - x in modules; positive shifts the tooth outward, how a
                        gear with few teeth avoids undercutting
    lightening_holes  - holes through the web; 0 for none, skipped
                        automatically when the web is too narrow
    keyway_width/_depth - 0 for none; normally from DIN 6885 via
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

    # Teeth: one wire, one face, one extrude.
    body = Part.Face(_gear_outline_wire(
        geometry, module, root_fillet_factor, flank_samples)
    ).extrude(FreeCAD.Vector(0, 0, face_width))

    # Hub, proud of the +Z face. Overlaps into the body (not flush) so the
    # fuse has a clean intersection.
    total_length = face_width + hub_length
    if hub_diameter > 0 and hub_length > 0:
        body = body.fuse(Part.makeCylinder(hub_diameter / 2.0, total_length))

    # Lightening holes before the bore, so web width is measured against solid.
    if lightening_holes:
        body = _cut_lightening_holes(body, geometry, module, bore_diameter,
                                     hub_diameter, lightening_holes, face_width)

    # Bore and keyway, cut through body and hub as one tool.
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
    Ring of holes through the web, or the body untouched when there is no room.
    Silently skipping is deliberate: the hole count is a convenience, and
    refusing an otherwise valid gear over a cosmetic feature is the wrong trade.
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


# === Synchronous (timing) belt pulley ===

def _pulley_outline_wire(groove, teeth):
    """
    Complete outer profile of a timing pulley as one closed wire.

    Same construction as the gear: whole outline once, then extrude, rather
    than a groove-per-tooth boolean. Anticlockwise per tooth: groove, then the
    land arc to the next. The groove is laid out on +X and rotated into place,
    so there is only one groove shape to get right.
    """
    angular_pitch = 2.0 * math.pi / teeth
    outside_radius = groove['outside_radius']
    breakout = groove['breakout_x']
    half_width = groove['half_width']

    # Where the groove breaks out of the outside diameter (groove on +X).
    right = FreeCAD.Vector(breakout, -half_width, 0)
    left = FreeCAD.Vector(breakout, half_width, 0)

    if groove['form'] == 'curvilinear':
        # One arc bottoming out on the centreline. Passing the deepest point
        # to a 3-point arc picks the major arc; the minor one would bulge
        # outward into the belt.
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

        # Land: arc of untouched outside diameter to the next groove,
        # midpoint half a pitch further round.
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

    Critical dimension is the PITCH LINE DIFFERENTIAL: the belt's pitch line
    runs through its cords, above the tooth roots, so it sits OUTSIDE the
    pulley and the outside diameter is SMALLER than the pitch diameter:
        outside diameter = pitch diameter - 2 * PLD   (pitch dia = pitch*teeth/pi)
    Get it backwards and the belt still fits but the ratio and centre distance
    are quietly wrong. See standards.pulley_diameters.

    profile        - 'HTD3M' | 'HTD5M' | 'HTD8M' | 'GT2' | 'T5' | 'T10'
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

    # Toothed rim: one wire, one face, one extrude.
    body = Part.Face(_pulley_outline_wire(groove, int(teeth))).extrude(
        FreeCAD.Vector(0, 0, belt_width))

    # Flanges. 'one' puts it on the -Z side, leaving the hub face clear, as a
    # single-flanged pulley is normally fitted.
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

    # Hub, proud of the +Z face past any flange there.
    if hub_diameter > 0 and hub_length > 0:
        top = belt_width + hub_length
        body = body.fuse(Part.makeCylinder(
            hub_diameter / 2.0, top - bottom, FreeCAD.Vector(0, 0, bottom)))

    # Bore and keyway, through rim, flanges and hub as one tool.
    length = top - bottom
    bore = Part.makeCylinder(bore_diameter / 2.0, length + 2 * EPS,
                             FreeCAD.Vector(0, 0, bottom - EPS))
    if keyway_width > 0 and keyway_depth > 0:
        bore = bore.fuse(lib_common.keyway_tool(
            bore_diameter, length, width=keyway_width, hub_depth=keyway_depth,
            origin=FreeCAD.Vector(0, 0, bottom - EPS)))
    body = body.cut(bore)

    return lib_common.finish(body)


# === Legacy ===

def create_v_belt_pulley(profile, grooves, datum_diameter, outside_diameter,
                         root_diameter, groove_angle, datum_width, top_width,
                         above_datum, below_datum, groove_depth, groove_pitch,
                         edge_distance, face_width, bore_diameter,
                         hub_diameter=0.0, hub_length=0.0,
                         keyway_width=0.0, keyway_depth=0.0):
    """
    ISO 4183 / DIN 2211 V-belt pulley.

    Specified from the DATUM diameter (where the belt's neutral layer runs, so
    it sets the drive ratio), not the outside diameter which falls out of it.
    The old version took an outside diameter and hand-typed groove angle/depth/
    width, which could describe a groove no real belt fits.

    Arguments normally arrive worked out by standards.derive_v_belt_pulley, but
    stay explicit so the function can be driven directly.

    Grooves are 'groove_pitch' apart with 'edge_distance' from the outermost
    groove centre to each face, which sets the face width - a two-groove SPA
    pulley is 35 mm wide because 15 + 2x10 is.
    """
    if grooves < 1:
        raise ValueError("A pulley needs at least one groove")
    if bore_diameter <= 0:
        raise ValueError("Bore diameter must be positive")
    if hub_diameter and hub_diameter <= bore_diameter:
        raise ValueError("Hub diameter must exceed the bore, or be 0")
    if root_diameter <= max(bore_diameter, hub_diameter):
        raise ValueError(
            f"The groove root at {root_diameter:g} reaches the "
            f"{max(bore_diameter, hub_diameter):g} bore or hub")

    # Body, and the hub proud of the +Z face.
    body = Part.makeCylinder(outside_diameter / 2.0, face_width)
    if hub_diameter > 0 and hub_length > 0:
        body = body.fuse(Part.makeCylinder(hub_diameter / 2.0,
                                           face_width + hub_length))

    # Grooves: each a trapezoid revolved about the axis - top_width at the
    # outside diameter, datum_width at the datum line, root_width at bottom.
    half = math.tan(math.radians(groove_angle / 2.0))
    root_width = datum_width - 2.0 * below_datum * half
    if root_width <= 0:
        raise ValueError(
            f"A {groove_angle:g} degree groove {below_datum:g} mm below the "
            f"datum line closes to nothing - the flanks cross")

    overrun = outside_diameter / 2.0 + 5.0
    for index in range(int(grooves)):
        centre = edge_distance + index * groove_pitch
        profile_points = [
            FreeCAD.Vector(overrun, 0, centre - top_width / 2.0 - EPS),
            FreeCAD.Vector(outside_diameter / 2.0, 0, centre - top_width / 2.0),
            FreeCAD.Vector(root_diameter / 2.0, 0, centre - root_width / 2.0),
            FreeCAD.Vector(root_diameter / 2.0, 0, centre + root_width / 2.0),
            FreeCAD.Vector(outside_diameter / 2.0, 0, centre + top_width / 2.0),
            FreeCAD.Vector(overrun, 0, centre + top_width / 2.0 + EPS),
        ]
        wire = Part.makePolygon(profile_points + [profile_points[0]])
        cutter = Part.Face(wire).revolve(FreeCAD.Vector(0, 0, 0),
                                         FreeCAD.Vector(0, 0, 1), 360)
        body = body.cut(cutter)

    # Bore and keyway, cut through body and hub as one tool. Keyway now comes
    # from DIN 6885 via lib_common, not two hand-typed numbers.
    total = face_width + (hub_length if hub_diameter > 0 else 0.0)
    bore = Part.makeCylinder(bore_diameter / 2.0, total + 2 * EPS,
                             FreeCAD.Vector(0, 0, -EPS))
    if keyway_width > 0 and keyway_depth > 0:
        bore = bore.fuse(lib_common.keyway_tool(
            bore_diameter, total, width=keyway_width,
            hub_depth=keyway_depth, origin=FreeCAD.Vector(0, 0, -EPS)))
    body = body.cut(bore)

    return lib_common.finish(body)