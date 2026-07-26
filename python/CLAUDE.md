# Project Context: LabVIEW-FreeCAD Parametric Generator

## 1. Project Overview

This project is a Model-Driven Engineering application. It uses **LabVIEW** as the frontend UI to
capture geometric parameters from the user and passes them to a **Python backend** running the
**FreeCAD API**. The backend mathematically generates 3D CAD models (STEP/STL) and automated 2D
engineering drawings (SVG/DXF — not PDF, see section 3B) for industrial parts (fasteners, shafts,
gears, pulleys, sprockets, bearings, flanges, enclosures).

## 2. Architecture & File Structure

*   **Frontend:** LabVIEW handles user input and calls Python via the Python Node. `main_generator.py`
    then launches `freecad_worker.py` as a separate 64-bit process.

*   **Layout:** `python/src/` holds every `.py` and the drawing template — things a human wrote.
    `python/output/` holds models and drawings — things the generator wrote. `paths.py` states that
    split in one place; nothing else should derive an output directory from `__file__`.

*   **`freecad_worker.py`:** The main dispatcher script. It parses CLI arguments, routes them to the
    correct part-generation function, and triggers exports.

*   **Generator Libraries:**
    *   `lib_fasteners.py`: Screws, bolts, spacers, shoulder screws, brackets, housings.
    *   `lib_shafts.py`: Stepped transmission shafts.
    *   `lib_gears.py`: Spur and helical gears, timing and V-belt pulleys.
    *   `lib_sprockets.py`: Roller chain sprockets.
    *   `lib_bearings.py`: Deep groove ball bearings (multi-body compounds).
    *   `lib_flanges.py`: Flanges and pillow blocks.
    *   `lib_common.py`: Shared geometry — hex prisms, bolt circles, obround slots, keyways,
        chamfers, involute flanks, and `finish()`.

*   **`lib_techdraw.py`:** 2D drawing generation using FreeCAD's TechDraw module.

*   **`core_tools.py`:** Shared utilities (STL/STEP export, the `EPS` constant).

*   **`drawing_schemes.py`:** Per-part dimension schemes — which numbers belong on a drawing and
    where. A scheme works in *projected* view coordinates as offsets from the view's own minimum
    (see 3B), never in model coordinates. Parts without one fall back to the generic pass that
    dimensions overall extents and the larger circles.

*   **FreeCAD-free modules.** `standards.py`, `parts_catalog.py`, `labview_api.py`, `paths.py` and
    `drawing_schemes.py`
    **must never import FreeCAD** — they also run inside LabVIEW's own Python session, which has no
    FreeCAD. `test_parts.py` enforces this: run it under plain CPython and the geometry tests skip
    while these still load.

*   **`parts_catalog.py`:** The single source of truth for every part. Adding a part means one
    geometry function plus one `CATALOG` entry — no LabVIEW edit, and no file to regenerate.

*   **In-panel drawing preview.** `labview_api.drawing_view(part_id)` returns one URL that a .NET
    WebBrowser control on the front panel navigates to, showing the toleranced SVG sheet inside
    LabVIEW. `drawing_viewer.html` is the fixed shell it points at; the SVG rides in the URL
    *fragment* (a query string would break on `file://` under IE). The control renders in IE7 mode
    by default and needs one `HKCU` `FEATURE_BROWSER_EMULATION` value before it shows SVG at all —
    the whole setup is in `docs/LABVIEW_DRAWING_PREVIEW.md`.

## 3. Strict FreeCAD API Rules (Crucial)

When writing or modifying FreeCAD Python code for this project, you MUST adhere to the following
rules discovered during development:

### A. Boolean Operations & Tolerances

*   **Never cut exact flush surfaces.** When using `cut()` or `fuse()` with overlapping faces, always
    use the `EPS` variable (imported from `core_tools`) to slightly extend the cutting tool. This
    prevents zero-thickness graphical artifacts.
    *   *Example:* `bore = Part.makeCylinder(radius, thickness + 2 * EPS)` then
        `bore.translate(FreeCAD.Vector(0, 0, -EPS))`

*   **FreeCAD `Vector` methods mutate in place.** `normalize()` and `multiply()` modify the vector and
    return it, rather than returning a new one. Passing a module-level constant like `Z_AXIS` into
    either corrupts it for every later call. Copy first.

### B. TechDraw Layout & Rendering

*   **Assign coordinates ONLY AFTER adding the view.** FreeCAD's TechDraw silently ignores `X` and `Y`
    assignments if they are set before `page.addView()`.
    *   *Correct:* `page.addView(front_view); front_view.X = 130; front_view.Y = 110`

*   **Recompute the views EXACTLY ONCE — a second recompute re-runs hidden-line removal and doubles
    the whole sheet.** Setting `view.Scale` (or `.X`/`.Y`) marks the view dirty, so any later
    `doc.recompute()` recomputes the OCC HLR from scratch. HLR is the entire cost of a drawing on a
    part with many edges: a helical gear's axial view is ~15 s, and a cosmetic recompute after setting
    `X`/`Y`/`Scale` "so the .FCStd looks right in the GUI" ran it a second time — half of every gear
    generate, for a file that is never saved. Those properties do nothing for the exports:
    `writeDXFPage` is 1:1, `viewPartAsSvg` reads the geometry from the first recompute, and the SVG is
    scaled by us in `_svg_sheet`. Dropping the second recompute left every SVG and DXF byte-identical
    and cut gear drawing time in half. Set placement properties if you like, but never recompute on
    the hot path just to apply them.

*   **Drawings must be headless — never import `FreeCADGui` or `TechDrawGui`.** PDF export lives in
    `TechDrawGui`, which cannot load outside a real Qt GUI: `freecadcmd` answers "Cannot load Gui
    module in console application", and the `FreeCADGui` in the bundled `python.exe` LabVIEW drives is
    a stub with no `getMainWindow` and no `export`. Reaching for it does not raise anything obvious —
    the worker's best-effort `except` swallows it and the run still exits 0, so drawings appear to
    work and never happen. **There is no way to produce a PDF from this project.**

*   **Export drawings as DXF and SVG instead.** The plain `TechDraw` module needs no GUI:
    `TechDraw.writeDXFPage(page, path)` writes the whole page, `TechDraw.viewPartAsSvg(view)` returns
    one view as an SVG fragment. `lib_techdraw` composes the SVG sheet itself, because
    `writeDXFPage` drops the template — page and view exports come back byte-identical, so no border
    and no title block.

*   **Template Paths on Windows:** FreeCAD's TechDraw `Template` property strictly requires forward
    slashes (`/`). Always run `.replace('\\', '/')` on template paths, even on Windows, otherwise the
    page will render completely blank.

*   **A projected view is re-centred on the solid's BOUNDING BOX, and the absolute model position is
    gone.** A box at model X 5..25, Z 11..71 projects to u −10..+10, v −30..+30. So a dimension
    cannot be placed by naming a model coordinate — there is nothing left to name it against.
    Dimension schemes therefore work in *projected* coordinates, as offsets from the view's own
    minimum, which `_ViewFrame` converts.
    *   The centre is the **bounding box** centre, **not** the centre of mass. On a part with a heavy
        short end and a light long one those differ by tens of millimetres (measured: 50.0 against
        18.2), and using the wrong one shifts every dimension while leaving a sheet that still looks
        entirely plausible.
    *   Axis mapping, measured, not assumed: **FrontView** `u←X, v←Z`; **TopView** `u←X, v←Y`.
        `_ViewFrame.y()` flips `v` for SVG, so the model's origin end appears at the *bottom* of the
        front view.

*   **The front view direction is `(0, 1, 0)` — looking from −Y. Do not "correct" it to `(0, -1, 0)`.**
    That looks like the obvious choice and is a **mirrored** projection: measured, it gives +X to the
    right and +Z *downward*, which is neither view a viewer can physically stand in. It shipped every
    unsectioned part upside down — a pillow block resting on its bearing boss with its mounting foot
    in the air — while the section views, built directly in model `(x, z)`, stayed the right way up,
    so the two disagreed on the same sheet. Sign errors like this survive symmetric test shapes: a
    box and a 30/45/30 shaft cannot tell one end of a part from the other. Check orientation with a
    shape that is deliberately lopsided along the axis.

*   **Dimension text is masked, not moved, where the drawing runs under it.** TechDraw has a
    `DrawViewDimension` that can be created headlessly and does survive to DXF, but it never reaches
    the SVG — `viewPartAsSvg` returns part edges only, because dimension *rendering* lives in
    `TechDrawGui`. It also has no collision avoidance to inherit: `X`/`Y` are plain properties a human
    drags in the GUI. So placement stays ours, and where a label genuinely belongs on top of geometry
    (a bore callout on a section) `_text_mask` clears a patch behind it, the way ISO 129 already has
    dimension text break its own dimension line. The datum box and control frame are filled white for
    the same reason. Text width comes from `drawing_schemes.glyph_width` so the mask and the
    collision test measure the same string identically — a mask narrower than the tested box fails
    silently and in the worst direction.

*   **Labels are re-laid over the strokes: `_text_over_strokes` runs on every view's annotation.** A
    mask only clears what is painted *before* a label. Geometry is, but dimension strokes were not —
    they were emitted per dimension, interleaved with the text, so one dimension's leader landed on
    another's number (measured: 10 labels, 3 on the stepped shaft alone). Anything drawn after a
    label will cover it whatever the mask does.

*   **Identify SVG elements by class, never by proximity in the document.** Two tests located the
    surface-finish symbol by looking for a `Ra` text within 400 characters of a four-point path.
    That adjacency was an accident of emission order, and `_text_over_strokes` ended it — one test
    then found no marks and reported an unmarked bore, the other found no symbol beside its label.
    The mark now carries `class="finish-mark"`. When adding an attribute to an emitted element,
    check what else matches on its shape: two *other* tests scanned bare four-point paths for strays
    in the title block, and the new attribute silently stopped them matching at all.

*   **`Direction` points from the part TOWARDS the viewer, so `TopView` (0, 0, −1) looks from
    UNDERNEATH.** A scheme cannot assume a feature is on the axial view just because it is on the
    axis: the flanged shaft's ⌀16 shaft is completely covered by its ⌀40 flange from below, and that
    view exposes exactly one circle (measured, r=20). `diameter()` anchors by matching its value
    against a *measured* circle, so naming an absent one fails loudly — but only because a test
    checks it. Dimension such a feature with `axial_diameter` on the front view instead.

*   **A wire's `Edges` are not in connected order.** Anything walking a section outline (hatching,
    area) must `discretize()` the **wire**, not each edge in turn, or the resulting polygon is
    scrambled and hatch lines run straight through voids.

### C. General Coding Conventions

*   Use standard mathematical logic (trigonometry, vectors) to build profiles in the `Part` module,
    then use `.revolve()` or `.extrude()`. Avoid overusing the `Sketcher` module via Python as it is
    brittle.

*   Always end a part with `return lib_common.finish(shape)`. It sews, removes splitters, fixes small
    gaps AND promotes the closed shell back to a `Solid`.

*   **Never call `sewShape()` mid-build.** It converts the solid into a `Shell`, and a boolean against
    a shell silently returns a shell — the cut only partly happens. This shipped a DIN 912 socket head
    cap screw whose hex recess was half filled in: the shape stayed valid and its volume stayed
    plausible, so nothing caught it. Sew exactly once, at the end, via `finish()`.

*   **Code and comments in English.** The drawings themselves are deliberately bilingual (Czech /
    English) because that is user-facing output, but identifiers and comments are not.

## 4. Tests

```
"C:\Program Files\FreeCAD 1.1\bin\python.exe" python\src\test_parts.py
```

115 checks, no pytest and no test dependency. Run the same file under plain CPython to verify the
FreeCAD-free half still loads. Exits non-zero on failure.

## 5. Current Goal

Continue building ready-to-use, fully parameterized industrial components and their corresponding 2D
engineering drawings. Ensure seamless data passing from LabVIEW to Python.
