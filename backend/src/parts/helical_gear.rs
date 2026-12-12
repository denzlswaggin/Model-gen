//! Involute helical gear, ISO 53.
//!
//! Same involute as a spur gear, drawn in the TRANSVERSE plane (so with the
//! transverse module, not the normal one) and twisted along the face width
//! rather than extruded straight. The twist is lofted through enough sections
//! to follow the helix instead of shearing straight between the two ends.

use glam::DVec3;
use opencascade::primitives::{Shape, Solid, Wire};
use serde::Serialize;

use crate::catalog::Figure;
use crate::error::PartError;
use crate::geom;
use crate::parts::spur_gear::{lightening_hole_ring, outline_placed};
use crate::standards::{self, g, GearGeometry, HelicalGeometry};

#[derive(Debug, Clone, Serialize)]
pub struct HelicalGearParams {
    pub normal_module: f64,
    pub num_teeth: u32,
    pub helix_angle: f64,
    /// "right" or "left". A right-hand gear meshes with a left-hand one on a
    /// parallel shaft, so the hand is not cosmetic.
    pub hand: String,
    /// Double helical: the two halves of the face twist in opposite senses
    /// and meet in a V, so the axial thrust of one half cancels the other's.
    pub herringbone: bool,
    /// Width of the groove between the two halves of a herringbone gear.
    pub centre_groove: f64,
    pub face_width: f64,
    pub bore_diameter: f64,
    pub hub_diameter: f64,
    pub hub_length: f64,
    pub pressure_angle: f64,
    pub profile_shift: f64,
    pub lightening_holes: u32,
    pub keyway_width: f64,
    pub keyway_depth: f64,
}

impl HelicalGearParams {
    #[allow(clippy::too_many_arguments)]
    pub fn derive(
        normal_module: f64,
        num_teeth: u32,
        helix_angle: f64,
        hand: String,
        herringbone: bool,
        centre_groove: f64,
        face_width: f64,
        bore: f64,
        hub: f64,
        hub_length: f64,
        pressure_angle: f64,
        profile_shift: f64,
        lightening_holes: u32,
    ) -> Result<Self, PartError> {
        if face_width <= 0.0 {
            return Err(PartError::invalid("Face width must be positive"));
        }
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

        let geometry =
            standards::helical_gear_geometry(normal_module, num_teeth, helix_angle, pressure_angle, profile_shift)?;
        let root_diameter = 2.0 * geometry.gear.root_radius;

        if standards::gear_tip_half_angle(&geometry.gear) <= 0.0 {
            return Err(PartError::invalid(format!(
                "{num_teeth} teeth at {} degrees helix gives a pointed tooth - add teeth or profile shift",
                g(helix_angle)
            )));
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

        let (keyway_width, keyway_depth) = standards::bore_keyway(bore)?;
        if herringbone {
            if centre_groove >= face_width / 2.0 {
                return Err(PartError::invalid(format!(
                    "A {} mm centre groove takes more than half of a {} mm face",
                    g(centre_groove),
                    g(face_width)
                )));
            }
            // The core that joins the halves sits a quarter module under
            // the roots and has to hold the bore, its keyway and any hub.
            let core_diameter = root_diameter - 0.5 * geometry.transverse_module;
            let inside = (bore + 2.0 * keyway_depth).max(hub);
            if inside + 1.0 >= core_diameter {
                return Err(PartError::invalid(format!(
                    "A {} mm bore or hub leaves no metal in the centre groove, which is turned down to {core_diameter:.2} mm",
                    g(bore.max(hub))
                )));
            }
        }
        Ok(Self {
            normal_module,
            num_teeth,
            helix_angle,
            hand,
            herringbone,
            centre_groove,
            face_width,
            bore_diameter: bore,
            hub_diameter: hub,
            hub_length,
            pressure_angle,
            profile_shift,
            lightening_holes,
            keyway_width,
            keyway_depth,
        })
    }

    fn geometry(&self) -> Result<HelicalGeometry, PartError> {
        standards::helical_gear_geometry(
            self.normal_module,
            self.num_teeth,
            self.helix_angle,
            self.pressure_angle,
            self.profile_shift,
        )
    }

    /// Radius of the core left in a herringbone gear's centre groove.
    fn core_radius(&self, geometry: &HelicalGeometry) -> f64 {
        geometry.gear.root_radius - 0.25 * geometry.transverse_module
    }

    /// How far the teeth turn about the axis from one face to the other, or
    /// across one half on a herringbone gear.
    fn twist(&self, geometry: &HelicalGeometry) -> f64 {
        let run = if self.herringbone { (self.face_width - self.centre_groove) / 2.0 } else { self.face_width };
        let twist = run * geometry.helix_angle_rad.tan() / geometry.gear.pitch_radius;
        if self.hand == "left" {
            -twist
        } else {
            twist
        }
    }

    pub fn figures(&self) -> Vec<Figure> {
        let Ok(geometry) = self.geometry() else { return Vec::new() };
        vec![
            Figure { label: "Pitch diameter", value: 2.0 * geometry.gear.pitch_radius, unit: "mm" },
            Figure { label: "Tip diameter", value: 2.0 * geometry.gear.tip_radius, unit: "mm" },
            Figure { label: "Root diameter", value: 2.0 * geometry.gear.root_radius, unit: "mm" },
            Figure { label: "Transverse module", value: geometry.transverse_module, unit: "mm" },
            Figure { label: if self.herringbone { "Twist per half" } else { "Twist over face" }, value: self.twist(&geometry).abs().to_degrees(), unit: "deg" },
        ]
    }

    pub fn build(&self) -> Result<Shape, PartError> {
        let geometry = self.geometry()?;
        let module = geometry.transverse_module;
        let twist = self.twist(&geometry);

        let mut body = if self.herringbone {
            // Two helical halves of opposite hand either side of a centre
            // groove, joined by a core just under the tooth roots. The
            // groove is how such gears are normally cut (it gives the hob
            // somewhere to run out), and it keeps the two toothed bodies
            // from meeting face to face, which the kernel fuses very slowly.
            let half = (self.face_width - self.centre_groove) / 2.0;
            let lower = helix_body(&geometry.gear, module, 0.0, half, 0.0, twist)?;
            let upper = helix_body(&geometry.gear, module, self.face_width - half, self.face_width, twist, 0.0)?;
            let core = geom::cylinder_z(self.core_radius(&geometry), 0.0, self.face_width);
            geom::union(&geom::union(&lower, &core), &upper)
        } else {
            helix_body(&geometry.gear, module, 0.0, self.face_width, 0.0, twist)?
        };

        let has_hub = self.hub_diameter > 0.0 && self.hub_length > 0.0;
        let total_length = self.face_width + if has_hub { self.hub_length } else { 0.0 };
        if has_hub {
            body = geom::union(&body, &geom::cylinder_z(self.hub_diameter / 2.0, 0.0, total_length));
        }

        if let Some((pitch_circle, hole)) =
            lightening_hole_ring(&geometry.gear, module, self.bore_diameter, self.hub_diameter, self.lightening_holes)
        {
            let tool = geom::bolt_circle_tool(pitch_circle, hole, self.lightening_holes, self.face_width);
            body = geom::subtract(&body, &tool);
        }

        let bore = geom::bore_tool(self.bore_diameter, 0.0, total_length, self.keyway_width, self.keyway_depth)?;
        Ok(geom::subtract(&body, &bore).clean())
    }
}

/// A toothed body from height `z0` to `z1` whose outline turns steadily from
/// `turn0` to `turn1` on the way: straight teeth when the two are equal.
pub(crate) fn helix_body(
    gear: &GearGeometry,
    module: f64,
    z0: f64,
    z1: f64,
    turn0: f64,
    turn1: f64,
) -> Result<Shape, PartError> {
    let twist = turn1 - turn0;
    if twist.abs() < 1e-9 {
        // No helix: this is a spur gear, so extrude it like one.
        let face = outline_placed(gear, module, turn0, z0)?.into_face("Gear")?;
        return Ok(Shape::from(face.extrude(DVec3::new(0.0, 0.0, z1 - z0))));
    }
    // One section per few degrees of twist: enough to follow the helix
    // without lofting through more wires than the shape needs.
    let sections = ((twist.abs().to_degrees() / 4.0) as usize + 2).max(3);
    let wires: Vec<Wire> = (0..sections)
        .map(|index| {
            let fraction = index as f64 / (sections - 1) as f64;
            outline_placed(gear, module, turn0 + twist * fraction, z0 + (z1 - z0) * fraction)?.into_wire("Gear")
        })
        .collect::<Result<_, _>>()?;
    Ok(Shape::from(Solid::loft(wires.iter())))
}
