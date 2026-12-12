//! Brackets and enclosures: an L-bracket and an open-topped box housing.

use glam::DVec3;
use opencascade::primitives::Shape;
use serde::Serialize;

use crate::catalog::Figure;
use crate::error::PartError;
use crate::geom;
use crate::standards::{g, EPS};

#[derive(Debug, Clone, Serialize)]
pub struct LBracketParams {
    pub length: f64,
    pub width: f64,
    pub height: f64,
    pub thickness: f64,
}

impl LBracketParams {
    pub fn derive(length: f64, width: f64, height: f64, thickness: f64) -> Result<Self, PartError> {
        if thickness >= length || thickness >= height {
            return Err(PartError::invalid(format!(
                "A {} mm thickness leaves no leg - it must be less than both the length and the height",
                g(thickness)
            )));
        }
        Ok(Self { length, width, height, thickness })
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            Figure { label: "Inside leg (base)", value: self.length - self.thickness, unit: "mm" },
            Figure { label: "Inside leg (upright)", value: self.height - self.thickness, unit: "mm" },
        ]
    }

    /// Base along X, upright along Z at the X = 0 end, `width` along Y.
    pub fn build(&self) -> Result<Shape, PartError> {
        let t = self.thickness;
        let solid = geom::block(DVec3::ZERO, DVec3::new(self.length, self.width, self.height));
        let inside = geom::block(
            DVec3::new(t, -EPS, t),
            DVec3::new(self.length + EPS, self.width + EPS, self.height + EPS),
        );
        Ok(geom::subtract(&solid, &inside).clean())
    }
}

#[derive(Debug, Clone, Serialize)]
pub struct HousingParams {
    pub outer_length: f64,
    pub outer_width: f64,
    pub total_height: f64,
    pub wall_thickness: f64,
}

impl HousingParams {
    pub fn derive(outer_length: f64, outer_width: f64, total_height: f64, wall_thickness: f64) -> Result<Self, PartError> {
        if 2.0 * wall_thickness >= outer_length.min(outer_width) {
            return Err(PartError::invalid(format!(
                "Two {} mm walls leave no cavity in a {} mm wide box",
                g(wall_thickness),
                g(outer_length.min(outer_width))
            )));
        }
        if wall_thickness >= total_height {
            return Err(PartError::invalid(format!(
                "A {} mm floor is as thick as the box is tall",
                g(wall_thickness)
            )));
        }
        Ok(Self { outer_length, outer_width, total_height, wall_thickness })
    }

    pub fn figures(&self) -> Vec<Figure> {
        let w = self.wall_thickness;
        let (length, width, depth) = (self.outer_length - 2.0 * w, self.outer_width - 2.0 * w, self.total_height - w);
        vec![
            Figure { label: "Inside length", value: length, unit: "mm" },
            Figure { label: "Inside width", value: width, unit: "mm" },
            Figure { label: "Inside depth", value: depth, unit: "mm" },
            Figure { label: "Capacity", value: length * width * depth / 1000.0, unit: "cm3" },
        ]
    }

    /// Open at the top; the floor is as thick as the walls.
    pub fn build(&self) -> Result<Shape, PartError> {
        let w = self.wall_thickness;
        let solid = geom::block(DVec3::ZERO, DVec3::new(self.outer_length, self.outer_width, self.total_height));
        let cavity = geom::block(
            DVec3::new(w, w, w),
            DVec3::new(self.outer_length - w, self.outer_width - w, self.total_height + EPS),
        );
        Ok(geom::subtract(&solid, &cavity).clean())
    }
}
