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