"""
Per-part dimension schemes.

WHY THESE EXIST
---------------
Until now one function dimensioned all sixteen parts: overall width,
overall height, and up to three circles picked off the projection by
size. That is about as far as recovering dimensions from geometry can
go, and it produces sheets with real gaps - a flange with no bolt circle
diameter, a stepped shaft with no step lengths, a bracket whose holes
have no position at all. None of those can be inferred from a projection,
because a projection does not know which of its circles is a bolt
pattern and which is a fillet.

The part does know. It was built from named parameters, so 'step2_length'
is an exact number somebody chose. A scheme states which of those
numbers belong on the drawing and where they go; the renderer places
them. Dimensions come from the parameters and are only *positioned*
using the geometry, rather than being guessed from it entirely.

COORDINATES
-----------
Schemes work in PROJECTED view coordinates, as offsets from the view's
own minimum, never in model coordinates. TechDraw re-centres every view
on the solid's bounding box, so the absolute model position is gone by
the time anything can be drawn - see python/CLAUDE.md. Offset 0 is the
left edge for 'u' and the bottom edge for 'v'.

Measured axis mapping: FrontView is u<-X, v<-Z. TopView is u<-X, v<-Y.

This module must never import FreeCAD: it also has to load inside
LabVIEW's own Python session, which has none.
"""

DIAMETER = '⌀'


# Which edge of a view a dimension goes on if the scheme does not say.
# Distances across the view read below it, distances along it read to the
# left, which is the ordinary convention.
DEFAULT_EDGE = {'u': 'bottom', 'v': 'left'}

VALID_EDGES = ('bottom', 'left', 'top', 'right')
VALID_AXES = ('u', 'v')


def format_value(value):
    """A dimension value as it should read: one decimal, no trailing .0."""
    text = f"{float(value):.1f}"
    return text[:-2] if text.endswith('.0') else text


def linear(view, axis, start, end, text=None, edge=None, ref=False):
    """
    A distance between two positions on one view.

    'start' and 'end' are offsets in millimetres from the view's minimum
    along 'axis' - 0 is the left edge for 'u', the bottom edge for 'v'.
    """
    if axis not in VALID_AXES:
        raise ValueError(f"axis must be one of {VALID_AXES}, got {axis!r}")
    edge = edge or DEFAULT_EDGE[axis]
    if edge not in VALID_EDGES:
        raise ValueError(f"edge must be one of {VALID_EDGES}, got {edge!r}")
    if text is None:
        text = format_value(abs(end - start))
    if ref:
        text = f"({text})"
    return {'kind': 'linear', 'view': view, 'axis': axis,
            'start': float(start), 'end': float(end),
            'text': text, 'edge': edge}


def diameter(view, value, text=None, fit=None, ref=False, angle=None):
    """
    A diameter, anchored by matching 'value' against a measured circle.

    Anchored by value rather than by position because the renderer
    recovers circles from the projection and knows what size each one is,
    not which parameter it came from.
    """
    if text is None:
        text = DIAMETER + format_value(value)
        if fit:
            text += ' ' + fit
    if ref:
        text = f"({text})"
    return {'kind': 'diameter', 'view': view, 'value': float(value),
            'text': text, 'angle': angle}


def radius(view, value, text=None, angle=None):
    """A radius. One arrow, and an R rather than a diameter symbol."""
    if text is None:
        text = 'R' + format_value(value)
    return {'kind': 'radius', 'view': view, 'value': float(value),
            'text': text, 'angle': angle}


def note(view, u, v, text, towards=(1.0, -1.0)):
    """
    A leader with text on it, pointing at (u, v) offsets in the view.

    Everything that is a callout rather than a distance rides on this -
    hole patterns, thread designations, chamfers. They differ only in
    what the string says.
    """
    return {'kind': 'note', 'view': view, 'u': float(u), 'v': float(v),
            'text': text, 'towards': towards}


# --- callout text, formatted the way a drawing states it ---------------

def hole_pattern(count, hole_diameter, pitch_circle=None):
    """'4x ⌀9 EQ SP on ⌀75 PCD' - how a bolt pattern is actually called."""
    text = f"{count}× {DIAMETER}{format_value(hole_diameter)}"
    if pitch_circle:
        text += (f" EQ SP on {DIAMETER}"
                 f"{format_value(pitch_circle)} PCD")
    return text


def thread_callout(designation, length=None):
    """'M10×1.5', or 'M10×1.5 - 26 LONG' when the thread is partial."""
    if length is None:
        return designation
    return f"{designation} - {format_value(length)} LONG"


def chamfer_callout(size, angle=45.0):
    """'2×45°'."""
    return f"{format_value(size)}×{format_value(angle)}°"


# --- validation --------------------------------------------------------

REQUIRED = {
    'linear': ('view', 'axis', 'start', 'end', 'text', 'edge'),
    'diameter': ('view', 'value', 'text'),
    'radius': ('view', 'value', 'text'),
    'note': ('view', 'u', 'v', 'text'),
}


def validate(scheme):
    """
    Check a scheme is well formed, and return it.

    Worth doing eagerly: a malformed descriptor otherwise surfaces as a
    dimension silently missing from a sheet, which is the single hardest
    drawing fault to notice.
    """
    if not isinstance(scheme, (list, tuple)):
        raise TypeError(f"a scheme must be a list, got {type(scheme).__name__}")
    for index, item in enumerate(scheme):
        if not isinstance(item, dict):
            raise TypeError(f"descriptor {index} is not a dict: {item!r}")
        kind = item.get('kind')
        if kind not in REQUIRED:
            raise ValueError(
                f"descriptor {index} has unknown kind {kind!r}; "
                f"expected one of {tuple(REQUIRED)}")
        for field in REQUIRED[kind]:
            if field not in item:
                raise ValueError(
                    f"descriptor {index} ({kind}) is missing {field!r}")
        if kind == 'linear' and item['start'] == item['end']:
            raise ValueError(
                f"descriptor {index} is a zero-length dimension - "
                f"start and end are both {item['start']}")
    return list(scheme)


def depth_by_view(scheme):
    """
    How many dimension lines each view stacks on its margin edges.

    The layout has to reserve this room BEFORE anything is drawn, since
    the reservation comes out of the drawing area, which sets the scale,
    which decides where the geometry lands.

    Only the two margin edges are counted. Dimensions on the top and
    right go into the gap between views, which is not what the margin
    pays for, and counting them would shrink every drawing that used one.
    """
    depth = {}
    for item in scheme:
        if item['kind'] != 'linear':
            continue
        if item['edge'] not in ('bottom', 'left'):
            continue
        view = item['view']
        depth[view] = depth.get(view, 0) + 1
    return depth
