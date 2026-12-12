import type { ReactNode } from "react";

// Parts are drawn as moulded plastic: a solid body with the holes and detail
// cut out of it. `bg` is whatever shows through the holes.

const BLUE = "var(--blue)";
const PAPER = "var(--paper)";

export function Sprocket({ size, color = BLUE, bg = PAPER, teeth = 32 }: { size: number | string; color?: string; bg?: string; teeth?: number }) {
  const c = 100;
  const step = (Math.PI * 2) / teeth;
  const points: string[] = [];
  for (let i = 0; i < teeth; i++) {
    for (const [r, f] of [[80, 0], [94, 0.3], [94, 0.5], [80, 0.8]]) {
      const t = step * (i + f);
      points.push(`${(c + r * Math.cos(t)).toFixed(1)},${(c + r * Math.sin(t)).toFixed(1)}`);
    }
  }
  return (
    <svg width={size} height={size} viewBox="0 0 200 200" aria-hidden="true" style={{ display: "block" }}>
      <polygon points={points.join(" ")} fill={color} stroke={color} strokeWidth={1.5} strokeLinejoin="round" />
      {[0, 1, 2, 3, 4, 5].map((i) => {
        const a = (i * Math.PI) / 3 + Math.PI / 6;
        return <circle key={i} cx={c + 52 * Math.cos(a)} cy={c + 52 * Math.sin(a)} r={11} fill={bg} />;
      })}
      <circle cx={c} cy={c} r={30} fill="none" stroke={bg} strokeWidth={2} />
      <circle cx={c} cy={c} r={15} fill={bg} />
    </svg>
  );
}

export function Glyph({ kind, size = 96, color = BLUE, bg = PAPER }: { kind: string; size?: number | string; color?: string; bg?: string }) {
  if (kind === "sprocket") return <Sprocket size={size} color={color} bg={bg} teeth={18} />;
  if (kind === "gear") return <Sprocket size={size} color={color} bg={bg} teeth={12} />;
  const solid = { fill: color };
  const hole = { fill: bg };
  const line = { fill: "none", stroke: bg, strokeWidth: 3, strokeLinecap: "round" as const };
  const ring = (count: number, radius: number, r: number, turn = 0) =>
    Array.from({ length: count }, (_, i) => {
      const a = (i * 2 * Math.PI) / count + turn;
      return <circle key={i} cx={48 + radius * Math.cos(a)} cy={48 + radius * Math.sin(a)} r={r} {...hole} />;
    });
  const bodies: Record<string, ReactNode> = {
    bolt: (<><path d="M12 30h22v36H12zM34 39h50v18H34z" {...solid} /><path d="M54 39v18M62 39v18M70 39v18M78 39v18" {...line} /></>),
    screw: (<><path d="M12 28h24v40H12zM36 38h48v20H36z" {...solid} /><path d="M19 41l11 7-11 7z" {...hole} /></>),
    shaft: (<><path d="M6 40h20v16H6zM26 30h26v36H26zM52 37h22v22H52zM74 42h16v12H74z" {...solid} /><path d="M32 44h14" {...line} /></>),
    bearing: (<><circle cx={48} cy={48} r={40} {...solid} /><circle cx={48} cy={48} r={14} {...hole} />{ring(8, 27, 6)}</>),
    pulley: (<><circle cx={48} cy={48} r={40} {...solid} /><circle cx={48} cy={48} r={31} {...line} strokeDasharray="1 8" /><circle cx={48} cy={48} r={9} {...hole} /></>),
    flange: (<><circle cx={48} cy={48} r={40} {...solid} /><circle cx={48} cy={48} r={14} {...hole} />{ring(4, 28, 5, 0.78)}</>),
    bracket: (<><path d="M10 18h20v42h36V18h20v60H10z" {...solid} /><circle cx={20} cy={32} r={4} {...hole} /><circle cx={76} cy={32} r={4} {...hole} /></>),
    housing: (<><path d="M6 70h84v14H6zM22 72V46a26 26 0 0152 0v26z" {...solid} /><circle cx={48} cy={48} r={12} {...hole} /></>),
    box: (<><path d="M10 30l38-18 38 18v38L48 86 10 68z" {...solid} /><path d="M10 30l38 18 38-18M48 48v38" {...line} /></>),
    washer: (<><circle cx={48} cy={48} r={38} {...solid} /><circle cx={48} cy={48} r={17} {...hole} /></>),
  };
  return (
    <svg width={size} height={size} viewBox="0 0 96 96" aria-hidden="true" style={{ display: "block" }}>
      {bodies[kind]}
    </svg>
  );
}
