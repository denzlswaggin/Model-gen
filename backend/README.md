# Model gen backend

The part generator as a service, in Rust on OpenCascade — the same geometry
kernel FreeCAD uses, linked into the server instead of launched per part.

It began as the port of `python/src` (sixteen parts) and has grown past it:
sixty-two parts with validation, STEP and STL. The 2D drawings still live only
in the Python generator.

| | |
|---|---|
| Gears | spur, helical, herringbone, internal ring, rack, straight bevel, worm, worm wheel |
| Chain & belt drives | roller chain sprocket, timing pulley, V-belt pulley, flat belt pulley, idler pulley |
| Screws & bolts | hex bolt, cap screw, countersunk, button head, shoulder and set screws, threaded rod, eye bolt |
| Nuts, washers & pins | hex, lock, flange, square and T-slot nuts, hex standoff, plain and spring washers, spacer, dowel pin, retaining rings for shafts and bores |
| Shafts & bearings | stepped, splined and flanged shafts, ball bearing, flange, pillow block |
| Couplings & shaft fittings | shaft collar, rigid coupling, jaw coupling hub, bushing, parallel key |
| Brackets & plates | mounting plate, flat corner and T plates, L-, U-, Z- and ribbed angle brackets, NEMA stepper motor plate and bracket, shaft support, pipe saddle clamp |
| Enclosures & hardware | box housing, project box and its lid, pull handle, butt hinge leaf, tube end cap, screw-on foot |

Where a model is a deliberate simplification, it says so in its module:

- **Bevel gear**: Tredgold's approximation (the tooth form of a virtual spur
  gear), lofted straight to the cone apex, with end faces cut square to the
  axis rather than on the back cone.
- **Worm wheel**: helical involute teeth at the worm's lead angle with a
  throat turned into the tips, not the true envelope of the worm.
- **Herringbone gear**: two helical halves either side of a centre groove,
  joined by a core under the roots. Halves that meet face to face take the
  kernel many times longer to fuse.
- **Threads** are plain cylinders at the nominal diameter; tapped holes are
  drilled at the tap drill size (nominal less one pitch).
- **Retaining rings** have a constant radial width with a round lug at each
  end; a real ring tapers toward the lugs.
- **Brackets and boxes** are cut-from-solid shapes: sharp edges, no bend
  radii and no draft. The NEMA motor faces are the usual frame dimensions,
  not taken from the standard.
- **Lock nut, flange nut, eye bolt**: the standards fix only the main
  dimensions used here; the collar, flange taper and ring proportions are
  drawn to look right, not to a table.

The standards tables in `standards.rs` were transcribed from published
tables, not checked against the standards themselves. The ISO 14 spline table
in particular has had no second source.

One deliberate difference from the Python: a timing pulley's flanges sit
outside the belt width. There they reached 1 mm into the toothed rim at each
end, narrowing the belt channel by 2 mm.

STL is served in its binary form, about a quarter the size of the text form
the kernel writes.

## API

| | |
| --- | --- |
| `GET /health` | `ok` |
| `GET /v1/parts` | the catalog: each part's parameters, defaults and ranges |
| `GET /v1/parts/:id` | one part |
| `POST /v1/parts/:id/validate` | resolved parameters and derived figures, or `422` with a sentence |
| `POST /v1/parts/:id/model/step` | the exact solid as STEP |
| `POST /v1/parts/:id/model/stl` | a mesh for preview or printing |

The body is a JSON object of parameters; anything left out takes the catalog
default.

```
curl -X POST localhost:8080/v1/parts/sprocket/validate \
  -H "content-type: application/json" \
  -d '{"chain": "08B", "teeth": 32, "strands": 2, "bore_diameter": 25}'
```

There is no sign-in or subscription check yet: put this behind the web app,
not on the open internet.

## Build and run

Needs Docker. The first build compiles OpenCascade from source and is slow;
later builds reuse it.

```
docker build -t modelgen-backend backend
docker run -p 8080:8080 modelgen-backend
```

Tests, in the same toolchain image:

```
docker build --target toolchain -t modelgen-dev backend
docker run --rm -v "<repo>/backend:/app" -v modelgen-target:/target -e CARGO_TARGET_DIR=/target modelgen-dev cargo test
```

To build without Docker you need Rust, CMake and a C++ compiler.

## Layout

```
src/standards.rs       tables and formulas (DIN 6885, ISO 606, ISO 53); no kernel
src/catalog.rs         parts, their parameters, and request -> validated part
src/parts/             one module per part: derive + build
src/geom.rs            outline builder, bore and keyway tools
src/engine.rs          build -> STEP + STL
src/main.rs            HTTP API and the model cache
tests/generate.rs      end to end through the kernel, volumes checked by hand
```

Adding a part: a `PartSpec` in `catalog.rs`, a module in `parts/`, and an arm
in `catalog::resolve` and `Part::build`.
