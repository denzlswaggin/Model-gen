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
    const ADDENDUM: f64 = 1.0;
    const DEDENDUM: f64 = 1.25;

    if teeth < 3 {
        return Err(PartError::invalid("A gear must have at least 3 teeth"));
    }
    if module <= 0.0 {
        return Err(PartError::invalid("Module must be positive"));
    }
    if !(pressure_angle > 0.0 && pressure_angle < 45.0) {
        return Err(PartError::invalid("Pressure angle must be between 0 and 45 degrees"));
    }

    let z = teeth as f64;
    let alpha = pressure_angle.to_radians();
    let pitch_radius = module * z / 2.0;
    let base_radius = pitch_radius * alpha.cos();
    let tip_radius = pitch_radius + module * (ADDENDUM + profile_shift);
    let root_radius = pitch_radius - module * (DEDENDUM - profile_shift);

    if root_radius <= 0.0 {
        return Err(PartError::invalid(format!(
            "{teeth} teeth at module {} gives a negative root radius; increase the tooth count \
             or the profile shift",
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
        teeth,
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
