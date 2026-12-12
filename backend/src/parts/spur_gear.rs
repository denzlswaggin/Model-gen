//! Involute spur gear, ISO 53 / DIN 867.
//!
//! The whole outline is one wire: per tooth a root fillet, an involute flank,
//! the tip arc, the other flank and fillet, then the root arc across the gap.
//! One face and one extrude follow, so tooth count costs almost nothing.

use glam::{DVec2, DVec3};
use opencascade::primitives::Shape;
use serde::Serialize;

use crate::catalog::Figure;
use crate::error::PartError;
use crate::geom::{self, mirror_x, polar_angle, rotate, Outline};
use crate::standards::{self, g, GearGeometry};

/// Hob tip rounding in modules, used only where the fillet is not already
/// forced by tangency.
const ROOT_FILLET_FACTOR: f64 = 0.38;
/// Points interpolated along each involute flank.
const FLANK_SAMPLES: usize = 16;

#[derive(Debug, Clone, Serialize)]
pub struct SpurGearParams {
    pub module: f64,
    pub num_teeth: u32,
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

impl SpurGearParams {
    #[allow(clippy::too_many_arguments)]
    pub fn derive(
        module: f64,
        num_teeth: u32,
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

        let geometry = standards::gear_geometry(module, num_teeth, pressure_angle, profile_shift)?;
        let root_diameter = 2.0 * geometry.root_radius;

        if standards::gear_tip_half_angle(&geometry) <= 0.0 {
            return Err(PartError::invalid(format!(
                "{num_teeth} teeth at {} degrees gives a pointed tooth - reduce the profile shift or add teeth",
                g(pressure_angle)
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
        Ok(Self {
            module,
            num_teeth,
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

    fn geometry(&self) -> Result<GearGeometry, PartError> {
        standards::gear_geometry(self.module, self.num_teeth, self.pressure_angle, self.profile_shift)
    }

    pub fn figures(&self) -> Vec<Figure> {
        let Ok(geometry) = self.geometry() else { return Vec::new() };
        vec![
            Figure { label: "Pitch diameter", value: 2.0 * geometry.pitch_radius, unit: "mm" },
            Figure { label: "Tip diameter", value: 2.0 * geometry.tip_radius, unit: "mm" },
            Figure { label: "Root diameter", value: 2.0 * geometry.root_radius, unit: "mm" },
            Figure { label: "Base diameter", value: 2.0 * geometry.base_radius, unit: "mm" },
        ]
    }

    pub fn build(&self) -> Result<Shape, PartError> {
        let geometry = self.geometry()?;

        // Teeth: one wire, one face, one extrude.
        let face = outline(&geometry, self.module)?.into_face("Gear")?;
        let mut body = Shape::from(face.extrude(DVec3::new(0.0, 0.0, self.face_width))).clean();

        // Hub, proud of the +Z face. It runs through the body rather than
        // sitting flush on it, so the union has a clean intersection.
        let has_hub = self.hub_diameter > 0.0 && self.hub_length > 0.0;
        let total_length = self.face_width + if has_hub { self.hub_length } else { 0.0 };
        if has_hub {
            body = geom::union(&body, &geom::cylinder_z(self.hub_diameter / 2.0, 0.0, total_length));
        }

        // Lightening holes before the bore, so web width is measured against solid.
        if let Some((pitch_circle, hole)) = self.lightening_hole_ring(&geometry) {
            let tool = geom::bolt_circle_tool(pitch_circle, hole, self.lightening_holes, self.face_width);
            body = geom::subtract(&body, &tool);
        }

        let bore = geom::bore_tool(self.bore_diameter, 0.0, total_length, self.keyway_width, self.keyway_depth)?;
        Ok(geom::subtract(&body, &bore).clean())
    }

    /// Pitch circle and hole diameter for the ring of lightening holes, or
    /// None when there is no room. Skipping is deliberate: the hole count is a
    /// convenience, and refusing a valid gear over it is the wrong trade.
    fn lightening_hole_ring(&self, geometry: &GearGeometry) -> Option<(f64, f64)> {
        lightening_hole_ring(geometry, self.module, self.bore_diameter, self.hub_diameter, self.lightening_holes)
    }
}

pub(crate) fn lightening_hole_ring(
    geometry: &GearGeometry,
    module: f64,
    bore_diameter: f64,
    hub_diameter: f64,
    count: u32,
) -> Option<(f64, f64)> {
    if count < 1 {
        return None;
    }
    let inner = hub_diameter.max(bore_diameter) / 2.0;
    // Leave a rim of one module under the tooth roots.
    let outer = geometry.root_radius - module;
    let web = outer - inner;
    if web < 3.0 * module {
        return None;
    }
    let pitch_radius = (inner + outer) / 2.0;
    let by_web = web * 0.55;
    let by_spacing = 2.0 * pitch_radius * (std::f64::consts::PI / count as f64).sin() * 0.6;
    let hole_diameter = by_web.min(by_spacing);
    (hole_diameter >= module).then_some((2.0 * pitch_radius, hole_diameter))
}

/// Points along one involute flank from `start_radius` out to `end_radius`,
/// sampled uniformly in radius so spacing stays even along the flank.
fn involute_flank_points(base_radius: f64, start_radius: f64, end_radius: f64, samples: usize) -> Vec<DVec2> {
    let start_radius = start_radius.max(base_radius);
    (0..samples)
        .map(|i| {
            let radius = start_radius + (end_radius - start_radius) * i as f64 / (samples - 1) as f64;
            let t = ((radius / base_radius).powi(2) - 1.0).max(0.0).sqrt();
            DVec2::new(base_radius * (t.cos() + t * t.sin()), base_radius * (t.sin() - t * t.cos()))
        })
        .collect()
}

/// Radius at which the involute flank begins: normally the base circle. Past
/// about 41 teeth the base circle sinks below the root circle, so the start is
/// lifted to leave room for a fillet instead of a sharp corner.
fn flank_start_radius(geometry: &GearGeometry, module: f64) -> f64 {
    if geometry.base_radius > geometry.root_radius {
        geometry.base_radius
    } else {
        (geometry.root_radius + ROOT_FILLET_FACTOR * module * 0.5).min(geometry.tip_radius * 0.99)
    }
}

struct Fillet {
    centre: DVec2,
    radius: f64,
    root_contact: DVec2,
}

/// Circular fillet tangent to both the flank's lower end and the root circle.
///
/// With the centre `rho` from the flank (C = P0 + rho N) and `rr + rho` from
/// the axis, rho = (rr^2 - r0^2) / (2 (P0 . N - rr)). Both normals are tried;
/// the one that puts the fillet in the tooth gap wins.
fn root_fillet(geometry: &GearGeometry, flank_start: DVec2, tangent: DVec2) -> Option<Fillet> {
    let root_radius = geometry.root_radius;
    let r0 = flank_start.length();
    let mut best: Option<Fillet> = None;

    for sign in [1.0, -1.0] {
        let normal = DVec2::new(-tangent.y * sign, tangent.x * sign);
        let denominator = 2.0 * (flank_start.dot(normal) - root_radius);
        if denominator.abs() < 1e-12 {
            continue;
        }
        let radius = (root_radius.powi(2) - r0.powi(2)) / denominator;
        if radius <= 1e-9 {
            continue;
        }
        let centre = flank_start + normal * radius;
        // Keep the fillet on the gap side; the other solution lies inside the tooth.
        if polar_angle(centre) <= polar_angle(flank_start) {
            continue;
        }
        if best.as_ref().map_or(true, |b| radius < b.radius) {
            best = Some(Fillet { centre, radius, root_contact: centre * (root_radius / centre.length()) });
        }
    }
    best
}

/// Where the fillet circle crosses the ray at `angle`: the point at which a
/// full fillet root meets its mirror image from the neighbouring tooth.
fn fillet_centreline_crossing(centre: DVec2, radius: f64, angle: f64) -> Option<DVec2> {
    let direction = DVec2::new(angle.cos(), angle.sin());
    let projection = direction.dot(centre);
    let discriminant = projection.powi(2) - centre.length_squared() + radius.powi(2);
    if discriminant < 0.0 {
        return None;
    }
    let root = discriminant.sqrt();
    // The smaller positive root is the bottom of the gap; the larger is on the
    // far side of the circle and would turn the profile inside out.
    [projection - root, projection + root].into_iter().find(|d| *d > 1e-9).map(|d| direction * d)
}

fn outline(geometry: &GearGeometry, module: f64) -> Result<Outline, PartError> {
    outline_placed(geometry, module, 0.0, 0.0)
}

/// The gear outline turned by `turn` about the axis and lifted to height `z`.
pub(crate) fn outline_placed(geometry: &GearGeometry, module: f64, turn: f64, z: f64) -> Result<Outline, PartError> {
    outline_mapped(geometry, module, geometry.teeth, &|radius, angle| DVec2::new(radius * angle.cos(), radius * angle.sin()), turn, z)
}

/// The outline with every point passed through `map` on its way to the
/// kernel, given as (radius, angle) about the gear's axis. `teeth` teeth are
/// drawn at the geometry's own angular pitch, so a map that stretches angle
/// can lay a virtual gear's tooth form round a different pitch circle, which
/// is how a bevel gear's sections are made.
pub(crate) fn outline_mapped(
    geometry: &GearGeometry,
    module: f64,
    teeth: u32,
    map: &dyn Fn(f64, f64) -> DVec2,
    turn: f64,
    z: f64,
) -> Result<Outline, PartError> {
    let tip_radius = geometry.tip_radius;
    let root_radius = geometry.root_radius;
    let pitch = geometry.angular_pitch;
    let beta = geometry.half_thickness_base;

    // One flank for a tooth centred on +X. The raw involute sweeps
    // anticlockwise from the base circle, but a tooth gets thinner as radius
    // grows, so it is mirrored and swung out to the half thickness.
    let start_radius = flank_start_radius(geometry, module);
    let mut left_flank: Vec<DVec2> =
        involute_flank_points(geometry.base_radius, start_radius, tip_radius, FLANK_SAMPLES)
            .into_iter()
            .map(|point| rotate(mirror_x(point), beta))
            .collect();

    // Tangent at roll angle t is (cos t, sin t), pointing outward.
    let t = ((start_radius / geometry.base_radius).powi(2) - 1.0).max(0.0).sqrt();
    let tangent = rotate(mirror_x(DVec2::new(t.cos(), t.sin())), beta);

    let mut fillet = root_fillet(geometry, left_flank[0], tangent);
    let mut has_root_arc = true;
    let left_root_contact = match fillet.as_mut() {
        None => {
            // No fillet fits: the flank meets the root circle directly.
            let contact = left_flank[0] * (root_radius / left_flank[0].length());
            left_flank.insert(0, contact);
            contact
        }
        Some(fillet) => {
            // If the fillet reaches the root beyond the gap centreline, the two
            // neighbouring fillets meet: a full fillet root with no flat left.
            // Trim both at the centreline and drop the root arc.
            if polar_angle(fillet.root_contact) >= pitch / 2.0 {
                let crossing = fillet_centreline_crossing(fillet.centre, fillet.radius, pitch / 2.0)
                    .ok_or_else(|| {
                        PartError::invalid(format!(
                            "Root fillet at {} teeth cannot be closed - add profile shift or teeth",
                            geometry.teeth
                        ))
                    })?;
                fillet.root_contact = crossing;
                has_root_arc = false;
            }
            fillet.root_contact
        }
    };

    let right_flank: Vec<DVec2> = left_flank.iter().map(|p| mirror_x(*p)).collect();
    let left_flank_down: Vec<DVec2> = left_flank.iter().rev().copied().collect();
    let right_root_contact = mirror_x(left_root_contact);
    let flank_foot = left_flank[0];
    let flank_tip = left_flank[left_flank.len() - 1];

    let mut outline = Outline::placed(turn, z);
    for tooth in 0..teeth {
        let offset = tooth as f64 * pitch;
        let place = |point: DVec2| map(point.length(), polar_angle(point) + offset);
        let placed = |points: &[DVec2]| points.iter().map(|p| place(*p)).collect::<Vec<_>>();
        // An arc about a centre, by its two ends and the point midway round.
        let arc = |outline: &mut Outline, start: DVec2, end: DVec2, centre: DVec2, radius: f64| {
            outline.arc(place(start), place(geom::arc_middle(start, end, centre, radius)), place(end));
        };

        // Right fillet, root circle up to the flank.
        if let Some(fillet) = &fillet {
            arc(&mut outline, right_root_contact, mirror_x(flank_foot), mirror_x(fillet.centre), fillet.radius);
        }
        // Right flank, root to tip.
        outline.spline(&placed(&right_flank));
        // Tip arc, across the top through the centreline.
        outline.arc(place(mirror_x(flank_tip)), map(tip_radius, offset), place(flank_tip));
        // Left flank, tip back down to the root.
        outline.spline(&placed(&left_flank_down));
        // Left fillet, back down onto the root circle.
        if let Some(fillet) = &fillet {
            arc(&mut outline, flank_foot, left_root_contact, fillet.centre, fillet.radius);
        }
        // Root arc across the gap to the next tooth. Skipped on a full fillet
        // root, where the two fillets already meet on the gap centreline.
        if has_root_arc {
            outline.arc(
                place(left_root_contact),
                map(root_radius, offset + pitch / 2.0),
                map(right_root_contact.length(), polar_angle(right_root_contact) + offset + pitch),
            );
        }
    }
    Ok(outline)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn flank_runs_from_base_to_tip() {
        let points = involute_flank_points(22.55, 22.55, 26.0, 16);
        assert_eq!(points.len(), 16);
        assert!((points[0].length() - 22.55).abs() < 1e-9);
        assert!((points[15].length() - 26.0).abs() < 1e-9);
    }

    #[test]
    fn fillet_is_tangent_to_root_circle_and_flank() {
        for teeth in [12, 24, 40, 80] {
            let geometry = standards::gear_geometry(2.0, teeth, 20.0, 0.0).unwrap();
            let start = flank_start_radius(&geometry, 2.0);
            let foot = rotate(
                mirror_x(involute_flank_points(geometry.base_radius, start, geometry.tip_radius, 16)[0]),
                geometry.half_thickness_base,
            );
            let t = ((start / geometry.base_radius).powi(2) - 1.0).max(0.0).sqrt();
            let tangent = rotate(mirror_x(DVec2::new(t.cos(), t.sin())), geometry.half_thickness_base);
            let Some(fillet) = root_fillet(&geometry, foot, tangent) else { continue };
            // Centre is one radius from the flank foot and from the root circle.
            assert!(((fillet.centre - foot).length() - fillet.radius).abs() < 1e-9, "{teeth}");
            assert!((fillet.centre.length() - geometry.root_radius - fillet.radius).abs() < 1e-9, "{teeth}");
            // The radius to the foot is perpendicular to the flank there.
            assert!((fillet.centre - foot).normalize().dot(tangent).abs() < 1e-9, "{teeth}");
        }
    }
}
