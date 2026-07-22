\# Project Context: LabVIEW-FreeCAD Parametric Generator



\## 1. Project Overview

This project is a Model-Driven Engineering application. It uses \*\*LabVIEW\*\* as the frontend UI to capture geometric parameters from the user and passes them to a \*\*Python backend\*\* running the \*\*FreeCAD API\*\*. The backend mathematically generates 3D CAD models (STEP/STL) and automated 2D technical drawings (PDF blueprints) for industrial parts (fasteners, gears, pulleys, flanges).



\## 2. Architecture \& File Structure

\*   \*\*Frontend:\*\* LabVIEW handles user input and calls Python via command line (passing parameters as string arguments).

\*   \*\*Layout:\*\* `python/src/` holds every `.py` and the drawing template - things a human wrote. `python/output/` holds models, drawings and the generated `parts\_config.json` - things the generator wrote. `paths.py` states that split in one place; nothing else should derive an output directory from `\_\_file\_\_`.

\*   \*\*`freecad\_worker.py`:\*\* The main dispatcher script. It parses CLI arguments, routes them to the correct part-generation function, and triggers exports.

\*   \*\*Generator Libraries:\*\*

&#x20;   \*   `lib\_fasteners.py`: Screws, bolts, spacers, shoulder screws.

&#x20;   \*   `lib\_gears.py`: Spur gears, V-belt pulleys, etc.

&#x20;   \*   `lib\_flanges.py`: Flanges and housings.

&#x20;   \*   `lib\_shafts.py`: Stepped transmission shafts.

&#x20;   \*   `lib\_sprockets.py`: Roller chain sprockets.

&#x20;   \*   `lib\_common.py`: Shared geometry - hex prisms, bolt circles, obround slots, keyways, chamfers, involute flanks, and `finish()`.

&#x20;   \*   `standards.py`: Dimension tables (DIN 6885, DIN 471, ISO 606, ISO 4014, timing belts, ISO 53 gear geometry) and the catalog's derive hooks. \*\*Must never import FreeCAD\*\* - it also runs inside LabVIEW's own Python session.

\*   \*\*`lib\_techdraw.py`:\*\* Handles the 2D blueprint generation using FreeCAD's TechDraw module.

\*   \*\*`core\_tools.py`:\*\* Contains shared utilities (e.g., STL/STEP export functions, `EPS` constant).



\## 3. Strict FreeCAD API Rules (Crucial)

When writing or modifying FreeCAD Python code for this project, you MUST adhere to the following rules discovered during development:



\### A. Boolean Operations \& Tolerances

\*   \*\*Never cut exact flush surfaces.\*\* When using `cut()` or `fuse()` with overlapping faces, always use the `EPS` variable (imported from `core\_tools`) to slightly extend the cutting tool. This prevents zero-thickness graphical artifacts.

&#x20;   \*   \*Example:\* `bore = Part.makeCylinder(radius, thickness + 2 \* EPS)` then `bore.translate(FreeCAD.Vector(0, 0, -EPS))`



\### B. TechDraw Layout \& Rendering

\*   \*\*Assign coordinates ONLY AFTER adding the view.\*\* FreeCAD's TechDraw silently ignores `X` and `Y` assignments if they are set before `page.addView()`. 

&#x20;   \*   \*Correct:\* `page.addView(front\_view); front\_view.X = 130; front\_view.Y = 110`

\*   \*\*Drawings must be headless - never import `FreeCADGui` or `TechDrawGui`.\*\* PDF export lives in `TechDrawGui`, which cannot load outside a real Qt GUI: `freecadcmd` answers "Cannot load Gui module in console application", and the `FreeCADGui` in the bundled `python.exe` LabVIEW drives is a stub with no `getMainWindow` and no `export`. Reaching for it does not raise anything obvious - the worker's best-effort `except` swallows it and the run still exits 0, so drawings appear to work and never happen.

\*   \*\*Export drawings as DXF and SVG instead.\*\* The plain `TechDraw` module needs no GUI: `TechDraw.writeDXFPage(page, path)` writes the whole page, `TechDraw.viewPartAsSvg(view)` returns one view as an SVG fragment. `lib\_techdraw` composes the SVG sheet itself, because `writeDXFPage` drops the template - page and view exports come back byte-identical, so no border and no title block.

\*   \*\*Template Paths on Windows:\*\* FreeCAD's TechDraw `Template` property strictly requires forward slashes (`/`). Always run `.replace('\\\\', '/')` on template paths, even on Windows, otherwise the page will render completely blank.



\### C. General Coding Conventions

\*   Use standard mathematical logic (trigonometry, vectors) to build profiles in the `Part` module, then use `.revolve()` or `.extrude()`. Avoid overusing the `Sketcher` module via Python as it is brittle.

\*   Always end a part with `return lib\_common.finish(shape)`. It sews, removes splitters, fixes small gaps AND promotes the closed shell back to a `Solid`.

\*   \*\*Never call `sewShape()` mid-build.\*\* It converts the solid into a `Shell`, and a boolean against a shell silently returns a shell - the cut only partly happens. This shipped a DIN 912 socket head cap screw whose hex recess was half filled in: the shape stayed valid and its volume stayed plausible, so nothing caught it. Sew exactly once, at the end, via `finish()`.



\## 4. Current Goal

Continue building ready-to-use, fully parameterized industrial components and their corresponding 2D engineering blueprints. Ensure seamless data passing from LabVIEW to Python.

