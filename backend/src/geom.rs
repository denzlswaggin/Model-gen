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
///
/// An outline can be placed: every point is turned by `turn` about the Z axis
/// and lifted to height `z` as it is added, which is how the sections of a
/// helical gear are laid out.
#[derive(Default)]
pub struct Outline {
    edges: Vec<Edge>,
    turn: f64,
    z: f64,
}

impl Outline {
    pub fn placed(turn: f64, z: f64) -> Self {
        Self { edges: Vec::new(), turn, z }
    }

    fn point(&self, point: DVec2) -> DVec3 {
        p3(rotate(point, self.turn), self.z)
    }

    pub fn line(&mut self, start: DVec2, end: DVec2) {
        if start.distance(end) > 1e-9 {
            self.edges.push(Edge::segment(self.point(start), self.point(end)));
        }
    }

    pub fn arc(&mut self, start: DVec2, middle: DVec2, end: DVec2) {
        self.edges.push(Edge::arc(self.point(start), self.point(middle), self.point(end)));
    }

    pub fn arc_about(&mut self, start: DVec2, end: DVec2, centre: DVec2, radius: f64) {
        self.arc(start, arc_middle(start, end, centre, radius), end);
    }

    pub fn spline(&mut self, points: &[DVec2]) {
        self.edges.push(Edge::spline_from_points(points.iter().map(|p| self.point(*p)), None));
    }

    /// Close the outline into a wire. The first edge must start where the
    /// last one ends.
    pub fn into_wire(self, what: &str) -> Result<Wire, PartError> {
        let (Some(first), Some(last)) = (self.edges.first(), self.edges.last()) else {
            return Err(PartError::geometry(format!("{what} outline is empty")));
        };
        if first.start_point().distance(last.end_point()) > 1e-6 {
            return Err(PartError::geometry(format!(
                "{what} outline did not close - a profile arc is degenerate"
            )));
        }
        Ok(Wire::from_edges(self.edges.iter()))
    }

    pub fn into_face(self, what: &str) -> Result<Face, PartError> {
        Ok(Face::from_wire(&self.into_wire(what)?))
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

pub fn intersect(a: &Shape, b: &Shape) -> Shape {
    Shape::from(a.intersect(b))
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

/// Axis-aligned box between two opposite corners.
pub fn block(corner_1: DVec3, corner_2: DVec3) -> Shape {
    Shape::box_from_corners(corner_1, corner_2)
}

/// Straight prism: a closed polygon in the XY plane at `z0`, extruded `height` along Z.
pub fn prism(points: &[DVec2], z0: f64, height: f64) -> Result<Shape, PartError> {
    let wire = Wire::from_ordered_points(points.iter().map(|p| p3(*p, z0)))
        .map_err(|e| PartError::geometry(format!("Prism outline failed: {e}")))?;
    Ok(Shape::from(Face::from_wire(&wire).extrude(DVec3::new(0.0, 0.0, height))))
}

/// Hexagonal prism on the Z axis, sized by its width across flats.
pub fn hex_prism(across_flats: f64, z0: f64, height: f64) -> Result<Shape, PartError> {
    let radius = (across_flats / 2.0) / (std::f64::consts::PI / 6.0).cos();
    let corners: Vec<DVec2> = (0..6)
        .map(|i| {
            let angle = std::f64::consts::TAU * i as f64 / 6.0;
            DVec2::new(radius * angle.cos(), radius * angle.sin())
        })
        .collect();
    prism(&corners, z0, height)
}

/// A half-section under construction, in (radius, height) coordinates, to be
/// revolved about the Z axis into a turned part.
#[derive(Default)]
pub struct Section {
    edges: Vec<Edge>,
    /// Where the pen is, for the `_to` methods.
    at: DVec2,
}

impl Section {
    fn point(point: DVec2) -> DVec3 {
        DVec3::new(point.x, 0.0, point.y)
    }

    pub fn line(&mut self, start: DVec2, end: DVec2) {
        if start.distance(end) > 1e-9 {
            self.edges.push(Edge::segment(Self::point(start), Self::point(end)));
        }
    }

    pub fn arc_about(&mut self, start: DVec2, end: DVec2, centre: DVec2, radius: f64) {
        let middle = arc_middle(start, end, centre, radius);
        self.edges.push(Edge::arc(Self::point(start), Self::point(middle), Self::point(end)));
    }

    /// Arc from the pen through `middle` to `to`.
    pub fn arc_through(&mut self, middle: DVec2, to: DVec2) {
        self.edges.push(Edge::arc(Self::point(self.at), Self::point(middle), Self::point(to)));
        self.at = to;
    }

    /// Start drawing at `point`; follow with `line_to` and `arc_to`.
    pub fn starting_at(point: DVec2) -> Self {
        Self { edges: Vec::new(), at: point }
    }

    pub fn line_to(&mut self, to: DVec2) {
        self.line(self.at, to);
        self.at = to;
    }

    pub fn arc_to(&mut self, to: DVec2, centre: DVec2, radius: f64) {
        self.arc_about(self.at, to, centre, radius);
        self.at = to;
    }

    /// A closed polygon, given as its corners in order.
    pub fn polygon(points: &[DVec2]) -> Self {
        let mut section = Self::default();
        for (i, start) in points.iter().enumerate() {
            section.line(*start, points[(i + 1) % points.len()]);
        }
        section
    }

    /// Revolve a full turn about the Z axis.
    pub fn revolve(self, what: &str) -> Result<Shape, PartError> {
        let (Some(first), Some(last)) = (self.edges.first(), self.edges.last()) else {
            return Err(PartError::geometry(format!("{what} section is empty")));
        };
        if first.start_point().distance(last.end_point()) > 1e-6 {
            return Err(PartError::geometry(format!("{what} section did not close")));
        }
        let wire = Wire::from_edges(self.edges.iter());
        Ok(Shape::from(Face::from_wire(&wire).revolve(DVec3::ZERO, DVec3::Z, None)))
    }
}

/// Cutting tool for a vertical slot with semicircular ends: `length` overall
/// along X, `width` across, centred on (`x`, `y`) and running from `z0` up
/// `height`. When length equals width it is a plain round hole.
pub fn obround_tool_z(x: f64, y: f64, length: f64, width: f64, z0: f64, height: f64) -> Shape {
    let radius = width / 2.0;
    let travel = length - width;
    let hole = |cx: f64| Shape::cylinder(DVec3::new(cx, y, z0), radius, DVec3::Z, height);
    if travel <= 1e-9 {
        return hole(x);
    }
    let ends = union(&hole(x - travel / 2.0), &hole(x + travel / 2.0));
    let bridge = block(
        DVec3::new(x - travel / 2.0, y - radius, z0),
        DVec3::new(x + travel / 2.0, y + radius, z0 + height),
    );
    union(&ends, &bridge)
}

/// Radial hole along +Y at height `z`, from the axis out past `outer_radius`:
/// where a set screw goes, over the keyway.
pub fn radial_hole(diameter: f64, z: f64, outer_radius: f64) -> Shape {
    Shape::cylinder(DVec3::new(0.0, 0.0, z), diameter / 2.0, DVec3::Y, outer_radius + EPS)
}

/// The point at `radius` and `angle` about the origin.
pub fn polar(radius: f64, angle: f64) -> DVec2 {
    DVec2::new(radius * angle.cos(), radius * angle.sin())
}
