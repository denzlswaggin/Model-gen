"""
Single source of truth for every part this generator can build.

This module is deliberately FreeCAD-free at import time: it holds only data
plus dotted references to the geometry functions, so it can be imported by
plain CPython (to emit parts_config.json for LabVIEW) *and* by
freecad_worker.py running inside FreeCAD's own interpreter.

Adding a new part is now a two-step job with no LabVIEW edit at all:
  1. Write the geometry function in one of the lib_*.py modules.
  2. Add an entry to CATALOG below and re-run:  python parts_catalog.py

The regenerated parts_config.json is what LabVIEW reads on startup to build
its Category / Part combo boxes and its parameter guide.
"""

import importlib
import json
import os

CONFIG_VERSION = 1
CONFIG_FILENAME = 'parts_config.json'

# Display order of the categories in the LabVIEW "Category" combo box.
# A part whose "category" is not listed here is appended under its own
# heading, so a typo shows up in the UI instead of silently vanishing.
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
#   label       - human readable name shown in the LabVIEW part combo box
#   category    - must appear in CATEGORY_ORDER
#   factory     - "module:function", resolved lazily so plain CPython can
#                 import this file without FreeCAD present
#   sharp       - True  -> export via MeshPart (crisp edges in the LabVIEW
#                          3D Picture control)
#                 False -> shape.exportStl (smoother on curved parts)
#   drawing     - True  -> also attempt a TechDraw PDF for this part
#   thread_note - optional str.format template evaluated against the
#                 parameter values, printed on the drawing
#   extra_args  - fixed trailing positional args appended after the user's
#                 parameters (some older lib functions take an unused p4)
#   params      - ordered list; index i here IS index i of the LabVIEW
#                 "Measurements" array, which is what kills the guesswork
CATALOG = {
    'hex_bolt': {
        'label': 'Hex Bolt',
        'category': 'Fasteners',
        'factory': 'lib_fasteners:create_hex_bolt',
        'sharp': True,
        'drawing': False,
        'params': [
            _e('thread_size', 'Thread size', 'M8', METRIC_SIZES),
            _f('bolt_length', 'Bolt length', 30.0),
        ],
    },
    'socket_screw': {
        'label': 'Socket Head Cap Screw (DIN 912)',
        'category': 'Fasteners',
        'factory': 'lib_fasteners:create_socket_head_screw',
        'sharp': True,
        'drawing': False,
        'params': [
            _e('thread_size', 'Thread size', 'M8', METRIC_SIZES),
            _f('screw_length', 'Screw length', 30.0),
        ],
    },
    'precision_shoulder_screw': {
        'label': 'Precision Shoulder Screw (ISO 7379)',
        'category': 'Fasteners',
        'factory': 'lib_fasteners:create_precision_shoulder_screw',
        'sharp': True,
        'drawing': True,
        'thread_note': 'M{d:g} - 6g',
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
        'factory': 'lib_fasteners:vytvor_podlozku',
        'sharp': False,
        'drawing': False,
        'extra_args': [0],
        'params': [
            _f('inner_diameter', 'Inner diameter', 8.4),
            _f('outer_diameter', 'Outer diameter', 16.0),
            _f('thickness', 'Thickness', 1.6),
        ],
    },
    'hridel': {
        'label': 'Shaft with Flange',
        'category': 'Shafts & Flanges',
        'factory': 'lib_fasteners:vytvor_hridel',
        'sharp': False,
        'drawing': False,
        'extra_args': [0],
        'params': [
            _f('flange_radius', 'Flange radius', 20.0),
            _f('shaft_radius', 'Shaft radius', 8.0),
            _f('shaft_height', 'Shaft height', 60.0),
        ],
    },
    'flange': {
        'label': 'Circular Flange',
        'category': 'Shafts & Flanges',
        'factory': 'lib_flanges:create_circular_flange',
        'sharp': True,
        'drawing': False,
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
        'sharp': True,
        'drawing': False,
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
        'factory': 'lib_fasteners:vytvor_l_profil',
        'sharp': True,
        'drawing': False,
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
        'factory': 'lib_fasteners:vytvor_housing',
        'sharp': True,
        'drawing': False,
        'params': [
            _f('outer_length', 'Outer length', 80.0),
            _f('outer_width', 'Outer width', 60.0),
            _f('total_height', 'Total height', 40.0),
            _f('wall_thickness', 'Wall thickness', 4.0),
        ],
    },
    'spur_gear': {
        'label': 'Spur Gear',
        'category': 'Gears & Pulleys',
        'factory': 'lib_gears:create_spur_gear',
        'sharp': True,
        'drawing': False,
        'params': [
            _f('module', 'Module (tooth size)', 2.0),
            _i('num_teeth', 'Number of teeth', 24, minimum=3, maximum=500),
            _f('thickness', 'Thickness', 10.0),
            _f('bore_diameter', 'Bore diameter', 10.0, minimum=0.0),
        ],
    },
    'v_belt_pulley': {
        'label': 'V-Belt Pulley',
        'category': 'Gears & Pulleys',
        'factory': 'lib_gears:create_v_belt_pulley',
        'sharp': False,
        'drawing': True,
        'params': [
            _f('d_out', 'Outer diameter', 100.0),
            _f('w_pulley', 'Pulley width', 20.0),
            _f('v_angle', 'V-groove angle', 34.0, unit='deg', minimum=1.0, maximum=179.0),
            _f('v_depth', 'V-groove depth', 8.0),
            _f('v_width', 'V-groove width at rim', 13.0),
            _f('d_hub', 'Hub diameter', 40.0),
            _f('l_hub', 'Hub protrusion', 10.0),
            _f('d_bore', 'Bore diameter', 20.0),
            _f('key_w', 'Keyway width', 6.0),
            _f('key_h', 'Keyway height above bore', 2.8),
        ],
    },
}


# --------------------------------------------------------------------------
# Lookup / dispatch helpers - used by freecad_worker.py
# --------------------------------------------------------------------------

def get_part(part_id):
    """Return the catalog entry for part_id, or raise a helpful ValueError."""
    # An empty id is a distinct and very common failure, worth naming
    # explicitly: LabVIEW's Index Array does NOT error when the array is empty
    # or the index is out of range - it silently returns the element default,
    # which for a string array is "". So an empty id almost always means the
    # caller indexed an ids array that was never populated, not a typo.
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


def load_factory(spec):
    """Resolve "module:function" into the actual callable (imports on demand)."""
    module_name, _, func_name = spec['factory'].partition(':')
    module = importlib.import_module(module_name)
    return getattr(module, func_name)


def coerce_args(spec, raw_args):
    """
    Turn the list of strings LabVIEW sent into correctly typed positional
    arguments, validating against the same metadata the UI was built from.

    Returns (call_args, named_values) where call_args includes any
    'extra_args' and named_values maps parameter name -> user value (used
    for the drawing's parameter block).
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

    return values + list(spec.get('extra_args', [])), named


# --------------------------------------------------------------------------
# JSON export - what LabVIEW consumes
# --------------------------------------------------------------------------

def _guide_line(index, param):
    """
    Pre-compose the exact text LabVIEW shows in the "Parameter guide" row
    that sits next to row `index` of the Measurements array. Formatting the
    string here means the block diagram does zero string manipulation.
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

    Shaped as ARRAYS OF OBJECTS (never maps keyed by part name) because
    LabVIEW's native "Unflatten From JSON" needs one fixed cluster type per
    array. Every key is present on every object and no value is ever null,
    for the same reason.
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


def write_config(output_dir=None):
    output_dir = output_dir or os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(output_dir, CONFIG_FILENAME)
    with open(path, 'w', encoding='utf-8') as handle:
        json.dump(build_config(), handle, indent=2, ensure_ascii=False)
        handle.write('\n')
    return path


if __name__ == '__main__':
    written = write_config()
    config = build_config()
    parts = sum(len(c['parts']) for c in config['categories'])
    print(f"Wrote {written}")
    print(f"{len(config['categories'])} categories, {parts} parts")
