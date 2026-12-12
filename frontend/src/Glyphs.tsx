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
    ring: (<><circle cx={48} cy={48} r={40} {...solid} /><circle cx={48} cy={48} r={27} {...hole} />{Array.from({ length: 14 }, (_, i) => {
      const a = (i * 2 * Math.PI) / 14;
      return <circle key={i} cx={48 + 27 * Math.cos(a)} cy={48 + 27 * Math.sin(a)} r={3.4} {...solid} />;
    })}</>),
    rack: (<><path d="M6 56h84v18H6z" {...solid} />{[0, 1, 2, 3, 4, 5].map((i) => <path key={i} d={`M${9 + i * 14} 57l3-13h6l3 13z`} {...solid} />)}</>),
    bevel: (<><path d="M14 66L32 26h32l18 40zM36 66h24v14H36z" {...solid} /><path d="M40 30l-9 32M48 30v32M56 30l9 32" {...line} /></>),
    worm: (<><path d="M4 42h88v12H4zM16 30h64v36H16z" {...solid} /><path d="M27 34l-6 28M39 34l-6 28M51 34l-6 28M63 34l-6 28M75 34l-6 28" {...line} /></>),
    coupling: (<><path d="M8 26h36v44H8zM52 26h36v44H52zM44 38h8v20h-8z" {...solid} /><circle cx={26} cy={48} r={4.5} {...hole} /><circle cx={70} cy={48} r={4.5} {...hole} /></>),
    collar: (<><circle cx={48} cy={48} r={38} {...solid} /><circle cx={48} cy={48} r={17} {...hole} /><path d="M60 46h28v4H60z" {...hole} /><circle cx={74} cy={34} r={4} {...hole} /></>),
    nut: (<><path d="M48 8l34.6 20v40L48 88 13.4 68V28z" {...solid} /><circle cx={48} cy={48} r={17} {...hole} /></>),
    flangenut: (<><circle cx={48} cy={48} r={42} {...solid} /><path d="M48 16l27.7 16v32L48 80 20.3 64V32z" {...line} /><circle cx={48} cy={48} r={14} {...hole} /></>),
    squarenut: (<><path d="M12 12h72v72H12z" {...solid} /><circle cx={48} cy={48} r={17} {...hole} /></>),
    tnut: (<><path d="M30 18h36v34h20v26H10V52h20z" {...solid} /><path d="M41 18v60M55 18v60" {...line} /></>),
    standoff: (<><path d="M8 30h80v36H8z" {...solid} /><path d="M8 42h80M8 54h80" {...line} /></>),
    springwasher: (<><circle cx={48} cy={48} r={38} {...solid} /><circle cx={48} cy={48} r={19} {...hole} /><path d="M62 44l28-8v12z" {...hole} /></>),
    circlip: (<><circle cx={48} cy={48} r={30} fill="none" stroke={color} strokeWidth={11} strokeDasharray="160 29" transform="rotate(-76 48 48)" /><circle cx={40} cy={14} r={9} {...solid} /><circle cx={56} cy={14} r={9} {...solid} /><circle cx={40} cy={14} r={3} {...hole} /><circle cx={56} cy={14} r={3} {...hole} /></>),
    countersunk: (<><path d="M10 22l22 17h54v18H32L10 74z" {...solid} /><path d="M54 39v18M62 39v18M70 39v18M78 39v18" {...line} /></>),
    button: (<><path d="M32 24v48C14 72 12 58 12 48s2-24 20-24zM32 39h54v18H32z" {...solid} /><path d="M54 39v18M62 39v18M70 39v18M78 39v18" {...line} /></>),
    setscrew: (<><path d="M22 32h46l8 8v16l-8 8H22z" {...solid} /><path d="M22 41l10 7-10 7z" {...hole} /><path d="M42 32v32M51 32v32M60 32v32" {...line} /></>),
    rod: (<><path d="M4 39h88v18H4z" {...solid} /><path d="M14 39v18M24 39v18M34 39v18M44 39v18M54 39v18M64 39v18M74 39v18M84 39v18" {...line} /></>),
    eye: (<><circle cx={48} cy={30} r={19} fill="none" stroke={color} strokeWidth={10} /><path d="M34 52h28v8H34zM42 60h12v30H42z" {...solid} /></>),
    plate: (<><rect x={8} y={22} width={80} height={52} rx={8} {...solid} />{[24, 48, 72].flatMap((x) => [36, 60].map((y) => <circle key={`${x}-${y}`} cx={x} cy={y} r={4.5} {...hole} />))}</>),
    cornerplate: (<><path d="M12 12h24v48h48v24H12z" {...solid} /><circle cx={24} cy={24} r={4} {...hole} /><circle cx={24} cy={72} r={4} {...hole} /><circle cx={72} cy={72} r={4} {...hole} /><circle cx={24} cy={48} r={4} {...hole} /><circle cx={48} cy={72} r={4} {...hole} /></>),
    tplate: (<><path d="M8 14h80v24H60v46H36V38H8z" {...solid} /><circle cx={20} cy={26} r={4} {...hole} /><circle cx={48} cy={26} r={4} {...hole} /><circle cx={76} cy={26} r={4} {...hole} /><circle cx={48} cy={52} r={4} {...hole} /><circle cx={48} cy={72} r={4} {...hole} /></>),
    angle: (<path d="M14 12h14v58h56v14H14z" {...solid} />),
    gusset: (<path d="M14 12h12l46 46h12v26H14z" {...solid} />),
    zbracket: (<path d="M8 66h44V30h36v12H64v36H8z" {...solid} />),
    motor: (<><rect x={10} y={10} width={76} height={76} rx={6} {...solid} /><circle cx={48} cy={48} r={19} {...hole} />{ring(4, 38, 4.5, 0.785)}</>),
    clamp: (<><path d="M4 66h18a26 26 0 0152 0h18v12H4z" {...solid} /><path d="M32 78V66a16 16 0 0132 0v12z" {...hole} /></>),
    lid: (<><path d="M8 34h80v14H8zM18 48h60v10H18z" {...solid} /><circle cx={18} cy={41} r={3} {...hole} /><circle cx={78} cy={41} r={3} {...hole} /></>),
    handle: (<path d="M8 76V44a22 22 0 0122-22h36a22 22 0 0122 22v32H72V46a8 8 0 00-8-8H32a8 8 0 00-8 8v30z" {...solid} />),
    hinge: (<><path d="M40 10h16v20H40zM40 38h16v20H40zM40 66h16v20H40zM56 10h32v76H56z" {...solid} /><circle cx={74} cy={26} r={4} {...hole} /><circle cx={74} cy={48} r={4} {...hole} /><circle cx={74} cy={70} r={4} {...hole} /></>),
    cap: (<path d="M10 22h76v16H74v36H62V38H34v36H22V38H10z" {...solid} />),
    foot: (<><path d="M14 24h68l-8 48H22z" {...solid} /><path d="M42 24h12v20H42zM36 44h24v28H36z" {...hole} /></>),
    key: (<rect x={12} y={36} width={72} height={24} rx={12} {...solid} />),
  };
  return (
    <svg width={size} height={size} viewBox="0 0 96 96" aria-hidden="true" style={{ display: "block" }}>
      {bodies[kind]}
    </svg>
  );
}
