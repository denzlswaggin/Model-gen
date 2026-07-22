# Parametric CAD Generator

A LabVIEW desktop application that generates production-ready mechanical parts from a handful of
numbers. You pick a part, type its dimensions, and a FreeCAD backend builds the 3D solid and a
dimensioned 2D engineering drawing for it — gears cut to ISO 53 involutes, sprockets to ISO 606,
bearings to DIN 625, keyways to DIN 6885.

![The application generating a helical gear](docs/app.png)

*A 24-tooth helical gear at a 20° right-hand helix, built from the eleven values on the left. The
parameter guide, the defaults and the validation all come from the catalog entry, not from the
front panel.*

## Features

- **16 parametric parts** across fasteners, shafts, gears, pulleys and enclosures — every one built
  from real standards rather than approximated shapes.
- **Real involute gearing** — true involute flanks with root fillets, profile shift and undercut
  handling. Helical gears are lofted along their helix, with normal and transverse modules kept
  straight (`mt = mn / cos β`).
- **Designation-driven parts** — pick `08B` or `HTD5M` or `6205` and every dimension follows from the
  standard, instead of typing twenty numbers.
- **3D output** as STL for the live preview and STEP for downstream CAM or FEA.
- **2D engineering drawings** as SVG and DXF: three views, hatched longitudinal sections, dimensions
  with ISO 286 fits, surface finish, GD&T runout, cutting-data tables and an ISO 7200 title block.
- **Validation before generation** — the same code that builds the part checks your input first, so a
  bore that would break through the tooth roots is refused with a sentence, not a traceback.
- **Adding a part needs no LabVIEW edit** — write one geometry function, add one catalog entry, and it
  appears in the UI with its own guide text, defaults and validation.

[Example drawing: deep groove ball bearing](docs/example_ball_bearing.svg) ·
[Example drawing: helical gear](docs/example_helical_gear.svg)

## How it works

LabVIEW owns the interface; Python and FreeCAD own the geometry. The two meet at a **data-driven
catalog** — `parts_catalog.py` is the single source of truth for every part, and the UI is built from
it at runtime rather than hardcoded.

- **`Catalog Query.vi`** wraps one Python Node calling `labview_api.query()`. It populates the
  category and part lists, fetches each part's parameter guide and defaults, and validates what you
  type — all as tab-delimited strings, so LabVIEW needs no JSON parsing or cluster typedefs.
- **`Main.vi`** runs a state machine: `Init → Refresh Parts → Refresh Guide → Idle`. The event cases
  only choose the next state; none of them know what a gear is.
- **`main_generator.py`** launches `freecad_worker.py` as a separate 64-bit FreeCAD process, which
  resolves the part, builds the solid, exports it and draws it.

Because `labview_api` and `standards` never import FreeCAD, the whole UI half runs inside LabVIEW's
own Python session with no external process — only the geometry needs FreeCAD.

### Catalog

Each part is one entry describing what it needs. Optional hooks add capability without touching any
shared code:

| Key | What it does |
| --- | --- |
| `derive` | Expands a designation into a full argument set — `6205` becomes bore, OD, width, ball size and count |
| `thread_note` | Template evaluated against the parameters and printed on the drawing |
| `data_table` | Cutting data for the drawing: module, teeth, pitch, things no dimension line can carry |
| `fits` | ISO 286 class per parameter, so a bore is drawn `⌀20 H7` rather than `⌀20` |
| `section` | Draws the front view as a hatched longitudinal section |
| `hatch_limit` | Radius the hatching stops at — teeth are never sectioned |
| `runout` | ISO 1101 circular runout of the working surfaces about the bore axis |
| `deflection` | STL mesh fineness, so a 100-tooth gear does not become a multi-megabyte preview |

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
| Circular Flange | — | Bolt circle, central bore |
| Shaft with Flange | — | |
| Hex Bolt · Socket Head Cap Screw | ISO 4014 · DIN 912 | |
| Precision Shoulder Screw | ISO 7379 | Undercuts and transition radii |
| Spacer / Washer | DIN 125 proportions | |
| L-Bracket · Box Housing | — | |

## Drawings

Drawings are generated headlessly — no GUI, no Qt — because the interpreter LabVIEW drives has no
usable `FreeCADGui`. They come out as **SVG** (a full A4 sheet) and **DXF** (exact geometry at 1:1,
for CAD or CAM).

What ends up on a sheet:

- Three views laid out per part, sized so both share the largest scale that fits, snapped to a
  preferred ratio so the title block can state it honestly
- A hatched longitudinal section where the part has internals worth showing — with teeth left
  unhatched, solid shafts not sectioned at all, and adjacent components in an assembly hatched in
  opposite directions
- Dimensions taken from the projected geometry and matched against the parameters the part was
  actually built from, so a shoulder fillet's tangent circle never gets dimensioned in place of a
  step diameter
- ISO 286 fits on mating features, ISO 1302 roughness, ISO 1101 runout with its datum
- An ISO 7200 title block with the part name, drawing number, date, material, computed mass and scale

## Getting started

1. Open `Model gen.lvproj` in LabVIEW.
2. Run `Main.vi`.
3. Pick a **Category**, then a **Part**. The parameter guide fills in with that part's dimensions and
   sensible defaults.
4. Edit the **Measurements** values and press **Generate**.

The model appears in the 3D preview, and everything is written to `python/output/`.

FreeCAD is found automatically in the usual install locations. If yours lives somewhere else, point
the `MODELGEN_FREECAD_PYTHON` environment variable at its `bin\python.exe` — no edit needed.

### Layout

```
python/src/      every .py, plus the drawing template
python/output/   generated models and drawings
docs/            LabVIEW screenshots and example drawings
```

### Adding a part

Write the geometry function in one of the `lib_*.py` modules and add an entry to `CATALOG`. It
appears in the UI on the next run — no LabVIEW edit, and nothing to regenerate. The pillow block was
added exactly that way, as a test of the claim.

### Tests

```
"C:\Program Files\FreeCAD 1.1\bin\python.exe" python\src\test_parts.py
```

80 checks covering the standards tables, the catalog wiring, every part's geometry and every drawing.
Running the same file under **plain CPython** skips the geometry ones and proves the UI half still
loads without FreeCAD — which is what lets it run inside LabVIEW.

## Viewing the code without LabVIEW

Since LabVIEW is a graphical programming language, I have included screenshots of the Front Panel and
Block Diagram of every VI in the [`/docs`](docs) folder. **You can review my code architecture and UI
there without needing LabVIEW installed.** Files ending in `p.png` are front panels, `d.png` are block
diagrams.

**For LabVIEW developers:** this project was developed using **LabVIEW 2026 Q1**. LabVIEW files
(`.vi`) are not natively backward-compatible. If you want to run or edit the project but are using an
older version of LabVIEW, please reach out to me — I will gladly back-save the project to your
specific version and send it to you.

## A note on the standards data

Mounting and cutting dimensions are transcribed from the published standards and are good for
modelling, drawing and 3D printing. They are not a substitute for the standards themselves —
tolerance classes, fits and material condition are not represented, and a few values are derived
rather than tabulated because they are not part of the boundary standard at all. Those are marked
`APPROX` in `standards.py`: timing belt groove form, and ball bearing ball size and count. Check
against the standard or a supplier catalogue before anything gets manufactured.

## Licence

[MIT](LICENSE). Use it for whatever you like; keep the copyright notice. The standards data carries
the caveat above regardless of the licence.
