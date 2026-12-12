//! More toothed parts on the ISO 53 involute: a straight rack, an internal
//! (ring) gear and a straight bevel gear.

use glam::{DVec2, DVec3};
use opencascade::primitives::{Shape, Solid};
use serde::Serialize;

use crate::catalog::Figure;
use crate::error::PartError;
use crate::geom;
use crate::parts::spur_gear::{outline_mapped, outline_placed};
use crate::standards::{self, g, GearGeometry, EPS};

/// Tooth height of the standard basic rack, in modules: addendum 1, dedendum 1.25.
const TOOTH_HEIGHT: f64 = 2.25;

#[derive(Debug, Clone, Serialize)]
pub struct RackParams {
    pub module: f64,
    pub num_teeth: u32,
    pub face_width: f64,
    /// Overall, from the back of the rack to the tooth tips.
    pub height: f64,
    pub pressure_angle: f64,
}

impl RackParams {
    pub fn derive(module: f64, num_teeth: u32, face_width: f64, height: f64, pressure_angle: f64) -> Result<Self, PartError> {
        if height <= TOOTH_HEIGHT * module {
            return Err(PartError::invalid(format!(
                "A {} mm rack is not tall enough for module {} teeth, which are {} mm high",
                g(height),
                g(module),
                g(TOOTH_HEIGHT * module)
            )));
        }
        Ok(Self { module, num_teeth, face_width, height, pressure_angle })
    }

    fn pitch(&self) -> f64 {
        std::f64::consts::PI * self.module
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            Figure { label: "Pitch", value: self.pitch(), unit: "mm" },
            Figure { label: "Length", value: self.num_teeth as f64 * self.pitch(), unit: "mm" },
            Figure { label: "Pitch line height", value: self.height - self.module, unit: "mm" },
        ]
    }

    /// The rack runs along X with its teeth pointing up +Y; the face width
    /// is along Z. A straight-sided tooth IS the involute of an infinite gear.
    pub fn build(&self) -> Result<Shape, PartError> {
        let m = self.module;
        let pitch = self.pitch();
        let slope = self.pressure_angle.to_radians().tan();
        let (root, tip) = (self.height - TOOTH_HEIGHT * m, self.height);
        // Half the tooth thickness: a quarter pitch on the pitch line,
        // wider at the root and narrower at the tip.
        let root_half = pitch / 4.0 + 1.25 * m * slope;
        let tip_half = pitch / 4.0 - m * slope;
        let length = self.num_teeth as f64 * pitch;

        let mut points = vec![DVec2::new(0.0, 0.0), DVec2::new(length, 0.0), DVec2::new(length, root)];
        for tooth in (0..self.num_teeth).rev() {
            let centre = (tooth as f64 + 0.5) * pitch;
            points.extend([
                DVec2::new(centre + root_half, root),
                DVec2::new(centre + tip_half, tip),
                DVec2::new(centre - tip_half, tip),
                DVec2::new(centre - root_half, root),
            ]);
        }
        points.push(DVec2::new(0.0, root));
        Ok(geom::prism(&points, 0.0, self.face_width)?.clean())
    }
}

#[derive(Debug, Clone, Serialize)]
pub struct InternalGearParams {
    pub module: f64,
    pub num_teeth: u32,
    pub face_width: f64,
    pub outer_diameter: f64,
    pub pressure_angle: f64,
}

impl InternalGearParams {
    pub fn derive(module: f64, num_teeth: u32, face_width: f64, outer_diameter: f64, pressure_angle: f64) -> Result<Self, PartError> {
        let params = Self { module, num_teeth, face_width, outer_diameter, pressure_angle };
        let space = params.tooth_space()?;
        if standards::gear_tip_half_angle(&space) <= 0.0 {
            return Err(PartError::invalid(format!(
                "{num_teeth} teeth at {} degrees leaves a pointed tooth space - add teeth",
                g(pressure_angle)
            )));
        }
        // One module of rim behind the tooth roots, or the ring is a hoop of teeth.
        let root_diameter = 2.0 * space.tip_radius;
        if outer_diameter < root_diameter + 2.0 * module {
            return Err(PartError::invalid(format!(
                "A {} mm outer diameter leaves less than one module of rim behind the tooth roots (root diameter is {root_diameter:.2} mm)",
                g(outer_diameter)
            )));
        }
        Ok(params)
    }

    /// The space between two internal teeth is an external tooth with the
    /// addendum and dedendum swapped: its tip is the ring's root, its root
    /// the ring's inside diameter.
    fn tooth_space(&self) -> Result<GearGeometry, PartError> {
        standards::gear_geometry_with(self.module, self.num_teeth as f64, self.pressure_angle, 0.0, 1.25, 1.0)
    }

    pub fn figures(&self) -> Vec<Figure> {
        let Ok(space) = self.tooth_space() else { return Vec::new() };
        vec![
            Figure { label: "Pitch diameter", value: 2.0 * space.pitch_radius, unit: "mm" },
            Figure { label: "Inside diameter", value: 2.0 * space.root_radius, unit: "mm" },
            Figure { label: "Root diameter", value: 2.0 * space.tip_radius, unit: "mm" },
            Figure { label: "Rim behind roots", value: self.outer_diameter / 2.0 - space.tip_radius, unit: "mm" },
        ]
    }

    pub fn build(&self) -> Result<Shape, PartError> {
        let space = self.tooth_space()?;
        let cutter = outline_placed(&space, self.module, 0.0, -EPS)?
            .into_face("Internal gear")?
            .extrude(DVec3::new(0.0, 0.0, self.face_width + 2.0 * EPS));
        let ring = geom::cylinder_z(self.outer_diameter / 2.0, 0.0, self.face_width);
        Ok(geom::subtract(&ring, &Shape::from(cutter)).clean())
    }
}

/// How far the hub runs into the back of a bevel gear, so the union has a
/// clean intersection.
const HUB_OVERLAP: f64 = 0.5;

/// Straight bevel gear for shafts at 90 degrees.
///
/// The tooth form is Tredgold's approximation: the profile on the back cone
/// is that of a virtual spur gear with z / cos(pitch angle) teeth. It is laid
/// out at the large end and lofted straight toward the cone apex, so every
/// tooth element converges there. The end faces are cut flat, square to the
/// axis, rather than on the back cone.
#[derive(Debug, Clone, Serialize)]
pub struct BevelGearParams {
    /// At the large end, where bevel gears are specified.
    pub module: f64,
    pub num_teeth: u32,
    /// Teeth on the gear this one runs with; it sets the pitch cone angle.
    pub mate_teeth: u32,
    pub face_width: f64,
    pub bore_diameter: f64,
    pub hub_diameter: f64,
    pub hub_length: f64,
    pub pressure_angle: f64,
    pub keyway_width: f64,
    pub keyway_depth: f64,
}

struct BevelGeometry {
    /// Pitch cone half angle.
    pitch_angle: f64,
    pitch_radius: f64,
    cone_distance: f64,
    /// The spur gear whose tooth form the large end carries.
    virtual_gear: GearGeometry,
    /// Scale of the small end's section relative to the large end's.
    small_end_scale: f64,
    /// Axial length of the toothed body.
    height: f64,
}

impl BevelGearParams {
    #[allow(clippy::too_many_arguments)]
    pub fn derive(
        module: f64,
        num_teeth: u32,
        mate_teeth: u32,
        face_width: f64,
        bore: f64,
        hub: f64,
        hub_length: f64,
        pressure_angle: f64,
    ) -> Result<Self, PartError> {
        if hub > 0.0 && hub <= bore {
            return Err(PartError::invalid(format!(
                "Hub diameter {} must be larger than the bore {}, or 0 for no hub",
                g(hub),
                g(bore)
            )));
        }
        let (keyway_width, keyway_depth) = standards::bore_keyway(bore)?;
        let params = Self {
            module,
            num_teeth,
            mate_teeth,
            face_width,
            bore_diameter: bore,
            hub_diameter: hub,
            hub_length,
            pressure_angle,
            keyway_width,
            keyway_depth,
        };
        let geometry = params.geometry()?;

        if face_width > 0.34 * geometry.cone_distance {
            return Err(PartError::invalid(format!(
                "A {} mm face width is more than a third of the cone distance ({:.2} mm) - the teeth would shrink to nothing toward the apex",
                g(face_width),
                geometry.cone_distance
            )));
        }
        if standards::gear_tip_half_angle(&geometry.virtual_gear) <= 0.0 {
            return Err(PartError::invalid(format!("{num_teeth} teeth gives a pointed tooth - add teeth")));
        }
        let small_root = 2.0 * params.root_radius(&geometry) * geometry.small_end_scale;
        if bore >= small_root {
            return Err(PartError::invalid(format!(
                "A {} mm bore breaks through the tooth roots at the small end (root diameter there is {small_root:.2} mm)",
                g(bore)
            )));
        }
        let back_root = 2.0 * params.root_radius(&geometry) * (1.0 - HUB_OVERLAP / geometry.cone_distance);
        if hub >= back_root {
            return Err(PartError::invalid(format!(
                "A {} mm hub would swallow the teeth (root diameter is {back_root:.2} mm)",
                g(hub)
            )));
        }
        Ok(params)
    }

    fn geometry(&self) -> Result<BevelGeometry, PartError> {
        let pitch_angle = (self.num_teeth as f64).atan2(self.mate_teeth as f64);
        let pitch_radius = self.module * self.num_teeth as f64 / 2.0;
        let cone_distance = pitch_radius / pitch_angle.sin();
        let virtual_gear = standards::gear_geometry_with(
            self.module,
            self.num_teeth as f64 / pitch_angle.cos(),
            self.pressure_angle,
            0.0,
            1.0,
            1.25,
        )?;
        Ok(BevelGeometry {
            pitch_angle,
            pitch_radius,
            cone_distance,
            virtual_gear,
            small_end_scale: (cone_distance - self.face_width) / cone_distance,
            height: self.face_width * pitch_angle.cos(),
        })
    }

    /// Root radius at the large end, measured square to the axis.
    fn root_radius(&self, geometry: &BevelGeometry) -> f64 {
        geometry.pitch_radius - 1.25 * self.module * geometry.pitch_angle.cos()
    }

    pub fn figures(&self) -> Vec<Figure> {
        let Ok(geometry) = self.geometry() else { return Vec::new() };
        vec![
            Figure { label: "Pitch diameter", value: 2.0 * geometry.pitch_radius, unit: "mm" },
            Figure {
                label: "Outside diameter",
                value: 2.0 * (geometry.pitch_radius + self.module * geometry.pitch_angle.cos()),
                unit: "mm",
            },
            Figure { label: "Pitch cone angle", value: geometry.pitch_angle.to_degrees(), unit: "deg" },
            Figure { label: "Cone distance", value: geometry.cone_distance, unit: "mm" },
            Figure { label: "Ratio", value: self.mate_teeth as f64 / self.num_teeth as f64, unit: ": 1" },
        ]
    }

    /// Large end on the XY plane, teeth narrowing up the Z axis toward the
    /// apex, hub below.
    pub fn build(&self) -> Result<Shape, PartError> {
        let geometry = self.geometry()?;
        let virtual_radius = geometry.virtual_gear.pitch_radius;
        let cos = geometry.pitch_angle.cos();

        // A section square to the axis: radial distances from the pitch
        // circle shrink by cos(pitch angle) as the back cone is seen end on,
        // while the virtual gear's angles stretch to fill the real pitch circle.
        let section = |scale: f64, z: f64| {
            let map = move |radius: f64, angle: f64| {
                geom::polar(scale * (geometry.pitch_radius + (radius - virtual_radius) * cos), angle / cos)
            };
            outline_mapped(&geometry.virtual_gear, self.module, self.num_teeth, &map, 0.0, z)?.into_wire("Bevel gear")
        };
        let wires = [section(1.0, 0.0)?, section(geometry.small_end_scale, geometry.height)?];
        let mut body = Shape::from(Solid::loft(wires.iter()));

        let has_hub = self.hub_diameter > 0.0 && self.hub_length > 0.0;
        let bottom = if has_hub { -self.hub_length } else { 0.0 };
        if has_hub {
            let hub = geom::cylinder_z(self.hub_diameter / 2.0, bottom, self.hub_length + HUB_OVERLAP * cos);
            body = geom::union(&body, &hub);
        }

        let bore = geom::bore_tool(self.bore_diameter, bottom, geometry.height - bottom, self.keyway_width, self.keyway_depth)?;
        Ok(geom::subtract(&body, &bore).clean())
    }
}
