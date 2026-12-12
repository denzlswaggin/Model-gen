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
