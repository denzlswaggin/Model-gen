// How parts are laid out on the frames. A part's `id` is its id in the
// generator's catalog; a part without one is moulded on the frame but not
// yet available, and says so.

export type FramePart = { name: string; glyph: string; standard: string; id?: string };
export type FrameDef = { letter: string; title: string; parts: FramePart[] };

export const FRAMES: FrameDef[] = [
  {
    letter: "A",
    title: "Gears",
    parts: [
      { name: "Spur gear", glyph: "gear", standard: "ISO 53", id: "spur_gear" },
      { name: "Helical gear", glyph: "gear", standard: "ISO 53", id: "helical_gear" },
      { name: "Herringbone gear", glyph: "gear", standard: "ISO 53", id: "herringbone_gear" },
      { name: "Internal ring gear", glyph: "ring", standard: "ISO 53", id: "internal_gear" },
      { name: "Gear rack", glyph: "rack", standard: "ISO 53", id: "rack" },
      { name: "Bevel gear", glyph: "bevel", standard: "90° shafts", id: "bevel_gear" },
      { name: "Worm", glyph: "worm", standard: "DIN 3975", id: "worm" },
      { name: "Worm wheel", glyph: "gear", standard: "DIN 3975", id: "worm_wheel" },
    ],
  },
  {
    letter: "B",
    title: "Chain & belt drives",
    parts: [
      { name: "Roller chain sprocket", glyph: "sprocket", standard: "ISO 606", id: "sprocket" },
      { name: "Timing belt pulley", glyph: "pulley", standard: "HTD · GT · T", id: "timing_pulley" },
      { name: "V-belt pulley", glyph: "pulley", standard: "ISO 4183", id: "v_belt_pulley" },
      { name: "Flat belt pulley", glyph: "pulley", standard: "Crowned", id: "flat_pulley" },
      { name: "Idler pulley", glyph: "bearing", standard: "Bearing seat", id: "idler_pulley" },
    ],
  },
  {
    letter: "C",
    title: "Screws & bolts",
    parts: [
      { name: "Hex bolt", glyph: "bolt", standard: "ISO 4014", id: "hex_bolt" },
      { name: "Cap screw", glyph: "screw", standard: "DIN 912", id: "socket_screw" },
      { name: "Countersunk screw", glyph: "countersunk", standard: "ISO 10642", id: "countersunk_screw" },
      { name: "Button head screw", glyph: "button", standard: "ISO 7380", id: "button_screw" },
      { name: "Shoulder screw", glyph: "screw", standard: "ISO 7379", id: "precision_shoulder_screw" },
      { name: "Set screw", glyph: "setscrew", standard: "ISO 4026", id: "set_screw" },
      { name: "Threaded rod", glyph: "rod", standard: "DIN 976", id: "threaded_rod" },
      { name: "Eye bolt", glyph: "eye", standard: "Collar type", id: "eye_bolt" },
    ],
  },
  {
    letter: "D",
    title: "Nuts, washers & pins",
    parts: [
      { name: "Hex nut", glyph: "nut", standard: "ISO 4032", id: "hex_nut" },
      { name: "Lock nut", glyph: "nut", standard: "DIN 985", id: "nyloc_nut" },
      { name: "Flange nut", glyph: "flangenut", standard: "DIN 6923", id: "flange_nut" },
      { name: "Square nut", glyph: "squarenut", standard: "DIN 562", id: "square_nut" },
      { name: "T-slot nut", glyph: "tnut", standard: "DIN 508", id: "t_nut" },
      { name: "Hex standoff", glyph: "standoff", standard: "Threaded spacer", id: "standoff" },
      { name: "Plain washer", glyph: "washer", standard: "ISO 7089", id: "washer" },
      { name: "Spring washer", glyph: "springwasher", standard: "DIN 127", id: "spring_washer" },
      { name: "Spacer", glyph: "washer", standard: "Any size", id: "spacer" },
      { name: "Dowel pin", glyph: "key", standard: "ISO 2338", id: "dowel_pin" },
      { name: "Shaft retaining ring", glyph: "circlip", standard: "DIN 471", id: "circlip_external" },
      { name: "Bore retaining ring", glyph: "circlip", standard: "DIN 472", id: "circlip_internal" },
    ],
  },
  {
    letter: "E",
    title: "Shafts & bearings",
    parts: [
      { name: "Stepped shaft", glyph: "shaft", standard: "DIN 6885 · DIN 471", id: "stepped_shaft" },
      { name: "Splined shaft", glyph: "shaft", standard: "ISO 14", id: "splined_shaft" },
      { name: "Flanged shaft", glyph: "shaft", standard: "Any size", id: "flanged_shaft" },
      { name: "Ball bearing", glyph: "bearing", standard: "DIN 625", id: "ball_bearing" },
      { name: "Circular flange", glyph: "flange", standard: "Bolt circle", id: "flange" },
      { name: "Pillow block", glyph: "housing", standard: "Slotted feet", id: "pillow_block" },
    ],
  },
  {
    letter: "F",
    title: "Couplings & shaft fittings",
    parts: [
      { name: "Shaft collar", glyph: "collar", standard: "Set screw · clamp", id: "shaft_collar" },
      { name: "Rigid coupling", glyph: "coupling", standard: "DIN 6885", id: "rigid_coupling" },
      { name: "Jaw coupling hub", glyph: "coupling", standard: "Spider type", id: "jaw_coupling" },
      { name: "Bushing", glyph: "washer", standard: "Any size", id: "bushing" },
      { name: "Parallel key", glyph: "key", standard: "DIN 6885", id: "parallel_key" },
    ],
  },
  {
    letter: "G",
    title: "Brackets & plates",
    parts: [
      { name: "Mounting plate", glyph: "plate", standard: "Hole grid", id: "mounting_plate" },
      { name: "Flat corner plate", glyph: "cornerplate", standard: "Any size", id: "corner_plate" },
      { name: "Flat T plate", glyph: "tplate", standard: "Any size", id: "t_plate" },
      { name: "L-bracket", glyph: "angle", standard: "Any size", id: "l_bracket" },
      { name: "Ribbed angle bracket", glyph: "gusset", standard: "Any size", id: "gusset_bracket" },
      { name: "U-bracket", glyph: "bracket", standard: "Clevis", id: "u_bracket" },
      { name: "Z-bracket", glyph: "zbracket", standard: "Any size", id: "z_bracket" },
      { name: "Stepper motor plate", glyph: "motor", standard: "NEMA 14–34", id: "motor_plate" },
      { name: "Stepper motor bracket", glyph: "motor", standard: "NEMA 14–34", id: "motor_bracket" },
      { name: "Shaft support", glyph: "housing", standard: "Clamping", id: "shaft_support" },
      { name: "Pipe saddle clamp", glyph: "clamp", standard: "Any size", id: "pipe_clamp" },
    ],
  },
  {
    letter: "H",
    title: "Enclosures & hardware",
    parts: [
      { name: "Box housing", glyph: "box", standard: "Any size", id: "housing" },
      { name: "Project box", glyph: "box", standard: "Screw bosses", id: "project_box" },
      { name: "Project box lid", glyph: "lid", standard: "Fits the box", id: "box_lid" },
      { name: "Pull handle", glyph: "handle", standard: "Any size", id: "pull_handle" },
      { name: "Butt hinge leaf", glyph: "hinge", standard: "Any size", id: "hinge_leaf" },
      { name: "Tube end cap", glyph: "cap", standard: "Round tube", id: "tube_end_cap" },
      { name: "Screw-on foot", glyph: "foot", standard: "Any size", id: "bumper_foot" },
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
  "spur_gear", "sprocket", "worm", "ball_bearing", "stepped_shaft", "hex_bolt",
].map((id) => {
  const found = findPart(id)!;
  return { part: found.part, code: found.code };
});
