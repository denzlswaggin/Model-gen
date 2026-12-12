//! Shafts: a plain shaft with a mounting flange, and a stepped shaft with
//! shoulder reliefs, a DIN 6885 keyway, a DIN 471 retaining ring groove and
//! centre holes.

use glam::{DVec2, DVec3};
use opencascade::primitives::Shape;
use serde::Serialize;

use crate::catalog::Figure;
use crate::error::PartError;
use crate::geom::{self, Section};
use crate::standards::{self, g, EPS};

/// Thickness of the mounting flange on a flanged shaft.
const FLANGE_THICKNESS: f64 = 2.0;

#[derive(Debug, Clone, Serialize)]
pub struct FlangedShaftParams {
    pub flange_radius: f64,
    pub shaft_radius: f64,
    pub shaft_height: f64,
}

impl FlangedShaftParams {
    pub fn derive(flange_radius: f64, shaft_radius: f64, shaft_height: f64) -> Result<Self, PartError> {
        if shaft_radius >= flange_radius {
            return Err(PartError::invalid(format!(
                "Flange radius {} must be larger than the shaft radius {}",
                g(flange_radius),
                g(shaft_radius)
            )));
        }
        Ok(Self { flange_radius, shaft_radius, shaft_height })
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            Figure { label: "Flange diameter", value: 2.0 * self.flange_radius, unit: "mm" },
            Figure { label: "Shaft diameter", value: 2.0 * self.shaft_radius, unit: "mm" },
            Figure { label: "Overall height", value: FLANGE_THICKNESS + self.shaft_height, unit: "mm" },
        ]
    }

    pub fn build(&self) -> Result<Shape, PartError> {
        let flange = geom::cylinder_z(self.flange_radius, 0.0, FLANGE_THICKNESS);
        let shaft = geom::cylinder_z(self.shaft_radius, FLANGE_THICKNESS - EPS, self.shaft_height + EPS);
        Ok(geom::union(&flange, &shaft).clean())
    }
}

pub const MAX_SHAFT_STEPS: usize = 5;

#[derive(Debug, Clone, Serialize)]
pub struct Keyway {
    /// Which step carries it, counted from 1.
    pub step: u32,
    pub length: f64,
    pub width: f64,
    /// t1: how deep the slot goes into the shaft.
    pub depth: f64,
}

#[derive(Debug, Clone, Serialize)]
pub struct RetainingGroove {
    pub step: u32,
    pub groove_diameter: f64,
    pub groove_width: f64,
}

#[derive(Debug, Clone, Serialize)]
pub struct SteppedShaftParams {
    /// (diameter, length) of each step in use, from the bottom end up.
    pub steps: Vec<(f64, f64)>,
    pub fillet_transitions: bool,
    pub transition_size: f64,
    pub end_chamfer: f64,
    pub keyway: Option<Keyway>,
    pub retaining_groove: Option<RetainingGroove>,
    pub centre_holes: bool,
}

impl SteppedShaftParams {
    #[allow(clippy::too_many_arguments)]
    pub fn derive(
        raw_steps: [(f64, f64); MAX_SHAFT_STEPS],
        transition_style: &str,
        transition_size: f64,
        end_chamfer: f64,
        keyway_step: u32,
        keyway_length: f64,
        circlip_step: u32,
        centre_holes: bool,
    ) -> Result<Self, PartError> {
        // Steps come as fixed diameter/length pairs where diameter 0 means
        // unused. Trailing unused steps are dropped; a gap is a typo.
        let mut steps: Vec<(f64, f64)> = Vec::new();
        for (index, &(diameter, length)) in raw_steps.iter().enumerate() {
            let number = index + 1;
            if diameter <= 0.0 {
                continue;
            }
            if steps.len() != index {
                return Err(PartError::invalid(format!(
                    "Step {number} is set but an earlier step is not - fill the steps in from the first, leaving unused ones at 0"
                )));
            }
            if length <= 0.0 {
                return Err(PartError::invalid(format!("Step {number} has a diameter but no length")));
            }
            steps.push((diameter, length));
        }
        if steps.is_empty() {
            return Err(PartError::invalid("Set at least one step diameter and length"));
        }

        let smallest = steps.iter().map(|s| s.0).fold(f64::INFINITY, f64::min);
        if 2.0 * end_chamfer >= smallest {
            return Err(PartError::invalid(format!(
                "An end chamfer of {} mm consumes the {} mm step",
                g(end_chamfer),
                g(smallest)
            )));
        }
        if steps.len() > 1 {
            for (index, &(_, length)) in steps.iter().enumerate() {
                if 2.0 * transition_size >= length {
                    return Err(PartError::invalid(format!(
                        "Step {} is {} mm long, too short for a {} mm transition at each end",
                        index + 1,
                        g(length),
                        g(transition_size)
                    )));
                }
            }
        }
        for (index, &(_, length)) in [steps[0], steps[steps.len() - 1]].iter().enumerate() {
            if end_chamfer >= length {
                return Err(PartError::invalid(format!(
                    "An end chamfer of {} mm is longer than the {} step",
                    g(end_chamfer),
                    if index == 0 { "first" } else { "last" }
                )));
            }
        }

        let keyway = if keyway_step > 0 {
            if keyway_step as usize > steps.len() {
                return Err(PartError::invalid(format!(
                    "Keyway is on step {keyway_step}, but only {} steps are in use",
                    steps.len()
                )));
            }
            let (diameter, length) = steps[keyway_step as usize - 1];
            let key = standards::parallel_key(diameter)?;
            // The slot drill must clear the shoulder relief at both ends.
            let usable = length - 2.0 * transition_size;
            if keyway_length > usable {
                return Err(PartError::invalid(format!(
                    "A {} mm keyway does not fit step {keyway_step}: it is {} mm long, of which {} is clear of the shoulders",
                    g(keyway_length),
                    g(length),
                    g(usable)
                )));
            }
            if keyway_length <= key.width {
                return Err(PartError::invalid(format!(
                    "A keyway on step {keyway_step} must be longer than its {} mm width",
                    g(key.width)
                )));
            }
            // t1, into the SHAFT. The hub gets t2, a different number.
            Some(Keyway { step: keyway_step, length: keyway_length, width: key.width, depth: key.shaft_depth })
        } else {
            None
        };

        let retaining_groove = if circlip_step > 0 {
            if circlip_step as usize > steps.len() {
                return Err(PartError::invalid(format!(
                    "Retaining groove is on step {circlip_step}, but only {} steps are in use",
                    steps.len()
                )));
            }
            let (diameter, length) = steps[circlip_step as usize - 1];
            let (groove_diameter, groove_width) = standards::retaining_ring_groove(diameter)?;
            // The groove sits two widths in from the step's far end and must
            // stay clear of the relief at its near end.
            if length - 2.5 * groove_width <= transition_size {
                return Err(PartError::invalid(format!(
                    "Step {circlip_step} is too short to fit a retaining groove"
                )));
            }
            Some(RetainingGroove { step: circlip_step, groove_diameter, groove_width })
        } else {
            None
        };

        Ok(Self {
            steps,
            fillet_transitions: transition_style == "fillet",
            transition_size,
            end_chamfer,
            keyway,
            retaining_groove,
            centre_holes,
        })
    }

    fn total_length(&self) -> f64 {
        self.steps.iter().map(|s| s.1).sum()
    }

    /// Height at which each step starts.
    fn starts(&self) -> Vec<f64> {
        self.steps
            .iter()
            .scan(0.0, |height, step| {
                let start = *height;
                *height += step.1;
                Some(start)
            })
            .collect()
    }

    pub fn figures(&self) -> Vec<Figure> {
        let largest = self.steps.iter().map(|s| s.0).fold(0.0, f64::max);
        let mut figures = vec![
            Figure { label: "Overall length", value: self.total_length(), unit: "mm" },
            Figure { label: "Largest diameter", value: largest, unit: "mm" },
        ];
        if let Some(keyway) = &self.keyway {
            figures.push(Figure { label: "Keyway width", value: keyway.width, unit: "mm" });
            figures.push(Figure { label: "Keyway depth", value: keyway.depth, unit: "mm" });
        }
        if let Some(groove) = &self.retaining_groove {
            figures.push(Figure { label: "Ring groove diameter", value: groove.groove_diameter, unit: "mm" });
        }
        figures
    }

    /// The turned body: one half-section, revolved.
    fn body(&self) -> Result<Shape, PartError> {
        let radii: Vec<f64> = self.steps.iter().map(|s| s.0 / 2.0).collect();
        let starts = self.starts();
        let total = self.total_length();
        let chamfer = self.end_chamfer;

        let mut section = Section::starting_at(DVec2::ZERO);

        section.line_to(DVec2::new(radii[0] - chamfer, 0.0));
        section.line_to(DVec2::new(radii[0], chamfer));

        for index in 0..radii.len() - 1 {
            let (here, following) = (radii[index], radii[index + 1]);
            let h = starts[index + 1];
            if (here - following).abs() < 1e-9 {
                continue;
            }
            // The relief cannot be larger than the shoulder it sits on.
            let relief = self.transition_size.min((here - following).abs());

            // Each shoulder gets its relief in the inside corner, where the
            // stress concentrates: a fillet, or a chamfer of the same size.
            let (corner_start, corner_end, centre) = if following < here {
                (
                    DVec2::new(following + relief, h),
                    DVec2::new(following, h + relief),
                    DVec2::new(following + relief, h + relief),
                )
            } else {
                (
                    DVec2::new(here, h - relief),
                    DVec2::new(here + relief, h),
                    DVec2::new(here + relief, h - relief),
                )
            };

            if following < here {
                section.line_to(DVec2::new(here, h));
            }
            section.line_to(corner_start);
            if self.fillet_transitions {
                section.arc_to(corner_end, centre, relief);
            } else {
                section.line_to(corner_end);
            }
            if following > here {
                section.line_to(DVec2::new(following, h));
            }
        }

        let last = radii[radii.len() - 1];
        section.line_to(DVec2::new(last, total - chamfer));
        section.line_to(DVec2::new(last - chamfer, total));
        section.line_to(DVec2::new(0.0, total));
        section.line_to(DVec2::ZERO);

        section.revolve("Shaft")
    }

    /// ISO 6411 style centre hole at the bottom end: a 60 degree countersink
    /// leading into a pilot hole. `flip` puts it at the top end instead.
    fn centre_hole(&self, flip: bool) -> Result<Shape, PartError> {
        let smallest = self.steps.iter().map(|s| s.0).fold(f64::INFINITY, f64::min);
        let pilot = (smallest / 10.0).clamp(1.0, 6.3);
        let countersink_radius = 1.06 * pilot;
        let countersink_depth = countersink_radius / (30.0f64).to_radians().tan();
        let pilot_depth = countersink_depth + pilot;
        // Where the 60 degree cone has narrowed to the pilot's radius.
        let cone_end = (countersink_radius - pilot / 2.0) / (30.0f64).to_radians().tan();

        let total = self.total_length();
        let place = |radius: f64, depth: f64| DVec2::new(radius, if flip { total - depth } else { depth });
        let section = [
            place(0.0, -EPS),
            place(countersink_radius, -EPS),
            place(countersink_radius, 0.0),
            place(pilot / 2.0, cone_end),
            place(pilot / 2.0, pilot_depth),
            place(0.0, pilot_depth),
        ];
        Section::polygon(&section).revolve("Centre hole")
    }

    /// Shaft along the Z axis, first step at the bottom.
    pub fn build(&self) -> Result<Shape, PartError> {
        let starts = self.starts();
        let mut body = self.body()?;

        if let Some(keyway) = &self.keyway {
            let index = keyway.step as usize - 1;
            let (diameter, length) = self.steps[index];
            let radius = diameter / 2.0;
            let centre = starts[index] + length / 2.0;
            let half_width = keyway.width / 2.0;
            let travel = keyway.length - keyway.width;

            // A blind slot milled inward from the surface, along the shaft:
            // a slot drill plunged at each end and the run between them.
            let plunge = |z: f64| {
                Shape::cylinder(DVec3::new(radius + EPS, 0.0, z), half_width, DVec3::NEG_X, keyway.depth + EPS)
            };
            let run = geom::block(
                DVec3::new(radius - keyway.depth, -half_width, centre - travel / 2.0),
                DVec3::new(radius + EPS, half_width, centre + travel / 2.0),
            );
            let slot = geom::union(&geom::union(&plunge(centre - travel / 2.0), &plunge(centre + travel / 2.0)), &run);
            body = geom::subtract(&body, &slot);
        }

        if let Some(groove) = &self.retaining_groove {
            let index = groove.step as usize - 1;
            let (diameter, length) = self.steps[index];
            let width = groove.groove_width;
            let bottom = starts[index] + length - 2.5 * width;
            let ring = geom::subtract(
                &geom::cylinder_z(diameter / 2.0 + EPS, bottom, width),
                &geom::cylinder_z(groove.groove_diameter / 2.0, bottom - EPS, width + 2.0 * EPS),
            );
            body = geom::subtract(&body, &ring);
        }

        if self.centre_holes {
            body = geom::subtract(&body, &self.centre_hole(false)?);
            body = geom::subtract(&body, &self.centre_hole(true)?);
        }

        Ok(body.clean())
    }
}

/// Shaft with a straight-sided spline to ISO 14 at one end and a plain shank
/// at the other.
#[derive(Debug, Clone, Serialize)]
pub struct SplinedShaftParams {
    /// N x d x D: number of splines, minor and major diameter.
    pub spline: String,
    pub spline_length: f64,
    pub shank_diameter: f64,
    pub shank_length: f64,
}

impl SplinedShaftParams {
    pub fn derive(spline: String, spline_length: f64, shank_diameter: f64, shank_length: f64) -> Result<Self, PartError> {
        standards::spline(&spline)?;
        if (shank_diameter > 0.0) != (shank_length > 0.0) {
            return Err(PartError::invalid(
                "Give the shank both a diameter and a length, or set both to 0 for no shank",
            ));
        }
        Ok(Self { spline, spline_length, shank_diameter, shank_length })
    }

    pub fn figures(&self) -> Vec<Figure> {
        let Ok(spline) = standards::spline(&self.spline) else { return Vec::new() };
        vec![
            Figure { label: "Splines", value: spline.count as f64, unit: "" },
            Figure { label: "Minor diameter", value: spline.minor_diameter, unit: "mm" },
            Figure { label: "Major diameter", value: spline.major_diameter, unit: "mm" },
            Figure { label: "Spline width", value: spline.width, unit: "mm" },
            Figure { label: "Overall length", value: self.shank_length + self.spline_length, unit: "mm" },
        ]
    }

    /// Shank at the bottom of the Z axis, spline above it.
    pub fn build(&self) -> Result<Shape, PartError> {
        let spline = standards::spline(&self.spline)?;
        let (minor, major) = (spline.minor_diameter / 2.0, spline.major_diameter / 2.0);
        let half_width = spline.width / 2.0;
        // Each spline has parallel flanks, so it subtends a larger angle on
        // the minor circle than on the major one.
        let (inner_half, outer_half) = ((half_width / minor).asin(), (half_width / major).asin());
        let pitch = std::f64::consts::TAU / spline.count as f64;

        let mut outline = geom::Outline::placed(0.0, self.shank_length);
        for index in 0..spline.count {
            let centre = index as f64 * pitch;
            let foot_in = geom::polar(minor, centre - inner_half);
            let top_in = geom::polar(major, centre - outer_half);
            let top_out = geom::polar(major, centre + outer_half);
            let foot_out = geom::polar(minor, centre + inner_half);
            outline.line(foot_in, top_in);
            outline.arc(top_in, geom::polar(major, centre), top_out);
            outline.line(top_out, foot_out);
            outline.arc(foot_out, geom::polar(minor, centre + pitch / 2.0), geom::polar(minor, centre + pitch - inner_half));
        }
        let mut body = Shape::from(outline.into_face("Spline")?.extrude(DVec3::new(0.0, 0.0, self.spline_length)));

        if self.shank_length > 0.0 {
            // A shank no larger than the minor diameter can run on into the
            // spline for a clean union; a larger one would fill the grooves.
            let overlap = if self.shank_diameter <= spline.minor_diameter { EPS.min(self.spline_length / 2.0) } else { 0.0 };
            body = geom::union(&body, &geom::cylinder_z(self.shank_diameter / 2.0, 0.0, self.shank_length + overlap));
        }
        Ok(body.clean())
    }
}
