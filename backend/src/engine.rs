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
            Part::Sprocket(p) => p.build(),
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
    Ok(Model { step: read(&step_path, "STEP")?, stl: read(&stl_path, "STL")? })
}
