import sys
import os

# Paths to FreeCAD libraries (adjust according to your installation)
FREECAD_PATH = r'C:\Program Files\FreeCAD 1.1\bin'
sys.path.append(FREECAD_PATH)

import FreeCAD
import Part
import MeshPart

# Overlap for clean boolean operations
EPS = 1.0

# Default mesh fineness. A part can override these from its catalog entry
# via 'deflection' - see parts_catalog.mesh_settings. Worth doing on parts
# with a lot of small curved features: at the sharp default a high tooth
# count gear runs to several megabytes of STL, which the LabVIEW 3D
# Picture control loads slowly.
#
# IMPORTANT: 'deflection' only bites on the sharp/MeshPart path below.
# Shape.exportStl's tolerance argument is effectively ignored - measured
# on the stepped shaft, 0.05, 0.2 and 0.5 all produced the same 5.5 MB
# file from freshly built shapes. So a part that needs its mesh size
# controlled has to be sharp=True; setting 'deflection' on a smooth part
# changes nothing and is not a mistake worth hunting for silently.
SHARP_DEFLECTION = (0.005, 0.05)
SMOOTH_DEFLECTION = (0.05, 0.5)


def export_model(shape, part_type, output_dir, sharp=None, deflection=None):
    """
    Universal function for safe STL + STEP export.
    STL: chooses between MeshPart (for sharp edges) and standard export
    (for round shapes) - this is the file LabVIEW reads back in for the
    3D Picture preview.
    STEP: exported alongside, unconditionally, straight from the exact
    BREP shape (no meshing/deflection settings needed - STEP isn't a
    mesh format, so it carries the true curved surfaces losslessly).

    'sharp' comes from the part's catalog entry. When left as None the
    legacy hardcoded list below is used, so older callers and the ad-hoc
    test scripts keep working unchanged.

    'deflection' is an optional (linear, angular) override, likewise from
    the catalog; None means use the defaults above.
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

    # Always write the STEP file too, next to the STL, same base name.
    shape.exportStep(step_file)

    return output_file