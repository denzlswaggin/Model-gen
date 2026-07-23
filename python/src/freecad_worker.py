import sys
import os

from core_tools import export_model
import parts_catalog
import paths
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
        working_dir = paths.output_dir()
        output_file = export_model(shape, part_type, working_dir,
                                    sharp=spec.get('sharp'),
                                    deflection=parts_catalog.mesh_settings(spec))

        # Drawing (SVG + DXF) - still best-effort, so a problem here can
        # never take down the part generation LabVIEW is waiting on.
        #
        # It is no longer a silent no-op, though. This used to go through
        # TechDraw's Qt PDF renderer, which cannot load in this
        # interpreter at all, so the except below swallowed a failure on
        # EVERY run and the process still exited 0 - drawings looked like
        # they worked and never once existed. See lib_techdraw.
        # main_generator sets MODELGEN_DRAWING from the 'drawing' argument
        # LabVIEW passes it. Default on, so a Python Node still wired with
        # only two inputs keeps working and gets drawings.
        wanted = os.environ.get('MODELGEN_DRAWING', '1') != '0'
        if spec.get('drawing') and wanted:
            try:
                note_template = spec.get('thread_note')
                table = spec.get('data_table')
                # The part's dimension scheme, if it has one. Parts
                # without one fall back to the generic pass that
                # dimensions overall extents and the larger circles.
                # Takes the catalog's fits as well as the values, so a
                # scheme can put the ISO 286 class on the dimension it
                # belongs to instead of restating it in a note.
                dimensions = spec.get('dimensions')
                scheme = (parts_catalog.load_hook(dimensions)(
                              named_values, spec.get('fits'))
                          if dimensions else None)
                written = lib_techdraw.create_drawing(
                    shape, part_type, named_values, working_dir,
                    thread_note=note_template.format(**named_values) if note_template else None,
                    table_rows=(parts_catalog.load_hook(table)(named_values)
                                if table else None),
                    title=spec.get('label'),
                    fits=spec.get('fits'),
                    runout=spec.get('runout'),
                    section=spec.get('section', False),
                    hatch_limit=(parts_catalog.load_hook(spec['hatch_limit'])(named_values)
                                 if spec.get('hatch_limit') else None),
                    scheme=scheme,
                )
                # stderr, not stdout: LabVIEW reads stdout as the model
                # path (main_generator returns it verbatim), so an extra
                # line there would break the path it gets back.
                print(f"drawing: {written['svg']}, {written['dxf']}", file=sys.stderr)
            except Exception as drawing_error:
                print(f"WARNING: drawing export failed: "
                      f"{type(drawing_error).__name__}: {drawing_error}",
                      file=sys.stderr)

        # Send the path back as text (the bridge reads it from this 'print')
        print(output_file)

    except Exception as e:
        import traceback
        error_details = traceback.format_exc()
        print(f"ERROR: {str(e)} | Details: {error_details}", file=sys.stderr)
        sys.exit(1)
