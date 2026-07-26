import sys
import os

# FreeCAD libraries (adjust FREECAD_PATH to your installation)
FREECAD_PATH = r'C:\Program Files\FreeCAD 1.1\bin'
sys.path.append(FREECAD_PATH)

import FreeCAD
import Part
import MeshPart

# Overlap for clean boolean operations
EPS = 1.0

# Default mesh fineness; a part can override via catalog 'deflection'
# (parts_catalog.mesh_settings). Worth it on parts with many small curved
# features - a high tooth-count gear otherwise runs to megabytes of STL that
# the LabVIEW 3D Picture control loads slowly.
#
# GOTCHA: 'deflection' only bites on the sharp/MeshPart path. Shape.exportStl's
# tolerance is effectively ignored - measured on the stepped shaft, 0.05/0.2/0.5
# all gave the same 5.5 MB file. To control mesh size a part must be sharp=True;
# setting 'deflection' on a smooth part silently changes nothing.
SHARP_DEFLECTION = (0.005, 0.05)
SMOOTH_DEFLECTION = (0.05, 0.5)


def export_model(shape, part_type, output_dir, sharp=None, deflection=None):
    """
    Safe STL + STEP export.

    STL chooses MeshPart (sharp edges) or Shape.exportStl (round shapes); this
    is the file LabVIEW reads back for the 3D Picture preview. STEP is exported
    alongside unconditionally from the exact BREP - not a mesh format, so no
    deflection needed and curved surfaces stay lossless.

    'sharp' and 'deflection' (linear, angular) come from the catalog entry;
    sharp=None falls back to the legacy list below so older/ad-hoc callers
    keep working. deflection=None uses the module defaults.
    """
    output_file = os.path.join(output_dir, f"model_{part_type}.stl")
    step_file = os.path.join(output_dir, f"model_{part_type}.step")

    # Fallback for callers that don't consult the catalog
    sharp_parts = ['l_bracket', 'housing', 'hex_bolt', 'socket_screw', 'flange', 'spur_gear', 'precision_shoulder_screw']

    if sharp is None:
        sharp = part_type in sharp_parts

    if sharp:
        linear, angular = deflection or SHARP_DEFLECTION
        mesh_shape = MeshPart.meshFromShape(Shape=shape, LinearDeflection=linear, AngularDeflection=angular)
        mesh_shape.write(output_file)
    else:
        linear, _ = deflection or SMOOTH_DEFLECTION
        shape.exportStl(output_file, linear)

    shape.exportStep(step_file)

    return output_file