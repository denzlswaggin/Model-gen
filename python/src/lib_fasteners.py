import FreeCAD
import Part
import math

import lib_common
import standards
from core_tools import EPS

# Both tables live in standards.py (the FreeCAD-free module LabVIEW and the
# drawing schemes read from), not duplicated here. Verified identical.
METRIC_THREADS = standards.METRIC_THREADS
SOCKET_HEAD_SCREWS = standards.SOCKET_HEAD_SCREWS

# Flanged shaft's base thickness. Not standard - the part predates the
# catalog and never exposed it as a parameter.
FLANGE_THICKNESS = 2.0

def create_precision_shoulder_screw(d, b, ds, l, dk, k, s, t, r1, g1, g2, chamf):
    """
    ISO 7379 precision shoulder screw.

    Revolved from a 2D half-section: the relief undercuts and transition
    radii are turned features, so a revolved profile models them honestly.
    """
    # 2D profile (one half-section). z=0 sits on the underside of the head.

    # Thread undercut depth, approximated for visualisation: 0.6 mm below crest.
    thread_undercut_r = (d / 2.0) - 0.6

    profile = [
        FreeCAD.Vector(0, 0, k),
        FreeCAD.Vector(dk/2.0, 0, k),
        FreeCAD.Vector(dk/2.0, 0, 0),

        # Undercut and radius beneath the head (g1, r1)
        FreeCAD.Vector((ds/2.0) - g1, 0, 0),
        FreeCAD.Vector((ds/2.0) - g1, 0, -r1),
        FreeCAD.Vector(ds/2.0, 0, -2.0 * r1),              # simplified radius back to the shank

        # The ground shoulder
        FreeCAD.Vector(ds/2.0, 0, -l + g2),

        # Thread undercut (g2)
        FreeCAD.Vector(thread_undercut_r, 0, -l + g2),
        FreeCAD.Vector(thread_undercut_r, 0, -l),

        # Threaded portion
        FreeCAD.Vector(d/2.0, 0, -l),
        FreeCAD.Vector(d/2.0, 0, -l - b + chamf),

        # End chamfer (30 degrees per the standard -> tan(30) = ~0.577)
        FreeCAD.Vector((d/2.0) - (chamf * 0.577), 0, -l - b),

        # Back to the axis, closing the polygon
        FreeCAD.Vector(0, 0, -l - b),
        FreeCAD.Vector(0, 0, k)
    ]

    polygon = Part.makePolygon(profile)
    face = Part.Face(polygon)
    screw_body = face.revolve(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 0, 1), 360)

    # Cut the hex socket into the head, same approach as the cap screw.
    circumscribed_radius = (s / 2.0) / math.cos(math.pi / 6)
    hex_points = []
    for i in range(7):
        angle = i * (math.pi / 3)
        x = circumscribed_radius * math.cos(angle)
        y = circumscribed_radius * math.sin(angle)
        hex_points.append(FreeCAD.Vector(x, y, 0))

    hex_face = Part.Face(Part.makePolygon(hex_points))
    # EPS on the tool height, for a clean cut at the head's top face.
    socket_tool = hex_face.extrude(FreeCAD.Vector(0, 0, t + EPS))
    socket_tool.translate(FreeCAD.Vector(0, 0, k - t))

    result = screw_body.cut(socket_tool)
    return lib_common.finish(result)

def create_hex_bolt(thread_size, bolt_length):
    if thread_size not in METRIC_THREADS:
        raise ValueError(f"Unknown thread size: {thread_size}")

    thread_dia, pitch, width_across_flats, head_height = METRIC_THREADS[thread_size]
    shaft_radius = thread_dia / 2.0

    # Shank reaches INTO the head (not just meeting it on one plane) so the
    # fuse has a non-coplanar intersection. Same trick as the flanged shaft.
    shaft = Part.makeCylinder(shaft_radius, bolt_length + EPS)

    circumscribed_radius = (width_across_flats / 2.0) / math.cos(math.pi / 6)
    hex_points = []
    for i in range(7):
        angle = i * (math.pi / 3)
        x = circumscribed_radius * math.cos(angle)
        y = circumscribed_radius * math.sin(angle)
        hex_points.append(FreeCAD.Vector(x, y, 0))
    boundary = Part.makePolygon(hex_points)
    face = Part.Face(boundary)
    head = face.extrude(FreeCAD.Vector(0, 0, head_height))

    # Overlap downward by EPS so shank and head intersect, not just touch.
    shaft.translate(FreeCAD.Vector(0, 0, head_height - EPS))

    bolt = head.fuse(shaft)
    return lib_common.finish(bolt)


def create_socket_head_screw(thread_size, screw_length):
    """
    DIN 912 socket head cap screw: cylindrical head with a hex socket.

    The socket is a BLIND hole - it must stop inside the material. So EPS
    is applied only to the top opening (clean cut at the surface); the
    socket bottom floats inside the head, sharing no face, so needs none.
    """
    if thread_size not in SOCKET_HEAD_SCREWS:
        raise ValueError(f"Unknown thread size: {thread_size}")

    thread_dia, head_dia, head_height, socket_af = SOCKET_HEAD_SCREWS[thread_size]
    shaft_radius = thread_dia / 2.0
    head_radius = head_dia / 2.0

    # Standard practice leaves a solid base under the socket, not machined through.
    socket_depth = head_height * 0.75

    if socket_depth >= head_height:
        raise ValueError("Socket depth would cut through the head")

    # Head sits at z: [0, head_height]. Shaft hangs below it, overlapping
    # up into the head by EPS (same trick as create_flanged_shaft).
    head = Part.makeCylinder(head_radius, head_height)

    shaft = Part.makeCylinder(shaft_radius, screw_length + EPS)
    shaft.translate(FreeCAD.Vector(0, 0, -screw_length))

    # Don't sew mid-build: sewing turns the solid into a Shell, and cutting a
    # shell yields a shell. Sew once at the end, in lib_common.finish.
    body = head.fuse(shaft)

    # Hex socket: prism cut from the top. EPS above the top face (clean open
    # cut), but its bottom stops at socket_depth - never reaching z=0, so it
    # never touches the shaft or exits the far side.
    circumscribed_radius = (socket_af / 2.0) / math.cos(math.pi / 6)
    hex_points = []
    for i in range(7):
        angle = i * (math.pi / 3)
        x = circumscribed_radius * math.cos(angle)
        y = circumscribed_radius * math.sin(angle)
        hex_points.append(FreeCAD.Vector(x, y, 0))
    boundary = Part.makePolygon(hex_points)
    face = Part.Face(boundary)

    socket_tool = face.extrude(FreeCAD.Vector(0, 0, socket_depth + EPS))
    socket_tool.translate(FreeCAD.Vector(0, 0, head_height - socket_depth))

    result = body.cut(socket_tool)
    return lib_common.finish(result)


def create_flanged_shaft(flange_radius, shaft_radius, shaft_height):
    """
    A plain shaft on a 2 mm disc flange. Radii, not diameters.

    Superseded by lib_shafts.create_stepped_shaft; kept as the simplest
    part in the catalog and a useful smoke test.
    """
    flange = Part.makeCylinder(flange_radius, FLANGE_THICKNESS)

    # Overlaps into the flange by EPS so the fuse has volume to work with
    # instead of two exactly coincident faces.
    shaft = Part.makeCylinder(shaft_radius, shaft_height + EPS)
    shaft.translate(FreeCAD.Vector(0, 0, FLANGE_THICKNESS - EPS))

    return lib_common.finish(flange.fuse(shaft))


def create_washer(inner_diameter, outer_diameter, thickness):
    """
    Spacer / washer, to DIN 125 proportions.

    Both diameters are halved because makeCylinder takes a radius. Once they
    weren't, and every washer came out twice its stated size - a valid shape,
    so nothing caught it until the drawings dimensioned the geometry.
    """
    disc = Part.makeCylinder(outer_diameter / 2.0, thickness)

    bore = Part.makeCylinder(inner_diameter / 2.0, thickness + 2 * EPS)
    bore.translate(FreeCAD.Vector(0, 0, -EPS))

    return lib_common.finish(disc.cut(bore))


def create_l_bracket(length, width, height, thickness):
    """
    An L-section bracket: a solid block with the inner corner removed,
    leaving one horizontal and one vertical leg of `thickness`.
    """
    block = Part.makeBox(length, width, height)

    # Cut the inner corner out. Overruns in width (both ends) and +x/+z so
    # only the two legs survive, with no skin left at the open faces.
    corner = Part.makeBox((length - thickness) + EPS,
                          width + 2 * EPS,
                          (height - thickness) + EPS)
    corner.translate(FreeCAD.Vector(thickness, -EPS, thickness))

    return lib_common.finish(block.cut(corner))


def create_box_housing(outer_length, outer_width, total_height, wall_thickness):
    """
    An open-topped rectangular housing: walls of `wall_thickness` all
    round, a floor of the same, and no lid.
    """
    outer = Part.makeBox(outer_length, outer_width, total_height)

    # The cavity runs EPS past the top face so the housing is open, and
    # stops at the floor thickness on every other side.
    cavity = Part.makeBox(outer_length - 2 * wall_thickness,
                          outer_width - 2 * wall_thickness,
                          total_height - wall_thickness + EPS)
    cavity.translate(FreeCAD.Vector(wall_thickness, wall_thickness, wall_thickness))

    return lib_common.finish(outer.cut(cavity))