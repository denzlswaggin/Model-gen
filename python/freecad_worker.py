import sys
import os

from core_tools import export_model
import parts_catalog
import lib_techdraw


if __name__ == '__main__':
    try:
        # sys.argv[1] is the part id sent from LabVIEW (a plain string - no
        # enum, no case structure). sys.argv[2:] are the raw Measurements
        # strings, in catalog order.
        part_type = sys.argv[1]
        raw_args = sys.argv[2:]

        # The catalog replaces the old if/elif dispatch chain: it knows which
        # function builds this part, how many parameters it takes, and how to
        # type-check them. Adding a part touches CATALOG only.
        #
        # resolve_args also runs the part's derive hook, if it has one, so a
        # part can collect six parameters from the user and hand twenty to
        # its geometry function. Same call labview_api.validate makes.
        spec = parts_catalog.get_part(part_type)
        factory = parts_catalog.load_factory(spec)
        call_args, call_kwargs, named_values = parts_catalog.resolve_args(spec, raw_args)

        shape = factory(*call_args, **call_kwargs)

        # Export STL (+ STEP, see core_tools.export_model). Both the mesh
        # strategy and its fineness are catalog flags now instead of a
        # hardcoded list of part names.
        working_dir = os.path.dirname(__file__)
        output_file = export_model(shape, part_type, working_dir,
                                    sharp=spec.get('sharp'),
                                    deflection=parts_catalog.mesh_settings(spec))

        # Drawing (PDF) - best-effort only. This goes through TechDraw's
        # Qt-based PDF renderer, which is heavier and more failure-prone
        # than the plain STL/STEP export above, so a problem here must
        # never take down the part generation LabVIEW is waiting on.
        if spec.get('drawing'):
            try:
                note_template = spec.get('thread_note')
                lib_techdraw.create_drawing(
                    shape, part_type, named_values, working_dir,
                    thread_note=note_template.format(**named_values) if note_template else None
                )
            except Exception as drawing_error:
                print(f"WARNING: drawing export failed: {drawing_error}", file=sys.stderr)

        # Send the path back as text (the bridge reads it from this 'print')
        print(output_file)

    except Exception as e:
        import traceback
        error_details = traceback.format_exc()
        print(f"ERROR: {str(e)} | Details: {error_details}", file=sys.stderr)
        sys.exit(1)
