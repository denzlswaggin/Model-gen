//! Worm drive: a cylindrical worm (Archimedean, DIN 3975 form ZA) and the
//! worm wheel it runs with.
//!
//! A worm is specified in its AXIAL section, where a ZA thread is a straight-
//! sided rack tooth of module m: axial pitch pi * m, lead = starts * pitch.
//! The wheel's transverse module is that same m.

use std::f64::consts::{PI, TAU};

use glam::DVec3;
use opencascade::primitives::{Shape, Solid, Wire};
use serde::Serialize;

use crate::catalog::Figure;
use crate::error::PartError;
use crate::geom::{self, polar, Outline};
use crate::parts::helical_gear::helix_body;
use crate::standards::{self, g, HelicalGeometry};

/// Thread depth below the pitch cylinder, in modules: 1 plus 0.2 clearance.
const WORM_DEDENDUM: f64 = 1.2;
/// Loft sections per turn of thread: close enough that the surface through
/// them follows the helix rather than cutting corners.
const SECTIONS_PER_TURN: f64 = 16.0;
/// Points sampled along each thread flank.
const FLANK_SAMPLES: usize = 10;

fn lead_angle(module: f64, starts: u32, pitch_diameter: f64) -> f64 {
    (starts as f64 * module / pitch_diameter).atan()
}

fn check_worm(module: f64, pitch_diameter: f64) -> Result<(), PartError> {
    // Below about six modules the root is a thin stalk and the lead angle
    // climbs past what a worm can be cut to.
    if pitch_diameter < 6.0 * module {
        return Err(PartError::invalid(format!(
            "A {} mm pitch diameter is too small for module {} - a worm needs at least {} mm",
            g(pitch_diameter),
            g(module),
            g(6.0 * module)
        )));
    }
    Ok(())
}

#[derive(Debug, Clone, Serialize)]
pub struct WormParams {
    pub module: f64,
    pub starts: u32,
    pub pitch_diameter: f64,
    pub length: f64,
    pub bore_diameter: f64,
    pub hand: String,
    pub pressure_angle: f64,
    pub keyway_width: f64,
    pub keyway_depth: f64,
}

impl WormParams {
    pub fn derive(
        module: f64,
        starts: u32,
        pitch_diameter: f64,
        length: f64,
        bore: f64,
        hand: String,
        pressure_angle: f64,
    ) -> Result<Self, PartError> {
        check_worm(module, pitch_diameter)?;
        let lead = starts as f64 * PI * module;
        if length < lead {
            return Err(PartError::invalid(format!(
                "A {} mm worm is shorter than one turn of its thread (the lead is {lead:.2} mm)",
                g(length)
            )));
        }
        let (keyway_width, keyway_depth) = if bore > 0.0 { standards::bore_keyway(bore)? } else { (0.0, 0.0) };
        let root_diameter = pitch_diameter - 2.0 * WORM_DEDENDUM * module;
        if bore > 0.0 && bore + 2.0 * keyway_depth + 2.0 * module > root_diameter {
            return Err(PartError::invalid(format!(
                "A {} mm bore leaves less than one module of metal under the thread (root diameter is {root_diameter:.2} mm)",
                g(bore)
            )));
        }
        Ok(Self {
            module,
            starts,
            pitch_diameter,
            length,
            bore_diameter: bore,
            hand,
            pressure_angle,
            keyway_width,
            keyway_depth,
        })
    }

    fn lead(&self) -> f64 {
        self.starts as f64 * PI * self.module
    }

    fn tip_radius(&self) -> f64 {
        self.pitch_diameter / 2.0 + self.module
    }

    fn root_radius(&self) -> f64 {
        self.pitch_diameter / 2.0 - WORM_DEDENDUM * self.module
    }

    /// Half the angle a thread spans at `radius`, seen along the axis. In the
    /// axial section the thread is a rack tooth, a quarter pitch either side
    /// of its centre on the pitch line; along the helix, axial distance is
    /// angle, which makes each flank an Archimedean spiral.
    fn half_angle(&self, radius: f64) -> f64 {
        let half_thickness =
            PI * self.module / 4.0 - (radius - self.pitch_diameter / 2.0) * self.pressure_angle.to_radians().tan();
        half_thickness * TAU / self.lead()
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            Figure { label: "Lead", value: self.lead(), unit: "mm" },
            Figure {
                label: "Lead angle",
                value: lead_angle(self.module, self.starts, self.pitch_diameter).to_degrees(),
                unit: "deg",
            },
            Figure { label: "Tip diameter", value: 2.0 * self.tip_radius(), unit: "mm" },
            Figure { label: "Root diameter", value: 2.0 * self.root_radius(), unit: "mm" },
        ]
    }

    /// The worm's section square to its axis, turned by `turn` at height `z`.
    fn section(&self, turn: f64, z: f64) -> Result<Wire, PartError> {
        let (root, tip) = (self.root_radius(), self.tip_radius());
        let pitch = TAU / self.starts as f64;
        let radii: Vec<f64> =
            (0..FLANK_SAMPLES).map(|i| root + (tip - root) * i as f64 / (FLANK_SAMPLES - 1) as f64).collect();

        let mut outline = Outline::placed(turn, z);
        for start in 0..self.starts {
            let centre = start as f64 * pitch;
            let rising: Vec<_> = radii.iter().map(|&r| polar(r, centre - self.half_angle(r))).collect();
            let falling: Vec<_> = radii.iter().rev().map(|&r| polar(r, centre + self.half_angle(r))).collect();

            outline.spline(&rising);
            outline.arc(rising[FLANK_SAMPLES - 1], polar(tip, centre), falling[0]);
            outline.spline(&falling);
            // Root, round to where the next thread rises.
            outline.arc(
                falling[FLANK_SAMPLES - 1],
                polar(root, centre + pitch / 2.0),
                polar(root, centre + pitch - self.half_angle(root)),
            );
        }
        outline.into_wire("Worm")
    }

    /// Axis along Z. The thread runs the full length; the ends are cut square.
    pub fn build(&self) -> Result<Shape, PartError> {
        let turns = self.length / self.lead();
        // A right-hand thread climbs anticlockwise seen from above.
        let twist = if self.hand == "left" { -TAU * turns } else { TAU * turns };
        let sections = ((turns * SECTIONS_PER_TURN).ceil() as usize + 1).max(3);
        let wires: Vec<Wire> = (0..sections)
            .map(|index| {
                let fraction = index as f64 / (sections - 1) as f64;
                self.section(twist * fraction, self.length * fraction)
            })
            .collect::<Result<_, _>>()?;
        let mut body = Shape::from(Solid::loft(wires.iter()));

        if self.bore_diameter > 0.0 {
            let bore = geom::bore_tool(self.bore_diameter, 0.0, self.length, self.keyway_width, self.keyway_depth)?;
            body = geom::subtract(&body, &bore);
        }
        Ok(body.clean())
    }
}

/// How far the wheel's teeth stand above the throat at the edges of the
/// face, in modules, so they wrap part way round the worm.
const WHEEL_ADDENDUM: f64 = 1.5;

/// Worm wheel, throated. The teeth are helical involutes at the worm's lead
/// angle, with a concave throat turned into their tips to the worm's root
/// radius. A hobbed wheel's flanks are the envelope of the worm itself; these
/// are the usual CAD stand-in and run correctly on the pitch line.
#[derive(Debug, Clone, Serialize)]
pub struct WormWheelParams {
    pub module: f64,
    pub num_teeth: u32,
    pub worm_starts: u32,
    pub worm_pitch_diameter: f64,
    pub face_width: f64,
    pub bore_diameter: f64,
    pub hub_diameter: f64,
    pub hub_length: f64,
    pub hand: String,
    pub pressure_angle: f64,
    pub keyway_width: f64,
    pub keyway_depth: f64,
}

impl WormWheelParams {
    #[allow(clippy::too_many_arguments)]
    pub fn derive(
        module: f64,
        num_teeth: u32,
        worm_starts: u32,
        worm_pitch_diameter: f64,
        face_width: f64,
        bore: f64,
        hub: f64,
        hub_length: f64,
        hand: String,
        pressure_angle: f64,
    ) -> Result<Self, PartError> {
        check_worm(module, worm_pitch_diameter)?;
        if hub > 0.0 && hub <= bore {
            return Err(PartError::invalid(format!(
                "Hub diameter {} must be larger than the bore {}, or 0 for no hub",
                g(hub),
                g(bore)
            )));
        }
        if face_width > worm_pitch_diameter + 2.0 * module {
            return Err(PartError::invalid(format!(
                "A {} mm face is wider than the worm it wraps ({} mm over the threads)",
                g(face_width),
                g(worm_pitch_diameter + 2.0 * module)
            )));
        }
        let (keyway_width, keyway_depth) = standards::bore_keyway(bore)?;
        let params = Self {
            module,
            num_teeth,
            worm_starts,
            worm_pitch_diameter,
            face_width,
            bore_diameter: bore,
            hub_diameter: hub,
            hub_length,
            hand,
            pressure_angle,
            keyway_width,
            keyway_depth,
        };
        let geometry = params.geometry()?;
        let root_diameter = 2.0 * geometry.gear.root_radius;
        if standards::gear_tip_half_angle(&geometry.gear) <= 0.0 {
            return Err(PartError::invalid(format!("{num_teeth} teeth gives a pointed tooth - add teeth")));
        }
        if bore >= root_diameter {
            return Err(PartError::invalid(format!(
                "A {} mm bore breaks through the tooth roots (root diameter is {root_diameter:.2} mm)",
                g(bore)
            )));
        }
        if hub >= root_diameter {
            return Err(PartError::invalid(format!(
                "A {} mm hub would swallow the teeth (root diameter is {root_diameter:.2} mm)",
                g(hub)
            )));
        }
        Ok(params)
    }

    fn lead_angle(&self) -> f64 {
        lead_angle(self.module, self.worm_starts, self.worm_pitch_diameter)
    }

    /// The wheel as a helical gear: transverse module m, helix angle equal to
    /// the worm's lead angle, and the worm's axial pressure angle as its
    /// transverse one.
    fn geometry(&self) -> Result<HelicalGeometry, PartError> {
        let gamma = self.lead_angle();
        let normal_pressure = (self.pressure_angle.to_radians().tan() * gamma.cos()).atan().to_degrees();
        standards::helical_gear_geometry_with(
            self.module * gamma.cos(),
            self.num_teeth,
            gamma.to_degrees(),
            normal_pressure,
            0.0,
            WHEEL_ADDENDUM,
        )
    }

    fn centre_distance(&self) -> f64 {
        (self.worm_pitch_diameter + self.module * self.num_teeth as f64) / 2.0
    }

    pub fn figures(&self) -> Vec<Figure> {
        let pitch_diameter = self.module * self.num_teeth as f64;
        vec![
            Figure { label: "Pitch diameter", value: pitch_diameter, unit: "mm" },
            Figure { label: "Throat diameter", value: pitch_diameter + 2.0 * self.module, unit: "mm" },
            Figure { label: "Outside diameter", value: pitch_diameter + 2.0 * WHEEL_ADDENDUM * self.module, unit: "mm" },
            Figure { label: "Centre distance", value: self.centre_distance(), unit: "mm" },
            Figure { label: "Ratio", value: self.num_teeth as f64 / self.worm_starts as f64, unit: ": 1" },
            Figure { label: "Lead angle", value: self.lead_angle().to_degrees(), unit: "deg" },
        ]
    }

    pub fn build(&self) -> Result<Shape, PartError> {
        let geometry = self.geometry()?;
        let twist = self.face_width * geometry.helix_angle_rad.tan() / geometry.gear.pitch_radius;
        let twist = if self.hand == "left" { -twist } else { twist };
        let mut body = helix_body(&geometry.gear, geometry.transverse_module, 0.0, self.face_width, 0.0, twist)?;

        // The throat: everything within the worm's root radius of the worm's
        // axis, swept round the wheel, comes off the tooth tips.
        let throat = Shape::torus()
            .at(DVec3::new(0.0, 0.0, self.face_width / 2.0))
            .radius_1(self.centre_distance())
            .radius_2(self.worm_pitch_diameter / 2.0 - self.module)
            .build();
        body = geom::subtract(&body, &throat);

        let has_hub = self.hub_diameter > 0.0 && self.hub_length > 0.0;
        let total_length = self.face_width + if has_hub { self.hub_length } else { 0.0 };
        if has_hub {
            body = geom::union(&body, &geom::cylinder_z(self.hub_diameter / 2.0, 0.0, total_length));
        }
        let bore = geom::bore_tool(self.bore_diameter, 0.0, total_length, self.keyway_width, self.keyway_depth)?;
        Ok(geom::subtract(&body, &bore).clean())
    }
}
