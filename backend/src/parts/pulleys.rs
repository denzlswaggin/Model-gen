//! Belt pulleys: synchronous (timing) pulleys for HTD, GT and T belts, and
//! V-belt pulleys to ISO 4183.

use glam::DVec2;
use opencascade::primitives::Shape;
use serde::Serialize;

use crate::catalog::Figure;
use crate::error::PartError;
use crate::geom::{self, rotate, Outline, Section};
use crate::standards::{self, g, PulleyGroove, VBeltGroove, EPS};

fn check_bore_and_hub(bore: f64, hub: f64) -> Result<(), PartError> {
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
    Ok(())
}

#[derive(Debug, Clone, Serialize)]
pub struct TimingPulleyParams {
    pub profile: String,
    pub teeth: u32,
    pub belt_width: f64,
    pub bore_diameter: f64,
    pub hub_diameter: f64,
    pub hub_length: f64,
    /// "both", "one" or "none". Flanges keep the belt on.
    pub flange_style: String,
    pub flange_diameter: f64,
    pub flange_thickness: f64,
    pub keyway_width: f64,
    pub keyway_depth: f64,
}

impl TimingPulleyParams {
    #[allow(clippy::too_many_arguments)]
    pub fn derive(
        profile: String,
        teeth: u32,
        belt_width: f64,
        bore: f64,
        hub: f64,
        hub_length: f64,
        flange_style: String,
    ) -> Result<Self, PartError> {
        check_bore_and_hub(bore, hub)?;

        // Refuses readably on a tooth count the profile cannot carry.
        let groove = standards::pulley_groove(&profile, teeth)?;
        let root_diameter = 2.0 * groove.root_radius;
        if bore >= root_diameter {
            return Err(PartError::invalid(format!(
                "A {} mm bore breaks through the groove roots (root diameter is {root_diameter:.2} mm)",
                g(bore)
            )));
        }
        if hub >= root_diameter {
            return Err(PartError::invalid(format!(
                "A {} mm hub would swallow the teeth (root diameter is {root_diameter:.2} mm)",
                g(hub)
            )));
        }

        // Flanges are not standardised: they stand proud enough to keep the
        // belt on. Sized off the tooth depth so they scale with the profile.
        let flange_diameter = groove.outside_diameter + 5.0 * groove.depth;
        let flange_thickness = (0.2 * groove.pitch).max(1.0);

        let (keyway_width, keyway_depth) = standards::bore_keyway(bore)?;
        Ok(Self {
            profile,
            teeth,
            belt_width,
            bore_diameter: bore,
            hub_diameter: hub,
            hub_length,
            flange_style,
            flange_diameter,
            flange_thickness,
            keyway_width,
            keyway_depth,
        })
    }

    fn groove(&self) -> Result<PulleyGroove, PartError> {
        standards::pulley_groove(&self.profile, self.teeth)
    }

    pub fn figures(&self) -> Vec<Figure> {
        let Ok(groove) = self.groove() else { return Vec::new() };
        let mut figures = vec![
            Figure { label: "Pitch diameter", value: groove.pitch_diameter, unit: "mm" },
            Figure { label: "Outside diameter", value: groove.outside_diameter, unit: "mm" },
            Figure { label: "Belt pitch", value: groove.pitch, unit: "mm" },
        ];
        if self.flange_style != "none" {
            figures.push(Figure { label: "Flange diameter", value: self.flange_diameter, unit: "mm" });
        }
        figures
    }

    pub fn build(&self) -> Result<Shape, PartError> {
        let groove = self.groove()?;

        // A single flange goes on the -Z side, leaving the hub face clear,
        // which is how a single-flanged pulley is normally fitted.
        let (bottom_flange, top_flange) = match self.flange_style.as_str() {
            "both" => (true, true),
            "one" => (true, false),
            _ => (false, false),
        };
        let thickness = self.flange_thickness;
        let bottom = if bottom_flange { -thickness } else { 0.0 };
        let mut top = self.belt_width + if top_flange { thickness } else { 0.0 };

        // Toothed rim: one wire, one face, one extrude. It runs on through
        // the flanges, so each flange overlaps it cleanly while the full belt
        // width between them stays toothed.
        let face = pulley_outline(&groove, self.teeth, bottom).into_face("Pulley")?;
        let mut body = Shape::from(face.extrude(glam::DVec3::new(0.0, 0.0, top - bottom)));
        if bottom_flange {
            body = geom::union(&body, &geom::cylinder_z(self.flange_diameter / 2.0, bottom, thickness));
        }
        if top_flange {
            body = geom::union(&body, &geom::cylinder_z(self.flange_diameter / 2.0, self.belt_width, thickness));
        }

        // Hub, proud of the +Z face past any flange there.
        if self.hub_diameter > 0.0 && self.hub_length > 0.0 {
            top = top.max(self.belt_width + self.hub_length);
            body = geom::union(&body, &geom::cylinder_z(self.hub_diameter / 2.0, bottom, top - bottom));
        }

        // Bore and keyway, through rim, flanges and hub as one tool.
        let bore = geom::bore_tool(self.bore_diameter, bottom, top - bottom, self.keyway_width, self.keyway_depth)?;
        Ok(geom::subtract(&body, &bore).clean())
    }
}

/// Complete outer profile of a timing pulley as one closed outline:
/// anticlockwise per tooth, the groove and then the land arc to the next.
/// The groove is laid out on +X and rotated into place, so there is only one
/// groove shape to get right.
fn pulley_outline(groove: &PulleyGroove, teeth: u32, z: f64) -> Outline {
    let angular_pitch = std::f64::consts::TAU / teeth as f64;

    // Where the groove breaks out of the outside diameter.
    let right = DVec2::new(groove.breakout_x, -groove.half_width);
    let left = DVec2::new(groove.breakout_x, groove.half_width);

    let mut outline = Outline::placed(0.0, z);
    for tooth in 0..teeth {
        let offset = tooth as f64 * angular_pitch;
        let place = |point: DVec2| rotate(point, offset);

        match groove.bottom_half_width {
            // Curvilinear: one arc bottoming out on the centreline. Passing
            // the deepest point picks the arc that dips into the pulley.
            None => outline.arc(place(right), place(DVec2::new(groove.root_radius, 0.0)), place(left)),
            // Trapezoidal: two flanks and a flat bottom.
            Some(bottom_half) => {
                let bottom_right = DVec2::new(groove.root_radius, -bottom_half);
                let bottom_left = DVec2::new(groove.root_radius, bottom_half);
                outline.line(place(right), place(bottom_right));
                outline.line(place(bottom_right), place(bottom_left));
                outline.line(place(bottom_left), place(left));
            }
        }

        // Land: the untouched outside diameter round to the next groove.
        outline.arc(
            place(left),
            rotate(DVec2::new(groove.outside_radius, 0.0), offset + angular_pitch / 2.0),
            rotate(right, offset + angular_pitch),
        );
    }
    outline
}

#[derive(Debug, Clone, Serialize)]
pub struct VBeltPulleyParams {
    pub profile: String,
    pub datum_diameter: f64,
    pub grooves: u32,
    pub bore_diameter: f64,
    pub hub_diameter: f64,
    pub hub_length: f64,
    pub face_width: f64,
    pub keyway_width: f64,
    pub keyway_depth: f64,
}

impl VBeltPulleyParams {
    pub fn derive(
        profile: String,
        datum_diameter: f64,
        grooves: u32,
        bore: f64,
        hub: f64,
        hub_length: f64,
    ) -> Result<Self, PartError> {
        check_bore_and_hub(bore, hub)?;
        if grooves < 1 {
            return Err(PartError::invalid("A pulley needs at least one groove"));
        }

        let groove = standards::v_belt_groove(&profile, datum_diameter)?;
        // (z - 1) pitches plus an edge distance at each face.
        let face_width = (grooves - 1) as f64 * groove.pitch + 2.0 * groove.edge_distance;

        // The groove root must leave a wall over the bore, or the pulley is
        // cut in half.
        let inside = bore.max(hub);
        let wall = (groove.root_diameter - inside) / 2.0;
        if wall <= 1.0 {
            return Err(PartError::invalid(format!(
                "A {profile} groove at {} mm datum bottoms out at {:.1} mm, leaving {wall:.1} mm of wall over a {} mm bore or hub - raise the datum diameter or drop to a smaller section",
                g(datum_diameter),
                groove.root_diameter,
                g(inside)
            )));
        }

        let (keyway_width, keyway_depth) = standards::bore_keyway(bore)?;
        Ok(Self {
            profile,
            datum_diameter,
            grooves,
            bore_diameter: bore,
            hub_diameter: hub,
            hub_length,
            face_width,
            keyway_width,
            keyway_depth,
        })
    }

    fn groove(&self) -> Result<VBeltGroove, PartError> {
        standards::v_belt_groove(&self.profile, self.datum_diameter)
    }

    pub fn figures(&self) -> Vec<Figure> {
        let Ok(groove) = self.groove() else { return Vec::new() };
        vec![
            Figure { label: "Outside diameter", value: groove.outside_diameter, unit: "mm" },
            Figure { label: "Root diameter", value: groove.root_diameter, unit: "mm" },
            Figure { label: "Groove angle", value: groove.angle, unit: "deg" },
            Figure { label: "Face width", value: self.face_width, unit: "mm" },
        ]
    }

    pub fn build(&self) -> Result<Shape, PartError> {
        let groove = self.groove()?;
        let outside_radius = groove.outside_diameter / 2.0;
        let root_radius = groove.root_diameter / 2.0;

        // Body, and the hub proud of the +Z face.
        let has_hub = self.hub_diameter > 0.0 && self.hub_length > 0.0;
        let total = self.face_width + if has_hub { self.hub_length } else { 0.0 };
        let mut body = geom::cylinder_z(outside_radius, 0.0, self.face_width);
        if has_hub {
            body = geom::union(&body, &geom::cylinder_z(self.hub_diameter / 2.0, 0.0, total));
        }

        // Grooves: each a trapezoid turned about the axis, top width at the
        // outside diameter closing to the root width at the bottom.
        let overrun = outside_radius + 5.0;
        for index in 0..self.grooves {
            let centre = groove.edge_distance + index as f64 * groove.pitch;
            let (top, root) = (groove.top_width / 2.0, groove.root_width / 2.0);
            let cutter = Section::polygon(&[
                DVec2::new(overrun, centre - top - EPS),
                DVec2::new(outside_radius, centre - top),
                DVec2::new(root_radius, centre - root),
                DVec2::new(root_radius, centre + root),
                DVec2::new(outside_radius, centre + top),
                DVec2::new(overrun, centre + top + EPS),
            ])
            .revolve("V-belt groove")?;
            body = geom::subtract(&body, &cutter);
        }

        let bore = geom::bore_tool(self.bore_diameter, 0.0, total, self.keyway_width, self.keyway_depth)?;
        Ok(geom::subtract(&body, &bore).clean())
    }
}

/// Flat belt pulley, optionally crowned: a face slightly larger in the middle
/// steers the belt back to the centre, so it tracks without flanges.
#[derive(Debug, Clone, Serialize)]
pub struct FlatPulleyParams {
    /// Across the middle of the face, the crown included.
    pub diameter: f64,
    pub face_width: f64,
    /// How much smaller the radius is at the edges than in the middle; 0 for a flat face.
    pub crown_height: f64,
    pub bore_diameter: f64,
    pub hub_diameter: f64,
    pub hub_length: f64,
    pub keyway_width: f64,
    pub keyway_depth: f64,
}

impl FlatPulleyParams {
    pub fn derive(
        diameter: f64,
        face_width: f64,
        crown_height: f64,
        bore: f64,
        hub: f64,
        hub_length: f64,
    ) -> Result<Self, PartError> {
        check_bore_and_hub(bore, hub)?;
        if crown_height > face_width / 4.0 {
            return Err(PartError::invalid(format!(
                "A {} mm crown on a {} mm face is a ball, not a crown - keep it under a quarter of the face width",
                g(crown_height),
                g(face_width)
            )));
        }
        let (keyway_width, keyway_depth) = standards::bore_keyway(bore)?;
        let edge_diameter = diameter - 2.0 * crown_height;
        let inside = bore.max(hub);
        if inside + 2.0 * keyway_depth + 2.0 >= edge_diameter {
            return Err(PartError::invalid(format!(
                "A {} mm bore or hub leaves no rim on a pulley {} mm across at its edges",
                g(inside),
                g(edge_diameter)
            )));
        }
        Ok(Self {
            diameter,
            face_width,
            crown_height,
            bore_diameter: bore,
            hub_diameter: hub,
            hub_length,
            keyway_width,
            keyway_depth,
        })
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            Figure { label: "Diameter at the edges", value: self.diameter - 2.0 * self.crown_height, unit: "mm" },
            Figure { label: "Belt speed per 1000 rpm", value: std::f64::consts::PI * self.diameter / 60.0, unit: "m/s" },
        ]
    }

    pub fn build(&self) -> Result<Shape, PartError> {
        let radius = self.diameter / 2.0;
        let edge = radius - self.crown_height;

        let mut section = Section::starting_at(DVec2::ZERO);
        section.line_to(DVec2::new(edge, 0.0));
        if self.crown_height > 1e-9 {
            section.arc_through(DVec2::new(radius, self.face_width / 2.0), DVec2::new(edge, self.face_width));
        } else {
            section.line_to(DVec2::new(edge, self.face_width));
        }
        section.line_to(DVec2::new(0.0, self.face_width));
        section.line_to(DVec2::ZERO);
        let mut body = section.revolve("Pulley")?;

        let has_hub = self.hub_diameter > 0.0 && self.hub_length > 0.0;
        let total = self.face_width + if has_hub { self.hub_length } else { 0.0 };
        if has_hub {
            body = geom::union(&body, &geom::cylinder_z(self.hub_diameter / 2.0, 0.0, total));
        }
        let bore = geom::bore_tool(self.bore_diameter, 0.0, total, self.keyway_width, self.keyway_depth)?;
        Ok(geom::subtract(&body, &bore).clean())
    }
}

/// Idler pulley: a flanged roller that runs on a ball bearing pressed into a
/// pocket, with a smaller through bore leaving a shoulder for the bearing.
#[derive(Debug, Clone, Serialize)]
pub struct IdlerPulleyParams {
    pub outer_diameter: f64,
    pub belt_width: f64,
    pub flange_diameter: f64,
    pub flange_thickness: f64,
    pub bearing_diameter: f64,
    pub bearing_width: f64,
    pub bore_diameter: f64,
}

impl IdlerPulleyParams {
    pub fn derive(p: Self) -> Result<Self, PartError> {
        if p.flange_diameter > 0.0 && p.flange_diameter <= p.outer_diameter {
            return Err(PartError::invalid(format!(
                "Flange diameter {} must be larger than the running diameter {}, or 0 for no flanges",
                g(p.flange_diameter),
                g(p.outer_diameter)
            )));
        }
        if p.bearing_diameter + 2.0 > p.outer_diameter {
            return Err(PartError::invalid(format!(
                "A {} mm bearing leaves less than 1 mm of wall in a {} mm pulley",
                g(p.bearing_diameter),
                g(p.outer_diameter)
            )));
        }
        if p.bore_diameter >= p.bearing_diameter {
            return Err(PartError::invalid(
                "The through bore must be smaller than the bearing, or there is no shoulder to seat it on",
            ));
        }
        if p.bearing_width >= p.total_width() {
            return Err(PartError::invalid(format!(
                "A {} mm wide bearing goes right through a pulley {} mm wide",
                g(p.bearing_width),
                g(p.total_width())
            )));
        }
        Ok(p)
    }

    fn has_flanges(&self) -> bool {
        self.flange_diameter > 0.0
    }

    fn total_width(&self) -> f64 {
        self.belt_width + if self.has_flanges() { 2.0 * self.flange_thickness } else { 0.0 }
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            Figure { label: "Overall width", value: self.total_width(), unit: "mm" },
            Figure { label: "Wall over bearing", value: (self.outer_diameter - self.bearing_diameter) / 2.0, unit: "mm" },
            Figure { label: "Bearing shoulder", value: self.total_width() - self.bearing_width, unit: "mm" },
        ]
    }

    /// Axis along Z; the bearing pocket opens on the +Z face.
    pub fn build(&self) -> Result<Shape, PartError> {
        let total = self.total_width();
        let mut body = geom::cylinder_z(self.outer_diameter / 2.0, 0.0, total);
        if self.has_flanges() {
            let flange = |z: f64| geom::cylinder_z(self.flange_diameter / 2.0, z, self.flange_thickness);
            body = geom::union(&geom::union(&body, &flange(0.0)), &flange(total - self.flange_thickness));
        }
        let bore = geom::cylinder_z(self.bore_diameter / 2.0, -EPS, total + 2.0 * EPS);
        let pocket = geom::cylinder_z(self.bearing_diameter / 2.0, total - self.bearing_width, self.bearing_width + EPS);
        Ok(geom::subtract(&geom::subtract(&body, &bore), &pocket).clean())
    }
}
