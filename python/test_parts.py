"""
Smoke tests for the catalog, the standards tables and the shared geometry.

Run with FreeCAD's interpreter, which is the one the worker uses:

    "C:/Program Files/FreeCAD 1.1/bin/python.exe" test_parts.py

The catalog and standards checks also run under plain CPython; the
geometry ones skip themselves when FreeCAD is missing, so this is still
worth running inside LabVIEW's Python session to prove the FreeCAD-free
promise has not been broken.

Why this exists: tooth profiles are tangent-arc constructions, and a
tangency that is slightly off produces a wire that will not close and a
Part.Face that throws - usually only at a tooth count nobody tried by
hand. Building every part at its defaults after each change is the
cheapest way to catch that.

No pytest: this project has no test dependency and the existing
test_model.py / test_drawing.py are plain scripts, so this matches.
Exits non-zero if anything fails, which is what a build step wants.
"""

import math
import os
import sys
import traceback

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import parts_catalog
import standards

try:
    import FreeCAD
    import Part
    import lib_common
    HAVE_FREECAD = True
except ImportError:
    HAVE_FREECAD = False


PASSED = []
FAILED = []
SKIPPED = []


def check(name, function):
    """Run one check, record the outcome, never stop the run."""
    try:
        function()
    except Exception as error:
        FAILED.append((name, f"{type(error).__name__}: {error}",
                       traceback.format_exc()))
    else:
        PASSED.append(name)


def expect_raises(exception, function, *args, **kwargs):
    try:
        function(*args, **kwargs)
    except exception:
        return
    raise AssertionError(
        f"expected {exception.__name__} from {function.__name__}, got none"
    )


def close(actual, expected, tolerance=1e-6, what='value'):
    if abs(actual - expected) > tolerance:
        raise AssertionError(f"{what}: expected {expected!r}, got {actual!r}")


# --------------------------------------------------------------------------
# Standards tables - no FreeCAD
# --------------------------------------------------------------------------

def test_metric_threads():
    m8 = standards.metric_thread('M8')
    close(m8['across_flats'], 13.0, what='M8 across flats')
    close(m8['pitch'], 1.25, what='M8 pitch')
    # ISO 68-1 minor diameter, the size a tapped hole is modelled at.
    close(m8['minor_diameter'], 8.0 - 1.0825 * 1.25, what='M8 minor diameter')
    expect_raises(ValueError, standards.metric_thread, 'M7')


def test_parallel_keys():
    # DIN 6885 bands are "over the previous bound, up to this one", so a
    # diameter sitting exactly on a boundary belongs to the LOWER band.
    close(standards.parallel_key(22.0)['width'], 6.0, what='key at d=22')
    close(standards.parallel_key(22.1)['width'], 8.0, what='key at d=22.1')
    close(standards.parallel_key(25.0)['hub_depth'], 3.3, what='hub depth at d=25')
    expect_raises(ValueError, standards.parallel_key, 5.0)      # below table
    expect_raises(ValueError, standards.parallel_key, 500.0)    # above table


def test_retaining_rings():
    groove = standards.retaining_ring_groove(20.0)
    close(groove['groove_diameter'], 19.0, what='DIN 471 groove at d=20')
    close(groove['groove_depth'], 0.5, what='groove depth at d=20')
    # Rings exist only in nominal sizes; a shaft between them must fail
    # rather than silently snap to a groove the ring will not sit in.
    expect_raises(ValueError, standards.retaining_ring_groove, 22.5)


def test_roller_chain():
    chain = standards.roller_chain('08B')
    close(chain['pitch'], 12.7, what='08B pitch')
    close(chain['roller_diameter'], 8.51, what='08B roller')
    # ISO 606 pitch diameter: chain wraps the sprocket as a polygon.
    close(standards.sprocket_pitch_diameter(12.7, 19),
          12.7 / math.sin(math.pi / 19), what='08B z=19 pitch diameter')
    expect_raises(ValueError, standards.roller_chain, '09B')
    expect_raises(ValueError, standards.sprocket_pitch_diameter, 12.7, 4)


def test_timing_belt_pld():
    # The PLD check: a timing pulley's outside diameter must come out
    # SMALLER than its pitch diameter. Getting this backwards is the
    # classic way to produce a pulley that looks right and is not.
    for profile in standards.BELT_PROFILES:
        sizes = standards.pulley_diameters(profile, 20)
        if sizes['outside_diameter'] >= sizes['pitch_diameter']:
            raise AssertionError(f"{profile}: PLD not applied")
    sizes = standards.pulley_diameters('HTD5M', 20)
    close(sizes['pitch_diameter'], 5.0 * 20 / math.pi, what='HTD5M z=20 PD')
    close(sizes['outside_diameter'], 5.0 * 20 / math.pi - 2 * 0.5715,
          what='HTD5M z=20 OD')
    expect_raises(ValueError, standards.pulley_diameters, 'HTD5M', 3)


def test_gear_geometry():
    gear = standards.gear_geometry(2.0, 24)
    close(gear['pitch_radius'], 24.0, what='m2 z24 pitch radius')
    close(gear['base_radius'], 24.0 * math.cos(math.radians(20)),
          what='m2 z24 base radius')
    close(gear['tip_radius'], 26.0, what='m2 z24 tip radius')
    close(gear['root_radius'], 21.5, what='m2 z24 root radius')
    # Tooth thickness at the pitch circle is half the circular pitch on an
    # unshifted gear, i.e. the tooth and the gap are equal.
    close(gear['half_thickness_pitch'] * gear['pitch_radius'],
          math.pi * 2.0 / 4.0, what='m2 z24 half tooth thickness')
    expect_raises(ValueError, standards.gear_geometry, 2.0, 2)
    expect_raises(ValueError, standards.gear_geometry, 2.0, 24, pressure_angle=90)


# --------------------------------------------------------------------------
# Catalog wiring - no FreeCAD
# --------------------------------------------------------------------------

def test_catalog_integrity():
    for part_id, spec in parts_catalog.CATALOG.items():
        if spec['category'] not in parts_catalog.CATEGORY_ORDER:
            raise AssertionError(f"{part_id}: category {spec['category']!r} "
                                 f"is not in CATEGORY_ORDER")
        if ':' not in spec['factory']:
            raise AssertionError(f"{part_id}: factory must be 'module:function'")
        if not spec['params']:
            raise AssertionError(f"{part_id}: has no parameters")

        names = [p['name'] for p in spec['params']]
        if len(names) != len(set(names)):
            raise AssertionError(f"{part_id}: duplicate parameter names")

        for param in spec['params']:
            if param['type'] == 'enum':
                if param['default'] not in param['options']:
                    raise AssertionError(
                        f"{part_id}.{param['name']}: default "
                        f"{param['default']!r} is not one of its options"
                    )
            elif not param['min'] <= float(param['default']) <= param['max']:
                raise AssertionError(
                    f"{part_id}.{param['name']}: default {param['default']} "
                    f"is outside its own min/max"
                )


def test_defaults_resolve():
    """Every part's defaults must survive coerce + derive."""
    for part_id, spec in parts_catalog.CATALOG.items():
        raw = [str(p['default']) for p in spec['params']]
        args, kwargs, values = parts_catalog.resolve_args(spec, raw)
        if not args and not kwargs:
            raise AssertionError(f"{part_id}: resolved to no arguments at all")
        if spec.get('derive') and not kwargs:
            raise AssertionError(f"{part_id}: derive hook returned nothing")


def test_resolve_without_derive_is_unchanged():
    """A part with no derive hook must behave exactly as it did before."""
    spec = parts_catalog.get_part('hex_bolt')
    legacy, _ = parts_catalog.coerce_args(spec, ['M8', '30'])
    args, kwargs, _ = parts_catalog.resolve_args(spec, ['M8', '30'])
    if args != legacy or kwargs:
        raise AssertionError(f"hex_bolt: {args}/{kwargs} != legacy {legacy}")


def test_resolve_rejects_bad_input():
    spec = parts_catalog.get_part('hex_bolt')
    expect_raises(ValueError, parts_catalog.resolve_args, spec, ['M8'])
    expect_raises(ValueError, parts_catalog.resolve_args, spec, ['M7', '30'])
    expect_raises(ValueError, parts_catalog.resolve_args, spec, ['M8', 'wide'])
    expect_raises(ValueError, parts_catalog.resolve_args, spec, ['M8', '-5'])


def test_derive_hook_contract():
    """A hook that misbehaves must produce a readable message, not a crash."""
    spec = {
        'params': [parts_catalog._f('x', 'X', 1.0)],
        'derive': 'test_parts:_derive_returns_junk',
    }
    expect_raises(ValueError, parts_catalog.resolve_args, spec, ['1.0'])

    spec['derive'] = 'test_parts:_derive_explodes'
    expect_raises(ValueError, parts_catalog.resolve_args, spec, ['1.0'])

    spec['derive'] = 'test_parts:_no_such_function'
    expect_raises(ValueError, parts_catalog.resolve_args, spec, ['1.0'])

    spec['derive'] = 'test_parts:_derive_doubles'
    _, kwargs, values = parts_catalog.resolve_args(spec, ['2.5'])
    close(kwargs['doubled'], 5.0, what='derived value')
    # The drawing block should see the DERIVED dimensions, not just the
    # handful the user typed.
    if 'doubled' not in values:
        raise AssertionError("derived values missing from the drawing dict")


def _derive_doubles(values):
    return {'doubled': values['x'] * 2}


def _derive_returns_junk(values):
    return [1, 2, 3]


def _derive_explodes(values):
    raise KeyError('missing_thing')


def test_mesh_settings():
    if parts_catalog.mesh_settings({'label': 'no override'}) is not None:
        raise AssertionError("a part without 'deflection' must return None")
    if parts_catalog.mesh_settings({'deflection': (0.02, 0.2)}) != (0.02, 0.2):
        raise AssertionError("deflection override not passed through")
    expect_raises(ValueError, parts_catalog.mesh_settings, {'deflection': 0.02})


def test_labview_api_is_freecad_free():
    """
    The UI half must import with no FreeCAD anywhere near it - that is
    what lets it run inside LabVIEW's own Python session as one node
    instead of an external process.
    """
    import labview_api
    if not labview_api.list_categories():
        raise AssertionError("list_categories returned nothing")
    for part_id, spec in parts_catalog.CATALOG.items():
        rows = labview_api.get_part_ui(part_id)
        if len(rows.split('\n')) != len(spec['params']):
            raise AssertionError(f"{part_id}: guide row count does not match "
                                 f"its parameter count")
        defaults = '\n'.join(str(p['default']) for p in spec['params'])
        problem = labview_api.validate(part_id, defaults)
        if problem:
            raise AssertionError(f"{part_id}: own defaults rejected - {problem}")


# --------------------------------------------------------------------------
# Shared geometry - needs FreeCAD
# --------------------------------------------------------------------------

def test_vector_helpers_do_not_mutate():
    """
    FreeCAD's Vector.normalize() and .multiply() mutate in place. If a
    helper ever calls one on a shared constant, every later caller gets a
    corrupted axis - a bug that shows up as parts silently built on the
    wrong plane, far from the code that caused it.
    """
    before = (lib_common.Z_AXIS.x, lib_common.Z_AXIS.y, lib_common.Z_AXIS.z)
    lib_common.bolt_circle_tool(50.0, 6.0, 4, 10.0)
    lib_common.keyway_tool(20.0, 30.0)
    lib_common.obround_slot_tool(20.0, 10.0, 5.0)
    after = (lib_common.Z_AXIS.x, lib_common.Z_AXIS.y, lib_common.Z_AXIS.z)
    if before != after:
        raise AssertionError(f"Z_AXIS was mutated: {before} -> {after}")


def test_hex_prism():
    prism = lib_common.hex_prism(13.0, 5.3)
    if not prism.isValid():
        raise AssertionError("hex prism is not a valid shape")
    # Regular hexagon area = (sqrt(3)/2) * s^2 for across-flats s.
    close(prism.Volume, (math.sqrt(3) / 2.0) * 13.0 ** 2 * 5.3,
          tolerance=1e-3, what='M8 hex head volume')
    expect_raises(ValueError, lib_common.hex_prism, 0, 5)


def test_bolt_circle():
    tool = lib_common.bolt_circle_tool(75.0, 9.0, 4, 10.0)
    if len(tool.Solids) != 4:
        raise AssertionError(f"expected 4 holes, got {len(tool.Solids)}")
    # Every hole must sit on the bolt circle, which is what catches the
    # in-place-multiply bug: with it, holes 2..n land at the origin.
    for solid in tool.Solids:
        centre = solid.CenterOfMass
        close(math.hypot(centre.x, centre.y), 37.5, tolerance=1e-6,
              what='hole distance from axis')
    expect_raises(ValueError, lib_common.bolt_circle_tool, 75.0, 9.0, 0, 10.0)


def test_obround_slot():
    slot = lib_common.obround_slot_tool(18.0, 13.0, 15.0)
    if not slot.isValid():
        raise AssertionError("slot tool is not valid")
    if slot.BoundBox.XLength < 18.0 - 1e-6:
        raise AssertionError("slot is shorter than requested")

    # Degenerate case: length == width must give a plain round hole.
    hole = lib_common.obround_slot_tool(13.0, 13.0, 15.0)
    close(hole.BoundBox.XLength, 13.0, tolerance=1e-6, what='round hole width')
    expect_raises(ValueError, lib_common.obround_slot_tool, 5.0, 13.0, 15.0)


def test_keyway_from_standard():
    # A 25 mm bore takes an 8 mm wide key, 3.3 mm above the bore.
    tool = lib_common.keyway_tool(25.0, 40.0)
    if not tool.isValid():
        raise AssertionError("keyway tool is not valid")
    close(tool.BoundBox.XLength, 8.0, tolerance=1e-6, what='keyway width')
    # Bore radius 12.5 + 3.3 above it.
    close(tool.BoundBox.YMax, 15.8, tolerance=1e-6, what='keyway crest')
    expect_raises(ValueError, lib_common.keyway_tool, 4.0, 40.0)


def test_chamfer_tool():
    outside = lib_common.chamfer_tool(20.0, 1.0, 45.0)
    if not outside.isValid() or outside.Volume <= 0:
        raise AssertionError("external chamfer tool is degenerate")
    inside = lib_common.chamfer_tool(20.0, 1.0, 45.0, internal=True)
    if not inside.isValid() or inside.Volume <= 0:
        raise AssertionError("internal chamfer tool is degenerate")
    # A chamfer must never be able to eat the whole diameter.
    expect_raises(ValueError, lib_common.chamfer_tool, 2.0, 5.0, 45.0)


def test_involute_flank():
    """
    Check the curve really is an involute, not just a plausible arc.

    Defining property: the distance from a point on the involute to its
    point of tangency on the base circle equals the arc the string has
    unwound, rb * t.
    """
    base_radius = 22.55
    points = lib_common.involute_flank_points(base_radius, base_radius, 26.0, 12)

    for point in points:
        radius = math.hypot(point.x, point.y)
        t = math.sqrt(max((radius / base_radius) ** 2 - 1.0, 0.0))
        tangency = FreeCAD.Vector(base_radius * math.cos(t),
                                  base_radius * math.sin(t), 0)
        unwound = math.hypot(point.x - tangency.x, point.y - tangency.y)
        close(unwound, base_radius * t, tolerance=1e-6, what='unwound length')

    # Sampling is uniform in radius, so the ends must land exactly.
    close(math.hypot(points[0].x, points[0].y), base_radius,
          tolerance=1e-6, what='flank start radius')
    close(math.hypot(points[-1].x, points[-1].y), 26.0,
          tolerance=1e-6, what='flank end radius')

    edge = lib_common.involute_flank_edge(base_radius, base_radius, 26.0)
    if not edge.isValid():
        raise AssertionError("flank edge is not valid")

    # No involute exists inside the base circle.
    expect_raises(ValueError, lib_common.involute_flank_points,
                  22.55, 20.0, 22.0)


def test_every_part_builds():
    """
    The real regression net: build every catalog entry at its defaults
    through the same path the worker uses, and insist the result is a
    valid shape with volume.
    """
    for part_id, spec in sorted(parts_catalog.CATALOG.items()):
        raw = [str(p['default']) for p in spec['params']]
        args, kwargs, _ = parts_catalog.resolve_args(spec, raw)
        factory = parts_catalog.load_factory(spec)
        shape = factory(*args, **kwargs)

        if shape is None:
            raise AssertionError(f"{part_id}: factory returned None")
        if not shape.isValid():
            raise AssertionError(f"{part_id}: produced an invalid shape")
        if shape.Volume <= 0:
            raise AssertionError(f"{part_id}: has no volume ({shape.Volume})")


# --------------------------------------------------------------------------

CATALOG_TESTS = [
    test_metric_threads,
    test_parallel_keys,
    test_retaining_rings,
    test_roller_chain,
    test_timing_belt_pld,
    test_gear_geometry,
    test_catalog_integrity,
    test_defaults_resolve,
    test_resolve_without_derive_is_unchanged,
    test_resolve_rejects_bad_input,
    test_derive_hook_contract,
    test_mesh_settings,
    test_labview_api_is_freecad_free,
]

GEOMETRY_TESTS = [
    test_vector_helpers_do_not_mutate,
    test_hex_prism,
    test_bolt_circle,
    test_obround_slot,
    test_keyway_from_standard,
    test_chamfer_tool,
    test_involute_flank,
    test_every_part_builds,
]


def main():
    for test in CATALOG_TESTS:
        check(test.__name__, test)

    if HAVE_FREECAD:
        for test in GEOMETRY_TESTS:
            check(test.__name__, test)
    else:
        SKIPPED.extend(test.__name__ for test in GEOMETRY_TESTS)

    for name in PASSED:
        print(f"  ok    {name}")
    for name in SKIPPED:
        print(f"  skip  {name} (no FreeCAD in this interpreter)")
    for name, summary, detail in FAILED:
        print(f"  FAIL  {name}: {summary}")

    if FAILED:
        print(f"\n{len(FAILED)} failed, {len(PASSED)} passed, {len(SKIPPED)} skipped\n")
        for name, _, detail in FAILED:
            print(f"--- {name} ---")
            print(detail)
        return 1

    print(f"\n{len(PASSED)} passed, {len(SKIPPED)} skipped")
    return 0


if __name__ == '__main__':
    sys.exit(main())
