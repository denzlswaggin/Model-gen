import type { ReactNode } from "react";
import { Glyph, Sprocket } from "./Glyphs";
import type { FramePart } from "./frames";

export function Nav({ active }: { active: string }) {
  const links: [string, string][] = [["Parts", "#/parts"], ["How it works", "#/how"], ["Pricing", "#/pricing"]];
  return (
    <header className="nav">
      <a className="logo" href="#/">
        <Sprocket size={30} teeth={10} />
        <span className="display">Model Gen</span>
      </a>
      <nav className="nav-links">
        {links.map(([label, href]) => (
          <a key={label} href={href} aria-current={label === active ? "page" : undefined}>{label}</a>
        ))}
      </nav>
      <a className="button small nav-cta" href="#/pricing">Subscribe</a>
    </header>
  );
}

export function Footer() {
  return (
    <footer className="footer">
      <span>Dimensions follow the published standards. Check them against the standard before anything is manufactured.</span>
    </footer>
  );
}

/** One cell of the moulded frame: the part held by two gates, and its name plate. */
function Cell({ part, code }: { part: FramePart; code: string }) {
  const body = (
    <>
      <div className="cell-art">
        <span className="gate left" />
        <span className="gate right" />
        <div className="cell-part"><Glyph kind={part.glyph} size="100%" /></div>
      </div>
      <div className="plate">
        <span className="code">{code}</span>
        <span className="plate-text">
          <span className="plate-name">{part.name}</span>
          <span className="plate-std">{part.standard}</span>
        </span>
        <span className="plate-action">{part.id ? "Set size →" : "Soon"}</span>
      </div>
    </>
  );
  return part.id ? (
    <a className="cell" href={`#/parts/${part.id}`}>{body}</a>
  ) : (
    <div className="cell soon" aria-label={`${part.name}, not available yet`}>{body}</div>
  );
}

export function Frame({ parts, columns = 4 }: { parts: { part: FramePart; code: string }[]; columns?: number }) {
  return (
    <div className="frame" style={{ ["--columns" as string]: columns }}>
      {parts.map(({ part, code }) => <Cell key={code} part={part} code={code} />)}
    </div>
  );
}

/** The kit box: the subscription, shown as the lid the whole kit comes in. */
export function BoxLid({ tall = false }: { tall?: boolean }) {
  return (
    <div className={`lid${tall ? " tall" : ""}`}>
      <div className="lid-art"><Sprocket size="100%" color="var(--blue-deep)" bg="var(--blue)" /></div>
      <div className="lid-band" />
      <div className="lid-body">
        <div className="eyebrow">Scale 1:1 · every part included</div>
        <div className="display lid-title">The whole kit.</div>
        <div className="lid-foot">
          <span className="price"><span className="display">€12</span> per month</span>
          <span>One plan. Cancel any time.</span>
        </div>
      </div>
    </div>
  );
}

export function Page({ active, children }: { active: string; children: ReactNode }) {
  return (
    <>
      <Nav active={active} />
      <main>{children}</main>
      <Footer />
    </>
  );
}
