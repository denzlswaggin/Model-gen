# In-panel drawing preview

Show a part's engineering drawing on the LabVIEW front panel instead of
opening it in an external program. The drawing is the toleranced SVG sheet the
worker already writes — nothing about generation changes, only where you look
at it.

## How it fits the existing catalog API

The Python side is one call, in the same string-in/string-out shape as the
rest of `labview_api`:

```
query("drawing_view", "spur_gear")
  -> file:///C:/.../src/drawing_viewer.html#file%3A%2F%2F%2F...drawing_spur_gear.svg
```

* Returns a single URL string. Wire it straight into the WebBrowser control's
  `Navigate` method — nothing to parse.
* Returns an **empty string** for a part with drawings switched off, exactly
  like `drawing_paths`. Test for empty and grey the preview pane out.
* The URL points at `src/drawing_viewer.html`, a fixed shell that fits any
  sheet to the pane on a neutral background. It never needs regenerating.
* The SVG is carried in the URL **fragment** (after `#`), not a query string,
  because the WebBrowser control is Internet Explorer and IE drops a query off
  a `file://` URL and then cannot find the file at all.

The path is where the SVG *will* be written — generate the part first, the
same as `drawing_paths`. If the file is missing, the shell shows
"Drawing not found — generate the part first." rather than a broken image.

## One-time setup: browser emulation (required)

LabVIEW's WebBrowser control (the .NET `System.Windows.Forms.WebBrowser`) hosts
the Internet Explorer engine, and **by default it runs in IE7 mode, which has
no SVG support at all** — the pane comes up blank with no error. Fix it once
per machine by telling the host process to use the modern engine. This is a
per-user (`HKCU`) value, so it needs **no administrator rights**:

```powershell
# Dev environment (the process is LabVIEW.exe):
reg add "HKCU\Software\Microsoft\Internet Explorer\Main\FeatureControl\FEATURE_BROWSER_EMULATION" /v LabVIEW.exe /t REG_DWORD /d 11001 /f

# If you build a standalone .exe, add its own name too, e.g. ModelGen.exe:
reg add "HKCU\Software\Microsoft\Internet Explorer\Main\FeatureControl\FEATURE_BROWSER_EMULATION" /v ModelGen.exe /t REG_DWORD /d 11001 /f
```

`11001` (0x2AF9) is IE11 "edge" mode. The value name is the executable's
**file name only**, never a full path. Restart LabVIEW after setting it.

The `X-UA-Compatible` meta tag inside `drawing_viewer.html` asks for the newest
engine as a belt-and-braces measure, but it does **not** on its own override
the IE7 default for an embedded control — the registry value is what actually
enables SVG.

## Building the front panel

1. Drop a **.NET Container** on the front panel (Controls » .NET & ActiveX »
   .NET Container).
2. Right-click it » **Insert .NET Control** » assembly
   `System.Windows.Forms` » class **WebBrowser**. Size it to the pane you want.
3. Get a reference to the control (right-click the container » Create »
   Reference, or a property node). Optionally set its `ScrollBarsEnabled`
   property to False for a cleaner preview.
4. In the event case that already runs after **Select Part** / **Generate**,
   call `query("drawing_view", <part id>)` through the existing
   `Catalog Query.vi`, then wire the returned string into an **Invoke Node** ▸
   `WebBrowser.Navigate(urlString)`.

That is the whole loop: pick a part, generate it, and its toleranced sheet
appears in the pane.

## Refreshing after a re-generate

If the user regenerates the **same** part, the SVG file is overwritten in
place and IE may show the cached image. Force a fresh read by calling the
control's `Refresh` with `REFRESH_COMPLETELY` (3), or simply call `Navigate`
with the same URL again after generation finishes.

## Why not a PDF, or WebView2?

* **PDF** cannot be produced by this project at all — PDF export lives in
  `TechDrawGui`, which will not load headlessly. See `python/CLAUDE.md` §3B.
  SVG is the drawing.
* **WebView2** (Edge Chromium) renders SVG with no registry tweak, but
  embedding it in LabVIEW needs the WebView2 SDK, a host control and async
  initialisation. The IE-based WebBrowser is one control drop plus one
  registry value, which is the right trade for a preview pane.
