//! A circular bolted flange and a pillow block bearing housing.

use glam::DVec3;
use opencascade::primitives::Shape;
use serde::Serialize;

use crate::catalog::Figure;
use crate::error::PartError;
use crate::geom;
use crate::standards::EPS;

#[derive(Debug, Clone, Serialize)]
pub struct FlangeParams {
    pub outer_diameter: f64,
    pub bore_diameter: f64,
    pub thickness: f64,
    pub bolt_circle_diameter: f64,
    pub bolt_hole_diameter: f64,
    pub num_bolts: u32,
}

impl FlangeParams {
    pub fn derive(p: Self) -> Result<Self, PartError> {
        let (outer, bore, pitch, hole) =
            (p.outer_diameter / 2.0, p.bore_diameter / 2.0, p.bolt_circle_diameter / 2.0, p.bolt_hole_diameter / 2.0);
        if p.num_bolts < 1 {
            return Err(PartError::invalid("num_bolts must be at least 1"));
        }
        if bore >= outer {
            return Err(PartError::invalid("Bore must be smaller than the outer diameter"));
        }
        if pitch + hole > outer {
            return Err(PartError::invalid("Bolt holes would extend past the outer edge of the flange"));
        }
        if bore + hole > pitch {
            return Err(PartError::invalid("Bolt circle is too small - holes would overlap the central bore"));
        }
        // Neighbouring holes must leave metal between them.
        if p.num_bolts > 1 && 2.0 * pitch * (std::f64::consts::PI / p.num_bolts as f64).sin() <= 2.0 * hole {
            return Err(PartError::invalid(format!(
                "{} bolt holes of this size run into each other - use fewer or smaller holes",
                p.num_bolts
            )));
        }
        Ok(p)
    }

    pub fn figures(&self) -> Vec<Figure> {
        let spacing = self.bolt_circle_diameter * (std::f64::consts::PI / self.num_bolts as f64).sin();
        vec![
            Figure { label: "Bolt spacing", value: if self.num_bolts > 1 { spacing } else { 0.0 }, unit: "mm" },
            Figure {
                label: "Edge margin",
                value: (self.outer_diameter - self.bolt_circle_diameter - self.bolt_hole_diameter) / 2.0,
                unit: "mm",
            },
        ]
    }

    pub fn build(&self) -> Result<Shape, PartError> {
        let disc = geom::cylinder_z(self.outer_diameter / 2.0, 0.0, self.thickness);
        let bore = geom::cylinder_z(self.bore_diameter / 2.0, -EPS, self.thickness + 2.0 * EPS);
        let holes =
            geom::bolt_circle_tool(self.bolt_circle_diameter, self.bolt_hole_diameter, self.num_bolts, self.thickness);
        Ok(geom::subtract(&geom::subtract(&disc, &bore), &holes).clean())
    }
}

#[derive(Debug, Clone, Serialize)]
pub struct PillowBlockParams {
    pub bore_diameter: f64,
    pub boss_diameter: f64,
    pub center_height: f64,
    pub housing_width: f64,
    pub base_length: f64,
    pub base_thickness: f64,
    pub pillar_width: f64,
    pub bolt_hole_diameter: f64,
    pub bolt_spacing: f64,
    pub bolt_slot_length: f64,
}

impl PillowBlockParams {
    pub fn derive(p: Self) -> Result<Self, PartError> {
        if p.boss_diameter <= p.bore_diameter {
            return Err(PartError::invalid(
                "Boss diameter must be larger than the bore - there would be no wall around the bearing",
            ));
        }
        if p.center_height - p.bore_diameter / 2.0 <= p.base_thickness {
            return Err(PartError::invalid(
                "Bore would break through into the mounting foot - raise the centre height",
            ));
        }
        if p.pillar_width > p.base_length {
            return Err(PartError::invalid("Pillar is wider than the base"));
        }
        if p.bolt_slot_length < p.bolt_hole_diameter {
            return Err(PartError::invalid("Slot length cannot be shorter than the hole diameter"));
        }
        if p.bolt_hole_diameter >= p.housing_width {
            return Err(PartError::invalid("Mounting holes are wider than the foot"));
        }
        if (p.bolt_spacing + p.bolt_slot_length) / 2.0 >= p.base_length / 2.0 {
            return Err(PartError::invalid("Mounting slots would run off the end of the base"));
        }
        if (p.bolt_spacing - p.bolt_slot_length) / 2.0 <= p.pillar_width / 2.0 {
            return Err(PartError::invalid(
                "Mounting slots would cut into the pillar - increase the bolt spacing",
            ));
        }
        Ok(p)
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            Figure { label: "Overall height", value: self.center_height + self.boss_diameter / 2.0, unit: "mm" },
            Figure { label: "Wall around bore", value: (self.boss_diameter - self.bore_diameter) / 2.0, unit: "mm" },
            Figure {
                label: "Metal under bore",
                value: self.center_height - self.bore_diameter / 2.0 - self.base_thickness,
                unit: "mm",
            },
        ]
    }

    /// X runs along the base, Y is the bore axis, Z is height off the mounting face.
    pub fn build(&self) -> Result<Shape, PartError> {
        let half_width = self.housing_width / 2.0;
        let centred = |length: f64, height: f64| {
            geom::block(DVec3::new(-length / 2.0, -half_width, 0.0), DVec3::new(length / 2.0, half_width, height))
        };

        let base = centred(self.base_length, self.base_thickness);
        let pillar = centred(self.pillar_width, self.center_height);
        let boss = Shape::cylinder(
            DVec3::new(0.0, -half_width, self.center_height),
            self.boss_diameter / 2.0,
            DVec3::Y,
            self.housing_width,
        );
        let mut body = geom::union(&geom::union(&base, &pillar), &boss);

        let bore = Shape::cylinder(
            DVec3::new(0.0, -half_width - EPS, self.center_height),
            self.bore_diameter / 2.0,
            DVec3::Y,
            self.housing_width + 2.0 * EPS,
        );
        body = geom::subtract(&body, &bore);

        // Slotted mounting holes, so the block can be lined up on its shaft.
        for side in [-1.0, 1.0] {
            let slot = geom::obround_tool_z(
                side * self.bolt_spacing / 2.0,
                0.0,
                self.bolt_slot_length,
                self.bolt_hole_diameter,
                -EPS,
                self.base_thickness + 2.0 * EPS,
            );
            body = geom::subtract(&body, &slot);
        }

        Ok(body.clean())
    }
}
