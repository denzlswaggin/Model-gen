import FreeCAD
import Part
import math

import lib_common
from core_tools import EPS

# Metric thread database
METRIC_THREADS = {
    'M4': (4.0, 0.7, 7.0, 2.8),
    'M5': (5.0, 0.8, 8.0, 3.5),
    'M6': (6.0, 1.0, 10.0, 4.0),
    'M8': (8.0, 1.25, 13.0, 5.3),
    'M10': (10.0, 1.5, 16.0, 6.4)
}

# DIN 912 socket head cap screw dimensions (approximate standard values):
# thread_size -> (thread_diameter, head_diameter, head_height, hex_socket_across_flats)
SOCKET_HEAD_SCREWS = {
    'M4': (4.0, 7.0, 4.0, 3.0),
    'M5': (5.0, 8.5, 5.0, 4.0),
    'M6': (6.0, 10.0, 6.0, 5.0),
    'M8': (8.0, 13.0, 8.0, 6.0),
    'M10': (10.0, 16.0, 10.0, 8.0)
}

# Disc thickness of the flanged shaft's base. Not a standard dimension -
# the part predates the catalog and never exposed it as a parameter.
FLANGE_THICKNESS = 2.0

def create_precision_shoulder_screw(d, b, ds, l, dk, k, s, t, r1, g1, g2, chamf):
    """
    ISO 7379 precision shoulder screw.

    Built by revolving a 2D half-section, which is what gets the relief
    undercuts and the transition radii exactly right - they are turned
    features on the real screw, so a revolved profile is the honest way
    to model them.
    """
    # 1. The 2D profile (one half of the screw's section).
    # z=0 sits exactly on the underside of the head, where the shank starts.

    # Depth of the thread undercut. Approximated for visualisation:
    # 0.6 mm below the thread crest.
    thread_undercut_r = (d / 2.0) - 0.6

    profile = [
        FreeCAD.Vector(0, 0, k),                           # Centre of the head's top face
        FreeCAD.Vector(dk/2.0, 0, k),                      # Outer edge of the head, top
        FreeCAD.Vector(dk/2.0, 0, 0),                      # Outer edge of the head, bottom

        # Undercut and radius beneath the head (g1, r1)
        FreeCAD.Vector((ds/2.0) - g1, 0, 0),               # Undercut starts under the head
        FreeCAD.Vector((ds/2.0) - g1, 0, -r1),             # Undercut depth
        FreeCAD.Vector(ds/2.0, 0, -2.0 * r1),              # Back out to the shank (simplified radius)

        # The ground shoulder
        FreeCAD.Vector(ds/2.0, 0, -l + g2),                # Shank ends at the undercut before the thread

        # Thread undercut (g2)
        FreeCAD.Vector(thread_undercut_r, 0, -l + g2),     # Down into the thread undercut
        FreeCAD.Vector(thread_undercut_r, 0, -l),          # Bottom of the thread undercut

        # Threaded portion
        FreeCAD.Vector(d/2.0, 0, -l),                      # Thread major diameter starts
        FreeCAD.Vector(d/2.0, 0, -l - b + chamf),          # Thread ends just before the chamfer

        # End chamfer (30 degrees per the standard -> tan(30) = ~0.577)
        FreeCAD.Vector((d/2.0) - (chamf * 0.577), 0, -l - b),

        # Back to the axis, closing the polygon
        FreeCAD.Vector(0, 0, -l - b),                      # Very bottom, on the z axis
        FreeCAD.Vector(0, 0, k)                            # Back to the start
    ]

    # Revolve the profile into a solid.
    polygon = Part.makePolygon(profile)
    face = Part.Face(polygon)
    screw_body = face.revolve(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 0, 1), 360)

    # 2. Cut the hex socket into the head - same approach as the socket
    # head cap screw, applied to the revolved body.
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

    # Shank: the same trick as the flanged shaft - it reaches slightly
    # INTO the head rather than merely meeting it on one plane, so the
    # fuse has a clear, non-coplanar intersection to work with.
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
    DIN 912 socket head cap screw: cylindrical head with a hex socket
    (Allen key recess) machined into the top - a BLIND hole, unlike every
    other hole in this project so far. It must stop inside the material,
    not cut through, so the EPS trick is used differently here: only the
    top opening gets an EPS margin (for a clean cut at the surface); the
    bottom of the socket floats inside the head with no epsilon needed,
    since it isn't shared with any other face.
    """
    if thread_size not in SOCKET_HEAD_SCREWS:
        raise ValueError(f"Unknown thread size: {thread_size}")

    thread_dia, head_dia, head_height, socket_af = SOCKET_HEAD_SCREWS[thread_size]
    shaft_radius = thread_dia / 2.0
    head_radius = head_dia / 2.0

    # Socket depth: standard practice leaves a solid base under the
    # socket rather than machining all the way through the head.
    socket_depth = head_height * 0.75

    if socket_depth >= head_height:
        raise ValueError("Socket depth would cut through the head")

    # Head sits at z: [0, head_height]. Shaft hangs below it, overlapping
    # up into the head by EPS (same trick as create_flanged_shaft).
    head = Part.makeCylinder(head_radius, head_height)

    shaft = Part.makeCylinder(shaft_radius, screw_length + EPS)
    shaft.translate(FreeCAD.Vector(0, 0, -screw_length))

    # Not sewn here. Sewing mid-build turns the solid into a Shell, and
    # cutting a shell yields a shell, so the finished screw could never
    # be promoted back to a Solid. All sewing happens once, at the end,
    # in lib_common.finish.
    body = head.fuse(shaft)

    # Hex socket: a hexagonal prism cut down from the top of the head.
    # Extends EPS above the top face (clean open cut at the surface),
    # but its bottom face stops exactly at socket_depth - never reaching
    # z=0, so it never touches the shaft or exits the far side.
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
    A plain shaft standing on a 2 mm disc flange. Radii, not diameters -
    the catalog labels say so.

    Superseded for real work by lib_shafts.create_stepped_shaft, which
    does shoulders, fillets, keyways and circlip grooves. Kept because it
    is the simplest part in the catalog and a useful smoke test.
    """
    flange = Part.makeCylinder(flange_radius, FLANGE_THICKNESS)

    # Overlaps down into the flange by EPS so the fuse has volume to work
    # with instead of two exactly coincident faces.
    shaft = Part.makeCylinder(shaft_radius, shaft_height + EPS)
    shaft.translate(FreeCAD.Vector(0, 0, FLANGE_THICKNESS - EPS))

    return lib_common.finish(flange.fuse(shaft))


def create_washer(inner_diameter, outer_diameter, thickness):
    """
    Spacer / washer, to DIN 125 proportions.

    Both diameters are halved because makeCylinder takes a radius. They
    were not, so every washer came out at exactly twice its stated size -
    the M8 defaults of 8.4 / 16.0, which are the DIN 125 dimensions,
    built a 16.8 / 32.0 ring. Nothing caught it: the shape was valid, and
    the catalog labels said "diameter" while the geometry read them as
    radii. It only showed up once the drawings started dimensioning what
    was actually there rather than what the parameters claimed.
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

    # Cut the inner corner out. Overruns in width (both ends) and in the
    # +x/+z directions so only the two legs survive, with no skin left
    # behind at the open faces.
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