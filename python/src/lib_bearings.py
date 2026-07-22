"""
Rolling bearings.

The first MULTI-BODY part in this catalog. A bearing is not one solid
and must not be modelled as one: the rings turn relative to each other,
so fusing them would be a picture of a seized bearing. It comes back as
a compound of separate solids - inner ring, outer ring, then one per
ball - which STEP carries as separate MANIFOLD_SOLID_BREP entities and
which the drawing code sections body by body.

That last point is why the multi-body shape matters on paper as well as
in the model: drafting convention hatches adjacent components in
OPPOSITE directions, and leaves rolling elements unhatched entirely,
the same way it leaves shafts and bolts. None of that is expressible if
the bearing is one lump.
"""

import math

import FreeCAD
import Part

import lib_common
import standards
from core_tools import EPS

# How deep the raceway groove is cut into each ring, as a fraction of the
# ball diameter. A real groove takes about a third of the ball, which is
# what gives a deep groove bearing its axial capacity - too shallow and
# it becomes a radial-only bearing, too deep and the ring cannot be
# assembled.
GROOVE_DEPTH_RATIO = 0.30

# The groove is cut very slightly larger than the ball so the two are not
# coincident surfaces. Real bearings do this too, as osculation.
GROOVE_CLEARANCE = 1.03


def create_ball_bearing(designation='6205', shields='open', clearance=0.0):
    """
    Deep groove ball bearing to DIN 625-1.

    designation - '6205', '6304', and so on; see standards.BALL_BEARINGS
    shields     - 'open', 'zz' (metal shields) or '2rs' (rubber seals).
                  A closed bearing gets a disc bridging the two rings.
    clearance   - extra radial gap around each ball, for a running fit in
                  a printed or demonstration model. 0 for the real
                  geometry.

    Returned as a COMPOUND, deliberately - see the module docstring.
    """
    bearing = standards.ball_bearing(designation)
    bore = bearing['bore']
    outside = bearing['outside']
    width = bearing['width']
    ball_diameter = bearing['ball_diameter']
    count = bearing['ball_count']

    pitch_radius = bearing['pitch_diameter'] / 2.0
    ball_radius = ball_diameter / 2.0
    centre_height = width / 2.0

    if clearance < 0:
        raise ValueError("Clearance cannot be negative")

    # The raceway: a torus swept round the ball circle, cut from both
    # rings so each carries half of it.
    groove = Part.makeTorus(pitch_radius,
                            ball_radius * GROOVE_CLEARANCE + clearance)
    groove.translate(FreeCAD.Vector(0, 0, centre_height))

    land = GROOVE_DEPTH_RATIO * ball_diameter

    inner = Part.makeCylinder(pitch_radius - land, width)
    inner = inner.cut(Part.makeCylinder(bore / 2.0, width + 2 * EPS,
                                        FreeCAD.Vector(0, 0, -EPS)))
    inner = inner.cut(groove)

    outer = Part.makeCylinder(outside / 2.0, width)
    outer = outer.cut(Part.makeCylinder(pitch_radius + land, width + 2 * EPS,
                                        FreeCAD.Vector(0, 0, -EPS)))
    outer = outer.cut(groove)

    bodies = [lib_common.finish(inner), lib_common.finish(outer)]

    for index in range(count):
        angle = 2.0 * math.pi * index / count
        bodies.append(Part.makeSphere(ball_radius, FreeCAD.Vector(
            pitch_radius * math.cos(angle),
            pitch_radius * math.sin(angle),
            centre_height)))

    if shields.lower() in ('zz', '2rs'):
        # A thin disc bridging the rings at each face. Kept clear of both
        # lands by a whisker so it stays a separate body rather than
        # fusing itself to a ring.
        thickness = max(0.5, width * 0.06)
        for face_z in (0.0, width - thickness):
            disc = Part.makeCylinder(pitch_radius + land - 0.15, thickness,
                                     FreeCAD.Vector(0, 0, face_z))
            disc = disc.cut(Part.makeCylinder(
                pitch_radius - land + 0.15, thickness + 2 * EPS,
                FreeCAD.Vector(0, 0, face_z - EPS)))
            bodies.append(disc)

    return Part.makeCompound(bodies)
