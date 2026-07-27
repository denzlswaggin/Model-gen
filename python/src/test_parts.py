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

No pytest: this project has no runtime dependencies and adding a test-only
one would mean FreeCAD's bundled interpreter needed packages installed
into it. A plain script runs anywhere the app runs. Exits non-zero if
anything fails, which is what a build step wants.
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


def test_socket_screw_recess_is_fully_cut():
    """
    The DIN 912 hex socket must actually be a hole all the way down.

    It was not. create_socket_head_screw used to sew the fused body
    mid-build, which turned it into a Shell, and cutting a shell with the
    hex prism removed only HALF the recess - leaving an Allen key socket
    with a solid plug in the bottom of it. Nothing caught this: the shape
    stayed valid and still reported a plausible volume.

    Checked against the closed-form volume rather than a recorded number,
    so this says what the screw should weigh rather than what it happened
    to weigh the day the test was written.
    """
    import lib_fasteners
    screw = lib_fasteners.create_socket_head_screw('M8', 30.0)

    head = math.pi * 6.5 ** 2 * 8.0          # 13.0 dia x 8.0 high
    shaft = math.pi * 4.0 ** 2 * (30.0 + 1.0)  # 8.0 dia, EPS overlap
    overlap = math.pi * 4.0 ** 2 * 1.0         # union counts it once
    recess = (math.sqrt(3) / 2.0) * 6.0 ** 2 * 6.0   # 6.0 AF, 6.0 deep

    close(screw.Volume, head + shaft - overlap - recess, tolerance=0.5,
          what='M8x30 socket screw volume')


def test_finish_returns_a_solid():
    """
    finish() must hand back a Solid, not the Shell sewShape() leaves.

    A closed shell reports a plausible Volume, so this is invisible until
    something downstream tries to cut or intersect the part and silently
    gets an empty compound back. Guarding it here because the symptom
    always shows up somewhere else.
    """
    import lib_gears
    shape = lib_gears.create_involute_spur_gear(2.0, 24, 10.0, 6.0)
    if shape.ShapeType != 'Solid':
        raise AssertionError(f"expected a Solid, got a {shape.ShapeType}")
    if not shape.Solids:
        raise AssertionError("shape reports no solids")

    # The property that actually matters: booleans still work on it.
    probe = Part.makeCylinder(5.0, 50.0, FreeCAD.Vector(0, 0, -10))
    if not shape.common(probe).Solids:
        raise AssertionError("intersecting the finished part gives no solid")


def test_involute_gear_across_tooth_counts():
    """
    Sweep the tooth count across the transition that breaks naive gear
    code. Below about 41 teeth the base circle sits OUTSIDE the root
    circle and the root is all fillet; above it the base circle sinks
    inside and a flat root appears. Both sides, and the changeover, have
    to build.
    """
    import lib_gears
    cases = [(8, 0.5), (12, 0.3), (17, 0.0), (24, 0.0),
             (41, 0.0), (42, 0.0), (60, 0.0), (127, 0.0)]
    for teeth, shift in cases:
        shape = lib_gears.create_involute_spur_gear(
            2.0, teeth, 10.0, 6.0, profile_shift=shift)
        if not shape.isValid():
            raise AssertionError(f"z={teeth} x={shift}: invalid shape")
        if shape.Volume <= 0:
            raise AssertionError(f"z={teeth} x={shift}: no volume")


def test_helical_gear_works_in_the_transverse_plane():
    """
    A helical gear is CUT with a normal module but SHAPED by the
    transverse one, and mixing them up is the classic error: the gear
    comes out the size of a spur gear and meshes with nothing.

        mt = mn / cos(beta)      d = mn*z / cos(beta)
    """
    normal_module, teeth = 2.0, 24
    for helix in (0.0, 15.0, 20.0, 30.0):
        geometry = standards.helical_gear_geometry(normal_module, teeth, helix)
        beta = math.radians(helix)

        close(geometry['transverse_module'], normal_module / math.cos(beta),
              tolerance=1e-9, what=f'transverse module at {helix} deg')
        close(2 * geometry['pitch_radius'],
              normal_module * teeth / math.cos(beta),
              tolerance=1e-9, what=f'pitch diameter at {helix} deg')
        close(geometry['transverse_pressure_angle'],
              math.degrees(math.atan(math.tan(math.radians(20.0)) / math.cos(beta))),
              tolerance=1e-9, what=f'transverse pressure angle at {helix} deg')

    # At zero helix it must BE a spur gear, exactly.
    straight = standards.helical_gear_geometry(normal_module, teeth, 0.0)
    spur = standards.gear_geometry(normal_module, teeth)
    for key in ('pitch_radius', 'base_radius', 'tip_radius', 'root_radius'):
        close(straight[key], spur[key], tolerance=1e-9,
              what=f'zero-helix {key} against the spur gear')

    expect_raises(ValueError, standards.helical_gear_geometry, 2.0, 24, 50.0)


def test_helical_gear_twists_by_its_helix_angle():
    """
    The tooth has to follow the helix, and its hand has to be the hand
    asked for. A right-hand gear meshes with a left-hand one on a
    parallel shaft, so this is not cosmetic.

        theta = b * tan(beta) / r_pitch
    """
    import lib_gears

    normal_module, teeth, helix, face = 2.0, 24, 20.0, 20.0
    geometry = standards.helical_gear_geometry(normal_module, teeth, helix)

    def tooth_angle(shape, z):
        ring = (Part.makeCylinder(geometry['tip_radius'] + 0.5, 0.4,
                                  FreeCAD.Vector(0, 0, z))
                .cut(Part.makeCylinder(geometry['tip_radius'] - 0.3, 0.4,
                                       FreeCAD.Vector(0, 0, z))))
        section = shape.common(ring)
        centre = section.Solids[0].CenterOfMass
        return math.degrees(math.atan2(centre.y, centre.x))

    low, high = 0.2, face - 0.6
    expected = math.degrees(
        (high - low) * math.tan(math.radians(helix)) / geometry['pitch_radius'])

    turns = {}
    for hand in ('right', 'left'):
        gear = lib_gears.create_helical_gear(
            normal_module, teeth, helix, face, 12.0, hand=hand,
            hub_diameter=24.0, hub_length=8.0)
        turns[hand] = tooth_angle(gear, high) - tooth_angle(gear, low)

    close(turns['right'], expected, tolerance=0.15, what='right-hand twist')
    close(turns['left'], -expected, tolerance=0.15, what='left-hand twist')
    if turns['right'] * turns['left'] >= 0:
        raise AssertionError("both hands twist the same way")


def test_involute_gear_dimensions():
    """
    The gear must actually come out the size the standard says, not just
    be a valid solid. Tip and root diameters are read back off the shape.
    """
    import lib_gears
    module, teeth = 2.0, 24
    geometry = standards.gear_geometry(module, teeth)
    shape = lib_gears.create_involute_spur_gear(module, teeth, 10.0, 6.0)

    box = shape.BoundBox
    close(box.XLength / 2.0, geometry['tip_radius'], tolerance=0.02,
          what='tip radius from bounding box')
    close(box.ZLength, 10.0, tolerance=1e-6, what='face width')

    # Teeth above the pitch circle roughly fill the gaps below it, so the
    # gear's volume lands within a couple of percent of a plain disc at
    # the pitch radius. This is what catches a profile that is valid but
    # the wrong size - a bounding box alone would not.
    disc = math.pi * geometry['pitch_radius'] ** 2 * 10.0
    bore = math.pi * 3.0 ** 2 * 10.0
    ratio = shape.Volume / (disc - bore)
    if not 0.96 < ratio < 1.04:
        raise AssertionError(
            f"gear volume is {ratio:.3f} of the equivalent pitch-circle "
            f"disc, expected about 1.0"
        )


def test_involute_gear_tooth_count():
    """
    Count the teeth on the finished solid rather than trusting the loop.
    A gear whose profile is built one angular pitch at a time can close
    into a valid shape while having laid down the wrong number of them.
    """
    import lib_gears
    for teeth in (17, 24, 60):
        shape = lib_gears.create_involute_spur_gear(2.0, teeth, 5.0, 6.0)
        geometry = standards.gear_geometry(2.0, teeth)

        # Slice at the pitch circle: one solid lump of material per tooth.
        section = shape.common(
            Part.makeCylinder(geometry['pitch_radius'], 5.0).cut(
                Part.makeCylinder(geometry['pitch_radius'] - 0.05, 5.0)))
        found = len(section.Solids)
        if found != teeth:
            raise AssertionError(f"expected {teeth} teeth, found {found}")


def test_involute_gear_rejects_bad_geometry():
    import lib_gears
    # Bore through the tooth roots.
    expect_raises(ValueError, lib_gears.create_involute_spur_gear,
                  2.0, 24, 10.0, 45.0)
    # Hub smaller than the bore it surrounds.
    expect_raises(ValueError, lib_gears.create_involute_spur_gear,
                  2.0, 24, 10.0, 10.0, hub_diameter=8.0)
    expect_raises(ValueError, lib_gears.create_involute_spur_gear,
                  2.0, 24, 0.0, 10.0)


def test_gear_derive_hook_catches_it_first():
    """
    Every geometry error the user can cause must be reachable from
    validate(), which runs the derive hook but never FreeCAD. If a check
    exists only in the factory, LabVIEW shows a traceback after launching
    the worker instead of a sentence before it.
    """
    import labview_api
    bad = {
        'bore through the roots': '2.0\n24\n10.0\n45.0\n0\n0\n20.0\n0.0\n0',
        'hub over the teeth':     '2.0\n24\n10.0\n10.0\n60.0\n8.0\n20.0\n0.0\n0',
        'hub inside the bore':    '2.0\n24\n10.0\n10.0\n8.0\n8.0\n20.0\n0.0\n0',
        'pointed tooth':          '2.0\n8\n10.0\n6.0\n0\n0\n20.0\n1.0\n0',
    }
    for description, values in bad.items():
        if not labview_api.validate('spur_gear', values):
            raise AssertionError(f"validate() accepted {description}")

    good = '2.0\n24\n10.0\n10.0\n20.0\n8.0\n20.0\n0.0\n6'
    problem = labview_api.validate('spur_gear', good)
    if problem:
        raise AssertionError(f"validate() rejected a good gear: {problem}")


def test_gear_keyway_comes_from_the_standard():
    """The bore alone should decide the key, per DIN 6885."""
    derived = standards.derive_spur_gear({
        'module': 2.0, 'num_teeth': 24, 'face_width': 10.0,
        'bore_diameter': 25.0, 'hub_diameter': 40.0, 'hub_length': 8.0,
        'pressure_angle': 20.0, 'profile_shift': 0.0, 'lightening_holes': 0,
    })
    close(derived['keyway_width'], 8.0, what='keyway width for a 25 mm bore')
    close(derived['keyway_depth'], 3.3, what='keyway depth for a 25 mm bore')

    # Too small to key: no keyway rather than an error, so small gears
    # still build.
    small = dict(derived, bore_diameter=5.0, hub_diameter=10.0)
    small = standards.derive_spur_gear({
        'module': 1.0, 'num_teeth': 24, 'face_width': 5.0,
        'bore_diameter': 5.0, 'hub_diameter': 10.0, 'hub_length': 4.0,
        'pressure_angle': 20.0, 'profile_shift': 0.0, 'lightening_holes': 0,
    })
    close(small['keyway_width'], 0.0, what='keyway on an unkeyable bore')


def test_shaft_keyway_floor_is_at_din_6885_t1():
    """
    The keyway floor must sit exactly t1 below the shaft surface.

    This caught a real one. obround_slot_tool adds an EPS overhang at
    BOTH ends so a slot breaks cleanly out of the far face, which is
    right for a through slot and wrong for a blind pocket: the keyway
    came out EPS deeper than asked - 5 mm instead of the 4.0 mm DIN 6885
    gives for a 25 mm shaft. Nothing failed, the shape stayed valid, it
    was just a millimetre wrong.

    Probed rather than measured by volume, because a volume close to
    right is exactly how this hid in the first place.
    """
    import lib_shafts
    shaft = lib_shafts.create_stepped_shaft(
        [(25.0, 45.0)], keyway={'step': 1, 'length': 30.0,
                                'width': 8.0, 'depth': 4.0},
        centre_holes=False)

    surface = 12.5
    floor = surface - 4.0            # t1 for a 25 mm shaft
    height = 22.5                    # mid-step, inside the slot

    for radius, should_be_solid in ((floor - 0.1, True), (floor + 0.1, False),
                                    (surface - 0.1, False)):
        inside = shaft.isInside(FreeCAD.Vector(radius, 0, height), 1e-7, True)
        if inside != should_be_solid:
            raise AssertionError(
                f"at x={radius:.2f} expected "
                f"{'material' if should_be_solid else 'slot'}, got the other"
            )

    # Away from the slot the full diameter must still be there.
    if not shaft.isInside(FreeCAD.Vector(0, surface - 0.1, height), 1e-7, True):
        raise AssertionError("the keyway removed material off the slot axis")


def test_shaft_dimensions():
    import lib_shafts
    steps = [(20.0, 30.0), (25.0, 45.0), (20.0, 30.0)]
    shaft = lib_shafts.create_stepped_shaft(steps, centre_holes=False,
                                            end_chamfer=1.0)
    close(shaft.BoundBox.ZLength, 105.0, tolerance=1e-6, what='overall length')

    # The bounding box of a revolved solid is LOOSE - OCC reports the
    # control hull of the surface, not the surface - so the outside
    # diameter is measured from a real section instead.
    section = shaft.section(Part.makePlane(
        400, 400, FreeCAD.Vector(-200, -200, 52.5)))
    largest = max(math.hypot(v.X, v.Y) for v in section.Vertexes)
    close(largest, 12.5, tolerance=1e-4, what='largest step radius')


def test_shaft_retaining_groove_matches_din_471():
    import lib_shafts
    plain = lib_shafts.create_stepped_shaft([(20.0, 30.0)], centre_holes=False)
    grooved = lib_shafts.create_stepped_shaft(
        [(20.0, 30.0)], centre_holes=False,
        retaining_groove={'step': 1, 'groove_diameter': 19.0,
                          'groove_width': 1.35})
    removed = plain.Volume - grooved.Volume
    close(removed, math.pi * (10.0 ** 2 - 9.5 ** 2) * 1.35, tolerance=0.01,
          what='DIN 471 groove volume on a 20 mm shaft')


def test_shaft_derive_hook():
    # Unused trailing steps drop out; the shaft is the ones that are set.
    derived = standards.derive_stepped_shaft({
        'step1_diameter': 20.0, 'step1_length': 30.0,
        'step2_diameter': 25.0, 'step2_length': 45.0,
        'step3_diameter': 0.0, 'step3_length': 0.0,
        'step4_diameter': 0.0, 'step4_length': 0.0,
        'step5_diameter': 0.0, 'step5_length': 0.0,
        'transition_style': 'fillet', 'transition_size': 1.0,
        'end_chamfer': 1.0, 'keyway_step': 2, 'keyway_length': 30.0,
        'circlip_step': 1, 'centre_holes': 'yes',
    })
    if derived['steps'] != [(20.0, 30.0), (25.0, 45.0)]:
        raise AssertionError(f"steps came out as {derived['steps']}")
    # A SHAFT keyway takes t1, not the t2 a hub bore takes. For 25 mm
    # those are 4.0 and 3.3 - easy to swap, and wrong either way round.
    close(derived['keyway']['depth'], 4.0, what='shaft keyway depth t1')
    close(derived['keyway']['width'], 8.0, what='shaft keyway width')
    close(derived['retaining_groove']['groove_diameter'], 19.0,
          what='DIN 471 groove diameter')

    # A gap in the middle of the steps is a typo, not a design.
    gapped = {
        'step1_diameter': 20.0, 'step1_length': 30.0,
        'step2_diameter': 0.0, 'step2_length': 0.0,
        'step3_diameter': 25.0, 'step3_length': 45.0,
        'step4_diameter': 0.0, 'step4_length': 0.0,
        'step5_diameter': 0.0, 'step5_length': 0.0,
        'transition_style': 'fillet', 'transition_size': 1.0,
        'end_chamfer': 1.0, 'keyway_step': 0, 'keyway_length': 0.0,
        'circlip_step': 0, 'centre_holes': 'no',
    }
    expect_raises(ValueError, standards.derive_stepped_shaft, gapped)

    # Features cannot name a step that is not in use.
    beyond = dict(gapped, step2_diameter=25.0, step2_length=45.0,
                  step3_diameter=0.0, step3_length=0.0, keyway_step=4)
    expect_raises(ValueError, standards.derive_stepped_shaft, beyond)


def test_shaft_rejects_impossible_features():
    import lib_shafts
    # Keyway longer than the step that carries it.
    expect_raises(ValueError, lib_shafts.create_stepped_shaft,
                  [(25.0, 20.0)], keyway={'step': 1, 'length': 40.0,
                                          'width': 8.0, 'depth': 4.0})
    # Transition relief bigger than the step it has to fit inside.
    expect_raises(ValueError, lib_shafts.create_stepped_shaft,
                  [(20.0, 30.0), (25.0, 1.0)], transition_size=2.0)
    # Chamfer that would consume the shaft.
    expect_raises(ValueError, lib_shafts.create_stepped_shaft,
                  [(4.0, 30.0)], end_chamfer=3.0)
    expect_raises(ValueError, lib_shafts.create_stepped_shaft, [])


def test_shaft_transition_styles_both_build():
    import lib_shafts
    steps = [(20.0, 30.0), (25.0, 45.0), (16.0, 25.0)]
    volumes = {}
    for style in ('fillet', 'chamfer'):
        shape = lib_shafts.create_stepped_shaft(
            steps, transition_style=style, transition_size=1.5,
            centre_holes=False)
        if shape.ShapeType != 'Solid':
            raise AssertionError(f"{style}: got a {shape.ShapeType}")
        volumes[style] = shape.Volume

    # The CHAMFER is the heavier of the two, which is the opposite of
    # what it sounds like. Both relieve an internal corner, so both add
    # material next to a sharp one - but the fillet arc is tangent to
    # the shoulder face and to the cylinder, so it hugs the corner,
    # while the straight chamfer chord cuts across it and leaves the
    # circular segment between chord and arc behind.
    #
    # Asserted as a quantity rather than an inequality, because the exact
    # difference is what proves the arcs are genuinely tangent: one 90
    # degree segment per transition, swept round by Pappus.
    relief = 1.5
    segment = (math.pi * relief ** 2 / 4.0) - 0.5 * relief ** 2
    half = math.pi / 4
    offset = ((4 * relief * math.sin(half) ** 3)
              / (3 * (2 * half - math.sin(2 * half))) * math.cos(half))

    predicted = sum(
        2 * math.pi * (centre - offset) * segment
        # Fillet centres: 10.0 + relief stepping up, 8.0 + relief down.
        for centre in (10.0 + relief, 8.0 + relief)
    )
    close(volumes['chamfer'] - volumes['fillet'], predicted, tolerance=0.05,
          what='chamfer minus fillet')


def test_pulley_groove_solves_back_to_its_inputs():
    """
    The curvilinear arc radius is solved, not tabulated, so check it
    round-trips: the arc must bottom out at exactly the tabulated depth
    and break out of the outside diameter exactly the tabulated width
    apart. No FreeCAD needed - this is the arithmetic on its own.
    """
    for profile in ('GT2', 'HTD3M', 'HTD5M', 'HTD8M'):
        for teeth in (12, 20, 40):
            groove = standards.pulley_groove(profile, teeth)
            centre = groove['arc_centre']
            radius = groove['arc_radius']

            # Deepest point, on the tooth centreline.
            close(centre - radius, groove['root_radius'], tolerance=1e-9,
                  what=f'{profile} z={teeth} groove depth')

            # Breakout point must sit on the outside circle AND the arc.
            point_x, point_y = groove['breakout_x'], groove['half_width']
            close(math.hypot(point_x, point_y), groove['outside_radius'],
                  tolerance=1e-9, what=f'{profile} z={teeth} breakout on OD')
            close(math.hypot(point_x - centre, point_y), radius,
                  tolerance=1e-9, what=f'{profile} z={teeth} breakout on arc')


def test_pulley_pld_is_applied_to_the_solid():
    """
    The one that matters. A timing belt's pitch line runs above the root
    of its teeth, so it sits OUTSIDE the pulley and the outside diameter
    comes out SMALLER than the pitch diameter. Measured off the finished
    solid, not off the table, because the table being right is no use if
    the geometry is cut to the pitch diameter anyway.
    """
    import lib_gears
    profile, teeth = 'HTD5M', 20
    belt = standards.timing_belt(profile)
    pulley = lib_gears.create_timing_pulley(
        profile, teeth, 10.0, 5.0, flange_style='none')

    section = pulley.section(Part.makePlane(
        400, 400, FreeCAD.Vector(-200, -200, 5.0)))
    measured = max(math.hypot(v.X, v.Y) for v in section.Vertexes) * 2.0

    pitch_diameter = belt['pitch'] * teeth / math.pi
    close(measured, pitch_diameter - 2 * belt['pld'], tolerance=1e-4,
          what='outside diameter with PLD applied')

    if measured >= pitch_diameter:
        raise AssertionError(
            f"outside diameter {measured:.3f} is not inside the pitch "
            f"diameter {pitch_diameter:.3f} - PLD went the wrong way"
        )


def test_pulley_tooth_count_and_depth():
    import lib_gears
    for profile, teeth in (('HTD5M', 20), ('T5', 16), ('GT2', 30)):
        groove = standards.pulley_groove(profile, teeth)
        pulley = lib_gears.create_timing_pulley(
            profile, teeth, 8.0, 4.0, flange_style='none')

        # A thin ring just inside the outside diameter only meets
        # material at the lands, so it falls into one lump per tooth.
        outer = groove['outside_radius']
        ring = (Part.makeCylinder(outer - 0.01, 8.0)
                .cut(Part.makeCylinder(outer - 0.05, 8.0)))
        found = len(pulley.common(ring).Solids)
        if found != teeth:
            raise AssertionError(
                f"{profile} z={teeth}: found {found} lands, expected {teeth}")

        # And the groove has to actually be as deep as the table says.
        deepest = FreeCAD.Vector(groove['root_radius'] - 0.05, 0, 4.0)
        just_inside = FreeCAD.Vector(groove['root_radius'] + 0.05, 0, 4.0)
        if not pulley.isInside(deepest, 1e-7, True):
            raise AssertionError(f"{profile}: groove cuts past its root radius")
        if pulley.isInside(just_inside, 1e-7, True):
            raise AssertionError(f"{profile}: groove is shallower than its depth")


def test_pulley_flange_styles():
    import lib_gears
    heights = {}
    for style in ('none', 'one', 'both'):
        pulley = lib_gears.create_timing_pulley(
            'HTD5M', 20, 10.0, 5.0, flange_style=style,
            flange_diameter=42.0, flange_thickness=1.5)
        if pulley.ShapeType != 'Solid':
            raise AssertionError(f"{style}: got a {pulley.ShapeType}")
        heights[style] = pulley.BoundBox.ZLength

    close(heights['none'], 10.0, tolerance=1e-6, what='unflanged width')
    close(heights['one'], 11.5, tolerance=1e-6, what='one flange')
    close(heights['both'], 13.0, tolerance=1e-6, what='two flanges')


def test_pulley_rejects_bad_geometry():
    import lib_gears
    # Below the minimum tooth count a pulley stops being a pulley.
    expect_raises(ValueError, standards.pulley_groove, 'HTD5M', 5)
    # Bore through the groove roots.
    expect_raises(ValueError, lib_gears.create_timing_pulley,
                  'HTD5M', 20, 10.0, 30.0)
    expect_raises(ValueError, lib_gears.create_timing_pulley,
                  'HTD5M', 20, 10.0, 5.0, flange_style='sideways')
    expect_raises(ValueError, standards.timing_belt, 'HTD4M')


def test_pulley_land_guard():
    """
    Grooves must not eat the land between them.

    None of the shipped profiles can trigger this - even at the minimum
    of 6 teeth they all leave 29% or more - so the guard is defensive,
    against a profile added later or a groove_width edited upward. That
    is exactly why it is worth testing: dead-looking code that has never
    fired is where a future mistake will land.

    Tested by injecting a deliberately over-wide profile rather than
    pretending one of the real ones is degenerate.
    """
    original = dict(standards.TIMING_BELTS)
    try:
        standards.TIMING_BELTS['TEST_WIDE'] = {
            'pitch': 5.0, 'pld': 0.5, 'groove_depth': 1.0,
            'form': 'curvilinear', 'groove_width': 4.9,   # 98% of the pitch
        }
        expect_raises(ValueError, standards.pulley_groove, 'TEST_WIDE', 20)
    finally:
        standards.TIMING_BELTS.clear()
        standards.TIMING_BELTS.update(original)


def test_pulley_derive_hook_catches_it_first():
    import labview_api
    bad = {
        'too few teeth for the profile': 'HTD8M\n6\n15.0\n8.0\n22.0\n10.0\nboth',
        'bore through the roots':        'HTD5M\n20\n15.0\n30.0\n0\n0\nboth',
        'hub inside the bore':           'HTD5M\n20\n15.0\n8.0\n6.0\n10.0\nboth',
        'unknown profile':               'HTD4M\n20\n15.0\n8.0\n22.0\n10.0\nboth',
    }
    for description, values in bad.items():
        if not labview_api.validate('timing_pulley', values):
            raise AssertionError(f"validate() accepted {description}")

    if labview_api.validate('timing_pulley', 'HTD5M\n20\n15.0\n8.0\n22.0\n10.0\nboth'):
        raise AssertionError("validate() rejected a good pulley")


def test_sprocket_arcs_are_tangent():
    """
    The ISO 606 tooth space is three arcs and it lives or dies on them
    meeting tangentially. Checked as arithmetic - no FreeCAD - because a
    kink between two arcs still produces a closed wire and a valid solid.

    Two circles are tangent when their centres and the point they share
    are collinear, so that is what gets asserted rather than merely that
    the point sits on both.
    """
    for chain in standards.CHAIN_SIZES:
        for teeth in (7, 11, 19, 38):
            try:
                g = standards.sprocket_geometry(chain, teeth)
            except ValueError:
                continue          # outside this chain's valid range

            seat = (g['pitch_radius'], 0.0)
            handover = g['handover']
            working = g['working_centre']

            # Handover sits on the seating circle...
            close(math.dist(handover, seat), g['seating_radius'],
                  tolerance=1e-9, what=f'{chain} z={teeth} handover on seat')
            # ...and on the working circle...
            close(math.dist(handover, working), g['working_radius'],
                  tolerance=1e-9, what=f'{chain} z={teeth} handover on flank')
            # ...and the three are collinear, which is the tangency.
            cross = ((handover[0] - seat[0]) * (working[1] - seat[1])
                     - (handover[1] - seat[1]) * (working[0] - seat[0]))
            close(cross, 0.0, tolerance=1e-7,
                  what=f'{chain} z={teeth} seat/flank tangency')

            # Tip sits on the working circle and on the outside circle.
            close(math.dist(g['tip'], working), g['working_radius'],
                  tolerance=1e-7, what=f'{chain} z={teeth} tip on flank')
            close(math.hypot(*g['tip']), g['outside_radius'],
                  tolerance=1e-7, what=f'{chain} z={teeth} tip on OD')


def test_sprocket_dimensions_follow_iso_606():
    for chain in ('06B', '08B', '12B', '40'):
        for teeth in (11, 19, 38):
            g = standards.sprocket_geometry(chain, teeth)
            data = standards.roller_chain(chain)
            pitch = data['pitch']

            close(g['pitch_diameter'], pitch / math.sin(math.pi / teeth),
                  tolerance=1e-9, what=f'{chain} z={teeth} pitch diameter')
            close(2 * g['outside_radius'],
                  pitch * (0.6 + 1.0 / math.tan(math.pi / teeth)),
                  tolerance=1e-9, what=f'{chain} z={teeth} outside diameter')
            close(g['root_radius'], g['pitch_radius'] - g['seating_radius'],
                  tolerance=1e-9, what=f'{chain} z={teeth} root radius')

            # The tip must stop SHORT of the top of the roller, or the
            # chain could never roll off the sprocket.
            roller_top = g['pitch_radius'] + data['roller_diameter'] / 2.0
            if g['outside_radius'] >= roller_top:
                raise AssertionError(
                    f"{chain} z={teeth}: tooth tip reaches over the roller"
                )


def test_sprocket_flank_radius_barely_moves_with_tooth_count():
    """
    Guards the formula that was wrong first time round.

    The ANSI B29.1 flank radius is about 0.8 x the roller diameter and
    nearly independent of tooth count. An earlier version used one that
    grew as z^2, which flattened the flank until the tip landed past the
    tooth centreline and the profile self-intersected above ~38 teeth -
    well inside normal use. If this ratio ever drifts, that is back.
    """
    for chain in ('08B', '12B'):
        roller = standards.roller_chain(chain)['roller_diameter']
        ratios = [standards.sprocket_geometry(chain, z)['working_radius'] / roller
                  for z in (7, 19, 76, 200)]
        for ratio in ratios:
            if not 0.75 < ratio < 0.95:
                raise AssertionError(
                    f"{chain}: flank radius is {ratio:.3f} x the roller, "
                    f"expected about 0.8"
                )
        if max(ratios) - min(ratios) > 0.1:
            raise AssertionError(
                f"{chain}: flank radius varies too much with tooth count "
                f"({min(ratios):.3f} to {max(ratios):.3f})"
            )


def test_sprocket_duplex_spacing():
    """The two tooth plates must sit exactly a transverse pitch apart."""
    import lib_sprockets
    chain, teeth = '08B', 19
    data = standards.roller_chain(chain)
    simplex = lib_sprockets.create_sprocket(chain, teeth, strands=1,
                                            bore_diameter=12.0)
    duplex = lib_sprockets.create_sprocket(chain, teeth, strands=2,
                                           bore_diameter=12.0)

    close(simplex.BoundBox.ZLength, data['tooth_width'], tolerance=1e-6,
          what='simplex width')
    close(duplex.BoundBox.ZLength,
          data['transverse_pitch'] + data['tooth_width'], tolerance=1e-6,
          what='duplex overall width')
    if duplex.ShapeType != 'Solid':
        raise AssertionError(f"duplex came out as a {duplex.ShapeType}")


def test_sprocket_rejects_bad_geometry():
    import lib_sprockets
    expect_raises(ValueError, standards.sprocket_geometry, '08B', 6)
    expect_raises(ValueError, standards.roller_chain, '07B')
    # ANSI 35 has an unusually small roller for its pitch, so the ANSI
    # maximum profile runs out on it. It must say so, not build junk.
    expect_raises(ValueError, standards.sprocket_geometry, '35', 76)
    expect_raises(ValueError, lib_sprockets.create_sprocket,
                  '08B', 19, strands=3, bore_diameter=12.0)
    expect_raises(ValueError, lib_sprockets.create_sprocket,
                  '08B', 19, bore_diameter=90.0)


def test_sprocket_derive_hook_catches_it_first():
    import labview_api
    bad = {
        'bore through the roots': '08B\n19\n1\n90.0\n0\n0',
        'hub over the teeth':     '08B\n19\n1\n20.0\n90.0\n15.0',
        'hub inside the bore':    '08B\n19\n1\n20.0\n12.0\n15.0',
        'unknown chain':          '07B\n19\n1\n20.0\n40.0\n15.0',
        'ANSI 35 beyond range':   '35\n120\n1\n20.0\n40.0\n15.0',
    }
    for description, values in bad.items():
        if not labview_api.validate('sprocket', values):
            raise AssertionError(f"validate() accepted {description}")

    if labview_api.validate('sprocket', '08B\n19\n1\n20.0\n40.0\n15.0'):
        raise AssertionError("validate() rejected a good sprocket")


def test_drawings_never_import_the_gui():
    """
    The regression that matters most here.

    lib_techdraw used to end with Gui.export(page, pdf). PDF export lives
    in TechDrawGui, which cannot load outside a real Qt GUI - not in
    freecadcmd, and not in the bundled python.exe that LabVIEW drives,
    where FreeCADGui is a stub with neither getMainWindow nor export. So
    the drawing failed on every single run, the best-effort except in the
    worker swallowed it, and the process still exited 0.

    Nothing about that was visible from the outside, which is exactly why
    it survived so long. Asserting the module never reaches for the GUI
    at all is what stops it coming back.
    """
    import lib_techdraw
    source_path = lib_techdraw.__file__.replace('.pyc', '.py')
    with open(source_path, 'r', encoding='utf-8') as handle:
        source = handle.read()

    for line in source.splitlines():
        stripped = line.strip()
        if stripped.startswith('#') or stripped.startswith('*'):
            continue          # the docstring explains why, that is fine
        if 'import FreeCADGui' in stripped or 'import TechDrawGui' in stripped:
            raise AssertionError(
                f"lib_techdraw reaches for the GUI again: {stripped!r}"
            )

    if 'FreeCADGui' in sys.modules:
        raise AssertionError(
            "FreeCADGui got imported - drawings must stay headless")


def test_drawing_writes_svg_and_dxf():
    import lib_techdraw
    import lib_fasteners

    output = os.path.join(_HERE, '_test_drawings')
    if not os.path.isdir(output):
        os.makedirs(output)

    shape = lib_fasteners.create_hex_bolt('M8', 30.0)
    written = lib_techdraw.create_drawing(
        shape, 'testbolt', {'thread_size': 'M8', 'bolt_length': 30.0},
        output, thread_note='M8 - 6g')

    for kind in ('svg', 'dxf'):
        path = written[kind]
        if not os.path.exists(path):
            raise AssertionError(f"{kind} was not written")
        if os.path.getsize(path) < 500:
            raise AssertionError(f"{kind} is suspiciously small - no geometry?")

    with open(written['svg'], 'r', encoding='utf-8') as handle:
        svg = handle.read()

    # Well formed, or nothing will open it.
    import xml.etree.ElementTree as ElementTree
    ElementTree.fromstring(svg)

    # Part, material and scale live in the title block; the note block
    # keeps the thread callout.
    #
    # It no longer lists "bolt_length = 30" and should not: a drawing
    # dimensions its parameters rather than tabulating them, and that
    # list was overflowing the box. This part is built ad hoc with no
    # dimension scheme, so what has to be checked instead is that the
    # generic fallback still puts the size on the sheet - 5.3 of head
    # plus 30 of shank.
    for expected in ('testbolt', 'Thread: M8 - 6g', '35.3'):
        if expected not in svg:
            raise AssertionError(f"sheet is missing {expected!r}")
    if 'bolt_length = 30' in svg:
        raise AssertionError(
            "the raw parameter dump is back in the note block")
    if written['fields']['TITLE'] != 'testbolt':
        raise AssertionError("title block does not name the part")

    # Three projected views, each placed and y-flipped onto the sheet.
    # Matched by shape rather than by the literal "scale(1,-1)" the first
    # version looked for - the scale is a real ratio now, not always 1.
    placed = _svg_view_bounds(svg)
    if len(placed) != 3:
        raise AssertionError(f"expected 3 placed views, found {len(placed)}")

    # Negative y scale, or every view comes out mirrored.
    import re
    for _, scale_y in re.findall(r'scale\(([-\d.]+),([-\d.]+)\)', svg):
        if float(scale_y) >= 0:
            raise AssertionError("view is not y-flipped for SVG coordinates")

    for kind in ('svg', 'dxf'):
        os.remove(written[kind])
    os.rmdir(output)


def _svg_view_bounds(svg):
    """
    Bounding box of each placed view on a composed sheet, in page mm.

    Has to understand <circle> as well as <path>: an axial view of
    anything turned is nothing BUT circles, and a parser that only reads
    path data reports such a view as a couple of millimetres of nothing.
    That is not hypothetical - it is what made the stepped shaft look
    broken when it was fine.
    """
    import re
    bounds = []
    groups = re.findall(
        r'<g transform="translate\(([-\d.]+),([-\d.]+)\) '
        r'scale\(([-\d.]+),([-\d.]+)\)">(.*?)\n?</g>', svg, re.S)

    for raw_x, raw_y, raw_sx, raw_sy, fragment in groups:
        offset_x, offset_y = float(raw_x), float(raw_y)
        scale_x, scale_y = float(raw_sx), float(raw_sy)
        points = []

        for data in re.findall(r'd="([^"]*)"', fragment):
            # Walk the commands rather than pairing every number blindly:
            # an arc is "rx ry rot large sweep x y" and only the last two
            # are a coordinate. Skipping arc paths altogether - the first
            # version of this - measures a sprocket as almost nothing,
            # because its teeth are arcs from end to end.
            tokens = re.findall(
                r'[MmLlCcAaZzHhVv]|-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?', data)
            command, index = None, 0
            while index < len(tokens):
                token = tokens[index]
                if token.isalpha():
                    command, index = token, index + 1
                    continue
                if command in ('M', 'm', 'L', 'l'):
                    points.append((float(tokens[index]), float(tokens[index + 1])))
                    index += 2
                elif command in ('C', 'c'):
                    for step in range(3):
                        points.append((float(tokens[index + 2 * step]),
                                       float(tokens[index + 2 * step + 1])))
                    index += 6
                elif command in ('A', 'a'):
                    points.append((float(tokens[index + 5]),
                                   float(tokens[index + 6])))
                    index += 7
                else:
                    index += 1

        for cx, cy, radius in re.findall(
                r'<circle cx\s*="([-\d.eE+]+)" cy\s*="([-\d.eE+]+)" '
                r'r\s*="([-\d.eE+]+)"', fragment):
            cx, cy, radius = float(cx), float(cy), float(radius)
            points.extend([(cx - radius, cy - radius), (cx + radius, cy + radius)])

        if not points:
            continue
        xs = [offset_x + scale_x * px for px, _ in points]
        ys = [offset_y + scale_y * py for _, py in points]
        bounds.append((min(xs), max(xs), min(ys), max(ys)))
    return bounds


def test_drawing_views_stay_inside_their_cells():
    """
    Every view must sit in its own cell, inside the frame, and clear of
    the title block.

    The first version of this laid views out at fixed coordinates and
    trusted view.Scale to shrink them. It does not: view.Scale changes
    nothing about what getVisibleEdges or viewPartAsSvg return, verified
    identical at 0.5, 1.0 and 2.0. So everything was drawn at 1:1 and
    anything bigger than a bolt overlapped its neighbour or ran off the
    sheet.
    """
    import lib_techdraw

    output = os.path.join(_HERE, '_test_layout')
    if not os.path.isdir(output):
        os.makedirs(output)
    try:
        # A big one, a long thin one, and a small one.
        for part_id in ('sprocket', 'stepped_shaft', 'hex_bolt'):
            spec = parts_catalog.get_part(part_id)
            raw = [str(p['default']) for p in spec['params']]
            args, kwargs, values = parts_catalog.resolve_args(spec, raw)
            shape = parts_catalog.load_factory(spec)(*args, **kwargs)
            written = lib_techdraw.create_drawing(shape, part_id, values, output)

            with open(written['svg'], 'r', encoding='utf-8') as handle:
                svg = handle.read()

            bounds = _svg_view_bounds(svg)
            if len(bounds) != 3:
                raise AssertionError(
                    f"{part_id}: measured {len(bounds)} views, expected 3")

            for x0, x1, y0, y1 in bounds:
                # Inside the drawing frame.
                if not (20 <= x0 and x1 <= 287 and 10 <= y0 and y1 <= 200):
                    raise AssertionError(
                        f"{part_id}: view at x {x0:.1f}..{x1:.1f} "
                        f"y {y0:.1f}..{y1:.1f} runs outside the frame")
                # Clear of the title block at x 167..287, y 160..200.
                if x1 > 167 and y1 > 160:
                    raise AssertionError(
                        f"{part_id}: view overlaps the title block")

            # Front over top, both on the same centre line - that is what
            # makes it a first-angle projection rather than three
            # unrelated pictures.
            front, top = bounds[0], bounds[1]
            close((front[0] + front[1]) / 2, (top[0] + top[1]) / 2,
                  tolerance=0.5, what=f'{part_id} front/top alignment')
            if not front[3] < top[2]:
                raise AssertionError(
                    f"{part_id}: front and top views overlap vertically")

            # The title block must state the scale actually used.
            if f">{written['scale']}<" not in svg:
                raise AssertionError(
                    f"{part_id}: title block does not show {written['scale']}")

            for path in (written['svg'], written['dxf']):
                os.remove(path)
    finally:
        if os.path.isdir(output):
            for leftover in os.listdir(output):
                os.remove(os.path.join(output, leftover))
            os.rmdir(output)


def test_drawing_carries_its_standards_annotation():
    """
    A drawing without its annotation layer is a picture, not a
    manufacturing document. These are the pieces a reader looks for
    first, and their absence is what marks a sheet as unreviewed CAD
    output.
    """
    import lib_techdraw

    output = os.path.join(_HERE, '_test_annotation')
    if not os.path.isdir(output):
        os.makedirs(output)
    try:
        spec = parts_catalog.get_part('spur_gear')
        raw = [str(p['default']) for p in spec['params']]
        args, kwargs, values = parts_catalog.resolve_args(spec, raw)
        shape = parts_catalog.load_factory(spec)(*args, **kwargs)
        rows = parts_catalog.load_hook(spec['data_table'])(values)
        written = lib_techdraw.create_drawing(
            shape, 'spur_gear', values, output,
            table_rows=rows, title=spec['label'])

        with open(written['svg'], 'r', encoding='utf-8') as handle:
            svg = handle.read()

        required = {
            'projection field': 'Projection',
            'general tolerance': 'ISO 2768',
            'units note': 'Dimensions in mm',
            'cutting data table': 'CUTTING DATA',
            'material field': 'Material',
            'mass field': 'Mass',
            'drawing number field': 'Drawing no.',
            'centre lines': lib_techdraw.DASH_CENTRE,
        }
        for what, needle in required.items():
            if needle not in svg:
                raise AssertionError(f"drawing is missing its {what}")

        # The title block must name the PART, not the project that made
        # it - the old template had one project name baked in and it
        # appeared on every sheet, sprockets included.
        if spec['label'] not in svg:
            raise AssertionError("title block does not name the part")
        if 'Generátor' in svg:
            raise AssertionError("title block still shows a hardcoded project")

        # Cutting data has to be the real numbers, not placeholders.
        if 'Module m' not in svg or '>2<' not in svg:
            raise AssertionError("cutting data table lost its values")

        # ISO 128 line hierarchy: outline heavier than annotation.
        # Checked inside the VIEW groups only - the template's own frame
        # and title block use 0.7 quite legitimately, and looking at the
        # whole sheet just finds those.
        import re
        view_groups = re.findall(
            r'<g transform="translate\([^"]*\)">(.*?)\n?</g>', svg, re.S)
        if not view_groups:
            raise AssertionError("no view groups found to check line weights")
        for fragment in view_groups:
            if 'stroke-width="0.7"' in fragment:
                raise AssertionError(
                    "TechDraw's flat 0.7 survived inside a view - "
                    "the line hierarchy is gone")
        if f'stroke-width="{lib_techdraw.WIDTH_VISIBLE}"' not in svg:
            raise AssertionError("visible outline is not at its own weight")

        for kind in ('svg', 'dxf'):
            os.remove(written[kind])
    finally:
        if os.path.isdir(output):
            for leftover in os.listdir(output):
                os.remove(os.path.join(output, leftover))
            os.rmdir(output)


def test_hidden_lines_are_shown_but_not_when_they_smear():
    """
    Hidden detail is worth showing right up until it is not. A shaft has
    36 hidden edges and they tell you where the bore is; a spur gear
    front view has 275, one per far-side tooth flank, and they cover the
    outline in grey. The busy case has to be dropped AND said out loud,
    not silently skipped.
    """
    import lib_techdraw

    output = os.path.join(_HERE, '_test_hidden')
    if not os.path.isdir(output):
        os.makedirs(output)
    try:
        results = {}
        for part_id in ('stepped_shaft', 'spur_gear'):
            spec = parts_catalog.get_part(part_id)
            raw = [str(p['default']) for p in spec['params']]
            args, kwargs, values = parts_catalog.resolve_args(spec, raw)
            shape = parts_catalog.load_factory(spec)(*args, **kwargs)
            written = lib_techdraw.create_drawing(
                shape, part_id, values, output)
            with open(written['svg'], 'r', encoding='utf-8') as handle:
                results[part_id] = handle.read()
            for kind in ('svg', 'dxf'):
                os.remove(written[kind])

        shaft = results['stepped_shaft']
        if f'stroke-dasharray="{lib_techdraw.DASH_HIDDEN}"' not in shaft:
            raise AssertionError("the shaft lost its hidden detail")

        gear = results['spur_gear']
        if 'hidden edges omitted' not in gear:
            raise AssertionError(
                "the gear's hidden lines were dropped without saying so")
    finally:
        if os.path.isdir(output):
            for leftover in os.listdir(output):
                os.remove(os.path.join(output, leftover))
            os.rmdir(output)


def _dimension_texts(svg):
    """The dimension values on a sheet. Dimension text is centre-anchored;
    the title block and note block text is not."""
    import re
    return re.findall(r'text-anchor="middle"[^>]*>([^<]+)</text>', svg)


def test_dimensions_are_the_controlling_ones():
    """
    Dimensions must be the numbers the part was specified with, not
    whatever circles happen to exist in the projection.

    A stepped shaft's projection contains the tangent circle where each
    shoulder fillet meets its step and the edge of each end chamfer -
    22 and 18 mm on the default shaft, sitting right beside the 25 and
    20 it is actually built from. Picking by size alone dimensions the
    wrong ones, which is the usual reason automatic dimensioning is not
    trusted. Matching against the build parameters is what avoids it.
    """
    import lib_techdraw

    output = os.path.join(_HERE, '_test_dims')
    if not os.path.isdir(output):
        os.makedirs(output)
    try:
        expected = {
            # part          must appear          must NOT appear
            'flange': ({'⌀100', '⌀40', '⌀9', '10'}, set()),
            'stepped_shaft': ({'⌀25', '⌀20', '105'},
                              {'⌀22', '⌀18'}),
            'spacer': ({'⌀16', '⌀8.4', '1.6'}, {'⌀32'}),
        }
        for part_id, (wanted, unwanted) in expected.items():
            spec = parts_catalog.get_part(part_id)
            raw = [str(p['default']) for p in spec['params']]
            args, kwargs, values = parts_catalog.resolve_args(spec, raw)
            shape = parts_catalog.load_factory(spec)(*args, **kwargs)
            written = lib_techdraw.create_drawing(shape, part_id, values, output)

            with open(written['svg'], 'r', encoding='utf-8') as handle:
                found = set(_dimension_texts(handle.read()))

            missing = wanted - found
            if missing:
                raise AssertionError(
                    f"{part_id}: missing dimensions {sorted(missing)}, "
                    f"got {sorted(found)}")
            stray = unwanted & found
            if stray:
                raise AssertionError(
                    f"{part_id}: dimensioned incidental geometry {sorted(stray)}")

            for kind in ('svg', 'dxf'):
                os.remove(written[kind])
    finally:
        if os.path.isdir(output):
            for leftover in os.listdir(output):
                os.remove(os.path.join(output, leftover))
            os.rmdir(output)


def test_washer_is_built_to_its_stated_diameters():
    """
    The catalog calls these parameters diameters and the geometry used
    them as radii, so every washer came out at exactly twice its stated
    size. The defaults are the DIN 125 dimensions for M8 - 8.4 bore,
    16.0 outside, 1.6 thick - and it was building a 16.8/32.0 ring.

    Nothing caught it for the same reason as the other size bugs in this
    project: the shape was valid and the volume was plausible. It only
    surfaced when the drawings started dimensioning what was actually
    there instead of what the parameters claimed.
    """
    import lib_fasteners
    washer = lib_fasteners.create_washer(8.4, 16.0, 1.6)

    close(washer.BoundBox.XLength, 16.0, tolerance=1e-6,
          what='washer outside diameter')
    close(washer.BoundBox.ZLength, 1.6, tolerance=1e-6, what='washer thickness')
    close(washer.Volume, math.pi * (8.0 ** 2 - 4.2 ** 2) * 1.6,
          tolerance=0.01, what='washer volume')


def test_dimensions_stay_on_the_sheet():
    """
    Nothing a drawing puts on the page may fall outside the frame.

    This test used to check three named parts, draw them WITHOUT their
    dimension scheme, and look only at arrowheads. All three gaps
    mattered: it was silent while the box housing pushed its length
    dimension to y=9.7 on a frame that starts at 10. The text escaped and
    the arrows did not, because a dimension line sits 1.2 mm below its
    own numerals - so checking arrows alone cannot see it.

    It now draws every part the way the worker does, scheme included, and
    checks the text as well.
    """
    import lib_techdraw
    import re

    output = os.path.join(_HERE, '_test_dimframe')
    if not os.path.isdir(output):
        os.makedirs(output)
    try:
        for part_id, spec in sorted(parts_catalog.CATALOG.items()):
            if not spec.get('drawing'):
                continue
            raw = [str(p['default']) for p in spec['params']]
            args, kwargs, values = parts_catalog.resolve_args(spec, raw)
            shape = parts_catalog.load_factory(spec)(*args, **kwargs)

            # Exactly what freecad_worker passes, or the scheme path -
            # the one carrying all the new dimensions - goes unchecked.
            table = spec.get('data_table')
            dimensions = spec.get('dimensions')
            written = lib_techdraw.create_drawing(
                shape, part_id, values, output,
                table_rows=(parts_catalog.load_hook(table)(values)
                            if table else None),
                fits=spec.get('fits'),
                runout=spec.get('runout'),
                section=spec.get('section', False),
                hatch_limit=(parts_catalog.load_hook(spec['hatch_limit'])(values)
                             if spec.get('hatch_limit') else None),
                scheme=(parts_catalog.load_hook(dimensions)(
                            values, spec.get('fits'))
                        if dimensions else None))

            with open(written['svg'], 'r', encoding='utf-8') as handle:
                svg = handle.read()

            def inside(x, y):
                return 20 <= x <= 287 and 10 <= y <= 200

            for points in re.findall(r'<polygon points="([^"]*)"', svg):
                for pair in points.split():
                    x, y = (float(n) for n in pair.split(','))
                    if not inside(x, y):
                        raise AssertionError(
                            f"{part_id}: dimension arrow at {x:.1f},{y:.1f} "
                            f"is off the drawing frame")

            for x, y, text in re.findall(
                    r'<text x="([\d.-]+)" y="([\d.-]+)"[^>]*>([^<]*)</text>',
                    svg):
                if not inside(float(x), float(y)):
                    raise AssertionError(
                        f"{part_id}: text {text!r} at {float(x):.1f},"
                        f"{float(y):.1f} is off the drawing frame")

            # A scheme entry that could not be placed is reported on the
            # sheet rather than dropped - so if one is reported, the
            # scheme is wrong and the drawing is missing a dimension.
            if 'not placed' in svg:
                note = re.search(r'>([^<>]*not placed[^<>]*)<', svg)
                raise AssertionError(
                    f"{part_id}: {note.group(1) if note else 'a dimension'} "
                    f"- the scheme names a feature that view does not have")

            for kind in ('svg', 'dxf'):
                os.remove(written[kind])
    finally:
        if os.path.isdir(output):
            for leftover in os.listdir(output):
                os.remove(os.path.join(output, leftover))
            os.rmdir(output)


def test_title_block_is_filled_in():
    """
    Every title block field must carry a real value, and none may be
    left showing its own placeholder.

    The old template had the date, the author and the project name baked
    into it, so every sheet claimed to be drawn by the same person on
    16.07.2026 for a project called "Generátor Lícovaných Šroubů" -
    including the sprockets.
    """
    import lib_techdraw
    import datetime

    output = os.path.join(_HERE, '_test_title')
    if not os.path.isdir(output):
        os.makedirs(output)
    try:
        spec = parts_catalog.get_part('sprocket')
        raw = [str(p['default']) for p in spec['params']]
        args, kwargs, values = parts_catalog.resolve_args(spec, raw)
        shape = parts_catalog.load_factory(spec)(*args, **kwargs)
        written = lib_techdraw.create_drawing(
            shape, 'sprocket', values, output, material='Aluminium',
            title=spec['label'])

        with open(written['svg'], 'r', encoding='utf-8') as handle:
            svg = handle.read()

        # Nothing may be left as a raw placeholder.
        import re
        leftover = re.findall(r'\{\{[A-Z_]+\}\}', svg)
        if leftover:
            raise AssertionError(f"unfilled placeholders on the sheet: {leftover}")

        fields = written['fields']
        if fields['DATE'] != datetime.date.today().strftime('%d.%m.%Y'):
            raise AssertionError(
                f"date is {fields['DATE']}, not today - a drawing carries "
                f"the day it was issued")
        if fields['TITLE'] != spec['label']:
            raise AssertionError("title block does not name the part")
        if fields['DRAWING_NO'] != 'SPROCKET':
            raise AssertionError(f"drawing number is {fields['DRAWING_NO']}")
        if fields['MATERIAL'] != 'Aluminium':
            raise AssertionError("material field ignored the material given")

        # Mass must follow the material, not be a constant.
        aluminium = standards.mass_of(shape.Volume, 'Aluminium')
        steel = standards.mass_of(shape.Volume, 'Steel')
        if not aluminium < steel:
            raise AssertionError("mass does not depend on the material")
        close(aluminium, shape.Volume * 2.70 / 1.0e6, tolerance=1e-9,
              what='aluminium mass')

        for key in ('SCALE', 'SHEET', 'COMPANY', 'FORMAT', 'REV', 'TOLERANCE'):
            if not str(fields.get(key, '')).strip():
                raise AssertionError(f"title block field {key} is empty")

        for kind in ('svg', 'dxf'):
            os.remove(written[kind])
    finally:
        if os.path.isdir(output):
            for leftover_file in os.listdir(output):
                os.remove(os.path.join(output, leftover_file))
            os.rmdir(output)


def test_mass_needs_a_known_material():
    """A wrong mass is worse than a blank one - somebody will weigh the part."""
    if standards.mass_of(1000.0, 'Unobtainium') is not None:
        raise AssertionError("an unknown material got a guessed density")
    if standards.format_mass(1000.0, 'Unobtainium') != '-':
        raise AssertionError("an unknown material should leave the field blank")
    close(standards.mass_of(1.0e6, 'Steel'), 7.85, tolerance=1e-9,
          what='1 litre of steel in kg')


def _drawing_for(part_id, output):
    """Build one part's drawing the way the worker does."""
    import lib_techdraw
    spec = parts_catalog.get_part(part_id)
    raw = [str(p['default']) for p in spec['params']]
    args, kwargs, values = parts_catalog.resolve_args(spec, raw)
    shape = parts_catalog.load_factory(spec)(*args, **kwargs)
    table = spec.get('data_table')
    note = spec.get('thread_note')
    written = lib_techdraw.create_drawing(
        shape, part_id, values, output,
        thread_note=note.format(**values) if note else None,
        table_rows=parts_catalog.load_hook(table)(values) if table else None,
        title=spec.get('label'), fits=spec.get('fits'),
        runout=spec.get('runout'), section=spec.get('section', False))
    with open(written['svg'], 'r', encoding='utf-8') as handle:
        svg = handle.read()
    return written, svg


def test_mating_features_carry_their_fit():
    """
    Every feature the catalog declares a fit for must be dimensioned, and
    must show its ISO 286 class.

    Both halves matter. A machinist cannot work a mating feature to
    ISO 2768, so a bore without a class is unmakeable - and a bore that
    is not dimensioned at all is worse. The gear's bore was being dropped
    in favour of its tip and root circles purely because those are
    bigger, which is exactly backwards: the tip diameter is reference,
    the bore is the one that has to be cut to size.
    """
    output = os.path.join(_HERE, '_test_fits')
    if not os.path.isdir(output):
        os.makedirs(output)
    try:
        expected = {
            'spur_gear': '⌀10 H7',
            'sprocket': '⌀20 H7',
            'timing_pulley': '⌀8 H7',
            'flange': '⌀40 H8',
            'pillow_block': '⌀52 H7',
            # The precision shoulder screw's shoulder is a shaft-side
            # running fit, so it takes an f-class rather than an H.
            'precision_shoulder_screw': '⌀8 f9',
        }
        for part_id, wanted in expected.items():
            written, svg = _drawing_for(part_id, output)
            found = _dimension_texts(svg)
            if wanted not in found:
                raise AssertionError(
                    f"{part_id}: expected {wanted!r} among {found}")
            for kind in ('svg', 'dxf'):
                os.remove(written[kind])

        # A shaft is the mating half, so it takes shaft classes.
        written, svg = _drawing_for('stepped_shaft', output)
        found = _dimension_texts(svg)
        for wanted in ('⌀25 h6', '⌀20 k6'):
            if wanted not in found:
                raise AssertionError(
                    f"stepped_shaft: expected {wanted!r} among {found}")
        for kind in ('svg', 'dxf'):
            os.remove(written[kind])
    finally:
        if os.path.isdir(output):
            for leftover in os.listdir(output):
                os.remove(os.path.join(output, leftover))
            os.rmdir(output)


def test_functional_surfaces_and_runout():
    """
    A fitted bore gets its own roughness and becomes datum A; the working
    surfaces get a runout control frame back to it.
    """
    import lib_techdraw

    output = os.path.join(_HERE, '_test_gdt')
    if not os.path.isdir(output):
        os.makedirs(output)
    try:
        written, svg = _drawing_for('spur_gear', output)

        # General roughness, plus a tighter one on the bore.
        general = f"Ra {standards.roughness('general'):g}"
        bore = f"Ra {standards.roughness('bore'):g}"
        for needle in (general, bore):
            if needle not in svg:
                raise AssertionError(f"gear drawing is missing {needle!r}")
        if standards.roughness('bore') >= standards.roughness('general'):
            raise AssertionError(
                "a fitted bore must be smoother than the general finish")

        # Runout frame, and the datum it refers to.
        if '↗' not in svg:
            raise AssertionError("no runout control frame on a gear")
        if parts_catalog.get_part('spur_gear')['runout'] not in svg:
            raise AssertionError("runout frame does not state its allowance")
        for kind in ('svg', 'dxf'):
            os.remove(written[kind])

        # A part with no working surfaces to control gets no frame.
        written, svg = _drawing_for('l_bracket', output)
        if '↗' in svg:
            raise AssertionError("an L-bracket does not need a runout frame")
        for kind in ('svg', 'dxf'):
            os.remove(written[kind])
    finally:
        if os.path.isdir(output):
            for leftover in os.listdir(output):
                os.remove(os.path.join(output, leftover))
            os.rmdir(output)


def test_section_cuts_exactly_where_it_should():
    """
    The cut face is checked against closed-form area, because a section
    that is merely plausible is worth nothing - the whole point of it is
    that a machinist reads internal sizes off the hatching.

    A default spur gear sections to two faces of 250 mm2. That is
    (26 - 5) x 10 for the web out to the tip circle, plus (10 - 5) x 8
    for the hub, on each side of the axis.
    """
    import lib_techdraw

    spec = parts_catalog.get_part('spur_gear')
    raw = [str(p['default']) for p in spec['params']]
    args, kwargs, values = parts_catalog.resolve_args(spec, raw)
    gear = parts_catalog.load_factory(spec)(*args, **kwargs)

    faces = lib_techdraw._cross_section(gear)
    if len(faces) != 2:
        raise AssertionError(f"expected 2 cut faces either side of the axis, "
                             f"got {len(faces)}")

    web = (26.0 - 5.0) * 10.0
    hub = (10.0 - 5.0) * 8.0
    for face in faces:
        close(face.Area, web + hub, tolerance=0.01, what='gear section area')

    # And it really is planar - that is what makes the projection exact
    # rather than an approximation.
    for face in faces:
        for vertex in face.Vertexes:
            close(vertex.Y, 0.0, tolerance=1e-9, what='cut face out of plane')

    # The bore is a boundary of the cut, not a hidden line: the section
    # starts at radius 5, not at the axis.
    inner = min(abs(face.BoundBox.XMin) for face in faces)
    close(inner, 5.0, tolerance=0.01, what='bore edge of the section')


def test_section_is_hatched_and_labelled():
    import lib_techdraw

    output = os.path.join(_HERE, '_test_section')
    if not os.path.isdir(output):
        os.makedirs(output)
    try:
        written, svg = _drawing_for('spur_gear', output)
        if 'SECTION A-A' not in svg:
            raise AssertionError("a sectioned view must say where it was cut")

        # Hatch lines: thin, and there have to be a good number of them.
        hatch = svg.count(f'stroke-width="{lib_techdraw.WIDTH_THIN}"')
        if hatch < 2:
            raise AssertionError("the cut face is not hatched")
        for kind in ('svg', 'dxf'):
            os.remove(written[kind])

        # A part with nothing inside it is not sectioned, and says so by
        # having no section label at all.
        written, svg = _drawing_for('hex_bolt', output)
        if 'SECTION A-A' in svg:
            raise AssertionError("a plain bolt should not be sectioned")
        for kind in ('svg', 'dxf'):
            os.remove(written[kind])
    finally:
        if os.path.isdir(output):
            for leftover in os.listdir(output):
                os.remove(os.path.join(output, leftover))
            os.rmdir(output)


def test_hatch_leaves_holes_empty():
    """
    Hatching uses the even-odd rule over every ring, so a bore punched
    through a face comes out unhatched without being special-cased.
    """
    import lib_techdraw

    # A square with a square hole: hatch may only appear in the ring.
    outer = [(-10.0, -10.0), (10.0, -10.0), (10.0, 10.0), (-10.0, 10.0)]
    hole = [(-3.0, -3.0), (3.0, -3.0), (3.0, 3.0), (-3.0, 3.0)]
    lines = lib_techdraw._hatch_lines([(outer, [hole])], spacing=1.0)
    if not lines:
        raise AssertionError("nothing hatched at all")

    for (x0, y0), (x1, y1) in lines:
        for t in (0.25, 0.5, 0.75):
            x = x0 + (x1 - x0) * t
            y = y0 + (y1 - y0) * t
            if -3.0 < x < 3.0 and -3.0 < y < 3.0:
                raise AssertionError(
                    f"hatch ran through the hole at {x:.2f},{y:.2f}")


def test_annotation_stays_out_of_the_title_block():
    """
    Nothing the generator draws may land on the template's own boxes.

    This is the failure mode a structural check does not see: the sheet
    stays valid XML, every view sits in its cell, every dimension is
    correct - and the general surface finish symbol is drawn straight
    through the notes text with its companion marker inside the title
    block, because both were still positioned for the template that came
    before. It only shows up when somebody looks at the sheet.

    Regions come from the template: notes x 24..104, title block
    x 107..287, both from y 155 down.
    """
    import re

    output = os.path.join(_HERE, '_test_collide')
    if not os.path.isdir(output):
        os.makedirs(output)
    try:
        for part_id in ('spur_gear', 'sprocket', 'stepped_shaft', 'flange',
                        'hex_bolt'):
            written, svg = _drawing_for(part_id, output)

            # Text must not run out of the box it starts in.
            for match in re.finditer(
                    r'<text x="([\d.]+)" y="([\d.]+)"[^>]*'
                    r'font-size="([\d.]+)"[^>]*>([^<]*)</text>', svg):
                x, y = float(match.group(1)), float(match.group(2))
                size, label = float(match.group(3)), match.group(4)
                if y <= 155 or not label.strip():
                    continue
                width = len(label) * size * 0.55
                if x < 104 and x + width > 106:
                    raise AssertionError(
                        f"{part_id}: note {label[:30]!r} runs out of the "
                        f"notes box to x={x + width:.1f}")

            # The surface-finish symbol is drawn by us, not the template,
            # so it is the one that drifts when the template changes.
            for match in re.finditer(r'Ra ([\d.]+)</text>', svg):
                pass
            for match in re.finditer(
                    r'<path (?:class="[^"]*" )?'
                    r'd="M ([-\d.]+),([-\d.]+) L ([-\d.]+),([-\d.]+) '
                    r'L ([-\d.]+),([-\d.]+) L ([-\d.]+),([-\d.]+)" />', svg):
                xs = [float(match.group(i)) for i in (1, 3, 5, 7)]
                ys = [float(match.group(i)) for i in (2, 4, 6, 8)]
                if min(ys) < 155:
                    continue          # up in the drawing area, fine
                if max(xs) > 107:
                    raise AssertionError(
                        f"{part_id}: annotation at x={max(xs):.1f} "
                        f"y={min(ys):.1f} is inside the title block")

            for kind in ('svg', 'dxf'):
                os.remove(written[kind])
    finally:
        if os.path.isdir(output):
            for leftover in os.listdir(output):
                os.remove(os.path.join(output, leftover))
            os.rmdir(output)


def test_hatch_never_fills_a_void():
    """
    Hatching may only appear where there is material.

    Checked on real parts, not just a synthetic square-with-a-hole,
    because the failure was specific to how the boundary was built. The
    polygons were assembled by discretising each edge of a wire in turn,
    and wire.Edges comes back in neither connected order nor consistent
    direction - so the boundary zigzagged across itself and the even-odd
    test became meaningless.

    It survived every convex section: a gear's L, a flange, a plain
    washer. The first concave one broke it - the box housing's U-shaped
    section had 36 of its 55 hatch lines drawn straight through the
    cavity, which is a picture of a solid block.
    """
    import lib_techdraw

    # part -> regions that must contain no hatching at all
    voids = {
        'housing': [(4.5, 75.5, 4.5, 39.5)],        # the cavity
        'spur_gear': [(-4.9, 4.9, -1.0, 19.0)],     # the bore
        'flange': [(-19.5, 19.5, -1.0, 11.0)],      # the bore
        'v_belt_pulley': [(-9.5, 9.5, -1.0, 31.0)],  # the bore
    }
    for part_id, regions in voids.items():
        spec = parts_catalog.get_part(part_id)
        raw = [str(p['default']) for p in spec['params']]
        args, kwargs, values = parts_catalog.resolve_args(spec, raw)
        shape = parts_catalog.load_factory(spec)(*args, **kwargs)

        faces = lib_techdraw._cross_section(shape)
        polygons = lib_techdraw._section_polygons(faces)
        limit = (parts_catalog.load_hook(spec['hatch_limit'])(values)
                 if spec.get('hatch_limit') else None)
        lines = lib_techdraw._hatch_lines(polygons, 2.0, limit=limit)
        if not lines:
            raise AssertionError(f"{part_id}: section has no hatching at all")

        for (x0, y0), (x1, y1) in lines:
            for t in (0.1, 0.3, 0.5, 0.7, 0.9):
                x, y = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
                for u0, u1, v0, v1 in regions:
                    if u0 < x < u1 and v0 < y < v1:
                        raise AssertionError(
                            f"{part_id}: hatch at {x:.1f},{y:.1f} is in a void")


def test_section_cuts_through_the_middle_of_the_part():
    """
    The cutting plane follows the part, not the origin.

    Most of these are turned about Z and sit either side of y = 0, so a
    plane at zero happened to be right. A box housing is built from a
    corner, so y = 0 is its outside wall - its section came out as a
    solid 80 x 40 slab of hatching with the cavity nowhere in it.
    """
    import lib_techdraw

    spec = parts_catalog.get_part('housing')
    raw = [str(p['default']) for p in spec['params']]
    args, kwargs, values = parts_catalog.resolve_args(spec, raw)
    housing = parts_catalog.load_factory(spec)(*args, **kwargs)

    faces = lib_techdraw._cross_section(housing)
    area = sum(face.Area for face in faces)

    # 80 x 40 outside, 4 mm walls, cavity open at the top: the cut at
    # mid-depth is the slab less the 72 x 36 cavity.
    close(area, 80.0 * 40.0 - 72.0 * 36.0, tolerance=0.5,
          what='housing section area')
    if area > 0.9 * 80.0 * 40.0:
        raise AssertionError(
            "the section is nearly the full slab - the plane missed the cavity")


def test_teeth_are_not_hatched():
    """
    Teeth are never sectioned, even where the plane goes through them.
    They are drawn, and left unhatched, exactly like keys and bolts.
    """
    import lib_techdraw

    for part_id in ('spur_gear', 'sprocket', 'timing_pulley'):
        spec = parts_catalog.get_part(part_id)
        raw = [str(p['default']) for p in spec['params']]
        args, kwargs, values = parts_catalog.resolve_args(spec, raw)
        shape = parts_catalog.load_factory(spec)(*args, **kwargs)

        root = parts_catalog.load_hook(spec['hatch_limit'])(values)
        faces = lib_techdraw._cross_section(shape)
        polygons = lib_techdraw._section_polygons(faces)
        lines = lib_techdraw._hatch_lines(polygons, 2.0, limit=root)

        reach = max(max(abs(a[0]), abs(b[0])) for a, b in lines)
        if reach > root + 1e-6:
            raise AssertionError(
                f"{part_id}: hatch reaches radius {reach:.2f}, past the "
                f"root circle at {root:.2f} - the teeth are being sectioned")

        # And the teeth are still DRAWN out to the tip.
        tip = max(max(abs(x) for x, _ in ring)
                  for outer, holes in polygons for ring in [outer] + list(holes))
        if tip <= root + 0.5:
            raise AssertionError(f"{part_id}: the teeth vanished from the outline")


def test_toothed_sections_come_out_symmetric():
    """
    A toothed part is symmetric, so its section must look symmetric.

    With an even tooth count it already does - a 24 tooth gear has a
    tooth at 0 and at 180. An ODD count cannot: a 19 tooth sprocket has
    a tooth one side of the axis and a roller seat the other, giving an
    honest section 41.9 mm one way and 34.3 mm the other. True to that
    exact plane, and wrong on a drawing, because a reader takes a
    lopsided section of a symmetric part as a mistake.

    Convention rotates the teeth into the plane, so the deeper side is
    mirrored across the axis.
    """
    import lib_techdraw

    for part_id in ('spur_gear', 'sprocket', 'timing_pulley'):
        spec = parts_catalog.get_part(part_id)
        raw = [str(p['default']) for p in spec['params']]
        args, kwargs, values = parts_catalog.resolve_args(spec, raw)
        shape = parts_catalog.load_factory(spec)(*args, **kwargs)

        faces = lib_techdraw._symmetrise_section(
            lib_techdraw._cross_section(shape))

        left = max((abs(f.BoundBox.XMin) for f in faces
                    if f.BoundBox.XMax <= 1e-6), default=0.0)
        right = max((f.BoundBox.XMax for f in faces
                     if f.BoundBox.XMin >= -1e-6), default=0.0)
        if abs(left - right) > 0.01 * max(left, right, 1e-9):
            raise AssertionError(
                f"{part_id}: section reaches {left:.2f} one side and "
                f"{right:.2f} the other")

    # An odd count is the case that needs the mirroring, so check the
    # raw cut really is lopsided - otherwise this test proves nothing.
    spec = parts_catalog.get_part('sprocket')
    raw = [str(p['default']) for p in spec['params']]
    args, kwargs, values = parts_catalog.resolve_args(spec, raw)
    sprocket = parts_catalog.load_factory(spec)(*args, **kwargs)
    raw_faces = lib_techdraw._cross_section(sprocket)
    raw_left = max(abs(f.BoundBox.XMin) for f in raw_faces
                   if f.BoundBox.XMax <= 1e-6)
    raw_right = max(f.BoundBox.XMax for f in raw_faces
                    if f.BoundBox.XMin >= -1e-6)
    if abs(raw_left - raw_right) < 1.0:
        raise AssertionError(
            "the 19 tooth sprocket's raw cut is already symmetric - this "
            "test is no longer exercising the mirroring")


def test_section_always_cuts_through_a_tooth():
    """
    Every toothed part sections through a TOOTH, never a gap.

    Whether the plane lands on a tooth is otherwise an accident of how
    the part was built. A 24 tooth gear happens to have a tooth on the
    axis and sectioned through it; an HTD5M pulley has a groove there, so
    its teeth vanished from the section while the gear's were shown -
    two conventions in one drawing set, for no reason a reader could
    work out. The part is turned half a pitch when that is the deeper
    cut.
    """
    import lib_techdraw

    cases = {
        'spur_gear': lambda v: standards.gear_geometry(
            v['module'], int(v['num_teeth']), v['pressure_angle'],
            v['profile_shift'])['tip_radius'],
        'sprocket': lambda v: standards.sprocket_geometry(
            v['chain'], int(v['teeth']))['outside_radius'],
        'timing_pulley': lambda v: standards.pulley_groove(
            str(v['profile']), int(v['teeth']))['outside_radius'],
    }
    for part_id, tip_of in cases.items():
        spec = parts_catalog.get_part(part_id)
        raw = [str(p['default']) for p in spec['params']]
        args, kwargs, values = parts_catalog.resolve_args(spec, raw)
        shape = parts_catalog.load_factory(spec)(*args, **kwargs)

        faces = lib_techdraw._symmetrise_section(
            lib_techdraw._cut_through_a_tooth(
                shape, lib_techdraw._tooth_count(values)))
        reach = max(max(abs(f.BoundBox.XMin), f.BoundBox.XMax) for f in faces)

        if reach < tip_of(values) - 0.4:
            raise AssertionError(
                f"{part_id}: section only reaches {reach:.2f}, short of the "
                f"tip at {tip_of(values):.2f} - it cut a gap, not a tooth")


def test_roughness_symbols_are_in_proportion():
    """
    A symbol's text must fit the symbol.

    ISO 1302 draws the mark about twice the height of the text on its
    tail. This used a fixed dimension-text size regardless of how big the
    symbol was, so "Ra 3.2" came out 9.9 mm wide against a 9.0 mm symbol
    - wider than the mark it belonged to, and hanging off the end of its
    own tail. On the sheet it read as a stray label rather than a note.
    """
    import re

    output = os.path.join(_HERE, '_test_ra')
    if not os.path.isdir(output):
        os.makedirs(output)
    try:
        written, svg = _drawing_for('spur_gear', output)

        # Keyed off the 'finish-mark' class rather than the bare shape of
        # a four-point path: any other four-point path on the sheet is
        # not a roughness symbol, and matching one would compare a label
        # against the wrong thing.
        symbols = []
        for match in re.finditer(
                r'<path class="finish-mark" '
                r'd="M ([-\d.]+),([-\d.]+) L ([-\d.]+),([-\d.]+) '
                r'L ([-\d.]+),([-\d.]+) L ([-\d.]+),([-\d.]+)" />', svg):
            xs = [float(match.group(i)) for i in (1, 3, 5, 7)]
            ys = [float(match.group(i)) for i in (2, 4, 6, 8)]
            symbols.append((min(xs), max(xs), min(ys), max(ys)))

        # Only marks in the DRAWING area, which are the ones pointing at a
        # surface. The general roughness is a written note, not a mark -
        # it has no surface to point at.
        labels = [m for m in re.finditer(
            r'<text x="([-\d.]+)" y="([-\d.]+)"[^>]*font-size="([\d.]+)"'
            r'[^>]*>(Ra [\d.]+)</text>', svg)
            if float(m.group(2)) < 155]
        if not labels:
            raise AssertionError("no roughness callouts on the sheet")

        for match in labels:
            x, y = float(match.group(1)), float(match.group(2))
            size, label = float(match.group(3)), match.group(4)
            width = len(label) * size * 0.55

            near = [s for s in symbols
                    if abs(s[2] - y) < 8 and s[0] - 4 <= x <= s[1] + 4]
            if not near:
                raise AssertionError(f"{label!r} has no symbol next to it")
            left, right, top, bottom = near[0]

            if x + width > right + 0.5:
                raise AssertionError(
                    f"{label!r} is {width:.1f} mm wide and runs past the end "
                    f"of its own tail at x={right:.1f}")
            height = bottom - top
            if not 1.6 <= height / size <= 3.0:
                raise AssertionError(
                    f"{label!r}: symbol is {height:.1f} mm tall for {size:.1f} "
                    f"mm text - ISO 1302 wants about twice the text height")

        for kind in ('svg', 'dxf'):
            os.remove(written[kind])
    finally:
        if os.path.isdir(output):
            for leftover in os.listdir(output):
                os.remove(os.path.join(output, leftover))
            os.rmdir(output)


def test_no_floating_marks_in_the_notes_box():
    """
    The notes box holds text. Nothing is drawn into it.

    The general roughness used to be an ISO 1302 mark placed there, and
    it read as a stray tick however it was sized or moved. The reason is
    structural rather than cosmetic: a finish mark carries its label on
    the tail at the TOP of the symbol, about 7 mm above the apex it is
    positioned by, so it always lined up with the note line ABOVE its own
    caption. A mark belongs against a surface; the general roughness has
    no surface to point at, so it is a written note.
    """
    import re

    output = os.path.join(_HERE, '_test_notes')
    if not os.path.isdir(output):
        os.makedirs(output)
    try:
        for part_id in ('spur_gear', 'timing_pulley', 'hex_bolt'):
            written, svg = _drawing_for(part_id, output)

            for match in re.finditer(
                    r'<path (?:class="[^"]*" )?'
                    r'd="M ([-\d.]+),([-\d.]+) L ([-\d.]+),([-\d.]+) '
                    r'L ([-\d.]+),([-\d.]+) L ([-\d.]+),([-\d.]+)" />', svg):
                ys = [float(match.group(i)) for i in (2, 4, 6, 8)]
                xs = [float(match.group(i)) for i in (1, 3, 5, 7)]
                if min(ys) > 155 and max(xs) < 107:
                    raise AssertionError(
                        f"{part_id}: something is drawn in the notes box at "
                        f"x={min(xs):.1f} y={min(ys):.1f}")

            # The roughness still has to be STATED, just in words.
            if f"Ra {standards.roughness('general'):g}" not in svg:
                raise AssertionError(
                    f"{part_id}: the general roughness note has gone missing")

            for kind in ('svg', 'dxf'):
                os.remove(written[kind])
    finally:
        if os.path.isdir(output):
            for leftover in os.listdir(output):
                os.remove(os.path.join(output, leftover))
            os.rmdir(output)


def test_keyed_parts_state_their_keyway():
    """
    A keyed hub has to say how to cut the keyway, or it cannot be made.

    Both numbers are needed: the WIDTH with its fit class, and the
    distance from the far side of the bore to the crest of the slot -
    bore + t2. That second one is quoted that way because it is what a
    machinist can actually measure through the bore with a slip gauge;
    the 1.0 mm depth from the bore wall cannot be measured on a finished
    part.

    The over-bore dimension carries its own PLUS-ONLY tolerance. Bare, it
    falls back on ISO 2768, which at that size is +/-0.2 - and being
    symmetric it permits a slot 0.2 mm shallow, where the key bottoms out
    on the floor of the slot and the joint drives on its corners instead
    of its flanks. DIN 6885 tolerances it one-sided for that reason.
    """
    expected = {
        'timing_pulley': ('2 P9', '9 +0.1/0'),
        'spur_gear': ('3 P9', '11.4 +0.1/0'),
        'sprocket': ('6 P9', '22.8 +0.1/0'),
    }
    for part_id, (width, over_bore) in expected.items():
        spec = parts_catalog.get_part(part_id)
        raw = [str(p['default']) for p in spec['params']]
        args, kwargs, values = parts_catalog.resolve_args(spec, raw)
        rows = parts_catalog.load_hook(spec['data_table'])(values)
        table = {label: value for label, value in rows}

        if table.get('Keyway width') != width:
            raise AssertionError(
                f"{part_id}: keyway width is {table.get('Keyway width')!r}, "
                f"expected {width!r}")
        if table.get('Keyway over bore') != over_bore:
            raise AssertionError(
                f"{part_id}: keyway over-bore is "
                f"{table.get('Keyway over bore')!r}, expected {over_bore!r}")

    # A bore too small to key says nothing rather than zeros.
    if standards.keyway_rows({'bore_diameter': 5.0}):
        raise AssertionError("an unkeyed bore produced keyway rows")

    # The tolerance widens with the shaft, and never goes negative.
    bands = [(20.0, 0.1), (38.0, 0.1), (39.0, 0.2), (130.0, 0.2), (200.0, 0.3)]
    for diameter, expected_tolerance in bands:
        got = standards.keyway_depth_tolerance(diameter)
        if got != expected_tolerance:
            raise AssertionError(
                f"a {diameter:g} mm shaft got {got} of keyway depth "
                f"tolerance, expected {expected_tolerance}")
    previous = 0.0
    for limit, tolerance in standards.KEYWAY_DEPTH_TOLERANCE:
        if tolerance <= previous:
            raise AssertionError(
                "the keyway depth tolerance does not widen with the shaft")
        previous = tolerance


def test_bearing_stays_several_bodies():
    """
    A bearing must not be one solid. The rings turn relative to each
    other, so fusing them is a picture of a seized bearing - and STEP
    would carry it as a single lump that no assembly could take apart.
    """
    import lib_bearings

    for designation in ('6000', '6205', '6310'):
        bearing = lib_bearings.create_ball_bearing(designation)
        data = standards.ball_bearing(designation)
        expected = 2 + data['ball_count']

        if bearing.ShapeType != 'Compound':
            raise AssertionError(
                f"{designation}: came back as a {bearing.ShapeType}")
        if len(bearing.Solids) != expected:
            raise AssertionError(
                f"{designation}: {len(bearing.Solids)} bodies, expected "
                f"{expected} (two rings and {data['ball_count']} balls)")

        box = bearing.BoundBox
        close(box.XLength, data['outside'], tolerance=0.01,
              what=f'{designation} outside diameter')
        close(box.ZLength, data['width'], tolerance=0.01,
              what=f'{designation} width')

    # Shields add a body at each face.
    shielded = lib_bearings.create_ball_bearing('6205', shields='zz')
    plain = lib_bearings.create_ball_bearing('6205')
    if len(shielded.Solids) != len(plain.Solids) + 2:
        raise AssertionError("a ZZ bearing should gain two shield bodies")


def test_bearing_section_follows_convention():
    """
    Adjacent components hatch in OPPOSITE directions, and rolling
    elements are not hatched at all - the same convention that leaves
    shafts and bolts unhatched. Neither is expressible if the assembly
    is one solid, which is the drawing-side reason bearings are
    compounds.
    """
    import lib_bearings
    import lib_techdraw

    bearing = lib_bearings.create_ball_bearing('6205')
    groups = lib_techdraw._cross_section_bodies(bearing)

    hatched = [angle for faces, angle in groups if angle is not None]
    balls = [faces for faces, angle in groups if angle is None]

    if len(hatched) != 2:
        raise AssertionError(
            f"expected the two rings to be hatched, got {len(hatched)}")
    if hatched[0] * hatched[1] >= 0:
        raise AssertionError(
            f"the rings hatch the same way ({hatched}) - adjacent parts "
            f"must run opposite")

    # The plane crosses exactly two balls, not all of them. Sectioning
    # each body on its OWN centre instead of the assembly's cut every
    # ball through its great circle.
    if len(balls) != 2:
        raise AssertionError(
            f"the plane cut {len(balls)} balls, expected 2 of "
            f"{standards.ball_bearing('6205')['ball_count']}")


def test_solid_shafts_are_not_sectioned():
    """
    A solid shaft is shown as an outside view, by the same convention
    that leaves teeth and bolts unhatched. Its keyway and circlip groove
    are visible externally anyway.
    """
    for part_id in ('stepped_shaft', 'flanged_shaft'):
        if parts_catalog.get_part(part_id).get('section'):
            raise AssertionError(
                f"{part_id} is a solid shaft and must not be sectioned")


def test_views_fill_the_sheet():
    """
    The views have to actually use the paper.

    Fixed half-and-half cells wasted most of it. A sprocket's top view is
    84 mm tall and its front view 22, so an even split squeezed the top
    view - forcing 1:2 - while the front view left 48 mm empty right
    above it. A shaft had the same problem upside down. Every part came
    out drawn at roughly half the size that would have fitted.

    Asserted as a fraction of the available height rather than as a
    scale, so it keeps meaning something if the cells are ever retuned.
    """
    import lib_techdraw

    output = os.path.join(_HERE, '_test_fill')
    if not os.path.isdir(output):
        os.makedirs(output)
    try:
        for part_id in ('sprocket', 'stepped_shaft', 'flange', 'spur_gear'):
            spec = parts_catalog.get_part(part_id)
            raw = [str(p['default']) for p in spec['params']]
            args, kwargs, values = parts_catalog.resolve_args(spec, raw)
            shape = parts_catalog.load_factory(spec)(*args, **kwargs)
            written = lib_techdraw.create_drawing(shape, part_id, values, output)

            with open(written['svg'], 'r', encoding='utf-8') as handle:
                bounds = _svg_view_bounds(handle.read())

            # Front and top together should cover most of the column they
            # share, rather than sitting in the middle of it.
            front, top = bounds[0], bounds[1]
            covered = (front[3] - front[2]) + (top[3] - top[2])
            available = lib_techdraw.LEFT_COLUMN[3]
            if covered < 0.5 * available:
                raise AssertionError(
                    f"{part_id}: the two views cover only {covered:.0f} mm of "
                    f"{available:.0f} mm - the sheet is mostly empty")

            for kind in ('svg', 'dxf'):
                os.remove(written[kind])
    finally:
        if os.path.isdir(output):
            for leftover in os.listdir(output):
                os.remove(os.path.join(output, leftover))
            os.rmdir(output)


def test_drawing_can_be_switched_off():
    """LabVIEW needs to be able to skip the drawing - it costs seconds."""
    import labview_api

    paths = labview_api.query('drawing_paths', 'spur_gear')
    if paths.count('\t') != 1:
        raise AssertionError(f"expected 'svg<TAB>dxf', got {paths!r}")
    svg, dxf = paths.split('\t')
    if not svg.endswith('drawing_spur_gear.svg') or not dxf.endswith('.dxf'):
        raise AssertionError(f"unexpected drawing paths: {paths!r}")

    # A part with drawings off reports nothing, so the UI can grey out.
    spec = parts_catalog.get_part('spur_gear')
    was = spec['drawing']
    try:
        spec['drawing'] = False
        if labview_api.query('drawing_paths', 'spur_gear') != '':
            raise AssertionError("a part with drawings off still reported paths")
    finally:
        spec['drawing'] = was


def test_drawing_view_url_points_at_the_sheet():
    """
    The in-panel preview URL must be a viewer shell with the SVG's own
    file:// URL in the FRAGMENT - a query string would make Internet
    Explorer, which is what the WebBrowser control is, drop it and fail to
    find the file. And an unencoded fragment loses the nested URL's slashes.
    """
    import labview_api
    import urllib.parse

    url = labview_api.query('drawing_view', 'spur_gear')
    base, sep, fragment = url.partition('#')
    if sep != '#':
        raise AssertionError(f"no fragment carrying the SVG: {url!r}")
    if not base.startswith('file:///') or not base.endswith('drawing_viewer.html'):
        raise AssertionError(f"base is not the viewer shell: {base!r}")
    # The fragment must be percent-encoded: a raw file:// URL here would put
    # bare '/' and ':' in the fragment and the shell could not rebuild it.
    if '/' in fragment or fragment.startswith('file:'):
        raise AssertionError(f"fragment is not encoded: {fragment!r}")
    svg = urllib.parse.unquote(fragment)
    if not svg.startswith('file:///') or not svg.endswith('drawing_spur_gear.svg'):
        raise AssertionError(f"fragment does not decode to the SVG: {svg!r}")

    # Drawings off -> empty, so LabVIEW greys the preview pane out, same as
    # it does the Open buttons off drawing_paths().
    spec = parts_catalog.get_part('spur_gear')
    was = spec['drawing']
    try:
        spec['drawing'] = False
        if labview_api.query('drawing_view', 'spur_gear') != '':
            raise AssertionError("a part with drawings off still returned a URL")
    finally:
        spec['drawing'] = was


def test_labview_api_front_panel_extras():
    """output_paths, preview, validate_field and model_info - the QoL queries,
    all FreeCAD-free so the panel can call them without launching the worker."""
    import labview_api

    # output_paths: stl<TAB>step<TAB>svg<TAB>dxf; drawings off -> svg/dxf blank.
    cols = labview_api.query('output_paths', 'spur_gear').split('\t')
    if len(cols) != 4:
        raise AssertionError(f"expected 4 columns, got {cols!r}")
    if not cols[0].endswith('model_spur_gear.stl') or not cols[1].endswith('model_spur_gear.step'):
        raise AssertionError(f"model paths wrong: {cols!r}")
    if not cols[2].endswith('drawing_spur_gear.svg') or not cols[3].endswith('drawing_spur_gear.dxf'):
        raise AssertionError(f"drawing paths wrong: {cols!r}")
    spec = parts_catalog.get_part('spur_gear')
    was = spec['drawing']
    try:
        spec['drawing'] = False
        off = labview_api.query('output_paths', 'spur_gear').split('\t')
        if not off[0].endswith('.stl') or off[2] != '' or off[3] != '':
            raise AssertionError(f"drawings off should blank svg/dxf only: {off!r}")
    finally:
        spec['drawing'] = was

    # preview: a data_table part returns label<TAB>value rows; one without -> ''.
    hg = parts_catalog.get_part('helical_gear')
    hg_defaults = '\n'.join(str(p['default']) for p in hg['params'])
    pv = labview_api.query('preview', 'helical_gear', hg_defaults)
    if not pv or any(r.count('\t') != 1 for r in pv.split('\n')):
        raise AssertionError(f"helical gear preview should be label<TAB>value rows: {pv!r}")
    if labview_api.query('preview', 'hex_bolt', 'M8\n30') != '':
        raise AssertionError("hex_bolt has no data_table, preview should be empty")

    # validate_field: valid -> '-1' + empty; a bad enum flags its row index.
    ok_row, ok_msg = labview_api.query('validate_field', 'hex_bolt', 'M8\n30').split('\t')
    if ok_row != '-1' or ok_msg != '':
        raise AssertionError(f"valid input should be '-1<TAB>', got {ok_row!r},{ok_msg!r}")
    bad_row, bad_msg = labview_api.query('validate_field', 'hex_bolt', 'M3\n30').split('\t', 1)
    if bad_row != '0' or not bad_msg:
        raise AssertionError(f"bad thread size should flag row 0, got {bad_row!r},{bad_msg!r}")

    # model_info: no sidecar -> empty; formatter turns raw facts into 4 rows.
    if labview_api.query('model_info', 'a_part_never_generated') != '':
        raise AssertionError("model_info with no sidecar should be empty")
    rows = labview_api._model_info_rows(
        {'volume': 40000.0, 'bbox': [55.3, 55.3, 22.0], 'material': 'Steel'})
    if [r[0] for r in rows] != ['Bounding box', 'Volume', 'Mass', 'Material']:
        raise AssertionError(f"model_info rows wrong: {rows!r}")


def test_async_generation_control_is_stateless():
    """start/poll/cancel talk only through files, so they survive LabVIEW
    opening and closing its Python session between calls. This checks the
    poll/cancel contract without launching FreeCAD."""
    import main_generator as mg
    import paths

    part = 'zzz_async_probe'
    progress = paths.output(f"model_{part}.progress")
    pid = paths.output(f"model_{part}.pid")
    for path in (progress, pid):
        if os.path.isfile(path):
            os.remove(path)
    try:
        # Nothing running -> idle, and cancel is a no-op.
        if not mg.poll_generation(part).startswith('idle'):
            raise AssertionError("no progress file should read as idle")
        if mg.cancel_generation(part) != 'idle':
            raise AssertionError("cancel with no pid should be idle")

        # A running line round-trips through poll verbatim.
        mg._write_atomic(progress, 'running\tDrawing\t0.6')
        if mg.poll_generation(part).split('\t') != ['running', 'Drawing', '0.6']:
            raise AssertionError(f"running line garbled: {mg.poll_generation(part)!r}")

        # A done line carries the model path in its detail column.
        mg._write_atomic(progress, 'done\tC:/x/model_zzz.stl\t1.0')
        state, detail, _ = mg.poll_generation(part).split('\t')
        if state != 'done' or not detail.endswith('model_zzz.stl'):
            raise AssertionError(f"done line lost the path: {mg.poll_generation(part)!r}")
    finally:
        for path in (progress, pid):
            if os.path.isfile(path):
                os.remove(path)


def test_save_model_copies_to_a_chosen_name():
    """save_model copies the working output/ files to a folder and base name the
    user picked - STEP/STL always, drawings only when present, overwriting - and
    stays FreeCAD-free (plain file copy). Uses a probe part id so it touches no
    real generated file."""
    import labview_api
    import paths

    part = 'zzz_save_probe'
    sources = {
        'step': paths.output(f"model_{part}.step"),
        'stl': paths.output(f"model_{part}.stl"),
        'svg': paths.output(f"drawing_{part}.svg"),
        'dxf': paths.output(f"drawing_{part}.dxf"),
    }
    dest_dir = paths.output(f"{part}_saved")
    base = os.path.join(dest_dir, 'MyPart')
    made = []

    # save_model validates the id through parts_catalog; register the probe so
    # the call reaches the copy logic instead of raising on an unknown part.
    parts_catalog.CATALOG[part] = {'params': [], 'factory': 'x.y', 'drawing': True}
    try:
        # Nothing generated yet -> refuses rather than writing an empty save.
        if not labview_api.query('save_model', part, base).startswith('ERROR'):
            raise AssertionError("save with no generated file should error")

        # STEP + STL present, no drawings: exactly those two land, named MyPart.*.
        for ext in ('step', 'stl'):
            with open(sources[ext], 'w', encoding='utf-8') as handle:
                handle.write(ext)
            made.append(sources[ext])
        rows = labview_api.query('save_model', part, base + '.step')  # extension stripped
        labels = [r.split('\t')[0] for r in rows.split('\n')]
        if labels != ['STEP', 'STL']:
            raise AssertionError(f"expected STEP+STL only, got {labels!r}")
        for ext in ('step', 'stl'):
            made.append(base + '.' + ext)
            if not os.path.isfile(base + '.' + ext):
                raise AssertionError(f"{ext} not saved to {base}.{ext}")
        if os.path.isfile(base + '.svg'):
            raise AssertionError("saved a drawing that was never generated")

        # Add drawings -> they now ride along, overwriting the earlier save.
        for ext in ('svg', 'dxf'):
            with open(sources[ext], 'w', encoding='utf-8') as handle:
                handle.write(ext)
            made.append(sources[ext])
        rows = labview_api.query('save_model', part, base)
        if [r.split('\t')[0] for r in rows.split('\n')] != ['STEP', 'STL', 'SVG', 'DXF']:
            raise AssertionError(f"drawings present should be saved too: {rows!r}")
        for ext in ('svg', 'dxf'):
            made.append(base + '.' + ext)
            if not os.path.isfile(base + '.' + ext):
                raise AssertionError(f"{ext} not saved")

        # Empty destination is a caught user error, not a crash.
        if not labview_api.query('save_model', part, '   ').startswith('ERROR'):
            raise AssertionError("empty destination should error")
    finally:
        parts_catalog.CATALOG.pop(part, None)
        for path in made:
            if os.path.isfile(path):
                os.remove(path)
        if os.path.isdir(dest_dir):
            os.rmdir(dest_dir)


def test_every_drawing_part_actually_draws():
    """
    Every part flagged 'drawing' must produce both files. The flag was
    set on two parts for months while the export could not run at all.
    """
    import lib_techdraw

    flagged = [p for p, s in parts_catalog.CATALOG.items() if s.get('drawing')]
    if not flagged:
        raise AssertionError("no part has drawings enabled")

    output = os.path.join(_HERE, '_test_drawings_all')
    if not os.path.isdir(output):
        os.makedirs(output)
    try:
        for part_id in flagged:
            spec = parts_catalog.get_part(part_id)
            raw = [str(p['default']) for p in spec['params']]
            args, kwargs, values = parts_catalog.resolve_args(spec, raw)
            shape = parts_catalog.load_factory(spec)(*args, **kwargs)

            note = spec.get('thread_note')
            written = lib_techdraw.create_drawing(
                shape, part_id, values, output,
                thread_note=note.format(**values) if note else None)

            for kind in ('svg', 'dxf'):
                if os.path.getsize(written[kind]) < 500:
                    raise AssertionError(f"{part_id}: {kind} came out empty")
                os.remove(written[kind])
    finally:
        if os.path.isdir(output):
            for leftover in os.listdir(output):
                os.remove(os.path.join(output, leftover))
            os.rmdir(output)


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

        # Every part must be a Solid, not the Shell sewShape() leaves.
        # A shell reports a Volume and passes isValid(), so nothing above
        # catches it - but booleans against it return empty, and STEP
        # consumers doing CAM or FEA reject it.
        #
        # An assembly is a COMPOUND of solids and stays that way on
        # purpose: fusing a bearing's rings to its balls would be a
        # picture of a seized bearing. Every body in it still has to be a
        # solid.
        if shape.ShapeType == 'Compound':
            if not shape.Solids:
                raise AssertionError(f"{part_id}: compound with no solids")
            for body in shape.Solids:
                if body.ShapeType != 'Solid' or body.Volume <= 0:
                    raise AssertionError(
                        f"{part_id}: a body in the compound is not a solid")
        elif shape.ShapeType != 'Solid':
            raise AssertionError(
                f"{part_id}: exported as a {shape.ShapeType}, not a Solid"
            )
        probe = Part.makeBox(1e4, 1e4, 1e4, FreeCAD.Vector(-5e3, -5e3, -5e3))
        if not shape.common(probe).Solids:
            raise AssertionError(
                f"{part_id}: intersecting it produces no solid"
            )


# --------------------------------------------------------------------------

def test_v_belt_grooves_follow_iso_4183():
    """
    The groove table has to hold together as geometry, not just as
    numbers: a V-belt pulley is specified from its DATUM diameter, and
    everything else is derived off it.
    """
    for profile in standards.V_BELT_PROFILES:
        for datum in (63.0, 100.0, 200.0, 400.0):
            groove = standards.v_belt_groove(profile, datum)

            # Outside stands ha proud of the datum line, per side; the
            # root sits hf below it.
            if abs(groove['outside_diameter']
                   - (datum + 2 * groove['above_datum'])) > 1e-9:
                raise AssertionError(
                    f"{profile} at {datum}: outside diameter is not the datum "
                    f"plus twice the height above it")
            if abs(groove['root_diameter']
                   - (datum - 2 * groove['below_datum'])) > 1e-9:
                raise AssertionError(
                    f"{profile} at {datum}: root diameter is not the datum "
                    f"less twice the depth below it")

            # The groove opens outward from the datum line and closes
            # inward, and must not close past nothing - a crossed pair of
            # flanks is a groove that cannot be cut.
            if not (groove['root_width'] < groove['datum_width']
                    < groove['top_width']):
                raise AssertionError(
                    f"{profile} at {datum}: widths do not increase outward "
                    f"({groove['root_width']:.2f}, {groove['datum_width']:.2f}, "
                    f"{groove['top_width']:.2f})")
            if groove['root_width'] <= 0:
                raise AssertionError(
                    f"{profile} at {datum}: the flanks cross before the root")

            if groove['angle'] not in (34.0, 38.0):
                raise AssertionError(
                    f"{profile}: groove angle {groove['angle']} is neither "
                    f"34 nor 38 degrees")

    # A small pulley bends the belt harder, so it takes the CLOSER
    # groove. Checked either side of the changeover.
    swap = standards.V_BELT_GROOVES['SPA'][5]
    if standards.v_belt_groove('SPA', swap)['angle'] != 34.0:
        raise AssertionError("at the changeover diameter the groove is still 34")
    if standards.v_belt_groove('SPA', swap + 1.0)['angle'] != 38.0:
        raise AssertionError("past the changeover the groove should open to 38")

    # Face width is (z-1) pitches plus an edge distance at each end.
    for grooves in (1, 2, 5):
        expected = ((grooves - 1) * standards.V_BELT_GROOVES['SPB'][3]
                    + 2 * standards.V_BELT_GROOVES['SPB'][4])
        if abs(standards.v_belt_pulley_width('SPB', grooves) - expected) > 1e-9:
            raise AssertionError(f"SPB face width wrong for {grooves} grooves")

    try:
        standards.v_belt_groove('SPX', 100.0)
    except ValueError:
        pass
    else:
        raise AssertionError("an unknown belt section was accepted")


def test_v_belt_derive_hook_catches_it_first():
    """
    A groove that would cut into the bore has to be refused by the hook,
    not by the geometry function.

    The hook runs inside labview_api.validate, so a check that lives only
    in the factory reaches the user as a FreeCAD traceback after the
    worker has launched, instead of a sentence before it does.
    """
    base = {'profile': 'SPC', 'datum_diameter': 100.0, 'grooves': 1,
            'bore_diameter': 20.0, 'hub_diameter': 0.0, 'hub_length': 0.0}

    # SPC is 19 mm deep below the datum line, so a 100 mm datum bottoms
    # out at 62 - fine over a 20 bore, not over a 60 one.
    standards.derive_v_belt_pulley(dict(base))

    for broken, why in (
            ({'bore_diameter': 60.0}, 'groove root reaching the bore'),
            ({'hub_diameter': 60.0}, 'groove root reaching the hub'),
            ({'datum_diameter': 30.0}, 'a datum too small for the section'),
            ({'hub_diameter': 10.0}, 'a hub smaller than the bore'),
    ):
        values = dict(base)
        values.update(broken)
        try:
            standards.derive_v_belt_pulley(values)
        except ValueError:
            pass
        else:
            raise AssertionError(f"derive accepted {why}: {broken}")


def test_scheme_descriptors_validate():
    """
    A malformed scheme must fail loudly at build time.

    Otherwise it surfaces as a dimension quietly missing from a finished
    looking sheet, which is the hardest drawing fault there is to spot.
    """
    import drawing_schemes as ds

    good = [
        ds.linear('FrontView', 'v', 0.0, 30.0),
        ds.diameter('TopView', 20.0, fit='H7'),
        ds.radius('TopView', 4.0),
        ds.note('FrontView', 5.0, 5.0, ds.hole_pattern(4, 9.0, 75.0)),
    ]
    ds.validate(good)

    # Text formatting is part of the contract - these strings go on a
    # drawing somebody machines from.
    if good[0]['text'] != '30':
        raise AssertionError(f"linear text is {good[0]['text']!r}, want '30'")
    if good[1]['text'] != '⌀20 H7':
        raise AssertionError(f"diameter text is {good[1]['text']!r}")
    if good[2]['text'] != 'R4':
        raise AssertionError(f"radius text is {good[2]['text']!r}")
    if good[3]['text'] != '4× ⌀9 EQ SP on ⌀75 PCD':
        raise AssertionError(f"pattern text is {good[3]['text']!r}")

    # A reference dimension is bracketed - it is stated, not inspected.
    if ds.linear('FrontView', 'v', 0.0, 52.0, ref=True)['text'] != '(52)':
        raise AssertionError("a reference dimension should be bracketed")

    for bad, why in (
            ([{'kind': 'nonsense'}], 'unknown kind'),
            ([{'kind': 'linear', 'view': 'FrontView'}], 'missing fields'),
            (['not a dict'], 'not a dict'),
    ):
        try:
            ds.validate(bad)
        except (ValueError, TypeError):
            pass
        else:
            raise AssertionError(f"validate accepted {why}: {bad!r}")

    # A zero-length dimension is always a bug in the scheme.
    try:
        ds.validate([ds.linear('FrontView', 'v', 12.0, 12.0)])
    except ValueError:
        pass
    else:
        raise AssertionError("validate accepted a zero-length dimension")

    # And an axis it does not know about must not reach the renderer.
    try:
        ds.linear('FrontView', 'z', 0.0, 5.0)
    except ValueError:
        pass
    else:
        raise AssertionError("linear accepted an unknown axis")


def test_dimension_values_keep_their_decimals():
    """
    A dimension must print the number the part was actually built to.

    One decimal place is not enough. A DIN 471 groove for a 20 mm shaft
    is 1.35 wide; rounded to '1.4' on the sheet it is a groove the
    retaining ring does not fit, and nothing downstream would catch it -
    the model is right, only the drawing lies.
    """
    import drawing_schemes as ds
    import standards

    groove = standards.retaining_ring_groove(20.0)
    printed = ds.format_value(groove['groove_width'])
    if float(printed) != groove['groove_width']:
        raise AssertionError(
            f"groove width {groove['groove_width']} printed as {printed!r}, "
            f"which is a different groove")

    # Whole millimetres must not grow decimals, or every length on every
    # sheet turns into 30.00.
    for value, want in ((30.0, '30'), (105.0, '105'), (4.0, '4'),
                        (27.3, '27.3'), (1.35, '1.35'), (0.5, '0.5')):
        got = ds.format_value(value)
        if got != want:
            raise AssertionError(f"{value} printed as {got!r}, want {want!r}")


def test_shaft_scheme_states_what_a_turner_needs():
    """
    The stepped shaft's scheme has to carry the things the generic pass
    could never know: every step length, the overall, both fitted
    diameters, and the two standard features.

    The chain summing to the overall is the real check. A chain that does
    not add up is the classic dimensioning error, and it is exactly what
    a reader uses the overall dimension to verify.
    """
    import drawing_schemes as ds
    import parts_catalog

    spec = parts_catalog.get_part('stepped_shaft')
    _args, _kwargs, values = parts_catalog.resolve_args(
        spec, [str(p['default']) for p in spec['params']])
    scheme = ds.dimension_stepped_shaft(values, spec.get('fits'))

    steps = values['steps']
    total = sum(length for _diameter, length in steps)

    # The chain runs up the left; the overall sits on the opposite side
    # so it costs no stack level, and a stack level is drawing area.
    chain = [item for item in scheme
             if item['kind'] == 'linear' and item['view'] == 'FrontView'
             and item['edge'] == 'left']
    if len(chain) != len(steps):
        raise AssertionError(
            f"{len(chain)} dimensions up the left for {len(steps)} steps")

    overalls = [item for item in scheme
                if item['kind'] == 'linear' and item['view'] == 'FrontView'
                and item['edge'] == 'right'
                and abs((item['end'] - item['start']) - total) < 1e-9]
    if not overalls:
        raise AssertionError(
            f"no overall length of {total} on the right of the front view")

    walked = 0.0
    for item, (_diameter, length) in zip(chain, steps):
        if abs(item['start'] - walked) > 1e-9:
            raise AssertionError(
                f"chain breaks: a link starts at {item['start']}, "
                f"expected {walked}")
        if abs((item['end'] - item['start']) - length) > 1e-9:
            raise AssertionError(
                f"a chain link measures {item['end'] - item['start']}, "
                f"but its step is {length}")
        walked = item['end']
    if abs(walked - total) > 1e-9:
        raise AssertionError(
            f"the chain adds up to {walked}, the overall says {total}")

    # Every fitted diameter has to appear, with its class.
    notes = ' | '.join(item['text'] for item in scheme)
    for name, fit_class in (spec.get('fits') or {}).items():
        value = values[name]
        wanted = f"⌀{ds.format_value(value)} {fit_class}"
        if wanted not in notes:
            raise AssertionError(f"{wanted!r} is not on the sheet: {notes}")

    # The two standard features and the centres are in the FEATURE TABLE
    # now, not leadered onto the view - their size is table business,
    # like a gear's tooth form, and as leaders they piled up in the
    # crowded middle of the shaft. Their POSITION stays on the view.
    table = dict(standards.shaft_drawing_data(values))
    key = standards.parallel_key(values['step2_diameter'])
    keyway_row = table.get('Keyway', '')
    if f"{ds.format_value(key['width'])} P9" not in keyway_row \
            or 'DIN 6885' not in keyway_row:
        raise AssertionError(f"no DIN 6885 keyway in the table: {table}")
    if 'DIN 471' not in table.get('Retaining ring', ''):
        raise AssertionError(f"no DIN 471 groove in the table: {table}")
    if 'DIN 332' not in table.get('Centres', ''):
        raise AssertionError(f"no DIN 332 centres in the table: {table}")

    # And those callouts must NOT still be leadered onto the view, or the
    # move bought nothing and the middle is crowded again.
    if 'DIN 6885' in notes or 'DIN 471' in notes:
        raise AssertionError(
            f"a feature callout is still a leader on the view: {notes}")

    # But the keyway LENGTH and the groove POSITION are locations, so
    # they stay on the view even though their sizes went to the table.
    keyway = values.get('keyway')
    right_dims = [item['end'] - item['start'] for item in scheme
                  if item['kind'] == 'linear' and item['edge'] == 'right']
    if keyway and not any(abs(d - keyway['length']) < 1e-6 for d in right_dims):
        raise AssertionError(
            f"the keyway length left the view along with its size: {right_dims}")


def _glyph_width(char, size):
    """
    Rendered width of one character at 'size', in millimetres.

    Delegates to drawing_schemes, which is where the metric now lives so
    that this detector and the white mask lib_techdraw paints behind a
    label are measuring the same string the same way. Two copies of a
    table like this drift, and the failure is silent in the worst
    direction: a mask narrower than the box the test checks leaves
    geometry showing through the ends of a word the test has passed.
    """
    import drawing_schemes
    return drawing_schemes.glyph_width(char, size)


def _text_boxes(svg, above_y=150.0):
    """
    Every annotation on the sheet as (x0, y0, x1, y1, text), in page mm.

    Rotated text has its extents swapped - a vertical dimension value is
    tall and narrow, not wide and short - which matters, because those
    are exactly the ones that sit closest to their neighbours.

    Below 'above_y' is the title block and the notes strip, which are
    tables: their text is meant to sit in tight rows and is not checked.
    """
    import re

    boxes = []
    for match in re.finditer(r'<text ([^>]*)>([^<]*)</text>', svg):
        attrs, text = match.group(1), match.group(2)
        if not text.strip():
            continue
        x = float(re.search(r'x="([\d.-]+)"', attrs).group(1))
        y = float(re.search(r'y="([\d.-]+)"', attrs).group(1))
        size = float(re.search(r'font-size="([\d.]+)"', attrs).group(1))
        anchor = re.search(r'text-anchor="(\w+)"', attrs)
        anchor = anchor.group(1) if anchor else 'start'
        width = sum(_glyph_width(char, size) for char in text)

        if 'rotate' in attrs:
            box = (x - size, y - width / 2.0, x, y + width / 2.0)
        else:
            if anchor == 'middle':
                left = x - width / 2.0
            elif anchor == 'end':
                left = x - width
            else:
                left = x
            box = (left, y - size, left + width, y)
        if box[1] < above_y:
            boxes.append(box + (text,))
    return boxes


# Two annotations closer than this read as touching even when their
# boxes do not strictly overlap. ISO leaves about this much white space
# between adjacent text, and without it the sheet looks crowded.
ANNOTATION_MIN_GAP = 1.0


def test_no_two_annotations_are_printed_on_top_of_each_other():
    """
    Overlapping text is the fault that gets a drawing bounced before
    anybody looks at the geometry.

    Checked as every pair on every sheet rather than at the few places I
    happened to suspect: the V-belt pulley printed "Ra 1.6" and its
    keyway callout at the same y, and the socket screw put its overall
    length through its thread callout.

    Twice now the detector itself has been the weak link. The first
    version looked only at the roughness TEXT, not its symbol, and passed
    the very placement it was written to catch. The second underestimated
    text width and required a strict overlap with no gap, and so reported
    "zero" on sheets a human could see were crowded - the V-belt's datum
    note over its dimensions, the datum triangle over the section
    caption. This version sums real per-glyph widths and requires a
    millimetre of clearance, not merely non-overlap. It is worth being
    strict here: a detector that says "clean" when it is not is worse
    than none, because it is trusted.
    """
    import lib_techdraw

    output = os.path.join(_HERE, '_test_overlap')
    if not os.path.isdir(output):
        os.makedirs(output)
    try:
        complaints = []
        for part_id, spec in sorted(parts_catalog.CATALOG.items()):
            if not spec.get('drawing'):
                continue
            raw = [str(p['default']) for p in spec['params']]
            args, kwargs, values = parts_catalog.resolve_args(spec, raw)
            shape = parts_catalog.load_factory(spec)(*args, **kwargs)
            table = spec.get('data_table')
            dimensions = spec.get('dimensions')
            written = lib_techdraw.create_drawing(
                shape, part_id, values, output,
                table_rows=(parts_catalog.load_hook(table)(values)
                            if table else None),
                fits=spec.get('fits'), runout=spec.get('runout'),
                section=spec.get('section', False),
                hatch_limit=(parts_catalog.load_hook(spec['hatch_limit'])(values)
                             if spec.get('hatch_limit') else None),
                scheme=(parts_catalog.load_hook(dimensions)(
                            values, spec.get('fits'))
                        if dimensions else None))
            with open(written['svg'], 'r', encoding='utf-8') as handle:
                svg = handle.read()

            boxes = _text_boxes(svg)
            gap = ANNOTATION_MIN_GAP
            for i in range(len(boxes)):
                for j in range(i + 1, len(boxes)):
                    a, b = boxes[i], boxes[j]
                    clear = (a[2] + gap <= b[0] or b[2] + gap <= a[0]
                             or a[3] + gap <= b[1] or b[3] + gap <= a[1])
                    if not clear:
                        complaints.append(
                            f"{part_id}: {a[4]!r} within {gap} mm of {b[4]!r}")

            for kind in ('svg', 'dxf'):
                os.remove(written[kind])

        if complaints:
            raise AssertionError(
                f"{len(complaints)} crowded annotation pair(s):\n  "
                + '\n  '.join(complaints))
    finally:
        if os.path.isdir(output):
            for leftover in os.listdir(output):
                os.remove(os.path.join(output, leftover))
            os.rmdir(output)


_SVG_NUM = r'[-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?'


def _svg_numbers(text):
    import re
    return [float(n) for n in re.findall(_SVG_NUM, text)]


def _geometry_groups(svg):
    """
    (transform, inner) for each group holding projected part geometry.

    The geometry is the only thing on the sheet drawn inside a
    translate+scale group - dimensions are emitted in page units
    deliberately, so their text keeps its size whatever the drawing
    scale is. That makes the transform a reliable way to tell the part
    from the annotation without tagging anything.
    """
    import re

    out = []
    pattern = r'<g transform="translate\(([^)]*)\)\s*scale\(([^)]*)\)">'
    for match in re.finditer(pattern, svg):
        tx, ty = _svg_numbers(match.group(1))[:2]
        sx, sy = _svg_numbers(match.group(2))[:2]
        depth, i = 1, match.end()
        while depth and i < len(svg):
            nxt = re.search(r'<g\b|</g>', svg[i:])
            if not nxt:
                break
            depth += 1 if nxt.group(0) != '</g>' else -1
            i += nxt.end()
        out.append(((tx, ty, sx, sy), svg[match.end():i - 4]))
    return out


def _geometry_polylines(svg):
    """Every projected edge on the sheet, as page-millimetre polylines."""
    import re

    lines = []
    for (tx, ty, sx, sy), fragment in _geometry_groups(svg):
        def page(x, y):
            return (tx + x * sx, ty + y * sy)

        def attr(text, name):
            found = re.search(r'\b%s\s*=\s*"(%s)"' % (name, _SVG_NUM), text)
            return float(found.group(1)) if found else None

        for match in re.finditer(r'<(circle|ellipse|line|path|polyline|polygon)'
                                 r'\s+([^/>]*)/?>', fragment):
            kind, body = match.group(1), match.group(2)
            if kind in ('circle', 'ellipse'):
                cx, cy = attr(body, 'cx'), attr(body, 'cy')
                if kind == 'circle':
                    rx = ry = attr(body, 'r')
                else:
                    rx, ry = attr(body, 'rx'), attr(body, 'ry')
                if None in (cx, cy, rx, ry):
                    continue
                steps = [i * math.pi / 24 for i in range(49)]
                lines.append([page(cx + rx * math.cos(t), cy + ry * math.sin(t))
                              for t in steps])
            elif kind == 'line':
                x1, y1 = attr(body, 'x1'), attr(body, 'y1')
                x2, y2 = attr(body, 'x2'), attr(body, 'y2')
                if None in (x1, y1, x2, y2):
                    continue
                lines.append([page(x1, y1), page(x2, y2)])
            else:
                source = re.search(r'\b(?:d|points)\s*=\s*"([^"]*)"', body)
                if not source:
                    continue
                nums = _svg_numbers(source.group(1))
                pts = [page(nums[i], nums[i + 1])
                       for i in range(0, len(nums) - 1, 2)]
                if len(pts) > 1:
                    lines.append(pts)
    return lines


def _segment_enters(p, q, box):
    """Does the segment p-q enter the rectangle (x0, y0, x1, y1)?"""
    x0, y0, x1, y1 = box
    for x, y in (p, q):
        if x0 <= x <= x1 and y0 <= y <= y1:
            return True
    dx, dy = q[0] - p[0], q[1] - p[1]
    lo, hi = 0.0, 1.0
    for num, den in ((p[0] - x0, -dx), (x1 - p[0], dx),
                     (p[1] - y0, -dy), (y1 - p[1], dy)):
        if den == 0:
            if num < 0:
                return False
            continue
        t = num / den
        if den < 0:
            lo = max(lo, t)
        else:
            hi = min(hi, t)
        if lo > hi:
            return False
    return True


def _mask_rects(svg):
    """The opaque patches painted behind labels, as page-mm rectangles."""
    import re

    out = []
    for match in re.finditer(r'<rect ([^>]*?)/?>', svg):
        body = match.group(1)
        if 'fill="#ffffff"' not in body:
            continue

        def value(name):
            found = re.search(r'\b%s\s*=\s*"(%s)"' % (name, _SVG_NUM), body)
            return float(found.group(1)) if found else None

        x, y = value('x'), value('y')
        w, h = value('width'), value('height')
        if None in (x, y, w, h):
            continue
        out.append((x, y, x + w, y + h))
    return out


def test_text_on_the_drawing_is_masked_out_from_behind():
    """
    A label the geometry runs through must have the geometry cleared
    from behind it.

    The pair detector above compares text with text, which is only half
    the sheet: the commonest way a number becomes unreadable is an edge
    passing straight through it. Measured before this was addressed, 23
    labels across 8 of the 16 sheets sat on geometry - every bore
    callout and Ra mark on the four round transmission parts, and six on
    the pillow block alone.

    Moving those labels is mostly the wrong answer. A bore diameter
    belongs at the bore, and on a sectioned part that is exactly where
    the geometry is densest; relocating it buys a legible number in the
    wrong place. So the drawing gives way instead, as ISO 129 already
    has dimension text break its own dimension line.

    The check is on the MASK, not on the absence of a collision, because
    a collision is expected and fine. What is not fine is a collision
    with nothing painted behind it.
    """
    import lib_techdraw

    output = os.path.join(_HERE, '_test_masked')
    if not os.path.isdir(output):
        os.makedirs(output)
    try:
        complaints = []
        for part_id, spec in sorted(parts_catalog.CATALOG.items()):
            if not spec.get('drawing'):
                continue
            raw = [str(p['default']) for p in spec['params']]
            args, kwargs, values = parts_catalog.resolve_args(spec, raw)
            shape = parts_catalog.load_factory(spec)(*args, **kwargs)
            table = spec.get('data_table')
            dimensions = spec.get('dimensions')
            written = lib_techdraw.create_drawing(
                shape, part_id, values, output,
                table_rows=(parts_catalog.load_hook(table)(values)
                            if table else None),
                fits=spec.get('fits'), runout=spec.get('runout'),
                section=spec.get('section', False),
                hatch_limit=(parts_catalog.load_hook(spec['hatch_limit'])(values)
                             if spec.get('hatch_limit') else None),
                scheme=(parts_catalog.load_hook(dimensions)(
                            values, spec.get('fits'))
                        if dimensions else None))
            with open(written['svg'], 'r', encoding='utf-8') as handle:
                svg = handle.read()

            geometry = _geometry_polylines(svg)
            masks = _mask_rects(svg)
            for box in _text_boxes(svg):
                rect, label = box[:4], box[4]
                struck = any(
                    _segment_enters(pts[i], pts[i + 1], rect)
                    for pts in geometry for i in range(len(pts) - 1))
                if not struck:
                    continue
                covered = any(
                    m[0] <= rect[0] + 0.01 and m[1] <= rect[1] + 0.01
                    and m[2] >= rect[2] - 0.01 and m[3] >= rect[3] - 0.01
                    for m in masks)
                if not covered:
                    complaints.append(
                        f"{part_id}: {label!r} sits on the geometry with "
                        f"nothing masked out behind it")

            for kind in ('svg', 'dxf'):
                os.remove(written[kind])

        if complaints:
            raise AssertionError(
                f"{len(complaints)} unreadable label(s):\n  "
                + '\n  '.join(complaints))
    finally:
        if os.path.isdir(output):
            for leftover in os.listdir(output):
                os.remove(os.path.join(output, leftover))
            os.rmdir(output)


def _annotation_strokes_after(svg, cut):
    """
    Annotation lines drawn after character offset 'cut'.

    Strokes inside a scaled view group are part geometry, not
    annotation, and are excluded - those are the mask's job. What is
    left is dimension lines, extension lines, leaders and arrowheads,
    which no mask can help with because they are simply painted later.
    """
    import re

    spans = []
    pattern = r'<g transform="translate\(([^)]*)\)\s*scale\(([^)]*)\)">'
    for match in re.finditer(pattern, svg):
        depth, i = 1, match.end()
        while depth and i < len(svg):
            nxt = re.search(r'<g\b|</g>', svg[i:])
            if not nxt:
                break
            depth += 1 if nxt.group(0) != '</g>' else -1
            i += nxt.end()
        spans.append((match.start(), i))

    strokes = []
    for match in re.finditer(r'<(line|path|polygon|polyline)\s+([^/>]*)/?>', svg):
        if match.start() < cut:
            continue
        if any(a <= match.start() < b for a, b in spans):
            continue
        kind, body = match.group(1), match.group(2)
        if kind == 'line':
            def value(name):
                found = re.search(r'\b%s\s*=\s*"(%s)"' % (name, _SVG_NUM), body)
                return float(found.group(1)) if found else None
            x1, y1 = value('x1'), value('y1')
            x2, y2 = value('x2'), value('y2')
            if None in (x1, y1, x2, y2):
                continue
            strokes.append([(x1, y1), (x2, y2)])
        else:
            source = re.search(r'\b(?:d|points)\s*=\s*"([^"]*)"', body)
            if not source:
                continue
            nums = _svg_numbers(source.group(1))
            pts = [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]
            if len(pts) > 1:
                strokes.append(pts)
    return strokes


def test_no_label_is_painted_over_by_a_later_dimension_line():
    """
    A label must be the last thing drawn where it sits.

    Masking the geometry out from behind the text closes only half the
    problem, because a mask clears what is painted BEFORE a label and
    the geometry always is. Dimension strokes are not: they used to be
    emitted per dimension, interleaved with the text, so the leader
    belonging to one dimension came down on top of another's number.
    Measured, ten labels were struck this way - three on the stepped
    shaft, and the datum letter on every geared part.

    That is invisible to both other detectors. The pair check compares
    text with text; the mask check compares text with geometry. A
    dimension line is neither.
    """
    import lib_techdraw

    output = os.path.join(_HERE, '_test_order')
    if not os.path.isdir(output):
        os.makedirs(output)
    try:
        import re

        complaints = []
        for part_id, spec in sorted(parts_catalog.CATALOG.items()):
            if not spec.get('drawing'):
                continue
            raw = [str(p['default']) for p in spec['params']]
            args, kwargs, values = parts_catalog.resolve_args(spec, raw)
            shape = parts_catalog.load_factory(spec)(*args, **kwargs)
            table = spec.get('data_table')
            dimensions = spec.get('dimensions')
            written = lib_techdraw.create_drawing(
                shape, part_id, values, output,
                table_rows=(parts_catalog.load_hook(table)(values)
                            if table else None),
                fits=spec.get('fits'), runout=spec.get('runout'),
                section=spec.get('section', False),
                hatch_limit=(parts_catalog.load_hook(spec['hatch_limit'])(values)
                             if spec.get('hatch_limit') else None),
                scheme=(parts_catalog.load_hook(dimensions)(
                            values, spec.get('fits'))
                        if dimensions else None))
            with open(written['svg'], 'r', encoding='utf-8') as handle:
                svg = handle.read()

            for match in re.finditer(r'<text ([^>]*)>([^<]*)</text>', svg):
                label = match.group(2)
                if not label.strip():
                    continue
                boxes = _text_boxes(match.group(0))
                if not boxes:
                    continue
                rect = boxes[0][:4]
                for pts in _annotation_strokes_after(svg, match.end()):
                    if any(_segment_enters(pts[i], pts[i + 1], rect)
                           for i in range(len(pts) - 1)):
                        complaints.append(
                            f"{part_id}: {label!r} is painted over by a "
                            f"dimension line drawn after it")
                        break

            for kind in ('svg', 'dxf'):
                os.remove(written[kind])

        if complaints:
            raise AssertionError(
                f"{len(complaints)} over-painted label(s):\n  "
                + '\n  '.join(complaints))
    finally:
        if os.path.isdir(output):
            for leftover in os.listdir(output):
                os.remove(os.path.join(output, leftover))
            os.rmdir(output)


def test_the_geometry_collision_detector_actually_sees_geometry():
    """
    Guard this guard too.

    The text-vs-text detector silently measured the wrong thing twice.
    This one has a fresh way to fail that the other never had: it parses
    the geometry back out of the SVG, so if the group pattern it looks
    for ever stops matching, it finds zero edges, reports zero
    collisions, and passes every sheet on the planet.

    So: a known transform, a known line straight through a known label,
    and the collision must be seen.
    """
    svg = (
        '<g transform="translate(50.0000,50.0000) scale(1.000000,-1.000000)">'
        '<line x1="-20" y1="0" x2="20" y2="0" /></g>'
        '<text x="50" y="51" font-size="3" text-anchor="middle">40</text>')

    geometry = _geometry_polylines(svg)
    if not geometry:
        raise AssertionError(
            "the geometry parser found no edges in a sheet that plainly "
            "has one - it would pass every drawing unread")

    # translate(50,50) scale(1,-1) puts the line on page y=50, running
    # x=30..70. The label's box is y 48..51, x about 47..53.
    box = _text_boxes(svg)[0][:4]
    pts = geometry[0]
    hit = any(_segment_enters(pts[i], pts[i + 1], box)
              for i in range(len(pts) - 1))
    if not hit:
        raise AssertionError(
            "a line drawn straight through a label was not detected - "
            "the geometry collision check is not checking anything")

    # And it must not fire on a label well clear of that same line.
    clear_box = (150.0, 20.0, 160.0, 23.0)
    if any(_segment_enters(pts[i], pts[i + 1], clear_box)
           for i in range(len(pts) - 1)):
        raise AssertionError(
            "the geometry collision check fires on a label nowhere near "
            "the geometry - it would demand masks everywhere")


def test_the_overlap_detector_actually_catches_overlaps():
    """
    Guard the guard.

    The overlap detector has silently failed twice - once measuring the
    wrong thing, once measuring it too thinly - and a detector nobody
    checks is a detector that quietly stops working. So feed it two boxes
    that plainly overlap and two that plainly do not, and confirm it says
    so. If this ever passes a real overlap, the whole clean-sheet
    guarantee above is worthless.
    """
    # A wide title over a dimension right beneath it, same as the V-belt
    # datum note over its "15": overlapping in both axes.
    svg_overlap = (
        '<text x="100" y="30" font-size="3" text-anchor="middle">'
        '⌀100 DATUM, 2× SPA</text>'
        '<text x="100" y="31" font-size="3" text-anchor="middle">15</text>')
    boxes = _text_boxes(svg_overlap)
    a, b = boxes[0], boxes[1]
    gap = ANNOTATION_MIN_GAP
    clear = (a[2] + gap <= b[0] or b[2] + gap <= a[0]
             or a[3] + gap <= b[1] or b[3] + gap <= a[1])
    if clear:
        raise AssertionError(
            "the detector reports two overlapping labels as clear - it is "
            "back to the state that let real overlaps ship")

    # Two labels a comfortable ten millimetres apart must read as clear.
    svg_clear = (
        '<text x="40" y="30" font-size="3">30</text>'
        '<text x="80" y="30" font-size="3">45</text>')
    boxes = _text_boxes(svg_clear)
    a, b = boxes[0], boxes[1]
    clear = (a[2] + gap <= b[0] or b[2] + gap <= a[0]
             or a[3] + gap <= b[1] or b[3] + gap <= a[1])
    if not clear:
        raise AssertionError(
            "the detector reports two well-separated labels as crowded - it "
            "will fire on every clean sheet and be turned off")

    # The per-glyph model must read a diameter-and-multiplication string
    # WIDER than a bare average would, which is the specific miss that
    # let the V-belt note through.
    wide = sum(_glyph_width(c, 3.0) for c in '⌀100 DATUM, 2× SPA')
    flat = len('⌀100 DATUM, 2× SPA') * 3.0 * 0.55
    if wide <= flat:
        raise AssertionError(
            "the per-glyph width is no fatter than the flat estimate it "
            "replaced - the underestimate that hid the collision is back")


def test_feature_marks_sit_outside_the_feature():
    """
    The roughness symbol and the datum triangle must not be drawn inside
    the bore they annotate.

    They both were. The roughness apex was placed at 0.7 of the radius -
    well inside the hole - and the datum triangle is drawn ABOVE its own
    tip, so anchoring the tip on the circle put the triangle inside too.
    On a keyed gear the pair landed on top of the keyway and each other.

    A mark inside the feature is not a small cosmetic matter: the whole
    point of putting a finish symbol on a surface rather than in the
    notes is to say WHICH surface, and one floating in the middle of a
    hole no longer says that.
    """
    import lib_techdraw
    import math
    import re

    output = os.path.join(_HERE, '_test_marks')
    if not os.path.isdir(output):
        os.makedirs(output)
    try:
        for part_id in ('spur_gear', 'flange', 'sprocket', 'timing_pulley'):
            spec = parts_catalog.get_part(part_id)
            args, kwargs, values = parts_catalog.resolve_args(
                spec, [str(p['default']) for p in spec['params']])
            shape = parts_catalog.load_factory(spec)(*args, **kwargs)
            table = spec.get('data_table')
            dimensions = spec.get('dimensions')
            written = lib_techdraw.create_drawing(
                shape, part_id, values, output,
                table_rows=(parts_catalog.load_hook(table)(values)
                            if table else None),
                fits=spec.get('fits'), runout=spec.get('runout'),
                section=spec.get('section', False),
                hatch_limit=(parts_catalog.load_hook(spec['hatch_limit'])(values)
                             if spec.get('hatch_limit') else None),
                scheme=(parts_catalog.load_hook(dimensions)(
                            values, spec.get('fits'))
                        if dimensions else None))
            with open(written['svg'], 'r', encoding='utf-8') as handle:
                svg = handle.read()

            # The axial view is the second placed group; its translate is
            # the bore centre, the bore being on the part's axis.
            groups = re.findall(r'translate\(([\d.-]+),([\d.-]+)\) '
                                r'scale\(([\d.-]+),', svg)
            if len(groups) < 2:
                raise AssertionError(f"{part_id}: no axial view on the sheet")
            centre_x, centre_y, scale = (float(v) for v in groups[1])
            bore = values.get('bore_diameter') or values.get('d_bore')
            radius = bore / 2.0 * abs(scale)

            # The APEX, not the text. The Ra label sits about 4 mm right
            # and 7 mm above the apex, so it clears a small bore even
            # when the symbol itself is sitting in the middle of the
            # hole - checking the text is why the first version of this
            # test passed against the very placement it was written for.
            #
            # _surface_finish draws a four-point path (left, apex, right,
            # end of tail) and tags it 'finish-mark'.
            #
            # This used to find the path by looking for a "Ra" text within
            # 400 characters of it. That worked only while the symbol and
            # its label were emitted next to each other, and broke the
            # moment labels were re-laid over the strokes to stop
            # dimension lines painting through them - the test then found
            # no marks at all and reported the bore as unmarked. A
            # proximity heuristic is not a way to identify an element.
            apexes = []
            for match in re.finditer(
                    r'<path class="finish-mark" '
                    r'd="M ([\d.-]+),([\d.-]+) L ([\d.-]+),([\d.-]+) '
                    r'L ([\d.-]+),([\d.-]+) L ([\d.-]+),([\d.-]+)" />', svg):
                apexes.append((float(match.group(3)), float(match.group(4))))
            if not apexes:
                raise AssertionError(
                    f"{part_id}: the bore carries a fit but no roughness mark")

            # ON the circle is correct - ISO 1302 puts the apex against
            # the surface it refers to - so only a symbol meaningfully
            # inside the hole is a fault. The flange's apex lands at
            # exactly its 13.3 mm bore radius.
            for x, y in apexes:
                distance = math.hypot(x - centre_x, y - centre_y)
                if distance < radius - 0.5:
                    raise AssertionError(
                        f"{part_id}: the roughness symbol sits {distance:.1f} mm "
                        f"from the centre of a {radius:.1f} mm bore - it is "
                        f"inside the hole it annotates, so it no longer says "
                        f"which surface it means")

            for kind in ('svg', 'dxf'):
                os.remove(written[kind])
    finally:
        if os.path.isdir(output):
            for leftover in os.listdir(output):
                os.remove(os.path.join(output, leftover))
            os.rmdir(output)


def test_datum_triangle_points_at_its_surface():
    """
    A datum triangle placed below a surface must point UP at it, with the
    lettered box hanging clear underneath.

    Drawn the default way round the triangle sits above its own tip, so
    anchoring it on the bottom of a circle puts the triangle inside.
    """
    import lib_techdraw
    import re

    tip_y = 100.0
    down = lib_techdraw._datum_label(50.0, tip_y, 'A', size=1.0, downward=True)
    up = lib_techdraw._datum_label(50.0, tip_y, 'A', size=1.0)

    def triangle_ys(fragment):
        pts = re.search(r'<polygon points="([^"]*)"', fragment).group(1)
        return [float(p.split(',')[1]) for p in pts.split()]

    # 'downward': every part of the triangle is at or BELOW the tip.
    if any(y < tip_y - 1e-9 for y in triangle_ys(down)):
        raise AssertionError(
            "a downward datum triangle still reaches above its tip, so it "
            "will be drawn inside the feature it points at")
    # and the default still behaves as it always did
    if not any(y < tip_y for y in triangle_ys(up)):
        raise AssertionError("the default datum triangle changed direction")

    # The box must not overlap the tip either.
    box_y = float(re.search(r'<rect[^>]*y="([\d.-]+)"', down).group(1))
    if box_y < tip_y:
        raise AssertionError(
            f"the datum box starts at {box_y} which is above the tip at "
            f"{tip_y} - it will sit over the feature")


def test_bore_is_dimensioned_on_the_section_not_across_the_teeth():
    """
    A geared part dimensions its bore on the section, across the axis -
    not as a leader on the axial view.

    The leader ran from the bore outward at 45 degrees straight through
    the tooth profile, crossing the pitch and root circles, where the
    reader lost it in the teeth. On the section the bore is a clean pair
    of walls. This checks the scheme puts it there, with its fit and its
    datum, and that nothing is leadered off the bore on the top view.
    """
    import drawing_schemes as ds
    import parts_catalog

    for part_id in ('spur_gear', 'helical_gear', 'sprocket', 'timing_pulley',
                    'v_belt_pulley'):
        spec = parts_catalog.get_part(part_id)
        _a, _k, values = parts_catalog.resolve_args(
            spec, [str(p['default']) for p in spec['params']])
        scheme = parts_catalog.load_hook(spec['dimensions'])(
            values, spec.get('fits'))

        bore = values.get('bore_diameter') or values.get('d_bore')
        # The bore must be an across-axis diameter on the FrontView
        # (the section), carrying the datum.
        bore_dims = [item for item in scheme
                     if item['kind'] == 'linear' and item.get('from_axis')
                     and item['view'] == 'FrontView'
                     and abs(item.get('diameter_value', 0) - bore) < 0.01]
        if not bore_dims:
            raise AssertionError(
                f"{part_id}: the bore is not dimensioned across the axis on "
                f"the section")
        if not any(item.get('datum') for item in bore_dims):
            raise AssertionError(
                f"{part_id}: the bore on the section carries no datum")

        # And nothing may dimension the bore as a circle on the top view,
        # which is where the crossing leader came from.
        top_bore = [item for item in scheme
                    if item['kind'] == 'diameter'
                    and item['view'] == 'TopView'
                    and abs(item['value'] - bore) < 0.01]
        if top_bore:
            raise AssertionError(
                f"{part_id}: the bore is back on the top view as a leader "
                f"that will cross the teeth")


def test_section_diameters_are_dimensioned_across_the_axis():
    """
    A diameter on a section is a distance between two flanks with the
    centreline between them, not a feature to be leadered at.

    The hub used to be a leader pointing at the corner where it meets the
    face, which says "this edge is 40" - not a measurable thing, and it
    reads as a diameter only if you already knew it was one.

    The span has to come off the AXIS rather than off half the view
    width. A sprocket's section is cut through a tooth gap and is 76 mm
    across on an 84 mm part, so those are not the same place, and a
    dimension built from the view's own edges would be wrong on exactly
    the parts that have a section worth dimensioning.
    """
    import lib_techdraw
    import re

    import drawing_schemes

    output = os.path.join(_HERE, '_test_axialdia')
    if not os.path.isdir(output):
        os.makedirs(output)
    try:
        for part_id in ('spur_gear', 'sprocket', 'timing_pulley'):
            spec = parts_catalog.get_part(part_id)
            args, kwargs, values = parts_catalog.resolve_args(
                spec, [str(p['default']) for p in spec['params']])
            shape = parts_catalog.load_factory(spec)(*args, **kwargs)

            # Structural check first, so this cannot be fooled by an
            # arrowhead landing at the right height by accident: the hub
            # must be a diameter measured from the axis, not a leader
            # note. A note is a 'note' kind; an across-axis diameter is a
            # 'linear' with from_axis set and a symmetric span.
            hub_dia = values['hub_diameter']
            scheme = parts_catalog.load_hook(spec['dimensions'])(
                values, spec.get('fits'))
            hub_dims = [item for item in scheme
                        if item['kind'] == 'linear' and item.get('from_axis')
                        and abs((item['end'] - item['start']) - hub_dia) < 0.01]
            if not hub_dims:
                raise AssertionError(
                    f"{part_id}: the hub is not a diameter across the axis - "
                    f"it is back to being a leader at a corner")
            item = hub_dims[0]
            if abs(item['start'] + item['end']) > 1e-9:
                raise AssertionError(
                    f"{part_id}: the hub diameter runs {item['start']}..."
                    f"{item['end']}, which is not symmetric about the axis")
            table = spec.get('data_table')
            dimensions = spec.get('dimensions')
            written = lib_techdraw.create_drawing(
                shape, part_id, values, output,
                table_rows=(parts_catalog.load_hook(table)(values)
                            if table else None),
                fits=spec.get('fits'), runout=spec.get('runout'),
                section=spec.get('section', False),
                hatch_limit=(parts_catalog.load_hook(spec['hatch_limit'])(values)
                             if spec.get('hatch_limit') else None),
                scheme=(parts_catalog.load_hook(dimensions)(
                            values, spec.get('fits'))
                        if dimensions else None))
            with open(written['svg'], 'r', encoding='utf-8') as handle:
                svg = handle.read()

            hub = values['hub_diameter']
            scale_label = written['scale']
            scale = {'1:1': 1.0, '1:1.5': 1 / 1.5, '1:2': 0.5,
                     '1.5:1': 1.5, '2:1': 2.0}[scale_label]

            label = '⌀' + drawing_schemes_format(hub)
            found = [(float(x), float(y)) for x, y, t in re.findall(
                r'<text x="([\d.-]+)" y="([\d.-]+)"[^>]*>([^<]*)</text>', svg)
                if t.strip() == label]
            if not found:
                raise AssertionError(
                    f"{part_id}: no {label!r} on the sheet - the hub lost its "
                    f"diameter")
            text_x, text_y = found[0]

            # Its two arrowheads sit on the dimension line, 1.2 mm below
            # the value.
            arrows = sorted(
                float(m.group(1)) for m in re.finditer(
                    r'<polygon points="([\d.-]+),([\d.-]+)', svg)
                if abs(float(m.group(2)) - (text_y + 1.2)) < 0.3)
            if len(arrows) < 2:
                raise AssertionError(
                    f"{part_id}: {label} has fewer than two arrowheads, so it "
                    f"is a leader and not a diameter across the axis")

            span = arrows[-1] - arrows[0]
            if abs(span - hub * scale) > 0.3:
                raise AssertionError(
                    f"{part_id}: the hub dimension spans {span:.2f} mm at "
                    f"{scale_label}, but {hub:g} mm of hub is {hub * scale:.2f}")

            # Symmetric about the value, which sits on the centreline.
            midpoint = (arrows[0] + arrows[-1]) / 2.0
            if abs(midpoint - text_x) > 0.3:
                raise AssertionError(
                    f"{part_id}: the dimension is centred at {midpoint:.2f} but "
                    f"its value sits at {text_x:.2f} - it is not measured from "
                    f"the axis")

            for kind in ('svg', 'dxf'):
                os.remove(written[kind])
    finally:
        if os.path.isdir(output):
            for leftover in os.listdir(output):
                os.remove(os.path.join(output, leftover))
            os.rmdir(output)


def test_v_belt_pulley_is_cut_to_its_datum_diameter():
    """
    The solid must match the groove table it was derived from, checked
    against closed-form geometry rather than against itself.

    A revolved trapezoid has an exact volume by Pappus, so a groove cut
    to the wrong depth, angle or width shows up as a volume that does not
    reconcile - which is the only way to catch a groove that is valid,
    plausible and the wrong shape.
    """
    import math

    spec = parts_catalog.get_part('v_belt_pulley')
    args, kwargs, values = parts_catalog.resolve_args(
        spec, [str(p['default']) for p in spec['params']])
    shape = parts_catalog.load_factory(spec)(*args, **kwargs)

    if not shape.isValid():
        raise AssertionError("the pulley is not a valid solid")

    # It is drawn over its OUTSIDE diameter, which stands proud of the
    # datum diameter it is specified by.
    outside = values['outside_diameter']
    if abs(shape.BoundBox.XLength - outside) > 0.05:
        raise AssertionError(
            f"the pulley measures {shape.BoundBox.XLength:.2f} across but its "
            f"outside diameter is {outside:.2f}")
    if abs(outside - values['datum_diameter']) < 1e-6:
        raise AssertionError(
            "outside and datum diameter are equal - the pulley is being "
            "built to its datum diameter, which is not a surface")

    expected_width = standards.v_belt_pulley_width(values['profile'],
                                                   values['grooves'])
    if abs(values['face_width'] - expected_width) > 1e-9:
        raise AssertionError(
            f"face width {values['face_width']} does not match the "
            f"{values['grooves']}-groove spacing, which gives {expected_width}")

    # Closed form: body plus hub, less bore, keyway and the grooves.
    half = math.tan(math.radians(values['groove_angle'] / 2.0))
    top = values['datum_width'] + 2 * values['above_datum'] * half
    root = values['datum_width'] - 2 * values['below_datum'] * half
    radial = (outside - values['root_diameter']) / 2.0
    area = (top + root) / 2.0 * radial
    centroid = radial / 3.0 * (2 * top + root) / (top + root)
    groove_volume = area * 2 * math.pi * (values['root_diameter'] / 2.0 + centroid)

    total_length = values['face_width'] + values['hub_length']
    predicted = (math.pi * (outside / 2.0) ** 2 * values['face_width']
                 + math.pi * (values['hub_diameter'] / 2.0) ** 2 * values['hub_length']
                 - math.pi * (values['bore_diameter'] / 2.0) ** 2 * total_length
                 - values['keyway_width'] * values['keyway_depth'] * total_length
                 - values['grooves'] * groove_volume)

    error = abs(predicted - shape.Volume) / shape.Volume
    if error > 0.005:
        raise AssertionError(
            f"the pulley measures {shape.Volume:.0f} mm3 against a predicted "
            f"{predicted:.0f} ({100 * error:.2f}% out) - a groove is not the "
            f"shape the table says")

    # The keyway comes from DIN 6885 now, not from two numbers typed in.
    key = standards.parallel_key(values['bore_diameter'])
    if (values['keyway_width'], values['keyway_depth']) != (key['width'],
                                                            key['hub_depth']):
        raise AssertionError(
            f"the keyway is {values['keyway_width']}x{values['keyway_depth']} "
            f"where DIN 6885 gives {key['width']}x{key['hub_depth']}")


def test_front_and_top_views_share_a_vertical_axis():
    """
    In first-angle projection the top view sits directly below the front
    view, and a reader projects features straight down from one to the
    other - so the two have to line up on a common vertical centreline.

    They drifted a couple of millimetres apart, because the margin that
    shifts a view sideways was bigger on whichever view stacked more
    dimensions. The fix reserves the left and bottom of each view
    separately and shares only the left between the two; this checks the
    result on the real sheet, by comparing where each view's geometry is
    centred on the page.
    """
    import lib_techdraw
    import re

    output = os.path.join(_HERE, '_test_axis')
    if not os.path.isdir(output):
        os.makedirs(output)
    try:
        for part_id, spec in sorted(parts_catalog.CATALOG.items()):
            if not spec.get('drawing'):
                continue
            args, kwargs, values = parts_catalog.resolve_args(
                spec, [str(p['default']) for p in spec['params']])
            shape = parts_catalog.load_factory(spec)(*args, **kwargs)
            table = spec.get('data_table')
            dimensions = spec.get('dimensions')
            written = lib_techdraw.create_drawing(
                shape, part_id, values, output,
                table_rows=(parts_catalog.load_hook(table)(values)
                            if table else None),
                fits=spec.get('fits'), runout=spec.get('runout'),
                section=spec.get('section', False),
                hatch_limit=(parts_catalog.load_hook(spec['hatch_limit'])(values)
                             if spec.get('hatch_limit') else None),
                scheme=(parts_catalog.load_hook(dimensions)(
                            values, spec.get('fits'))
                        if dimensions else None))
            with open(written['svg'], 'r', encoding='utf-8') as handle:
                svg = handle.read()

            # The first two placed groups are the front and top views.
            groups = re.findall(
                r'<g transform="translate\(([\d.-]+),([\d.-]+)\) '
                r'scale\(([\d.-]+),(-[\d.-]+)\)">(.*?)</g>\s*<g>', svg, re.S)
            if len(groups) < 2:
                raise AssertionError(f"{part_id}: fewer than two views placed")

            centres = []
            for tx, ty, sx, sy, body in groups[:2]:
                tx, sx = float(tx), float(sx)
                xs = [tx + sx * float(a) for a, _b in
                      re.findall(r'[ML] ?(-?[\d.]+),(-?[\d.]+)', body)]
                xs += [tx + sx * float(a) for a, _b in
                       re.findall(r'<circle cx="(-?[\d.]+)"', body) if False]
                if not xs:
                    centres.append(None)
                    continue
                centres.append((min(xs) + max(xs)) / 2.0)

            front_c, top_c = centres
            if front_c is None or top_c is None:
                continue
            if abs(front_c - top_c) > 0.5:
                raise AssertionError(
                    f"{part_id}: the front view is centred at x={front_c:.2f} "
                    f"and the top view at x={top_c:.2f} - they are "
                    f"{abs(front_c - top_c):.2f} mm out of vertical alignment")

            for kind in ('svg', 'dxf'):
                os.remove(written[kind])
    finally:
        if os.path.isdir(output):
            for leftover in os.listdir(output):
                os.remove(os.path.join(output, leftover))
            os.rmdir(output)


def test_the_front_view_is_not_mirrored():
    """
    The front view must put model +Z up the page and +X to the right.

    It did neither: the direction was (0,-1,0), which measures out as +X
    right and +Z DOWN - not either of the two views a viewer can
    physically stand in, but a mirror image. Every unsectioned part came
    out upside down. A pillow block stood on its bearing boss with its
    mounting foot in the air, and a flanged shaft's 2 mm flange
    dimension pointed at the far end of the shaft: right number, wrong
    feature.

    Deliberately asymmetric in BOTH axes, because that is exactly what
    the earlier checks lacked. The axis probe used a box and the
    placement probe used the catalog shaft, whose steps are 30/45/30 -
    neither can tell one end of a part from the other, so both were
    perfectly happy with a mirrored view.
    """
    import lib_techdraw

    # Fat at LOW z and LOW x, thin at HIGH z. One fused solid.
    fat = Part.makeCylinder(20, 10)
    thin = Part.makeCylinder(4, 90, FreeCAD.Vector(0, 0, 10))
    shape = fat.fuse(thin).removeSplitter()
    if shape.ShapeType == 'Compound':
        shape = shape.Solids[0]

    doc = FreeCAD.newDocument('mirror_check')
    try:
        obj = doc.addObject('Part::Feature', 'P')
        obj.Shape = shape
        doc.recompute()
        template = lib_techdraw._default_template()
        tpl = doc.addObject('TechDraw::DrawSVGTemplate', 'T')
        tpl.Template = template.replace(os.sep, '/')
        page = doc.addObject('TechDraw::DrawPage', 'Pg')
        page.Template = tpl

        # The same direction create_drawing uses for its front view.
        front = None
        for name, direction in (('FrontView', FreeCAD.Vector(0, 1, 0)),):
            front = doc.addObject('TechDraw::DrawViewPart', name)
            front.Source = [obj]
            front.Direction = direction
            page.addView(front)
        doc.recompute()

        boxes = [edge.BoundBox for edge in front.getVisibleEdges()]
        if not boxes:
            raise AssertionError("the probe shape projected no edges")

        # The 40 mm disc sits at z = 0..10; the 8 mm rod above it.
        disc_v = [(b.YMin + b.YMax) / 2.0 for b in boxes if b.XLength > 30]
        rod_v = [(b.YMin + b.YMax) / 2.0 for b in boxes if 7 < b.XLength < 9]
        if not disc_v or not rod_v:
            raise AssertionError(
                "could not tell the disc from the rod in the projection")

        if sum(disc_v) / len(disc_v) >= sum(rod_v) / len(rod_v):
            raise AssertionError(
                "the z=0 end projects ABOVE the z=100 end - the front view "
                "is mirrored, and every unsectioned part will be drawn "
                "upside down with its dimensions on the wrong features")
    finally:
        FreeCAD.closeDocument(doc.Name)

    # And the direction create_drawing actually ships must be that one.
    import inspect
    source = inspect.getsource(lib_techdraw.create_drawing)
    if "('FrontView', FreeCAD.Vector(0, 1, 0))" not in source:
        raise AssertionError(
            "create_drawing no longer uses the front view direction this "
            "test verified")


def test_a_part_is_drawn_the_way_up_it_is_built():
    """
    An asymmetric catalog part must render with its z=0 end at the
    bottom of the front view.

    Checked on the real sheet rather than on a probe shape, because the
    fault only showed up once a part with a distinguishable top and
    bottom was drawn - and the catalog has several.
    """
    import lib_techdraw
    import re

    output = os.path.join(_HERE, '_test_upright')
    if not os.path.isdir(output):
        os.makedirs(output)
    try:
        # part -> (model z where it is WIDE, total model height)
        cases = {
            'flanged_shaft': (1.0, 62.0),     # 40 dia flange at z=0..2
            'pillow_block': (7.5, 87.0),      # 130 long foot at z=0..15
        }
        for part_id, (wide_z, total) in cases.items():
            spec = parts_catalog.get_part(part_id)
            args, kwargs, values = parts_catalog.resolve_args(
                spec, [str(p['default']) for p in spec['params']])
            shape = parts_catalog.load_factory(spec)(*args, **kwargs)
            dimensions = spec.get('dimensions')
            written = lib_techdraw.create_drawing(
                shape, part_id, values, output,
                fits=spec.get('fits'),
                section=spec.get('section', False),
                scheme=(parts_catalog.load_hook(dimensions)(
                            values, spec.get('fits'))
                        if dimensions else None))
            with open(written['svg'], 'r', encoding='utf-8') as handle:
                svg = handle.read()

            group = re.search(
                r'<g transform="translate\(([\d.-]+),([\d.-]+)\) '
                r'scale\(([\d.-]+),(-[\d.-]+)\)">(.*?)</g>\s*<g>', svg, re.S)
            tx, ty, sx, sy = (float(v) for v in group.groups()[:4])
            points = [(tx + sx * float(a), ty + sy * float(b)) for a, b in
                      re.findall(r'[ML] ?(-?[\d.]+),(-?[\d.]+)', group.group(5))]
            if not points:
                raise AssertionError(f"{part_id}: no geometry in the front view")

            ys = [p[1] for p in points]
            top, bottom = min(ys), max(ys)

            def width(low, high):
                xs = [p[0] for p in points if low <= p[1] <= high]
                return (max(xs) - min(xs)) if xs else 0.0

            third = (bottom - top) / 3.0
            if width(bottom - third, bottom) <= width(top, top + third):
                raise AssertionError(
                    f"{part_id}: the wide end (model z={wide_z}) is not at the "
                    f"bottom of the front view - the part is drawn upside down")

            for kind in ('svg', 'dxf'):
                os.remove(written[kind])
    finally:
        if os.path.isdir(output):
            for leftover in os.listdir(output):
                os.remove(os.path.join(output, leftover))
            os.rmdir(output)


def test_dimension_tables_have_exactly_one_home():
    """
    lib_fasteners used to keep its own copy of the metric thread table
    and the DIN 912 table.

    Two copies of a dimension table is one copy too many, and the second
    one was in a module that imports FreeCAD - so nothing running in
    LabVIEW's interpreter could read it, the drawing schemes included.
    They are the same objects now, which is what stops them drifting.
    """
    import lib_fasteners
    import standards

    if lib_fasteners.METRIC_THREADS is not standards.METRIC_THREADS:
        raise AssertionError(
            "lib_fasteners has its own METRIC_THREADS again - two copies "
            "of a dimension table will disagree eventually")
    if lib_fasteners.SOCKET_HEAD_SCREWS is not standards.SOCKET_HEAD_SCREWS:
        raise AssertionError(
            "lib_fasteners has its own SOCKET_HEAD_SCREWS again")

    # And the accessor agrees with the raw table it wraps.
    screw = standards.socket_head_screw('M8')
    raw = standards.SOCKET_HEAD_SCREWS['M8']
    if (screw['diameter'], screw['head_diameter'], screw['head_height'],
            screw['socket_across_flats']) != raw:
        raise AssertionError(
            f"socket_head_screw('M8') disagrees with the table: "
            f"{screw} against {raw}")


def test_fastener_schemes_state_what_a_bolt_is_ordered_by():
    """
    A fastener is ordered by its thread and its length under the head, so
    those are what its drawing has to carry - plus the spanner or key
    size, which is the other thing somebody needs before they can fit it.
    """
    import drawing_schemes as ds
    import parts_catalog
    import standards

    def scheme_for(part_id):
        spec = parts_catalog.get_part(part_id)
        _a, _k, values = parts_catalog.resolve_args(
            spec, [str(p['default']) for p in spec['params']])
        hook = parts_catalog.load_hook(spec['dimensions'])
        return hook(values, spec.get('fits')), values, spec

    # Hex bolt: length under the head is a dimension of its own, not
    # something read off an overall minus a head height.
    scheme, values, _spec = scheme_for('hex_bolt')
    thread = standards.metric_thread(values['thread_size'])
    texts = [item['text'] for item in scheme]
    if ds.format_value(values['bolt_length']) not in texts:
        raise AssertionError(
            f"hex bolt does not state its length under the head: {texts}")
    if f"{ds.format_value(thread['across_flats'])} A/F" not in texts:
        raise AssertionError(f"hex bolt does not state its A/F: {texts}")
    if not any(t.startswith('M') and '×' in t for t in texts):
        raise AssertionError(f"hex bolt has no thread callout: {texts}")

    # The chain has to add up on all three.
    for part_id in ('hex_bolt', 'socket_screw', 'precision_shoulder_screw'):
        scheme, values, _spec = scheme_for(part_id)
        # FrontView only: the axial chain lives there. The hex bolt also
        # puts its across-flats up the left of the AXIAL view, and
        # sweeping that into the chain made it add up to 48.3 on a
        # 35.3 mm bolt.
        chain = [i for i in scheme if i['kind'] == 'linear'
                 and i['view'] == 'FrontView'
                 and i['edge'] == 'left' and i['axis'] == 'v']
        overall = [i for i in scheme if i['kind'] == 'linear'
                   and i['view'] == 'FrontView'
                   and i['edge'] == 'right' and i['axis'] == 'v']
        if not overall:
            raise AssertionError(f"{part_id} states no overall length")
        walked = sum(i['end'] - i['start'] for i in chain)
        stated = overall[0]['end'] - overall[0]['start']
        if abs(walked - stated) > 1e-9:
            raise AssertionError(
                f"{part_id}: chain adds up to {walked} but the overall "
                f"says {stated}")

    # The shoulder screw leaves its thread designation to the catalog's
    # thread_note, which carries the 6g class. Restating it bare would be
    # the weaker of two callouts for the same feature.
    scheme, values, spec = scheme_for('precision_shoulder_screw')
    texts = [item['text'] for item in scheme]
    if spec.get('thread_note') and any(
            t.startswith('M') and '×' in t for t in texts):
        raise AssertionError(
            f"shoulder screw repeats its thread callout without the class "
            f"that thread_note already gives: {texts}")
    # It must state the shoulder - the point of the part - and now WITH
    # its fit. A part titled "precision" whose defining surface carried
    # only the general tolerance was the reviewer's fair complaint;
    # ISO 7379 holds the shoulder to f9, so the dimension has to show it.
    shoulder_fit = spec.get('fits', {}).get('ds')
    if not shoulder_fit:
        raise AssertionError(
            "the precision shoulder screw declares no fit on its shoulder")
    wanted = f"⌀{ds.format_value(values['ds'])} {shoulder_fit}"
    if wanted not in texts:
        raise AssertionError(
            f"shoulder screw does not dimension its shoulder with its fit "
            f"({wanted!r}): {texts}")


def test_flange_bolt_circle_has_a_centreline():
    """
    A bolt pattern needs the chain-dash circle it is spaced on.

    The holes each get a centre cross already, but nothing drew the
    circle through them - it is a construction circle with no edge in the
    geometry - so a reader could not see the four holes lie on a circle
    or read the PCD off the view.
    """
    import lib_techdraw
    import re

    output = os.path.join(_HERE, '_test_pcd')
    if not os.path.isdir(output):
        os.makedirs(output)
    try:
        spec = parts_catalog.get_part('flange')
        args, kwargs, values = parts_catalog.resolve_args(
            spec, [str(p['default']) for p in spec['params']])
        shape = parts_catalog.load_factory(spec)(*args, **kwargs)
        written = lib_techdraw.create_drawing(
            shape, 'flange', values, output, fits=spec.get('fits'),
            section=spec.get('section', False),
            scheme=parts_catalog.load_hook(spec['dimensions'])(
                values, spec.get('fits')))
        with open(written['svg'], 'r', encoding='utf-8') as handle:
            svg = handle.read()

        circles = re.findall(
            r'stroke-dasharray="' + re.escape(lib_techdraw.DASH_CENTRE)
            + r'"><circle cx="[\d.-]+" cy="[\d.-]+" r="([\d.-]+)"', svg)
        if not circles:
            raise AssertionError(
                "the flange has no chain-dash bolt-circle centreline")

        scale = {'1:1.5': 1 / 1.5}[written['scale']]
        expected = values['bolt_circle_diameter'] / 2.0 * scale
        if not any(abs(float(r) - expected) < 0.2 for r in circles):
            raise AssertionError(
                f"the bolt-circle centreline radius is {circles}, expected "
                f"{expected:.2f} mm for a {values['bolt_circle_diameter']:g} "
                f"PCD at {written['scale']}")

        # It has to be a chain-dash line, not a plain continuous one -
        # a solid circle at the PCD reads as a real edge of the part.
        for kind in ('svg', 'dxf'):
            os.remove(written[kind])
    finally:
        if os.path.isdir(output):
            for leftover in os.listdir(output):
                os.remove(os.path.join(output, leftover))
            os.rmdir(output)


def test_runout_always_has_a_datum_to_point_at():
    """
    Every part declaring a runout must letter the feature it is called
    against.

    The generic pass lettered fitted bores by itself, so this held for
    free until schemes turned that pass off. A scheme that forgets it
    leaves a control frame reading "runout 0.05 to A" on a sheet with no
    A anywhere - a tolerance with its subject missing, on a drawing that
    otherwise looks complete.
    """
    import parts_catalog

    for part_id, spec in sorted(parts_catalog.CATALOG.items()):
        if not spec.get('runout') or not spec.get('dimensions'):
            continue
        _a, _k, values = parts_catalog.resolve_args(
            spec, [str(p['default']) for p in spec['params']])
        scheme = parts_catalog.load_hook(spec['dimensions'])(
            values, spec.get('fits'))
        lettered = [item for item in scheme if item.get('datum')]
        if not lettered:
            raise AssertionError(
                f"{part_id} declares runout {spec['runout']} but its scheme "
                f"letters no datum")


def test_transmission_schemes_leave_cutting_data_to_the_table():
    """
    A gear drawing states what a machinist turns and bores. What the
    hobber needs - module, tooth count, pressure angle, pitch and root
    diameters - is cutting data and belongs in the table, because you
    cannot put a dimension arrow on "module 2".

    Also checks the keyway is stated once and not twice. keyway_rows
    already puts it in the table, with its P9 class and the over-bore
    distance a slip gauge can actually reach; a leader repeating it as a
    bare depth would be both duplicated and the weaker of the two.
    """
    import parts_catalog
    import standards

    for part_id in ('spur_gear', 'helical_gear', 'sprocket', 'timing_pulley'):
        spec = parts_catalog.get_part(part_id)
        _a, _k, values = parts_catalog.resolve_args(
            spec, [str(p['default']) for p in spec['params']])
        scheme = parts_catalog.load_hook(spec['dimensions'])(
            values, spec.get('fits'))
        texts = ' | '.join(item['text'] for item in scheme)

        # The pitch and root diameters are the table's business. Not
        # every part has both - a timing pulley states a groove depth
        # where a gear states a root diameter - so whichever it has are
        # the ones checked, and it must have at least one.
        table = dict(parts_catalog.load_hook(spec['data_table'])(values))
        present = [row for row in ('Pitch dia', 'Root dia') if row in table]
        if not present:
            raise AssertionError(
                f"{part_id}: table carries neither pitch nor root diameter")
        for row in present:
            if table[row] in texts:
                raise AssertionError(
                    f"{part_id} dimensions {row} ({table[row]}) on the view; "
                    f"it belongs in the table only: {texts}")

        # The keyway is stated in the table, so not again on the view.
        if standards.keyway_rows(values) and 'DIN 6885' in texts:
            raise AssertionError(
                f"{part_id} repeats its keyway as a leader when the table "
                f"already carries it: {texts}")

        # But the bore and the outside diameter ARE the view's business.
        bore = values.get('bore_diameter')
        if f"⌀{drawing_schemes_format(bore)}" not in texts:
            raise AssertionError(f"{part_id} does not dimension its bore: {texts}")


def drawing_schemes_format(value):
    import drawing_schemes
    return drawing_schemes.format_value(value)


def test_scheme_lengths_match_the_projected_part():
    """
    Every axial dimension a scheme states must agree with the projection
    it is drawn on.

    This is the check that catches an arithmetic slip in a scheme, and it
    caught a real one: a timing pulley's bottom flange is built at
    z = -flange_thickness, so its view starts a millimetre below the belt
    face. Measuring the belt width from the view minimum stated it as 14
    on a 15 mm pulley - a plausible number, on a valid drawing, that was
    simply wrong.
    """
    import lib_techdraw
    import parts_catalog

    output = os.path.join(_HERE, '_test_axial')
    if not os.path.isdir(output):
        os.makedirs(output)
    try:
        for part_id, spec in sorted(parts_catalog.CATALOG.items()):
            if not spec.get('dimensions'):
                continue
            args, kwargs, values = parts_catalog.resolve_args(
                spec, [str(p['default']) for p in spec['params']])
            shape = parts_catalog.load_factory(spec)(*args, **kwargs)
            scheme = parts_catalog.load_hook(spec['dimensions'])(
                values, spec.get('fits'))

            doc = FreeCAD.newDocument('axial')
            try:
                obj = doc.addObject('Part::Feature', 'P')
                obj.Shape = shape
                doc.recompute()
                template = lib_techdraw._default_template()
                tpl = doc.addObject('TechDraw::DrawSVGTemplate', 'T')
                tpl.Template = template.replace(os.sep, '/')
                page = doc.addObject('TechDraw::DrawPage', 'Pg')
                page.Template = tpl
                view = doc.addObject('TechDraw::DrawViewPart', 'FrontView')
                view.Source = [obj]
                view.Direction = FreeCAD.Vector(0, -1, 0)
                page.addView(view)
                doc.recompute()
                measured = lib_techdraw._measure(view)[1]
            finally:
                FreeCAD.closeDocument(doc.Name)

            axial = [item for item in scheme
                     if item['kind'] == 'linear'
                     and item['view'] == 'FrontView'
                     and item['axis'] == 'v']
            if not axial:
                continue

            # Nothing may reach past the end of the part, and the
            # outermost dimension must reach exactly to it.
            furthest = max(item['end'] for item in axial)
            if furthest > measured + 0.05:
                raise AssertionError(
                    f"{part_id}: a dimension ends at {furthest:.3f} on a part "
                    f"that projects {measured:.3f} long")
            if abs(furthest - measured) > 0.05:
                raise AssertionError(
                    f"{part_id}: the axial dimensions reach {furthest:.3f} but "
                    f"the part projects {measured:.3f} - something is missing "
                    f"or measured from the wrong end")
            for item in axial:
                if item['start'] < -0.05:
                    raise AssertionError(
                        f"{part_id}: a dimension starts at {item['start']:.3f}, "
                        f"before the part begins")
    finally:
        if os.path.isdir(output):
            for leftover in os.listdir(output):
                os.remove(os.path.join(output, leftover))
            os.rmdir(output)


def test_scheme_depth_drives_the_margin():
    """
    Only the two margin edges count toward the reservation, and the
    larger of them wins rather than their sum.

    Dimensions on the top and right go into the gap between views, which
    is not what the margin pays for. And the reservation is one figure
    taken off both the left and the bottom of the cell, so two up the
    left plus one along the bottom needs room for two, not for three -
    over-reserving costs drawing area, which costs scale.
    """
    import drawing_schemes as ds

    scheme = [
        ds.linear('FrontView', 'v', 0.0, 30.0),
        ds.linear('FrontView', 'v', 30.0, 70.0),
        ds.linear('FrontView', 'u', 0.0, 25.0),
        ds.linear('FrontView', 'v', 0.0, 105.0, edge='right'),
        ds.linear('TopView', 'u', 0.0, 40.0),
        ds.diameter('TopView', 20.0),
    ]
    depth = ds.depth_by_view(scheme)

    # Front: two on the left, one on the bottom, so the deepest edge is
    # two. The 'right' one and the diameter are not on a margin at all.
    if depth.get('FrontView') != 2:
        raise AssertionError(f"front depth is {depth.get('FrontView')}, want 2")
    if depth.get('TopView') != 1:
        raise AssertionError(f"top depth is {depth.get('TopView')}, want 1")

    # Four stacked on one edge does need room for four.
    deep = [ds.linear('FrontView', 'v', float(n), float(n + 1))
            for n in range(4)]
    if ds.depth_by_view(deep).get('FrontView') != 4:
        raise AssertionError("four dimensions on one edge should reserve four")


def test_a_scheme_actually_reaches_the_sheet():
    """
    Drive a scheme end to end and check the numbers land where asked.

    No catalog part declares a scheme yet, so without this the whole
    render path ships unexercised.
    """
    import drawing_schemes as ds
    import lib_techdraw
    import parts_catalog

    output = os.path.join(_HERE, '_test_scheme')
    if not os.path.isdir(output):
        os.makedirs(output)
    try:
        spec = parts_catalog.get_part('stepped_shaft')
        args, kwargs, values = parts_catalog.resolve_args(
            spec, [str(p['default']) for p in spec['params']])
        shape = parts_catalog.load_factory(spec)(*args, **kwargs)

        total = values['step1_length'] + values['step2_length'] + values['step3_length']
        scheme = [
            ds.linear('FrontView', 'v', 0.0, values['step1_length']),
            ds.linear('FrontView', 'v', 0.0, total, edge='right'),
            ds.diameter('TopView', values['step1_diameter'], fit='k6'),
            ds.note('FrontView', 0.0, 0.0, 'TEST NOTE'),
        ]

        written = lib_techdraw.create_drawing(
            shape, 'stepped_shaft', values, output,
            fits=spec.get('fits'), scheme=scheme)
        with open(written['svg'], 'r', encoding='utf-8') as handle:
            svg = handle.read()

        found = _dimension_texts(svg)
        wanted = ds.format_value(values['step1_length'])
        if wanted not in found:
            raise AssertionError(
                f"the scheme's {wanted!r} is not on the sheet; found {found}")
        if 'TEST NOTE' not in svg:
            raise AssertionError("the scheme's leader note never rendered")

        # The generic pass must NOT also run: two passes would restate
        # the same diameters in different places with nothing keeping
        # them in agreement.
        overall_height = lib_techdraw._format_dimension(total)
        generic_only = [t for t in found if t == overall_height]
        if len(generic_only) > 1:
            raise AssertionError(
                f"{overall_height!r} appears {len(generic_only)} times - "
                f"the generic pass ran alongside the scheme")

        # A scheme naming a feature that is not on that view has to say
        # so on the sheet rather than dropping it.
        blind = [ds.diameter('TopView', 999.0)]
        written_blind = lib_techdraw.create_drawing(
            shape, 'stepped_shaft', values, output, scheme=blind)
        with open(written_blind['svg'], 'r', encoding='utf-8') as handle:
            blind_svg = handle.read()
        if 'not placed' not in blind_svg:
            raise AssertionError(
                "a dimension that could not be placed vanished silently")

        for kind in ('svg', 'dxf'):
            for result in (written, written_blind):
                if os.path.exists(result[kind]):
                    os.remove(result[kind])
    finally:
        if os.path.isdir(output):
            for leftover in os.listdir(output):
                os.remove(os.path.join(output, leftover))
            os.rmdir(output)


def test_schemes_module_is_freecad_free():
    """
    drawing_schemes has to load in LabVIEW's interpreter, which has no
    FreeCAD - same rule as standards, parts_catalog, labview_api, paths.
    """
    import drawing_schemes
    source_path = drawing_schemes.__file__.replace('.pyc', '.py')
    with open(source_path, 'r', encoding='utf-8') as handle:
        for number, line in enumerate(handle, start=1):
            stripped = line.strip()
            # Only real import statements - the module docstring says the
            # words "import FreeCAD" while explaining the rule, and a
            # substring search flags its own documentation.
            if not (stripped.startswith('import ')
                    or stripped.startswith('from ')):
                continue
            for banned in ('FreeCAD', 'Part', 'TechDraw', 'Mesh'):
                if (stripped.startswith(f'import {banned}')
                        or stripped.startswith(f'from {banned}')):
                    raise AssertionError(
                        f"drawing_schemes.py:{number} imports {banned}: "
                        f"{stripped!r} - it will not load under LabVIEW")


def test_margin_still_matches_the_single_line_one():
    """
    _margin_for(1) must come out at exactly DIM_MARGIN.

    This is the guard on the whole per-view-margin refactor. Layout used
    to reserve a fixed margin on every view; now it reserves whatever the
    part's dimension scheme asks for. If the one-line case drifts off
    DIM_MARGIN the scale changes on all sixteen existing sheets at once,
    and nothing else in the suite would say why. The two are tied
    together deliberately: DIM_MARGIN is what an undimensioned view
    reserves, and it has to equal what one dimension line actually needs.
    """
    import lib_techdraw

    one = lib_techdraw._margin_for(1)
    if abs(one - lib_techdraw.DIM_MARGIN) > 1e-9:
        raise AssertionError(
            f"_margin_for(1) is {one}, but DIM_MARGIN is "
            f"{lib_techdraw.DIM_MARGIN} - every existing sheet just moved")

    if lib_techdraw._margin_for(0) != 0.0:
        raise AssertionError("a view with no dimensions should reserve nothing")

    # Each further line has to actually buy room, or a stacked chain
    # writes over the cell edge.
    previous = one
    for depth in (2, 3, 4, 5):
        current = lib_techdraw._margin_for(depth)
        if current <= previous:
            raise AssertionError(
                f"margin for depth {depth} ({current}) did not grow past "
                f"depth {depth - 1} ({previous})")
        previous = current


def test_view_frame_maps_model_coordinates_onto_the_page():
    """
    The frame is what lets a dimension point at a feature rather than at
    an extent, so its mapping has to be right in both axes - including
    the Y flip, which is the one that fails silently by drawing an
    upside-down but entirely plausible-looking sheet.
    """
    import lib_techdraw

    cell = (0.0, 0.0, 100.0, 100.0)
    measurement = (10.0, 20.0, 3.0, 7.0)      # w, h, centre x, centre y
    frame = lib_techdraw._ViewFrame(measurement, cell, scale=2.0)

    # The model centre must land on the drawing area's centre.
    middle = lib_techdraw._area_centre(cell)
    if abs(frame.x(3.0) - middle[0]) > 1e-9 or abs(frame.y(7.0) - middle[1]) > 1e-9:
        raise AssertionError("the model centre does not map to the cell centre")

    # +1 mm of model X is +scale mm of page X.
    if abs(frame.x(4.0) - (frame.x(3.0) + 2.0)) > 1e-9:
        raise AssertionError("X is not scaled correctly")

    # +1 mm of model Y is MINUS scale mm of page Y: TechDraw projects
    # with Y up, SVG runs it down.
    if abs(frame.y(8.0) - (frame.y(7.0) - 2.0)) > 1e-9:
        raise AssertionError("Y is not flipped - the view will come out mirrored")

    # The edges have to agree with the mapping, not be computed a second
    # independent way.
    if abs(frame.right - frame.left - 20.0) > 1e-9:
        raise AssertionError("frame width is not width * scale")
    if abs(frame.bottom - frame.top - 40.0) > 1e-9:
        raise AssertionError("frame height is not height * scale")


def test_stacked_dimensions_step_clear_of_each_other():
    """
    Two dimensions on the same edge must not land on the same line.

    Overlapping dimension lines are the classic failure of automatic
    dimensioning: the numbers are all correct and the drawing is
    unreadable.
    """
    import lib_techdraw

    cell = (0.0, 0.0, 100.0, 100.0)
    frame = lib_techdraw._ViewFrame((10.0, 20.0, 0.0, 0.0), cell, scale=2.0)
    stack = lib_techdraw._DimensionStack(frame)

    first = stack.next('bottom')
    second = stack.next('bottom')
    if abs(second - first - lib_techdraw.DIM_STEP) > 1e-9:
        raise AssertionError(
            f"second bottom dimension is {second - first} from the first, "
            f"expected {lib_techdraw.DIM_STEP}")

    # The first line keeps sitting where it always did.
    if abs(first - (frame.bottom + lib_techdraw.DIM_FIRST)) > 1e-9:
        raise AssertionError("the first dimension line moved")

    # Each edge counts separately, and each grows AWAY from the geometry.
    if stack.next('left') >= frame.left:
        raise AssertionError("a left dimension landed on or inside the view")
    if stack.next('top') >= frame.top:
        raise AssertionError("a top dimension landed on or inside the view")
    if stack.next('right') <= frame.right:
        raise AssertionError("a right dimension landed on or inside the view")

    # reach has to cover the text too, otherwise the layout reserves
    # room for the lines and the numbers hang off the end of the cell.
    if stack.reach('bottom') < (second - frame.bottom):
        raise AssertionError("reach does not cover the outermost line")
    if stack.reach('right') <= 0.0:
        raise AssertionError("an edge that was used reports no reach")


def test_narrow_dimensions_put_their_arrows_outside():
    """
    A feature too small to fit two arrowheads and a number between its
    extension lines gets them outside, pointing in (ISO 129-1).

    None of the sixteen catalog parts currently triggers this at the
    scales they are drawn to, so it is exercised directly - otherwise the
    branch ships untested and fails the first time somebody dimensions a
    2 mm chamfer or a groove width.
    """
    import re
    import lib_techdraw

    narrow = lib_techdraw._horizontal_dimension(10.0, 13.0, 20.0, 25.0, '3')
    wide = lib_techdraw._horizontal_dimension(10.0, 40.0, 20.0, 25.0, '30')

    if 'text-anchor="middle"' not in wide:
        raise AssertionError("a roomy dimension should centre its value")
    if 'text-anchor="start"' not in narrow:
        raise AssertionError(
            "a narrow dimension should put its value off to the side, "
            "not squeeze it between two arrowheads")

    # Both still carry exactly two arrowheads - outside placement moves
    # them, it does not drop one.
    if narrow.count('<polygon') != 2:
        raise AssertionError(
            f"narrow dimension has {narrow.count('<polygon')} arrowheads, "
            f"expected 2")

    # The dimension line has to run PAST both extension lines so the
    # arrows have something to sit on.
    span = re.search(r'M (-?[\d.]+),25\.000 L (-?[\d.]+),25\.000', narrow)
    if not span:
        raise AssertionError("no dimension line found in the narrow case")
    start, end = float(span.group(1)), float(span.group(2))
    if start >= 10.0 or end <= 13.0:
        raise AssertionError(
            f"narrow dimension line runs {start}..{end}, which does not "
            f"extend past the 10..13 feature it measures")

    # The vertical case takes the same branch.
    tall = lib_techdraw._vertical_dimension(10.0, 40.0, 20.0, 15.0, '30')
    short = lib_techdraw._vertical_dimension(10.0, 13.0, 20.0, 15.0, '3')
    if 'text-anchor="start"' not in short:
        raise AssertionError("a short vertical dimension kept its value inside")
    if short.count('<polygon') != 2:
        raise AssertionError("short vertical dimension lost an arrowhead")
    if 'text-anchor="middle"' not in tall:
        raise AssertionError("a roomy vertical dimension should centre its value")


def test_the_isometric_is_only_dropped_when_it_buys_something():
    """
    The merged column is WIDER, not taller, so it only helps a part whose
    scale is limited by its width.

    The first rule here counted dimensions - three stacked lines meant
    drop the isometric - and that was wrong. A stepped shaft is 25 across
    and 105 long: deep enough in dimensions to trip any such threshold,
    and it gains nothing whatever from extra width. It was losing its
    pictorial view and getting the same 1:1.5 in return.
    """
    import lib_techdraw

    tall = {'FrontView': (25.0, 105.0, 0.0, 0.0),
            'TopView': (25.0, 25.0, 0.0, 0.0)}
    # Wide AND short, so the scale is bound by width - which is the only
    # thing the wider merged column relaxes. An earlier fixture had a
    # 120 mm-tall top view, so it was height-bound in the split column
    # and the wider column bought it nothing; that tested nothing.
    wide = {'FrontView': (250.0, 12.0, 0.0, 0.0),
            'TopView': (250.0, 45.0, 0.0, 0.0)}
    margins = {'FrontView': lib_techdraw._margin_for(1),
               'TopView': lib_techdraw._margin_for(1)}

    def scales(measurements):
        out = []
        for dense in (False, True):
            cells = lib_techdraw._layout_cells(measurements, False,
                                               margins, dense=dense)
            out.append(lib_techdraw._fit_scale(measurements, cells, margins)[0])
        return out

    tall_normal, tall_dense = scales(tall)
    if tall_dense > tall_normal * 1.001:
        raise AssertionError(
            "a tall narrow part gained scale from the wider column - "
            "the fixture no longer represents the case this guards")

    wide_normal, wide_dense = scales(wide)
    if wide_dense <= wide_normal * 1.001:
        raise AssertionError(
            f"a wide flat part gained nothing from the merged column "
            f"({wide_normal} -> {wide_dense}) - dense mode is doing nothing")


def test_turned_part_schemes_state_their_defining_dimensions():
    """
    The three simpler turned parts, each against what its own drawing has
    to carry to be makeable.
    """
    import drawing_schemes as ds
    import parts_catalog
    import standards

    def scheme_for(part_id):
        spec = parts_catalog.get_part(part_id)
        _a, _k, values = parts_catalog.resolve_args(
            spec, [str(p['default']) for p in spec['params']])
        hook = parts_catalog.load_hook(spec['dimensions'])
        return hook(values, spec.get('fits')), values

    # A washer is two diameters and a thickness - and each exactly once.
    scheme, values = scheme_for('spacer')
    texts = [item['text'] for item in scheme]
    for wanted in (ds.format_value(values['thickness']),
                   '⌀' + ds.format_value(values['outer_diameter']),
                   '⌀' + ds.format_value(values['inner_diameter'])):
        if texts.count(wanted) != 1:
            raise AssertionError(
                f"spacer states {wanted!r} {texts.count(wanted)} times, "
                f"want exactly once: {texts}")

    # A bearing carries its three mounting dimensions and nothing else -
    # the rest is the manufacturer's business and lives in the table.
    scheme, values = scheme_for('ball_bearing')
    bearing = standards.ball_bearing(str(values['designation']).strip())
    texts = [item['text'] for item in scheme]
    for wanted in (ds.format_value(bearing['width']),
                   '⌀' + ds.format_value(bearing['outside']),
                   '⌀' + ds.format_value(bearing['bore'])):
        if wanted not in texts:
            raise AssertionError(f"bearing is missing {wanted!r}: {texts}")
    if len(scheme) != 3:
        raise AssertionError(
            f"a bearing drawing should carry three dimensions, not "
            f"{len(scheme)}: {texts}")

    # The flanged shaft's two lengths must add up to its overall.
    scheme, values = scheme_for('flanged_shaft')
    lengths = [item for item in scheme if item['kind'] == 'linear']
    chain = [i for i in lengths if i['edge'] == 'left']
    overall = [i for i in lengths if i['edge'] == 'right']
    if not overall:
        raise AssertionError("the flanged shaft states no overall length")
    walked = sum(i['end'] - i['start'] for i in chain)
    stated = overall[0]['end'] - overall[0]['start']
    if abs(walked - stated) > 1e-9:
        raise AssertionError(
            f"flanged shaft chain adds up to {walked} but the overall "
            f"says {stated}")


def test_dense_layout_trades_the_isometric_for_room():
    """
    A heavily dimensioned part gives up the pictorial view and takes its
    column. The isometric is the one thing on the sheet nobody measures
    off, so it is what should go when the dimensions need the space.
    """
    import lib_techdraw

    measurements = {
        'FrontView': (60.0, 20.0, 0.0, 0.0),
        'TopView': (60.0, 60.0, 0.0, 0.0),
    }
    normal = lib_techdraw._layout_cells(measurements)
    dense = lib_techdraw._layout_cells(measurements, dense=True)

    if 'IsoView' not in normal:
        raise AssertionError("the normal layout should still place an isometric")
    if 'IsoView' in dense:
        raise AssertionError("a dense layout should not place an isometric")

    normal_w = normal['FrontView'][2]
    dense_w = dense['FrontView'][2]
    if dense_w <= normal_w:
        raise AssertionError(
            f"dense front view is {dense_w} wide against the normal "
            f"{normal_w} - it did not gain the isometric's column")

    # With a cutting-data table on the sheet the wide column has to stop
    # short of it rather than run underneath.
    dense_table = lib_techdraw._layout_cells(measurements, with_table=True,
                                             dense=True)
    right_edge = dense_table['FrontView'][0] + dense_table['FrontView'][2]
    if right_edge > lib_techdraw.TABLE_BOX[0]:
        raise AssertionError(
            f"dense view reaches x={right_edge}, running into the data "
            f"table at x={lib_techdraw.TABLE_BOX[0]}")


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
    test_gear_derive_hook_catches_it_first,
    test_gear_keyway_comes_from_the_standard,
    test_helical_gear_works_in_the_transverse_plane,
    test_shaft_derive_hook,
    test_pulley_groove_solves_back_to_its_inputs,
    test_pulley_land_guard,
    test_pulley_derive_hook_catches_it_first,
    test_sprocket_arcs_are_tangent,
    test_sprocket_dimensions_follow_iso_606,
    test_sprocket_flank_radius_barely_moves_with_tooth_count,
    test_sprocket_derive_hook_catches_it_first,
    test_v_belt_grooves_follow_iso_4183,
    test_v_belt_derive_hook_catches_it_first,
    test_scheme_descriptors_validate,
    test_dimension_values_keep_their_decimals,
    test_shaft_scheme_states_what_a_turner_needs,
    test_fastener_schemes_state_what_a_bolt_is_ordered_by,
    test_runout_always_has_a_datum_to_point_at,
    test_transmission_schemes_leave_cutting_data_to_the_table,
    test_scheme_depth_drives_the_margin,
    test_schemes_module_is_freecad_free,
    test_drawing_can_be_switched_off,
    test_drawing_view_url_points_at_the_sheet,
    test_labview_api_front_panel_extras,
    test_async_generation_control_is_stateless,
    test_save_model_copies_to_a_chosen_name,
    test_mass_needs_a_known_material,
    test_keyed_parts_state_their_keyway,
    test_solid_shafts_are_not_sectioned,
]

GEOMETRY_TESTS = [
    test_vector_helpers_do_not_mutate,
    test_hex_prism,
    test_bolt_circle,
    test_obround_slot,
    test_keyway_from_standard,
    test_chamfer_tool,
    test_involute_flank,
    test_socket_screw_recess_is_fully_cut,
    test_finish_returns_a_solid,
    test_involute_gear_across_tooth_counts,
    test_helical_gear_twists_by_its_helix_angle,
    test_involute_gear_dimensions,
    test_involute_gear_tooth_count,
    test_involute_gear_rejects_bad_geometry,
    test_shaft_keyway_floor_is_at_din_6885_t1,
    test_shaft_dimensions,
    test_shaft_retaining_groove_matches_din_471,
    test_shaft_rejects_impossible_features,
    test_shaft_transition_styles_both_build,
    test_pulley_pld_is_applied_to_the_solid,
    test_pulley_tooth_count_and_depth,
    test_pulley_flange_styles,
    test_pulley_rejects_bad_geometry,
    test_sprocket_duplex_spacing,
    test_sprocket_rejects_bad_geometry,
    test_a_scheme_actually_reaches_the_sheet,
    test_scheme_lengths_match_the_projected_part,
    test_margin_still_matches_the_single_line_one,
    test_view_frame_maps_model_coordinates_onto_the_page,
    test_stacked_dimensions_step_clear_of_each_other,
    test_narrow_dimensions_put_their_arrows_outside,
    test_dense_layout_trades_the_isometric_for_room,
    test_the_isometric_is_only_dropped_when_it_buys_something,
    test_turned_part_schemes_state_their_defining_dimensions,
    test_no_two_annotations_are_printed_on_top_of_each_other,
    test_the_overlap_detector_actually_catches_overlaps,
    test_text_on_the_drawing_is_masked_out_from_behind,
    test_no_label_is_painted_over_by_a_later_dimension_line,
    test_the_geometry_collision_detector_actually_sees_geometry,
    test_feature_marks_sit_outside_the_feature,
    test_datum_triangle_points_at_its_surface,
    test_bore_is_dimensioned_on_the_section_not_across_the_teeth,
    test_section_diameters_are_dimensioned_across_the_axis,
    test_v_belt_pulley_is_cut_to_its_datum_diameter,
    test_flange_bolt_circle_has_a_centreline,
    test_front_and_top_views_share_a_vertical_axis,
    test_the_front_view_is_not_mirrored,
    test_a_part_is_drawn_the_way_up_it_is_built,
    test_dimension_tables_have_exactly_one_home,
    test_drawings_never_import_the_gui,
    test_drawing_writes_svg_and_dxf,
    test_drawing_views_stay_inside_their_cells,
    test_drawing_carries_its_standards_annotation,
    test_hidden_lines_are_shown_but_not_when_they_smear,
    test_dimensions_are_the_controlling_ones,
    test_washer_is_built_to_its_stated_diameters,
    test_dimensions_stay_on_the_sheet,
    test_views_fill_the_sheet,
    test_hatch_never_fills_a_void,
    test_section_cuts_through_the_middle_of_the_part,
    test_teeth_are_not_hatched,
    test_bearing_stays_several_bodies,
    test_bearing_section_follows_convention,
    test_toothed_sections_come_out_symmetric,
    test_section_always_cuts_through_a_tooth,
    test_annotation_stays_out_of_the_title_block,
    test_roughness_symbols_are_in_proportion,
    test_no_floating_marks_in_the_notes_box,
    test_section_cuts_exactly_where_it_should,
    test_section_is_hatched_and_labelled,
    test_hatch_leaves_holes_empty,
    test_mating_features_carry_their_fit,
    test_functional_surfaces_and_runout,
    test_title_block_is_filled_in,
    test_every_drawing_part_actually_draws,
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
