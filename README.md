# Parametric CAD Generator

A LabVIEW desktop application that generates production-ready mechanical parts from a handful of
numbers. Pick a part, type its dimensions, and a FreeCAD backend builds the 3D solid and a
dimensioned 2D drawing — gears to ISO 53 involutes, sprockets to ISO 606, bearings to DIN 625,
keyways to DIN 6885.

![The application generating a roller chain sprocket](docs/panel_sprocket_32t.png)

*A 32-tooth duplex 08B chain sprocket, built from the six values on the left. The parameter guide,
the defaults and the validation all come from the catalog entry, not the front panel. **Save As**
writes the model wherever you want under your own name; **Include drawing** decides whether the 2D
sheet is generated alongside it.*

## From a few numbers to real output

Every part generates a 3D model (STL for the preview, STEP for downstream use) and — when
**Include drawing** is on — a full A4 engineering drawing:

![Generated drawing of the sprocket](docs/drawing_sprocket_32t.png)

*The sheet for that sprocket — a hatched section, an ISO 606 cutting-data table, an isometric and an
ISO 7200 title block, all computed from the same six numbers. The STEP export drops straight into any
CAD or CAM package.*

Change the numbers and the whole chain follows — here the same catalog entry as a 19-tooth simplex
sprocket:

![19-tooth sprocket front panel](docs/panel_sprocket_19t.png)
![19-tooth sprocket drawing](docs/drawing_sprocket_19t.png)

## Features

- **16 parametric parts** across fasteners, shafts, gears, pulleys and enclosures — each built from
  real standards, not approximated shapes.
- **Real involute gearing** — true flanks with root fillets, profile shift and undercut handling;
  helical gears lofted along their helix (`mt = mn / cos β`).
- **Designation-driven** — pick `08B`, `HTD5M` or `6205` and every dimension follows from the
  standard instead of typing twenty numbers.
- **2D drawings** as SVG and DXF: three views, hatched sections, ISO 286 fits, surface finish, GD&T
  runout, cutting-data tables and an ISO 7200 title block — toggled per run with **Include drawing**.
- **Save anywhere, name it yourself** — **Save As** copies the finished STEP and STL (and the drawing,
  when one was made) to whatever folder and filename you pick.
- **Validation before generation** — the code that builds the part checks your input first, so a bore
  that would break through the tooth roots is refused with a sentence, not a traceback.
- **Adding a part needs no LabVIEW edit** — one geometry function plus one catalog entry, and it
  appears in the UI with its own guide text, defaults and validation.

## How it works

LabVIEW owns the interface; Python and FreeCAD own the geometry. They meet at a **data-driven
catalog** — `parts_catalog.py` is the single source of truth, and the UI is built from it at runtime.

- **`Catalog Query.vi`** wraps one Python Node calling `labview_api.query()` — it populates the lists,
  fetches each part's guide and defaults, and validates input, all as tab-delimited strings (no JSON).
- **`Main.vi`** runs a state machine `Init → Refresh Parts → Refresh Guide → Idle`; the event cases
  only pick the next state.
- **`main_generator.py`** launches `freecad_worker.py` as a separate 64-bit FreeCAD process that
  builds the solid, exports it and draws it.

Because `labview_api` and `standards` never import FreeCAD, the whole UI half runs inside LabVIEW's
own Python session — only the geometry needs FreeCAD.

### Catalog

Each part is one entry. Optional hooks add capability without touching shared code:

| Key | What it does |
| --- | --- |
| `derive` | Expands a designation into a full argument set — `6205` becomes bore, OD, width, ball size and count |
| `thread_note` | Template evaluated against the parameters and printed on the drawing |
| `data_table` | Cutting data for the drawing: module, teeth, pitch — things no dimension line carries |
| `fits` | ISO 286 class per parameter, so a bore is drawn `⌀20 H7` rather than `⌀20` |
| `section` | Draws the front view as a hatched longitudinal section |
| `hatch_limit` | Radius the hatching stops at — teeth are never sectioned |
| `runout` | ISO 1101 circular runout of the working surfaces about the bore axis |
| `deflection` | STL mesh fineness, so a 100-tooth gear is not a multi-megabyte preview |

### Parts

| Part | Standard | Notes |
| --- | --- | --- |
| Involute Spur Gear | ISO 53 / DIN 867 | True involute flanks, root fillets, profile shift, hub, keyway, lightening holes |
| Involute Helical Gear | ISO 53 | Lofted along the helix; normal and transverse modules, hand |
| Timing Belt Pulley | HTD 3M/5M/8M, GT2, T5/T10 | Groove radius solved from depth and width; pitch line differential applied |
| Roller Chain Sprocket | ISO 606 / ANSI B29.1 | Three-arc tooth space; simplex and duplex |
| V-Belt Pulley | — | V-groove, hub, keyway |
| Deep Groove Ball Bearing | DIN 625-1 / ISO 15 | Multi-body: two rings and every ball, as separate solids |
| Stepped Transmission Shaft | DIN 6885, DIN 471, DIN 332 | Up to five steps, shoulder fillets, keyway, circlip groove, centre holes |
| Pillow Block Housing | — | Slotted feet for belt alignment |
| Circular Flange · Shaft with Flange | — | Bolt circle, central bore |
| Hex Bolt · Socket Head Cap Screw | ISO 4014 · DIN 912 | |
| Precision Shoulder Screw | ISO 7379 | Undercuts and transition radii |
| Spacer / Washer | DIN 125 proportions | |
| L-Bracket · Box Housing | — | |

## Getting started

1. Open `Model gen.lvproj` in LabVIEW and run `Main.vi`.
2. Pick a **Category**, then a **Part** — the parameter guide fills in with sensible defaults.
3. Edit the **Measurements**, set **Include drawing** as you like, and press **Generate**.
4. Press **Save As** to write the model out under your own name and location.

The model appears in the 3D preview and everything is written to `python/output/` as scratch; **Save
As** is what copies it somewhere permanent. FreeCAD is found automatically; if yours lives elsewhere,
point `MODELGEN_FREECAD_PYTHON` at its `bin\python.exe`.

```
python/src/      every .py, plus the drawing template
python/output/   generated models and drawings
docs/            LabVIEW screenshots and example drawings
```

**Adding a part:** write the geometry function in a `lib_*.py` module and add a `CATALOG` entry — it
appears on the next run, no LabVIEW edit. The pillow block was added exactly that way, as a test of
the claim.

**Tests:**

```
"C:\Program Files\FreeCAD 1.1\bin\python.exe" python\src\test_parts.py
```

118 checks over the standards tables, catalog wiring, every part's geometry and every drawing. Run
the same file under **plain CPython** and the geometry checks skip while the UI half still loads —
which is what lets it run inside LabVIEW.

## Viewing the code without LabVIEW

Since LabVIEW is graphical, the [`docs/`](docs) folder has screenshots of every VI's front panel
(`p.png`) and block diagram (`d.png`) — **review the architecture and UI there without installing
LabVIEW.** The project was built in **LabVIEW 2026 Q1**; `.vi` files are not backward-compatible, so
if you need an older version, reach out and I'll back-save it.

## A note on the standards data

Mounting and cutting dimensions are transcribed from the published standards — good for modelling,
drawing and 3D printing, but not a substitute for the standards themselves. Tolerance classes and
material condition are not represented, and a few values are derived rather than tabulated (marked
`APPROX` in `standards.py`: timing belt groove form, and ball bearing ball size and count). Check
against the standard or a supplier catalogue before anything gets manufactured.

## Licence

[MIT](LICENSE). Use it for whatever you like; keep the copyright notice. The standards data carries
the caveat above regardless of the licence.
