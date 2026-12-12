//! End to end through the kernel: resolve, build, export, and check the mesh
//! against volumes worked out by hand.

use modelgen_backend::catalog::resolve;
use modelgen_backend::engine::generate;
use serde_json::{Map, Value};

fn values(json: &str) -> Map<String, Value> {
    serde_json::from_str(json).unwrap()
}

/// Volume enclosed by an STL mesh (ASCII or binary), by summing signed tetrahedra.
fn stl_volume(bytes: &[u8]) -> f64 {
    let mut triangles: Vec<[[f64; 3]; 3]> = Vec::new();
    if bytes.starts_with(b"solid") && bytes.windows(5).any(|w| w == b"facet") {
        let text = String::from_utf8_lossy(bytes);
        let mut current = Vec::new();
        for line in text.lines() {
            let mut words = line.split_whitespace();
            if words.next() == Some("vertex") {
                let v: Vec<f64> = words.map(|w| w.parse().unwrap()).collect();
                current.push([v[0], v[1], v[2]]);
                if current.len() == 3 {
                    triangles.push([current[0], current[1], current[2]]);
                    current.clear();
                }
            }
        }
    } else {
        let count = u32::from_le_bytes(bytes[80..84].try_into().unwrap()) as usize;
        for i in 0..count {
            let base = 84 + i * 50 + 12;
            let f = |o: usize| f32::from_le_bytes(bytes[base + o..base + o + 4].try_into().unwrap()) as f64;
            triangles.push([[f(0), f(4), f(8)], [f(12), f(16), f(20)], [f(24), f(28), f(32)]]);
        }
    }
    assert!(!triangles.is_empty(), "mesh has no triangles");
    triangles
        .iter()
        .map(|[a, b, c]| {
            (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6.0
        })
        .sum::<f64>()
        .abs()
}

#[test]
fn spur_gear_exports_step_and_a_mesh_of_the_right_size() {
    // Module 2, 24 teeth, 10 wide, plain 10 mm bore, no hub, no keyway.
    let part = resolve("spur_gear", &values(r#"{"bore_diameter": 6, "hub_diameter": 0, "hub_length": 0}"#)).unwrap();
    let model = generate(&part).unwrap();

    let step = String::from_utf8_lossy(&model.step);
    assert!(step.starts_with("ISO-10303-21"), "not a STEP file");
    assert!(step.contains("MANIFOLD_SOLID_BREP"), "STEP holds no solid");

    // A gear's cross-section lies between its root and tip discs, and close
    // to its pitch disc. Bore: 6 mm.
    let pi = std::f64::consts::PI;
    let bore = pi * 3.0f64.powi(2) * 10.0;
    let volume = stl_volume(&model.stl);
    assert!(volume > pi * 21.5f64.powi(2) * 10.0 - bore, "smaller than the root disc: {volume}");
    assert!(volume < pi * 26.0f64.powi(2) * 10.0 - bore, "larger than the tip disc: {volume}");
    let pitch_disc = pi * 24.0f64.powi(2) * 10.0 - bore;
    assert!((volume - pitch_disc).abs() / pitch_disc < 0.05, "far from the pitch disc: {volume} vs {pitch_disc}");
}

#[test]
fn hub_and_keyway_change_the_volume_by_what_they_should() {
    let plain = generate(&resolve("spur_gear", &values(r#"{"bore_diameter": 6, "hub_diameter": 0, "hub_length": 0}"#)).unwrap()).unwrap();
    let hubbed = generate(&resolve("spur_gear", &values(r#"{"bore_diameter": 6, "hub_diameter": 20, "hub_length": 8}"#)).unwrap()).unwrap();
    // Hub adds an annulus 20 over 6, 8 mm long.
    let pi = std::f64::consts::PI;
    let added = pi * (10.0f64.powi(2) - 3.0f64.powi(2)) * 8.0;
    let difference = stl_volume(&hubbed.stl) - stl_volume(&plain.stl);
    assert!((difference - added).abs() / added < 0.02, "hub added {difference}, expected {added}");

    // Bore 10 gets a DIN 6885 keyway 3 wide, 1.4 deep: less material than a plain 10 bore would leave.
    let keyed = generate(&resolve("spur_gear", &values(r#"{"bore_diameter": 10, "hub_diameter": 0, "hub_length": 0}"#)).unwrap()).unwrap();
    let plain_bore_10 = stl_volume(&plain.stl) - pi * (5.0f64.powi(2) - 3.0f64.powi(2)) * 10.0;
    let keyway = plain_bore_10 - stl_volume(&keyed.stl);
    // Slot 3 x 1.4 x 10, plus the sliver between the chord and the bore arc.
    assert!(keyway > 3.0 * 1.4 * 10.0 * 0.95 && keyway < 3.0 * 1.4 * 10.0 * 1.25, "keyway removed {keyway}");
}

#[test]
fn sprocket_simplex_and_duplex() {
    let simplex = generate(&resolve("sprocket", &values(r#"{"chain": "08B", "teeth": 19, "bore_diameter": 6, "hub_diameter": 0, "hub_length": 0}"#)).unwrap()).unwrap();
    assert!(String::from_utf8_lossy(&simplex.step).contains("MANIFOLD_SOLID_BREP"));

    // 08B, 19 teeth: tooth width 0.93 x 7.75. Cross-section sits between the
    // root disc and the outside disc.
    let pi = std::f64::consts::PI;
    let width = 0.93 * 7.75;
    let pitch_radius = 12.7 / (2.0 * (pi / 19.0).sin());
    let root_radius = pitch_radius - (0.5025 * 8.51 + 0.05);
    let outside_radius = 12.7 * (0.6 + 1.0 / (pi / 19.0).tan()) / 2.0;
    let bore = pi * 9.0 * width;
    let volume = stl_volume(&simplex.stl);
    assert!(volume > pi * root_radius.powi(2) * width - bore, "smaller than the root disc: {volume}");
    assert!(volume < pi * outside_radius.powi(2) * width - bore, "larger than the outside disc: {volume}");

    // Duplex: two plates plus a web between them, so more than twice a plate.
    let duplex = generate(&resolve("sprocket", &values(r#"{"chain": "08B", "teeth": 19, "strands": 2, "bore_diameter": 6, "hub_diameter": 0, "hub_length": 0}"#)).unwrap()).unwrap();
    let duplex_volume = stl_volume(&duplex.stl);
    let web = pi * ((pitch_radius - 8.51).powi(2) - 9.0) * (13.92 - width);
    let expected = 2.0 * volume + web;
    assert!((duplex_volume - expected).abs() / expected < 0.02, "duplex {duplex_volume}, expected {expected}");
}

#[test]
fn every_default_part_generates() {
    for spec in modelgen_backend::catalog::catalog() {
        let part = resolve(spec.id, &Map::new()).unwrap();
        let model = generate(&part).unwrap_or_else(|e| panic!("{}: {e}", spec.id));
        assert!(!model.step.is_empty() && !model.stl.is_empty(), "{}", spec.id);
    }
}

fn volume_of(id: &str, json: &str) -> f64 {
    let part = resolve(id, &values(json)).unwrap_or_else(|e| panic!("{id}: {e}"));
    stl_volume(&generate(&part).unwrap_or_else(|e| panic!("{id}: {e}")).stl)
}

fn assert_close(what: &str, actual: f64, expected: f64, tolerance: f64) {
    assert!(
        (actual - expected).abs() / expected < tolerance,
        "{what}: volume {actual:.1}, expected {expected:.1}"
    );
}

const PI: f64 = std::f64::consts::PI;

/// Area of a regular hexagon from its width across flats.
fn hex_area(across_flats: f64) -> f64 {
    3.0f64.sqrt() / 2.0 * across_flats * across_flats
}

#[test]
fn fasteners_have_the_volume_of_their_drawings() {
    // M8 x 30: head 13 across flats, 5.3 high.
    assert_close("hex bolt", volume_of("hex_bolt", "{}"), hex_area(13.0) * 5.3 + PI * 16.0 * 30.0, 0.01);
    // M8 x 30: head 13 x 8, 6 mm socket 6 deep.
    assert_close(
        "socket screw",
        volume_of("socket_screw", "{}"),
        PI * 6.5f64.powi(2) * 8.0 + PI * 16.0 * 30.0 - hex_area(6.0) * 6.0,
        0.01,
    );
    assert_close("spacer", volume_of("spacer", "{}"), PI * (8.0f64.powi(2) - 4.2f64.powi(2)) * 1.6, 0.01);

    // Shoulder screw: head 13 x 5.5, shoulder 8 x 20, thread 6 x 11, less a
    // 4 mm socket 2.5 deep. The undercut, the thread relief (turned down to
    // 4.8 mm over 1.5 mm) and the chamfer take a few percent off.
    let nominal = PI * 6.5f64.powi(2) * 5.5 + PI * 16.0 * 20.0 + PI * 9.0 * 11.0 - hex_area(4.0) * 2.5;
    let screw = volume_of("precision_shoulder_screw", "{}");
    assert!(screw < nominal && screw > 0.95 * nominal, "shoulder screw {screw} vs nominal {nominal}");
}

#[test]
fn plain_turned_and_boxed_parts_match_hand_volumes() {
    assert_close("flanged shaft", volume_of("flanged_shaft", "{}"), PI * 400.0 * 2.0 + PI * 64.0 * 60.0, 0.01);
    assert_close(
        "flange",
        volume_of("flange", "{}"),
        PI * (2500.0 - 400.0) * 10.0 - 4.0 * PI * 4.5f64.powi(2) * 10.0,
        0.01,
    );
    assert_close("l bracket", volume_of("l_bracket", "{}"), 60.0 * 40.0 * 60.0 - 55.0 * 40.0 * 55.0, 0.001);
    assert_close("housing", volume_of("housing", "{}"), 80.0 * 60.0 * 40.0 - 72.0 * 52.0 * 36.0, 0.001);
}

#[test]
fn pillow_block_is_base_pillar_and_boss_less_the_bore_and_slots() {
    // Defaults: bore 52, boss 78, centre 48, width 34, base 130 x 15, pillar 56.
    let width = 34.0;
    let base = 130.0 * 15.0;
    let pillar_above_base = 56.0 * (48.0 - 15.0);
    // The boss overhangs the pillar on both sides and above; the part of its
    // circle that lies outside the pillar's rectangle is added.
    let r: f64 = 39.0;
    let half_pillar: f64 = 28.0;
    // Area of the circle beyond x = +-28 on each side.
    let segment = |d: f64| r * r * (d / r).acos() - d * (r * r - d * d).sqrt();
    let side_wings = 2.0 * segment(half_pillar);
    // Area of the circle above its centre line and within the pillar's width.
    let strip = |x: f64| x * (r * r - x * x).sqrt() + r * r * (x / r).asin();
    let cap = strip(half_pillar);
    // Below the centre line the wings reach down toward the base; with these
    // defaults the circle's bottom (z = 9) dips into the base, but only
    // inside the pillar's width, where there is metal anyway.
    let section = base + pillar_above_base + side_wings + cap;
    let bore = PI * 26.0f64.powi(2);
    let slots = 2.0 * (PI * 6.5f64.powi(2) + 5.0 * 13.0) * 15.0;
    assert_close("pillow block", volume_of("pillow_block", "{}"), (section - bore) * width - slots, 0.01);
}

#[test]
fn stepped_shaft_features_remove_what_they_should() {
    let plain_json = r#"{"keyway_step": 0, "circlip_step": 0, "centre_holes": "no",
                         "transition_style": "chamfer", "transition_size": 0.02, "end_chamfer": 0.02}"#;
    let plain = volume_of("stepped_shaft", plain_json);
    assert_close("plain shaft", plain, PI * (100.0 * 30.0 + 156.25 * 45.0 + 100.0 * 30.0), 0.002);

    // Keyway on the 25 mm step: 8 wide, 4 deep, 30 long with round ends.
    let keyed = volume_of(
        "stepped_shaft",
        r#"{"keyway_step": 2, "circlip_step": 0, "centre_holes": "no",
            "transition_style": "chamfer", "transition_size": 0.02, "end_chamfer": 0.02}"#,
    );
    let slot_area = 22.0 * 8.0 + PI * 16.0;
    let removed = plain - keyed;
    // A little under area x depth: the slot floor is flat but the surface it
    // is cut from is round.
    assert!(removed > 0.85 * slot_area * 4.0 && removed < slot_area * 4.0, "keyway removed {removed}");

    // DIN 471 groove on the 20 mm step: down to 19 mm, 1.35 wide.
    let grooved = volume_of(
        "stepped_shaft",
        r#"{"keyway_step": 0, "circlip_step": 1, "centre_holes": "no",
            "transition_style": "chamfer", "transition_size": 0.02, "end_chamfer": 0.02}"#,
    );
    assert_close("ring groove", plain - grooved, PI * (100.0 - 90.25) * 1.35, 0.03);

    // Fillets add metal in the shoulder corners, end chamfers and centre
    // holes take a little away: the default shaft stays within 1% of plain.
    let default = volume_of("stepped_shaft", r#"{"keyway_step": 0, "circlip_step": 0}"#);
    assert!((default - plain).abs() / plain < 0.01, "default {default} vs plain {plain}");
    let drilled = volume_of("stepped_shaft", r#"{"keyway_step": 0, "circlip_step": 0, "centre_holes": "no"}"#);
    assert!(drilled > default, "centre holes removed nothing");
}

#[test]
fn ball_bearing_is_rings_balls_and_shields() {
    // 6205: 25 x 52 x 15, eight 8.1 mm balls.
    let open = volume_of("ball_bearing", "{}");
    let envelope = PI * (26.0f64.powi(2) - 12.5f64.powi(2)) * 15.0;
    assert!(open > 0.5 * envelope && open < 0.9 * envelope, "bearing {open} in envelope {envelope}");

    let shielded = volume_of("ball_bearing", r#"{"shields": "zz"}"#);
    // Two discs 0.9 thick between radii 16.97 and 21.53.
    let land = 0.30 * 8.1;
    let shields = 2.0 * PI * ((19.25 + land - 0.15f64).powi(2) - (19.25 - land + 0.15f64).powi(2)) * 0.9;
    assert_close("shields", shielded - open, shields, 0.03);
}

#[test]
fn helical_gear_matches_its_transverse_pitch_disc_in_both_hands() {
    let json = |hand: &str| format!(r#"{{"hand": "{hand}", "bore_diameter": 6, "hub_diameter": 0, "hub_length": 0}}"#);
    let right = volume_of("helical_gear", &json("right"));
    let left = volume_of("helical_gear", &json("left"));
    // Normal module 2, 24 teeth at 20 degrees: pitch radius 24 / cos 20.
    let pitch_radius = 24.0 / 20.0f64.to_radians().cos();
    assert_close("helical gear", right, PI * (pitch_radius.powi(2) - 9.0) * 20.0, 0.05);
    assert_close("left hand", left, right, 0.002);

    // With no helix it is a spur gear of the same module.
    let straight = volume_of("helical_gear", r#"{"helix_angle": 0, "bore_diameter": 6, "hub_diameter": 0, "hub_length": 0}"#);
    let spur = volume_of("spur_gear", r#"{"face_width": 20, "bore_diameter": 6, "hub_diameter": 0, "hub_length": 0}"#);
    assert_close("zero helix", straight, spur, 0.001);
}

#[test]
fn timing_pulley_sits_between_its_root_and_outside_discs() {
    for (profile, pitch, pld, depth) in [("HTD5M", 5.0, 0.5715, 2.06), ("T5", 5.0, 0.5, 1.2), ("GT2", 2.0, 0.254, 0.76)] {
        let json = format!(r#"{{"profile": "{profile}", "bore_diameter": 5, "hub_diameter": 0, "flange_style": "none"}}"#);
        let volume = volume_of("timing_pulley", &json);
        let outside = pitch * 20.0 / PI / 2.0 - pld;
        let bore = PI * 2.5f64.powi(2) * 15.0;
        assert!(volume < PI * outside.powi(2) * 15.0 - bore, "{profile}: larger than the outside disc");
        assert!(volume > PI * (outside - depth).powi(2) * 15.0 - bore, "{profile}: smaller than the root disc");
    }

    // HTD5M flanges: 1 mm thick, outside diameter + 5 groove depths.
    let bare = volume_of("timing_pulley", r#"{"bore_diameter": 5, "hub_diameter": 0, "flange_style": "none"}"#);
    let flanged = volume_of("timing_pulley", r#"{"bore_diameter": 5, "hub_diameter": 0, "flange_style": "both"}"#);
    let flange_radius = (5.0 * 20.0 / PI - 2.0 * 0.5715 + 5.0 * 2.06) / 2.0;
    assert_close("flanges", flanged - bare, 2.0 * PI * (flange_radius.powi(2) - 6.25) * 1.0, 0.01);
}

#[test]
fn v_belt_pulley_grooves_are_turned_to_iso_4183() {
    // SPA at 100 datum: outside 105.5, root 78, 34 degrees, two grooves in 35 mm.
    let volume = volume_of("v_belt_pulley", r#"{"bore_diameter": 6, "hub_diameter": 0}"#);
    let half = 17.0f64.to_radians().tan();
    let (outer, root) = (52.75f64, 39.0f64);
    let (top, bottom) = (11.0 + 2.0 * 2.75 * half, 11.0 - 2.0 * 11.0 * half);
    // A trapezoid turned about the axis: integrate 2 pi r w(r) dr.
    let slope = (top - bottom) / (outer - root);
    let groove = 2.0 * PI
        * (bottom * (outer.powi(2) - root.powi(2)) / 2.0
            + slope * ((outer.powi(3) - root.powi(3)) / 3.0 - root * (outer.powi(2) - root.powi(2)) / 2.0));
    let expected = PI * (outer.powi(2) - 9.0) * 35.0 - 2.0 * groove;
    assert_close("v-belt pulley", volume, expected, 0.01);
}

/// Area of a circle of radius `r` lying within `half` either side of a
/// diameter, on one side of the centre: the footprint of a straight-sided
/// key or spline out to that radius.
fn strip_area(r: f64, half: f64) -> f64 {
    half * (r * r - half * half).sqrt() + r * r * (half / r).asin()
}

#[test]
fn rack_and_ring_gear_have_the_right_amount_of_tooth() {
    // Module 2, 10 teeth, 15 wide, 20 high: a 15.5 mm bar under 4.5 mm teeth
    // that are half a pitch wide on the pitch line.
    let pitch = PI * 2.0;
    let tooth = (pitch / 2.0 + 0.25 * 2.0 * 20.0f64.to_radians().tan()) * 4.5;
    assert_close("rack", volume_of("rack", "{}"), (10.0 * pitch * 15.5 + 10.0 * tooth) * 15.0, 0.001);

    // 40 teeth of module 2 inside a 100 mm ring, 10 wide: inside diameter 76,
    // root diameter 85, and about as much metal as a bore at the pitch circle leaves.
    let ring = volume_of("internal_gear", "{}");
    assert!(ring < PI * (2500.0 - 38.0f64.powi(2)) * 10.0, "ring gear fuller than its inside diameter: {ring}");
    assert!(ring > PI * (2500.0 - 42.5f64.powi(2)) * 10.0, "ring gear emptier than its root diameter: {ring}");
    assert_close("ring gear", ring, PI * (2500.0 - 1600.0) * 10.0, 0.05);
}

#[test]
fn bevel_gear_fills_its_pitch_cone() {
    // Mitre pair, module 2, 20 teeth, 8 face: the pitch cone frustum runs
    // from radius 20 to 20 (1 - 8 / 28.28) over a height of 8 cos 45.
    let volume = volume_of("bevel_gear", r#"{"bore_diameter": 6, "hub_diameter": 0}"#);
    let height = 8.0 * 45.0f64.to_radians().cos();
    let (large, small) = (20.0, 20.0 * (1.0 - 8.0 / (20.0 / 45.0f64.to_radians().sin())));
    let frustum = PI * height / 3.0 * (large * large + large * small + small * small);
    assert_close("bevel gear", volume, frustum - PI * 9.0 * height, 0.06);

    // The hub is a plain cylinder behind the large end.
    let hubbed = volume_of("bevel_gear", r#"{"bore_diameter": 6, "hub_diameter": 18, "hub_length": 8}"#);
    assert_close("bevel hub", hubbed - volume, PI * (81.0 - 9.0) * 8.0, 0.02);
}

#[test]
fn herringbone_gear_is_two_helical_halves_and_a_core() {
    // Twisting a section about its axis moves metal round, not in or out, so
    // each 11 mm half holds what 11 mm of helical gear does. Between them a
    // 2 mm groove is turned down a quarter module under the roots.
    let herringbone = volume_of(
        "herringbone_gear",
        r#"{"helix_angle": 25, "face_width": 24, "centre_groove": 2, "bore_diameter": 6, "hub_diameter": 0}"#,
    );
    let helical = volume_of("helical_gear", r#"{"helix_angle": 25, "face_width": 22, "bore_diameter": 6, "hub_diameter": 0}"#);
    let transverse_module = 2.0 / 25.0f64.to_radians().cos();
    let core_radius = transverse_module * 24.0 / 2.0 - 1.5 * transverse_module;
    let groove = PI * (core_radius.powi(2) - 9.0) * 2.0;
    assert_close("herringbone", herringbone, helical + groove, 0.003);
}

#[test]
fn worm_thread_has_the_section_of_a_rack_tooth() {
    // Module 2, one start, pitch diameter 20: root radius 7.6, tip radius 12.
    // At each radius the thread spans the angle its axial thickness subtends
    // along the helix; integrate that for the area of the section.
    let (root, tip, lead) = (7.6f64, 12.0f64, PI * 2.0);
    let slope = 20.0f64.to_radians().tan();
    let steps = 2000;
    let thread: f64 = (0..steps)
        .map(|i| {
            let r = root + (tip - root) * (i as f64 + 0.5) / steps as f64;
            let angle = 2.0 * (PI * 2.0 / 4.0 - (r - 10.0) * slope) * (2.0 * PI) / lead;
            angle * r * (tip - root) / steps as f64
        })
        .sum();
    let solid = volume_of("worm", r#"{"bore_diameter": 0}"#);
    assert_close("worm", solid, (PI * root * root + thread) * 40.0, 0.015);

    let left = volume_of("worm", r#"{"bore_diameter": 0, "hand": "left"}"#);
    assert_close("left-hand worm", left, solid, 0.003);
    let double = volume_of("worm", r#"{"bore_diameter": 0, "starts": 2}"#);
    assert_close("two-start worm", double, solid, 0.015);
}

#[test]
fn worm_wheel_is_throated() {
    // 30 teeth of module 2, 14 wide: root diameter 55, outside diameter 66.
    let volume = volume_of("worm_wheel", r#"{"bore_diameter": 6, "hub_diameter": 0}"#);
    let bore = PI * 9.0 * 14.0;
    assert!(volume > PI * 27.5f64.powi(2) * 14.0 - bore, "smaller than the root disc: {volume}");
    // The throat takes the tips down to 64 mm in the middle of the face, so
    // the wheel holds less than a helical gear of the throat diameter would
    // at the edges and no more than one of the outside diameter anywhere.
    assert!(volume < PI * 33.0f64.powi(2) * 14.0 - bore, "larger than the outside disc: {volume}");
    assert_close("worm wheel", volume, PI * 30.0f64.powi(2) * 14.0 - bore, 0.06);
}

#[test]
fn flat_and_idler_pulleys_match_their_sections() {
    // 100 across the crown, 30 wide, 0.5 crown: the face is an arc through
    // radius 49.5 at the edges and 50 in the middle.
    let (edge, half_width, crown) = (49.5f64, 15.0f64, 0.5f64);
    let arc_radius = (half_width * half_width + crown * crown) / (2.0 * crown);
    let centre = edge + crown - arc_radius;
    let steps = 2000;
    let body: f64 = (0..steps)
        .map(|i| {
            let z = -half_width + 2.0 * half_width * (i as f64 + 0.5) / steps as f64;
            let r = centre + (arc_radius * arc_radius - z * z).sqrt();
            PI * r * r * 2.0 * half_width / steps as f64
        })
        .sum();
    let crowned = volume_of("flat_pulley", r#"{"bore_diameter": 6, "hub_diameter": 0}"#);
    assert_close("crowned pulley", crowned, body - PI * 9.0 * 30.0, 0.002);
    let flat = volume_of("flat_pulley", r#"{"bore_diameter": 6, "hub_diameter": 0, "crown_height": 0}"#);
    assert_close("flat pulley", flat, PI * (2500.0 - 9.0) * 30.0, 0.002);

    // Idler: 30 x 12 roller between two 36 x 1.5 flanges, 14 bore, 22 x 7 pocket.
    let idler = PI * (225.0 * 12.0 + 324.0 * 3.0) - PI * 49.0 * 15.0 - PI * (121.0 - 49.0) * 7.0;
    assert_close("idler pulley", volume_of("idler_pulley", "{}"), idler, 0.005);
}

#[test]
fn shaft_fittings_match_hand_volumes() {
    // Collar 20 x 40 x 14 with an M6 set screw through its 10 mm wall.
    let ring = PI * (400.0 - 100.0) * 14.0;
    let collar = volume_of("shaft_collar", "{}");
    let hole = ring - collar;
    assert!(hole > 0.97 * PI * 9.0 * 10.0 && hole < 1.06 * PI * 9.0 * 10.0, "set screw hole removed {hole}");
    // Clamp style: a 1.6 mm slit through the wall and a screw across it.
    let clamp = ring - volume_of("shaft_collar", r#"{"style": "clamp"}"#);
    assert!(clamp > 1.6 * 10.0 * 14.0 && clamp < 1.6 * 10.0 * 14.0 + PI * 9.0 * 40.0, "clamp removed {clamp}");

    // Sleeve 40 x 60 with unkeyed 6 and 5 mm bores meeting in the middle.
    assert_close(
        "rigid coupling",
        volume_of("rigid_coupling", r#"{"bore_1": 6, "bore_2": 5, "set_screw": "none"}"#),
        PI * (400.0 * 60.0 - 9.0 * 30.0 - 6.25 * 30.0),
        0.002,
    );

    // Jaw hub 40 x 20 with three jaws 12 high between diameters 20 and 40,
    // each 30% of a third of a turn.
    let jaws = 3.0 * (0.3 * 2.0 * PI / 3.0) / 2.0 * (400.0 - 100.0) * 12.0;
    assert_close(
        "jaw coupling",
        volume_of("jaw_coupling", r#"{"bore_diameter": 6, "set_screw": "none"}"#),
        PI * (400.0 - 9.0) * 20.0 + jaws,
        0.003,
    );

    assert_close("bushing", volume_of("bushing", "{}"), PI * (49.0 - 25.0) * 15.0 + PI * (81.0 - 49.0) * 2.0, 0.005);

    // Key for a 25 mm shaft: 8 x 7, 32 long.
    assert_close("key, form A", volume_of("parallel_key", "{}"), (24.0 * 8.0 + PI * 16.0) * 7.0, 0.005);
    assert_close("key, form B", volume_of("parallel_key", r#"{"form": "B"}"#), 32.0 * 8.0 * 7.0, 0.001);
}

#[test]
fn splined_shaft_has_six_parallel_sided_splines() {
    // 6 x 26 x 30, 6 wide: a 26 mm core plus six splines out to 30.
    let section = PI * 169.0 + 6.0 * (strip_area(15.0, 3.0) - strip_area(13.0, 3.0));
    assert_close("spline only", volume_of("splined_shaft", r#"{"shank_diameter": 0, "shank_length": 0}"#), section * 40.0, 0.003);
    assert_close("splined shaft", volume_of("splined_shaft", "{}"), section * 40.0 + PI * 169.0 * 40.0, 0.003);
    // A shank larger than the spline butts against it rather than running into it.
    assert_close(
        "collared splined shaft",
        volume_of("splined_shaft", r#"{"shank_diameter": 36}"#),
        section * 40.0 + PI * 324.0 * 40.0,
        0.003,
    );
}

fn assert_between(what: &str, actual: f64, low: f64, high: f64) {
    assert!(actual > low && actual < high, "{what}: volume {actual:.1}, expected between {low:.1} and {high:.1}");
}

#[test]
fn nuts_and_washers_match_their_tables() {
    // M8 hex nut: 13 across flats, 6.8 high, 6.75 tap drill. The 30 degree
    // chamfers take the corners off both faces.
    let blank = (hex_area(13.0) - PI * 3.375f64.powi(2)) * 6.8;
    assert_between("hex nut", volume_of("hex_nut", "{}"), 0.92 * blank, blank);

    // M8 lock nut, 8 high: 70% hex, then a round collar 0.84 of the flats across.
    let collar = PI * (0.42 * 13.0f64).powi(2) * 2.4;
    let nyloc = hex_area(13.0) * 5.6 + collar - PI * 3.375f64.powi(2) * 8.0;
    assert_between("lock nut", volume_of("nyloc_nut", "{}"), 0.94 * nyloc, nyloc);

    // The flange adds to a plain M8 x 8 hex.
    let hex = (hex_area(13.0) - PI * 3.375f64.powi(2)) * 8.0;
    assert_between("flange nut", volume_of("flange_nut", "{}"), hex, 1.25 * hex);

    assert_close("square nut", volume_of("square_nut", "{}"), (64.0 - PI * 2.1f64.powi(2)) * 2.7, 0.005);
    assert_close("t-nut", volume_of("t_nut", "{}"), (13.0 * 6.0 + 7.7 * 4.0) * 13.0 - PI * 6.25 * 10.0, 0.005);
    assert_close("washer", volume_of("washer", "{}"), PI * (64.0 - 17.64) * 1.6, 0.005);

    // M8 spring washer: 3.35 x 2 wire, one turn at mean radius 5.725 less the split.
    let wire = 3.35 * 2.0 * (2.0 * PI - 0.12) * 5.725;
    assert_close("spring washer", volume_of("spring_washer", "{}"), wire, 0.02);
}

#[test]
fn screws_pins_and_rods_match_their_drawings() {
    // M6 x 20 countersunk: 12 mm head, 0.3 land, 3 mm cone, 4 mm socket 2.145 deep.
    let head = PI * 36.0 * 0.3 + PI * 3.0 / 3.0 * (36.0 + 18.0 + 9.0);
    // The 1 mm chamfer at the tip takes a ring off the last millimetre of shank.
    let tip = PI * (9.0 - (9.0 + 6.0 + 4.0) / 3.0);
    let countersunk = head + PI * 9.0 * (20.0 - 3.3) - tip - hex_area(4.0) * 0.65 * 3.3;
    assert_close("countersunk screw", volume_of("countersunk_screw", "{}"), countersunk, 0.015);

    // M6 x 16 button head: the dome holds between 40% and 100% of its bounding cylinder.
    let shank = PI * 9.0 * 16.0;
    let dome = PI * 5.25f64.powi(2) * 3.3;
    assert_between("button screw", volume_of("button_screw", "{}"), shank + 0.4 * dome, shank + dome);

    // M6 x 10 set screw: a 6 mm bar less its point chamfer and 3 mm socket.
    let bar = PI * 9.0 * 10.0;
    assert_between("set screw", volume_of("set_screw", "{}"), 0.8 * bar, bar);

    assert_between("dowel pin", volume_of("dowel_pin", "{}"), 0.97 * PI * 9.0 * 24.0, PI * 9.0 * 24.0);
    assert_between("threaded rod", volume_of("threaded_rod", "{}"), 0.98 * PI * 16.0 * 100.0, PI * 16.0 * 100.0);

    // M8 eye bolt: 20 mm shank, 16 x 4.8 collar, ring of 8 mm bar round a 20 mm eye.
    let eye = PI * 16.0 * 20.0 + PI * 64.0 * 4.8 + 2.0 * PI * PI * 14.0 * 16.0;
    assert_close("eye bolt", volume_of("eye_bolt", "{}"), eye, 0.03);
}

#[test]
fn retaining_rings_and_standoffs() {
    // DIN 471 for a 20 mm shaft: 18.5 inside, 2.6 wide, 1.2 thick, open 0.5 rad.
    let lugs = 2.0 * PI * (0.9 * 2.6f64).powi(2) * 1.2;
    let ring = (2.0 * PI - 0.5) / 2.0 * (11.85f64.powi(2) - 9.25f64.powi(2)) * 1.2;
    assert_between("external circlip", volume_of("circlip_external", "{}"), 0.97 * ring, ring + lugs);
    // DIN 472 for a 25 mm bore: 26.9 outside, 2.7 wide, 1.2 thick.
    let ring = (2.0 * PI - 0.5) / 2.0 * (13.45f64.powi(2) - 10.75f64.powi(2)) * 1.2;
    let lugs = 2.0 * PI * (0.9 * 2.7f64).powi(2) * 1.2;
    assert_between("internal circlip", volume_of("circlip_internal", "{}"), 0.97 * ring, ring + lugs);

    // M3 standoff, 5.5 across flats, 15 long, 2.5 tap drill.
    let body = hex_area(5.5) * 15.0;
    assert_close("standoff", volume_of("standoff", "{}"), body - PI * 1.25f64.powi(2) * 15.0, 0.005);
    // With a 6 mm stud the hole is blind, 7.5 deep.
    assert_close(
        "male-female standoff",
        volume_of("standoff", r#"{"style": "male-female"}"#),
        body + PI * 2.25 * 6.0 - PI * 1.25f64.powi(2) * 7.5,
        0.005,
    );
}

fn hole(diameter: f64, depth: f64) -> f64 {
    PI * diameter * diameter / 4.0 * depth
}

#[test]
fn plates_and_brackets_match_hand_volumes() {
    // 100 x 60 x 5 plate, 5 mm corners, six 5.5 mm holes.
    let plate = (6000.0 - (4.0 - PI) * 25.0) * 5.0 - 6.0 * hole(5.5, 5.0);
    assert_close("mounting plate", volume_of("mounting_plate", "{}"), plate, 0.005);
    // Two 80 x 25 legs sharing a 25 mm corner, 4 thick, five holes.
    assert_close("corner plate", volume_of("corner_plate", "{}"), (2.0 * 80.0 * 25.0 - 625.0) * 4.0 - 5.0 * hole(5.5, 4.0), 0.005);
    // 100 mm bar and 60 mm stem of 25 mm strip, five holes.
    assert_close("t plate", volume_of("t_plate", "{}"), 160.0 * 25.0 * 4.0 - 5.0 * hole(5.5, 4.0), 0.005);
    // 48 x 30 x 40 channel with a 40 x 36 opening, three 8 mm holes through 4 mm.
    assert_close("u bracket", volume_of("u_bracket", "{}"), 48.0 * 30.0 * 40.0 - 40.0 * 30.0 * 36.0 - 3.0 * hole(8.0, 4.0), 0.005);
    // Two 30 x 3 flanges and a 24 mm web between them, 30 wide.
    assert_close("z bracket", volume_of("z_bracket", "{}"), (2.0 * 30.0 * 3.0 + 24.0 * 3.0) * 30.0 - 2.0 * hole(5.5, 3.0), 0.005);
    // 50 mm angle, 40 wide, 4 thick, with a 46 mm triangular rib 4 thick.
    let gusset = (2.0 * 50.0 * 4.0 - 16.0) * 40.0 + 46.0 * 46.0 / 2.0 * 4.0 - 4.0 * hole(5.5, 4.0);
    assert_close("gusset bracket", volume_of("gusset_bracket", "{}"), gusset, 0.005);
}

#[test]
fn motor_mounts_and_holders_match_hand_volumes() {
    // NEMA 17: 22.5 pilot, four 3.4 holes. Plate 50.3 square, 4 thick.
    let face = hole(22.5, 4.0) + 4.0 * hole(3.4, 4.0);
    assert_close("motor plate", volume_of("motor_plate", "{}"), 50.3 * 50.3 * 4.0 - face, 0.005);
    // Bracket: 40 mm base and 44.3 mm of upright above it, 42.3 wide, two 18 x 5.5 slots.
    let slots = 2.0 * 4.0 * (5.5 * 12.5 + PI * 2.75 * 2.75);
    assert_close("motor bracket", volume_of("motor_bracket", "{}"), (40.0 + 44.3) * 4.0 * 42.3 - face - slots, 0.005);

    // 12 mm shaft at 30: 60 x 8 base, 24 wide block to 45.5, 14 thick.
    let slit = (1.5 * 15.5 - strip_area(6.0, 0.75)) * 14.0;
    let support = (60.0 * 8.0 + 24.0 * 37.5) * 14.0 - hole(12.0, 14.0) - slit - hole(5.5, 22.5) - 2.0 * hole(5.5, 8.0);
    assert_close("shaft support", volume_of("shaft_support", "{}"), support, 0.005);

    // Half a ring 12.5 to 15.5 over two 15 x 3 ears, 20 wide, plus the
    // corner of each ear that stands outside the ring.
    let (outer, t) = (15.5f64, 3.0f64);
    let x0 = (outer * outer - t * t).sqrt();
    let corner = t * (outer - x0) - (outer * outer / 2.0 * (x0 / outer).acos() - x0 * t / 2.0);
    let clamp = (PI * (outer * outer - 12.5 * 12.5) / 2.0 + 2.0 * 15.0 * t + 2.0 * corner) * 20.0 - 2.0 * hole(5.5, 3.0);
    assert_close("pipe clamp", volume_of("pipe_clamp", "{}"), clamp, 0.005);
}

#[test]
fn boxes_and_their_hardware_match_hand_volumes() {
    // 100 x 60 x 30 with 2.5 walls, four 8 mm bosses tapped 2.5 x 9.
    let project_box = 100.0 * 60.0 * 30.0 - 95.0 * 55.0 * 27.5 + 4.0 * 64.0 * 27.5 - 4.0 * hole(2.5, 9.0);
    assert_close("project box", volume_of("project_box", "{}"), project_box, 0.005);
    // Lid: 2.5 plate, 3.4 holes, a 1.5 x 3 lip 0.2 inside the walls less its four corners.
    let lip = 94.6 * 54.6 - 91.6 * 51.6 - 4.0 * (64.0 - 6.5 * 6.5);
    assert_close("box lid", volume_of("box_lid", "{}"), 100.0 * 60.0 * 2.5 - 4.0 * hole(3.4, 2.5) + lip * 3.0, 0.005);

    // Handle: 106 x 40 outside with 15 mm corners, 86 x 30 opening with 5 mm corners, 12 wide.
    let round = 2.0 * (1.0 - PI / 4.0);
    let handle = (106.0 * 40.0 - round * 225.0) - (86.0 * 30.0 - round * 25.0);
    assert_close("pull handle", volume_of("pull_handle", "{}"), handle * 12.0 - 2.0 * hole(3.3, 10.0), 0.005);

    // Hinge leaf: somewhere between the bare leaf past the barrel and the
    // leaf plus three solid knuckles.
    let (leaf, inner) = (volume_of("hinge_leaf", "{}"), volume_of("hinge_leaf", r#"{"leaf": "inner"}"#));
    assert_between("hinge leaf", leaf, 26.0 * 60.0 * 2.0 - 3.0 * hole(4.5, 2.0), 30.0 * 60.0 * 2.0 + PI * 16.0 * 36.0);
    assert!(inner < leaf, "the inner leaf has one knuckle fewer: {inner:.1} against {leaf:.1}");

    // Cap: 25 x 3 disc, spigot 21 over 17 and 15 long, 0.8 chamfer on its rim.
    let chamfer = 2.0 * PI * (10.5 - 0.8 / 3.0) * 0.32;
    let cap = PI * 12.5 * 12.5 * 3.0 + PI * (10.5 * 10.5 - 8.5 * 8.5) * 15.0 - chamfer;
    assert_close("tube end cap", volume_of("tube_end_cap", "{}"), cap, 0.01);

    // Foot: 25 to 20 over 12, 4.4 hole through a 4.8 seat, 9 mm counterbore above.
    let cone = PI * 12.0 / 3.0 * (12.5 * 12.5 + 12.5 * 10.0 + 100.0);
    assert_close("bumper foot", volume_of("bumper_foot", "{}"), cone - hole(4.4, 4.8) - hole(9.0, 7.2), 0.01);
}
