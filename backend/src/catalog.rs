//! The catalog: what each part is called, which parameters it takes, and how
//! a request's raw values become a fully resolved, validated part.
//!
//! This is the single source of truth the API serves to the web configurator,
//! so adding a part here is all the front end needs.

use serde::Serialize;
use serde_json::{Map, Value};

use crate::error::PartError;
use crate::parts::bearing::BallBearingParams;
use crate::parts::enclosures::{HousingParams, LBracketParams};
use crate::parts::fasteners::{HexBoltParams, ShoulderScrewParams, SocketScrewParams, SpacerParams};
use crate::parts::fittings::{
    BushingParams, JawCouplingParams, ParallelKeyParams, RigidCouplingParams, ShaftCollarParams,
};
use crate::parts::flanges::{FlangeParams, PillowBlockParams};
use crate::parts::gears::{BevelGearParams, InternalGearParams, RackParams};
use crate::parts::brackets::{
    BoxLidParams, BumperFootParams, CornerPlateParams, GussetBracketParams, HingeLeafParams, MotorBracketParams,
    MotorPlateParams, MountingPlateParams, PipeClampParams, ProjectBoxParams, PullHandleParams, ShaftSupportParams,
    TPlateParams, TubeEndCapParams, UBracketParams, ZBracketParams,
};
use crate::parts::hardware::{
    CirclipParams, EyeBoltParams, HeadScrewParams, NutParams, RodParams, SetScrewParams, StandoffParams, TNutParams,
    WasherParams,
};
use crate::parts::helical_gear::HelicalGearParams;
use crate::parts::pulleys::{FlatPulleyParams, IdlerPulleyParams, TimingPulleyParams, VBeltPulleyParams};
use crate::parts::shafts::{FlangedShaftParams, SplinedShaftParams, SteppedShaftParams, MAX_SHAFT_STEPS};
use crate::parts::sprocket::SprocketParams;
use crate::parts::spur_gear::SpurGearParams;
use crate::parts::worm::{WormParams, WormWheelParams};
use crate::standards::{self, g};

#[derive(Debug, Clone, Serialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum ParamKind {
    Number { min: Option<f64>, max: Option<f64> },
    Integer { min: i64, max: i64 },
    Choice { options: Vec<&'static str> },
}

#[derive(Debug, Clone, Serialize)]
pub struct ParamSpec {
    pub key: &'static str,
    pub label: &'static str,
    pub unit: &'static str,
    pub default: Value,
    #[serde(flatten)]
    pub kind: ParamKind,
}

#[derive(Debug, Clone, Serialize)]
pub struct PartSpec {
    pub id: &'static str,
    pub label: &'static str,
    pub category: &'static str,
    pub standard: &'static str,
    pub params: Vec<ParamSpec>,
}

fn number(key: &'static str, label: &'static str, unit: &'static str, default: f64, min: Option<f64>, max: Option<f64>) -> ParamSpec {
    ParamSpec { key, label, unit, default: Value::from(default), kind: ParamKind::Number { min, max } }
}

/// A length in millimetres that must be positive.
fn length(key: &'static str, label: &'static str, default: f64) -> ParamSpec {
    number(key, label, "mm", default, Some(0.01), Some(10000.0))
}

fn integer(key: &'static str, label: &'static str, default: i64, min: i64, max: i64) -> ParamSpec {
    ParamSpec { key, label, unit: "", default: Value::from(default), kind: ParamKind::Integer { min, max } }
}

fn choice(key: &'static str, label: &'static str, default: &'static str, options: Vec<&'static str>) -> ParamSpec {
    ParamSpec { key, label, unit: "", default: Value::from(default), kind: ParamKind::Choice { options } }
}

pub fn catalog() -> Vec<PartSpec> {
    const GEARS: &str = "Gears & drives";
    const FASTENERS: &str = "Fasteners";
    const SHAFTS: &str = "Shafts & bearings";
    const BRACKETS: &str = "Brackets & plates";
    const ENCLOSURES: &str = "Enclosures & hardware";
    const FITTINGS: &str = "Couplings & shaft fittings";

    let mut shaft_steps = Vec::new();
    for (index, (diameter, step_length)) in
        [(20.0, 30.0), (25.0, 45.0), (20.0, 30.0), (0.0, 0.0), (0.0, 0.0)].into_iter().enumerate()
    {
        const DIAMETERS: [(&str, &str); MAX_SHAFT_STEPS] = [
            ("step1_diameter", "Step 1 diameter"),
            ("step2_diameter", "Step 2 diameter (0 = unused)"),
            ("step3_diameter", "Step 3 diameter (0 = unused)"),
            ("step4_diameter", "Step 4 diameter (0 = unused)"),
            ("step5_diameter", "Step 5 diameter (0 = unused)"),
        ];
        const LENGTHS: [(&str, &str); MAX_SHAFT_STEPS] = [
            ("step1_length", "Step 1 length"),
            ("step2_length", "Step 2 length"),
            ("step3_length", "Step 3 length"),
            ("step4_length", "Step 4 length"),
            ("step5_length", "Step 5 length"),
        ];
        shaft_steps.push(number(DIAMETERS[index].0, DIAMETERS[index].1, "mm", diameter, Some(0.0), Some(10000.0)));
        shaft_steps.push(number(LENGTHS[index].0, LENGTHS[index].1, "mm", step_length, Some(0.0), Some(10000.0)));
    }
    shaft_steps.extend([
        choice("transition_style", "Shoulder relief", "fillet", vec!["fillet", "chamfer"]),
        length("transition_size", "Shoulder relief size", 1.0),
        length("end_chamfer", "End chamfer", 1.0),
        integer("keyway_step", "Keyway on step (0 = none)", 2, 0, 5),
        number("keyway_length", "Keyway length", "mm", 30.0, Some(0.0), Some(10000.0)),
        integer("circlip_step", "Retaining ring groove on step (0 = none)", 1, 0, 5),
        choice("centre_holes", "Centre holes", "yes", vec!["yes", "no"]),
    ]);

    vec![
        PartSpec {
            id: "spur_gear",
            label: "Involute spur gear",
            category: GEARS,
            standard: "ISO 53",
            params: vec![
                number("module", "Module (tooth size)", "mm", 2.0, Some(0.1), None),
                integer("num_teeth", "Number of teeth", 24, 6, 200),
                number("face_width", "Face width", "mm", 10.0, Some(0.1), None),
                number("bore_diameter", "Bore diameter", "mm", 10.0, Some(0.1), None),
                number("hub_diameter", "Hub diameter (0 = none)", "mm", 20.0, Some(0.0), None),
                number("hub_length", "Hub protrusion", "mm", 8.0, Some(0.0), None),
                number("pressure_angle", "Pressure angle", "deg", 20.0, Some(10.0), Some(30.0)),
                number("profile_shift", "Profile shift x (modules)", "", 0.0, Some(-1.0), Some(1.0)),
                integer("lightening_holes", "Lightening holes (0 = none)", 0, 0, 24),
            ],
        },
        PartSpec {
            id: "helical_gear",
            label: "Involute helical gear",
            category: GEARS,
            standard: "ISO 53",
            params: vec![
                number("normal_module", "Normal module", "mm", 2.0, Some(0.1), None),
                integer("num_teeth", "Number of teeth", 24, 6, 200),
                number("helix_angle", "Helix angle", "deg", 20.0, Some(0.0), Some(44.0)),
                choice("hand", "Hand", "right", vec!["right", "left"]),
                number("face_width", "Face width", "mm", 20.0, Some(0.1), None),
                number("bore_diameter", "Bore diameter", "mm", 12.0, Some(0.1), None),
                number("hub_diameter", "Hub diameter (0 = none)", "mm", 24.0, Some(0.0), None),
                number("hub_length", "Hub protrusion", "mm", 8.0, Some(0.0), None),
                number("pressure_angle", "Normal pressure angle", "deg", 20.0, Some(10.0), Some(30.0)),
                number("profile_shift", "Profile shift x (modules)", "", 0.0, Some(-1.0), Some(1.0)),
                integer("lightening_holes", "Lightening holes (0 = none)", 0, 0, 24),
            ],
        },
        PartSpec {
            id: "sprocket",
            label: "Roller chain sprocket",
            category: GEARS,
            standard: "ISO 606",
            params: vec![
                choice("chain", "Chain size", "08B", standards::chain_sizes()),
                integer("teeth", "Number of teeth", 19, 7, 240),
                integer("strands", "Strands (1 = simplex, 2 = duplex)", 1, 1, 2),
                number("bore_diameter", "Bore diameter", "mm", 20.0, Some(0.1), None),
                number("hub_diameter", "Hub diameter (0 = none)", "mm", 40.0, Some(0.0), None),
                number("hub_length", "Hub protrusion", "mm", 15.0, Some(0.0), None),
            ],
        },
        PartSpec {
            id: "timing_pulley",
            label: "Timing belt pulley",
            category: GEARS,
            standard: "HTD / GT / T",
            params: vec![
                choice("profile", "Belt profile", "HTD5M", standards::belt_profiles()),
                integer("teeth", "Number of teeth", 20, 6, 200),
                length("belt_width", "Belt width", 15.0),
                number("bore_diameter", "Bore diameter", "mm", 8.0, Some(0.1), None),
                number("hub_diameter", "Hub diameter (0 = none)", "mm", 22.0, Some(0.0), None),
                number("hub_length", "Hub protrusion", "mm", 10.0, Some(0.0), None),
                choice("flange_style", "Flanges", "both", vec!["both", "one", "none"]),
            ],
        },
        PartSpec {
            id: "v_belt_pulley",
            label: "V-belt pulley",
            category: GEARS,
            standard: "ISO 4183",
            params: vec![
                choice("profile", "Belt section", "SPA", standards::v_belt_profiles()),
                length("datum_diameter", "Datum diameter", 100.0),
                integer("grooves", "Number of grooves", 2, 1, 12),
                number("bore_diameter", "Bore diameter", "mm", 20.0, Some(0.1), None),
                number("hub_diameter", "Hub diameter (0 = none)", "mm", 40.0, Some(0.0), None),
                number("hub_length", "Hub protrusion", "mm", 10.0, Some(0.0), None),
            ],
        },
        PartSpec {
            id: "hex_bolt",
            label: "Hex bolt",
            category: FASTENERS,
            standard: "ISO 4014",
            params: vec![
                choice("thread_size", "Thread size", "M8", standards::hex_bolt_sizes()),
                length("bolt_length", "Length under head", 30.0),
            ],
        },
        PartSpec {
            id: "socket_screw",
            label: "Socket head cap screw",
            category: FASTENERS,
            standard: "DIN 912",
            params: vec![
                choice("thread_size", "Thread size", "M8", standards::socket_screw_sizes()),
                length("screw_length", "Length under head", 30.0),
            ],
        },
        PartSpec {
            id: "precision_shoulder_screw",
            label: "Precision shoulder screw",
            category: FASTENERS,
            standard: "ISO 7379",
            params: vec![
                length("d", "Thread diameter d", 6.0),
                length("b", "Thread length b", 11.0),
                length("ds", "Shoulder diameter ds", 8.0),
                length("l", "Shoulder length l", 20.0),
                length("dk", "Head diameter dk", 13.0),
                length("k", "Head height k", 5.5),
                length("s", "Hex socket across flats s", 4.0),
                length("t", "Socket depth t", 2.5),
                length("r1", "Undercut radius r1", 0.25),
                length("g1", "Undercut depth g1", 0.5),
                length("g2", "Thread relief width g2", 1.5),
                length("chamf", "Thread end chamfer", 0.75),
            ],
        },
        PartSpec {
            id: "spacer",
            label: "Spacer / washer",
            category: FASTENERS,
            standard: "",
            params: vec![
                length("inner_diameter", "Inner diameter", 8.4),
                length("outer_diameter", "Outer diameter", 16.0),
                length("thickness", "Thickness", 1.6),
            ],
        },
        PartSpec {
            id: "flanged_shaft",
            label: "Shaft with flange",
            category: SHAFTS,
            standard: "",
            params: vec![
                length("flange_radius", "Flange radius", 20.0),
                length("shaft_radius", "Shaft radius", 8.0),
                length("shaft_height", "Shaft height", 60.0),
            ],
        },
        PartSpec {
            id: "stepped_shaft",
            label: "Stepped shaft",
            category: SHAFTS,
            standard: "DIN 6885 / DIN 471",
            params: shaft_steps,
        },
        PartSpec {
            id: "ball_bearing",
            label: "Deep groove ball bearing",
            category: SHAFTS,
            standard: "DIN 625",
            params: vec![
                choice("designation", "Designation", "6205", standards::bearing_sizes()),
                choice("shields", "Shields", "open", vec!["open", "zz", "2rs"]),
                number("clearance", "Raceway clearance", "mm", 0.0, Some(0.0), Some(2.0)),
            ],
        },
        PartSpec {
            id: "flange",
            label: "Circular flange",
            category: SHAFTS,
            standard: "",
            params: vec![
                length("outer_diameter", "Outer diameter", 100.0),
                length("bore_diameter", "Bore diameter", 40.0),
                length("thickness", "Thickness", 10.0),
                length("bolt_circle_diameter", "Bolt circle diameter", 75.0),
                length("bolt_hole_diameter", "Bolt hole diameter", 9.0),
                integer("num_bolts", "Number of bolts", 4, 1, 100),
            ],
        },
        PartSpec {
            id: "pillow_block",
            label: "Pillow block housing",
            category: SHAFTS,
            standard: "",
            params: vec![
                length("bore_diameter", "Bearing seat diameter", 52.0),
                length("boss_diameter", "Boss diameter", 78.0),
                length("center_height", "Centre height", 48.0),
                length("housing_width", "Housing width", 34.0),
                length("base_length", "Base length", 130.0),
                length("base_thickness", "Base thickness", 15.0),
                length("pillar_width", "Pillar width", 56.0),
                length("bolt_hole_diameter", "Bolt hole diameter", 13.0),
                length("bolt_spacing", "Bolt spacing", 95.0),
                length("bolt_slot_length", "Bolt slot length", 18.0),
            ],
        },
        PartSpec {
            id: "l_bracket",
            label: "L-bracket",
            category: BRACKETS,
            standard: "",
            params: vec![
                length("length", "Base leg length", 60.0),
                length("width", "Width", 40.0),
                length("height", "Upright leg height", 60.0),
                length("thickness", "Thickness", 5.0),
            ],
        },
        PartSpec {
            id: "housing",
            label: "Box housing",
            category: ENCLOSURES,
            standard: "",
            params: vec![
                length("outer_length", "Outer length", 80.0),
                length("outer_width", "Outer width", 60.0),
                length("total_height", "Total height", 40.0),
                length("wall_thickness", "Wall thickness", 4.0),
            ],
        },
        PartSpec {
            id: "herringbone_gear",
            label: "Herringbone gear",
            category: GEARS,
            standard: "ISO 53",
            params: vec![
                number("normal_module", "Normal module", "mm", 2.0, Some(0.1), None),
                integer("num_teeth", "Number of teeth", 24, 6, 200),
                number("helix_angle", "Helix angle", "deg", 25.0, Some(1.0), Some(44.0)),
                number("face_width", "Face width", "mm", 24.0, Some(0.1), None),
                number("centre_groove", "Centre groove width", "mm", 2.0, Some(0.2), Some(1000.0)),
                number("bore_diameter", "Bore diameter", "mm", 12.0, Some(0.1), None),
                number("hub_diameter", "Hub diameter (0 = none)", "mm", 24.0, Some(0.0), None),
                number("hub_length", "Hub protrusion", "mm", 8.0, Some(0.0), None),
                number("pressure_angle", "Normal pressure angle", "deg", 20.0, Some(10.0), Some(30.0)),
                number("profile_shift", "Profile shift x (modules)", "", 0.0, Some(-1.0), Some(1.0)),
                integer("lightening_holes", "Lightening holes (0 = none)", 0, 0, 24),
            ],
        },
        PartSpec {
            id: "rack",
            label: "Gear rack",
            category: GEARS,
            standard: "ISO 53",
            params: vec![
                number("module", "Module (tooth size)", "mm", 2.0, Some(0.1), None),
                integer("num_teeth", "Number of teeth", 10, 2, 500),
                length("face_width", "Face width", 15.0),
                length("height", "Height over the teeth", 20.0),
                number("pressure_angle", "Pressure angle", "deg", 20.0, Some(10.0), Some(30.0)),
            ],
        },
        PartSpec {
            id: "internal_gear",
            label: "Internal ring gear",
            category: GEARS,
            standard: "ISO 53",
            params: vec![
                number("module", "Module (tooth size)", "mm", 2.0, Some(0.1), None),
                integer("num_teeth", "Number of teeth", 40, 16, 300),
                length("face_width", "Face width", 10.0),
                length("outer_diameter", "Outer diameter", 100.0),
                number("pressure_angle", "Pressure angle", "deg", 20.0, Some(10.0), Some(30.0)),
            ],
        },
        PartSpec {
            id: "bevel_gear",
            label: "Straight bevel gear",
            category: GEARS,
            standard: "90 deg shafts",
            params: vec![
                number("module", "Module at the large end", "mm", 2.0, Some(0.1), None),
                integer("num_teeth", "Number of teeth", 20, 10, 200),
                integer("mate_teeth", "Teeth on the mating gear", 20, 10, 200),
                length("face_width", "Face width", 8.0),
                number("bore_diameter", "Bore diameter", "mm", 8.0, Some(0.1), None),
                number("hub_diameter", "Hub diameter (0 = none)", "mm", 18.0, Some(0.0), None),
                number("hub_length", "Hub length", "mm", 8.0, Some(0.0), None),
                number("pressure_angle", "Pressure angle", "deg", 20.0, Some(10.0), Some(30.0)),
            ],
        },
        PartSpec {
            id: "worm",
            label: "Worm",
            category: GEARS,
            standard: "DIN 3975 ZA",
            params: vec![
                number("module", "Axial module", "mm", 2.0, Some(0.1), None),
                integer("starts", "Number of starts", 1, 1, 4),
                length("pitch_diameter", "Pitch diameter", 20.0),
                length("length", "Length", 40.0),
                number("bore_diameter", "Bore diameter (0 = solid)", "mm", 8.0, Some(0.0), None),
                choice("hand", "Hand", "right", vec!["right", "left"]),
                number("pressure_angle", "Axial pressure angle", "deg", 20.0, Some(10.0), Some(30.0)),
            ],
        },
        PartSpec {
            id: "worm_wheel",
            label: "Worm wheel",
            category: GEARS,
            standard: "DIN 3975",
            params: vec![
                number("module", "Module", "mm", 2.0, Some(0.1), None),
                integer("num_teeth", "Number of teeth", 30, 17, 200),
                integer("worm_starts", "Starts on the worm", 1, 1, 4),
                length("worm_pitch_diameter", "Worm pitch diameter", 20.0),
                length("face_width", "Face width", 14.0),
                number("bore_diameter", "Bore diameter", "mm", 10.0, Some(0.1), None),
                number("hub_diameter", "Hub diameter (0 = none)", "mm", 24.0, Some(0.0), None),
                number("hub_length", "Hub protrusion", "mm", 8.0, Some(0.0), None),
                choice("hand", "Hand", "right", vec!["right", "left"]),
                number("pressure_angle", "Pressure angle", "deg", 20.0, Some(10.0), Some(30.0)),
            ],
        },
        PartSpec {
            id: "flat_pulley",
            label: "Flat belt pulley",
            category: GEARS,
            standard: "Crowned",
            params: vec![
                length("diameter", "Diameter", 100.0),
                length("face_width", "Face width", 30.0),
                number("crown_height", "Crown height (0 = flat)", "mm", 0.5, Some(0.0), Some(100.0)),
                number("bore_diameter", "Bore diameter", "mm", 20.0, Some(0.1), None),
                number("hub_diameter", "Hub diameter (0 = none)", "mm", 40.0, Some(0.0), None),
                number("hub_length", "Hub protrusion", "mm", 10.0, Some(0.0), None),
            ],
        },
        PartSpec {
            id: "idler_pulley",
            label: "Idler pulley",
            category: GEARS,
            standard: "Bearing seat",
            params: vec![
                length("outer_diameter", "Running diameter", 30.0),
                length("belt_width", "Belt width", 12.0),
                number("flange_diameter", "Flange diameter (0 = none)", "mm", 36.0, Some(0.0), Some(10000.0)),
                length("flange_thickness", "Flange thickness", 1.5),
                length("bearing_diameter", "Bearing outside diameter", 22.0),
                length("bearing_width", "Bearing width", 7.0),
                length("bore_diameter", "Through bore", 14.0),
            ],
        },
        PartSpec {
            id: "shaft_collar",
            label: "Shaft collar",
            category: FITTINGS,
            standard: "DIN 705",
            params: vec![
                length("bore_diameter", "Bore diameter", 20.0),
                length("outer_diameter", "Outer diameter", 40.0),
                length("width", "Width", 14.0),
                choice("style", "Style", "set screw", vec!["set screw", "clamp"]),
                choice("screw_size", "Screw size", "M6", standards::SET_SCREW_SIZES[1..].to_vec()),
            ],
        },
        PartSpec {
            id: "rigid_coupling",
            label: "Rigid sleeve coupling",
            category: FITTINGS,
            standard: "DIN 6885",
            params: vec![
                length("bore_1", "First bore", 20.0),
                length("bore_2", "Second bore", 20.0),
                length("outer_diameter", "Outer diameter", 40.0),
                length("length", "Length", 60.0),
                choice("set_screw", "Set screws", "M6", standards::SET_SCREW_SIZES.to_vec()),
            ],
        },
        PartSpec {
            id: "jaw_coupling",
            label: "Jaw coupling hub",
            category: FITTINGS,
            standard: "Spider type",
            params: vec![
                length("outer_diameter", "Outer diameter", 40.0),
                length("bore_diameter", "Bore diameter", 14.0),
                length("body_length", "Hub body length", 20.0),
                integer("jaws", "Number of jaws", 3, 2, 8),
                length("jaw_height", "Jaw height", 12.0),
                length("jaw_inner_diameter", "Jaw inner diameter", 20.0),
                choice("set_screw", "Set screw", "M5", standards::SET_SCREW_SIZES.to_vec()),
            ],
        },
        PartSpec {
            id: "bushing",
            label: "Bushing",
            category: FITTINGS,
            standard: "",
            params: vec![
                length("inner_diameter", "Inner diameter", 10.0),
                length("outer_diameter", "Outer diameter", 14.0),
                length("length", "Length", 15.0),
                number("flange_diameter", "Flange diameter (0 = none)", "mm", 18.0, Some(0.0), Some(10000.0)),
                length("flange_thickness", "Flange thickness", 2.0),
            ],
        },
        PartSpec {
            id: "parallel_key",
            label: "Parallel key",
            category: FITTINGS,
            standard: "DIN 6885",
            params: vec![
                length("shaft_diameter", "For shaft diameter", 25.0),
                length("length", "Length", 32.0),
                choice("form", "Form", "A", vec!["A", "B"]),
            ],
        },
        PartSpec {
            id: "splined_shaft",
            label: "Splined shaft",
            category: SHAFTS,
            standard: "ISO 14",
            params: vec![
                choice("spline", "Spline N x d x D", "6x26x30", standards::spline_sizes()),
                length("spline_length", "Spline length", 40.0),
                number("shank_diameter", "Shank diameter (0 = none)", "mm", 26.0, Some(0.0), Some(10000.0)),
                number("shank_length", "Shank length (0 = none)", "mm", 40.0, Some(0.0), Some(10000.0)),
            ],
        },
        PartSpec {
            id: "hex_nut",
            label: "Hex nut",
            category: FASTENERS,
            standard: "ISO 4032",
            params: vec![
                choice("thread_size", "Thread size", "M8", standards::hex_nut_sizes()),
            ],
        },
        PartSpec {
            id: "nyloc_nut",
            label: "Nylon insert lock nut",
            category: FASTENERS,
            standard: "DIN 985",
            params: vec![
                choice("thread_size", "Thread size", "M8", standards::nyloc_nut_sizes()),
            ],
        },
        PartSpec {
            id: "flange_nut",
            label: "Flange nut",
            category: FASTENERS,
            standard: "DIN 6923",
            params: vec![
                choice("thread_size", "Thread size", "M8", standards::flange_nut_sizes()),
            ],
        },
        PartSpec {
            id: "square_nut",
            label: "Square nut",
            category: FASTENERS,
            standard: "DIN 562",
            params: vec![
                choice("thread_size", "Thread size", "M5", standards::square_nut_sizes()),
            ],
        },
        PartSpec {
            id: "t_nut",
            label: "T-slot nut",
            category: FASTENERS,
            standard: "DIN 508",
            params: vec![
                choice("thread_size", "Thread size", "M6", standards::thread_sizes()),
                length("neck_width", "Neck width", 7.7),
                length("flange_width", "Flange width", 13.0),
                length("length", "Length", 13.0),
                length("height", "Overall height", 10.0),
                length("flange_height", "Flange height", 6.0),
            ],
        },
        PartSpec {
            id: "washer",
            label: "Plain washer",
            category: FASTENERS,
            standard: "ISO 7089",
            params: vec![
                choice("thread_size", "Thread size", "M8", standards::plain_washer_sizes()),
            ],
        },
        PartSpec {
            id: "spring_washer",
            label: "Spring lock washer",
            category: FASTENERS,
            standard: "DIN 127",
            params: vec![
                choice("thread_size", "Thread size", "M8", standards::spring_washer_sizes()),
            ],
        },
        PartSpec {
            id: "countersunk_screw",
            label: "Countersunk socket screw",
            category: FASTENERS,
            standard: "ISO 10642",
            params: vec![
                choice("thread_size", "Thread size", "M6", standards::countersunk_screw_sizes()),
                length("length", "Overall length", 20.0),
            ],
        },
        PartSpec {
            id: "button_screw",
            label: "Button head socket screw",
            category: FASTENERS,
            standard: "ISO 7380",
            params: vec![
                choice("thread_size", "Thread size", "M6", standards::button_screw_sizes()),
                length("length", "Length under head", 16.0),
            ],
        },
        PartSpec {
            id: "set_screw",
            label: "Socket set screw",
            category: FASTENERS,
            standard: "ISO 4026",
            params: vec![
                choice("thread_size", "Thread size", "M6", standards::set_screw_sizes()),
                length("length", "Length", 10.0),
            ],
        },
        PartSpec {
            id: "threaded_rod",
            label: "Threaded rod",
            category: FASTENERS,
            standard: "DIN 976",
            params: vec![
                choice("thread_size", "Thread size", "M8", standards::thread_sizes()),
                length("length", "Length", 100.0),
            ],
        },
        PartSpec {
            id: "eye_bolt",
            label: "Eye bolt",
            category: FASTENERS,
            standard: "Collar type",
            params: vec![
                choice("thread_size", "Thread size", "M8", standards::thread_sizes()),
                length("shank_length", "Thread length", 20.0),
                length("eye_inner_diameter", "Eye inside diameter", 20.0),
                length("eye_thickness", "Ring thickness", 8.0),
            ],
        },
        PartSpec {
            id: "dowel_pin",
            label: "Dowel pin",
            category: FASTENERS,
            standard: "ISO 2338",
            params: vec![length("diameter", "Diameter", 6.0), length("length", "Length", 24.0)],
        },
        PartSpec {
            id: "circlip_external",
            label: "Retaining ring for shafts",
            category: FASTENERS,
            standard: "DIN 471",
            params: vec![choice("shaft_diameter", "Shaft diameter", "20", standards::circlip_external_sizes())],
        },
        PartSpec {
            id: "circlip_internal",
            label: "Retaining ring for bores",
            category: FASTENERS,
            standard: "DIN 472",
            params: vec![choice("bore_diameter", "Bore diameter", "25", standards::circlip_internal_sizes())],
        },
        PartSpec {
            id: "standoff",
            label: "Hex standoff",
            category: FASTENERS,
            standard: "Threaded spacer",
            params: vec![
                choice("thread_size", "Thread size", "M3", standards::thread_sizes()),
                length("across_flats", "Across flats", 5.5),
                length("length", "Body length", 15.0),
                choice("style", "Ends", "female-female", vec!["female-female", "male-female"]),
                length("stud_length", "Stud length", 6.0),
            ],
        },
        PartSpec {
            id: "mounting_plate",
            label: "Mounting plate",
            category: BRACKETS,
            standard: "",
            params: vec![
                length("length", "Length", 100.0),
                length("width", "Width", 60.0),
                length("thickness", "Thickness", 5.0),
                number("corner_radius", "Corner radius", "mm", 5.0, Some(0.0), Some(5000.0)),
                length("hole_diameter", "Hole diameter", 5.5),
                integer("holes_along_length", "Holes along the length", 3, 1, 12),
                integer("holes_along_width", "Holes along the width", 2, 1, 12),
                length("edge_distance", "Hole centre to edge", 10.0),
            ],
        },
        PartSpec {
            id: "corner_plate",
            label: "Flat corner plate",
            category: BRACKETS,
            standard: "",
            params: vec![
                length("leg_length", "Leg length", 80.0),
                length("leg_width", "Leg width", 25.0),
                length("thickness", "Thickness", 4.0),
                length("hole_diameter", "Hole diameter", 5.5),
                integer("holes_per_leg", "Holes per leg", 2, 1, 6),
            ],
        },
        PartSpec {
            id: "t_plate",
            label: "Flat T plate",
            category: BRACKETS,
            standard: "",
            params: vec![
                length("bar_length", "Bar length", 100.0),
                length("stem_length", "Stem length", 60.0),
                length("width", "Strip width", 25.0),
                length("thickness", "Thickness", 4.0),
                length("hole_diameter", "Hole diameter", 5.5),
            ],
        },
        PartSpec {
            id: "u_bracket",
            label: "U-bracket",
            category: BRACKETS,
            standard: "Clevis",
            params: vec![
                length("inside_width", "Inside width", 40.0),
                length("leg_height", "Leg height", 40.0),
                length("depth", "Depth", 30.0),
                length("thickness", "Thickness", 4.0),
                length("hole_diameter", "Hole diameter", 8.0),
            ],
        },
        PartSpec {
            id: "z_bracket",
            label: "Z-bracket",
            category: BRACKETS,
            standard: "",
            params: vec![
                length("flange_length", "Flange length", 30.0),
                length("height", "Overall height", 30.0),
                length("width", "Width", 30.0),
                length("thickness", "Thickness", 3.0),
                length("hole_diameter", "Hole diameter", 5.5),
            ],
        },
        PartSpec {
            id: "gusset_bracket",
            label: "Ribbed angle bracket",
            category: BRACKETS,
            standard: "",
            params: vec![
                length("leg_length", "Leg length", 50.0),
                length("width", "Width", 40.0),
                length("thickness", "Thickness", 4.0),
                length("rib_thickness", "Rib thickness", 4.0),
                length("hole_diameter", "Hole diameter", 5.5),
            ],
        },
        PartSpec {
            id: "motor_plate",
            label: "Stepper motor plate",
            category: BRACKETS,
            standard: "NEMA ICS 16",
            params: vec![
                choice("frame_size", "Motor frame", "NEMA 17", standards::nema_frame_sizes()),
                length("thickness", "Thickness", 4.0),
                number("margin", "Margin round the motor", "mm", 4.0, Some(0.0), Some(1000.0)),
            ],
        },
        PartSpec {
            id: "motor_bracket",
            label: "Stepper motor bracket",
            category: BRACKETS,
            standard: "NEMA ICS 16",
            params: vec![
                choice("frame_size", "Motor frame", "NEMA 17", standards::nema_frame_sizes()),
                length("thickness", "Thickness", 4.0),
                length("base_depth", "Base depth", 40.0),
                length("slot_width", "Slot width", 5.5),
            ],
        },
        PartSpec {
            id: "shaft_support",
            label: "Shaft support",
            category: BRACKETS,
            standard: "Clamping",
            params: vec![
                length("shaft_diameter", "Shaft diameter", 12.0),
                length("centre_height", "Shaft centre height", 30.0),
                length("width", "Base width", 60.0),
                length("thickness", "Thickness", 14.0),
                length("base_height", "Base height", 8.0),
                length("bolt_hole_diameter", "Bolt hole diameter", 5.5),
            ],
        },
        PartSpec {
            id: "pipe_clamp",
            label: "Pipe saddle clamp",
            category: BRACKETS,
            standard: "",
            params: vec![
                length("pipe_diameter", "Pipe outside diameter", 25.0),
                length("thickness", "Strap thickness", 3.0),
                length("width", "Width", 20.0),
                length("ear_length", "Ear length", 15.0),
                length("hole_diameter", "Hole diameter", 5.5),
            ],
        },
        PartSpec {
            id: "project_box",
            label: "Project box",
            category: ENCLOSURES,
            standard: "Screw bosses",
            params: vec![
                length("length", "Outer length", 100.0),
                length("width", "Outer width", 60.0),
                length("height", "Outer height", 30.0),
                length("wall_thickness", "Wall thickness", 2.5),
                choice("screw_size", "Lid screws", "M3", vec!["M2.5", "M3", "M4", "M5", "M6"]),
            ],
        },
        PartSpec {
            id: "box_lid",
            label: "Project box lid",
            category: ENCLOSURES,
            standard: "Fits the project box",
            params: vec![
                length("length", "Box outer length", 100.0),
                length("width", "Box outer width", 60.0),
                length("thickness", "Lid thickness", 2.5),
                length("wall_thickness", "Box wall thickness", 2.5),
                length("lip_height", "Lip height", 3.0),
                choice("screw_size", "Lid screws", "M3", vec!["M2.5", "M3", "M4", "M5", "M6"]),
            ],
        },
        PartSpec {
            id: "pull_handle",
            label: "Pull handle",
            category: ENCLOSURES,
            standard: "",
            params: vec![
                length("centre_distance", "Hole centre distance", 96.0),
                length("height", "Height", 40.0),
                length("bar_thickness", "Bar thickness", 10.0),
                length("width", "Bar width", 12.0),
                choice("screw_size", "Mounting thread", "M4", vec!["M2.5", "M3", "M4", "M5", "M6"]),
            ],
        },
        PartSpec {
            id: "hinge_leaf",
            label: "Butt hinge leaf",
            category: ENCLOSURES,
            standard: "",
            params: vec![
                length("width", "Hinge height", 60.0),
                length("leaf_length", "Leaf width from the pin", 30.0),
                length("thickness", "Thickness", 2.0),
                length("pin_diameter", "Pin diameter", 4.0),
                integer("knuckles", "Knuckles on the pair", 5, 3, 9),
                choice("leaf", "Leaf", "outer", vec!["outer", "inner"]),
                integer("holes", "Screw holes", 3, 1, 8),
                length("hole_diameter", "Hole diameter", 4.5),
            ],
        },
        PartSpec {
            id: "tube_end_cap",
            label: "Tube end cap",
            category: ENCLOSURES,
            standard: "Round tube",
            params: vec![
                length("tube_outer_diameter", "Tube outside diameter", 25.0),
                length("tube_inner_diameter", "Tube inside diameter", 21.0),
                length("cap_thickness", "Cap thickness", 3.0),
                length("plug_length", "Plug length", 15.0),
                length("plug_wall", "Plug wall", 2.0),
            ],
        },
        PartSpec {
            id: "bumper_foot",
            label: "Screw-on foot",
            category: ENCLOSURES,
            standard: "",
            params: vec![
                length("base_diameter", "Mounting face diameter", 25.0),
                length("floor_diameter", "Floor end diameter", 20.0),
                length("height", "Height", 12.0),
                choice("screw_size", "Screw", "M4", vec!["M2.5", "M3", "M4", "M5", "M6"]),
            ],
        },
    ]
}

pub fn part_spec(id: &str) -> Result<PartSpec, PartError> {
    catalog().into_iter().find(|p| p.id == id).ok_or_else(|| PartError::UnknownPart(id.to_string()))
}

/// A part with every parameter resolved and checked: ready to build.
#[derive(Debug, Clone, Serialize)]
#[serde(untagged)]
pub enum Part {
    SpurGear(SpurGearParams),
    HelicalGear(HelicalGearParams),
    Sprocket(SprocketParams),
    TimingPulley(TimingPulleyParams),
    VBeltPulley(VBeltPulleyParams),
    HexBolt(HexBoltParams),
    SocketScrew(SocketScrewParams),
    ShoulderScrew(ShoulderScrewParams),
    Spacer(SpacerParams),
    FlangedShaft(FlangedShaftParams),
    SteppedShaft(SteppedShaftParams),
    BallBearing(BallBearingParams),
    Flange(FlangeParams),
    PillowBlock(PillowBlockParams),
    LBracket(LBracketParams),
    Housing(HousingParams),
    Herringbone(HelicalGearParams),
    Rack(RackParams),
    InternalGear(InternalGearParams),
    BevelGear(BevelGearParams),
    Worm(WormParams),
    WormWheel(WormWheelParams),
    FlatPulley(FlatPulleyParams),
    IdlerPulley(IdlerPulleyParams),
    ShaftCollar(ShaftCollarParams),
    RigidCoupling(RigidCouplingParams),
    JawCoupling(JawCouplingParams),
    Bushing(BushingParams),
    ParallelKey(ParallelKeyParams),
    SplinedShaft(SplinedShaftParams),
    Nut(NutParams),
    TNut(TNutParams),
    Washer(WasherParams),
    HeadScrew(HeadScrewParams),
    SetScrew(SetScrewParams),
    Rod(RodParams),
    EyeBolt(EyeBoltParams),
    Circlip(CirclipParams),
    Standoff(StandoffParams),
    MountingPlate(MountingPlateParams),
    CornerPlate(CornerPlateParams),
    TPlate(TPlateParams),
    UBracket(UBracketParams),
    ZBracket(ZBracketParams),
    GussetBracket(GussetBracketParams),
    MotorPlate(MotorPlateParams),
    MotorBracket(MotorBracketParams),
    ShaftSupport(ShaftSupportParams),
    PipeClamp(PipeClampParams),
    ProjectBox(ProjectBoxParams),
    BoxLid(BoxLidParams),
    PullHandle(PullHandleParams),
    HingeLeaf(HingeLeafParams),
    TubeEndCap(TubeEndCapParams),
    BumperFoot(BumperFootParams),
}

/// Reads a request's values against a part's spec: missing keys take the
/// default, and anything of the wrong type or out of range is refused with a
/// sentence naming the parameter.
struct Values<'a> {
    spec: &'a PartSpec,
    input: &'a Map<String, Value>,
}

impl Values<'_> {
    fn spec_for(&self, key: &str) -> &ParamSpec {
        self.spec.params.iter().find(|p| p.key == key).expect("parameter is in the spec")
    }

    fn raw(&self, key: &str) -> Value {
        self.input.get(key).filter(|v| !v.is_null()).cloned().unwrap_or_else(|| self.spec_for(key).default.clone())
    }

    fn number(&self, key: &str) -> Result<f64, PartError> {
        let spec = self.spec_for(key);
        let value = self
            .raw(key)
            .as_f64()
            .filter(|v| v.is_finite())
            .ok_or_else(|| PartError::invalid(format!("{} must be a number", spec.label)))?;
        if let ParamKind::Number { min, max } = &spec.kind {
            if min.is_some_and(|m| value < m) || max.is_some_and(|m| value > m) {
                let range = match (min, max) {
                    (Some(a), Some(b)) => format!("between {} and {}", g(*a), g(*b)),
                    (Some(a), None) => format!("at least {}", g(*a)),
                    (None, Some(b)) => format!("at most {}", g(*b)),
                    (None, None) => unreachable!(),
                };
                return Err(PartError::invalid(format!("{} must be {range}, got {}", spec.label, g(value))));
            }
        }
        Ok(value)
    }

    fn integer(&self, key: &str) -> Result<u32, PartError> {
        let spec = self.spec_for(key);
        let raw = self.raw(key);
        let value = raw
            .as_i64()
            .or_else(|| raw.as_f64().filter(|v| v.fract() == 0.0).map(|v| v as i64))
            .ok_or_else(|| PartError::invalid(format!("{} must be a whole number", spec.label)))?;
        if let ParamKind::Integer { min, max } = &spec.kind {
            if value < *min || value > *max {
                return Err(PartError::invalid(format!(
                    "{} must be between {min} and {max}, got {value}",
                    spec.label
                )));
            }
        }
        Ok(value as u32)
    }

    fn choice(&self, key: &str) -> Result<String, PartError> {
        let spec = self.spec_for(key);
        let raw = self.raw(key);
        let value = raw
            .as_str()
            .map(|s| s.trim().to_string())
            .ok_or_else(|| PartError::invalid(format!("{} must be text", spec.label)))?;
        if let ParamKind::Choice { options } = &spec.kind {
            if !options.contains(&value.as_str()) {
                return Err(PartError::invalid(format!(
                    "{} must be one of {}, got '{value}'",
                    spec.label,
                    options.join(", ")
                )));
            }
        }
        Ok(value)
    }

    fn reject_unknown_keys(&self) -> Result<(), PartError> {
        for key in self.input.keys() {
            if !self.spec.params.iter().any(|p| p.key == key) {
                return Err(PartError::invalid(format!("{} has no parameter called '{key}'", self.spec.label)));
            }
        }
        Ok(())
    }
}

/// Turn a request's values into a validated part. Everything that can be
/// refused is refused here, as a sentence, before the kernel is touched.
pub fn resolve(id: &str, input: &Map<String, Value>) -> Result<Part, PartError> {
    let spec = part_spec(id)?;
    let values = Values { spec: &spec, input };
    values.reject_unknown_keys()?;

    match id {
        "spur_gear" => {
            let params = SpurGearParams::derive(
                values.number("module")?,
                values.integer("num_teeth")?,
                values.number("face_width")?,
                values.number("bore_diameter")?,
                values.number("hub_diameter")?,
                values.number("hub_length")?,
                values.number("pressure_angle")?,
                values.number("profile_shift")?,
                values.integer("lightening_holes")?,
            )?;
            Ok(Part::SpurGear(params))
        }
        "sprocket" => {
            let params = SprocketParams::derive(
                values.choice("chain")?,
                values.integer("teeth")?,
                values.integer("strands")?,
                values.number("bore_diameter")?,
                values.number("hub_diameter")?,
                values.number("hub_length")?,
            )?;
            Ok(Part::Sprocket(params))
        }
        "helical_gear" => Ok(Part::HelicalGear(HelicalGearParams::derive(
            values.number("normal_module")?,
            values.integer("num_teeth")?,
            values.number("helix_angle")?,
            values.choice("hand")?,
            false,
            0.0,
            values.number("face_width")?,
            values.number("bore_diameter")?,
            values.number("hub_diameter")?,
            values.number("hub_length")?,
            values.number("pressure_angle")?,
            values.number("profile_shift")?,
            values.integer("lightening_holes")?,
        )?)),
        "herringbone_gear" => Ok(Part::Herringbone(HelicalGearParams::derive(
            values.number("normal_module")?,
            values.integer("num_teeth")?,
            values.number("helix_angle")?,
            "right".to_string(),
            true,
            values.number("centre_groove")?,
            values.number("face_width")?,
            values.number("bore_diameter")?,
            values.number("hub_diameter")?,
            values.number("hub_length")?,
            values.number("pressure_angle")?,
            values.number("profile_shift")?,
            values.integer("lightening_holes")?,
        )?)),
        "rack" => Ok(Part::Rack(RackParams::derive(
            values.number("module")?,
            values.integer("num_teeth")?,
            values.number("face_width")?,
            values.number("height")?,
            values.number("pressure_angle")?,
        )?)),
        "internal_gear" => Ok(Part::InternalGear(InternalGearParams::derive(
            values.number("module")?,
            values.integer("num_teeth")?,
            values.number("face_width")?,
            values.number("outer_diameter")?,
            values.number("pressure_angle")?,
        )?)),
        "bevel_gear" => Ok(Part::BevelGear(BevelGearParams::derive(
            values.number("module")?,
            values.integer("num_teeth")?,
            values.integer("mate_teeth")?,
            values.number("face_width")?,
            values.number("bore_diameter")?,
            values.number("hub_diameter")?,
            values.number("hub_length")?,
            values.number("pressure_angle")?,
        )?)),
        "worm" => Ok(Part::Worm(WormParams::derive(
            values.number("module")?,
            values.integer("starts")?,
            values.number("pitch_diameter")?,
            values.number("length")?,
            values.number("bore_diameter")?,
            values.choice("hand")?,
            values.number("pressure_angle")?,
        )?)),
        "worm_wheel" => Ok(Part::WormWheel(WormWheelParams::derive(
            values.number("module")?,
            values.integer("num_teeth")?,
            values.integer("worm_starts")?,
            values.number("worm_pitch_diameter")?,
            values.number("face_width")?,
            values.number("bore_diameter")?,
            values.number("hub_diameter")?,
            values.number("hub_length")?,
            values.choice("hand")?,
            values.number("pressure_angle")?,
        )?)),
        "flat_pulley" => Ok(Part::FlatPulley(FlatPulleyParams::derive(
            values.number("diameter")?,
            values.number("face_width")?,
            values.number("crown_height")?,
            values.number("bore_diameter")?,
            values.number("hub_diameter")?,
            values.number("hub_length")?,
        )?)),
        "idler_pulley" => Ok(Part::IdlerPulley(IdlerPulleyParams::derive(IdlerPulleyParams {
            outer_diameter: values.number("outer_diameter")?,
            belt_width: values.number("belt_width")?,
            flange_diameter: values.number("flange_diameter")?,
            flange_thickness: values.number("flange_thickness")?,
            bearing_diameter: values.number("bearing_diameter")?,
            bearing_width: values.number("bearing_width")?,
            bore_diameter: values.number("bore_diameter")?,
        })?)),
        "shaft_collar" => Ok(Part::ShaftCollar(ShaftCollarParams::derive(
            values.number("bore_diameter")?,
            values.number("outer_diameter")?,
            values.number("width")?,
            values.choice("style")?,
            values.choice("screw_size")?,
        )?)),
        "rigid_coupling" => Ok(Part::RigidCoupling(RigidCouplingParams::derive(
            values.number("bore_1")?,
            values.number("bore_2")?,
            values.number("outer_diameter")?,
            values.number("length")?,
            values.choice("set_screw")?,
        )?)),
        "jaw_coupling" => Ok(Part::JawCoupling(JawCouplingParams::derive(
            values.number("outer_diameter")?,
            values.number("bore_diameter")?,
            values.number("body_length")?,
            values.integer("jaws")?,
            values.number("jaw_height")?,
            values.number("jaw_inner_diameter")?,
            values.choice("set_screw")?,
        )?)),
        "bushing" => Ok(Part::Bushing(BushingParams::derive(
            values.number("inner_diameter")?,
            values.number("outer_diameter")?,
            values.number("length")?,
            values.number("flange_diameter")?,
            values.number("flange_thickness")?,
        )?)),
        "parallel_key" => Ok(Part::ParallelKey(ParallelKeyParams::derive(
            values.number("shaft_diameter")?,
            values.number("length")?,
            values.choice("form")?,
        )?)),
        "splined_shaft" => Ok(Part::SplinedShaft(SplinedShaftParams::derive(
            values.choice("spline")?,
            values.number("spline_length")?,
            values.number("shank_diameter")?,
            values.number("shank_length")?,
        )?)),
        "timing_pulley" => Ok(Part::TimingPulley(TimingPulleyParams::derive(
            values.choice("profile")?,
            values.integer("teeth")?,
            values.number("belt_width")?,
            values.number("bore_diameter")?,
            values.number("hub_diameter")?,
            values.number("hub_length")?,
            values.choice("flange_style")?,
        )?)),
        "v_belt_pulley" => Ok(Part::VBeltPulley(VBeltPulleyParams::derive(
            values.choice("profile")?,
            values.number("datum_diameter")?,
            values.integer("grooves")?,
            values.number("bore_diameter")?,
            values.number("hub_diameter")?,
            values.number("hub_length")?,
        )?)),
        "hex_bolt" => Ok(Part::HexBolt(HexBoltParams::derive(
            values.choice("thread_size")?,
            values.number("bolt_length")?,
        )?)),
        "socket_screw" => Ok(Part::SocketScrew(SocketScrewParams::derive(
            values.choice("thread_size")?,
            values.number("screw_length")?,
        )?)),
        "precision_shoulder_screw" => Ok(Part::ShoulderScrew(ShoulderScrewParams::derive(ShoulderScrewParams {
            d: values.number("d")?,
            b: values.number("b")?,
            ds: values.number("ds")?,
            l: values.number("l")?,
            dk: values.number("dk")?,
            k: values.number("k")?,
            s: values.number("s")?,
            t: values.number("t")?,
            r1: values.number("r1")?,
            g1: values.number("g1")?,
            g2: values.number("g2")?,
            chamf: values.number("chamf")?,
        })?)),
        "spacer" => Ok(Part::Spacer(SpacerParams::derive(
            values.number("inner_diameter")?,
            values.number("outer_diameter")?,
            values.number("thickness")?,
        )?)),
        "flanged_shaft" => Ok(Part::FlangedShaft(FlangedShaftParams::derive(
            values.number("flange_radius")?,
            values.number("shaft_radius")?,
            values.number("shaft_height")?,
        )?)),
        "stepped_shaft" => {
            let mut steps = [(0.0, 0.0); MAX_SHAFT_STEPS];
            for (index, step) in steps.iter_mut().enumerate() {
                *step = (
                    values.number(&format!("step{}_diameter", index + 1))?,
                    values.number(&format!("step{}_length", index + 1))?,
                );
            }
            Ok(Part::SteppedShaft(SteppedShaftParams::derive(
                steps,
                &values.choice("transition_style")?,
                values.number("transition_size")?,
                values.number("end_chamfer")?,
                values.integer("keyway_step")?,
                values.number("keyway_length")?,
                values.integer("circlip_step")?,
                values.choice("centre_holes")? == "yes",
            )?))
        }
        "ball_bearing" => Ok(Part::BallBearing(BallBearingParams::derive(
            values.choice("designation")?,
            values.choice("shields")?,
            values.number("clearance")?,
        )?)),
        "flange" => Ok(Part::Flange(FlangeParams::derive(FlangeParams {
            outer_diameter: values.number("outer_diameter")?,
            bore_diameter: values.number("bore_diameter")?,
            thickness: values.number("thickness")?,
            bolt_circle_diameter: values.number("bolt_circle_diameter")?,
            bolt_hole_diameter: values.number("bolt_hole_diameter")?,
            num_bolts: values.integer("num_bolts")?,
        })?)),
        "pillow_block" => Ok(Part::PillowBlock(PillowBlockParams::derive(PillowBlockParams {
            bore_diameter: values.number("bore_diameter")?,
            boss_diameter: values.number("boss_diameter")?,
            center_height: values.number("center_height")?,
            housing_width: values.number("housing_width")?,
            base_length: values.number("base_length")?,
            base_thickness: values.number("base_thickness")?,
            pillar_width: values.number("pillar_width")?,
            bolt_hole_diameter: values.number("bolt_hole_diameter")?,
            bolt_spacing: values.number("bolt_spacing")?,
            bolt_slot_length: values.number("bolt_slot_length")?,
        })?)),
        "l_bracket" => Ok(Part::LBracket(LBracketParams::derive(
            values.number("length")?,
            values.number("width")?,
            values.number("height")?,
            values.number("thickness")?,
        )?)),
        "housing" => Ok(Part::Housing(HousingParams::derive(
            values.number("outer_length")?,
            values.number("outer_width")?,
            values.number("total_height")?,
            values.number("wall_thickness")?,
        )?)),
        "hex_nut" | "nyloc_nut" | "flange_nut" | "square_nut" => {
            let kind = match id {
                "hex_nut" => "hex",
                "nyloc_nut" => "nyloc",
                "flange_nut" => "flange",
                _ => "square",
            };
            Ok(Part::Nut(NutParams::derive(kind, values.choice("thread_size")?)?))
        }
        "t_nut" => Ok(Part::TNut(TNutParams::derive(
            values.choice("thread_size")?,
            values.number("neck_width")?,
            values.number("flange_width")?,
            values.number("length")?,
            values.number("height")?,
            values.number("flange_height")?,
        )?)),
        "washer" => Ok(Part::Washer(WasherParams::derive("plain", values.choice("thread_size")?)?)),
        "spring_washer" => Ok(Part::Washer(WasherParams::derive("spring", values.choice("thread_size")?)?)),
        "countersunk_screw" | "button_screw" => Ok(Part::HeadScrew(HeadScrewParams::derive(
            if id == "countersunk_screw" { "countersunk" } else { "button" },
            values.choice("thread_size")?,
            values.number("length")?,
        )?)),
        "set_screw" => Ok(Part::SetScrew(SetScrewParams::derive(
            values.choice("thread_size")?,
            values.number("length")?,
        )?)),
        "threaded_rod" => Ok(Part::Rod(RodParams::threaded(values.choice("thread_size")?, values.number("length")?)?)),
        "dowel_pin" => Ok(Part::Rod(RodParams::dowel_pin(values.number("diameter")?, values.number("length")?)?)),
        "eye_bolt" => Ok(Part::EyeBolt(EyeBoltParams::derive(
            values.choice("thread_size")?,
            values.number("shank_length")?,
            values.number("eye_inner_diameter")?,
            values.number("eye_thickness")?,
        )?)),
        "circlip_external" => Ok(Part::Circlip(CirclipParams::derive(false, values.choice("shaft_diameter")?)?)),
        "circlip_internal" => Ok(Part::Circlip(CirclipParams::derive(true, values.choice("bore_diameter")?)?)),
        "standoff" => Ok(Part::Standoff(StandoffParams::derive(
            values.choice("thread_size")?,
            values.number("across_flats")?,
            values.number("length")?,
            values.choice("style")?,
            values.number("stud_length")?,
        )?)),
        "mounting_plate" => Ok(Part::MountingPlate(MountingPlateParams::derive(
            values.number("length")?,
            values.number("width")?,
            values.number("thickness")?,
            values.number("corner_radius")?,
            values.number("hole_diameter")?,
            values.integer("holes_along_length")?,
            values.integer("holes_along_width")?,
            values.number("edge_distance")?,
        )?)),
        "corner_plate" => Ok(Part::CornerPlate(CornerPlateParams::derive(
            values.number("leg_length")?,
            values.number("leg_width")?,
            values.number("thickness")?,
            values.number("hole_diameter")?,
            values.integer("holes_per_leg")?,
        )?)),
        "t_plate" => Ok(Part::TPlate(TPlateParams::derive(
            values.number("bar_length")?,
            values.number("stem_length")?,
            values.number("width")?,
            values.number("thickness")?,
            values.number("hole_diameter")?,
        )?)),
        "u_bracket" => Ok(Part::UBracket(UBracketParams::derive(
            values.number("inside_width")?,
            values.number("leg_height")?,
            values.number("depth")?,
            values.number("thickness")?,
            values.number("hole_diameter")?,
        )?)),
        "z_bracket" => Ok(Part::ZBracket(ZBracketParams::derive(
            values.number("flange_length")?,
            values.number("height")?,
            values.number("width")?,
            values.number("thickness")?,
            values.number("hole_diameter")?,
        )?)),
        "gusset_bracket" => Ok(Part::GussetBracket(GussetBracketParams::derive(
            values.number("leg_length")?,
            values.number("width")?,
            values.number("thickness")?,
            values.number("rib_thickness")?,
            values.number("hole_diameter")?,
        )?)),
        "motor_plate" => Ok(Part::MotorPlate(MotorPlateParams::derive(
            values.choice("frame_size")?,
            values.number("thickness")?,
            values.number("margin")?,
        )?)),
        "motor_bracket" => Ok(Part::MotorBracket(MotorBracketParams::derive(
            values.choice("frame_size")?,
            values.number("thickness")?,
            values.number("base_depth")?,
            values.number("slot_width")?,
        )?)),
        "shaft_support" => Ok(Part::ShaftSupport(ShaftSupportParams::derive(
            values.number("shaft_diameter")?,
            values.number("centre_height")?,
            values.number("width")?,
            values.number("thickness")?,
            values.number("base_height")?,
            values.number("bolt_hole_diameter")?,
        )?)),
        "pipe_clamp" => Ok(Part::PipeClamp(PipeClampParams::derive(
            values.number("pipe_diameter")?,
            values.number("thickness")?,
            values.number("width")?,
            values.number("ear_length")?,
            values.number("hole_diameter")?,
        )?)),
        "project_box" => Ok(Part::ProjectBox(ProjectBoxParams::derive(
            values.number("length")?,
            values.number("width")?,
            values.number("height")?,
            values.number("wall_thickness")?,
            values.choice("screw_size")?,
        )?)),
        "box_lid" => Ok(Part::BoxLid(BoxLidParams::derive(
            values.number("length")?,
            values.number("width")?,
            values.number("thickness")?,
            values.number("wall_thickness")?,
            values.number("lip_height")?,
            values.choice("screw_size")?,
        )?)),
        "pull_handle" => Ok(Part::PullHandle(PullHandleParams::derive(
            values.number("centre_distance")?,
            values.number("height")?,
            values.number("bar_thickness")?,
            values.number("width")?,
            values.choice("screw_size")?,
        )?)),
        "hinge_leaf" => Ok(Part::HingeLeaf(HingeLeafParams::derive(
            values.number("width")?,
            values.number("leaf_length")?,
            values.number("thickness")?,
            values.number("pin_diameter")?,
            values.integer("knuckles")?,
            values.choice("leaf")?,
            values.integer("holes")?,
            values.number("hole_diameter")?,
        )?)),
        "tube_end_cap" => Ok(Part::TubeEndCap(TubeEndCapParams::derive(
            values.number("tube_outer_diameter")?,
            values.number("tube_inner_diameter")?,
            values.number("cap_thickness")?,
            values.number("plug_length")?,
            values.number("plug_wall")?,
        )?)),
        "bumper_foot" => Ok(Part::BumperFoot(BumperFootParams::derive(
            values.number("base_diameter")?,
            values.number("floor_diameter")?,
            values.number("height")?,
            values.choice("screw_size")?,
        )?)),
        _ => Err(PartError::UnknownPart(id.to_string())),
    }
}

/// A figure worked out from the parameters that the configurator shows beside
/// the model: pitch diameter, root diameter and the like.
#[derive(Debug, Clone, Serialize)]
pub struct Figure {
    pub label: &'static str,
    pub value: f64,
    pub unit: &'static str,
}

impl Part {
    pub fn figures(&self) -> Vec<Figure> {
        match self {
            Part::SpurGear(p) => p.figures(),
            Part::HelicalGear(p) => p.figures(),
            Part::Sprocket(p) => p.figures(),
            Part::TimingPulley(p) => p.figures(),
            Part::VBeltPulley(p) => p.figures(),
            Part::HexBolt(p) => p.figures(),
            Part::SocketScrew(p) => p.figures(),
            Part::ShoulderScrew(p) => p.figures(),
            Part::Spacer(p) => p.figures(),
            Part::FlangedShaft(p) => p.figures(),
            Part::SteppedShaft(p) => p.figures(),
            Part::BallBearing(p) => p.figures(),
            Part::Flange(p) => p.figures(),
            Part::PillowBlock(p) => p.figures(),
            Part::LBracket(p) => p.figures(),
            Part::Housing(p) => p.figures(),
            Part::Herringbone(p) => p.figures(),
            Part::Rack(p) => p.figures(),
            Part::InternalGear(p) => p.figures(),
            Part::BevelGear(p) => p.figures(),
            Part::Worm(p) => p.figures(),
            Part::WormWheel(p) => p.figures(),
            Part::FlatPulley(p) => p.figures(),
            Part::IdlerPulley(p) => p.figures(),
            Part::ShaftCollar(p) => p.figures(),
            Part::RigidCoupling(p) => p.figures(),
            Part::JawCoupling(p) => p.figures(),
            Part::Bushing(p) => p.figures(),
            Part::ParallelKey(p) => p.figures(),
            Part::SplinedShaft(p) => p.figures(),
            Part::Nut(p) => p.figures(),
            Part::TNut(p) => p.figures(),
            Part::Washer(p) => p.figures(),
            Part::HeadScrew(p) => p.figures(),
            Part::SetScrew(p) => p.figures(),
            Part::Rod(p) => p.figures(),
            Part::EyeBolt(p) => p.figures(),
            Part::Circlip(p) => p.figures(),
            Part::Standoff(p) => p.figures(),
            Part::MountingPlate(p) => p.figures(),
            Part::CornerPlate(p) => p.figures(),
            Part::TPlate(p) => p.figures(),
            Part::UBracket(p) => p.figures(),
            Part::ZBracket(p) => p.figures(),
            Part::GussetBracket(p) => p.figures(),
            Part::MotorPlate(p) => p.figures(),
            Part::MotorBracket(p) => p.figures(),
            Part::ShaftSupport(p) => p.figures(),
            Part::PipeClamp(p) => p.figures(),
            Part::ProjectBox(p) => p.figures(),
            Part::BoxLid(p) => p.figures(),
            Part::PullHandle(p) => p.figures(),
            Part::HingeLeaf(p) => p.figures(),
            Part::TubeEndCap(p) => p.figures(),
            Part::BumperFoot(p) => p.figures(),
        }
    }

    /// Identifies this exact part for caching: same parameters, same key.
    pub fn cache_key(&self) -> String {
        format!("{self:?}")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn values(json: &str) -> Map<String, Value> {
        serde_json::from_str(json).unwrap()
    }

    fn refusal(id: &str, json: &str) -> String {
        match resolve(id, &values(json)) {
            Err(PartError::Invalid(message)) => message,
            other => panic!("expected a refusal, got {other:?}"),
        }
    }

    #[test]
    fn defaults_resolve_for_every_part() {
        for part in catalog() {
            resolve(part.id, &Map::new()).unwrap_or_else(|e| panic!("{}: {e}", part.id));
        }
    }

    #[test]
    fn sprocket_gets_its_keyway_from_din_6885() {
        let Part::Sprocket(p) = resolve("sprocket", &values(r#"{"bore_diameter": 25}"#)).unwrap() else { panic!() };
        assert_eq!((p.keyway_width, p.keyway_depth), (8.0, 3.3));
    }

    #[test]
    fn bore_through_the_tooth_roots_is_refused_with_a_sentence() {
        let message = refusal("sprocket", r#"{"chain": "08B", "teeth": 32, "bore_diameter": 125, "hub_diameter": 0}"#);
        assert_eq!(message, "A 125 mm bore breaks through the tooth roots (root diameter is 120.92 mm)");
    }

    #[test]
    fn hub_smaller_than_bore_is_refused() {
        let message = refusal("spur_gear", r#"{"bore_diameter": 20, "hub_diameter": 15}"#);
        assert_eq!(message, "Hub diameter 15 must be larger than the bore 20, or 0 for no hub");
    }

    #[test]
    fn fasteners_take_their_dimensions_from_the_tables() {
        let Part::HexBolt(p) = resolve("hex_bolt", &values(r#"{"thread_size": "M10"}"#)).unwrap() else { panic!() };
        assert_eq!((p.thread_diameter, p.across_flats, p.head_height), (10.0, 16.0, 6.4));
        let Part::SocketScrew(p) = resolve("socket_screw", &values(r#"{"thread_size": "M6"}"#)).unwrap() else { panic!() };
        assert_eq!((p.head_diameter, p.head_height, p.socket_across_flats), (10.0, 6.0, 5.0));
    }

    #[test]
    fn stepped_shaft_reads_its_steps_and_standard_features() {
        let Part::SteppedShaft(p) = resolve("stepped_shaft", &Map::new()).unwrap() else { panic!() };
        assert_eq!(p.steps, vec![(20.0, 30.0), (25.0, 45.0), (20.0, 30.0)]);
        // Step 2 is 25 mm: DIN 6885 key 8 wide, 4 into the shaft.
        let keyway = p.keyway.unwrap();
        assert_eq!((keyway.width, keyway.depth), (8.0, 4.0));
        // Step 1 is 20 mm: DIN 471 groove 19 x 1.35.
        let groove = p.retaining_groove.unwrap();
        assert_eq!((groove.groove_diameter, groove.groove_width), (19.0, 1.35));

        assert_eq!(
            refusal("stepped_shaft", r#"{"step2_diameter": 0}"#),
            "Step 3 is set but an earlier step is not - fill the steps in from the first, leaving unused ones at 0"
        );
        assert_eq!(
            refusal("stepped_shaft", r#"{"keyway_length": 50}"#),
            "A 50 mm keyway does not fit step 2: it is 45 mm long, of which 43 is clear of the shoulders"
        );
        assert!(refusal("stepped_shaft", r#"{"step1_diameter": 22}"#).starts_with("No DIN 471 ring for a 22 mm shaft"));
    }

    #[test]
    fn pulleys_and_bearings_refuse_what_cannot_be_made() {
        assert!(refusal("v_belt_pulley", r#"{"datum_diameter": 60}"#).contains("of wall over a 40 mm bore or hub"));
        assert!(refusal("timing_pulley", r#"{"bore_diameter": 40, "hub_diameter": 0}"#).contains("breaks through the groove roots"));
        assert_eq!(
            refusal("flange", r#"{"bolt_circle_diameter": 95}"#),
            "Bolt holes would extend past the outer edge of the flange"
        );
        assert_eq!(
            refusal("pillow_block", r#"{"center_height": 40}"#),
            "Bore would break through into the mounting foot - raise the centre height"
        );
        assert!(refusal("helical_gear", r#"{"helix_angle": 60}"#).contains("between 0 and 44"));
    }

    #[test]
    fn drives_refuse_what_cannot_be_cut() {
        assert_eq!(
            refusal("rack", r#"{"height": 4}"#),
            "A 4 mm rack is not tall enough for module 2 teeth, which are 4.5 mm high"
        );
        assert!(refusal("internal_gear", r#"{"outer_diameter": 86}"#).contains("less than one module of rim"));
        assert!(refusal("bevel_gear", r#"{"face_width": 12}"#).contains("more than a third of the cone distance (28.28 mm)"));
        assert!(refusal("worm", r#"{"pitch_diameter": 10}"#).contains("a worm needs at least 12 mm"));
        assert!(refusal("worm", r#"{"bore_diameter": 12}"#).contains("less than one module of metal under the thread"));
        assert!(refusal("worm_wheel", r#"{"face_width": 30}"#).contains("wider than the worm"));
    }

    #[test]
    fn fittings_take_keys_and_screws_from_the_tables() {
        let Part::ParallelKey(p) = resolve("parallel_key", &Map::new()).unwrap() else { panic!() };
        assert_eq!((p.width, p.height, p.shaft_depth, p.hub_depth), (8.0, 7.0, 4.0, 3.3));
        let Part::ShaftCollar(p) = resolve("shaft_collar", &values(r#"{"screw_size": "M8"}"#)).unwrap() else { panic!() };
        assert_eq!(p.screw_diameter, 8.0);
        assert!(refusal("shaft_collar", r#"{"style": "clamp", "outer_diameter": 30}"#).contains("does not fit in a 5 mm wall"));
        assert!(refusal("jaw_coupling", r#"{"jaw_inner_diameter": 16}"#).contains("at least 18.6 mm"));
        assert!(refusal("rigid_coupling", r#"{"bore_2": 36}"#).contains("less than 1 mm of wall"));
    }

    #[test]
    fn hardware_takes_its_sizes_from_the_tables() {
        let Part::Nut(p) = resolve("hex_nut", &values(r#"{"thread_size": "M10"}"#)).unwrap() else { panic!() };
        assert_eq!((p.across_flats, p.height, p.hole_diameter), (16.0, 8.4, 8.5));
        let Part::Washer(p) = resolve("washer", &values(r#"{"thread_size": "M6"}"#)).unwrap() else { panic!() };
        assert_eq!((p.inner_diameter, p.outer_diameter, p.thickness), (6.4, 12.0, 1.6));
        let Part::Circlip(p) = resolve("circlip_external", &Map::new()).unwrap() else { panic!() };
        assert_eq!((p.thickness, p.inner_diameter, p.outer_diameter), (1.2, 18.5, 23.7));

        assert!(refusal("flange_nut", r#"{"thread_size": "M3"}"#).contains("must be one of"));
        assert!(refusal("countersunk_screw", r#"{"length": 4}"#).contains("cannot be shorter than"));
        assert!(refusal("standoff", r#"{"across_flats": 3.5}"#).contains("at least 4 mm across flats"));
        assert!(refusal("t_nut", r#"{"thread_size": "M10"}"#).contains("does not fit in a neck"));
        assert!(refusal("eye_bolt", r#"{"eye_thickness": 3}"#).contains("at least 4.8 mm thick"));
    }

    #[test]
    fn brackets_and_boxes_refuse_what_cannot_be_drilled() {
        let Part::MotorBracket(p) = resolve("motor_bracket", &Map::new()).unwrap() else { panic!() };
        assert_eq!((p.height, p.slot_length, p.face.bolt_spacing), (48.3, 18.0, 31.0));
        let Part::ProjectBox(p) = resolve("project_box", &Map::new()).unwrap() else { panic!() };
        assert_eq!((p.boss_side, p.hole_diameter, p.hole_depth), (8.0, 2.5, 9.0));

        assert!(refusal("mounting_plate", r#"{"holes_along_length": 12, "hole_diameter": 8}"#).contains("12 holes of 8 mm do not fit"));
        assert!(refusal("mounting_plate", r#"{"corner_radius": 40}"#).contains("use at most 30"));
        assert!(refusal("z_bracket", r#"{"height": 6}"#).contains("more than 6 mm"));
        assert!(refusal("shaft_support", r#"{"centre_height": 12}"#).contains("at least 16 mm"));
        assert!(refusal("project_box", r#"{"width": 20}"#).contains("at least 23 mm"));
        assert!(refusal("hinge_leaf", r#"{"knuckles": 4}"#).contains("odd number"));
        assert!(refusal("bumper_foot", r#"{"screw_size": "M6", "floor_diameter": 14}"#).contains("at least 16 mm across"));
        assert!(refusal("pull_handle", r#"{"centre_distance": 25}"#).contains("at least 30 mm between centres"));
    }

    #[test]
    fn out_of_range_and_unknown_inputs_are_refused() {
        assert!(refusal("sprocket", r#"{"teeth": 3}"#).contains("between 7 and 240"));
        assert!(refusal("sprocket", r#"{"chain": "99Z"}"#).contains("must be one of"));
        assert!(refusal("spur_gear", r#"{"module": "big"}"#).contains("must be a number"));
        assert!(refusal("spur_gear", r#"{"colour": "red"}"#).contains("no parameter called 'colour'"));
        assert!(matches!(resolve("widget", &Map::new()), Err(PartError::UnknownPart(_))));
    }
}
