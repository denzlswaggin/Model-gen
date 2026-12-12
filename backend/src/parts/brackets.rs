//! Plates, brackets, a project box with its lid, and the small hardware
//! that goes on enclosures: handle, hinge, tube plug and foot.
//!
//! These are plain machined or printed shapes: sharp edges, no bend radii.
//! Holes are clearance holes unless a thread size is asked for, in which
//! case they are drilled at the tap drill size.

use glam::{DVec2, DVec3};
use opencascade::primitives::{Edge, Face, Shape, Wire};
use serde::Serialize;

use crate::catalog::Figure;
use crate::error::PartError;
use crate::geom::{self, Outline, Section};
use crate::standards::{self, g, EPS};

fn mm(label: &'static str, value: f64) -> Figure {
    Figure { label, value, unit: "mm" }
}

fn refuse<T>(message: String) -> Result<T, PartError> {
    Err(PartError::invalid(message))
}

/// A closed profile drawn in the XZ plane, to be extruded along Y. Each
/// step is the point it runs to and, for an arc, a point on the way.
struct Profile {
    start: DVec2,
    steps: Vec<(DVec2, Option<DVec2>)>,
}

impl Profile {
    fn starting_at(point: DVec2) -> Self {
        Self { start: point, steps: Vec::new() }
    }

    fn polygon(points: &[DVec2]) -> Self {
        let mut profile = Self::starting_at(points[0]);
        for point in &points[1..] {
            profile.line_to(*point);
        }
        profile
    }

    fn at(&self) -> DVec2 {
        self.steps.last().map_or(self.start, |step| step.0)
    }

    fn line_to(&mut self, to: DVec2) {
        if self.at().distance(to) > 1e-9 {
            self.steps.push((to, None));
        }
    }

    fn arc_to(&mut self, to: DVec2, centre: DVec2) {
        let from = self.at();
        self.steps.push((to, Some(geom::arc_middle(from, to, centre, from.distance(centre)))));
    }

    /// Close the profile and extrude it from `y0`, `width` along +Y.
    fn extrude(mut self, y0: f64, width: f64) -> Shape {
        self.line_to(self.start);
        let lift = |point: DVec2| DVec3::new(point.x, y0, point.y);
        let mut from = self.start;
        let edges: Vec<Edge> = self
            .steps
            .iter()
            .map(|(to, middle)| {
                let edge = match middle {
                    Some(middle) => Edge::arc(lift(from), lift(*middle), lift(*to)),
                    None => Edge::segment(lift(from), lift(*to)),
                };
                from = *to;
                edge
            })
            .collect();
        let face = Face::from_wire(&Wire::from_edges(edges.iter()));
        Shape::from(face.extrude(DVec3::new(0.0, width, 0.0)))
    }
}

/// Through hole along Z at (`x`, `y`), from `z0` up `depth`.
fn hole_z(x: f64, y: f64, diameter: f64, z0: f64, depth: f64) -> Shape {
    Shape::cylinder(DVec3::new(x, y, z0 - EPS), diameter / 2.0, DVec3::Z, depth + 2.0 * EPS)
}

/// Through hole along X at (`y`, `z`), from `x0` on for `depth`.
fn hole_x(y: f64, z: f64, diameter: f64, x0: f64, depth: f64) -> Shape {
    Shape::cylinder(DVec3::new(x0 - EPS, y, z), diameter / 2.0, DVec3::X, depth + 2.0 * EPS)
}

/// Through hole along Y at (`x`, `z`), from `y0` on for `depth`.
fn hole_y(x: f64, z: f64, diameter: f64, y0: f64, depth: f64) -> Shape {
    Shape::cylinder(DVec3::new(x, y0 - EPS, z), diameter / 2.0, DVec3::Y, depth + 2.0 * EPS)
}

fn cut_all(body: Shape, tools: impl IntoIterator<Item = Shape>) -> Shape {
    tools.into_iter().fold(body, |body, tool| geom::subtract(&body, &tool))
}

/// A hole must leave this much metal to the nearest edge or hole.
const LAND: f64 = 1.0;

// --- Flat plates -----------------------------------------------------------

/// Rectangular plate with rounded corners and a grid of holes.
#[derive(Debug, Clone, Serialize)]
pub struct MountingPlateParams {
    pub length: f64,
    pub width: f64,
    pub thickness: f64,
    pub corner_radius: f64,
    pub hole_diameter: f64,
    pub holes_along_length: u32,
    pub holes_along_width: u32,
    pub edge_distance: f64,
}

impl MountingPlateParams {
    #[allow(clippy::too_many_arguments)]
    pub fn derive(
        length: f64,
        width: f64,
        thickness: f64,
        corner_radius: f64,
        hole_diameter: f64,
        holes_along_length: u32,
        holes_along_width: u32,
        edge_distance: f64,
    ) -> Result<Self, PartError> {
        if 2.0 * corner_radius > length.min(width) {
            return refuse(format!(
                "A {} mm corner radius does not fit a plate {} mm across - use at most {}",
                g(corner_radius),
                g(length.min(width)),
                g(length.min(width) / 2.0)
            ));
        }
        if edge_distance < hole_diameter / 2.0 + LAND {
            return refuse(format!(
                "Holes {} mm across break out of the edge at {} mm from it - move them in to at least {} mm",
                g(hole_diameter),
                g(edge_distance),
                g(hole_diameter / 2.0 + LAND)
            ));
        }
        let plate = Self {
            length,
            width,
            thickness,
            corner_radius,
            hole_diameter,
            holes_along_length,
            holes_along_width,
            edge_distance,
        };
        for (side, count, what) in [(length, holes_along_length, "length"), (width, holes_along_width, "width")] {
            let room = side - 2.0 * edge_distance;
            if room < 0.0 || (count > 1 && room / ((count - 1) as f64) < hole_diameter + LAND) {
                return refuse(format!(
                    "{count} holes of {} mm do not fit along the {} mm {what} with {} mm to the edge",
                    g(hole_diameter),
                    g(side),
                    g(edge_distance)
                ));
            }
        }
        Ok(plate)
    }

    fn positions(side: f64, count: u32, edge: f64) -> Vec<f64> {
        if count == 1 {
            return vec![side / 2.0];
        }
        (0..count).map(|i| edge + (side - 2.0 * edge) * i as f64 / (count - 1) as f64).collect()
    }

    fn pitch(side: f64, count: u32, edge: f64) -> f64 {
        if count > 1 { (side - 2.0 * edge) / (count - 1) as f64 } else { 0.0 }
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            Figure { label: "Holes", value: (self.holes_along_length * self.holes_along_width) as f64, unit: "" },
            mm("Hole pitch along length", Self::pitch(self.length, self.holes_along_length, self.edge_distance)),
            mm("Hole pitch along width", Self::pitch(self.width, self.holes_along_width, self.edge_distance)),
        ]
    }

    /// Lying on the XY plane with one corner at the origin.
    pub fn build(&self) -> Result<Shape, PartError> {
        let (l, w, r, t) = (self.length, self.width, self.corner_radius, self.thickness);
        let plate = if r < 1e-6 {
            geom::block(DVec3::ZERO, DVec3::new(l, w, t))
        } else {
            let corners = [
                (DVec2::new(r, 0.0), DVec2::new(l - r, 0.0), DVec2::new(l, r), DVec2::new(l - r, r)),
                (DVec2::new(l, r), DVec2::new(l, w - r), DVec2::new(l - r, w), DVec2::new(l - r, w - r)),
                (DVec2::new(l - r, w), DVec2::new(r, w), DVec2::new(0.0, w - r), DVec2::new(r, w - r)),
                (DVec2::new(0.0, w - r), DVec2::new(0.0, r), DVec2::new(r, 0.0), DVec2::new(r, r)),
            ];
            let mut outline = Outline::default();
            for (from, to, round_to, centre) in corners {
                outline.line(from, to);
                outline.arc_about(to, round_to, centre, r);
            }
            Shape::from(outline.into_face("Plate")?.extrude(DVec3::new(0.0, 0.0, t)))
        };

        let ys = Self::positions(w, self.holes_along_width, self.edge_distance);
        let holes = Self::positions(l, self.holes_along_length, self.edge_distance)
            .into_iter()
            .flat_map(|x| ys.iter().map(move |y| (x, *y)).collect::<Vec<_>>())
            .map(|(x, y)| hole_z(x, y, self.hole_diameter, 0.0, t));
        Ok(cut_all(plate, holes).clean())
    }
}

/// Flat corner plate: an L cut from sheet, to tie two members at a right angle.
#[derive(Debug, Clone, Serialize)]
pub struct CornerPlateParams {
    pub leg_length: f64,
    pub leg_width: f64,
    pub thickness: f64,
    pub hole_diameter: f64,
    pub holes_per_leg: u32,
}

impl CornerPlateParams {
    pub fn derive(leg_length: f64, leg_width: f64, thickness: f64, hole_diameter: f64, holes_per_leg: u32) -> Result<Self, PartError> {
        if hole_diameter + 2.0 * LAND > leg_width {
            return refuse(format!(
                "A {} mm hole leaves no edge on a leg {} mm wide",
                g(hole_diameter),
                g(leg_width)
            ));
        }
        if (leg_length - leg_width) / holes_per_leg as f64 <= hole_diameter + LAND {
            return refuse(format!(
                "{holes_per_leg} holes of {} mm do not fit on the {} mm of leg past the corner",
                g(hole_diameter),
                g(leg_length - leg_width)
            ));
        }
        Ok(Self { leg_length, leg_width, thickness, hole_diameter, holes_per_leg })
    }

    fn pitch(&self) -> f64 {
        (self.leg_length - self.leg_width) / self.holes_per_leg as f64
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            Figure { label: "Holes", value: (2 * self.holes_per_leg + 1) as f64, unit: "" },
            mm("Hole pitch", self.pitch()),
        ]
    }

    /// Corner at the origin, one leg along X and one along Y.
    pub fn build(&self) -> Result<Shape, PartError> {
        let (l, w) = (self.leg_length, self.leg_width);
        let plate = geom::prism(
            &[
                DVec2::ZERO,
                DVec2::new(l, 0.0),
                DVec2::new(l, w),
                DVec2::new(w, w),
                DVec2::new(w, l),
                DVec2::new(0.0, l),
            ],
            0.0,
            self.thickness,
        )?;
        let along: Vec<f64> = (0..self.holes_per_leg).map(|i| w + self.pitch() * (i as f64 + 0.5)).collect();
        let centres = std::iter::once((w / 2.0, w / 2.0))
            .chain(along.iter().map(|a| (*a, w / 2.0)))
            .chain(along.iter().map(|a| (w / 2.0, *a)));
        let holes = centres.map(|(x, y)| hole_z(x, y, self.hole_diameter, 0.0, self.thickness));
        Ok(cut_all(plate, holes).clean())
    }
}

/// Flat T plate: a bar with a stem from its middle.
#[derive(Debug, Clone, Serialize)]
pub struct TPlateParams {
    pub bar_length: f64,
    pub stem_length: f64,
    pub width: f64,
    pub thickness: f64,
    pub hole_diameter: f64,
}

impl TPlateParams {
    pub fn derive(bar_length: f64, stem_length: f64, width: f64, thickness: f64, hole_diameter: f64) -> Result<Self, PartError> {
        if hole_diameter + 2.0 * LAND > width {
            return refuse(format!("A {} mm hole leaves no edge on a strip {} mm wide", g(hole_diameter), g(width)));
        }
        if bar_length < 3.0 * width {
            return refuse(format!(
                "A {} mm bar is too short to carry a {} mm stem and a hole each side - make it at least {} mm",
                g(bar_length),
                g(width),
                g(3.0 * width)
            ));
        }
        if stem_length / 2.0 <= hole_diameter + LAND {
            return refuse(format!(
                "Two {} mm holes do not fit on a stem {} mm long",
                g(hole_diameter),
                g(stem_length)
            ));
        }
        Ok(Self { bar_length, stem_length, width, thickness, hole_diameter })
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            mm("Overall height", self.width + self.stem_length),
            mm("Hole pitch on the bar", (self.bar_length - self.width) / 2.0),
            mm("Hole pitch on the stem", self.stem_length / 2.0),
        ]
    }

    /// Bar along X above the X axis, stem hanging down along -Y.
    pub fn build(&self) -> Result<Shape, PartError> {
        let (half, w, s) = (self.bar_length / 2.0, self.width, self.stem_length);
        let plate = geom::prism(
            &[
                DVec2::new(-half, 0.0),
                DVec2::new(-w / 2.0, 0.0),
                DVec2::new(-w / 2.0, -s),
                DVec2::new(w / 2.0, -s),
                DVec2::new(w / 2.0, 0.0),
                DVec2::new(half, 0.0),
                DVec2::new(half, w),
                DVec2::new(-half, w),
            ],
            0.0,
            self.thickness,
        )?;
        let end = half - w / 2.0;
        let centres = [(-end, w / 2.0), (0.0, w / 2.0), (end, w / 2.0), (0.0, -s / 4.0), (0.0, -3.0 * s / 4.0)];
        let holes = centres.map(|(x, y)| hole_z(x, y, self.hole_diameter, 0.0, self.thickness));
        Ok(cut_all(plate, holes).clean())
    }
}

// --- Bent brackets ---------------------------------------------------------

/// U-bracket (clevis): a base with two upright legs and a cross hole through both.
#[derive(Debug, Clone, Serialize)]
pub struct UBracketParams {
    pub inside_width: f64,
    pub leg_height: f64,
    pub depth: f64,
    pub thickness: f64,
    pub hole_diameter: f64,
}

impl UBracketParams {
    pub fn derive(inside_width: f64, leg_height: f64, depth: f64, thickness: f64, hole_diameter: f64) -> Result<Self, PartError> {
        if thickness >= leg_height {
            return refuse(format!("A {} mm base is as thick as the legs are tall", g(thickness)));
        }
        let room = (leg_height - thickness).min(depth).min(inside_width);
        if hole_diameter + 2.0 * LAND > room {
            return refuse(format!(
                "A {} mm hole does not fit the legs or the base - the smallest of them leaves room for {} mm",
                g(hole_diameter),
                g((room - 2.0 * LAND).max(0.0))
            ));
        }
        Ok(Self { inside_width, leg_height, depth, thickness, hole_diameter })
    }

    fn hole_height(&self) -> f64 {
        (self.leg_height + self.thickness) / 2.0
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            mm("Overall width", self.inside_width + 2.0 * self.thickness),
            mm("Cross hole height", self.hole_height()),
        ]
    }

    /// Base on the XY plane, legs at either end of X, `depth` along Y.
    pub fn build(&self) -> Result<Shape, PartError> {
        let (t, d) = (self.thickness, self.depth);
        let outer = self.inside_width + 2.0 * t;
        let solid = geom::block(DVec3::ZERO, DVec3::new(outer, d, self.leg_height));
        let channel = geom::block(DVec3::new(t, -EPS, t), DVec3::new(outer - t, d + EPS, self.leg_height + EPS));
        let holes = [
            hole_x(d / 2.0, self.hole_height(), self.hole_diameter, 0.0, outer),
            hole_z(outer / 2.0, d / 2.0, self.hole_diameter, 0.0, t),
        ];
        Ok(cut_all(geom::subtract(&solid, &channel), holes).clean())
    }
}

/// Z-bracket: two flanges on opposite sides of a web, stepping up by `height`.
#[derive(Debug, Clone, Serialize)]
pub struct ZBracketParams {
    pub flange_length: f64,
    pub height: f64,
    pub width: f64,
    pub thickness: f64,
    pub hole_diameter: f64,
}

impl ZBracketParams {
    pub fn derive(flange_length: f64, height: f64, width: f64, thickness: f64, hole_diameter: f64) -> Result<Self, PartError> {
        if height <= 2.0 * thickness {
            return refuse(format!(
                "A {} mm step is no taller than the two {} mm flanges - make it more than {} mm",
                g(height),
                g(thickness),
                g(2.0 * thickness)
            ));
        }
        if hole_diameter + 2.0 * LAND > (flange_length - thickness).min(width) {
            return refuse(format!(
                "A {} mm hole does not fit a flange {} mm long and {} mm wide",
                g(hole_diameter),
                g(flange_length - thickness),
                g(width)
            ));
        }
        Ok(Self { flange_length, height, width, thickness, hole_diameter })
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            mm("Overall length", 2.0 * self.flange_length - self.thickness),
            mm("Hole to hole", self.flange_length),
            mm("Offset between faces", self.height - self.thickness),
        ]
    }

    /// Lower flange on the XY plane from the origin, upper flange carrying on along X.
    pub fn build(&self) -> Result<Shape, PartError> {
        let (f, h, t) = (self.flange_length, self.height, self.thickness);
        let body = Profile::polygon(&[
            DVec2::ZERO,
            DVec2::new(f, 0.0),
            DVec2::new(f, h - t),
            DVec2::new(2.0 * f - t, h - t),
            DVec2::new(2.0 * f - t, h),
            DVec2::new(f - t, h),
            DVec2::new(f - t, t),
            DVec2::new(0.0, t),
        ])
        .extrude(0.0, self.width);
        let holes = [
            hole_z((f - t) / 2.0, self.width / 2.0, self.hole_diameter, 0.0, t),
            hole_z(f + (f - t) / 2.0, self.width / 2.0, self.hole_diameter, h - t, t),
        ];
        Ok(cut_all(body, holes).clean())
    }
}

/// Angle bracket with a triangular rib between the legs and two holes in each.
#[derive(Debug, Clone, Serialize)]
pub struct GussetBracketParams {
    pub leg_length: f64,
    pub width: f64,
    pub thickness: f64,
    pub rib_thickness: f64,
    pub hole_diameter: f64,
}

impl GussetBracketParams {
    pub fn derive(leg_length: f64, width: f64, thickness: f64, rib_thickness: f64, hole_diameter: f64) -> Result<Self, PartError> {
        if thickness >= leg_length {
            return refuse(format!("A {} mm thickness leaves no leg on a {} mm bracket", g(thickness), g(leg_length)));
        }
        if (width - rib_thickness) / 4.0 < hole_diameter / 2.0 + LAND {
            return refuse(format!(
                "A {} mm rib and a {} mm hole each side of it do not fit in a width of {} mm",
                g(rib_thickness),
                g(hole_diameter),
                g(width)
            ));
        }
        if hole_diameter + 2.0 * LAND > leg_length - thickness {
            return refuse(format!(
                "A {} mm hole does not fit on the {} mm of leg inside the corner",
                g(hole_diameter),
                g(leg_length - thickness)
            ));
        }
        Ok(Self { leg_length, width, thickness, rib_thickness, hole_diameter })
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            mm("Inside leg", self.leg_length - self.thickness),
            mm("Hole from the corner", (self.leg_length + self.thickness) / 2.0),
            mm("Hole spacing across", self.width / 2.0),
        ]
    }

    /// Base along X, upright along Z at X = 0, `width` along Y, rib in the middle.
    pub fn build(&self) -> Result<Shape, PartError> {
        let (l, t, w) = (self.leg_length, self.thickness, self.width);
        let angle = Profile::polygon(&[
            DVec2::ZERO,
            DVec2::new(l, 0.0),
            DVec2::new(l, t),
            DVec2::new(t, t),
            DVec2::new(t, l),
            DVec2::new(0.0, l),
        ])
        .extrude(0.0, w);
        // The rib is drawn reaching half way into both legs so the three fuse
        // through a volume rather than along a face.
        let rib = Profile::polygon(&[
            DVec2::new(t / 2.0, t / 2.0),
            DVec2::new(l, t / 2.0),
            DVec2::new(l, t),
            DVec2::new(t, l),
            DVec2::new(t / 2.0, l),
        ])
        .extrude((w - self.rib_thickness) / 2.0, self.rib_thickness);

        let along = (l + t) / 2.0;
        let holes = [w / 4.0, 3.0 * w / 4.0].into_iter().flat_map(|y| {
            [hole_z(along, y, self.hole_diameter, 0.0, t), hole_x(y, along, self.hole_diameter, 0.0, t)]
        });
        Ok(cut_all(geom::union(&angle, &rib), holes).clean())
    }
}

// --- Motor mounts ----------------------------------------------------------

/// The face of a NEMA stepper motor: frame size, bolt square, pilot and screw holes.
#[derive(Debug, Clone, Copy, Serialize)]
pub struct MotorFace {
    pub frame: f64,
    pub bolt_spacing: f64,
    pub pilot_hole: f64,
    pub screw_hole: f64,
}

impl MotorFace {
    fn of(frame: &str) -> Result<Self, PartError> {
        let [frame, bolt_spacing, pilot_hole, screw_hole] = standards::nema_frame(frame)?;
        Ok(Self { frame, bolt_spacing, pilot_hole, screw_hole })
    }

    fn figures(&self) -> Vec<Figure> {
        vec![
            mm("Motor frame", self.frame),
            mm("Bolt square", self.bolt_spacing),
            mm("Pilot hole", self.pilot_hole),
            mm("Screw holes", self.screw_hole),
        ]
    }
}

/// Flat plate drilled for a NEMA stepper motor.
#[derive(Debug, Clone, Serialize)]
pub struct MotorPlateParams {
    pub frame_size: String,
    pub thickness: f64,
    pub margin: f64,
    pub face: MotorFace,
    pub side: f64,
}

impl MotorPlateParams {
    pub fn derive(frame_size: String, thickness: f64, margin: f64) -> Result<Self, PartError> {
        let face = MotorFace::of(&frame_size)?;
        Ok(Self { frame_size, thickness, margin, face, side: face.frame + 2.0 * margin })
    }

    pub fn figures(&self) -> Vec<Figure> {
        let mut figures = vec![mm("Plate side", self.side)];
        figures.extend(self.face.figures().into_iter().skip(1));
        figures
    }

    /// Square plate centred on the Z axis, lying on the XY plane.
    pub fn build(&self) -> Result<Shape, PartError> {
        let (half, t, s) = (self.side / 2.0, self.thickness, self.face.bolt_spacing / 2.0);
        let plate = geom::block(DVec3::new(-half, -half, 0.0), DVec3::new(half, half, t));
        let holes = [(s, s), (-s, s), (-s, -s), (s, -s)]
            .into_iter()
            .map(|(x, y)| hole_z(x, y, self.face.screw_hole, 0.0, t))
            .chain(std::iter::once(hole_z(0.0, 0.0, self.face.pilot_hole, 0.0, t)));
        Ok(cut_all(plate, holes).clean())
    }
}

/// Angle bracket for a NEMA stepper motor: the motor bolts to the upright,
/// the base is slotted so the motor can be slid to tension a belt.
#[derive(Debug, Clone, Serialize)]
pub struct MotorBracketParams {
    pub frame_size: String,
    pub thickness: f64,
    pub base_depth: f64,
    pub slot_width: f64,
    pub face: MotorFace,
    pub height: f64,
    pub slot_length: f64,
}

/// Clearance between the motor's frame and the base it stands over.
const MOTOR_CLEARANCE: f64 = 1.0;

impl MotorBracketParams {
    pub fn derive(frame_size: String, thickness: f64, base_depth: f64, slot_width: f64) -> Result<Self, PartError> {
        let face = MotorFace::of(&frame_size)?;
        let slot_length = (base_depth - thickness) / 2.0;
        if slot_length < slot_width {
            return refuse(format!(
                "A {} mm base has no room for {} mm slots - make it at least {} mm deep",
                g(base_depth),
                g(slot_width),
                g(thickness + 2.0 * slot_width)
            ));
        }
        if slot_width + 2.0 * LAND > face.frame / 2.0 {
            return refuse(format!("Two {} mm slots do not fit across a {frame_size} bracket", g(slot_width)));
        }
        let height = thickness + face.frame + 2.0 * MOTOR_CLEARANCE;
        Ok(Self { frame_size, thickness, base_depth, slot_width, face, height, slot_length })
    }

    fn shaft_height(&self) -> f64 {
        self.thickness + MOTOR_CLEARANCE + self.face.frame / 2.0
    }

    pub fn figures(&self) -> Vec<Figure> {
        let mut figures = vec![
            mm("Overall height", self.height),
            mm("Shaft height", self.shaft_height()),
            mm("Slot length", self.slot_length),
        ];
        figures.extend(self.face.figures().into_iter().skip(1));
        figures
    }

    /// Upright in the YZ plane at X = 0, base running out along X.
    pub fn build(&self) -> Result<Shape, PartError> {
        let (t, w, h) = (self.thickness, self.face.frame, self.height);
        let body = Profile::polygon(&[
            DVec2::ZERO,
            DVec2::new(self.base_depth, 0.0),
            DVec2::new(self.base_depth, t),
            DVec2::new(t, t),
            DVec2::new(t, h),
            DVec2::new(0.0, h),
        ])
        .extrude(0.0, w);

        let (zc, s) = (self.shaft_height(), self.face.bolt_spacing / 2.0);
        let slot_x = t + (self.base_depth - t) / 2.0;
        let holes = [(s, s), (-s, s), (-s, -s), (s, -s)]
            .into_iter()
            .map(|(y, z)| hole_x(w / 2.0 + y, zc + z, self.face.screw_hole, 0.0, t))
            .chain(std::iter::once(hole_x(w / 2.0, zc, self.face.pilot_hole, 0.0, t)))
            .chain([w / 4.0, 3.0 * w / 4.0].into_iter().map(|y| {
                geom::obround_tool_z(slot_x, y, self.slot_length, self.slot_width, -EPS, t + 2.0 * EPS)
            }));
        Ok(cut_all(body, holes).clean())
    }
}

// --- Shaft and pipe holders ------------------------------------------------

/// Upright shaft support: a split block that clamps a fixed shaft, on a
/// base with two mounting holes.
#[derive(Debug, Clone, Serialize)]
pub struct ShaftSupportParams {
    pub shaft_diameter: f64,
    pub centre_height: f64,
    pub width: f64,
    pub thickness: f64,
    pub base_height: f64,
    pub bolt_hole_diameter: f64,
    pub block_width: f64,
    pub total_height: f64,
    pub slit_width: f64,
}

impl ShaftSupportParams {
    pub fn derive(
        shaft_diameter: f64,
        centre_height: f64,
        width: f64,
        thickness: f64,
        base_height: f64,
        bolt_hole_diameter: f64,
    ) -> Result<Self, PartError> {
        let block_width = 2.0 * shaft_diameter;
        let ear = bolt_hole_diameter + 4.0;
        if width < block_width + 2.0 * ear {
            return refuse(format!(
                "A {} mm base has no room for {} mm bolt holes beside a {} mm shaft - make it at least {} mm wide",
                g(width),
                g(bolt_hole_diameter),
                g(shaft_diameter),
                g(block_width + 2.0 * ear)
            ));
        }
        if centre_height - shaft_diameter / 2.0 < base_height + 2.0 {
            return refuse(format!(
                "The shaft would cut into the base - raise its centre to at least {} mm",
                g(base_height + 2.0 + shaft_diameter / 2.0)
            ));
        }
        if thickness < ear {
            return refuse(format!(
                "A {} mm thick support cannot take {} mm bolts - make it at least {} mm",
                g(thickness),
                g(bolt_hole_diameter),
                g(ear)
            ));
        }
        Ok(Self {
            shaft_diameter,
            centre_height,
            width,
            thickness,
            base_height,
            bolt_hole_diameter,
            block_width,
            total_height: centre_height + shaft_diameter / 2.0 + ear,
            slit_width: 1.5f64.min(shaft_diameter / 4.0),
        })
    }

    fn bolt_spacing(&self) -> f64 {
        (self.width + self.block_width) / 2.0
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            mm("Overall height", self.total_height),
            mm("Mounting hole spacing", self.bolt_spacing()),
            mm("Clamp slit", self.slit_width),
        ]
    }

    /// Standing on the XY plane, shaft along Y through X = 0.
    pub fn build(&self) -> Result<Shape, PartError> {
        let (half, block, t) = (self.width / 2.0, self.block_width / 2.0, self.thickness);
        let (base, top, ch) = (self.base_height, self.total_height, self.centre_height);
        let body = Profile::polygon(&[
            DVec2::new(-half, 0.0),
            DVec2::new(half, 0.0),
            DVec2::new(half, base),
            DVec2::new(block, base),
            DVec2::new(block, top),
            DVec2::new(-block, top),
            DVec2::new(-block, base),
            DVec2::new(-half, base),
        ])
        .extrude(0.0, t);

        let slit = self.slit_width / 2.0;
        let clamp_height = (ch + self.shaft_diameter / 2.0 + top) / 2.0;
        let tools = [
            hole_y(0.0, ch, self.shaft_diameter, 0.0, t),
            geom::block(DVec3::new(-slit, -EPS, ch), DVec3::new(slit, t + EPS, top + EPS)),
            hole_x(t / 2.0, clamp_height, self.bolt_hole_diameter, -block, 2.0 * block),
            hole_z(-self.bolt_spacing() / 2.0, t / 2.0, self.bolt_hole_diameter, 0.0, base),
            hole_z(self.bolt_spacing() / 2.0, t / 2.0, self.bolt_hole_diameter, 0.0, base),
        ];
        Ok(cut_all(body, tools).clean())
    }
}

/// Saddle clamp: a half-round strap over a pipe with a bolted ear each side.
#[derive(Debug, Clone, Serialize)]
pub struct PipeClampParams {
    pub pipe_diameter: f64,
    pub thickness: f64,
    pub width: f64,
    pub ear_length: f64,
    pub hole_diameter: f64,
}

impl PipeClampParams {
    pub fn derive(pipe_diameter: f64, thickness: f64, width: f64, ear_length: f64, hole_diameter: f64) -> Result<Self, PartError> {
        if hole_diameter + 2.0 * LAND > ear_length.min(width) {
            return refuse(format!(
                "A {} mm hole does not fit an ear {} mm long and {} mm wide",
                g(hole_diameter),
                g(ear_length),
                g(width)
            ));
        }
        if thickness >= pipe_diameter / 2.0 {
            return refuse(format!(
                "A {} mm strap is too heavy for a {} mm pipe - keep it under {} mm",
                g(thickness),
                g(pipe_diameter),
                g(pipe_diameter / 2.0)
            ));
        }
        Ok(Self { pipe_diameter, thickness, width, ear_length, hole_diameter })
    }

    fn outer_radius(&self) -> f64 {
        self.pipe_diameter / 2.0 + self.thickness
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            mm("Overall length", 2.0 * (self.outer_radius() + self.ear_length)),
            mm("Hole spacing", 2.0 * self.outer_radius() + self.ear_length),
            mm("Height", self.outer_radius()),
        ]
    }

    /// Ears on the XY plane, pipe along Y with its axis on that plane.
    pub fn build(&self) -> Result<Shape, PartError> {
        let (outer, reach, w, t) = (self.outer_radius(), self.outer_radius() + self.ear_length, self.width, self.thickness);
        let strap = Shape::cylinder(DVec3::ZERO, outer, DVec3::Y, w);
        let ears = geom::block(DVec3::new(-reach, 0.0, 0.0), DVec3::new(reach, w, t));
        let hole_at = outer + self.ear_length / 2.0;
        let tools = [
            hole_y(0.0, 0.0, self.pipe_diameter, 0.0, w),
            geom::block(DVec3::new(-reach - 1.0, -1.0, -outer - 1.0), DVec3::new(reach + 1.0, w + 1.0, 0.0)),
            hole_z(-hole_at, w / 2.0, self.hole_diameter, 0.0, t),
            hole_z(hole_at, w / 2.0, self.hole_diameter, 0.0, t),
        ];
        Ok(cut_all(geom::union(&strap, &ears), tools).clean())
    }
}

// --- Project box and lid ---------------------------------------------------

/// Side of the square screw boss in each corner of a project box.
fn boss_side(thread_diameter: f64) -> f64 {
    2.0 * thread_diameter + 2.0
}

fn check_box_corners(length: f64, width: f64, wall: f64, boss: f64, size: &str) -> Result<(), PartError> {
    let needed = 2.0 * (wall + boss) + 2.0;
    if length.min(width) < needed {
        return refuse(format!(
            "A box {} mm across has no room for {} mm walls and an {size} screw boss in each corner - make it at least {} mm",
            g(length.min(width)),
            g(wall),
            g(needed)
        ));
    }
    Ok(())
}

/// The four screw positions, shared by the box and the lid that fits it.
fn box_screws(length: f64, width: f64, wall: f64, boss: f64) -> [(f64, f64); 4] {
    let inset = wall + boss / 2.0;
    [(inset, inset), (length - inset, inset), (length - inset, width - inset), (inset, width - inset)]
}

/// Open-topped box with a tapped screw boss in each corner for a lid.
#[derive(Debug, Clone, Serialize)]
pub struct ProjectBoxParams {
    pub length: f64,
    pub width: f64,
    pub height: f64,
    pub wall_thickness: f64,
    pub screw_size: String,
    pub boss_side: f64,
    pub hole_diameter: f64,
    pub hole_depth: f64,
}

impl ProjectBoxParams {
    pub fn derive(length: f64, width: f64, height: f64, wall_thickness: f64, screw_size: String) -> Result<Self, PartError> {
        let thread = standards::thread(&screw_size)?;
        let boss_side = boss_side(thread.diameter);
        check_box_corners(length, width, wall_thickness, boss_side, &screw_size)?;
        if height < wall_thickness + 2.0 {
            return refuse(format!("A box {} mm tall has no depth above its {} mm floor", g(height), g(wall_thickness)));
        }
        Ok(Self {
            length,
            width,
            height,
            hole_diameter: thread.tap_drill(),
            hole_depth: (3.0 * thread.diameter).min(height - wall_thickness),
            wall_thickness,
            screw_size,
            boss_side,
        })
    }

    pub fn figures(&self) -> Vec<Figure> {
        let w = self.wall_thickness;
        vec![
            mm("Inside length", self.length - 2.0 * w),
            mm("Inside width", self.width - 2.0 * w),
            mm("Inside depth", self.height - w),
            mm("Screw spacing along length", self.length - 2.0 * w - self.boss_side),
            mm("Screw spacing along width", self.width - 2.0 * w - self.boss_side),
            mm("Tap drill", self.hole_diameter),
        ]
    }

    /// Standing on the XY plane with one corner at the origin, open at the top.
    pub fn build(&self) -> Result<Shape, PartError> {
        let (l, w, h, wall) = (self.length, self.width, self.height, self.wall_thickness);
        let reach = wall + self.boss_side;
        let solid = geom::block(DVec3::ZERO, DVec3::new(l, w, h));
        let cavity = geom::block(DVec3::new(wall, wall, wall), DVec3::new(l - wall, w - wall, h + EPS));
        let mut body = geom::subtract(&solid, &cavity);
        // Each boss is drawn from the outside corner, through the walls.
        for (x, y) in [(0.0, 0.0), (l - reach, 0.0), (l - reach, w - reach), (0.0, w - reach)] {
            body = geom::union(&body, &geom::block(DVec3::new(x, y, wall / 2.0), DVec3::new(x + reach, y + reach, h)));
        }
        let holes = box_screws(l, w, wall, self.boss_side)
            .map(|(x, y)| Shape::cylinder(DVec3::new(x, y, h - self.hole_depth), self.hole_diameter / 2.0, DVec3::Z, self.hole_depth + EPS));
        Ok(cut_all(body, holes).clean())
    }
}

/// Lid for the project box: a plate with clearance holes over the bosses
/// and a lip that drops inside the walls to locate it.
#[derive(Debug, Clone, Serialize)]
pub struct BoxLidParams {
    pub length: f64,
    pub width: f64,
    pub thickness: f64,
    pub wall_thickness: f64,
    pub lip_height: f64,
    pub screw_size: String,
    pub boss_side: f64,
    pub hole_diameter: f64,
}

/// Gap between the lid's lip and the box walls, each side.
pub const LID_CLEARANCE: f64 = 0.2;
/// Thickness of the lid's locating lip.
pub const LIP_THICKNESS: f64 = 1.5;

impl BoxLidParams {
    pub fn derive(length: f64, width: f64, thickness: f64, wall_thickness: f64, lip_height: f64, screw_size: String) -> Result<Self, PartError> {
        let thread = standards::thread(&screw_size)?;
        let boss_side = boss_side(thread.diameter);
        check_box_corners(length, width, wall_thickness, boss_side, &screw_size)?;
        Ok(Self {
            length,
            width,
            thickness,
            wall_thickness,
            lip_height,
            hole_diameter: thread.diameter + 0.4,
            screw_size,
            boss_side,
        })
    }

    pub fn figures(&self) -> Vec<Figure> {
        let inset = 2.0 * (self.wall_thickness + LID_CLEARANCE);
        vec![
            mm("Lip outside length", self.length - inset),
            mm("Lip outside width", self.width - inset),
            mm("Screw spacing along length", self.length - 2.0 * self.wall_thickness - self.boss_side),
            mm("Screw spacing along width", self.width - 2.0 * self.wall_thickness - self.boss_side),
            mm("Screw holes", self.hole_diameter),
        ]
    }

    /// Plate on the XY plane, outside face up, lip hanging below.
    pub fn build(&self) -> Result<Shape, PartError> {
        let (l, w, t) = (self.length, self.width, self.thickness);
        let out = self.wall_thickness + LID_CLEARANCE;
        let inn = out + LIP_THICKNESS;
        let notch = out + self.boss_side;
        let (low, high) = (-self.lip_height, t / 2.0);

        // The lip is a ring reaching up into the plate, with its corners
        // cut away where the box has its screw bosses.
        let ring = geom::block(DVec3::new(out, out, low), DVec3::new(l - out, w - out, high));
        let hollow = geom::block(DVec3::new(inn, inn, low - EPS), DVec3::new(l - inn, w - inn, high + EPS));
        let corners = [(0.0, 0.0), (l - notch, 0.0), (l - notch, w - notch), (0.0, w - notch)]
            .map(|(x, y)| geom::block(DVec3::new(x, y, low - EPS), DVec3::new(x + notch, y + notch, high + EPS)));
        let lip = cut_all(geom::subtract(&ring, &hollow), corners);

        let plate = geom::block(DVec3::ZERO, DVec3::new(l, w, t));
        let holes = box_screws(l, w, self.wall_thickness, self.boss_side).map(|(x, y)| hole_z(x, y, self.hole_diameter, 0.0, t));
        Ok(cut_all(geom::union(&plate, &lip), holes).clean())
    }
}

// --- Enclosure hardware ----------------------------------------------------

/// Pull handle: a flat bar bent into a U, tapped in the end of each leg.
#[derive(Debug, Clone, Serialize)]
pub struct PullHandleParams {
    pub centre_distance: f64,
    pub height: f64,
    pub bar_thickness: f64,
    pub width: f64,
    pub screw_size: String,
    pub hole_diameter: f64,
    pub hole_depth: f64,
}

impl PullHandleParams {
    pub fn derive(centre_distance: f64, height: f64, bar_thickness: f64, width: f64, screw_size: String) -> Result<Self, PartError> {
        let thread = standards::thread(&screw_size)?;
        if thread.diameter + 2.0 > bar_thickness.min(width) {
            return refuse(format!(
                "An {screw_size} thread needs a bar at least {} mm thick and wide",
                g(thread.diameter + 2.0)
            ));
        }
        if centre_distance < 3.0 * bar_thickness {
            return refuse(format!(
                "Legs {} mm thick need at least {} mm between centres to leave a grip",
                g(bar_thickness),
                g(3.0 * bar_thickness)
            ));
        }
        if height < 2.5 * bar_thickness {
            return refuse(format!(
                "A handle of {} mm bar must stand at least {} mm tall to leave room for fingers",
                g(bar_thickness),
                g(2.5 * bar_thickness)
            ));
        }
        Ok(Self {
            centre_distance,
            height,
            bar_thickness,
            width,
            screw_size,
            hole_diameter: thread.tap_drill(),
            hole_depth: (2.5 * thread.diameter).min(height - bar_thickness),
        })
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            mm("Overall length", self.centre_distance + self.bar_thickness),
            mm("Grip opening", self.centre_distance - self.bar_thickness),
            mm("Finger clearance", self.height - self.bar_thickness),
            mm("Tap drill", self.hole_diameter),
        ]
    }

    /// Feet on the XY plane either side of the origin, grip along X.
    pub fn build(&self) -> Result<Shape, PartError> {
        let (b, h) = (self.bar_thickness, self.height);
        let (outer, inner) = (self.centre_distance / 2.0 + b / 2.0, self.centre_distance / 2.0 - b / 2.0);
        let (big, small) = (1.5 * b, 0.5 * b);
        // Both bends share a centre: where the outer one ends, the inner one begins.
        let bend = inner - small;
        let under = h - b;

        let mut profile = Profile::starting_at(DVec2::new(-outer, 0.0));
        profile.line_to(DVec2::new(-outer, h - big));
        profile.arc_to(DVec2::new(-bend, h), DVec2::new(-bend, h - big));
        profile.line_to(DVec2::new(bend, h));
        profile.arc_to(DVec2::new(outer, h - big), DVec2::new(bend, h - big));
        profile.line_to(DVec2::new(outer, 0.0));
        profile.line_to(DVec2::new(inner, 0.0));
        profile.line_to(DVec2::new(inner, under - small));
        profile.arc_to(DVec2::new(bend, under), DVec2::new(bend, under - small));
        profile.line_to(DVec2::new(-bend, under));
        profile.arc_to(DVec2::new(-inner, under - small), DVec2::new(-bend, under - small));
        profile.line_to(DVec2::new(-inner, 0.0));

        let half = self.centre_distance / 2.0;
        let holes = [-half, half].map(|x| {
            Shape::cylinder(DVec3::new(x, self.width / 2.0, -EPS), self.hole_diameter / 2.0, DVec3::Z, self.hole_depth + EPS)
        });
        Ok(cut_all(profile.extrude(0.0, self.width), holes).clean())
    }
}

/// One leaf of a butt hinge. An "outer" and an "inner" leaf with the same
/// numbers mesh on a pin.
#[derive(Debug, Clone, Serialize)]
pub struct HingeLeafParams {
    pub width: f64,
    pub leaf_length: f64,
    pub thickness: f64,
    pub pin_diameter: f64,
    pub knuckles: u32,
    /// "outer" carries the end knuckles, "inner" the ones between.
    pub leaf: String,
    pub holes: u32,
    pub hole_diameter: f64,
}

/// End play between neighbouring knuckles, each side.
const KNUCKLE_GAP: f64 = 0.15;

impl HingeLeafParams {
    #[allow(clippy::too_many_arguments)]
    pub fn derive(
        width: f64,
        leaf_length: f64,
        thickness: f64,
        pin_diameter: f64,
        knuckles: u32,
        leaf: String,
        holes: u32,
        hole_diameter: f64,
    ) -> Result<Self, PartError> {
        if knuckles % 2 == 0 {
            return refuse(format!("A hinge has an odd number of knuckles so both ends sit on one leaf - not {knuckles}"));
        }
        let barrel = pin_diameter / 2.0 + thickness;
        if leaf_length < barrel + hole_diameter + 4.0 {
            return refuse(format!(
                "A {} mm leaf has no room for {} mm holes beside the barrel - make it at least {} mm",
                g(leaf_length),
                g(hole_diameter),
                g(barrel + hole_diameter + 4.0)
            ));
        }
        if width / holes as f64 <= hole_diameter + 2.0 * LAND {
            return refuse(format!("{holes} holes of {} mm do not fit along a {} mm hinge", g(hole_diameter), g(width)));
        }
        if width / knuckles as f64 <= 4.0 * KNUCKLE_GAP {
            return refuse(format!("{knuckles} knuckles do not fit along a {} mm hinge", g(width)));
        }
        Ok(Self { width, leaf_length, thickness, pin_diameter, knuckles, leaf, holes, hole_diameter })
    }

    fn barrel_radius(&self) -> f64 {
        self.pin_diameter / 2.0 + self.thickness
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            mm("Barrel diameter", 2.0 * self.barrel_radius()),
            mm("Knuckle length", self.width / self.knuckles as f64 - 2.0 * KNUCKLE_GAP),
            mm("Hole pitch", self.width / self.holes as f64),
            mm("Open width of the pair", 2.0 * self.leaf_length),
        ]
    }

    /// Pin along Y above the origin; the leaf lies on the XY plane along +X.
    pub fn build(&self) -> Result<Shape, PartError> {
        let (radius, t, w) = (self.barrel_radius(), self.thickness, self.width);
        let segment = w / self.knuckles as f64;
        let own = if self.leaf == "inner" { 1 } else { 0 };
        let barrel = |index: u32, radius: f64, gap: f64| {
            Shape::cylinder(DVec3::new(0.0, index as f64 * segment + gap, self.barrel_radius()), radius, DVec3::Y, segment - 2.0 * gap)
        };

        // The leaf starts inside the barrel so the two fuse through a volume,
        // and is cut back where the other leaf's knuckles turn.
        let mut body = geom::block(DVec3::new(radius / 2.0, 0.0, 0.0), DVec3::new(self.leaf_length, w, t));
        for index in 0..self.knuckles {
            body = if index % 2 == own {
                geom::union(&body, &barrel(index, radius, KNUCKLE_GAP))
            } else {
                geom::subtract(&body, &barrel(index, radius + 0.3, -EPS))
            };
        }

        let hole_x_at = (radius + self.leaf_length) / 2.0;
        let pitch = w / self.holes as f64;
        let holes = (0..self.holes)
            .map(|i| hole_z(hole_x_at, pitch * (i as f64 + 0.5), self.hole_diameter, 0.0, t))
            .chain(std::iter::once(hole_y(0.0, radius, self.pin_diameter, 0.0, w)));
        Ok(cut_all(body, holes).clean())
    }
}

/// Plug for the end of a round tube: a cap the size of the tube with a
/// hollow spigot that pushes inside it.
#[derive(Debug, Clone, Serialize)]
pub struct TubeEndCapParams {
    pub tube_outer_diameter: f64,
    pub tube_inner_diameter: f64,
    pub cap_thickness: f64,
    pub plug_length: f64,
    pub plug_wall: f64,
}

impl TubeEndCapParams {
    pub fn derive(tube_outer_diameter: f64, tube_inner_diameter: f64, cap_thickness: f64, plug_length: f64, plug_wall: f64) -> Result<Self, PartError> {
        if tube_inner_diameter >= tube_outer_diameter {
            return refuse(format!(
                "The tube's inside diameter {} must be smaller than its outside diameter {}",
                g(tube_inner_diameter),
                g(tube_outer_diameter)
            ));
        }
        if 2.0 * plug_wall >= tube_inner_diameter {
            return refuse(format!(
                "A {} mm wall fills a {} mm spigot solid - keep it under {} mm",
                g(plug_wall),
                g(tube_inner_diameter),
                g(tube_inner_diameter / 2.0)
            ));
        }
        Ok(Self { tube_outer_diameter, tube_inner_diameter, cap_thickness, plug_length, plug_wall })
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            mm("Overall height", self.cap_thickness + self.plug_length),
            mm("Tube wall", (self.tube_outer_diameter - self.tube_inner_diameter) / 2.0),
            mm("Lead-in chamfer", 0.4 * self.plug_wall),
        ]
    }

    /// Cap on the XY plane, spigot standing up from it.
    pub fn build(&self) -> Result<Shape, PartError> {
        let (outer, inner, t) = (self.tube_outer_diameter / 2.0, self.tube_inner_diameter / 2.0, self.cap_thickness);
        let (top, chamfer) = (t + self.plug_length, 0.4 * self.plug_wall);
        Ok(Section::polygon(&[
            DVec2::ZERO,
            DVec2::new(outer, 0.0),
            DVec2::new(outer, t),
            DVec2::new(inner, t),
            DVec2::new(inner, top - chamfer),
            DVec2::new(inner - chamfer, top),
            DVec2::new(inner - self.plug_wall, top),
            DVec2::new(inner - self.plug_wall, t),
            DVec2::new(0.0, t),
        ])
        .revolve("Tube end cap")?
        .clean())
    }
}

/// Screw-on foot: a tapered bumper with a counterbored hole so the screw
/// head sits clear of the floor.
#[derive(Debug, Clone, Serialize)]
pub struct BumperFootParams {
    pub base_diameter: f64,
    pub floor_diameter: f64,
    pub height: f64,
    pub screw_size: String,
    pub hole_diameter: f64,
    pub counterbore_diameter: f64,
    pub seat_thickness: f64,
}

impl BumperFootParams {
    pub fn derive(base_diameter: f64, floor_diameter: f64, height: f64, screw_size: String) -> Result<Self, PartError> {
        let thread = standards::thread(&screw_size)?;
        let counterbore_diameter = 2.0 * thread.diameter + 1.0;
        if floor_diameter > base_diameter {
            return refuse(format!(
                "The floor end {} must not be wider than the mounting face {}",
                g(floor_diameter),
                g(base_diameter)
            ));
        }
        if floor_diameter < counterbore_diameter + 3.0 {
            return refuse(format!(
                "An {screw_size} screw head needs a floor end at least {} mm across",
                g(counterbore_diameter + 3.0)
            ));
        }
        Ok(Self {
            base_diameter,
            floor_diameter,
            height,
            screw_size,
            hole_diameter: thread.diameter + 0.4,
            counterbore_diameter,
            seat_thickness: 0.4 * height,
        })
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            mm("Screw hole", self.hole_diameter),
            mm("Counterbore", self.counterbore_diameter),
            mm("Under the screw head", self.seat_thickness),
        ]
    }

    /// Mounting face on the XY plane, floor end up.
    pub fn build(&self) -> Result<Shape, PartError> {
        let h = self.height;
        let body = Section::polygon(&[
            DVec2::ZERO,
            DVec2::new(self.base_diameter / 2.0, 0.0),
            DVec2::new(self.floor_diameter / 2.0, h),
            DVec2::new(0.0, h),
        ])
        .revolve("Foot")?;
        let tools = [
            hole_z(0.0, 0.0, self.hole_diameter, 0.0, h),
            geom::cylinder_z(self.counterbore_diameter / 2.0, self.seat_thickness, h - self.seat_thickness + EPS),
        ];
        Ok(cut_all(body, tools).clean())
    }
}
