"""
Shared geometry helpers, deduplicated from lib_fasteners/lib_flanges/lib_gears.

Imports FreeCAD, unlike standards.py. Dependency runs one way only -
lib_common may read standards, never the reverse - because standards has to
stay importable inside LabVIEW's own Python session (no FreeCAD there).

Convention: *_tool functions return a shape meant to be CUT, already
oversized by EPS where it breaks a surface. Everything else returns a solid.

CAREFUL - FreeCAD.Vector.normalize()/.multiply() mutate IN PLACE and return
self, silently corrupting shared constants and loop accumulators. Use
_unit() and the * operator, which return new vectors.
"""

import math

import FreeCAD
import Part

import standards
from core_tools import EPS

Z_AXIS = FreeCAD.Vector(0, 0, 1)
X_AXIS = FreeCAD.Vector(1, 0, 0)
Y_AXIS = FreeCAD.Vector(0, 1, 0)


def _v(vector, fallback):
    """A private copy of 'vector', or of 'fallback' when it is None."""
    source = fallback if vector is None else vector
    return FreeCAD.Vector(source.x, source.y, source.z)


def _unit(vector, fallback=None):
    """Normalised COPY - never touches the caller's vector."""
    result = _v(vector, fallback if fallback is not None else Z_AXIS)
    length = result.Length
    if length < 1e-12:
        raise ValueError("Direction vector has zero length")
    return FreeCAD.Vector(result.x / length, result.y / length, result.z / length)


def _perpendicular(axis):
    """
    Two unit vectors spanning the plane normal to 'axis', right-handed (u x v
    along the axis).

    'u' is a projected reference direction, not a raw cross product: for Z
    this gives exactly (X, Y). Crossing twice would give (Y, -X) - a valid
    basis, but it silently rotates every keyway and bolt circle a quarter turn.
    """
    reference = Y_AXIS if abs(axis.dot(X_AXIS)) > 0.9 else X_AXIS
    u = _unit(reference - axis * axis.dot(reference))
    return u, _unit(axis.cross(u))


# --------------------------------------------------------------------------
# Primitives
# --------------------------------------------------------------------------

def hex_prism(across_flats, height, origin=None):
    """
    Hexagonal prism extruded along +Z, centred on the origin in X and Y.

    'across_flats' is the spanner size (ISO 4014 s), so the polygon is drawn
    on the larger CIRCUMSCRIBED (across-corners) radius. Swapping the two
    makes a bolt head no spanner fits - hence the explicit parameter name.
    """
    if across_flats <= 0 or height <= 0:
        raise ValueError("Hex prism needs a positive size and height")

    circumscribed = (across_flats / 2.0) / math.cos(math.pi / 6)
    points = [
        FreeCAD.Vector(circumscribed * math.cos(i * math.pi / 3),
                       circumscribed * math.sin(i * math.pi / 3), 0)
        for i in range(7)
    ]

    prism = Part.Face(Part.makePolygon(points)).extrude(FreeCAD.Vector(0, 0, height))
    if origin is not None:
        prism.translate(origin)
    return prism


def bolt_circle_tool(pitch_circle_diameter, hole_diameter, count, depth,
                     start_angle=0.0, origin=None, axis=None):
    """
    Cutting tool for an evenly spaced ring of holes, as ONE compound.

    Compound so the caller does a single cut() instead of one per hole.
    'depth' is the material thickness; EPS overhang at both ends is added
    here, so do not pre-extend it.
    """
    count = int(count)
    if count < 1:
        raise ValueError("A bolt circle needs at least one hole")
    if hole_diameter <= 0 or depth <= 0:
        raise ValueError("Bolt circle needs a positive hole diameter and depth")

    direction = _unit(axis, Z_AXIS)
    centre = _v(origin, FreeCAD.Vector(0, 0, 0))
    u, v = _perpendicular(direction)
    radius = pitch_circle_diameter / 2.0

    base = centre - direction * EPS
    holes = []
    for i in range(count):
        angle = start_angle + 2.0 * math.pi * i / count
        offset = u * (radius * math.cos(angle)) + v * (radius * math.sin(angle))
        holes.append(Part.makeCylinder(hole_diameter / 2.0, depth + 2 * EPS,
                                       base + offset, direction))
    return Part.makeCompound(holes)


def obround_slot_tool(length, width, depth, centre=None, axis=None, along=None,
                      through=True):
    """
    Cutting tool for a slot with semicircular ends (an obround).

    'length' is overall, end to end. When it equals 'width' the bridge is
    skipped and it degrades to a plain round hole.

    through=True adds EPS overhang at BOTH ends. Set it False for a BLIND
    slot (e.g. a keyway floor) - otherwise it quietly cuts EPS deeper than
    asked (a 4 mm DIN 6885 keyway comes out 5 mm deep) with no error.
    """
    if length < width:
        raise ValueError(
            f"Slot length {length:g} cannot be shorter than its width {width:g}"
        )
    if width <= 0 or depth <= 0:
        raise ValueError("Slot needs a positive width and depth")

    direction = _unit(axis, Z_AXIS)
    middle = _v(centre, FreeCAD.Vector(0, 0, 0))
    run = _unit(along, X_AXIS)

    radius = width / 2.0
    travel = length - width
    # Entry side always overhangs; the far side only when cutting through.
    height = depth + (2 * EPS if through else EPS)
    base = middle - direction * EPS

    near = base - run * (travel / 2.0)
    tool = Part.makeCylinder(radius, height, near, direction)

    if travel > 1e-9:
        far = base + run * (travel / 2.0)
        tool = tool.fuse(Part.makeCylinder(radius, height, far, direction))

        # Bridge is an explicit extruded face (makeBox takes no direction),
        # so it stays correct for any axis, not just Z.
        side = _unit(direction.cross(run))
        corner = near - side * radius
        p1 = corner
        p2 = corner + run * travel
        p3 = p2 + side * width
        p4 = corner + side * width
        bridge = Part.Face(Part.makePolygon([p1, p2, p3, p4, p1]))
        tool = tool.fuse(bridge.extrude(direction * height))

    return tool


def keyway_tool(bore_diameter, length, width=None, hub_depth=None,
                origin=None, axis=None):
    """
    DIN 6885 keyway cutting tool for a BORE (gear/pulley/sprocket hub), not
    a shaft.

    Leave 'width'/'hub_depth' as None to take them from the standard for this
    bore size. 'hub_depth' is measured outward from the bore SURFACE (DIN 6885
    t2 column, matching the 'key_h' parameter).
    """
    if bore_diameter <= 0 or length <= 0:
        raise ValueError("Keyway needs a positive bore diameter and length")

    if width is None or hub_depth is None:
        key = standards.parallel_key(bore_diameter)
        width = key['width'] if width is None else width
        hub_depth = key['hub_depth'] if hub_depth is None else hub_depth

    direction = _unit(axis, Z_AXIS)
    start = _v(origin, FreeCAD.Vector(0, 0, 0)) - direction * EPS
    across, outward = _perpendicular(direction)

    # Box runs from the bore AXIS out past the crest, so it fuses cleanly
    # with the bore cylinder instead of merely touching it.
    outer = bore_diameter / 2.0 + hub_depth

    corner = start - across * (width / 2.0)
    p1 = corner
    p2 = corner + across * width
    p3 = p2 + outward * outer
    p4 = corner + outward * outer
    face = Part.Face(Part.makePolygon([p1, p2, p3, p4, p1]))
    return face.extrude(direction * (length + 2 * EPS))


def chamfer_tool(diameter, depth, angle=45.0, internal=False):
    """
    Cutting tool that chamfers a circular edge at z = 0, material at z > 0.
    Revolved about Z.

    A revolved profile, not Part's chamfer(): that works on edge REFERENCES,
    so any upstream change renumbers edges and the chamfer lands wrong or
    throws. A boolean solid is positional (per the CLAUDE.md revolve rule).

    depth    - axial extent of the chamfer
    angle    - between chamfer face and part axis; 45 gives equal extents
    internal - False chamfers an outside diameter, True opens a bore mouth
    """
    if diameter <= 0 or depth <= 0:
        raise ValueError("Chamfer needs a positive diameter and depth")
    if not 0 < angle < 90:
        raise ValueError("Chamfer angle must be between 0 and 90 degrees")

    radius = diameter / 2.0
    radial = depth * math.tan(math.radians(angle))

    if internal:
        if radial >= radius:
            raise ValueError(
                f"Chamfer of {radial:g} mm would consume the whole "
                f"{diameter:g} mm bore"
            )
        # Mouth widens as it comes out of the material.
        profile = [
            FreeCAD.Vector(radius + radial, 0, 0),
            FreeCAD.Vector(radius, 0, depth),
            FreeCAD.Vector(radius - EPS, 0, depth),
            FreeCAD.Vector(radius - EPS, 0, -EPS),
            FreeCAD.Vector(radius + radial, 0, -EPS),
        ]
    else:
        if radial >= radius:
            raise ValueError(
                f"Chamfer of {radial:g} mm would consume the whole "
                f"{diameter:g} mm diameter"
            )
        # Corner comes off: the tip narrows to radius - radial at z = 0.
        profile = [
            FreeCAD.Vector(radius - radial, 0, 0),
            FreeCAD.Vector(radius, 0, depth),
            FreeCAD.Vector(radius + EPS, 0, depth),
            FreeCAD.Vector(radius + EPS, 0, -EPS),
            FreeCAD.Vector(radius - radial, 0, -EPS),
        ]

    profile.append(profile[0])
    face = Part.Face(Part.makePolygon(profile))
    return face.revolve(FreeCAD.Vector(0, 0, 0), Z_AXIS, 360)


# --------------------------------------------------------------------------
# Involute gear flanks
# --------------------------------------------------------------------------

def involute_flank_points(base_radius, start_radius, end_radius, samples=16):
    """
    Points along one involute flank, from start_radius out to end_radius.

    Involute of a circle: x(t) = rb(cos t + t sin t), y(t) = rb(sin t - t cos t)
    for roll angle t. The curve exists only at or outside the base circle, so
    when the root falls inside (as at most tooth counts) the flank starts at
    the base circle and the gap below is closed by the root fillet.

    Sampled uniformly in RADIUS, not t, so spacing stays even along the flank
    instead of bunching near the base circle.
    """
    if base_radius <= 0:
        raise ValueError("Base radius must be positive")
    if end_radius <= base_radius:
        raise ValueError("Involute does not exist inside the base circle")

    start_radius = max(start_radius, base_radius)
    samples = max(int(samples), 3)

    points = []
    for i in range(samples):
        radius = start_radius + (end_radius - start_radius) * i / (samples - 1)
        t = math.sqrt(max((radius / base_radius) ** 2 - 1.0, 0.0))
        points.append(FreeCAD.Vector(
            base_radius * (math.cos(t) + t * math.sin(t)),
            base_radius * (math.sin(t) - t * math.cos(t)),
            0,
        ))
    return points


def involute_flank_edge(base_radius, start_radius, end_radius, samples=16):
    """The same flank as one B-spline edge, ready to go into a wire."""
    curve = Part.BSplineCurve()
    curve.interpolate(involute_flank_points(base_radius, start_radius,
                                            end_radius, samples))
    return curve.toShape()


# --------------------------------------------------------------------------
# Finishing
# --------------------------------------------------------------------------

def finish(shape, tolerance=1e-6):
    """
    The closing ritual every part ends with: sew faces, drop boolean seams,
    fix small gaps, and promote the result back to a SOLID.

    That last step is what older parts miss. sewShape() returns a Shell (a
    closed bag of faces with nothing declaring the inside material). OCC still
    reports a Volume, so it looks fine, but cutting/intersecting it yields an
    empty compound and STEP/CAM/FEA consumers reject it - far from the cause.

    Promotion is conditional: a shell that did not close is left alone rather
    than forced into an invalid solid, since a caller can see an open shell
    whereas a broken solid propagates.
    """
    # A COMPOUND is finished body by body. Sewing it whole would stitch
    # separate parts into one skin - on a bearing, welding rings to balls.
    if shape.ShapeType == 'Compound' and len(shape.Solids) > 1:
        return Part.makeCompound([finish(solid.copy(), tolerance)
                                  for solid in shape.Solids])

    shape.sewShape()
    shape = shape.removeSplitter()
    shape.fix(tolerance, tolerance, tolerance)

    if shape.ShapeType == 'Shell' and shape.isClosed():
        solid = Part.Solid(shape)
        if solid.isValid():
            return solid
    return shape
