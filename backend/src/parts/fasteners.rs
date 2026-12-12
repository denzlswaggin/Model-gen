//! Fasteners: hex bolt (ISO 4014), socket head cap screw (DIN 912), precision
//! shoulder screw (ISO 7379) and a plain spacer or washer.
//!
//! Threads are modelled as plain cylinders at the nominal diameter, which is
//! what a CAD assembly wants: the thread itself is a callout, not geometry.

use glam::DVec2;
use opencascade::primitives::Shape;
use serde::Serialize;

use crate::catalog::Figure;
use crate::error::PartError;
use crate::geom::{self, Section};
use crate::standards::{self, g, EPS};

#[derive(Debug, Clone, Serialize)]
pub struct HexBoltParams {
    pub thread_size: String,
    pub bolt_length: f64,
    pub thread_diameter: f64,
    pub across_flats: f64,
    pub head_height: f64,
}

impl HexBoltParams {
    pub fn derive(thread_size: String, bolt_length: f64) -> Result<Self, PartError> {
        let bolt = standards::hex_bolt(&thread_size)?;
        Ok(Self {
            thread_size,
            bolt_length,
            thread_diameter: bolt.diameter,
            across_flats: bolt.across_flats,
            head_height: bolt.head_height,
        })
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            Figure { label: "Thread diameter", value: self.thread_diameter, unit: "mm" },
            Figure { label: "Across flats", value: self.across_flats, unit: "mm" },
            Figure { label: "Head height", value: self.head_height, unit: "mm" },
        ]
    }

    /// Head on the XY plane, shank up the Z axis.
    pub fn build(&self) -> Result<Shape, PartError> {
        let head = geom::hex_prism(self.across_flats, 0.0, self.head_height)?;
        let shank = geom::cylinder_z(self.thread_diameter / 2.0, self.head_height - EPS, self.bolt_length + EPS);
        Ok(geom::union(&head, &shank).clean())
    }
}

#[derive(Debug, Clone, Serialize)]
pub struct SocketScrewParams {
    pub thread_size: String,
    pub screw_length: f64,
    pub thread_diameter: f64,
    pub head_diameter: f64,
    pub head_height: f64,
    pub socket_across_flats: f64,
    pub socket_depth: f64,
}

impl SocketScrewParams {
    pub fn derive(thread_size: String, screw_length: f64) -> Result<Self, PartError> {
        let screw = standards::socket_head_screw(&thread_size)?;
        Ok(Self {
            thread_size,
            screw_length,
            thread_diameter: screw.diameter,
            head_diameter: screw.head_diameter,
            head_height: screw.head_height,
            socket_across_flats: screw.socket_across_flats,
            socket_depth: 0.75 * screw.head_height,
        })
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            Figure { label: "Thread diameter", value: self.thread_diameter, unit: "mm" },
            Figure { label: "Head diameter", value: self.head_diameter, unit: "mm" },
            Figure { label: "Head height", value: self.head_height, unit: "mm" },
            Figure { label: "Hex socket", value: self.socket_across_flats, unit: "mm" },
        ]
    }

    /// Head above the XY plane, shank below it.
    pub fn build(&self) -> Result<Shape, PartError> {
        let head = geom::cylinder_z(self.head_diameter / 2.0, 0.0, self.head_height);
        let shank = geom::cylinder_z(self.thread_diameter / 2.0, -self.screw_length, self.screw_length + EPS);
        let socket = geom::hex_prism(
            self.socket_across_flats,
            self.head_height - self.socket_depth,
            self.socket_depth + EPS,
        )?;
        Ok(geom::subtract(&geom::union(&head, &shank), &socket).clean())
    }
}

/// ISO 7379 shoulder screw. Field names follow the standard's own letters,
/// which is how these screws are specified in every catalogue.
#[derive(Debug, Clone, Serialize)]
pub struct ShoulderScrewParams {
    /// Thread diameter.
    pub d: f64,
    /// Thread length.
    pub b: f64,
    /// Shoulder diameter.
    pub ds: f64,
    /// Shoulder length.
    pub l: f64,
    /// Head diameter.
    pub dk: f64,
    /// Head height.
    pub k: f64,
    /// Hex socket across flats.
    pub s: f64,
    /// Socket depth.
    pub t: f64,
    /// Undercut radius under the head.
    pub r1: f64,
    /// Undercut depth under the head.
    pub g1: f64,
    /// Thread relief width.
    pub g2: f64,
    /// Thread end chamfer.
    pub chamf: f64,
}

impl ShoulderScrewParams {
    pub fn derive(p: Self) -> Result<Self, PartError> {
        if p.ds <= p.d {
            return Err(PartError::invalid(format!(
                "Shoulder diameter {} must be larger than the thread diameter {}",
                g(p.ds),
                g(p.d)
            )));
        }
        if p.dk <= p.ds {
            return Err(PartError::invalid(format!(
                "Head diameter {} must be larger than the shoulder diameter {}",
                g(p.dk),
                g(p.ds)
            )));
        }
        if p.t >= p.k {
            return Err(PartError::invalid("Socket depth would cut through the head"));
        }
        // The socket's corners must stay inside the head.
        if p.s / (std::f64::consts::PI / 6.0).cos() >= p.dk {
            return Err(PartError::invalid(format!(
                "A {} mm hex socket does not fit in a {} mm head",
                g(p.s),
                g(p.dk)
            )));
        }
        if p.g1 >= p.ds / 2.0 {
            return Err(PartError::invalid("The undercut under the head is deeper than the shoulder"));
        }
        if p.g2 + 2.0 * p.r1 >= p.l {
            return Err(PartError::invalid(format!(
                "A {} mm shoulder is too short for its undercut and thread relief",
                g(p.l)
            )));
        }
        // The thread relief is turned 0.6 mm below the thread's nominal radius.
        if p.d / 2.0 <= 0.6 {
            return Err(PartError::invalid(format!("A {} mm thread is too small for a thread relief", g(p.d))));
        }
        if p.chamf >= p.b || p.chamf * 0.577 >= p.d / 2.0 {
            return Err(PartError::invalid(format!("A {} mm chamfer consumes the thread end", g(p.chamf))));
        }
        Ok(p)
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![
            Figure { label: "Overall length", value: self.k + self.l + self.b, unit: "mm" },
            Figure { label: "Length under head", value: self.l + self.b, unit: "mm" },
        ]
    }

    /// Head above the XY plane, shoulder then thread below it. Turned as one
    /// half-section, then the hex socket is cut into the head.
    pub fn build(&self) -> Result<Shape, PartError> {
        let p = self;
        let section = [
            DVec2::new(0.0, p.k),
            DVec2::new(p.dk / 2.0, p.k),
            DVec2::new(p.dk / 2.0, 0.0),
            // Undercut where the shoulder meets the head.
            DVec2::new(p.ds / 2.0 - p.g1, 0.0),
            DVec2::new(p.ds / 2.0 - p.g1, -p.r1),
            DVec2::new(p.ds / 2.0, -2.0 * p.r1),
            // Shoulder, then the relief groove before the thread.
            DVec2::new(p.ds / 2.0, -p.l + p.g2),
            DVec2::new(p.d / 2.0 - 0.6, -p.l + p.g2),
            DVec2::new(p.d / 2.0 - 0.6, -p.l),
            DVec2::new(p.d / 2.0, -p.l),
            // Thread, with its end chamfer.
            DVec2::new(p.d / 2.0, -p.l - p.b + p.chamf),
            DVec2::new(p.d / 2.0 - p.chamf * 0.577, -p.l - p.b),
            DVec2::new(0.0, -p.l - p.b),
        ];
        let body = Section::polygon(&section).revolve("Shoulder screw")?;
        let socket = geom::hex_prism(p.s, p.k - p.t, p.t + EPS)?;
        Ok(geom::subtract(&body, &socket).clean())
    }
}

#[derive(Debug, Clone, Serialize)]
pub struct SpacerParams {
    pub inner_diameter: f64,
    pub outer_diameter: f64,
    pub thickness: f64,
}

impl SpacerParams {
    pub fn derive(inner_diameter: f64, outer_diameter: f64, thickness: f64) -> Result<Self, PartError> {
        if inner_diameter >= outer_diameter {
            return Err(PartError::invalid(format!(
                "Outer diameter {} must be larger than the inner diameter {}",
                g(outer_diameter),
                g(inner_diameter)
            )));
        }
        Ok(Self { inner_diameter, outer_diameter, thickness })
    }

    pub fn figures(&self) -> Vec<Figure> {
        vec![Figure { label: "Wall", value: (self.outer_diameter - self.inner_diameter) / 2.0, unit: "mm" }]
    }

    pub fn build(&self) -> Result<Shape, PartError> {
        let disc = geom::cylinder_z(self.outer_diameter / 2.0, 0.0, self.thickness);
        let bore = geom::cylinder_z(self.inner_diameter / 2.0, -EPS, self.thickness + 2.0 * EPS);
        Ok(geom::subtract(&disc, &bore).clean())
    }
}
