import sys
import os
import json

from core_tools import export_model
import parts_catalog
import paths
import lib_techdraw


def _report(part_type, state, detail, fraction):
    """Update the one-line progress file main_generator.poll_generation reads.
    Best-effort: a failed write must never take down the generation itself."""
    try:
        path = paths.output(f"model_{part_type}.progress")
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as handle:
            handle.write(f"{state}\t{detail}\t{fraction}")
        os.replace(tmp, path)
    except OSError:
        pass


if __name__ == '__main__':
    try:
        # argv[1] is the part id from LabVIEW (plain string, no enum/case
        # structure); argv[2:] are the raw Measurements strings in catalog order.
        part_type = sys.argv[1]
        raw_args = sys.argv[2:]

        # Catalog replaces the old if/elif dispatch. resolve_args also runs the
        # part's derive hook, so a part can collect six parameters and hand
        # twenty to its geometry function - same call labview_api.validate makes.
        spec = parts_catalog.get_part(part_type)
        factory = parts_catalog.load_factory(spec)
        call_args, call_kwargs, named_values = parts_catalog.resolve_args(spec, raw_args)

        _report(part_type, 'running', 'Building solid', 0.15)
        shape = factory(*call_args, **call_kwargs)

        # STL (+ STEP); mesh strategy and fineness are catalog flags now.
        _report(part_type, 'running', 'Exporting model', 0.45)
        working_dir = paths.output_dir()
        output_file = export_model(shape, part_type, working_dir,
                                    sharp=spec.get('sharp'),
                                    deflection=parts_catalog.mesh_settings(spec))

        # Sidecar with the model's physical properties, so labview_api.model_info
        # can show mass/volume/bbox without relaunching FreeCAD.
        bbox = shape.BoundBox
        with open(paths.output(f"model_{part_type}.json"), 'w', encoding='utf-8') as info:
            json.dump({'volume': shape.Volume,
                       'bbox': [bbox.XLength, bbox.YLength, bbox.ZLength],
                       'material': 'Steel'}, info)

        # Drawing (SVG + DXF) - best-effort, so a problem here can never take
        # down the part generation LabVIEW is waiting on. But no longer a silent
        # no-op: this used to go through TechDraw's Qt PDF renderer, which cannot
        # load in this interpreter, so the except swallowed a failure on EVERY
        # run and still exited 0 - drawings looked like they worked and never
        # existed. See lib_techdraw. MODELGEN_DRAWING (set by main_generator from
        # LabVIEW's 'drawing' arg) defaults on, so a two-input Node still works.
        wanted = os.environ.get('MODELGEN_DRAWING', '1') != '0'
        if spec.get('drawing') and wanted:
            _report(part_type, 'running', 'Drawing', 0.6)
            try:
                note_template = spec.get('thread_note')
                table = spec.get('data_table')
                # Part's dimension scheme, if any; parts without one fall back to
                # a generic pass over overall extents and larger circles. Takes
                # the catalog's fits too, so a scheme can put the ISO 286 class
                # on the dimension it belongs to rather than restate it in a note.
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
                # stderr, not stdout: LabVIEW reads stdout as the model path
                # verbatim, so an extra line there would break it.
                print(f"drawing: {written['svg']}, {written['dxf']}", file=sys.stderr)
            except Exception as drawing_error:
                print(f"WARNING: drawing export failed: "
                      f"{type(drawing_error).__name__}: {drawing_error}",
                      file=sys.stderr)
        else:
            # No drawing this run: delete any sheet a previous run left, so a
            # later "Save As" (labview_api.save_model) can't copy a stale drawing
            # as if it belonged to this model. Existence then tracks the toggle.
            for ext in ('svg', 'dxf'):
                stale = paths.output(f"drawing_{part_type}.{ext}")
                if os.path.isfile(stale):
                    try:
                        os.remove(stale)
                    except OSError:
                        pass

        # The bridge reads the model path from this stdout line.
        _report(part_type, 'done', output_file, 1.0)
        print(output_file)

    except Exception as e:
        import traceback
        error_details = traceback.format_exc()
        print(f"ERROR: {str(e)} | Details: {error_details}", file=sys.stderr)
        # Report the failure so an async poller stops waiting. part_type may be
        # unset if argv parsing was what failed, hence the inner guard.
        try:
            _report(part_type, 'error', str(e), 1.0)
        except Exception:
            pass
        sys.exit(1)
