//! Standard fastener hardware: nuts, washers, more screws, pins, retaining
//! rings and spacers.
//!
//! External threads are plain cylinders at the nominal diameter; internal
//! threads are holes at the tap drill size. The thread itself is a callout.

use std::f64::consts::{PI, TAU};

use glam::{DVec2, DVec3};
use opencascade::primitives::{Shape, Solid, Wire};
use serde::Serialize;

use crate::catalog::Figure;
use crate::error::PartError;
use crate::geom::{self, polar, Outline, Section};
use crate::standards::{self, g, EPS};

fn mm(label: &'static str, value: f64) -> Figure {
    Figure { label, value, unit: "mm" }
}

/// A hexagonal blank with the corners broken at 30 degrees on the faces
/// asked for, as nuts and bolt heads are made: the prism cut down to what a
/// chamfered round bar of the corner diameter would leave.
fn chamfered_hex(across_flats: f64, height: f64, bottom: bool, top: bool) -> Result<Shape, PartError> {
    let prism = geom::hex_prism(across_flats, 0.0, height)?;
    let flat = 0.95 * across_flats / 2.0;
    let outer = (across_flats / 2.0) / (PI / 6.0).cos() + 0.5;
    let drop = (outer - flat) * (PI / 6.0).tan();
    if 2.0 * drop >= height {
        return Ok(prism);
    }

    let mut section = Section::starting_at(DVec2::ZERO);
    if bottom {
        section.line_to(DVec2::new(flat, 0.0));
        section.line_to(DVec2::new(outer, drop));
    } else {
        section.line_to(DVec2::new(outer, 0.0));
    }
    if top {
        section.line_to(DVec2::new(outer, height - drop));
        section.line_to(DVec2::new(flat, height));
    } else {
        section.line_to(DVec2::new(outer, height));
    }
    section.line_to(DVec2::new(0.0, height));
    section.line_to(DVec2::ZERO);
    Ok(geom::intersect(&prism, &section.revolve("Hex blank")?))
}

/// A hole on the Z axis right through a part `height` tall.
fn through_hole(diameter: f64, height: f64) -> Shape {
    geom::cylinder_z(diameter / 2.0, -EPS, height + 2.0 * EPS)
}

/// A thread-ended shank hanging below the XY plane: a cylinder with its
/// free end chamfered, to be revolved together with a head.
fn shank_points(diameter: f64, length: f64, chamfer: f64) -> [DVec2; 3] {
    let radius = diameter / 2.0;
    [DVec2::new(radius, -length + chamfer), DVec2::new(radius - chamfer, -length), DVec2::new(0.0, -length)]
}

// --- Nuts ------------------------------------------------------------------

#[derive(Debug, Clone, Serialize)]
pub struct NutParams {
    /// "hex" (ISO 4032), "nyloc" (DIN 985), "flange" (DIN 6923) or "square" (DIN 562).
    pub kind: &'static str,
    pub thread_size: String,
    pub across_flats: f64,
    pub height: f64,
    /// Flange nuts only.
    pub flange_diameter: f64,
    pub hole_diameter: f64,
}

impl NutParams {
    pub fn derive(kind: &'static str, thread_size: String) -> Result<Self, PartError> {
        let hole_diameter = standards::thread(&thread_size)?.tap_drill();
        let (across_flats, height, flange_diameter) = match kind {
            "hex" => standards::hex_nut(&thread_size).map(|[s, m]| (s, m, 0.0))?,
            "nyloc" => standards::nyloc_nut(&thread_size).map(|[s, h]| (s, h, 0.0))?,
            "flange" => standards::flange_nut(&thread_size).map(|[s, dc, m]| (s, m, dc))?,
            _ => standards::square_nut(&thread_size).map(|[s, m]| (s, m, 0.0))?,
        };
        Ok(Self { kind, thread_size, across_flats, height, flange_diameter, hole_diameter })
    }

    pub fn figures(&self) -> Vec<Figure> {
        let mut figures = vec![
            mm("Across flats", self.across_flats),
            mm("Height", self.height),
            mm("Tap drill", self.hole_diameter),
        ];
        if self.kind == "flange" {
            figures.push(mm("Flange diameter", self.flange_diameter));
        }
        figures
    }

    pub fn build(&self) -> Result<Shape, PartError> {
        let (s, h) = (self.across_flats, self.height);
        let body = match self.kind {
            "hex" => chamfered_hex(s, h, true, true)?,
            "nyloc" => {
                // The hex carries the thread; the round collar above it
                // holds the nylon ring.
                let hex_height = 0.7 * h;
                let hex = chamfered_hex(s, hex_height, true, false)?;
                geom::union(&hex, &geom::cylinder_z(0.42 * s, hex_height - EPS.min(hex_height / 2.0), h - hex_height + EPS.min(hex_height / 2.0)))
            }
            "flange" => {
                // A washer face flaring out under the hex, tapering back up
                // into it at 20 degrees.
                let rim = (0.12 * h).max(0.6);
                let (outer, inner) = (self.flange_diameter / 2.0, 0.45 * s);
                let rise = (outer - inner) * 20.0f64.to_radians().tan();
                let flange = Section::polygon(&[
                    DVec2::ZERO,
                    DVec2::new(outer, 0.0),
                    DVec2::new(outer, rim),
                    DVec2::new(inner, rim + rise),
                    DVec2::new(0.0, rim + rise),
                ])
                .revolve("Flange")?;
                geom::union(&chamfered_hex(s, h, false, true)?, &flange)
            }
            _ => geom::block(DVec3::new(-s / 2.0, -s / 2.0, 0.0), DVec3::new(s / 2.0, s / 2.0, h)),
        };
        Ok(geom::subtract(&body, &through_hole(self.hole_diameter, h)).clean())
    }
}

/// T-slot nut: slides in the slot of a machine table or an aluminium
/// profile, the neck riding in the slot and the flange under its lips.
#[derive(Debug, Clone, Serialize)]
pub struct TNutParams {
    pub thread_size: String,
    pub neck_width: f64,
    pub flange_width: f64,
    pub length: f64,
    pub height: f64,
    pub flange_height: f64,
    pub hole_diameter: f64,
}

impl TNutParams {
    pub fn derive(
        thread_size: String,
        neck_width: f64,
        flange_width: f64,
        length: f64,
        height: f64,
        flange_height: f64,
    ) -> Result<Self, PartError> {
        let hole_diameter = standards::thread(&thread_size)?.tap_drill();
        if neck_width >= flange_width {
            return Err(PartError::invalid(format!(
                "Flange width {} must be larger than the neck width {}",
                g(flange_width),
                g(neck_width)
            )));
        }
        if flange_height >= height {
            return Err(PartError::invalid(format!(
                "A {} mm flange leaves no neck on a nut {} mm high",
                g(flange_height),
                g(height)
            )));
        }
        if hole_diameter + 1.0 > neck_width.min(length) {
            return Err(PartError::invalid(format!(
                "An {thread_size} thread does not fit in a neck {} mm wide and {} mm long",
                g(neck_width),
                g(length)
            )));
        }
        Ok(Self { thread_size, neck_width, flange_width, length, height, flange_height, hole_diameter })
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![mm("Neck height", self.height - self.flange_height), mm("Tap drill", self.hole_diameter)]
    }

    /// Lying along X: flange on the XY plane, neck above it.
    pub fn build(&self) -> Result<Shape, PartError> {
        let half = self.length / 2.0;
        let slab = |width: f64, height: f64| {
            geom::block(DVec3::new(-half, -width / 2.0, 0.0), DVec3::new(half, width / 2.0, height))
        };
        let body = geom::union(&slab(self.flange_width, self.flange_height), &slab(self.neck_width, self.height));
        Ok(geom::subtract(&body, &through_hole(self.hole_diameter, self.height)).clean())
    }
}

// --- Washers ---------------------------------------------------------------

#[derive(Debug, Clone, Serialize)]
pub struct WasherParams {
    /// "plain" (ISO 7089) or "spring" (DIN 127 B).
    pub kind: &'static str,
    pub thread_size: String,
    pub inner_diameter: f64,
    pub outer_diameter: f64,
    pub thickness: f64,
}

/// Opening of a spring washer's split, as an angle about the axis.
const SPRING_GAP: f64 = 0.12;

impl WasherParams {
    pub fn derive(kind: &'static str, thread_size: String) -> Result<Self, PartError> {
        let [inner_diameter, outer_diameter, thickness] = if kind == "spring" {
            standards::spring_washer(&thread_size)?
        } else {
            standards::plain_washer(&thread_size)?
        };
        Ok(Self { kind, thread_size, inner_diameter, outer_diameter, thickness })
    }

    pub fn figures(&self) -> Vec<Figure> {
        let mut figures = vec![
            mm("Hole", self.inner_diameter),
            mm("Outside diameter", self.outer_diameter),
            mm("Thickness", self.thickness),
        ];
        if self.kind == "spring" {
            figures.push(mm("Free height", 2.0 * self.thickness));
        }
        figures
    }

    pub fn build(&self) -> Result<Shape, PartError> {
        let (inner, outer, s) = (self.inner_diameter / 2.0, self.outer_diameter / 2.0, self.thickness);
        if self.kind != "spring" {
            let disc = geom::cylinder_z(outer, 0.0, s);
            return Ok(geom::subtract(&disc, &through_hole(self.inner_diameter, s)).clean());
        }

        // One turn of rectangular wire, split, climbing its own thickness:
        // the section is carried round the axis and lofted through.
        const SECTIONS: usize = 25;
        let wires: Vec<Wire> = (0..SECTIONS)
            .map(|index| {
                let fraction = index as f64 / (SECTIONS - 1) as f64;
                let angle = SPRING_GAP / 2.0 + (TAU - SPRING_GAP) * fraction;
                let z = s * fraction;
                let corner = |radius: f64, height: f64| geom::p3(polar(radius, angle), z + height);
                Wire::from_ordered_points([corner(inner, 0.0), corner(outer, 0.0), corner(outer, s), corner(inner, s)])
                    .map_err(|e| PartError::geometry(format!("Washer section failed: {e}")))
            })
            .collect::<Result<_, _>>()?;
        Ok(Shape::from(Solid::loft(wires.iter())).clean())
    }
}

// --- Screws ----------------------------------------------------------------

#[derive(Debug, Clone, Serialize)]
pub struct HeadScrewParams {
    /// "countersunk" (ISO 10642) or "button" (ISO 7380).
    pub kind: &'static str,
    pub thread_size: String,
    /// Countersunk: overall, head included. Button head: under the head.
    pub length: f64,
    pub thread_diameter: f64,
    pub head_diameter: f64,
    pub head_height: f64,
    pub socket_across_flats: f64,
    pub socket_depth: f64,
}

impl HeadScrewParams {
    pub fn derive(kind: &'static str, thread_size: String, length: f64) -> Result<Self, PartError> {
        let thread = standards::thread(&thread_size)?;
        let ([head_diameter, head_height, socket], depth_share) = if kind == "countersunk" {
            (standards::countersunk_screw(&thread_size)?, 0.65)
        } else {
            (standards::button_screw(&thread_size)?, 0.55)
        };
        let shortest = thread.pitch + if kind == "countersunk" { head_height } else { 0.0 };
        if length <= shortest + 0.5 {
            return Err(PartError::invalid(format!(
                "An {thread_size} {kind} screw cannot be shorter than {} mm",
                g((shortest + 1.0).ceil())
            )));
        }
        Ok(Self {
            kind,
            thread_size,
            length,
            thread_diameter: thread.diameter,
            head_diameter,
            head_height,
            socket_across_flats: socket,
            socket_depth: depth_share * head_height,
        })
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            mm("Head diameter", self.head_diameter),
            mm("Head height", self.head_height),
            mm("Hex socket", self.socket_across_flats),
        ]
    }

    pub fn build(&self) -> Result<Shape, PartError> {
        let (d, dk, k) = (self.thread_diameter, self.head_diameter, self.head_height);
        let chamfer = standards::thread(&self.thread_size)?.pitch;

        let (section, top) = if self.kind == "countersunk" {
            // Flush head: top on the XY plane, a 90 degree cone below a
            // short cylindrical land, the whole screw hanging down.
            let land = (k - (dk - d) / 2.0).max(0.0);
            let mut section = Section::starting_at(DVec2::ZERO);
            section.line_to(DVec2::new(dk / 2.0, 0.0));
            section.line_to(DVec2::new(dk / 2.0, -land));
            section.line_to(DVec2::new(d / 2.0, -k));
            for point in shank_points(d, self.length, chamfer) {
                section.line_to(point);
            }
            section.line_to(DVec2::ZERO);
            (section, 0.0)
        } else {
            // Domed head sitting on the XY plane: part of a sphere down to a
            // short rim, shank below.
            let rim = 0.15 * k;
            let radius = ((dk / 2.0).powi(2) + (k - rim).powi(2)) / (2.0 * (k - rim));
            let mut section = Section::starting_at(DVec2::new(0.0, k));
            section.arc_to(DVec2::new(dk / 2.0, rim), DVec2::new(0.0, k - radius), radius);
            section.line_to(DVec2::new(dk / 2.0, 0.0));
            section.line_to(DVec2::new(d / 2.0, 0.0));
            for point in shank_points(d, self.length, chamfer) {
                section.line_to(point);
            }
            section.line_to(DVec2::new(0.0, k));
            (section, k)
        };

        let socket = geom::hex_prism(self.socket_across_flats, top - self.socket_depth, self.socket_depth + EPS)?;
        Ok(geom::subtract(&section.revolve("Screw")?, &socket).clean())
    }
}

/// Socket set screw with a flat point, ISO 4026.
#[derive(Debug, Clone, Serialize)]
pub struct SetScrewParams {
    pub thread_size: String,
    pub length: f64,
    pub thread_diameter: f64,
    pub socket_across_flats: f64,
    pub socket_depth: f64,
    pub point_diameter: f64,
}

impl SetScrewParams {
    pub fn derive(thread_size: String, length: f64) -> Result<Self, PartError> {
        let thread = standards::thread(&thread_size)?;
        let [socket_across_flats] = standards::set_screw(&thread_size)?;
        let d = thread.diameter;
        if length < 0.6 * d {
            return Err(PartError::invalid(format!(
                "An {thread_size} set screw cannot be shorter than {} mm - there is no room for the socket",
                g(0.6 * d)
            )));
        }
        let point_diameter = 0.65 * d;
        // Deep enough to drive, but never into the point's chamfer.
        let socket_depth = (0.6 * d).min(length - (d - point_diameter) / 2.0 - 0.2 * d).max(0.25 * d);
        Ok(Self { thread_size, length, thread_diameter: d, socket_across_flats, socket_depth, point_diameter })
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            mm("Hex socket", self.socket_across_flats),
            mm("Socket depth", self.socket_depth),
            mm("Point diameter", self.point_diameter),
        ]
    }

    /// Socket end on the XY plane, point down.
    pub fn build(&self) -> Result<Shape, PartError> {
        let radius = self.thread_diameter / 2.0;
        let chamfer = 0.1 * self.thread_diameter;
        let point = self.point_diameter / 2.0;
        let body = Section::polygon(&[
            DVec2::ZERO,
            DVec2::new(radius - chamfer, 0.0),
            DVec2::new(radius, -chamfer),
            DVec2::new(radius, -self.length + (radius - point)),
            DVec2::new(point, -self.length),
            DVec2::new(0.0, -self.length),
        ])
        .revolve("Set screw")?;
        let socket = geom::hex_prism(self.socket_across_flats, -self.socket_depth, self.socket_depth + EPS)?;
        Ok(geom::subtract(&body, &socket).clean())
    }
}

/// A plain round bar with both ends chamfered: a dowel pin, or a length of
/// threaded rod.
#[derive(Debug, Clone, Serialize)]
pub struct RodParams {
    /// "pin" (ISO 2338) or "threaded" (DIN 976).
    pub kind: &'static str,
    pub thread_size: Option<String>,
    pub diameter: f64,
    pub length: f64,
    pub chamfer: f64,
}

impl RodParams {
    pub fn dowel_pin(diameter: f64, length: f64) -> Result<Self, PartError> {
        Self::checked(Self { kind: "pin", thread_size: None, diameter, length, chamfer: 0.15 * diameter })
    }

    pub fn threaded(thread_size: String, length: f64) -> Result<Self, PartError> {
        let thread = standards::thread(&thread_size)?;
        Self::checked(Self {
            kind: "threaded",
            thread_size: Some(thread_size),
            diameter: thread.diameter,
            length,
            chamfer: thread.pitch,
        })
    }

    fn checked(self) -> Result<Self, PartError> {
        if self.length <= 2.0 * self.chamfer {
            return Err(PartError::invalid(format!(
                "A {} mm length is all chamfer on a {} mm bar - make it longer than {} mm",
                g(self.length),
                g(self.diameter),
                g(2.0 * self.chamfer)
            )));
        }
        Ok(self)
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![mm("Diameter", self.diameter), mm("End chamfer", self.chamfer)]
    }

    pub fn build(&self) -> Result<Shape, PartError> {
        let (r, c, l) = (self.diameter / 2.0, self.chamfer, self.length);
        Ok(Section::polygon(&[
            DVec2::ZERO,
            DVec2::new(r - c, 0.0),
            DVec2::new(r, c),
            DVec2::new(r, l - c),
            DVec2::new(r - c, l),
            DVec2::new(0.0, l),
        ])
        .revolve("Rod")?
        .clean())
    }
}

/// Eye bolt: a ring to hook or lift by, on a collar and a threaded shank.
#[derive(Debug, Clone, Serialize)]
pub struct EyeBoltParams {
    pub thread_size: String,
    pub shank_length: f64,
    pub eye_inner_diameter: f64,
    pub eye_thickness: f64,
    pub thread_diameter: f64,
    pub collar_diameter: f64,
    pub collar_height: f64,
}

impl EyeBoltParams {
    pub fn derive(thread_size: String, shank_length: f64, eye_inner: f64, eye_thickness: f64) -> Result<Self, PartError> {
        let thread = standards::thread(&thread_size)?;
        if eye_thickness < 0.6 * thread.diameter {
            return Err(PartError::invalid(format!(
                "A {} mm ring is weaker than the {thread_size} thread it hangs from - make it at least {} mm thick",
                g(eye_thickness),
                g(0.6 * thread.diameter)
            )));
        }
        if shank_length <= 2.0 * thread.pitch {
            return Err(PartError::invalid(format!("A {} mm shank is too short to thread", g(shank_length))));
        }
        Ok(Self {
            thread_size,
            shank_length,
            eye_inner_diameter: eye_inner,
            eye_thickness,
            thread_diameter: thread.diameter,
            collar_diameter: (2.0 * thread.diameter).max(1.6 * eye_thickness),
            collar_height: 0.6 * thread.diameter,
        })
    }

    /// Height of the ring's centre above the seating face.
    fn eye_centre(&self) -> f64 {
        // The ring sinks a little into the collar, so the two are one piece.
        self.collar_height + self.eye_inner_diameter / 2.0 + 0.7 * self.eye_thickness
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            mm("Eye outside diameter", self.eye_inner_diameter + 2.0 * self.eye_thickness),
            mm("Collar diameter", self.collar_diameter),
            mm("Height above seat", self.eye_centre() + self.eye_inner_diameter / 2.0 + self.eye_thickness),
        ]
    }

    /// Collar seated on the XY plane, shank below, ring standing in the XZ plane.
    pub fn build(&self) -> Result<Shape, PartError> {
        let chamfer = standards::thread(&self.thread_size)?.pitch;
        let mut section = Section::starting_at(DVec2::new(0.0, self.collar_height));
        section.line_to(DVec2::new(self.collar_diameter / 2.0, self.collar_height));
        section.line_to(DVec2::new(self.collar_diameter / 2.0, 0.0));
        section.line_to(DVec2::new(self.thread_diameter / 2.0, 0.0));
        for point in shank_points(self.thread_diameter, self.shank_length, chamfer) {
            section.line_to(point);
        }
        section.line_to(DVec2::new(0.0, self.collar_height));

        let ring = Shape::torus()
            .at(DVec3::new(0.0, 0.0, self.eye_centre()))
            .z_axis(DVec3::Y)
            .radius_1((self.eye_inner_diameter + self.eye_thickness) / 2.0)
            .radius_2(self.eye_thickness / 2.0)
            .build();
        Ok(geom::union(&section.revolve("Eye bolt")?, &ring).clean())
    }
}

// --- Rings and spacers -----------------------------------------------------

/// Retaining ring (circlip) for a shaft (DIN 471) or a bore (DIN 472), in
/// its free state. The ring is drawn at constant radial width with a lug and
/// plier hole at each end; a real ring tapers toward the lugs.
#[derive(Debug, Clone, Serialize)]
pub struct CirclipParams {
    pub internal: bool,
    /// The shaft or bore the ring is for.
    pub nominal_diameter: f64,
    pub thickness: f64,
    pub inner_diameter: f64,
    pub outer_diameter: f64,
}

/// Opening between the two lugs, as an angle about the axis.
const CIRCLIP_GAP: f64 = 0.5;

impl CirclipParams {
    pub fn derive(internal: bool, size: String) -> Result<Self, PartError> {
        let nominal_diameter: f64 = size.parse().map_err(|_| PartError::invalid(format!("'{size}' is not a diameter")))?;
        let (thickness, inner_diameter, outer_diameter) = if internal {
            let [s, d3, b] = standards::circlip_internal(&size)?;
            (s, d3 - 2.0 * b, d3)
        } else {
            let [s, d3, b] = standards::circlip_external(&size)?;
            (s, d3, d3 + 2.0 * b)
        };
        Ok(Self { internal, nominal_diameter, thickness, inner_diameter, outer_diameter })
    }

    fn width(&self) -> f64 {
        (self.outer_diameter - self.inner_diameter) / 2.0
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            mm("Thickness", self.thickness),
            mm(if self.internal { "Free outside diameter" } else { "Free inside diameter" },
               if self.internal { self.outer_diameter } else { self.inner_diameter }),
            mm("Radial width", self.width()),
        ]
    }

    pub fn build(&self) -> Result<Shape, PartError> {
        let (inner, outer) = (self.inner_diameter / 2.0, self.outer_diameter / 2.0);
        let (from, to) = (CIRCLIP_GAP / 2.0, TAU - CIRCLIP_GAP / 2.0);

        let mut outline = Outline::default();
        outline.line(polar(inner, from), polar(outer, from));
        outline.arc(polar(outer, from), polar(outer, PI), polar(outer, to));
        outline.line(polar(outer, to), polar(inner, to));
        outline.arc(polar(inner, to), polar(inner, PI), polar(inner, from));
        let mut body = Shape::from(outline.into_face("Retaining ring")?.extrude(DVec3::new(0.0, 0.0, self.thickness)));

        // A lug at each end, standing proud on the side away from the seat:
        // outward on a shaft ring, inward on a bore ring.
        let lug = 0.9 * self.width();
        let centre_radius = if self.internal { outer - lug } else { inner + lug };
        let set_back = 0.6 * lug / centre_radius;
        let post = |angle: f64, radius: f64, z: f64, height: f64| {
            Shape::cylinder(geom::p3(polar(centre_radius, angle), z), radius, DVec3::Z, height)
        };
        for angle in [from + set_back, to - set_back] {
            body = geom::union(&body, &post(angle, lug, 0.0, self.thickness));
            body = geom::subtract(&body, &post(angle, 0.4 * lug, -EPS, self.thickness + 2.0 * EPS));
        }
        Ok(body.clean())
    }
}

/// Hexagonal standoff: a threaded spacer, tapped at both ends or with a
/// stud at one.
#[derive(Debug, Clone, Serialize)]
pub struct StandoffParams {
    pub thread_size: String,
    pub across_flats: f64,
    pub length: f64,
    /// "female-female" or "male-female".
    pub style: String,
    pub stud_length: f64,
    pub thread_diameter: f64,
    pub hole_diameter: f64,
    pub hole_depth: f64,
}

impl StandoffParams {
    pub fn derive(thread_size: String, across_flats: f64, length: f64, style: String, stud_length: f64) -> Result<Self, PartError> {
        let thread = standards::thread(&thread_size)?;
        if across_flats < thread.diameter + 1.0 {
            return Err(PartError::invalid(format!(
                "A {} mm hexagon leaves no wall round an {thread_size} thread - use at least {} mm across flats",
                g(across_flats),
                g(thread.diameter + 1.0)
            )));
        }
        let male = style == "male-female";
        // A stud end leaves the hole blind: up to 2.5 diameters deep, with
        // a millimetre of floor.
        let hole_depth = if male { (2.5 * thread.diameter).min(length - 1.0) } else { length };
        if male && hole_depth < thread.diameter {
            return Err(PartError::invalid(format!(
                "A {} mm standoff is too short for an {thread_size} tapped hole behind its stud",
                g(length)
            )));
        }
        Ok(Self {
            thread_size,
            across_flats,
            length,
            style,
            stud_length: if male { stud_length } else { 0.0 },
            thread_diameter: thread.diameter,
            hole_diameter: thread.tap_drill(),
            hole_depth,
        })
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            mm("Overall length", self.length + self.stud_length),
            mm("Tap drill", self.hole_diameter),
            mm("Tapped depth", self.hole_depth),
        ]
    }

    /// Body standing on the XY plane; a stud, if any, hangs below.
    pub fn build(&self) -> Result<Shape, PartError> {
        let mut body = geom::hex_prism(self.across_flats, 0.0, self.length)?;
        if self.stud_length > 0.0 {
            let overlap = EPS.min(self.length / 2.0);
            body = geom::union(
                &body,
                &geom::cylinder_z(self.thread_diameter / 2.0, -self.stud_length, self.stud_length + overlap),
            );
        }
        let hole = geom::cylinder_z(self.hole_diameter / 2.0, self.length - self.hole_depth, self.hole_depth + EPS);
        let hole = if self.stud_length > 0.0 { hole } else { through_hole(self.hole_diameter, self.length) };
        Ok(geom::subtract(&body, &hole).clean())
    }
}
