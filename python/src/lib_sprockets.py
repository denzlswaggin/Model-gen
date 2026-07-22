"""
Roller chain sprockets, ISO 606 / ANSI B29.1.

The tooth space is three arcs, not one, and the whole part stands or
falls on them meeting tangentially - see standards.sprocket_geometry for
what each one is for. All the arithmetic lives there, FreeCAD-free, so
the tangency can be checked as numbers rather than by squinting at a
solid. This module only draws what that returns.

Built the same way as the gear and the timing pulley: the complete
outline as one closed wire, one face, one extrude. A 120 tooth sprocket
costs the same as a 12 tooth one.
"""

import math

import FreeCAD
import Part

import lib_common
import standards
from core_tools import EPS


def _arc(start, end, centre, radius):
    """
    Arc from start to end about centre.

    Built through a midpoint found by bisecting the two radial
    directions, rather than by angle, so it stays correct whichever way
    round the corner turns and however the two points are ordered.
    """
    first = start - centre
    second = end - centre
    bisector = first + second
    if bisector.Length < 1e-9:
        bisector = FreeCAD.Vector(-first.y, first.x, 0)
    middle = centre + bisector.normalize() * radius
    return Part.Arc(start, middle, end).toShape()


def _point(pair):
    return FreeCAD.Vector(pair[0], pair[1], 0)


def _half_tooth_edges(geometry):
    """
    Half of one tooth space, from the bottom of the roller seat out to
    the tooth tip on the centreline.

    The other half is this mirrored, and the whole sprocket is that
    rotated round. Building an eighth of the geometry and reflecting it
    twice means there is only one set of arcs that can be wrong.
    """
    seat_centre = FreeCAD.Vector(geometry['pitch_radius'], 0, 0)
    handover = _point(geometry['handover'])
    tip = _point(geometry['tip'])
    outside = geometry['outside_radius']
    half_angle = geometry['half_tooth_angle']

    seat_bottom = FreeCAD.Vector(geometry['root_radius'], 0, 0)
    tooth_centre = FreeCAD.Vector(outside * math.cos(half_angle),
                                  outside * math.sin(half_angle), 0)

    return [
        # 1. Seating curve - the pocket the roller beds into.
        _arc(seat_bottom, handover, seat_centre, geometry['seating_radius']),
        # 2. Working curve - the flank the roller rides as it comes off.
        _arc(handover, tip, _point(geometry['working_centre']),
             geometry['working_radius']),
        # 3. Topping curve - the tip, on the outside diameter.
        _arc(tip, tooth_centre, FreeCAD.Vector(0, 0, 0), outside),
    ]


def _sprocket_outline_wire(geometry):
    """Complete tooth profile of the sprocket as one closed wire."""
    half_angle = geometry['half_tooth_angle']
    teeth = geometry['teeth']

    half = _half_tooth_edges(geometry)

    # Reflect about the tooth centreline to get the other flank. The
    # mirror plane contains the Z axis and the tooth centreline, so its
    # normal is that direction turned a quarter turn.
    normal = FreeCAD.Vector(-math.sin(half_angle), math.cos(half_angle), 0)
    one_pitch = half + [edge.mirror(FreeCAD.Vector(0, 0, 0), normal)
                        for edge in half]

    edges = []
    for tooth in range(teeth):
        angle = math.degrees(tooth * 2.0 * half_angle)
        for edge in one_pitch:
            copy = edge.copy()
            copy.rotate(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 0, 1), angle)
            edges.append(copy)

    wire = Part.Wire(Part.__sortEdges__(edges))
    if not wire.isClosed():
        raise ValueError(
            "Sprocket outline did not close - a tooth arc is degenerate")
    return wire


def create_sprocket(chain, teeth, strands=1, bore_diameter=10.0,
                    hub_diameter=0.0, hub_length=0.0,
                    keyway_width=0.0, keyway_depth=0.0):
    """
    Roller chain sprocket to ISO 606 / ANSI B29.1.

    chain          - '06B', '08B', '10B', '12B', '16B', '20B', '05B',
                     or ANSI '35', '40', '50', '60'
    teeth          - tooth count, 7 upward
    strands        - 1 for simplex, 2 for duplex. A duplex sprocket is
                     two tooth plates a transverse pitch apart, joined by
                     a web sunk below the roller seats so the chain's
                     link plates clear it.
    keyway_*       - normally DIN 6885 via the derive hook

    The tooth tip deliberately stops short of the top of the roller: the
    outside diameter is p(0.6 + cot(pi/z)), which leaves the roller
    standing proud so the chain can roll off the sprocket.
    """
    geometry = standards.sprocket_geometry(chain, int(teeth))
    strands = int(strands)

    if strands not in (1, 2):
        raise ValueError("strands must be 1 (simplex) or 2 (duplex)")
    if bore_diameter <= 0:
        raise ValueError("Bore diameter must be positive")
    if bore_diameter / 2.0 >= geometry['root_radius']:
        raise ValueError(
            f"A {bore_diameter:g} mm bore breaks through the tooth roots "
            f"(root diameter is {2 * geometry['root_radius']:.2f} mm)"
        )
    if hub_diameter and hub_diameter <= bore_diameter:
        raise ValueError("Hub diameter must be larger than the bore")

    tooth_width = geometry['tooth_width']
    transverse = geometry['transverse_pitch']

    # 1. Tooth plate: one wire, one face, one extrude.
    face = Part.Face(_sprocket_outline_wire(geometry))
    body = face.extrude(FreeCAD.Vector(0, 0, tooth_width))
    total_width = tooth_width

    if strands == 2:
        # Second plate a transverse pitch away, so the two roller
        # centrelines end up exactly that far apart.
        second = face.extrude(FreeCAD.Vector(0, 0, tooth_width))
        second.translate(FreeCAD.Vector(0, 0, transverse))
        total_width = transverse + tooth_width

        # Web joining them, sunk a roller diameter below the pitch circle
        # so the chain's link plates run clear of it.
        web_radius = geometry['pitch_radius'] - geometry['roller_diameter']
        if web_radius <= bore_diameter / 2.0:
            raise ValueError(
                f"{chain} at {teeth} teeth is too small for a duplex web "
                f"around a {bore_diameter:g} mm bore"
            )
        # The web only spans the GAP between the plates, overlapping each
        # by EPS. Sizing it off the transverse pitch instead would run it
        # a whole EPS past the far plate and make the sprocket wider than
        # the chain it is cut for.
        gap = transverse - tooth_width
        if gap <= 0:
            raise ValueError(
                f"{chain} tooth plates are wider than its transverse pitch")
        web = Part.makeCylinder(web_radius, gap + 2 * EPS,
                                FreeCAD.Vector(0, 0, tooth_width - EPS))
        body = body.fuse(web).fuse(second)

    # 2. Hub, standing proud of the far face.
    top = total_width
    if hub_diameter > 0 and hub_length > 0:
        if hub_diameter / 2.0 >= geometry['root_radius']:
            raise ValueError(
                f"A {hub_diameter:g} mm hub would swallow the teeth "
                f"(root diameter is {2 * geometry['root_radius']:.2f} mm)"
            )
        top = total_width + hub_length
        body = body.fuse(Part.makeCylinder(hub_diameter / 2.0, top))

    # 3. Bore and keyway, through plates, web and hub as one tool.
    bore = Part.makeCylinder(bore_diameter / 2.0, top + 2 * EPS,
                             FreeCAD.Vector(0, 0, -EPS))
    if keyway_width > 0 and keyway_depth > 0:
        bore = bore.fuse(lib_common.keyway_tool(
            bore_diameter, top, width=keyway_width, hub_depth=keyway_depth,
            origin=FreeCAD.Vector(0, 0, -EPS)))
    body = body.cut(bore)

    return lib_common.finish(body)
