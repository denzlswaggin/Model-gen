//! Things that go on a shaft: collar, rigid and jaw couplings, bushing and
//! the DIN 6885 parallel key itself.

use glam::DVec3;
use opencascade::primitives::Shape;
use serde::Serialize;

use crate::catalog::Figure;
use crate::error::PartError;
use crate::geom::{self, polar, Outline};
use crate::standards::{self, g, EPS};

/// Diameter of a set screw hole, or None when the part has none.
fn set_screw_diameter(size: &str) -> Result<Option<f64>, PartError> {
    if size == "none" {
        Ok(None)
    } else {
        standards::thread_diameter(size).map(Some)
    }
}

#[derive(Debug, Clone, Serialize)]
pub struct ShaftCollarParams {
    pub bore_diameter: f64,
    pub outer_diameter: f64,
    pub width: f64,
    /// "set screw": a radial screw bears on the shaft. "clamp": the collar
    /// is split and a tangential screw closes it round the shaft.
    pub style: String,
    pub screw_size: String,
    pub screw_diameter: f64,
}

impl ShaftCollarParams {
    pub fn derive(bore: f64, outer: f64, width: f64, style: String, screw_size: String) -> Result<Self, PartError> {
        if outer <= bore {
            return Err(PartError::invalid(format!(
                "Outer diameter {} must be larger than the bore {}",
                g(outer),
                g(bore)
            )));
        }
        let screw_diameter = standards::thread_diameter(&screw_size)?;
        let wall = (outer - bore) / 2.0;
        if screw_diameter + 1.0 > width {
            return Err(PartError::invalid(format!(
                "An {screw_size} screw does not fit in a collar {} mm wide",
                g(width)
            )));
        }
        if style == "clamp" && screw_diameter + 1.0 > wall {
            return Err(PartError::invalid(format!(
                "An {screw_size} clamp screw does not fit in a {} mm wall - use a larger outer diameter or a smaller screw",
                g(wall)
            )));
        }
        Ok(Self { bore_diameter: bore, outer_diameter: outer, width, style, screw_size, screw_diameter })
    }

    fn slit_width(&self) -> f64 {
        (0.04 * self.outer_diameter).max(1.0)
    }

    pub fn figures(&self) -> Vec<Figure> {
        let mut figures = vec![Figure { label: "Wall", value: (self.outer_diameter - self.bore_diameter) / 2.0, unit: "mm" }];
        if self.style == "clamp" {
            figures.push(Figure { label: "Slit width", value: self.slit_width(), unit: "mm" });
        }
        figures
    }

    pub fn build(&self) -> Result<Shape, PartError> {
        let (bore, outer) = (self.bore_diameter / 2.0, self.outer_diameter / 2.0);
        let ring = geom::subtract(
            &geom::cylinder_z(outer, 0.0, self.width),
            &geom::cylinder_z(bore, -EPS, self.width + 2.0 * EPS),
        );
        let middle = self.width / 2.0;

        let body = if self.style == "clamp" {
            // Split along +X, with the screw crossing the split through the
            // middle of the wall.
            let half_slit = self.slit_width() / 2.0;
            let slit = geom::block(
                DVec3::new(0.0, -half_slit, -EPS),
                DVec3::new(outer + EPS, half_slit, self.width + EPS),
            );
            let screw = Shape::cylinder(
                DVec3::new((bore + outer) / 2.0, -outer, middle),
                self.screw_diameter / 2.0,
                DVec3::Y,
                2.0 * outer,
            );
            geom::subtract(&geom::subtract(&ring, &slit), &screw)
        } else {
            geom::subtract(&ring, &geom::radial_hole(self.screw_diameter, middle, outer))
        };
        Ok(body.clean())
    }
}

#[derive(Debug, Clone, Serialize)]
pub struct RigidCouplingParams {
    pub bore_1: f64,
    pub bore_2: f64,
    pub outer_diameter: f64,
    pub length: f64,
    pub set_screw: String,
    pub keyway_1: (f64, f64),
    pub keyway_2: (f64, f64),
}

impl RigidCouplingParams {
    pub fn derive(bore_1: f64, bore_2: f64, outer: f64, length: f64, set_screw: String) -> Result<Self, PartError> {
        let keyway_1 = standards::bore_keyway(bore_1)?;
        let keyway_2 = standards::bore_keyway(bore_2)?;
        for (bore, keyway) in [(bore_1, keyway_1), (bore_2, keyway_2)] {
            if bore + 2.0 * keyway.1 + 2.0 >= outer {
                return Err(PartError::invalid(format!(
                    "A {} mm bore and its keyway leave less than 1 mm of wall in a {} mm sleeve",
                    g(bore),
                    g(outer)
                )));
            }
        }
        if let Some(screw) = set_screw_diameter(&set_screw)? {
            if 2.0 * screw >= length / 2.0 {
                return Err(PartError::invalid(format!(
                    "An {set_screw} set screw needs more room than half of a {} mm sleeve gives it",
                    g(length)
                )));
            }
        }
        Ok(Self { bore_1, bore_2, outer_diameter: outer, length, set_screw, keyway_1, keyway_2 })
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            Figure { label: "Engagement per shaft", value: self.length / 2.0, unit: "mm" },
            Figure {
                label: "Thinnest wall",
                value: (self.outer_diameter - self.bore_1.max(self.bore_2)) / 2.0,
                unit: "mm",
            },
        ]
    }

    /// A sleeve along Z: the first shaft enters from below, the second from
    /// above, and they meet in the middle. Set screws sit over the keyways.
    pub fn build(&self) -> Result<Shape, PartError> {
        let outer = self.outer_diameter / 2.0;
        let half = self.length / 2.0;
        let mut body = geom::cylinder_z(outer, 0.0, self.length);

        // Each bore stops exactly at the middle: the tool's overhang is
        // spent outside the sleeve at one end and taken off its length at
        // the other.
        let lower = geom::bore_tool(self.bore_1, 0.0, half - EPS, self.keyway_1.0, self.keyway_1.1)?;
        let upper = geom::bore_tool(self.bore_2, half + EPS, half - EPS, self.keyway_2.0, self.keyway_2.1)?;
        body = geom::subtract(&geom::subtract(&body, &lower), &upper);

        if let Some(screw) = set_screw_diameter(&self.set_screw)? {
            for z in [self.length / 4.0, 3.0 * self.length / 4.0] {
                body = geom::subtract(&body, &geom::radial_hole(screw, z, outer));
            }
        }
        Ok(body.clean())
    }
}

/// Share of the angle between two jaws that a jaw itself takes. Two hubs
/// interleave, so each pitch holds two jaws and two legs of the elastic
/// spider: 0.3 + 0.3 for the jaws leaves 0.2 for each leg.
const JAW_SHARE: f64 = 0.3;

/// One hub of a jaw (spider) coupling. Two of them face each other with an
/// elastic spider between the jaws.
#[derive(Debug, Clone, Serialize)]
pub struct JawCouplingParams {
    pub outer_diameter: f64,
    pub bore_diameter: f64,
    pub body_length: f64,
    pub jaws: u32,
    pub jaw_height: f64,
    pub jaw_inner_diameter: f64,
    pub set_screw: String,
    pub keyway_width: f64,
    pub keyway_depth: f64,
}

impl JawCouplingParams {
    pub fn derive(
        outer: f64,
        bore: f64,
        body_length: f64,
        jaws: u32,
        jaw_height: f64,
        jaw_inner: f64,
        set_screw: String,
    ) -> Result<Self, PartError> {
        let (keyway_width, keyway_depth) = standards::bore_keyway(bore)?;
        if bore + 2.0 * keyway_depth + 2.0 >= outer {
            return Err(PartError::invalid(format!(
                "A {} mm bore and its keyway leave less than 1 mm of wall in a {} mm hub",
                g(bore),
                g(outer)
            )));
        }
        // The jaws stand on the hub face round the bore, clear of the keyway.
        let clear = bore + 2.0 * keyway_depth;
        if jaw_inner < clear {
            return Err(PartError::invalid(format!(
                "Jaw inner diameter {} must clear the bore and its keyway - at least {} mm",
                g(jaw_inner),
                g(clear)
            )));
        }
        if jaw_inner + 2.0 >= outer {
            return Err(PartError::invalid(format!(
                "Jaw inner diameter {} leaves less than 1 mm of jaw inside a {} mm hub",
                g(jaw_inner),
                g(outer)
            )));
        }
        if let Some(screw) = set_screw_diameter(&set_screw)? {
            if screw + 1.0 > body_length {
                return Err(PartError::invalid(format!(
                    "An {set_screw} set screw does not fit in a hub body {} mm long",
                    g(body_length)
                )));
            }
        }
        Ok(Self {
            outer_diameter: outer,
            bore_diameter: bore,
            body_length,
            jaws,
            jaw_height,
            jaw_inner_diameter: jaw_inner,
            set_screw,
            keyway_width,
            keyway_depth,
        })
    }

    fn jaw_angle(&self) -> f64 {
        JAW_SHARE * std::f64::consts::TAU / self.jaws as f64
    }

    pub fn figures(&self) -> Vec<Figure> {
        let pitch = 360.0 / self.jaws as f64;
        vec![
            Figure { label: "Overall length", value: self.body_length + self.jaw_height, unit: "mm" },
            Figure { label: "Jaw angle", value: self.jaw_angle().to_degrees(), unit: "deg" },
            Figure { label: "Spider leg angle", value: pitch * (0.5 - JAW_SHARE), unit: "deg" },
        ]
    }

    /// Hub body on the XY plane, jaws standing up from its +Z face.
    pub fn build(&self) -> Result<Shape, PartError> {
        let (inner, outer) = (self.jaw_inner_diameter / 2.0, self.outer_diameter / 2.0);
        let mut body = geom::cylinder_z(outer, 0.0, self.body_length);

        // Each jaw is a slice of the ring between the jaw inner diameter and
        // the outside, sunk a little into the body so the union is clean.
        let sink = EPS.min(self.body_length / 2.0);
        let half = self.jaw_angle() / 2.0;
        for jaw in 0..self.jaws {
            let centre = std::f64::consts::TAU * jaw as f64 / self.jaws as f64;
            let (from, to) = (centre - half, centre + half);
            let mut outline = Outline::placed(0.0, self.body_length - sink);
            outline.line(polar(inner, from), polar(outer, from));
            outline.arc(polar(outer, from), polar(outer, centre), polar(outer, to));
            outline.line(polar(outer, to), polar(inner, to));
            outline.arc(polar(inner, to), polar(inner, centre), polar(inner, from));
            let solid = outline.into_face("Jaw")?.extrude(DVec3::new(0.0, 0.0, self.jaw_height + sink));
            body = geom::union(&body, &Shape::from(solid));
        }

        let bore = geom::bore_tool(self.bore_diameter, 0.0, self.body_length, self.keyway_width, self.keyway_depth)?;
        body = geom::subtract(&body, &bore);
        if let Some(screw) = set_screw_diameter(&self.set_screw)? {
            body = geom::subtract(&body, &geom::radial_hole(screw, self.body_length / 2.0, outer));
        }
        Ok(body.clean())
    }
}

/// Plain bearing bush or spacer sleeve, optionally with a flange at one end.
#[derive(Debug, Clone, Serialize)]
pub struct BushingParams {
    pub inner_diameter: f64,
    pub outer_diameter: f64,
    pub length: f64,
    pub flange_diameter: f64,
    pub flange_thickness: f64,
}

impl BushingParams {
    pub fn derive(inner: f64, outer: f64, length: f64, flange: f64, flange_thickness: f64) -> Result<Self, PartError> {
        if inner >= outer {
            return Err(PartError::invalid(format!(
                "Outer diameter {} must be larger than the inner diameter {}",
                g(outer),
                g(inner)
            )));
        }
        if flange > 0.0 && flange <= outer {
            return Err(PartError::invalid(format!(
                "Flange diameter {} must be larger than the outer diameter {}, or 0 for no flange",
                g(flange),
                g(outer)
            )));
        }
        if flange > 0.0 && flange_thickness >= length {
            return Err(PartError::invalid(format!(
                "A {} mm flange is as thick as the bushing is long",
                g(flange_thickness)
            )));
        }
        Ok(Self { inner_diameter: inner, outer_diameter: outer, length, flange_diameter: flange, flange_thickness })
    }

    pub fn figures(&self) -> Vec<Figure> {
        let mut figures = vec![Figure { label: "Wall", value: (self.outer_diameter - self.inner_diameter) / 2.0, unit: "mm" }];
        if self.flange_diameter > 0.0 {
            figures.push(Figure { label: "Length under flange", value: self.length - self.flange_thickness, unit: "mm" });
        }
        figures
    }

    pub fn build(&self) -> Result<Shape, PartError> {
        let mut body = geom::cylinder_z(self.outer_diameter / 2.0, 0.0, self.length);
        if self.flange_diameter > 0.0 {
            body = geom::union(&body, &geom::cylinder_z(self.flange_diameter / 2.0, 0.0, self.flange_thickness));
        }
        let bore = geom::cylinder_z(self.inner_diameter / 2.0, -EPS, self.length + 2.0 * EPS);
        Ok(geom::subtract(&body, &bore).clean())
    }
}

/// DIN 6885 parallel key, chosen the way keys are: by the shaft it goes in.
#[derive(Debug, Clone, Serialize)]
pub struct ParallelKeyParams {
    pub shaft_diameter: f64,
    pub length: f64,
    /// "A" has round ends and sits in a milled pocket; "B" is square.
    pub form: String,
    pub width: f64,
    pub height: f64,
    pub shaft_depth: f64,
    pub hub_depth: f64,
}

impl ParallelKeyParams {
    pub fn derive(shaft_diameter: f64, length: f64, form: String) -> Result<Self, PartError> {
        let key = standards::parallel_key(shaft_diameter)?;
        if length < key.width {
            return Err(PartError::invalid(format!(
                "A key for a {} mm shaft is {} mm wide - it cannot be shorter than that",
                g(shaft_diameter),
                g(key.width)
            )));
        }
        Ok(Self {
            shaft_diameter,
            length,
            form,
            width: key.width,
            height: key.height,
            shaft_depth: key.shaft_depth,
            hub_depth: key.hub_depth,
        })
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            Figure { label: "Width", value: self.width, unit: "mm" },
            Figure { label: "Height", value: self.height, unit: "mm" },
            Figure { label: "Keyway depth in shaft", value: self.shaft_depth, unit: "mm" },
            Figure { label: "Keyway depth in hub", value: self.hub_depth, unit: "mm" },
        ]
    }

    /// Lying along X on the XY plane.
    pub fn build(&self) -> Result<Shape, PartError> {
        let key = if self.form == "A" {
            geom::obround_tool_z(0.0, 0.0, self.length, self.width, 0.0, self.height)
        } else {
            geom::block(
                DVec3::new(-self.length / 2.0, -self.width / 2.0, 0.0),
                DVec3::new(self.length / 2.0, self.width / 2.0, self.height),
            )
        };
        Ok(key.clean())
    }
}
