//! Deep groove ball bearing, DIN 625.
//!
//! Built as separate solids (inner ring, outer ring, balls, shields) in one
//! compound, so it reads as an assembly and each piece can be picked apart in
//! CAD. The boundary dimensions are exact; balls and raceways are derived.

use glam::DVec3;
use opencascade::primitives::{Compound, Shape};
use serde::Serialize;

use crate::catalog::Figure;
use crate::error::PartError;
use crate::geom;
use crate::standards::{self, BallBearing, EPS};

/// How far each raceway shoulder stands from the pitch circle, in ball diameters.
const LAND_RATIO: f64 = 0.30;
/// Raceway radius over ball radius: a groove is slightly more open than the ball.
const GROOVE_CLEARANCE: f64 = 1.03;

#[derive(Debug, Clone, Serialize)]
pub struct BallBearingParams {
    pub designation: String,
    pub shields: String,
    pub clearance: f64,
}

impl BallBearingParams {
    pub fn derive(designation: String, shields: String, clearance: f64) -> Result<Self, PartError> {
        standards::ball_bearing(&designation)?;
        if clearance < 0.0 {
            return Err(PartError::invalid("Clearance cannot be negative"));
        }
        Ok(Self { designation, shields: shields.to_lowercase(), clearance })
    }

    fn bearing(&self) -> Result<BallBearing, PartError> {
        standards::ball_bearing(&self.designation)
    }

    pub fn figures(&self) -> Vec<Figure> {
        let Ok(bearing) = self.bearing() else { return Vec::new() };
        vec![
            Figure { label: "Bore", value: bearing.bore, unit: "mm" },
            Figure { label: "Outside diameter", value: bearing.outside, unit: "mm" },
            Figure { label: "Width", value: bearing.width, unit: "mm" },
            Figure { label: "Balls", value: bearing.ball_count as f64, unit: "" },
            Figure { label: "Ball diameter", value: bearing.ball_diameter, unit: "mm" },
        ]
    }

    /// Axis along Z, sitting on the XY plane.
    pub fn build(&self) -> Result<Shape, PartError> {
        let bearing = self.bearing()?;
        let width = bearing.width;
        let pitch_radius = bearing.pitch_diameter / 2.0;
        let ball_radius = bearing.ball_diameter / 2.0;
        let land = LAND_RATIO * bearing.ball_diameter;
        let middle = DVec3::new(0.0, 0.0, width / 2.0);

        // One raceway groove, shared by both rings.
        let groove = Shape::torus()
            .at(middle)
            .radius_1(pitch_radius)
            .radius_2(ball_radius * GROOVE_CLEARANCE + self.clearance)
            .build();

        let through = |radius: f64| geom::cylinder_z(radius, -EPS, width + 2.0 * EPS);
        let inner = geom::subtract(
            &geom::subtract(&geom::cylinder_z(pitch_radius - land, 0.0, width), &through(bearing.bore / 2.0)),
            &groove,
        );
        let outer = geom::subtract(
            &geom::subtract(&geom::cylinder_z(bearing.outside / 2.0, 0.0, width), &through(pitch_radius + land)),
            &groove,
        );

        let mut solids = vec![inner.clean(), outer.clean()];

        for index in 0..bearing.ball_count {
            let angle = std::f64::consts::TAU * index as f64 / bearing.ball_count as f64;
            let centre = DVec3::new(pitch_radius * angle.cos(), pitch_radius * angle.sin(), width / 2.0);
            solids.push(Shape::sphere(ball_radius).at(centre).build());
        }

        // ZZ and 2RS both close the gap between the rings; in a model they
        // are the same thin disc on each face.
        if self.shields != "open" {
            let thickness = (0.06 * width).max(0.5);
            let outer_radius = pitch_radius + land - 0.15;
            let inner_radius = pitch_radius - land + 0.15;
            for z in [0.0, width - thickness] {
                solids.push(geom::subtract(
                    &geom::cylinder_z(outer_radius, z, thickness),
                    &geom::cylinder_z(inner_radius, z - EPS, thickness + 2.0 * EPS),
                ));
            }
        }

        Ok(Shape::from(Compound::from_shapes(solids)))
    }
}
