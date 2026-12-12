//! Turns a resolved part into files: the exact B-rep as STEP and a mesh as STL.

use std::fs;
use std::sync::Mutex;

use opencascade::primitives::Shape;

use crate::catalog::Part;
use crate::error::PartError;

/// Chord tolerance of the STL mesh, in mm. Fine enough for involute flanks,
/// coarse enough that a 100-tooth gear stays a small download.
const STL_TOLERANCE: f64 = 0.02;

/// OpenCascade's STEP writer keeps process-wide state, so kernel work is done
/// by one thread at a time. To use more cores, run more processes.
static KERNEL: Mutex<()> = Mutex::new(());

#[derive(Debug, Clone)]
pub struct Model {
    pub step: Vec<u8>,
    pub stl: Vec<u8>,
}

impl Part {
    pub fn build(&self) -> Result<Shape, PartError> {
        match self {
            Part::SpurGear(p) => p.build(),
            Part::HelicalGear(p) => p.build(),
            Part::Sprocket(p) => p.build(),
            Part::TimingPulley(p) => p.build(),
            Part::VBeltPulley(p) => p.build(),
            Part::HexBolt(p) => p.build(),
            Part::SocketScrew(p) => p.build(),
            Part::ShoulderScrew(p) => p.build(),
            Part::Spacer(p) => p.build(),
            Part::FlangedShaft(p) => p.build(),
            Part::SteppedShaft(p) => p.build(),
            Part::BallBearing(p) => p.build(),
            Part::Flange(p) => p.build(),
            Part::PillowBlock(p) => p.build(),
            Part::LBracket(p) => p.build(),
            Part::Housing(p) => p.build(),
            Part::Herringbone(p) => p.build(),
            Part::Rack(p) => p.build(),
            Part::InternalGear(p) => p.build(),
            Part::BevelGear(p) => p.build(),
            Part::Worm(p) => p.build(),
            Part::WormWheel(p) => p.build(),
            Part::FlatPulley(p) => p.build(),
            Part::IdlerPulley(p) => p.build(),
            Part::ShaftCollar(p) => p.build(),
            Part::RigidCoupling(p) => p.build(),
            Part::JawCoupling(p) => p.build(),
            Part::Bushing(p) => p.build(),
            Part::ParallelKey(p) => p.build(),
            Part::SplinedShaft(p) => p.build(),
            Part::Nut(p) => p.build(),
            Part::TNut(p) => p.build(),
            Part::Washer(p) => p.build(),
            Part::HeadScrew(p) => p.build(),
            Part::SetScrew(p) => p.build(),
            Part::Rod(p) => p.build(),
            Part::EyeBolt(p) => p.build(),
            Part::Circlip(p) => p.build(),
            Part::Standoff(p) => p.build(),
            Part::MountingPlate(p) => p.build(),
            Part::CornerPlate(p) => p.build(),
            Part::TPlate(p) => p.build(),
            Part::UBracket(p) => p.build(),
            Part::ZBracket(p) => p.build(),
            Part::GussetBracket(p) => p.build(),
            Part::MotorPlate(p) => p.build(),
            Part::MotorBracket(p) => p.build(),
            Part::ShaftSupport(p) => p.build(),
            Part::PipeClamp(p) => p.build(),
            Part::ProjectBox(p) => p.build(),
            Part::BoxLid(p) => p.build(),
            Part::PullHandle(p) => p.build(),
            Part::HingeLeaf(p) => p.build(),
            Part::TubeEndCap(p) => p.build(),
            Part::BumperFoot(p) => p.build(),
        }
    }
}

pub fn generate(part: &Part) -> Result<Model, PartError> {
    let _kernel = KERNEL.lock().unwrap_or_else(|poisoned| poisoned.into_inner());

    let shape = part.build()?;

    let dir = tempfile::tempdir().map_err(|e| PartError::geometry(format!("No scratch folder: {e}")))?;
    let step_path = dir.path().join("model.step");
    let stl_path = dir.path().join("model.stl");

    shape
        .write_step(&step_path)
        .map_err(|e| PartError::geometry(format!("STEP export failed: {e}")))?;
    shape
        .write_stl_with_tolerance(&stl_path, STL_TOLERANCE)
        .map_err(|e| PartError::geometry(format!("STL export failed: {e}")))?;

    let read = |path: &std::path::Path, what: &str| {
        fs::read(path).map_err(|e| PartError::geometry(format!("{what} export left no file: {e}")))
    };
    Ok(Model { step: read(&step_path, "STEP")?, stl: binary_stl(read(&stl_path, "STL")?) })
}

/// The kernel writes STL as text, around 200 bytes a triangle. The binary
/// form is 50, and every slicer and viewer reads it, so that is what is
/// served. Anything that does not parse as text STL is passed through as is.
fn binary_stl(ascii: Vec<u8>) -> Vec<u8> {
    let Ok(text) = std::str::from_utf8(&ascii) else { return ascii };
    if !text.starts_with("solid") {
        return ascii;
    }

    let mut triangles: Vec<[f32; 12]> = Vec::new();
    let mut current = [0.0f32; 12];
    let mut filled = 0;
    for line in text.lines() {
        let mut words = line.split_ascii_whitespace();
        let offset = match words.next() {
            Some("facet") => {
                filled = 0;
                words.next(); // "normal"
                0
            }
            Some("vertex") if filled < 3 => {
                filled += 1;
                filled * 3
            }
            _ => continue,
        };
        for slot in 0..3 {
            let Some(value) = words.next().and_then(|word| word.parse::<f32>().ok()) else { return ascii };
            current[offset + slot] = value;
        }
        if offset == 9 {
            triangles.push(current);
        }
    }
    if triangles.is_empty() {
        return ascii;
    }

    let mut binary = Vec::with_capacity(84 + triangles.len() * 50);
    binary.extend_from_slice(&[0u8; 80]);
    binary.extend_from_slice(&(triangles.len() as u32).to_le_bytes());
    for triangle in &triangles {
        for value in triangle {
            binary.extend_from_slice(&value.to_le_bytes());
        }
        binary.extend_from_slice(&[0u8; 2]);
    }
    binary
}
