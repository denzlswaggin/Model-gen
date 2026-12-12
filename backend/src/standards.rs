//! Standards data and the arithmetic derived from it. No geometry kernel here,
//! so everything in this module can be checked as plain numbers and used to
//! validate a request before any solid is built.
//!
//! Ported from `python/src/standards.py`; the tables and formulas are the same.

use std::f64::consts::PI;

use crate::error::PartError;

/// Overlap used wherever a cutting tool breaks a surface, so booleans never
/// meet on coincident faces.
pub const EPS: f64 = 1.0;

// ---------------------------------------------------------------------------
// DIN 6885-1: parallel keys and their keyways
//   (shaft diameter upper bound, key width b, key height h,
//    shaft keyway depth t1, hub keyway depth t2)
// ---------------------------------------------------------------------------
const PARALLEL_KEYS: [(f64, f64, f64, f64, f64); 16] = [
    (8.0, 2.0, 2.0, 1.2, 1.0),
    (10.0, 3.0, 3.0, 1.8, 1.4),
    (12.0, 4.0, 4.0, 2.5, 1.8),
    (17.0, 5.0, 5.0, 3.0, 2.3),
    (22.0, 6.0, 6.0, 3.5, 2.8),
    (30.0, 8.0, 7.0, 4.0, 3.3),
    (38.0, 10.0, 8.0, 5.0, 3.3),
    (44.0, 12.0, 8.0, 5.0, 3.3),
    (50.0, 14.0, 9.0, 5.5, 3.8),
    (58.0, 16.0, 10.0, 6.0, 4.3),
    (65.0, 18.0, 11.0, 7.0, 4.4),
    (75.0, 20.0, 12.0, 7.5, 4.9),
    (85.0, 22.0, 14.0, 9.0, 5.4),
    (95.0, 25.0, 14.0, 9.0, 5.4),
    (110.0, 28.0, 16.0, 10.0, 6.4),
    (130.0, 32.0, 18.0, 11.0, 7.4),
];

/// Keyways start above this shaft diameter; at or below it a bore gets none.
pub const KEY_MIN_SHAFT: f64 = 6.0;

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ParallelKey {
    pub width: f64,
    pub height: f64,
    pub shaft_depth: f64,
    /// How far the keyway reaches beyond the bore surface (t2).
    pub hub_depth: f64,
}

pub fn parallel_key(shaft_diameter: f64) -> Result<ParallelKey, PartError> {
    if shaft_diameter <= KEY_MIN_SHAFT {
        return Err(PartError::invalid(format!(
            "DIN 6885 keyways start above {} mm shaft diameter; got {} mm",
            g(KEY_MIN_SHAFT),
            g(shaft_diameter)
        )));
    }
    for (upper, width, height, shaft_depth, hub_depth) in PARALLEL_KEYS {
        if shaft_diameter <= upper {
            return Ok(ParallelKey { width, height, shaft_depth, hub_depth });
        }
    }
    Err(PartError::invalid(format!(
        "Shaft diameter {} mm is above the largest DIN 6885 band in this table ({} mm)",
        g(shaft_diameter),
        g(PARALLEL_KEYS[PARALLEL_KEYS.len() - 1].0)
    )))
}

/// Keyway (width, hub depth) for a bore, or (0, 0) when the bore is too small
/// to be keyed. Small parts still build; they just have a plain bore.
pub fn bore_keyway(bore_diameter: f64) -> Result<(f64, f64), PartError> {
    if bore_diameter > KEY_MIN_SHAFT {
        let key = parallel_key(bore_diameter)?;
        Ok((key.width, key.hub_depth))
    } else {
        Ok((0.0, 0.0))
    }
}

// ---------------------------------------------------------------------------
// ISO 606: roller chain
//   designation -> (pitch p, roller diameter d1, inner width b1,
//                   plate thickness, transverse pitch)
// ---------------------------------------------------------------------------
const ROLLER_CHAINS: [(&str, f64, f64, f64, f64, f64); 11] = [
    ("05B", 8.000, 5.00, 3.00, 0.8, 5.64),
    ("06B", 9.525, 6.35, 5.72, 1.3, 10.24),
    ("08B", 12.700, 8.51, 7.75, 1.6, 13.92),
    ("10B", 15.875, 10.16, 9.65, 1.7, 16.59),
    ("12B", 19.050, 12.07, 11.68, 1.8, 19.46),
    ("16B", 25.400, 15.88, 17.02, 4.0, 31.88),
    ("20B", 31.750, 19.05, 19.56, 4.5, 36.45),
    ("35", 9.525, 5.08, 4.68, 1.3, 10.13),
    ("40", 12.700, 7.92, 7.85, 1.5, 14.38),
    ("50", 15.875, 10.16, 9.40, 2.0, 18.11),
    ("60", 19.050, 11.91, 12.57, 2.4, 22.78),
];

pub fn chain_sizes() -> Vec<&'static str> {
    ROLLER_CHAINS.iter().map(|c| c.0).collect()
}

#[derive(Debug, Clone, Copy)]
pub struct RollerChain {
    pub pitch: f64,
    pub roller_diameter: f64,
    pub inner_width: f64,
    pub plate_thickness: f64,
    pub transverse_pitch: f64,
    /// Pocket radius, cut larger than the roller so it can articulate.
    pub seating_radius: f64,
    /// Kept just inside the inner width so the link plates clear the body.
    pub tooth_width: f64,
}

pub fn roller_chain(designation: &str) -> Result<RollerChain, PartError> {
    let row = ROLLER_CHAINS.iter().find(|c| c.0 == designation).ok_or_else(|| {
        PartError::invalid(format!(
            "Unknown chain '{designation}'. Known: {}",
            chain_sizes().join(", ")
        ))
    })?;
    let (_, pitch, roller_diameter, inner_width, plate_thickness, transverse_pitch) = *row;
    Ok(RollerChain {
        pitch,
        roller_diameter,
        inner_width,
        plate_thickness,
        transverse_pitch,
        seating_radius: 0.5025 * roller_diameter + 0.05,
        tooth_width: 0.93 * inner_width,
    })
}

pub const MIN_SPROCKET_TEETH: u32 = 7;

/// ISO 606 / ANSI B29.1 tooth space, solved to the points and centres the
/// profile is drawn from. The roller seat is on the +X axis.
#[derive(Debug, Clone)]
pub struct SprocketGeometry {
    pub pitch: f64,
    pub roller_diameter: f64,
    pub teeth: u32,
    pub pitch_radius: f64,
    pub root_radius: f64,
    pub outside_radius: f64,
    pub seating_radius: f64,
    pub working_radius: f64,
    pub working_centre: (f64, f64),
    pub handover: (f64, f64),
    pub tip: (f64, f64),
    pub half_tooth_angle: f64,
    pub tooth_width: f64,
    pub transverse_pitch: f64,
}

pub fn sprocket_geometry(designation: &str, teeth: u32) -> Result<SprocketGeometry, PartError> {
    let chain = roller_chain(designation)?;
    if teeth < MIN_SPROCKET_TEETH {
        return Err(PartError::invalid(format!(
            "A roller chain sprocket needs at least {MIN_SPROCKET_TEETH} teeth, got {teeth}"
        )));
    }
    let z = teeth as f64;
    let pitch = chain.pitch;
    let roller = chain.roller_diameter;

    let half_tooth_angle = PI / z;
    let pitch_radius = pitch / (2.0 * half_tooth_angle.sin());
    let seating_radius = chain.seating_radius;
    let root_radius = pitch_radius - seating_radius;
    // The tip stops short of the top of the roller so the chain can roll off.
    let outside_radius = pitch * (0.6 + 1.0 / half_tooth_angle.tan()) / 2.0;

    // Seating curve spans 120 - 90/z degrees about the roller-to-axis line.
    let seating_half = (60.0 - 45.0 / z).to_radians();

    // Working curve radius, ANSI B29.1 maximum profile.
    let working_radius = roller
        * (0.8 * (18.0 - 56.0 / z).to_radians().cos() + 1.4 * (17.0 - 64.0 / z).to_radians().cos()
            - 1.3025)
        - 0.0381;

    let handover = (
        pitch_radius - seating_radius * seating_half.cos(),
        seating_radius * seating_half.sin(),
    );

    // Tangency puts the working centre on the line through the handover and
    // the roller centre, so the flank continues the pocket outward.
    let offset = working_radius - seating_radius;
    let centre = (pitch_radius + offset * seating_half.cos(), -offset * seating_half.sin());

    // Tooth tip: where the working curve reaches the outside diameter.
    let distance = centre.0.hypot(centre.1);
    let projection =
        (outside_radius.powi(2) + distance.powi(2) - working_radius.powi(2)) / (2.0 * distance);
    let under_root = outside_radius.powi(2) - projection.powi(2);
    if under_root <= 0.0 {
        return Err(PartError::invalid(format!(
            "{designation} at {teeth} teeth: the working curve never reaches the outside diameter"
        )));
    }
    let perpendicular = under_root.sqrt();
    let unit = (centre.0 / distance, centre.1 / distance);
    let normal = (-unit.1, unit.0);
    let tip = (
        projection * unit.0 + perpendicular * normal.0,
        projection * unit.1 + perpendicular * normal.1,
    );
    let tip_angle = tip.1.atan2(tip.0);
    let handover_angle = handover.1.atan2(handover.0);
    if !(handover_angle < tip_angle && tip_angle < half_tooth_angle) {
        return Err(PartError::invalid(format!(
            "{designation} at {teeth} teeth is outside the ANSI maximum profile: its roller is \
             small for its pitch (ratio {:.2}), so the flanks cross before reaching the tip. \
             Use fewer teeth.",
            roller / pitch
        )));
    }

    Ok(SprocketGeometry {
        pitch,
        roller_diameter: roller,
        teeth,
        pitch_radius,
        root_radius,
        outside_radius,
        seating_radius,
        working_radius,
        working_centre: centre,
        handover,
        tip,
        half_tooth_angle,
        tooth_width: chain.tooth_width,
        transverse_pitch: chain.transverse_pitch,
    })
}

// ---------------------------------------------------------------------------
// ISO 53 / DIN 867: involute spur gear
// ---------------------------------------------------------------------------

/// inv(a) = tan(a) - a, the angle between the base circle (where the flank is
/// generated) and the pitch circle (where tooth thickness is specified).
pub fn involute(alpha: f64) -> f64 {
    alpha.tan() - alpha
}

#[derive(Debug, Clone, Copy)]
pub struct GearGeometry {
    pub teeth: u32,
    pub pitch_radius: f64,
    pub base_radius: f64,
    pub tip_radius: f64,
    pub root_radius: f64,
    pub pressure_angle_rad: f64,
    pub angular_pitch: f64,
    /// Half tooth thickness as an angle at the base circle; already folds in inv().
    pub half_thickness_base: f64,
}

pub fn gear_geometry(
    module: f64,
    teeth: u32,
    pressure_angle: f64,
    profile_shift: f64,
) -> Result<GearGeometry, PartError> {
    if teeth < 3 {
        return Err(PartError::invalid("A gear must have at least 3 teeth"));
    }
    gear_geometry_with(module, teeth as f64, pressure_angle, profile_shift, 1.0, 1.25)
}

/// Involute geometry with the tooth depth given explicitly, in modules, and a
/// tooth count that need not be whole.
///
/// The standard gear is addendum 1, dedendum 1.25. An internal gear's tooth
/// SPACE is an external tooth with the two swapped; a bevel gear's tooth form
/// is that of a virtual spur gear with z / cos(pitch angle) teeth, which is
/// rarely a whole number.
pub fn gear_geometry_with(
    module: f64,
    teeth: f64,
    pressure_angle: f64,
    profile_shift: f64,
    addendum: f64,
    dedendum: f64,
) -> Result<GearGeometry, PartError> {
    if module <= 0.0 {
        return Err(PartError::invalid("Module must be positive"));
    }
    if !(pressure_angle > 0.0 && pressure_angle < 45.0) {
        return Err(PartError::invalid("Pressure angle must be between 0 and 45 degrees"));
    }

    let z = teeth;
    let alpha = pressure_angle.to_radians();
    let pitch_radius = module * z / 2.0;
    let base_radius = pitch_radius * alpha.cos();
    let tip_radius = pitch_radius + module * (addendum + profile_shift);
    let root_radius = pitch_radius - module * (dedendum - profile_shift);

    if root_radius <= 0.0 {
        return Err(PartError::invalid(format!(
            "{} teeth at module {} gives a negative root radius; increase the tooth count \
             or the profile shift",
            g(teeth),
            g(module)
        )));
    }
    if tip_radius <= base_radius {
        return Err(PartError::invalid(
            "Tip circle falls inside the base circle - there is no involute flank to draw. \
             Increase the profile shift.",
        ));
    }

    // Profile shift adds material symmetrically about the pitch point.
    let half_thickness_pitch = (PI / 2.0 + 2.0 * profile_shift * alpha.tan()) / z;

    Ok(GearGeometry {
        teeth: teeth.round() as u32,
        pitch_radius,
        base_radius,
        tip_radius,
        root_radius,
        pressure_angle_rad: alpha,
        angular_pitch: 2.0 * PI / z,
        half_thickness_base: half_thickness_pitch + involute(alpha),
    })
}

/// Half tooth thickness, as an angle, at the tip circle. Zero or less means
/// the two flanks cross before the tip: a pointed tooth.
pub fn gear_tip_half_angle(geometry: &GearGeometry) -> f64 {
    let ratio = (geometry.base_radius / geometry.tip_radius).min(1.0);
    geometry.half_thickness_base - involute(ratio.acos())
}

/// Shortest decimal form of a number, the way Python's `:g` prints it: 25 not
/// 25.0, 12.7 not 12.700000.
pub fn g(value: f64) -> String {
    let text = format!("{value:.6}");
    let text = text.trim_end_matches('0').trim_end_matches('.');
    if text.is_empty() || text == "-" { "0".to_string() } else { text.to_string() }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn close(a: f64, b: f64, tolerance: f64) -> bool {
        (a - b).abs() <= tolerance
    }

    #[test]
    fn sprocket_08b_32_matches_iso_606() {
        let s = sprocket_geometry("08B", 32).unwrap();
        // d = p / sin(pi / z)
        assert!(close(2.0 * s.pitch_radius, 129.569, 0.001));
        // Root sits one seating radius under the pitch circle.
        assert!(close(s.root_radius, s.pitch_radius - (0.5025 * 8.51 + 0.05), 1e-12));
        // Outside diameter p (0.6 + cot(pi / z)).
        assert!(close(2.0 * s.outside_radius, 12.7 * (0.6 + 1.0 / (PI / 32.0).tan()), 1e-9));
    }

    #[test]
    fn sprocket_curves_meet_tangentially() {
        for chain in chain_sizes() {
            for teeth in [9, 19, 32, 60] {
                let Ok(s) = sprocket_geometry(chain, teeth) else { continue };
                // Handover lies on the seating circle and on the working circle.
                let seat = (s.handover.0 - s.pitch_radius).hypot(s.handover.1);
                assert!(close(seat, s.seating_radius, 1e-9), "{chain} {teeth}");
                let work = (s.handover.0 - s.working_centre.0).hypot(s.handover.1 - s.working_centre.1);
                assert!(close(work, s.working_radius, 1e-9), "{chain} {teeth}");
                // Tip lies on the working circle and on the outside diameter.
                let tip_work = (s.tip.0 - s.working_centre.0).hypot(s.tip.1 - s.working_centre.1);
                assert!(close(tip_work, s.working_radius, 1e-9), "{chain} {teeth}");
                assert!(close(s.tip.0.hypot(s.tip.1), s.outside_radius, 1e-9), "{chain} {teeth}");
            }
        }
    }

    #[test]
    fn sprocket_refuses_too_few_teeth_and_unknown_chain() {
        assert!(sprocket_geometry("08B", 6).is_err());
        assert!(sprocket_geometry("99Z", 20).is_err());
    }

    #[test]
    fn gear_module_2_24_teeth() {
        let gear = gear_geometry(2.0, 24, 20.0, 0.0).unwrap();
        assert!(close(gear.pitch_radius, 24.0, 1e-12));
        assert!(close(gear.tip_radius, 26.0, 1e-12));
        assert!(close(gear.root_radius, 21.5, 1e-12));
        assert!(close(gear.base_radius, 24.0 * 20f64.to_radians().cos(), 1e-12));
        assert!(gear_tip_half_angle(&gear) > 0.0);
    }

    #[test]
    fn keyways_follow_din_6885() {
        let key = parallel_key(25.0).unwrap();
        assert_eq!((key.width, key.hub_depth), (8.0, 3.3));
        assert_eq!(bore_keyway(5.0).unwrap(), (0.0, 0.0));
        assert!(parallel_key(200.0).is_err());
    }

    #[test]
    fn g_prints_like_python() {
        assert_eq!(g(25.0), "25");
        assert_eq!(g(12.7), "12.7");
        assert_eq!(g(0.0), "0");
    }
}

// ---------------------------------------------------------------------------
// ISO 4014 - hex bolts: size -> (thread diameter, across flats, head height)
// ---------------------------------------------------------------------------
const HEX_BOLTS: &[(&str, f64, f64, f64)] = &[
    ("M2", 2.0, 4.0, 1.4),
    ("M2.5", 2.5, 5.0, 1.7),
    ("M3", 3.0, 5.5, 2.0),
    ("M4", 4.0, 7.0, 2.8),
    ("M5", 5.0, 8.0, 3.5),
    ("M6", 6.0, 10.0, 4.0),
    ("M8", 8.0, 13.0, 5.3),
    ("M10", 10.0, 16.0, 6.4),
    ("M12", 12.0, 18.0, 7.5),
    ("M14", 14.0, 21.0, 8.8),
    ("M16", 16.0, 24.0, 10.0),
    ("M18", 18.0, 27.0, 11.5),
    ("M20", 20.0, 30.0, 12.5),
    ("M22", 22.0, 34.0, 14.0),
    ("M24", 24.0, 36.0, 15.0),
];

pub fn hex_bolt_sizes() -> Vec<&'static str> {
    HEX_BOLTS.iter().map(|row| row.0).collect()
}

pub fn socket_screw_sizes() -> Vec<&'static str> {
    SOCKET_HEAD_SCREWS.iter().map(|row| row.0).collect()
}

pub struct HexBolt {
    pub diameter: f64,
    pub across_flats: f64,
    pub head_height: f64,
}

pub fn hex_bolt(size: &str) -> Result<HexBolt, PartError> {
    HEX_BOLTS
        .iter()
        .find(|row| row.0 == size)
        .map(|&(_, diameter, across_flats, head_height)| HexBolt { diameter, across_flats, head_height })
        .ok_or_else(|| PartError::invalid(format!("Unknown thread size '{size}'")))
}

// ---------------------------------------------------------------------------
// DIN 912 - socket head cap screws:
//   size -> (thread diameter, head diameter, head height, socket across flats)
// ---------------------------------------------------------------------------
const SOCKET_HEAD_SCREWS: &[(&str, f64, f64, f64, f64)] = &[
    ("M2", 2.0, 3.8, 2.0, 1.5),
    ("M2.5", 2.5, 4.5, 2.5, 2.0),
    ("M3", 3.0, 5.5, 3.0, 2.5),
    ("M4", 4.0, 7.0, 4.0, 3.0),
    ("M5", 5.0, 8.5, 5.0, 4.0),
    ("M6", 6.0, 10.0, 6.0, 5.0),
    ("M8", 8.0, 13.0, 8.0, 6.0),
    ("M10", 10.0, 16.0, 10.0, 8.0),
    ("M12", 12.0, 18.0, 12.0, 10.0),
    ("M16", 16.0, 24.0, 16.0, 14.0),
    ("M20", 20.0, 30.0, 20.0, 17.0),
];

pub struct SocketScrew {
    pub diameter: f64,
    pub head_diameter: f64,
    pub head_height: f64,
    pub socket_across_flats: f64,
}

pub fn socket_head_screw(size: &str) -> Result<SocketScrew, PartError> {
    SOCKET_HEAD_SCREWS
        .iter()
        .find(|row| row.0 == size)
        .map(|&(_, diameter, head_diameter, head_height, socket_across_flats)| SocketScrew {
            diameter,
            head_diameter,
            head_height,
            socket_across_flats,
        })
        .ok_or_else(|| PartError::invalid(format!("Unknown socket head screw size '{size}'")))
}

// ---------------------------------------------------------------------------
// DIN 471 - external retaining rings:
//   shaft diameter -> (groove diameter, groove width)
// ---------------------------------------------------------------------------
const RETAINING_RINGS: &[(f64, f64, f64)] = &[
    (6.0, 5.7, 0.8),
    (8.0, 7.6, 0.9),
    (10.0, 9.6, 1.1),
    (12.0, 11.5, 1.1),
    (15.0, 14.3, 1.1),
    (16.0, 15.2, 1.1),
    (20.0, 19.0, 1.35),
    (25.0, 23.9, 1.35),
    (30.0, 28.6, 1.6),
    (35.0, 33.0, 1.85),
    (40.0, 37.5, 1.85),
    (45.0, 42.5, 1.85),
    (50.0, 47.0, 2.15),
    (55.0, 52.0, 2.15),
    (60.0, 57.0, 2.15),
];

/// DIN 471 groove (diameter, width) for the nearest tabulated shaft. Rings
/// exist only for specific diameters, and a groove cut for the wrong ring is
/// worse than none, so anything more than 0.5 mm off is refused.
pub fn retaining_ring_groove(shaft_diameter: f64) -> Result<(f64, f64), PartError> {
    let nearest = RETAINING_RINGS
        .iter()
        .min_by(|a, b| (a.0 - shaft_diameter).abs().total_cmp(&(b.0 - shaft_diameter).abs()))
        .expect("table is not empty");
    if (nearest.0 - shaft_diameter).abs() > 0.5 {
        let sizes: Vec<String> = RETAINING_RINGS.iter().map(|r| g(r.0)).collect();
        return Err(PartError::invalid(format!(
            "No DIN 471 ring for a {} mm shaft (nearest is {}). Available: {}",
            g(shaft_diameter),
            g(nearest.0),
            sizes.join(", ")
        )));
    }
    Ok((nearest.1, nearest.2))
}

// ---------------------------------------------------------------------------
// Synchronous (timing) belts. The pitch line runs through the belt's cords,
// outside the pulley, so outside diameter = pitch diameter - 2 x PLD.
// Groove widths are the common ~0.6 x pitch split: approximate, check a
// supplier drawing before cutting metal.
//   profile -> (pitch, PLD, groove depth, groove width, flank angle or 0 for curvilinear)
// ---------------------------------------------------------------------------
const TIMING_BELTS: &[(&str, f64, f64, f64, f64, f64)] = &[
    ("GT2", 2.0, 0.2540, 0.76, 1.20, 0.0),
    ("HTD3M", 3.0, 0.3810, 1.17, 1.83, 0.0),
    ("HTD5M", 5.0, 0.5715, 2.06, 3.05, 0.0),
    ("HTD8M", 8.0, 0.6858, 3.38, 4.88, 0.0),
    ("T5", 5.0, 0.5000, 1.20, 2.65, 40.0),
    ("T10", 10.0, 1.0000, 2.50, 5.30, 40.0),
];

pub fn belt_profiles() -> Vec<&'static str> {
    TIMING_BELTS.iter().map(|row| row.0).collect()
}

/// Everything needed to draw one groove of a timing pulley, laid out on +X.
#[derive(Debug, Clone)]
pub struct PulleyGroove {
    pub pitch: f64,
    pub pitch_diameter: f64,
    pub outside_diameter: f64,
    pub outside_radius: f64,
    pub root_radius: f64,
    pub depth: f64,
    pub half_width: f64,
    /// How far out the groove's breakout points sit along X.
    pub breakout_x: f64,
    /// Half width of the flat bottom of a trapezoidal groove; None for a
    /// curvilinear one, which is a single arc.
    pub bottom_half_width: Option<f64>,
}

pub fn pulley_groove(profile: &str, teeth: u32) -> Result<PulleyGroove, PartError> {
    let &(_, pitch, pld, depth, width, flank_angle) = TIMING_BELTS
        .iter()
        .find(|row| row.0 == profile)
        .ok_or_else(|| PartError::invalid(format!("Unknown belt profile '{profile}'")))?;
    if teeth < 6 {
        return Err(PartError::invalid("A timing pulley needs at least 6 teeth"));
    }

    let pitch_diameter = pitch * teeth as f64 / PI;
    let outside_diameter = pitch_diameter - 2.0 * pld;
    let outside_radius = outside_diameter / 2.0;
    let root_radius = outside_radius - depth;
    let half_width = width / 2.0;

    if root_radius <= 0.0 {
        return Err(PartError::invalid(format!(
            "{teeth} teeth is too few for a {profile} groove - the groove would cut past the centre of the pulley"
        )));
    }
    if half_width >= outside_radius {
        return Err(PartError::invalid(format!("{profile} groove is wider than the pulley")));
    }
    let arc_pitch = PI * outside_diameter / teeth as f64;
    let land = arc_pitch - width;
    if land <= 0.1 * arc_pitch {
        return Err(PartError::invalid(format!(
            "{teeth} teeth leaves only {land:.2} mm of land between {profile} grooves - use more teeth"
        )));
    }

    let breakout_x = (outside_radius.powi(2) - half_width.powi(2)).sqrt();
    let bottom_half_width = if flank_angle > 0.0 {
        let bottom = half_width - depth * (flank_angle / 2.0).to_radians().tan();
        if bottom <= 0.0 {
            return Err(PartError::invalid(format!("{profile} flanks meet before reaching the bottom of the groove")));
        }
        Some(bottom)
    } else {
        if breakout_x - root_radius <= 1e-9 {
            return Err(PartError::invalid(format!(
                "{profile} groove at {teeth} teeth has no valid arc - it is too deep for its width"
            )));
        }
        None
    };

    Ok(PulleyGroove {
        pitch,
        pitch_diameter,
        outside_diameter,
        outside_radius,
        root_radius,
        depth,
        half_width,
        breakout_x,
        bottom_half_width,
    })
}

// ---------------------------------------------------------------------------
// ISO 4183 / DIN 2211 - V-belt pulley grooves. A V-belt pulley is specified
// by its DATUM diameter, where the belt's neutral layer runs.
//   profile -> (datum width, height above datum, depth below datum,
//               groove pitch, edge distance, datum diameter at or below
//               which the groove is 34 rather than 38 degrees)
// ---------------------------------------------------------------------------
const V_BELT_GROOVES: &[(&str, f64, f64, f64, f64, f64, f64)] = &[
    ("SPZ", 8.5, 2.0, 9.0, 12.0, 8.0, 80.0),
    ("SPA", 11.0, 2.75, 11.0, 15.0, 10.0, 118.0),
    ("SPB", 14.0, 3.5, 14.0, 19.0, 12.5, 190.0),
    ("SPC", 19.0, 4.8, 19.0, 25.5, 17.0, 315.0),
    ("Z", 8.5, 2.0, 7.0, 12.0, 7.0, 80.0),
    ("A", 11.0, 2.75, 8.7, 15.0, 9.0, 118.0),
    ("B", 14.0, 3.5, 10.8, 19.0, 11.5, 190.0),
    ("C", 19.0, 4.8, 14.3, 25.5, 16.0, 315.0),
];

pub fn v_belt_profiles() -> Vec<&'static str> {
    V_BELT_GROOVES.iter().map(|row| row.0).collect()
}

#[derive(Debug, Clone)]
pub struct VBeltGroove {
    pub outside_diameter: f64,
    pub root_diameter: f64,
    pub angle: f64,
    pub top_width: f64,
    pub root_width: f64,
    pub pitch: f64,
    pub edge_distance: f64,
}

pub fn v_belt_groove(profile: &str, datum_diameter: f64) -> Result<VBeltGroove, PartError> {
    let &(_, datum_width, above, below, pitch, edge_distance, swap) = V_BELT_GROOVES
        .iter()
        .find(|row| row.0 == profile)
        .ok_or_else(|| PartError::invalid(format!("Unknown V-belt profile '{profile}'")))?;
    if datum_diameter <= 0.0 {
        return Err(PartError::invalid("Datum diameter must be positive"));
    }

    // A small pulley bends the belt harder, widening its section, so the
    // groove closes up to keep the flanks in contact.
    let angle: f64 = if datum_diameter <= swap { 34.0 } else { 38.0 };
    let half = (angle / 2.0).to_radians().tan();
    let root_width = datum_width - 2.0 * below * half;
    if root_width <= 0.0 {
        return Err(PartError::invalid(format!(
            "A {profile} groove at {} degrees closes to nothing {} mm below the datum line - the flanks cross",
            g(angle),
            g(below)
        )));
    }
    let root_diameter = datum_diameter - 2.0 * below;
    if root_diameter <= 0.0 {
        return Err(PartError::invalid(format!(
            "A {profile} groove is {} mm deep below the datum line, which a {} mm datum diameter cannot carry",
            g(below),
            g(datum_diameter)
        )));
    }

    Ok(VBeltGroove {
        outside_diameter: datum_diameter + 2.0 * above,
        root_diameter,
        angle,
        top_width: datum_width + 2.0 * above * half,
        root_width,
        pitch,
        edge_distance,
    })
}

// ---------------------------------------------------------------------------
// DIN 625-1 - deep groove ball bearings: designation -> (bore, outside, width).
// The mounting dimensions are exact. Ball size and count are not part of the
// boundary standard, so they are derived: fine for a model, not a load rating.
// ---------------------------------------------------------------------------
const BALL_BEARINGS: &[(&str, f64, f64, f64)] = &[
    ("6000", 10.0, 26.0, 8.0),
    ("6001", 12.0, 28.0, 8.0),
    ("6002", 15.0, 32.0, 9.0),
    ("6003", 17.0, 35.0, 10.0),
    ("6004", 20.0, 42.0, 12.0),
    ("6005", 25.0, 47.0, 12.0),
    ("6006", 30.0, 55.0, 13.0),
    ("6007", 35.0, 62.0, 14.0),
    ("6008", 40.0, 68.0, 15.0),
    ("6200", 10.0, 30.0, 9.0),
    ("6201", 12.0, 32.0, 10.0),
    ("6202", 15.0, 35.0, 11.0),
    ("6203", 17.0, 40.0, 12.0),
    ("6204", 20.0, 47.0, 14.0),
    ("6205", 25.0, 52.0, 15.0),
    ("6206", 30.0, 62.0, 16.0),
    ("6207", 35.0, 72.0, 17.0),
    ("6208", 40.0, 80.0, 18.0),
    ("6300", 10.0, 35.0, 11.0),
    ("6301", 12.0, 37.0, 12.0),
    ("6302", 15.0, 42.0, 13.0),
    ("6303", 17.0, 47.0, 14.0),
    ("6304", 20.0, 52.0, 15.0),
    ("6305", 25.0, 62.0, 17.0),
    ("6306", 30.0, 72.0, 19.0),
    ("6307", 35.0, 80.0, 21.0),
    ("6308", 40.0, 90.0, 23.0),
    ("6310", 50.0, 110.0, 27.0),
];

pub fn bearing_sizes() -> Vec<&'static str> {
    BALL_BEARINGS.iter().map(|row| row.0).collect()
}

#[derive(Debug, Clone)]
pub struct BallBearing {
    pub bore: f64,
    pub outside: f64,
    pub width: f64,
    pub pitch_diameter: f64,
    pub ball_diameter: f64,
    pub ball_count: u32,
}

pub fn ball_bearing(designation: &str) -> Result<BallBearing, PartError> {
    let &(_, bore, outside, width) = BALL_BEARINGS
        .iter()
        .find(|row| row.0 == designation)
        .ok_or_else(|| PartError::invalid(format!("Unknown bearing '{designation}'")))?;
    let pitch_diameter = (outside + bore) / 2.0;
    // Ball = 30% of the radial section, count from the spacing that leaves:
    // within one ball of a real bearing across the range.
    let ball_diameter = 0.30 * (outside - bore);
    let ball_count = ((PI * pitch_diameter / (1.7 * ball_diameter)) as u32).max(5);
    Ok(BallBearing { bore, outside, width, pitch_diameter, ball_diameter, ball_count })
}

// ---------------------------------------------------------------------------
// ISO 53 helical gears, worked in the TRANSVERSE plane: the section that gets
// swept is an involute of the transverse module and pressure angle,
//     mt = mn / cos(beta)      tan(alpha_t) = tan(alpha_n) / cos(beta)
// so the pitch diameter is larger than a spur gear of the same normal module.
// ---------------------------------------------------------------------------
#[derive(Debug, Clone)]
pub struct HelicalGeometry {
    pub gear: GearGeometry,
    pub transverse_module: f64,
    pub helix_angle_rad: f64,
}

pub fn helical_gear_geometry(
    normal_module: f64,
    teeth: u32,
    helix_angle: f64,
    pressure_angle: f64,
    profile_shift: f64,
) -> Result<HelicalGeometry, PartError> {
    helical_gear_geometry_with(normal_module, teeth, helix_angle, pressure_angle, profile_shift, 1.0)
}

/// As `helical_gear_geometry`, with the addendum given in transverse modules.
pub fn helical_gear_geometry_with(
    normal_module: f64,
    teeth: u32,
    helix_angle: f64,
    pressure_angle: f64,
    profile_shift: f64,
    addendum: f64,
) -> Result<HelicalGeometry, PartError> {
    if !(0.0..45.0).contains(&helix_angle) {
        return Err(PartError::invalid(format!(
            "Helix angle must be between 0 and 45 degrees, got {}",
            g(helix_angle)
        )));
    }
    let beta = helix_angle.to_radians();
    let transverse_module = normal_module / beta.cos();
    let transverse_pressure = (pressure_angle.to_radians().tan() / beta.cos()).atan().to_degrees();
    if teeth < 3 {
        return Err(PartError::invalid("A gear must have at least 3 teeth"));
    }
    let gear =
        gear_geometry_with(transverse_module, teeth as f64, transverse_pressure, profile_shift, addendum, 1.25)?;
    Ok(HelicalGeometry { gear, transverse_module, helix_angle_rad: beta })
}

/// Nominal diameter of a coarse metric thread, for set screws and the like.
pub fn thread_diameter(size: &str) -> Result<f64, PartError> {
    hex_bolt(size).map(|bolt| bolt.diameter)
}

/// Set screw sizes the catalog offers, with "none" for a plain part.
pub const SET_SCREW_SIZES: [&str; 7] = ["none", "M3", "M4", "M5", "M6", "M8", "M10"];

// ---------------------------------------------------------------------------
// ISO 14 - straight-sided splines, light and medium series:
//   designation N x d x D -> (number of splines, minor diameter d,
//                             major diameter D, spline width B)
// Transcribed from the published table, not checked against the standard
// itself: verify before cutting metal.
// ---------------------------------------------------------------------------
const SPLINES: &[(&str, u32, f64, f64, f64)] = &[
    ("6x11x14", 6, 11.0, 14.0, 3.0),
    ("6x13x16", 6, 13.0, 16.0, 3.5),
    ("6x16x20", 6, 16.0, 20.0, 4.0),
    ("6x18x22", 6, 18.0, 22.0, 5.0),
    ("6x21x25", 6, 21.0, 25.0, 5.0),
    ("6x23x26", 6, 23.0, 26.0, 6.0),
    ("6x23x28", 6, 23.0, 28.0, 6.0),
    ("6x26x30", 6, 26.0, 30.0, 6.0),
    ("6x26x32", 6, 26.0, 32.0, 6.0),
    ("6x28x32", 6, 28.0, 32.0, 7.0),
    ("6x28x34", 6, 28.0, 34.0, 7.0),
    ("8x32x36", 8, 32.0, 36.0, 6.0),
    ("8x32x38", 8, 32.0, 38.0, 6.0),
    ("8x36x40", 8, 36.0, 40.0, 7.0),
    ("8x36x42", 8, 36.0, 42.0, 7.0),
    ("8x42x46", 8, 42.0, 46.0, 8.0),
    ("8x42x48", 8, 42.0, 48.0, 8.0),
    ("8x46x50", 8, 46.0, 50.0, 9.0),
    ("8x46x54", 8, 46.0, 54.0, 9.0),
    ("8x52x58", 8, 52.0, 58.0, 10.0),
    ("8x52x60", 8, 52.0, 60.0, 10.0),
    ("8x56x62", 8, 56.0, 62.0, 10.0),
    ("8x56x65", 8, 56.0, 65.0, 10.0),
    ("8x62x68", 8, 62.0, 68.0, 12.0),
    ("8x62x72", 8, 62.0, 72.0, 12.0),
];

pub fn spline_sizes() -> Vec<&'static str> {
    SPLINES.iter().map(|row| row.0).collect()
}

#[derive(Debug, Clone, Copy)]
pub struct Spline {
    pub count: u32,
    pub minor_diameter: f64,
    pub major_diameter: f64,
    pub width: f64,
}

pub fn spline(designation: &str) -> Result<Spline, PartError> {
    SPLINES
        .iter()
        .find(|row| row.0 == designation)
        .map(|&(_, count, minor_diameter, major_diameter, width)| Spline { count, minor_diameter, major_diameter, width })
        .ok_or_else(|| PartError::invalid(format!("Unknown spline '{designation}'")))
}

// ---------------------------------------------------------------------------
// Fastener hardware. Every table below is keyed by thread size (or, for
// retaining rings, by the shaft or bore) and was transcribed from published
// tables, not checked against the standards themselves.
// ---------------------------------------------------------------------------

type Table<const N: usize> = &'static [(&'static str, [f64; N])];

fn row<const N: usize>(table: Table<N>, size: &str, what: &str) -> Result<[f64; N], PartError> {
    table
        .iter()
        .find(|row| row.0 == size)
        .map(|row| row.1)
        .ok_or_else(|| PartError::invalid(format!("There is no {what} in size '{size}'")))
}

fn sizes<const N: usize>(table: Table<N>) -> Vec<&'static str> {
    table.iter().map(|row| row.0).collect()
}

/// ISO 261 coarse threads: size -> [nominal diameter, pitch].
const THREADS: Table<2> = &[
    ("M2", [2.0, 0.4]),
    ("M2.5", [2.5, 0.45]),
    ("M3", [3.0, 0.5]),
    ("M4", [4.0, 0.7]),
    ("M5", [5.0, 0.8]),
    ("M6", [6.0, 1.0]),
    ("M8", [8.0, 1.25]),
    ("M10", [10.0, 1.5]),
    ("M12", [12.0, 1.75]),
    ("M14", [14.0, 2.0]),
    ("M16", [16.0, 2.0]),
    ("M18", [18.0, 2.5]),
    ("M20", [20.0, 2.5]),
    ("M22", [22.0, 2.5]),
    ("M24", [24.0, 3.0]),
];

#[derive(Debug, Clone, Copy)]
pub struct Thread {
    pub diameter: f64,
    pub pitch: f64,
}

impl Thread {
    /// The hole an internal thread is modelled as: the tap drill, nominal
    /// diameter less one pitch.
    pub fn tap_drill(&self) -> f64 {
        self.diameter - self.pitch
    }
}

pub fn thread(size: &str) -> Result<Thread, PartError> {
    row(THREADS, size, "metric coarse thread").map(|[diameter, pitch]| Thread { diameter, pitch })
}

pub fn thread_sizes() -> Vec<&'static str> {
    sizes(THREADS)
}

/// ISO 4032 hex nuts: [across flats, height].
const HEX_NUTS: Table<2> = &[
    ("M2", [4.0, 1.6]),
    ("M2.5", [5.0, 2.0]),
    ("M3", [5.5, 2.4]),
    ("M4", [7.0, 3.2]),
    ("M5", [8.0, 4.7]),
    ("M6", [10.0, 5.2]),
    ("M8", [13.0, 6.8]),
    ("M10", [16.0, 8.4]),
    ("M12", [18.0, 10.8]),
    ("M14", [21.0, 12.8]),
    ("M16", [24.0, 14.8]),
    ("M20", [30.0, 18.0]),
    ("M24", [36.0, 21.5]),
];

/// DIN 985 nylon insert lock nuts: [across flats, overall height].
const NYLOC_NUTS: Table<2> = &[
    ("M3", [5.5, 4.0]),
    ("M4", [7.0, 5.0]),
    ("M5", [8.0, 5.0]),
    ("M6", [10.0, 6.0]),
    ("M8", [13.0, 8.0]),
    ("M10", [17.0, 10.0]),
    ("M12", [19.0, 12.0]),
    ("M16", [24.0, 16.0]),
    ("M20", [30.0, 20.0]),
    ("M24", [36.0, 24.0]),
];

/// DIN 6923 flange nuts: [across flats, flange diameter, height].
const FLANGE_NUTS: Table<3> = &[
    ("M5", [8.0, 11.8, 5.0]),
    ("M6", [10.0, 14.2, 6.0]),
    ("M8", [13.0, 17.9, 8.0]),
    ("M10", [15.0, 21.8, 10.0]),
    ("M12", [18.0, 26.0, 12.0]),
    ("M16", [24.0, 34.5, 16.0]),
    ("M20", [30.0, 42.8, 20.0]),
];

/// DIN 562 thin square nuts: [width across flats, height].
const SQUARE_NUTS: Table<2> = &[
    ("M2", [4.0, 1.2]),
    ("M2.5", [5.0, 1.6]),
    ("M3", [5.5, 1.8]),
    ("M4", [7.0, 2.2]),
    ("M5", [8.0, 2.7]),
    ("M6", [10.0, 3.2]),
    ("M8", [13.0, 4.0]),
    ("M10", [17.0, 5.0]),
];

/// ISO 7089 (DIN 125 A) plain washers: [hole, outside diameter, thickness].
const PLAIN_WASHERS: Table<3> = &[
    ("M2", [2.2, 5.0, 0.3]),
    ("M2.5", [2.7, 6.0, 0.5]),
    ("M3", [3.2, 7.0, 0.5]),
    ("M4", [4.3, 9.0, 0.8]),
    ("M5", [5.3, 10.0, 1.0]),
    ("M6", [6.4, 12.0, 1.6]),
    ("M8", [8.4, 16.0, 1.6]),
    ("M10", [10.5, 20.0, 2.0]),
    ("M12", [13.0, 24.0, 2.5]),
    ("M14", [15.0, 28.0, 2.5]),
    ("M16", [17.0, 30.0, 3.0]),
    ("M20", [21.0, 37.0, 3.0]),
    ("M24", [25.0, 44.0, 4.0]),
];

/// DIN 127 B spring lock washers: [hole, outside diameter, thickness].
const SPRING_WASHERS: Table<3> = &[
    ("M3", [3.1, 6.2, 0.8]),
    ("M4", [4.1, 7.6, 0.9]),
    ("M5", [5.1, 9.2, 1.2]),
    ("M6", [6.1, 11.8, 1.6]),
    ("M8", [8.1, 14.8, 2.0]),
    ("M10", [10.2, 18.1, 2.2]),
    ("M12", [12.2, 21.1, 2.5]),
    ("M16", [16.2, 27.4, 3.5]),
    ("M20", [20.2, 33.6, 4.0]),
    ("M24", [24.5, 40.0, 5.0]),
];

/// ISO 10642 (DIN 7991) countersunk socket screws: [head diameter, head height, socket].
const COUNTERSUNK_SCREWS: Table<3> = &[
    ("M3", [6.0, 1.7, 2.0]),
    ("M4", [8.0, 2.3, 2.5]),
    ("M5", [10.0, 2.8, 3.0]),
    ("M6", [12.0, 3.3, 4.0]),
    ("M8", [16.0, 4.4, 5.0]),
    ("M10", [20.0, 5.5, 6.0]),
    ("M12", [24.0, 6.5, 8.0]),
    ("M16", [30.0, 7.5, 10.0]),
    ("M20", [36.0, 8.5, 12.0]),
];

/// ISO 7380 button head socket screws: [head diameter, head height, socket].
const BUTTON_SCREWS: Table<3> = &[
    ("M3", [5.7, 1.65, 2.0]),
    ("M4", [7.6, 2.2, 2.5]),
    ("M5", [9.5, 2.75, 3.0]),
    ("M6", [10.5, 3.3, 4.0]),
    ("M8", [14.0, 4.4, 5.0]),
    ("M10", [17.5, 5.5, 6.0]),
    ("M12", [21.0, 6.6, 8.0]),
];

/// ISO 4026 (DIN 913) socket set screws: [socket across flats].
const SET_SCREWS: Table<1> = &[
    ("M3", [1.5]),
    ("M4", [2.0]),
    ("M5", [2.5]),
    ("M6", [3.0]),
    ("M8", [4.0]),
    ("M10", [5.0]),
    ("M12", [6.0]),
    ("M16", [8.0]),
    ("M20", [10.0]),
];

/// DIN 471 external retaining rings, by shaft diameter:
/// [thickness, free inside diameter, radial width].
const CIRCLIPS_EXTERNAL: Table<3> = &[
    ("6", [0.7, 5.6, 1.3]),
    ("8", [0.8, 7.4, 1.5]),
    ("10", [1.0, 9.3, 1.8]),
    ("12", [1.0, 11.0, 1.8]),
    ("15", [1.0, 13.8, 2.2]),
    ("16", [1.0, 14.7, 2.2]),
    ("20", [1.2, 18.5, 2.6]),
    ("25", [1.2, 23.2, 3.0]),
    ("30", [1.5, 27.9, 3.5]),
    ("35", [1.75, 32.2, 3.9]),
    ("40", [1.75, 36.5, 4.4]),
    ("45", [1.75, 41.5, 4.7]),
    ("50", [2.0, 45.8, 5.1]),
    ("55", [2.0, 50.8, 5.4]),
    ("60", [2.0, 55.8, 5.8]),
];

/// DIN 472 internal retaining rings, by bore diameter:
/// [thickness, free outside diameter, radial width].
const CIRCLIPS_INTERNAL: Table<3> = &[
    ("10", [1.0, 10.8, 1.4]),
    ("12", [1.0, 13.0, 1.7]),
    ("16", [1.0, 17.3, 2.0]),
    ("20", [1.0, 21.5, 2.3]),
    ("22", [1.0, 23.5, 2.5]),
    ("25", [1.2, 26.9, 2.7]),
    ("28", [1.2, 30.1, 2.9]),
    ("30", [1.2, 32.1, 3.0]),
    ("32", [1.2, 34.4, 3.2]),
    ("35", [1.5, 37.8, 3.4]),
    ("40", [1.75, 43.5, 3.9]),
    ("47", [1.75, 50.5, 4.4]),
    ("52", [2.0, 56.2, 4.7]),
    ("62", [2.0, 66.2, 5.2]),
];

/// NEMA stepper motor faces: [frame size, bolt square, pilot hole, screw
/// clearance hole]. The pilot hole clears the motor's boss by half a millimetre.
const NEMA_FRAMES: Table<4> = &[
    ("NEMA 14", [35.2, 26.0, 22.5, 3.4]),
    ("NEMA 17", [42.3, 31.0, 22.5, 3.4]),
    ("NEMA 23", [56.4, 47.14, 38.6, 5.5]),
    ("NEMA 34", [86.0, 69.6, 73.5, 6.6]),
];

macro_rules! hardware_table {
    ($lookup:ident, $sizes:ident, $table:ident, $n:literal, $what:literal) => {
        pub fn $lookup(size: &str) -> Result<[f64; $n], PartError> {
            row($table, size, $what)
        }
        pub fn $sizes() -> Vec<&'static str> {
            sizes($table)
        }
    };
}

hardware_table!(hex_nut, hex_nut_sizes, HEX_NUTS, 2, "hex nut");
hardware_table!(nyloc_nut, nyloc_nut_sizes, NYLOC_NUTS, 2, "lock nut");
hardware_table!(flange_nut, flange_nut_sizes, FLANGE_NUTS, 3, "flange nut");
hardware_table!(square_nut, square_nut_sizes, SQUARE_NUTS, 2, "square nut");
hardware_table!(plain_washer, plain_washer_sizes, PLAIN_WASHERS, 3, "plain washer");
hardware_table!(spring_washer, spring_washer_sizes, SPRING_WASHERS, 3, "spring washer");
hardware_table!(countersunk_screw, countersunk_screw_sizes, COUNTERSUNK_SCREWS, 3, "countersunk screw");
hardware_table!(button_screw, button_screw_sizes, BUTTON_SCREWS, 3, "button head screw");
hardware_table!(set_screw, set_screw_sizes, SET_SCREWS, 1, "set screw");
hardware_table!(circlip_external, circlip_external_sizes, CIRCLIPS_EXTERNAL, 3, "external retaining ring");
hardware_table!(circlip_internal, circlip_internal_sizes, CIRCLIPS_INTERNAL, 3, "internal retaining ring");
hardware_table!(nema_frame, nema_frame_sizes, NEMA_FRAMES, 4, "motor frame");
