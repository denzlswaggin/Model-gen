import { useEffect, useRef, useState } from "react";
import { fetchModel, validate, type Figure, type Format, type ParamSpec, type PartSpec, type Values } from "./api";
import { findPart } from "./frames";
import { Glyph } from "./Glyphs";
import { Page } from "./Layout";
import { Viewer } from "./Viewer";

/** "Hub diameter (0 = none)" -> label "Hub diameter", hint "0 = none". */
function splitLabel(label: string): [string, string | null] {
  const match = label.match(/^(.*?)\s*\((.*)\)$/);
  return match ? [match[1], match[2]] : [label, null];
}

const round = (n: number) => Math.round(n * 1000) / 1000;

function stepOf(spec: ParamSpec): number {
  if (spec.type === "integer") return 1;
  if (spec.unit === "mm" && !spec.key.endsWith("module")) {
    // Small dimensions (an undercut, a chamfer) need a finer step than a bore.
    const size = Number(spec.default);
    return size > 0 && size < 1 ? 0.05 : size > 0 && size < 5 ? 0.25 : 1;
  }
  return spec.unit === "deg" ? 0.5 : spec.key.endsWith("module") ? 0.25 : 0.1;
}

function Field({ spec, value, onChange }: { spec: ParamSpec; value: number | string; onChange: (v: number | string) => void }) {
  const [label, hint] = splitLabel(spec.label);
  const id = `field-${spec.key}`;
  let control;

  if (spec.type === "choice") {
    control = (
      <select id={id} className="select" value={String(value)} onChange={(e) => onChange(e.target.value)}>
        {spec.options.map((o) => <option key={o}>{o}</option>)}
      </select>
    );
  } else if (spec.key === "strands") {
    control = (
      <div className="segments" role="radiogroup" aria-labelledby={`${id}-label`}>
        {[[1, "Simplex"], [2, "Duplex"]].map(([n, name]) => (
          <button key={n} type="button" role="radio" aria-checked={value === n} onClick={() => onChange(n as number)}>{name}</button>
        ))}
      </div>
    );
  } else {
    const step = stepOf(spec);
    const clamp = (n: number) => round(Math.min(spec.max ?? Infinity, Math.max(spec.min ?? -Infinity, n)));
    const number = typeof value === "number" ? value : Number(value) || 0;
    control = (
      <div className="stepper">
        <button type="button" aria-label={`Less ${label.toLowerCase()}`} onClick={() => onChange(clamp(number - step))}>−</button>
        <input
          id={id}
          type="number"
          inputMode="decimal"
          step={spec.type === "integer" ? 1 : "any"}
          value={Number.isFinite(number) ? number : ""}
          onChange={(e) => onChange(e.target.value === "" ? NaN : Number(e.target.value))}
        />
        {spec.unit && <span className="unit">{spec.unit}</span>}
        <button type="button" aria-label={`More ${label.toLowerCase()}`} onClick={() => onChange(clamp(number + step))}>+</button>
      </div>
    );
  }

  return (
    <div className="field">
      <label id={`${id}-label`} htmlFor={id}>
        {label}
        {hint && spec.key !== "strands" && <span className="hint">{hint}</span>}
      </label>
      {control}
    </div>
  );
}

type Made = { stl: ArrayBuffer; values: Values };

export function Configurator({ spec }: { spec: PartSpec }) {
  const placed = findPart(spec.id);
  const [values, setValues] = useState<Values>(() => Object.fromEntries(spec.params.map((p) => [p.key, p.default])));
  const [figures, setFigures] = useState<Figure[]>([]);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [made, setMade] = useState<Made | null>(null);
  const [making, setMaking] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const [downloading, setDownloading] = useState<Format | null>(null);
  const latest = useRef(values);
  latest.current = values;

  const complete = Object.values(values).every((v) => typeof v === "string" || Number.isFinite(v));
  const stale = made !== null && made.values !== values;

  // Check the size a moment after the person stops typing.
  useEffect(() => {
    if (!complete) {
      setRefusal("Fill in every size to continue.");
      return;
    }
    const abort = new AbortController();
    const timer = setTimeout(() => {
      validate(spec.id, values, abort.signal)
        .then((f) => { setFigures(f); setRefusal(null); })
        .catch((e) => { if (!abort.signal.aborted) setRefusal(e.message); });
    }, 250);
    return () => { clearTimeout(timer); abort.abort(); };
  }, [spec.id, values, complete]);

  const make = async () => {
    const asked = values;
    setMaking(true);
    setFailure(null);
    try {
      const stl = await (await fetchModel(spec.id, "stl", asked)).arrayBuffer();
      if (latest.current === asked) setMade({ stl, values: asked });
    } catch (e) {
      setFailure((e as Error).message);
    } finally {
      setMaking(false);
    }
  };

  const download = async (format: Format) => {
    if (!made) return;
    setDownloading(format);
    setFailure(null);
    try {
      const blob = format === "stl" ? new Blob([made.stl]) : await fetchModel(spec.id, format, made.values);
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = `${spec.id}.${format}`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    } catch (e) {
      setFailure((e as Error).message);
    } finally {
      setDownloading(null);
    }
  };

  return (
    <Page active="Parts">
      <div className="wrap crumbs"><a href="#/parts">Parts</a> / {placed?.frame.title ?? spec.category} / <span>{spec.label}</span></div>
      <div className="wrap title-row">
        <h1 className="display">{spec.label}</h1>
        {placed && <span className="mono code-blue">{placed.code}</span>}
        <span className="mono muted">{spec.standard}</span>
      </div>

      <div className="wrap configurator">
        <div>
          <div className={`stage panel${stale ? " stale" : ""}`}>
            {made ? (
              <Viewer stl={made.stl} />
            ) : (
              <div className="stage-empty">
                <Glyph kind={placed?.part.glyph ?? "gear"} size="min(60%, 340px)" bg="var(--surface)" />
                <p>Set the size, then snap it out to see your part in 3D.</p>
              </div>
            )}
            {made && <span className="stage-hint">{stale ? "The size has changed. Snap it out again to update." : "Drag to turn · scroll to zoom"}</span>}
          </div>
          <div className="downloads">
            {([["step", "STEP", "3D model for CAD"], ["stl", "STL", "Mesh for printing"]] as [Format, string, string][]).map(([format, name, what]) => (
              <button key={format} type="button" className="download" disabled={!made || stale || downloading !== null} onClick={() => download(format)}>
                <span className="mono">{downloading === format ? "Preparing…" : `Download ${name}`}</span>
                <span className="muted">{what}</span>
              </button>
            ))}
          </div>
        </div>

        <form className="panel sizes" onSubmit={(e) => { e.preventDefault(); if (!refusal && !making) make(); }}>
          <h2 className="display">Set its size</h2>
          {spec.params.map((p) => (
            <Field key={p.key} spec={p} value={values[p.key]} onChange={(v) => setValues((old) => ({ ...old, [p.key]: v }))} />
          ))}

          {refusal ? (
            <p className="refusal" role="alert">{refusal}</p>
          ) : (
            <dl className="figures">
              {figures.map((f) => (
                <div key={f.label}>
                  <dt>{f.label}</dt>
                  <dd className="mono">{f.unit ? f.value.toFixed(2) : String(f.value)}<span> {f.unit}</span></dd>
                </div>
              ))}
            </dl>
          )}

          <button type="submit" className="button big wide" disabled={refusal !== null || making}>
            {making ? "Snapping it out…" : "Snap it out"}
          </button>
          {failure && <p className="refusal" role="alert">{failure}</p>}
          <p className="muted small center">Change a number and snap it out again as often as you like.</p>
        </form>
      </div>
    </Page>
  );
}
