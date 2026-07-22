"""
Shafts.

Supersedes create_flanged_shaft in lib_fasteners, which is a cylinder
sitting on a disc. A shaft that is actually used in a machine is defined by the
features this one has and that one does not: the steps that locate the
parts riding on it, the fillets in the shoulder corners that stop it
snapping there, the keyway that transmits the torque, the retaining ring
groove that holds a bearing on, and the centre holes it was turned
between.

The body is built as ONE revolved profile rather than a stack of fused
cylinders. python/CLAUDE.md already prefers this, and here it earns it
twice over: the shoulder fillets and end chamfers are just arcs and lines
in the profile, so they cost nothing and cannot land on the wrong edge
the way a face-referenced fillet operation can.

Axis convention: the shaft lies along +Z with its first step starting at
z = 0, matching every other part in this project.
"""

import math

import FreeCAD
import Part

import lib_common
import standards
from core_tools import EPS


# --------------------------------------------------------------------------
# Profile construction
# --------------------------------------------------------------------------

class _Profile:
    """
    Accumulates the half-section of a turned part in the XZ plane.

    Points are (radius, height). Revolving this about Z gives the body,
    which is why every radius must be >= 0 and the wire has to return to
    the axis at both ends to close.
    """

    def __init__(self):
        self.edges = []
        self.current = None

    def start(self, radius, height):
        self.current = FreeCAD.Vector(radius, 0, height)

    def line_to(self, radius, height):
        target = FreeCAD.Vector(radius, 0, height)
        if (target - self.current).Length > 1e-9:
            self.edges.append(Part.LineSegment(self.current, target).toShape())
            self.current = target

    def arc_to(self, radius, height, centre_radius, centre_height):
        """
        Circular arc from the current point, about the given centre.

        The midpoint is placed by bisecting the two radial directions
        rather than by angle, which keeps it correct regardless of which
        way round the corner turns.
        """
        target = FreeCAD.Vector(radius, 0, height)
        centre = FreeCAD.Vector(centre_radius, 0, centre_height)

        first = self.current - centre
        second = target - centre
        bisector = first + second
        if bisector.Length < 1e-9:
            # Half turn: the bisector degenerates, so step off the chord.
            bisector = FreeCAD.Vector(-first.z, 0, first.x)
        middle = centre + bisector.normalize() * first.Length

        self.edges.append(Part.Arc(self.current, middle, target).toShape())
        self.current = target

    def revolve(self):
        wire = Part.Wire(Part.__sortEdges__(self.edges))
        if not wire.isClosed():
            raise ValueError("Shaft profile did not close")
        return Part.Face(wire).revolve(
            FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 0, 1), 360)


def _shaft_body(steps, transition_style, transition_size, end_chamfer):
    """
    Revolved body of the shaft.

    'steps' is [(diameter, length), ...] from z = 0 upward.

    Every change of diameter gets a relief, because a square internal
    corner on a rotating shaft is where it fails: the stress
    concentration at a sharp shoulder is what breaks shafts in practice,
    not the nominal torque. A fillet is the real answer; a chamfer is
    offered because some shoulders have to seat a bearing inner race
    squarely and a fillet would hold it off the shoulder.
    """
    radii = [diameter / 2.0 for diameter, _ in steps]
    lengths = [length for _, length in steps]
    total = sum(lengths)

    profile = _Profile()
    profile.start(0.0, 0.0)

    # Bottom face out to the first step, then the end chamfer.
    profile.line_to(radii[0] - end_chamfer, 0.0)
    profile.line_to(radii[0], end_chamfer)

    height = 0.0
    for index in range(len(steps) - 1):
        height += lengths[index]
        here, following = radii[index], radii[index + 1]
        relief = min(transition_size, abs(following - here))

        if abs(following - here) < 1e-9:
            continue

        if following < here:
            # Stepping DOWN. The corner sits at (following, height) with
            # material below and outside it.
            profile.line_to(here, height)
            profile.line_to(following + relief, height)
            if transition_style == 'fillet':
                profile.arc_to(following, height + relief,
                               following + relief, height + relief)
            else:
                profile.line_to(following, height + relief)
        else:
            # Stepping UP: the same corner mirrored, on the underside of
            # the larger step.
            profile.line_to(here, height - relief)
            if transition_style == 'fillet':
                profile.arc_to(here + relief, height,
                               here + relief, height - relief)
            else:
                profile.line_to(here + relief, height)
            profile.line_to(following, height)

    # Last step up to the top face, chamfered, then back to the axis.
    profile.line_to(radii[-1], total - end_chamfer)
    profile.line_to(radii[-1] - end_chamfer, total)
    profile.line_to(0.0, total)
    profile.line_to(0.0, 0.0)

    return profile.revolve()


# --------------------------------------------------------------------------
# Features
# --------------------------------------------------------------------------

def _keyway_tool(shaft_diameter, width, depth, length, centre_height):
    """
    Round-ended keyway milled into the shaft SURFACE.

    Note this is not lib_common.keyway_tool, which cuts the mating slot in
    a hub. The depths differ and are easy to confuse: DIN 6885 gives t1
    into the shaft and t2 into the bore, and they are not the same number
    - a 25 mm shaft takes 4.0 into the shaft and 3.3 into the hub.

    Round ended because that is the shape a slot drill leaves, which is
    how a keyway in the middle of a shaft is actually cut. It falls out
    of obround_slot_tool for free.
    """
    radius = shaft_diameter / 2.0
    return lib_common.obround_slot_tool(
        length, width, depth,
        centre=FreeCAD.Vector(radius, 0, centre_height),
        axis=FreeCAD.Vector(-1, 0, 0),      # cut inward from the surface
        along=FreeCAD.Vector(0, 0, 1),      # slot runs along the shaft
        through=False,                      # blind: the floor is at t1
    )


def _retaining_groove_tool(shaft_diameter, groove_diameter, groove_width,
                           centre_height):
    """DIN 471 groove: an annulus swept right round the shaft."""
    outer = Part.makeCylinder(
        shaft_diameter / 2.0 + EPS, groove_width,
        FreeCAD.Vector(0, 0, centre_height - groove_width / 2.0))
    inner = Part.makeCylinder(
        groove_diameter / 2.0, groove_width + 2 * EPS,
        FreeCAD.Vector(0, 0, centre_height - groove_width / 2.0 - EPS))
    return outer.cut(inner)


def _centre_hole_tool(pilot_diameter, height, upward):
    """
    DIN 332 centre hole - the 60 degree cone a shaft is turned between.

    Present on essentially every turned shaft, because it is how the part
    was held while it was made and how it is re-held if it ever needs
    regrinding. Modelled as the 60 degree countersink plus its pilot
    drill.
    """
    direction = FreeCAD.Vector(0, 0, 1 if upward else -1)
    countersink_radius = 1.06 * pilot_diameter
    # 60 degrees included means a half angle of 30 from the axis.
    countersink_depth = countersink_radius / math.tan(math.radians(30))
    pilot_depth = countersink_depth + pilot_diameter

    mouth = FreeCAD.Vector(0, 0, height) - direction * EPS
    cone = Part.makeCone(countersink_radius + EPS * 0.577, 0.0,
                         countersink_depth + EPS, mouth, direction)
    pilot = Part.makeCylinder(pilot_diameter / 2.0, pilot_depth + EPS,
                              mouth, direction)
    return cone.fuse(pilot)


# --------------------------------------------------------------------------

def create_stepped_shaft(steps, transition_style='fillet', transition_size=1.0,
                         end_chamfer=1.0, keyway=None, retaining_groove=None,
                         centre_holes=True):
    """
    Stepped transmission shaft.

    steps            - [(diameter, length), ...] from z = 0 upward
    transition_style - 'fillet' or 'chamfer' at each change of diameter
    transition_size  - fillet radius or chamfer size
    end_chamfer      - chamfer on both end faces
    keyway           - None, or dict(step, length, width, depth) with
                       'step' a 1-based index into steps
    retaining_groove - None, or dict(step, groove_diameter, groove_width)
    centre_holes     - DIN 332 centres in both ends

    keyway and retaining_groove normally arrive already filled in from
    the standards tables via standards.derive_stepped_shaft; the raw
    dimensions stay available so the function can be driven directly.
    """
    if not steps:
        raise ValueError("A shaft needs at least one step")
    for index, (diameter, length) in enumerate(steps, start=1):
        if diameter <= 0:
            raise ValueError(f"Step {index}: diameter must be positive")
        if length <= 0:
            raise ValueError(f"Step {index}: length must be positive")

    smallest = min(diameter for diameter, _ in steps)
    if end_chamfer * 2 >= smallest:
        raise ValueError(
            f"An end chamfer of {end_chamfer:g} mm consumes the {smallest:g} mm step"
        )
    for index, (_, length) in enumerate(steps, start=1):
        if transition_size * 2 >= length:
            raise ValueError(
                f"Step {index} is {length:g} mm long, too short for a "
                f"{transition_size:g} mm transition at each end"
            )
    if transition_style not in ('fillet', 'chamfer'):
        raise ValueError("transition_style must be 'fillet' or 'chamfer'")

    shaft = _shaft_body(steps, transition_style, transition_size, end_chamfer)

    # Where each step starts and ends, for placing features inside one.
    starts, height = [], 0.0
    for _, length in steps:
        starts.append(height)
        height += length
    total = height

    if keyway:
        index = int(keyway['step']) - 1
        if not 0 <= index < len(steps):
            raise ValueError(f"Keyway names step {index + 1}, which does not exist")
        diameter, length = steps[index]
        cut_length = keyway['length']
        # Kept clear of both shoulders so the slot drill does not run
        # into the fillet radius at either end of the step.
        usable = length - 2.0 * transition_size
        if cut_length > usable:
            raise ValueError(
                f"A {cut_length:g} mm keyway does not fit step {index + 1}: "
                f"{length:g} mm long, {usable:g} mm of it clear of the shoulders"
            )
        shaft = shaft.cut(_keyway_tool(
            diameter, keyway['width'], keyway['depth'], cut_length,
            starts[index] + length / 2.0))

    if retaining_groove:
        index = int(retaining_groove['step']) - 1
        if not 0 <= index < len(steps):
            raise ValueError(
                f"Retaining groove names step {index + 1}, which does not exist")
        diameter, length = steps[index]
        width = retaining_groove['groove_width']
        # Sat near the top of its step, which is where a ring goes to
        # retain a bearing seated down against the shoulder below it.
        centre = starts[index] + length - 2.0 * width
        if centre - width / 2.0 <= starts[index] + transition_size:
            raise ValueError(
                f"Step {index + 1} is too short to fit a retaining groove")
        shaft = shaft.cut(_retaining_groove_tool(
            diameter, retaining_groove['groove_diameter'], width, centre))

    if centre_holes:
        pilot = min(max(smallest / 10.0, 1.0), 6.3)
        shaft = shaft.cut(_centre_hole_tool(pilot, 0.0, upward=True))
        shaft = shaft.cut(_centre_hole_tool(pilot, total, upward=False))

    return lib_common.finish(shaft)
