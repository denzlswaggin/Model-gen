# Model gen backend

The part generator as a service, in Rust on OpenCascade — the same geometry
kernel FreeCAD uses, linked into the server instead of launched per part.

It is a first slice of the port from `python/src`: two parts end to end
(involute spur gear, roller chain sprocket) with validation, STEP and STL.
The other parts and the 2D drawings still live only in the Python generator.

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
