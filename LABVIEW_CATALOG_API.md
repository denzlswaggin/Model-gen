# Implementing the Dynamic UI via the Python Node

**This is the chosen implementation path.** The JSON-file alternative is
documented in `LABVIEW_DYNAMIC_UI.md`; you do not need it.

You build **one new subVI** containing **one Python Node**. That is the entire
LabVIEW-side infrastructure. No typedefs, no JSON parsing, no case structure.

---

## 1. Why this works

`python\labview_api.py` and `python\parts_catalog.py` import **only the Python
standard library** — no FreeCAD. So they load directly inside LabVIEW's own
Python 3.11 session, in-process, with no external interpreter.

(FreeCAD is still launched as a separate 64-bit process for the actual modelling,
exactly as today. Only the *UI metadata* comes through the Python Node.)

Everything returns a "spreadsheet string": rows split by `\n`, columns by TAB.
LabVIEW turns any of it into an array with a single **Spreadsheet String To
Array** node.

## 2. The four calls

All routed through one dispatcher, `labview_api.query(function, arg1, arg2)`:

| Call | Returns |
| --- | --- |
| `query("list_categories")` | `Fasteners`⏎`Shafts & Flanges`⏎`Gears & Pulleys`⏎`Enclosures` |
| `query("list_parts", "Enclosures")` | `l_bracket`⇥`L-Bracket`⏎`housing`⇥`Box Housing` |
| `query("get_part_ui", "spur_gear")` | `1. Module (tooth size) [mm]`⇥`2.0`⏎`2. Number of teeth`⇥`24`⏎… |
| `query("validate", "spur_gear", "2\n1\n10\n10")` | `Number of teeth: 1 is outside 3..500` |

`validate` returns an **empty string when everything is valid** — LabVIEW just
tests for empty, no error codes to decode.

None of these ever end with a trailing newline. That is deliberate: a trailing
newline would make Spreadsheet String To Array emit one extra empty row and
desynchronise your guide array from your Measurements array.

---

## 3. Build `Catalog Query.vi` (the only new VI)

Clone the structure already working in `Model Generator.vi`.

**Connector pane:** `function` (String), `arg1` (String), `arg2` (String),
`session in`, `error in` → `result` (String), `session out`, `error out`.

**Block diagram:**

1. **Python Node** (Connectivity » Python palette).
2. **module path** — build it the same way `Model Generator.vi` locates
   `main_generator.py`:
   `Current VI's Path` → `Strip Path` → `Build Path` (`python`) →
   `Build Path` (`labview_api.py`).
3. **function name** — the string constant `query`.
4. Right-click the node → **Add Parameter** three times. Wire `function`,
   `arg1`, `arg2` in that order.
5. **return type** — wire an **empty String constant** to the return-type
   terminal so the node returns a String.
6. Wire `session in`/`session out` and `error in`/`error out` straight through.

That is the whole VI.

### Session lifetime

Open the session **once**, not per call:

- `Init` state: **Open Python Session** with python version `3.11` → store the
  refnum in the shift register.
- Every query passes that refnum into `Catalog Query.vi`.
- `Exit` state: **Close Python Session**.

Opening a session costs a noticeable fraction of a second — fine once at
startup, bad on every combo-box click.

> Simpler fallback if you don't want to touch the shift register: put
> Open/Close *inside* `Catalog Query.vi`. It works, it's just slower per call.

---

## 4. Prove it before touching `Main.vi`

New scratch VI. Drop `Catalog Query.vi`, wire `function` = `list_categories`,
run it, and put a probe on `result`. You should get the four category names.

If that works, everything else is the same node with different strings. **Do
this before modifying `Main.vi`.**

---

## 5. Wire the UI

> ### Put the work in STATES, not in the event cases
>
> The UI must be built identically at startup and after a user click. The
> tempting way to achieve that is to have `Init` fire the events itself with
> the `Value (Signaling)` property. **Do not do this — it deadlocks.**
>
> With front-panel locking on (the default for a Value Change case), writing
> `Value (Signaling)` blocks until that event case has *finished executing*.
> The event structure lives in the `Idle` case, which cannot run until `Init`
> completes, and `Init` cannot complete until the event is handled. The VI
> hangs in `Init` with a frozen front panel.
>
> So: give the work its own states, and let each event case do nothing but
> choose the next state. One code path, no events generated from code.
>
>     Init -> Refresh Parts -> Refresh Guide -> Idle

### State: `Init`

1. Open Python Session → shift register.
2. `Catalog Query.vi("list_categories")` → **Spreadsheet String To Array**
   (type: 1D String array) → **Category** property node → `Strings[]`.
3. Set Category `Value` to element 0 — **plain `Value`, never
   `Value (Signaling)`**. Add it as a second terminal *below* `Strings[]` on
   the same property node, so the list is guaranteed to be written first.
4. Next state → `Refresh Parts`.

### State: `Refresh Parts`

Entered from `Init` and from the `Category` event.

1. Read the **Category** control → `Catalog Query.vi("list_parts", <category>)`
   → **Spreadsheet String To Array** with **delimiter = Tab**, type **2D String
   array**.
2. **Index Array** on the *column* dimension:
   - column 0 → part **ids** — keep this array in the shift register
   - column 1 → part **labels** → **Select Part** property node → `Strings[]`
3. Set Select Part `Value` to label 0 (plain `Value`), and put `ids[0]` into
   the current-part-id shift register.
4. Next state → `Refresh Guide`.

> Display column 1, send column 0. Renaming "Hex Bolt" must never change what
> Python receives.

### State: `Refresh Guide`

Entered from `Refresh Parts` and from the `Select Part` event.

1. Read the current part id from the shift register.
2. `Catalog Query.vi("get_part_ui", <part id>)` → Spreadsheet String To Array,
   Tab delimiter → 2D String array.
3. **Index Array** on the column dimension:
   - column 0 → **Parameter guide** indicator
   - column 1 → **Measurements** control (prefilled with valid defaults)
4. **Number of Rows** property on **both** arrays = number of rows returned
   (`Array Size` of the 2D array, first dimension).
5. Next state → `Idle`.

Step 4 is the answer to "hide the unused inputs": you cannot hide individual
elements of a LabVIEW array — the array is one control — so you shrink how many
rows are *visible*. A 2-parameter bolt shows 2 rows; the 12-parameter shoulder
screw shows 12.

### The two event cases become one-liners

Because the work now lives in states, the event cases only choose where to go:

- **`Category` Value Change** → next state = `Refresh Parts`. Nothing else.
- **`Select Part` Value Change** → `Search 1D Array` on the labels array with
  the combo box's new value gives `Part Index` (a combo box's value is a
  *string*, not an index); `Index Array(ids, Part Index)` gives the current
  part id → shift register; next state = `Refresh Guide`.

Guard the id with **`Empty String/Path?`** and skip straight back to `Idle` when
it is empty. `Index Array` silently returns `""` for an empty or out-of-range
array instead of erroring, and that `""` is otherwise passed to Python.

### `Validate` state

1. **Array To Spreadsheet String** on Measurements, **column delimiter empty**
   → newline-delimited values.
2. `Catalog Query.vi("validate", <part id>, <that string>)`.
3. Empty result → go to `Execute Python`. Non-empty → show it in a dialog and
   return to `Idle`.

This runs the *same* `coerce_args` the backend runs, so the dialog can never
disagree with what FreeCAD would have done.

### `Execute Python` state — the case structure is gone

1. Part id string (already in the shift register) → `Model Generator.vi`'s
   `Part type` input.
2. Measurements → **Array Subset**, length = the row count from `get_part_ui`
   → `Model Generator.vi`'s `Array` input.
3. `Model Generator.vi` itself needs **no changes at all**.

`Load 3D Model` is unchanged.

---

## 6. Migration checklist

1. Build `Catalog Query.vi` (Section 3).
2. Prove it in a scratch VI (Section 4).
3. `Main.vi`: **save a copy first.**
4. Add Open/Close Python Session + the session refnum to the shift register.
5. Rewire the two Value Change events (Section 5).
6. Replace the per-part case structure with Section 5's `Execute Python`.
7. Replace the `Validate` state.
8. Delete `Part type.ctl` and `Category type.ctl` from the project.

---

## 7. Gotchas

- **Set `Strings[]` before `Value`.** A combo box with *Allow Undefined Values*
  off rejects a `Value` that isn't in its current list.
- **Write `Value`, never `Value (Signaling)`** when populating from the diagram.
  Two separate hazards: signalling a control from its own event case is an
  infinite loop, and signalling from *another state of the same loop* (e.g. to
  bootstrap the UI from `Init`) **deadlocks** — the property write waits for the
  event case to finish, but the event structure is in `Idle` and cannot run
  until `Init` completes. The VI hangs in `Init` with a frozen front panel.
  Use states, not generated events (Section 5).
- **Add `Value` as a second terminal below `Strings[]` on the same property
  node.** Terminals execute top-to-bottom, so this guarantees the list is
  written before the value. Two *separate* property nodes have no dataflow
  ordering, and a combo box with *Allow Undefined Values* off rejects a value
  that isn't in its list yet.
- **Turn OFF "Use Default If Unwired" on every output tunnel — on the state
  case structure AND on the event structure.** This is the single nastiest trap
  in this design, and the two structures have *separate* sets of tunnels:
  fixing the state machine does nothing for the event cases nested inside
  `Idle`. Any case that reads a shift register but forgets to wire it across
  will, with that option enabled, silently emit an empty string - wiping the
  part id or the ids array with no error at all. A case can compute the right
  value, transition to the right state, and still destroy the data on its way
  out. With the option off, LabVIEW breaks the run arrow and names every
  offending case, turning silent state loss into a compile-time error. Hollow
  tunnels in a printed diagram are the giveaway that it is still enabled.
- **Every event case must pass the shift registers through**, including the
  ones that "do nothing" (Timeout, Exit). An event case that only sets the next
  state still has to wire the data tunnels straight across.
- **Spreadsheet String To Array needs the Tab delimiter wired explicitly** for
  the 2-column calls. Its default is a comma, which would give you one column.
- **The Python Node uses your *system* Python 3.11**, not FreeCAD's. That's
  correct and intended — the catalog needs no FreeCAD. If Open Python Session
  fails, you're missing a 64-bit CPython 3.11.
- **Keep labels ASCII.** Czech diacritics round-trip through Python fine, but
  LabVIEW strings are byte arrays; test that specifically before relying on it.
- **A wiring typo in the function name raises**, surfacing as a LabVIEW error on
  the node rather than silently returning an empty string. That's intentional.

---

## 8. The payoff — adding a part

Add the geometry function to a `lib_*.py`, add one entry to `CATALOG` in
`parts_catalog.py`, run `python parts_catalog.py`. Restart the app (or just
re-enter `Init` to reopen the session).

The part appears in the right category with a correct guide, correct row count,
correct defaults and working validation. **LabVIEW is never opened for editing.**

## 8. Drawings

Every part now produces a drawing alongside the model: `drawing_<id>.svg`
(an A4 sheet with three views, the title block and a note block) and
`drawing_<id>.dxf` (the same geometry at 1:1, for CAD or CAM).

There is no PDF. PDF export lives in `TechDrawGui`, which cannot load in
any console interpreter, so it was never possible from LabVIEW - the old
code failed on every run and the worker swallowed it. See
`python/lib_techdraw.py`.

### Wiring it up

**Nothing is required.** `generate_model(part_type, args)` already writes
the drawing; a Python Node with two inputs keeps working unchanged.

**To let the user turn it off** (it costs roughly 1-9 seconds depending on
the part), add a third input to the Python Node:

```
main_generator.generate_model(part_type, measurements, drawing)
                                                       ^ Boolean
```

**To open the drawing**, ask for its path and wire that to a browser (SVG)
or your CAD (DXF):

```
query("drawing_paths", "spur_gear")
  -> C:\...\drawing_spur_gear.svg <TAB> C:\...\drawing_spur_gear.dxf
```

Returns an empty string when the part has drawings switched off, so the
Open button can just test for empty and grey itself out.

The paths are where the files *will* be written - generate the part
first. They are not returned from `generate_model` because its stdout is
reserved for the model path, which LabVIEW receives verbatim.

### Title block

`python/moje_sablona.svg` is the sheet template. Its title block follows
ISO 7200 and every field is a `{{PLACEHOLDER}}` filled in at generation
time - title, drawing number, drawn by, date, material, mass, scale,
sheet, owner, format and revision. A placeholder with no value is
blanked, never left showing its own name.

To change what the drawings say about you, edit the two constants at the
top of `python/lib_techdraw.py`:

```python
DEFAULT_COMPANY  = 'Model-gen'
DEFAULT_DRAWN_BY = 'Daniel'
```

`create_drawing` also takes `drawn_by`, `approved_by`, `company`,
`revision` and `issue_date` per call if you need to override them.

The date is the day the sheet is generated. Mass is computed from the
solid's own volume and the material's density (`standards.MATERIAL_DENSITY`),
so it follows both the geometry and the material - an unknown material
leaves the field blank rather than guessing.

To add a field: put a `{{NEW_FIELD}}` in the template and add the key to
`TITLE_BLOCK_FIELDS`. Nothing else needs changing.
