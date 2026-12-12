import { useEffect } from "react";
import { FRAMES, HOME_PARTS } from "./frames";
import { Sprocket } from "./Glyphs";
import { BoxLid, Frame, Page } from "./Layout";

const STEPS: [string, string, string][] = [
  ["Step 1", "Choose a part", "Browse the frames and pick the part you need."],
  ["Step 2", "Set its size", "Teeth, bore, length. A size that would not work is refused with a sentence that says why."],
  ["Step 3", "Download it", "STEP for your CAD and STL for printing. Yours to use, commercially too."],
];

export function Home({ scrollToSteps = false }: { scrollToSteps?: boolean }) {
  useEffect(() => {
    if (scrollToSteps) document.getElementById("how")?.scrollIntoView();
  }, [scrollToSteps]);

  return (
    <Page active={scrollToSteps ? "How it works" : ""}>
      <section className="wrap hero">
        <div>
          <div className="eyebrow">Parametric parts · ISO and DIN</div>
          <h1 className="display">Snap out the <span className="blue">part</span> you need.</h1>
          <p className="lead">Gears, pulleys, fasteners, shafts, brackets and enclosures. Choose a part, set its size, and download the 3D model.</p>
          <div className="actions">
            <a className="button big" href="#/parts">Browse the parts</a>
            <a className="button big ghost" href="#/pricing">See pricing</a>
          </div>
        </div>
        <a className="hero-part" href="#/parts/sprocket" aria-label="Roller chain sprocket: set its size">
          <div className="hero-sprocket"><Sprocket size="100%" /></div>
          <svg className="hero-lines" viewBox="0 0 500 478" aria-hidden="true">
            <g fill="none" stroke="var(--ink)" strokeWidth={1.2}>
              <path d="M210 196L378 62H404" />
              <path d="M54 196V420M366 196V420M54 406H366" />
            </g>
            <path d="M54 406l9-4v8zM366 406l-9-4v8z" fill="var(--ink)" />
            <circle cx={210} cy={196} r={3.5} fill="var(--ink)" />
          </svg>
          <span className="callout" style={{ left: "80.8%", top: "10%" }}>bore ⌀25 H7</span>
          <span className="callout" style={{ left: "28.4%", top: "82.2%" }}>pitch ⌀129.57 mm</span>
          <span className="sticker display">Made to your size</span>
          <span className="hero-caption mono">A2 · Roller chain sprocket<br />08B · 32 teeth · duplex</span>
        </a>
      </section>

      <section className="wrap">
        <div className="row-between">
          <span className="eyebrow">A few of the parts</span>
          <a className="more" href="#/parts">Browse all parts →</a>
        </div>
        <Frame parts={HOME_PARTS} columns={6} />
      </section>

      <section className="band" id="how">
        <div className="wrap thirds">
          {STEPS.map(([step, title, text]) => (
            <div key={step}>
              <div className="eyebrow blue">{step}</div>
              <h2 className="display">{title}</h2>
              <p className="muted">{text}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="wrap pitch">
        <BoxLid />
        <div>
          <h2 className="display">One box.<br />Every part.</h2>
          <p className="muted">One subscription, no tiers and no credits. Make as many parts as the job needs.</p>
          <a className="button big" href="#/pricing">See pricing</a>
        </div>
      </section>
    </Page>
  );
}

export function Parts() {
  return (
    <Page active="Parts">
      <section className="wrap page-head">
        <div className="eyebrow">Parts</div>
        <h1 className="display">Every part, on the <span className="blue">frame.</span></h1>
      </section>
      <section className="wrap frames">
        {FRAMES.map((frame) => (
          <div key={frame.letter}>
            <div className="frame-head">
              <span className="eyebrow blue">Frame {frame.letter}</span>
              <h2 className="display">{frame.title}</h2>
            </div>
            <Frame parts={frame.parts.map((part, i) => ({ part, code: `${frame.letter}${i + 1}` }))} columns={frame.parts.length % 5 === 0 ? 5 : 4} />
          </div>
        ))}
      </section>
    </Page>
  );
}

const INCLUDED = ["Every part on every frame", "New parts as they are added", "As many parts as you need", "STEP and STL for each part", "Commercial use"];
const QUESTIONS: [string, string][] = [
  ["Can I sell things made with the parts?", "Yes. Everything you download is yours to use, commercially too."],
  ["What happens when I cancel?", "You keep every file you downloaded. You can make new parts until the end of the paid month."],
  ["Do the parts match the standards?", "Dimensions come from the published ISO and DIN tables. Check them against the standard before manufacturing."],
];

export function Pricing() {
  return (
    <Page active="Pricing">
      <section className="wrap page-head">
        <div className="eyebrow">Pricing</div>
        <h1 className="display">One box. Every part.</h1>
      </section>
      <section className="wrap pricing">
        <BoxLid tall />
        <div className="panel inbox">
          <div className="eyebrow">In the box</div>
          <ul>
            {INCLUDED.map((item) => (
              <li key={item}>
                <svg width={18} height={18} viewBox="0 0 18 18" aria-hidden="true"><path d="M3.5 9.5l3.5 3.5 7.5-8" fill="none" stroke="var(--blue)" strokeWidth={2.2} strokeLinecap="round" strokeLinejoin="round" /></svg>
                {item}
              </li>
            ))}
          </ul>
          <p className="muted small">Not in the box: tiers, credits, add-ons.</p>
          <button type="button" className="button big wide" disabled>Subscriptions open soon</button>
          <p className="muted small center">Until then, every part is open to try.</p>
        </div>
      </section>
      <section className="band">
        <div className="wrap thirds">
          {QUESTIONS.map(([question, answer]) => (
            <div key={question}>
              <h2 className="display question">{question}</h2>
              <p className="muted">{answer}</p>
            </div>
          ))}
        </div>
      </section>
    </Page>
  );
}
