"""
Add a part with no LabVIEW edit: write the geometry function in a lib_*.py
module, then add a CATALOG entry. LabVIEW rebuilds its combo boxes and
parameter guide from labview_api at startup, so it shows up on the next run.
"""

import importlib

CONFIG_VERSION = 1

# Display order of the LabVIEW "Category" combo box. An unlisted category is
# appended under its own heading, so a typo shows in the UI instead of vanishing.
CATEGORY_ORDER = [
    'Fasteners',
    'Shafts & Flanges',
    'Gears & Pulleys',
    'Enclosures',
]


def _f(name, label, default, unit='mm', minimum=0.01, maximum=10000.0):
    """Float parameter."""
    return {'name': name, 'label': label, 'type': 'float', 'unit': unit,
            'default': default, 'min': minimum, 'max': maximum, 'options': []}


def _i(name, label, default, unit='', minimum=1, maximum=1000):
    """Integer parameter."""
    return {'name': name, 'label': label, 'type': 'int', 'unit': unit,
            'default': default, 'min': minimum, 'max': maximum, 'options': []}


def _e(name, label, default, options, unit=''):
    """Enumerated (text) parameter - e.g. a thread size like 'M8'."""
    return {'name': name, 'label': label, 'type': 'enum', 'unit': unit,
            'default': default, 'min': 0.0, 'max': 0.0, 'options': list(options)}


METRIC_SIZES = ['M4', 'M5', 'M6', 'M8', 'M10']


# Every entry:
#   label       - name shown in the LabVIEW part combo box
#   category    - must appear in CATEGORY_ORDER
#   factory     - "module:function", resolved lazily so plain CPython imports
#                 this file without FreeCAD present
#   sharp       - True -> export via MeshPart (crisp edges); False ->
#                 shape.exportStl (smoother on curved parts)
#   drawing     - True -> also attempt a TechDraw PDF for this part
#   thread_note - optional str.format template over the params, printed on drawing
#   derive      - optional "module:function" expanding the few UI params into the
#                 full geometry-function args (see resolve_args). Lets a part offer
#                 a designation ('08B', 'HTD5M') plus a few dims, not 25 raw numbers.
#                 MUST live in a FreeCAD-free module (standards.py): it also runs in
#                 labview_api.validate under LabVIEW's Python, where FreeCAD is absent.
#   section     - True -> front view drawn as a longitudinal SECTION through the axis,
#                 hatched, so internal bores/keyways/recesses read off the cut face
#                 (drafting practice for rotational parts). Cut plane is XZ, so only
#                 suits a Z-axis part: a pillow block's bore runs along Y and would be
#                 sliced across, hence no section there. A solid shaft is never
#                 sectioned lengthwise (same convention that leaves teeth/keys/bolts
#                 unhatched) - shown as an outside view, keyway and groove visible anyway.
#   hatch_limit - optional "module:function" giving the radius section hatching stops
#                 at. Teeth are never sectioned, so on a toothed part it returns the
#                 root radius: teeth still drawn, just unhatched.
#   fits        - optional {param name: ISO 286 class}. A dimension from that param is
#                 drawn with the class appended (bore_diameter H7 -> "20 H7"). General
#                 tolerances don't apply to mating features, so anything locating
#                 another part needs one.
#   runout      - optional ISO 1101 circular runout allowance (mm) for working surfaces
#                 about the bore axis. A gear cut true but bored off centre runs out.
#   data_table  - optional "module:function" returning [(label, value)] for the
#                 cutting-data table. A gear/sprocket needs one: you cannot put a
#                 dimension arrow on "module 2".
#   deflection  - optional (linear, angular) STL mesh override. Omitted -> core_tools
#                 default. Coarsen on high tooth counts or the 3D preview crawls.
#   params      - ordered list; index i here IS index i of the LabVIEW
#                 "Measurements" array
CATALOG = {
    'hex_bolt': {
        'label': 'Hex Bolt',
        'category': 'Fasteners',
        'factory': 'lib_fasteners:create_hex_bolt',
        'dimensions': 'drawing_schemes:dimension_hex_bolt',
        'sharp': True,
        'drawing': True,
        'params': [
            _e('thread_size', 'Thread size', 'M8', METRIC_SIZES),
            _f('bolt_length', 'Bolt length', 30.0),
        ],
    },
    'socket_screw': {
        'label': 'Socket Head Cap Screw (DIN 912)',
        'category': 'Fasteners',
        'factory': 'lib_fasteners:create_socket_head_screw',
        'dimensions': 'drawing_schemes:dimension_socket_screw',
        'sharp': True,
        'drawing': True,
        'params': [
            _e('thread_size', 'Thread size', 'M8', METRIC_SIZES),
            _f('screw_length', 'Screw length', 30.0),
        ],
    },
    'precision_shoulder_screw': {
        'label': 'Precision Shoulder Screw (ISO 7379)',
        'category': 'Fasteners',
        'factory': 'lib_fasteners:create_precision_shoulder_screw',
        'dimensions': 'drawing_schemes:dimension_precision_shoulder_screw',
        'data_table': 'standards:shoulder_screw_drawing_data',
        'sharp': True,
        'drawing': True,
        'thread_note': 'M{d:g} - 6g',
        # The shoulder is the ground guiding surface the part exists for, so it takes
        # a running fit, not the general tolerance. ISO 7379 holds it to f9 (Ganter,
        # Kipp, Misumi). Shoulder LENGTH stays on the general tolerance: ISO 7379
        # tolerances it but not to a citable band, and inventing one states a number
        # nobody can stand behind.
        'fits': {'ds': 'f9'},
        'params': [
            _f('d', 'Thread diameter', 6.0),
            _f('b', 'Thread length', 11.0),
            _f('ds', 'Shoulder diameter', 8.0),
            _f('l', 'Shoulder length', 20.0),
            _f('dk', 'Head diameter', 13.0),
            _f('k', 'Head height', 5.5),
            _f('s', 'Hex socket across flats', 4.0),
            _f('t', 'Hex socket depth', 2.5),
            _f('r1', 'Undercut radius', 0.25),
            _f('g1', 'Undercut width under head', 0.5),
            _f('g2', 'Thread undercut length', 1.5),
            _f('chamf', 'End chamfer', 0.75),
        ],
    },
    'spacer': {
        'label': 'Spacer / Washer',
        'category': 'Fasteners',
        'factory': 'lib_fasteners:create_washer',
        'dimensions': 'drawing_schemes:dimension_spacer',
        'sharp': False,
        'drawing': True,
        'section': True,
        'params': [
            _f('inner_diameter', 'Inner diameter', 8.4),
            _f('outer_diameter', 'Outer diameter', 16.0),
            _f('thickness', 'Thickness', 1.6),
        ],
    },
    'flanged_shaft': {
        'label': 'Shaft with Flange',
        'category': 'Shafts & Flanges',
        'factory': 'lib_fasteners:create_flanged_shaft',
        'dimensions': 'drawing_schemes:dimension_flanged_shaft',
        'sharp': False,
        'drawing': True,
        # The shaft is the locating feature (enters a bore/bearing/bush), so no
        # general tolerance: ISO 2768-m at 16 mm is +/-0.2, wider than most bearing
        # seats allow. h7 (not tighter) because it is GENERIC: h7 is the unit-shaft
        # basis, so a designer picking the mating bore (H7/K7/P7) gets any fit without
        # this part knowing which.
        'fits': {'shaft_radius': 'h7'},
        'params': [
            _f('flange_radius', 'Flange radius', 20.0),
            _f('shaft_radius', 'Shaft radius', 8.0),
            _f('shaft_height', 'Shaft height', 60.0),
        ],
    },
    'stepped_shaft': {
        'label': 'Stepped Transmission Shaft',
        'category': 'Shafts & Flanges',
        'factory': 'lib_shafts:create_stepped_shaft',
        'derive': 'standards:derive_stepped_shaft',
        # sharp=True here is for mesh control, not edges: exportStl ignores its
        # tolerance and turns this shaft into a 5.5 MB STL. See core_tools.
        'sharp': True,
        'deflection': (0.05, 0.3),
        'drawing': True,
        'fits': {'step1_diameter': 'k6', 'step2_diameter': 'h6', 'step3_diameter': 'k6'},
        'dimensions': 'drawing_schemes:dimension_stepped_shaft',
        'data_table': 'standards:shaft_drawing_data',
        'params': [
            # Steps run from z=0 upward; diameter 0 ends the shaft, letting a flat
            # array carry a variable step count. Defaults are a typical small gearbox
            # shaft: bearing seat, gear seat, bearing seat.
            _f('step1_diameter', 'Step 1 diameter', 20.0, minimum=0.0),
            _f('step1_length', 'Step 1 length', 30.0, minimum=0.0),
            _f('step2_diameter', 'Step 2 diameter', 25.0, minimum=0.0),
            _f('step2_length', 'Step 2 length', 45.0, minimum=0.0),
            _f('step3_diameter', 'Step 3 diameter', 20.0, minimum=0.0),
            _f('step3_length', 'Step 3 length', 30.0, minimum=0.0),
            _f('step4_diameter', 'Step 4 diameter (0 = unused)', 0.0, minimum=0.0),
            _f('step4_length', 'Step 4 length', 0.0, minimum=0.0),
            _f('step5_diameter', 'Step 5 diameter (0 = unused)', 0.0, minimum=0.0),
            _f('step5_length', 'Step 5 length', 0.0, minimum=0.0),
            _e('transition_style', 'Shoulder relief', 'fillet',
               ['fillet', 'chamfer']),
            _f('transition_size', 'Shoulder relief size', 1.0),
            _f('end_chamfer', 'End chamfer', 1.0),
            _i('keyway_step', 'Keyway on step (0 = none)', 2,
               minimum=0, maximum=5),
            _f('keyway_length', 'Keyway length', 30.0, minimum=0.0),
            _i('circlip_step', 'Retaining ring groove on step (0 = none)', 1,
               minimum=0, maximum=5),
            _e('centre_holes', 'DIN 332 centre holes', 'yes', ['yes', 'no']),
        ],
    },
    'ball_bearing': {
        'label': 'Deep Groove Ball Bearing (DIN 625)',
        'category': 'Shafts & Flanges',
        'factory': 'lib_bearings:create_ball_bearing',
        'dimensions': 'drawing_schemes:dimension_ball_bearing',
        'derive': 'standards:derive_ball_bearing',
        'sharp': True,
        'deflection': (0.02, 0.15),
        'drawing': True,
        'section': True,
        'data_table': 'standards:bearing_drawing_data',
        'params': [
            _e('designation', 'Bearing', '6205',
               ['6000', '6001', '6002', '6003', '6004', '6005', '6006',
                '6007', '6008', '6200', '6201', '6202', '6203', '6204',
                '6205', '6206', '6207', '6208', '6300', '6301', '6302',
                '6303', '6304', '6305', '6306', '6307', '6308', '6310']),
            _e('shields', 'Closure', 'open', ['open', 'zz', '2rs']),
            _f('clearance', 'Extra ball clearance', 0.0, minimum=0.0,
               maximum=2.0),
        ],
    },
    'flange': {
        'label': 'Circular Flange',
        'category': 'Shafts & Flanges',
        'factory': 'lib_flanges:create_circular_flange',
        'dimensions': 'drawing_schemes:dimension_flange',
        'sharp': True,
        'drawing': True,
        'section': True,
        'fits': {'bore_diameter': 'H8'},
        'params': [
            _f('outer_diameter', 'Outer diameter', 100.0),
            _f('bore_diameter', 'Bore diameter', 40.0),
            _f('thickness', 'Thickness', 10.0),
            _f('bolt_circle_diameter', 'Bolt circle diameter (PCD)', 75.0),
            _f('bolt_hole_diameter', 'Bolt hole diameter', 9.0),
            _i('num_bolts', 'Number of bolts', 4, maximum=100),
        ],
    },
    'pillow_block': {
        'label': 'Pillow Block Bearing Housing',
        'category': 'Shafts & Flanges',
        'factory': 'lib_flanges:create_pillow_block',
        'dimensions': 'drawing_schemes:dimension_pillow_block',
        'sharp': True,
        'drawing': True,
        'fits': {'bore_diameter': 'H7'},
        'params': [
            _f('bore_diameter', 'Bearing seat bore (bearing OD)', 52.0),
            _f('boss_diameter', 'Body outer diameter', 78.0),
            _f('center_height', 'Shaft centre height', 48.0),
            _f('housing_width', 'Housing width (along shaft)', 34.0),
            _f('base_length', 'Base length', 130.0),
            _f('base_thickness', 'Base thickness', 15.0),
            _f('pillar_width', 'Pillar width', 56.0),
            _f('bolt_hole_diameter', 'Mounting hole diameter', 13.0),
            _f('bolt_spacing', 'Mounting hole spacing', 95.0),
            _f('bolt_slot_length', 'Mounting slot length', 18.0),
        ],
    },
    'l_bracket': {
        'label': 'L-Bracket',
        'category': 'Enclosures',
        'factory': 'lib_fasteners:create_l_bracket',
        'dimensions': 'drawing_schemes:dimension_l_bracket',
        'sharp': True,
        'drawing': True,
        'params': [
            _f('length', 'Length', 60.0),
            _f('width', 'Width', 40.0),
            _f('height', 'Height', 60.0),
            _f('thickness', 'Thickness', 5.0),
        ],
    },
    'housing': {
        'label': 'Box Housing',
        'category': 'Enclosures',
        'factory': 'lib_fasteners:create_box_housing',
        'dimensions': 'drawing_schemes:dimension_housing',
        'sharp': True,
        'drawing': True,
        'section': True,
        'params': [
            _f('outer_length', 'Outer length', 80.0),
            _f('outer_width', 'Outer width', 60.0),
            _f('total_height', 'Total height', 40.0),
            _f('wall_thickness', 'Wall thickness', 4.0),
        ],
    },
    'spur_gear': {
        'label': 'Involute Spur Gear (ISO 53)',
        'category': 'Gears & Pulleys',
        'factory': 'lib_gears:create_involute_spur_gear',
        'dimensions': 'drawing_schemes:dimension_spur_gear',
        'derive': 'standards:derive_spur_gear',
        'sharp': True,
        'drawing': True,
        'section': True,
        'hatch_limit': 'standards:gear_hatch_radius',
        'runout': '0.05',
        'fits': {'bore_diameter': 'H7'},
        'data_table': 'standards:gear_drawing_data',
        # Involute flanks are curved, so the sharp default meshes them finely - a high
        # tooth count runs to megabytes and the 3D preview crawls. Keeps a 100-tooth
        # gear small.
        'deflection': (0.02, 0.15),
        'params': [
            _f('module', 'Module (tooth size)', 2.0),
            _i('num_teeth', 'Number of teeth', 24, minimum=6, maximum=200),
            _f('face_width', 'Face width', 10.0),
            _f('bore_diameter', 'Bore diameter', 10.0),
            _f('hub_diameter', 'Hub diameter (0 = none)', 20.0, minimum=0.0),
            _f('hub_length', 'Hub protrusion', 8.0, minimum=0.0),
            _f('pressure_angle', 'Pressure angle', 20.0, unit='deg',
               minimum=10.0, maximum=30.0),
            _f('profile_shift', 'Profile shift x (modules)', 0.0,
               unit='', minimum=-1.0, maximum=1.0),
            _i('lightening_holes', 'Lightening holes (0 = none)', 0,
               minimum=0, maximum=24),
        ],
    },
    'helical_gear': {
        'label': 'Involute Helical Gear (ISO 53)',
        'category': 'Gears & Pulleys',
        'factory': 'lib_gears:create_helical_gear',
        'dimensions': 'drawing_schemes:dimension_helical_gear',
        'derive': 'standards:derive_helical_gear',
        'sharp': True,
        'deflection': (0.02, 0.15),
        'drawing': True,
        'section': True,
        'hatch_limit': 'standards:helical_gear_hatch_radius',
        'runout': '0.05',
        'fits': {'bore_diameter': 'H7'},
        'data_table': 'standards:helical_gear_drawing_data',
        'params': [
            _f('normal_module', 'Normal module mn', 2.0),
            _i('num_teeth', 'Number of teeth', 24, minimum=6, maximum=200),
            _f('helix_angle', 'Helix angle', 20.0, unit='deg',
               minimum=0.0, maximum=44.0),
            _e('hand', 'Hand', 'right', ['right', 'left']),
            _f('face_width', 'Face width', 20.0),
            _f('bore_diameter', 'Bore diameter', 12.0),
            _f('hub_diameter', 'Hub diameter (0 = none)', 24.0, minimum=0.0),
            _f('hub_length', 'Hub protrusion', 8.0, minimum=0.0),
            _f('pressure_angle', 'Normal pressure angle', 20.0, unit='deg',
               minimum=10.0, maximum=30.0),
            _f('profile_shift', 'Profile shift x (modules)', 0.0,
               unit='', minimum=-1.0, maximum=1.0),
            _i('lightening_holes', 'Lightening holes (0 = none)', 0,
               minimum=0, maximum=24),
        ],
    },
    'timing_pulley': {
        'label': 'Timing Belt Pulley (HTD / GT / T)',
        'category': 'Gears & Pulleys',
        'factory': 'lib_gears:create_timing_pulley',
        'dimensions': 'drawing_schemes:dimension_timing_pulley',
        'derive': 'standards:derive_timing_pulley',
        # sharp=True for the mesh control, not the edges - see core_tools.
        'sharp': True,
        'deflection': (0.02, 0.15),
        'drawing': True,
        'section': True,
        'hatch_limit': 'standards:pulley_hatch_radius',
        'runout': '0.05',
        'fits': {'bore_diameter': 'H7'},
        'data_table': 'standards:pulley_drawing_data',
        'params': [
            _e('profile', 'Belt profile', 'HTD5M',
               ['GT2', 'HTD3M', 'HTD5M', 'HTD8M', 'T5', 'T10']),
            _i('teeth', 'Number of teeth', 20, minimum=6, maximum=200),
            _f('belt_width', 'Belt width', 15.0),
            _f('bore_diameter', 'Bore diameter', 8.0),
            _f('hub_diameter', 'Hub diameter (0 = none)', 22.0, minimum=0.0),
            _f('hub_length', 'Hub protrusion', 10.0, minimum=0.0),
            _e('flange_style', 'Flanges', 'both', ['both', 'one', 'none']),
        ],
    },
    'sprocket': {
        'label': 'Roller Chain Sprocket (ISO 606)',
        'category': 'Gears & Pulleys',
        'factory': 'lib_sprockets:create_sprocket',
        'dimensions': 'drawing_schemes:dimension_sprocket',
        'derive': 'standards:derive_sprocket',
        # sharp=True for the mesh control, not the edges - see core_tools.
        'sharp': True,
        'deflection': (0.02, 0.15),
        'drawing': True,
        'section': True,
        'hatch_limit': 'standards:sprocket_hatch_radius',
        'runout': '0.08',
        'fits': {'bore_diameter': 'H7'},
        'data_table': 'standards:sprocket_drawing_data',
        'params': [
            _e('chain', 'Chain size', '08B',
               ['05B', '06B', '08B', '10B', '12B', '16B', '20B',
                '35', '40', '50', '60']),
            _i('teeth', 'Number of teeth', 19, minimum=7, maximum=240),
            _i('strands', 'Strands (1 = simplex, 2 = duplex)', 1,
               minimum=1, maximum=2),
            _f('bore_diameter', 'Bore diameter', 20.0),
            _f('hub_diameter', 'Hub diameter (0 = none)', 40.0, minimum=0.0),
            _f('hub_length', 'Hub protrusion', 15.0, minimum=0.0),
        ],
    },
    'v_belt_pulley': {
        'label': 'V-Belt Pulley (ISO 4183)',
        'category': 'Gears & Pulleys',
        'factory': 'lib_gears:create_v_belt_pulley',
        'derive': 'standards:derive_v_belt_pulley',
        'dimensions': 'drawing_schemes:dimension_v_belt_pulley',
        'data_table': 'standards:v_belt_drawing_data',
        'sharp': False,
        'drawing': True,
        'section': True,
        'runout': '0.05',
        'fits': {'bore_diameter': 'H7'},
        'params': [
            # Datum diameter, not outside: the datum line is where the belt's neutral
            # layer runs, so it sets the drive ratio and is what a pulley is ordered by.
            _e('profile', 'Belt section', 'SPA',
               ['SPZ', 'SPA', 'SPB', 'SPC', 'Z', 'A', 'B', 'C']),
            _f('datum_diameter', 'Datum (pitch) diameter dw', 100.0),
            _i('grooves', 'Number of grooves', 2, minimum=1, maximum=12),
            _f('bore_diameter', 'Bore diameter', 20.0),
            _f('hub_diameter', 'Hub diameter (0 = none)', 40.0, minimum=0.0),
            _f('hub_length', 'Hub protrusion', 10.0, minimum=0.0),
        ],
    },
}


# --------------------------------------------------------------------------
# Lookup / dispatch helpers - used by freecad_worker.py
# --------------------------------------------------------------------------

def get_part(part_id):
    """Return the catalog entry for part_id, or raise a helpful ValueError."""
    # Empty id is a distinct, common failure worth naming: LabVIEW's Index Array
    # returns "" (not an error) on an empty/out-of-range array, so an empty id
    # usually means the ids array was never populated, not a typo.
    if part_id is None or not str(part_id).strip():
        raise ValueError(
            "Part id is empty. The caller indexed an empty or out-of-range "
            "array: in LabVIEW, Index Array returns \"\" instead of erroring "
            "when the array is empty, so check that the part-ids array was "
            "actually populated before this call."
        )
    try:
        return CATALOG[part_id]
    except KeyError:
        known = ', '.join(sorted(CATALOG))
        raise ValueError(f"Unknown part type: {part_id}. Known parts: {known}")


def load_hook(dotted):
    """Resolve "module:function" into a callable, importing on demand."""
    module_name, _, func_name = dotted.partition(':')
    if not module_name or not func_name:
        raise ValueError(f"Malformed hook {dotted!r}, expected 'module:function'")
    module = importlib.import_module(module_name)
    try:
        return getattr(module, func_name)
    except AttributeError:
        raise ValueError(f"{module_name} has no function {func_name!r}")


def load_factory(spec):
    """Resolve the part's geometry function (imports FreeCAD-using libs on demand)."""
    return load_hook(spec['factory'])


def coerce_args(spec, raw_args):
    """
    Turn LabVIEW's list of strings into typed positional args, validated against
    the same metadata the UI was built from.

    Returns (call_args, named_values); named_values maps param name -> value,
    used for the drawing's parameter block.
    """
    params = spec['params']
    if len(raw_args) < len(params):
        raise ValueError(
            f"Expected {len(params)} parameters ({', '.join(p['name'] for p in params)}), "
            f"got {len(raw_args)}"
        )

    values = []
    named = {}
    for param, raw in zip(params, raw_args):
        text = str(raw).strip()
        kind = param['type']

        if kind == 'enum':
            if text not in param['options']:
                allowed = '|'.join(param['options'])
                raise ValueError(f"{param['label']}: '{text}' is not one of {allowed}")
            value = text
        else:
            try:
                number = float(text)
            except ValueError:
                raise ValueError(f"{param['label']}: '{text}' is not a number")
            if not (param['min'] <= number <= param['max']):
                raise ValueError(
                    f"{param['label']}: {number:g} is outside {param['min']:g}..{param['max']:g}"
                )
            value = int(number) if kind == 'int' else number

        values.append(value)
        named[param['name']] = value

    return values, named


def resolve_args(spec, raw_args):
    """
    Turn LabVIEW's raw strings into the exact call the geometry function expects.
    THE single entry point: both freecad_worker (builds the shape) and
    labview_api.validate (pre-flights it) go through here, so the dialog can never
    disagree with the backend.

    Returns (call_args, call_kwargs, values):
      * no derive hook -> positional args
      * with one       -> keyword args from the hook, decoupling UI param order
                          from the geometry function's signature
    'values' is what the drawing's parameter block prints: derived dimensions when
    present, so a blueprint shows "pitch 12.7, 19 teeth", not "chain 08B".

    A derive hook runs AFTER coerce_args, so its outputs skip the catalog's min/max
    checks - a hook computing an impossible dimension must raise ValueError itself.
    Anything else it raises is wrapped, so a typo surfaces as a readable UI message.
    """
    call_args, values = coerce_args(spec, raw_args)

    dotted = spec.get('derive')
    if not dotted:
        return call_args, {}, values

    hook = load_hook(dotted)
    try:
        derived = hook(dict(values))
    except ValueError:
        raise
    except Exception as error:
        raise ValueError(f"{dotted} failed: {type(error).__name__}: {error}")

    if not isinstance(derived, dict):
        raise ValueError(f"{dotted} must return a dict, got {type(derived).__name__}")

    merged = dict(values)
    merged.update(derived)
    return [], derived, merged


def mesh_settings(spec):
    """
    (linear, angular) STL deflection for this part, or None to let core_tools
    choose. Fine meshes trade a crisp preview against a multi-megabyte STL that
    makes the LabVIEW 3D control crawl, so feature-heavy parts can coarsen it.
    """
    deflection = spec.get('deflection')
    if deflection is None:
        return None
    try:
        linear, angular = deflection
        return float(linear), float(angular)
    except (TypeError, ValueError):
        raise ValueError(
            f"'deflection' must be a (linear, angular) pair, got {deflection!r}"
        )


# --------------------------------------------------------------------------
# JSON export - what LabVIEW consumes
# --------------------------------------------------------------------------

def _guide_line(index, param):
    """
    Pre-compose the exact text LabVIEW shows in the "Parameter guide" row beside
    row `index` of the Measurements array, so the block diagram does no string work.
    """
    text = f"{index + 1}. {param['label']}"
    if param['type'] == 'enum':
        return f"{text} ({'|'.join(param['options'])})"
    if param['unit']:
        return f"{text} [{param['unit']}]"
    return text


def build_config():
    """
    Build the LabVIEW-facing structure.

    Shaped as ARRAYS OF OBJECTS (never maps keyed by part name) because LabVIEW's
    "Unflatten From JSON" needs one fixed cluster type per array. Every key is
    present on every object and no value is ever null, for the same reason.
    """
    by_category = {}
    for part_id, spec in CATALOG.items():
        by_category.setdefault(spec['category'], []).append((part_id, spec))

    ordered = [c for c in CATEGORY_ORDER if c in by_category]
    ordered += [c for c in by_category if c not in CATEGORY_ORDER]

    categories = []
    for category in ordered:
        parts = []
        for part_id, spec in by_category[category]:
            params = []
            for index, param in enumerate(spec['params']):
                params.append({
                    'name': param['name'],
                    'label': param['label'],
                    'type': param['type'],
                    'unit': param['unit'],
                    'default': str(param['default']),
                    'options': param['options'],
                    'min': float(param['min']),
                    'max': float(param['max']),
                    'guide': _guide_line(index, param),
                })
            parts.append({
                'id': part_id,
                'label': spec['label'],
                'drawing': bool(spec.get('drawing', False)),
                'param_count': len(params),
                'params': params,
            })
        categories.append({'name': category, 'parts': parts})

    return {
        'version': CONFIG_VERSION,
        'source': 'parts_catalog.py',
        'categories': categories,
    }


if __name__ == '__main__':
    # Catalog self-check: import every entry, resolve the UI metadata, print it.
    # Writes nothing - LabVIEW asks labview_api for the catalog at startup.
    config = build_config()
    for category in config['categories']:
        print(f"{category['name']}:")
        for part in category['parts']:
            print(f"    {part['id']:<20} {len(part['params'])} params")
    parts = sum(len(c['parts']) for c in config['categories'])
    print(f"\n{len(config['categories'])} categories, {parts} parts")
