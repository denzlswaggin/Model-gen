// How parts are laid out on the frames. A part with an `id` is one the
// generator can make today; the rest are moulded on the frame but not yet
// available, and say so.

export type FramePart = { name: string; glyph: string; standard: string; id?: string };
export type FrameDef = { letter: string; title: string; parts: FramePart[] };

export const FRAMES: FrameDef[] = [
  {
    letter: "A",
    title: "Gears & drives",
    parts: [
      { name: "Spur gear", glyph: "gear", standard: "ISO 53", id: "spur_gear" },
      { name: "Roller chain sprocket", glyph: "sprocket", standard: "ISO 606", id: "sprocket" },
      { name: "Timing belt pulley", glyph: "pulley", standard: "HTD · GT2" },
      { name: "Helical gear", glyph: "gear", standard: "ISO 53" },
    ],
  },
  {
    letter: "B",
    title: "Fasteners",
    parts: [
      { name: "Hex bolt", glyph: "bolt", standard: "ISO 4014" },
      { name: "Cap screw", glyph: "screw", standard: "DIN 912" },
      { name: "Shoulder screw", glyph: "screw", standard: "ISO 7379" },
      { name: "Spacer & washer", glyph: "washer", standard: "DIN 125" },
    ],
  },
  {
    letter: "C",
    title: "Shafts, bearings & housings",
    parts: [
      { name: "Stepped shaft", glyph: "shaft", standard: "DIN 6885" },
      { name: "Ball bearing", glyph: "bearing", standard: "DIN 625" },
      { name: "Circular flange", glyph: "flange", standard: "Bolt circle" },
      { name: "Pillow block", glyph: "housing", standard: "Slotted feet" },
      { name: "U-bracket", glyph: "bracket", standard: "Any size" },
      { name: "Box housing", glyph: "box", standard: "Any size" },
      { name: "Flanged shaft", glyph: "shaft", standard: "Bolt circle" },
      { name: "Bushing", glyph: "washer", standard: "Any size" },
    ],
  },
];

export function findPart(id: string): { part: FramePart; code: string; frame: FrameDef } | undefined {
  for (const frame of FRAMES) {
    const index = frame.parts.findIndex((p) => p.id === id);
    if (index >= 0) return { part: frame.parts[index], code: `${frame.letter}${index + 1}`, frame };
  }
  return undefined;
}

export const HOME_PARTS: { part: FramePart; code: string }[] = [
  ...FRAMES[0].parts.slice(0, 3).map((part, i) => ({ part, code: `A${i + 1}` })),
  { part: FRAMES[2].parts[1], code: "C2" },
  { part: FRAMES[2].parts[0], code: "C1" },
  { part: FRAMES[1].parts[0], code: "B1" },
];
