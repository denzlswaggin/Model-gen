//! Small geometry helpers shared by the parts. Profiles are worked out as 2D
//! points first and only turned into kernel edges at the end, so the outline
//! of a part is one closed wire: one face, one extrude, however many teeth.

use glam::{DVec2, DVec3};
use opencascade::primitives::{Compound, Edge, Face, Shape, Wire};

use crate::error::PartError;
use crate::standards::EPS;

pub fn p3(point: DVec2, z: f64) -> DVec3 {
    DVec3::new(point.x, point.y, z)
}

pub fn rotate(point: DVec2, angle: f64) -> DVec2 {
    let (sin, cos) = angle.sin_cos();
    DVec2::new(point.x * cos - point.y * sin, point.x * sin + point.y * cos)
}

/// Reflect across the X axis.
pub fn mirror_x(point: DVec2) -> DVec2 {
    DVec2::new(point.x, -point.y)
}

pub fn polar_angle(point: DVec2) -> f64 {
    point.y.atan2(point.x)
}

/// A point on the arc from `start` to `end` about `centre`, found by bisecting
/// the two radial directions, so it is right whichever way the arc turns.
pub fn arc_middle(start: DVec2, end: DVec2, centre: DVec2, radius: f64) -> DVec2 {
    let first = start - centre;
    let mut bisector = first + (end - centre);
    if bisector.length() < 1e-9 {
        bisector = DVec2::new(-first.y, first.x);
    }
    centre + bisector.normalize() * radius
}

/// An outline under construction: edges are added head to tail in the XY plane.
#[derive(Default)]
pub struct Outline {
    edges: Vec<Edge>,
}

impl Outline {
    pub fn arc(&mut self, start: DVec2, middle: DVec2, end: DVec2) {
        self.edges.push(Edge::arc(p3(start, 0.0), p3(middle, 0.0), p3(end, 0.0)));
    }

    pub fn arc_about(&mut self, start: DVec2, end: DVec2, centre: DVec2, radius: f64) {
        self.arc(start, arc_middle(start, end, centre, radius), end);
    }

    pub fn spline(&mut self, points: &[DVec2]) {
        self.edges.push(Edge::spline_from_points(points.iter().map(|p| p3(*p, 0.0)), None));
    }

    /// Close the outline into a face. The first edge must start where the
    /// last one ends.
    pub fn into_face(self, what: &str) -> Result<Face, PartError> {
        let (Some(first), Some(last)) = (self.edges.first(), self.edges.last()) else {
            return Err(PartError::geometry(format!("{what} outline is empty")));
        };
        if first.start_point().distance(last.end_point()) > 1e-6 {
            return Err(PartError::geometry(format!(
                "{what} outline did not close - a tooth profile arc is degenerate"
            )));
        }
        let wire = Wire::from_edges(self.edges.iter());
        Ok(Face::from_wire(&wire))
    }
}

/// Cylinder on the Z axis from `z0`, `height` tall.
pub fn cylinder_z(radius: f64, z0: f64, height: f64) -> Shape {
    Shape::cylinder(DVec3::new(0.0, 0.0, z0), radius, DVec3::Z, height)
}

pub fn union(a: &Shape, b: &Shape) -> Shape {
    Shape::from(a.union(b))
}

pub fn subtract(a: &Shape, b: &Shape) -> Shape {
    Shape::from(a.subtract(b))
}

/// Bore on the Z axis with an optional DIN 6885 keyway, as one cutting tool
/// running from `z0` to `z0 + length` with EPS overhang at both ends.
pub fn bore_tool(bore_diameter: f64, z0: f64, length: f64, keyway_width: f64, keyway_depth: f64) -> Result<Shape, PartError> {
    let bore = cylinder_z(bore_diameter / 2.0, z0 - EPS, length + 2.0 * EPS);
    if keyway_width <= 0.0 || keyway_depth <= 0.0 {
        return Ok(bore);
    }
    // The slot runs from the bore AXIS out past the crest, so it fuses cleanly
    // with the bore cylinder instead of merely touching it.
    let half = keyway_width / 2.0;
    let outer = bore_diameter / 2.0 + keyway_depth;
    let z = z0 - EPS;
    let corners = [
        DVec3::new(-half, 0.0, z),
        DVec3::new(half, 0.0, z),
        DVec3::new(half, outer, z),
        DVec3::new(-half, outer, z),
    ];
    let wire = Wire::from_ordered_points(corners)
        .map_err(|e| PartError::geometry(format!("Keyway outline failed: {e}")))?;
    let slot = Shape::from(Face::from_wire(&wire).extrude(DVec3::new(0.0, 0.0, length + 2.0 * EPS)));
    Ok(union(&bore, &slot))
}

/// Cutting tool for an evenly spaced ring of through holes parallel to Z.
pub fn bolt_circle_tool(pitch_circle_diameter: f64, hole_diameter: f64, count: u32, depth: f64) -> Shape {
    let radius = pitch_circle_diameter / 2.0;
    let holes: Vec<Shape> = (0..count)
        .map(|i| {
            let angle = std::f64::consts::TAU * i as f64 / count as f64;
            Shape::cylinder(
                DVec3::new(radius * angle.cos(), radius * angle.sin(), -EPS),
                hole_diameter / 2.0,
                DVec3::Z,
                depth + 2.0 * EPS,
            )
        })
        .collect();
    Shape::from(Compound::from_shapes(holes))
}
