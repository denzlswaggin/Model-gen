# Model gen frontend

The web app for the part generator: browse the parts, set a size, see the part
in 3D and download it. React, TypeScript and Vite; three.js for the 3D view.

It talks to the backend in `../backend`, which must be running on port 8080:

```
docker run -p 8080:8080 modelgen-backend
```

Then:

```
npm install
npm run dev
```

and open http://localhost:5173. In development `/v1` is proxied to the backend
(set `MODELGEN_API` to point it somewhere else). `npm run build` type-checks
and writes the static site to `dist/`; serve it from the same origin as the
API, or put a proxy for `/v1` in front.

## Layout

```
src/api.ts            client for the backend
src/frames.ts         which parts hang on which frame, and which exist yet
src/Glyphs.tsx        the part pictograms
src/Layout.tsx        nav, footer, the frame of parts, the kit box
src/pages.tsx         Home, Parts, Pricing
src/Configurator.tsx  the form built from a part's parameters, and downloads
src/Viewer.tsx        3D view of the generated mesh
src/theme.css         all styling
```

A part appears as available once it has an `id` in `frames.ts` that matches a
part the backend serves; the configurator form is built from the backend's
description of that part, so a new part needs no new form code.

Not here yet: sign-in and the subscription, and 2D drawings.
