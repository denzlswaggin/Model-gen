//! Roller chain sprockets, ISO 606 / ANSI B29.1.
//!
//! The tooth space is three arcs that meet tangentially; the arithmetic lives
//! in `standards::sprocket_geometry` and this module only draws what it returns.

use glam::{DVec2, DVec3};
use opencascade::primitives::Shape;
use serde::Serialize;

use crate::catalog::Figure;
use crate::error::PartError;
use crate::geom::{self, mirror_x, rotate, Outline};
use crate::standards::{self, g, SprocketGeometry, EPS};

#[derive(Debug, Clone, Serialize)]
pub struct SprocketParams {
    pub chain: String,
    pub teeth: u32,
    pub strands: u32,
    pub bore_diameter: f64,
    pub hub_diameter: f64,
    pub hub_length: f64,
    pub keyway_width: f64,
    pub keyway_depth: f64,
}

impl SprocketParams {
    /// Expand what a person specifies (chain, teeth, bore, hub) into the full
    /// parameter set, refusing anything that cannot be built.
    pub fn derive(chain: String, teeth: u32, strands: u32, bore: f64, hub: f64, hub_length: f64) -> Result<Self, PartError> {
        if bore <= 0.0 {
            return Err(PartError::invalid("Bore diameter must be positive"));
        }
        if hub > 0.0 && hub <= bore {
            return Err(PartError::invalid(format!(
                "Hub diameter {} must be larger than the bore {}, or 0 for no hub",
                g(hub),
                g(bore)
            )));
        }
        if !(1..=2).contains(&strands) {
            return Err(PartError::invalid("Strands must be 1 (simplex) or 2 (duplex)"));
        }

        let geometry = standards::sprocket_geometry(&chain, teeth)?;
        let root_diameter = 2.0 * geometry.root_radius;
        if bore >= root_diameter {
            return Err(PartError::invalid(format!(
                "A {} mm bore breaks through the tooth roots (root diameter is {root_diameter:.2} mm)",
                g(bore)
            )));
        }
        if hub > 0.0 && hub >= root_diameter {
            return Err(PartError::invalid(format!(
                "A {} mm hub would swallow the teeth (root diameter is {root_diameter:.2} mm)",
                g(hub)
            )));
        }
        if strands == 2 {
            // The web between the two plates sits a roller below the pitch circle.
            if geometry.pitch_radius - geometry.roller_diameter <= bore / 2.0 {
                return Err(PartError::invalid(format!(
                    "{chain} at {teeth} teeth is too small for a duplex web around a {} mm bore",
                    g(bore)
                )));
            }
            if geometry.transverse_pitch - geometry.tooth_width <= 0.0 {
                return Err(PartError::invalid(format!(
                    "{chain} tooth plates are wider than its transverse pitch"
                )));
            }
        }

        let (keyway_width, keyway_depth) = standards::bore_keyway(bore)?;
        Ok(Self { chain, teeth, strands, bore_diameter: bore, hub_diameter: hub, hub_length, keyway_width, keyway_depth })
    }

    fn geometry(&self) -> Result<SprocketGeometry, PartError> {
        standards::sprocket_geometry(&self.chain, self.teeth)
    }

    /// Overall width across the tooth plates, without the hub.
    fn plates_width(&self, geometry: &SprocketGeometry) -> f64 {
        if self.strands == 2 { geometry.transverse_pitch + geometry.tooth_width } else { geometry.tooth_width }
    }

    pub fn figures(&self) -> Vec<Figure> {
        let Ok(geometry) = self.geometry() else { return Vec::new() };
        vec![
            Figure { label: "Pitch diameter", value: 2.0 * geometry.pitch_radius, unit: "mm" },
            Figure { label: "Tip diameter", value: 2.0 * geometry.outside_radius, unit: "mm" },
            Figure { label: "Root diameter", value: 2.0 * geometry.root_radius, unit: "mm" },
            Figure { label: "Width", value: self.plates_width(&geometry), unit: "mm" },
        ]
    }

    pub fn build(&self) -> Result<Shape, PartError> {
        let geometry = self.geometry()?;
        let tooth_width = geometry.tooth_width;

        // 1. Tooth plate: one wire, one face, one extrude.
        let face = outline(&geometry).into_face("Sprocket")?;
        let plate = Shape::from(face.extrude(DVec3::new(0.0, 0.0, tooth_width)));
        let mut body = plate.clean();
        let total_width = self.plates_width(&geometry);

        if self.strands == 2 {
            // Second plate a transverse pitch away, joined by a web that spans
            // only the gap between the plates and overlaps each by EPS.
            let second = body.translated(DVec3::new(0.0, 0.0, geometry.transverse_pitch));
            let gap = geometry.transverse_pitch - tooth_width;
            let web_radius = geometry.pitch_radius - geometry.roller_diameter;
            let web = geom::cylinder_z(web_radius, tooth_width - EPS, gap + 2.0 * EPS);
            body = geom::union(&geom::union(&body, &web), &second);
        }

        // 2. Hub, standing proud of the far face.
        let mut top = total_width;
        if self.hub_diameter > 0.0 && self.hub_length > 0.0 {
            top = total_width + self.hub_length;
            body = geom::union(&body, &geom::cylinder_z(self.hub_diameter / 2.0, 0.0, top));
        }

        // 3. Bore and keyway, through plates, web and hub as one tool.
        let bore = geom::bore_tool(self.bore_diameter, 0.0, top, self.keyway_width, self.keyway_depth)?;
        Ok(geom::subtract(&body, &bore).clean())
    }
}

/// The complete tooth profile, anticlockwise. Each pitch is laid out with its
/// roller seat on +X and rotated into place, so only one set of arcs can be
/// wrong.
fn outline(geometry: &SprocketGeometry) -> Outline {
    let pitch_angle = 2.0 * geometry.half_tooth_angle;
    let outside = geometry.outside_radius;

    let seat_bottom = DVec2::new(geometry.root_radius, 0.0);
    let handover = DVec2::new(geometry.handover.0, geometry.handover.1);
    let tip = DVec2::new(geometry.tip.0, geometry.tip.1);
    let working_centre = DVec2::new(geometry.working_centre.0, geometry.working_centre.1);
    let working_middle = geom::arc_middle(handover, tip, working_centre, geometry.working_radius);
    // Middle of the tooth top, on the tooth centreline.
    let tooth_top = rotate(DVec2::new(outside, 0.0), geometry.half_tooth_angle);

    let mut outline = Outline::default();
    for tooth in 0..geometry.teeth {
        let angle = tooth as f64 * pitch_angle;
        let place = |point: DVec2| rotate(point, angle);

        // Leading flank, tip down to the pocket: the working curve mirrored.
        outline.arc(place(mirror_x(tip)), place(mirror_x(working_middle)), place(mirror_x(handover)));
        // Seating curve: the pocket the roller beds into, through its bottom.
        outline.arc(place(mirror_x(handover)), place(seat_bottom), place(handover));
        // Trailing flank: the working curve the roller rides as it comes off.
        outline.arc(place(handover), place(working_middle), place(tip));
        // Topping curve: across the tooth top to the next pocket's leading tip.
        outline.arc(place(tip), place(tooth_top), rotate(mirror_x(tip), angle + pitch_angle));
    }
    outline
}
