# Parts Roadmap — Power Transmission

Planned direction for the part catalog, agreed 2026-07-22.

**Progress:** Phase 0 and **all of Phase 1 complete** — involute spur
gear, stepped shaft, timing belt pulley, roller chain sprocket. The
catalog is at 14 parts. Next work would come from the Deferred section
below; the two standouts are routing the remaining parts' drawings
(still a silent no-op) and completing the power-transmission set with a
helical gear and a rack, both of which reuse the involute work.

## Why this direction

Adding a part is already cheap: one geometry function plus one `CATALOG`
entry, no LabVIEW edit (proved by the pillow block). So the bottleneck is
not the *number* of parts — it is their **depth**.

The current catalog is mostly primitive-level:

| Part | Reality |
|---|---|
| `spur_gear` | teeth are trapezoids, not involutes — will not mesh, cannot be used for a real drive (`lib_gears.py:28` admits this) |
| `hridel` | a cylinder on a disc |
| `spacer` | a tube |

The plan below goes deep on **power transmission** — gear, shaft, timing
pulley, chain sprocket — because that is where the catalog currently claims
capability it does not have.

## Decisions taken

**1. Detailed parts use designation enums plus a derive hook.**

Real parts have 15–25 dimensions, but the LabVIEW UI passes a flat
`Measurements` array and nobody will fill in 25 rows. Engineers do not pick
25 dimensions anyway — they pick a *designation* (`6205`, `08B-1`,
`HTD-5M`) and the dimensions follow.

So a part exposes 4–9 UI parameters, one of which may be an `_e` enum, and
an optional `derive` hook expands that into the full argument set.

**2. Toothed profiles are built as one wire, not per-tooth booleans.**

`create_spur_gear:48` currently runs one `cut()` per tooth. That is
tolerable at 24 teeth and unacceptable at 100+. Every toothed part must
build its complete closed outline as a single wire, then one `Part.Face`,
then one extrude.

---

## Phase 0 — Foundations

Must land before any new part.

### 0.1 `standards.py` — data tables

Pure data and arithmetic, **no FreeCAD import**. This is a hard constraint:
`parts_catalog.py:4-7` promises the catalog stays importable by plain
CPython. Derive hooks live here, never in a `lib_*` module.

- DIN 6885 parallel keys — width, shaft depth `t1`, hub depth `t2`, per
  shaft-diameter band
- DIN 471 / 472 retaining ring grooves
- ISO 606 roller chain — `06B` `08B` `10B` `12B` `16B` → pitch, roller
  diameter, inner width, plate thickness
- Timing belt profiles — `HTD3M` `HTD5M` `HTD8M` `GT2` `T5` `T10` → pitch,
  tooth depth, groove radii, **PLD**
- Extend `METRIC_THREADS` from M4–M10 to M3–M24

### 0.2 The derive hook

One optional key per catalog entry: `'derive': 'module:function'`.

```python
call_args, named = coerce_args(spec, raw_args)
if spec.get('derive'):
    shape = factory(**load_hook(spec['derive'])(named))   # keyword call
else:
    shape = factory(*call_args)                           # unchanged
```

Properties worth stating explicitly:

- UI parameter order decouples completely from the geometry function
  signature.
- **`build_config()` needs no change** — it only reads `spec['params']`, so
  LabVIEW is untouched. The zero-LabVIEW-edit property survives.

Two caveats to handle in the implementation:

- Derived values bypass the `min`/`max` validation in `coerce_args:289`.
  Derive hooks must raise `ValueError` with a readable message themselves.
- `named_values` handed to the drawing should become the *derived* dict, so
  blueprints print real dimensions rather than a designation string.

### 0.3 `lib_common.py` — shared geometry

| Helper | Callers |
|---|---|
| `involute_flank(module, teeth, pressure_angle, shift)` | spur gear, later helical gear and rack |
| `keyway_cutter(bore_d, width, depth, length)` | gear, pulley, sprocket, shaft, coupling |
| `bolt_circle(pcd, hole_d, count, depth, start_angle)` | flange, coupling, sprocket, bearing units |
| `hex_prism(across_flats, height)` | written 3× today in `lib_fasteners.py` |
| `obround_slot(centre, length, width, depth, axis)` | inline in `create_pillow_block:141` today |
| `chamfer_cone(d, angle, depth)` | nut, bearing rings, shaft ends |

The first two are on the critical path. The rest are de-duplication of code
that already exists 2–3 times.

### 0.4 `test_parts.py`

Build every catalog entry at its defaults; assert `shape.isValid()`,
`Volume > 0`, and no free edges. Cheap now, essential once tangent-arc
tooth profiles are in play.

### 0.5 Per-part `deflection` in the catalog

`core_tools.py:39` hardcodes 0.005 linear deflection. `flange.stl` is
already 923 KB and `v_belt_pulley.stl` 720 KB. A 100-tooth involute gear at
that setting will produce a multi-MB STL and a sluggish LabVIEW 3D preview.
Land this **before** the gear.

---

## Phase 1 — The parts

Sequence: **gear → shaft → pulley → sprocket**. The gear goes first despite
being hardest, because it proves the single-wire construction that the
pulley and sprocket both depend on.

### 1. Involute spur gear — supersedes `spur_gear`

**ISO 53 / DIN 867**, 20° pressure angle.

Construction:

- `rp = m·z/2`, `rb = rp·cos α`, `ra = rp + m(1+x)`, `rf = rp − m(1.25−x)`
- Involute as a BSpline through ~16 sampled points of
  `x(t) = rb(cos t + t·sin t)`, `y(t) = rb(sin t − t·cos t)`, positioned
  using `inv(α) = tan α − α` so tooth thickness at the pitch circle is
  correct
- Mirror for the opposing flank; tip arc at `ra`; **root fillet arc tangent
  to both flank and root circle**; root arc between teeth
- Rotate-copy the one-pitch segment `z` times → one closed wire → one
  `Part.Face` → one extrude
- Then fuse hub, cut bore + keyway + lightening holes

*UI params (~9):* module, teeth, face width, bore Ø, hub Ø, hub length,
pressure angle, profile shift `x`, lightening-hole count.
*Derived:* keyway width/depth from bore (DIN 6885), root fillet factor.

**Difficulty: high.** — **DONE.** `lib_gears.create_involute_spur_gear`,
derive hook `standards.derive_spur_gear`. Builds z=8 through z=127.

Two things the implementation settled that the plan had wrong:

- **The root fillet radius is not a free parameter.** The involute leaves
  the base circle *radially* (its derivative `rb·t·(cos t, sin t)` vanishes
  at `t=0`), so a fillet tangent to both the flank and the root circle has
  its radius forced by the tangency condition:
  `rho = (rb² − rr²) / (2·rr)`. Closed form, no numerics — but not a knob.
  `root_fillet_factor` therefore only applies above ~41 teeth, where the
  base circle sinks inside the root circle and the flank start has to be
  lifted to leave room for a fillet at all.
- **Below ~41 teeth the fillets from adjacent teeth collide, and that is
  correct.** A real gear with a deep dedendum relative to its tooth
  spacing has a *full fillet root* — no flat between the teeth at all.
  The first implementation raised an error here, which rejected z=17 at
  x=0: the single most standard gear there is. Now the two fillets are
  trimmed where they cross the gap centreline and the root arc is dropped.

### 2. Stepped shaft — supersedes `hridel`

The best showcase for derive: nominate *which step* carries a keyway or a
circlip groove, and DIN 6885 / DIN 471 supply the dimensions from that
step's diameter.

Features that make it real: per-step diameter and length, fillet or chamfer
at transitions (stress relief), keyway seats, circlip grooves, DIN 332
centre holes at both ends.

*UI params:* 4–5 × (Ø, length) with Ø = 0 meaning unused, transition style
and size, keyway step index and length, circlip step index, centre-holes
flag.

**Difficulty: medium.** — **DONE.** `lib_shafts.create_stepped_shaft`,
derive hook `standards.derive_stepped_shaft`. Built as one revolved
profile, so the shoulder fillets and end chamfers are just arcs and lines
in the wire — they cost nothing and cannot land on the wrong edge the way
a face-referenced fillet operation can.

Three things worth recording:

- **`obround_slot_tool` cut every blind pocket EPS too deep.** It adds an
  EPS overhang at *both* ends, which is right for a slot that breaks
  through and wrong for a keyway: the DIN 6885 t1 of 4.0 mm on a 25 mm
  shaft came out at 5.0. Nothing failed — the shape stayed valid and the
  volume stayed plausible. It now takes `through=False`.
- **A shaft keyway takes t1, a hub keyway takes t2**, and they are
  different numbers (4.0 vs 3.3 on a 25 mm shaft). `lib_common.keyway_tool`
  is the hub one; `lib_shafts._keyway_tool` is the shaft one. Easy to
  swap and wrong either way round.
- **A chamfered shoulder is *heavier* than a filleted one**, which sounds
  backwards. Both relieve an internal corner so both add material next to
  a sharp one, but the fillet arc is tangent to the shoulder face and the
  cylinder so it hugs the corner, while the chamfer chord cuts across and
  leaves the circular segment behind. The test asserts the difference as a
  quantity (one 90° segment per transition, swept by Pappus — predicted
  77.661, measured 77.660), which is what proves the arcs are genuinely
  tangent rather than merely plausible.

### 3. Timing belt pulley

*UI params (~7):* profile enum, teeth, belt width, flange style
(`both|one|none`), bore Ø, hub Ø, hub length. Everything else derived.

The detail that separates a real pulley from a fake one is **PLD (pitch
line differential)**: the belt's pitch line sits *outside* the pulley, so
`OD = PD − 2·PLD` where `PD = p·z/π`. Get this wrong and the drive is
geometrically off even though it looks correct.

Same single-wire outline construction as the gear.

**Difficulty: medium-high.** — **DONE.**
`lib_gears.create_timing_pulley`, derive hook
`standards.derive_timing_pulley`. All six profiles, 6 to 200 teeth.

The PLD went in as planned and is asserted against the *finished solid*,
not the table — a correct table is no use if the geometry gets cut to the
pitch diameter anyway.

The thing the plan got wrong was tabulating a groove **radius**. Depth,
width and radius are not independent, and a radius quoted on its own is
very easy to get wrong: the Phase 0 table had 2.33 mm for HTD5M, which
leaves a 0.25 mm land between teeth where it should be about 1.8. The
table now holds depth and width — dimensions that can be sanity-checked
against the land they leave — and `standards.pulley_groove` **solves** the
arc radius from them:

```
r = (R² + Rr² − 2·Rr·A) / (2·(A − Rr))     A = √(R² − (w/2)²)
```

HTD5M z=20 comes out at 1.578 mm with a 1.770 mm land. Note the radius
depends slightly on tooth count through R — that is not an artefact, it
is why belt manufacturers publish groove data per tooth count rather than
one radius per profile. A test round-trips it: the solved arc must bottom
out at exactly the tabulated depth and break out of the OD exactly the
tabulated width apart.

### 4. Roller chain sprocket

*UI params (~6):* chain enum, teeth, bore Ø, hub Ø, hub length, strands
(1|2). Rest derived from ISO 606.

`PD = p / sin(π/z)`. The tooth space is the standard's three-arc
construction — seating curve (≈ `0.505·d1` plus allowance), working curve,
topping curve. Tooth width ≈ `0.93·b1` for a single strand, chamfered.

**Difficulty: high**, but fully specified by the standard — transcription,
not invention. — **DONE.** `lib_sprockets.create_sprocket`, derive hook
`standards.derive_sprocket`. Simplex and duplex, 7 teeth upward.

"Transcription, not invention" was right, and transcribing it from
memory was the risk. The first version used a working-curve radius of
`0.008·d1·(z² + 180)`. Growing as z² flattens the flank until the tip
lands past the tooth centreline, so the profile self-intersected above
**~38 teeth** — well inside normal use, and 60- to 114-tooth sprockets
are ordinary. The correct ANSI B29.1 flank radius is

```
F = d1·(0.8·cos(18 − 56/z) + 1.4·cos(17 − 64/z) − 1.3025) − 0.0015 in
```

which is about 0.8 × the roller diameter and barely moves with tooth
count — 7.38 down to 6.82 mm for 08B across the whole range. A test
pins that ratio to 0.75–0.95 specifically so the z² form cannot come
back.

**Known boundary:** ANSI **35** is limited to 38 teeth. Its roller is
small for its pitch (0.53, against 0.60–0.67 for every other tabulated
chain), the seat is correspondingly shallow, and the ANSI maximum
profile runs out — the tooth would overhang its own gap. Every other
chain builds past 240 teeth. The error names the ratio and says to use
fewer teeth rather than failing obscurely.

Tangency is asserted as arithmetic, not by looking at the solid: two
circles are tangent when their centres and the shared point are
collinear, so that cross product is what the test checks. A kink between
two arcs still closes into a valid wire and a valid solid, so the shape
being buildable proves nothing here.

---

## Risks

1. **Boolean-per-tooth does not scale.** Decision 2 above is
   non-negotiable at 100+ teeth.
2. **Derived values escape validation.** Derive hooks own their own error
   messages, or a bad designation silently produces nonsense geometry.
3. **Arc tangency is where these fail.** Root fillets, HTD groove radii and
   sprocket working curves are all tangent-arc constructions. A tangency
   slightly off yields a wire that will not close and a `Part.Face` that
   throws. This is what 0.4 is for.
4. **Preview size.** See 0.5 — land it before the gear.
   **Caveat found building the shaft:** `deflection` only bites on the
   sharp/MeshPart path. `Shape.exportStl`'s tolerance argument is
   effectively ignored — 0.05, 0.2 and 0.5 all produced the same 5.5 MB
   file from freshly built shapes. So a part that needs its mesh size
   controlled must be `sharp: True`, regardless of whether its edges are
   actually sharp. The shaft went 5.9 MB → 245 KB on that basis. Worth
   revisiting whether `export_model` should just always use MeshPart.
5. **Drawings.** — **RESOLVED**, though not as planned. The diagnosis was
   right (silent no-op, swallowed by the worker's best-effort `except`),
   but the assumed fix — run the worker under a FreeCAD binary with a real
   Qt context — does not work. `freecadcmd` has the *same* stub
   `FreeCADGui`: no `getMainWindow`, and no `Gui.export` either. PDF export
   lives in `TechDrawGui`, which refuses to load in any console
   interpreter at all.

   **PDF is structurally unavailable headlessly. DXF and SVG are not.**
   The projection was never the problem — the plain `TechDraw` module
   builds the page and projects the views quite happily in the bundled
   `python.exe` that LabVIEW drives. So `lib_techdraw` now writes
   `drawing_<part>.dxf` via `TechDraw.writeDXFPage` and composes
   `drawing_<part>.svg` from the template plus `TechDraw.viewPartAsSvg`
   fragments. DXF is the better workshop deliverable anyway: a CAM package
   can read it and a PDF cannot.

   The SVG sheet is composed by hand because `writeDXFPage` drops the
   template — page and view exports came back byte-identical, so no border
   and no title block. Composing it also puts the **derived** parameter
   dict on the sheet, which is what `resolve_args` has been returning
   since Phase 0 for exactly this purpose and had never once been used.

   Enabled on all four Phase 1 parts. A test asserts `lib_techdraw` never
   imports `FreeCADGui` or `TechDrawGui`, since that is the mistake that
   hid for months.

---

## Deferred

Recorded so they are not re-derived later. Roughly in value order.

**Completing power transmission:** helical gear (involute swept along a
helix, needs part 1 first), gear rack (nearly free once the basic rack
profile exists), bevel gear, worm and worm wheel, trapezoidal lead screw
(Tr, ISO 2904) and nut.

**Shafts and mounting:** rigid and clamp shaft couplings, flange bearing
units (UCF / UCFL — direct siblings of the pillow block, reusing most
helpers), shaft collars, circlips (DIN 471/472), deep groove ball bearings
(DIN 625, 6000–6310).

**Fasteners:** hex nut (DIN 934 / ISO 4032 — the detail everyone omits is
the 30° conical chamfer on *both* faces), nyloc (DIN 985), flanged nut
(DIN 6923).

**Structural:** T-slot aluminium extrusion (2020/3030/4040 — one accurate
cross-section and one extrude, so tiny STL and no boolean risk; the best
effort-to-value ratio outside power transmission), DIN rail TS35,
sheet-metal brackets with bend reliefs, enclosures with PCB standoffs and
cable-gland holes.

**Piping:** weld-neck and slip-on flanges (EN 1092-1 DN/PN, or ASME B16.5).

### Architectural blocker for some of these

A ball bearing or a two-half coupling is genuinely several separate solids,
but `export_model` assumes one sewn shape and `python/CLAUDE.md` mandates
`sewShape()`. Multi-body parts need a compound path through the exporter.
Settle this before the first multi-body part.

**Shell-vs-Solid: RESOLVED.** All eleven parts now return through
`lib_common.finish()`, which promotes the closed shell back to a `Solid`.
`test_parts.py` asserts every catalog part is a `Solid` and that
intersecting it still yields one, so this cannot regress.

This turned out not to be cosmetic. `sewShape()` leaves a shell, OCC still
reports a plausible `Volume` for it and it still passes `isValid()`, but a
boolean against a shell returns a shell — the operation only partly
happens. Two things fell out of fixing it:

- The gear tooth-count test, which slices the part at the pitch circle,
  was getting zero solids back. That is what exposed the whole issue.
- **`create_socket_head_screw` was building a defective screw.** It sewed
  the fused body mid-function, so the hex recess cut against a shell and
  removed *exactly half* the socket, leaving a DIN 912 cap screw with a
  solid plug in the bottom of its Allen recess. Volume went 2476.29 →
  2382.76 mm³ on an M8×30, and the new figure matches the closed-form
  value to two decimals. Nothing had caught it because the shape stayed
  valid and the volume stayed plausible.

The rule is now in `python/CLAUDE.md`: sew exactly once, at the end, via
`finish()` — never mid-build.
