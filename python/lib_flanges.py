import FreeCAD
import Part
import math
from core_tools import EPS


def create_circular_flange(outer_diameter, bore_diameter, thickness,
                            bolt_circle_diameter, bolt_hole_diameter, num_bolts):
    """
    Circular flange: solid disc with a central bore (for a shaft) and a
    circular pattern of bolt holes around it.

    outer_diameter        - overall diameter of the flange disc
    bore_diameter         - diameter of the central hole (shaft passes through)
    thickness             - flange thickness
    bolt_circle_diameter  - diameter of the circle on which bolt holes are centered (PCD)
    bolt_hole_diameter    - diameter of each individual bolt hole
    num_bolts             - how many bolt holes, evenly spaced around the bolt circle
    """
    outer_radius = outer_diameter / 2.0
    bore_radius = bore_diameter / 2.0
    bolt_circle_radius = bolt_circle_diameter / 2.0
    bolt_hole_radius = bolt_hole_diameter / 2.0
    num_bolts = int(num_bolts)

    if num_bolts < 1:
        raise ValueError("num_bolts must be at least 1")
    if bolt_circle_radius + bolt_hole_radius > outer_radius:
        raise ValueError("Bolt holes would extend past the outer edge of the flange")
    if bore_radius + bolt_hole_radius > bolt_circle_radius:
        raise ValueError("Bolt circle is too small - holes would overlap the central bore")

    # Base disc
    result = Part.makeCylinder(outer_radius, thickness)

    # Central bore - cut clean through with EPS overlap on both ends
    bore = Part.makeCylinder(bore_radius, thickness + 2 * EPS)
    bore.translate(FreeCAD.Vector(0, 0, -EPS))
    result = result.cut(bore)

    # Bolt hole pattern - evenly spaced around the bolt circle
    for i in range(num_bolts):
        angle = 2 * math.pi * i / num_bolts
        x = bolt_circle_radius * math.cos(angle)
        y = bolt_circle_radius * math.sin(angle)

        hole = Part.makeCylinder(bolt_hole_radius, thickness + 2 * EPS)
        hole.translate(FreeCAD.Vector(x, y, -EPS))
        result = result.cut(hole)

    result.sewShape()
    result = result.removeSplitter()

    result.fix(1e-6, 1e-6, 1e-6)
    return result


def create_pillow_block(bore_diameter, boss_diameter, center_height,
                        housing_width, base_length, base_thickness,
                        pillar_width, bolt_hole_diameter, bolt_spacing,
                        bolt_slot_length):
    """
    Pillow block (plummer block) bearing housing - the standard way to carry a
    rotating shaft off a flat surface. The bore is the BEARING SEAT, so it is
    the bearing's outer diameter, not the shaft diameter (a 6205 bearing on a
    25 mm shaft needs a 52 mm seat).

    Axes: X runs along the base, Y is the bore/shaft axis, Z is height.

    bore_diameter       - bearing seat bore (bearing OD)
    boss_diameter       - outer diameter of the cylindrical body around the seat
    center_height       - height of the shaft axis above the mounting surface
    housing_width       - width across the housing along the shaft axis
    base_length         - length of the mounting foot
    base_thickness      - thickness of the mounting foot
    pillar_width        - width of the vertical web joining foot to body
    bolt_hole_diameter  - width of the mounting holes
    bolt_spacing        - centre distance between the two mounting holes
    bolt_slot_length    - overall slot length; equal to bolt_hole_diameter
                          gives a plain round hole, longer gives the slotted
                          foot used to take up belt tension

    The foot is slotted rather than drilled because a pillow block usually has
    to be shifted a few millimetres during alignment.
    """
    bore_radius = bore_diameter / 2.0
    boss_radius = boss_diameter / 2.0
    hole_radius = bolt_hole_diameter / 2.0

    # Engineering checks - fail loudly rather than emit nonsense geometry
    if boss_diameter <= bore_diameter:
        raise ValueError("Boss diameter must be larger than the bore - there would be no wall around the bearing")
    if center_height - bore_radius <= base_thickness:
        raise ValueError("Bore would break through into the mounting foot - raise the centre height")
    if pillar_width > base_length:
        raise ValueError("Pillar is wider than the base")
    if bolt_slot_length < bolt_hole_diameter:
        raise ValueError("Slot length cannot be shorter than the hole diameter")
    if bolt_hole_diameter >= housing_width:
        raise ValueError("Mounting holes are wider than the foot")
    if (bolt_spacing + bolt_slot_length) / 2.0 >= base_length / 2.0:
        raise ValueError("Mounting slots would run off the end of the base")
    if (bolt_spacing - bolt_slot_length) / 2.0 <= pillar_width / 2.0:
        raise ValueError("Mounting slots would cut into the pillar - increase the bolt spacing")

    # 1. Mounting foot, centred on the origin in X and Y
    base = Part.makeBox(base_length, housing_width, base_thickness,
                        FreeCAD.Vector(-base_length / 2.0, -housing_width / 2.0, 0))

    # 2. Vertical web. It runs from the mounting face right up to the shaft
    #    axis, so it overlaps both the foot and the boss instead of merely
    #    touching them - the same non-coplanar trick used elsewhere.
    pillar = Part.makeBox(pillar_width, housing_width, center_height,
                          FreeCAD.Vector(-pillar_width / 2.0, -housing_width / 2.0, 0))

    # 3. Cylindrical body around the bearing seat, axis along Y
    boss = Part.makeCylinder(boss_radius, housing_width,
                             FreeCAD.Vector(0, -housing_width / 2.0, center_height),
                             FreeCAD.Vector(0, 1, 0))

    result = base.fuse(pillar)
    result = result.fuse(boss)

    # 4. Bearing seat, cut clean through with EPS overhang at both ends
    bore = Part.makeCylinder(bore_radius, housing_width + 2 * EPS,
                             FreeCAD.Vector(0, -housing_width / 2.0 - EPS, center_height),
                             FreeCAD.Vector(0, 1, 0))
    result = result.cut(bore)

    # 5. Slotted mounting holes: an obround built from two end cylinders and a
    #    connecting box. When the slot length equals the hole diameter the two
    #    cylinders coincide and the box is skipped, leaving a round hole.
    slot_travel = bolt_slot_length - bolt_hole_diameter
    cut_height = base_thickness + 2 * EPS

    for side in (-1.0, 1.0):
        centre_x = side * bolt_spacing / 2.0
        near_x = centre_x - slot_travel / 2.0
        far_x = centre_x + slot_travel / 2.0

        tool = Part.makeCylinder(hole_radius, cut_height,
                                 FreeCAD.Vector(near_x, 0, -EPS),
                                 FreeCAD.Vector(0, 0, 1))

        if slot_travel > 1e-9:
            far_end = Part.makeCylinder(hole_radius, cut_height,
                                        FreeCAD.Vector(far_x, 0, -EPS),
                                        FreeCAD.Vector(0, 0, 1))
            middle = Part.makeBox(slot_travel, bolt_hole_diameter, cut_height,
                                  FreeCAD.Vector(near_x, -hole_radius, -EPS))
            tool = tool.fuse(far_end)
            tool = tool.fuse(middle)

        result = result.cut(tool)

    result.sewShape()
    result = result.removeSplitter()

    result.fix(1e-6, 1e-6, 1e-6)
    return result