//! The catalog: what each part is called, which parameters it takes, and how
//! a request's raw values become a fully resolved, validated part.
//!
//! This is the single source of truth the API serves to the web configurator,
//! so adding a part here is all the front end needs.

use serde::Serialize;
use serde_json::{Map, Value};

use crate::error::PartError;
use crate::parts::{sprocket::SprocketParams, spur_gear::SpurGearParams};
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

fn integer(key: &'static str, label: &'static str, default: i64, min: i64, max: i64) -> ParamSpec {
    ParamSpec { key, label, unit: "", default: Value::from(default), kind: ParamKind::Integer { min, max } }
}

fn choice(key: &'static str, label: &'static str, default: &'static str, options: Vec<&'static str>) -> ParamSpec {
    ParamSpec { key, label, unit: "", default: Value::from(default), kind: ParamKind::Choice { options } }
}

pub fn catalog() -> Vec<PartSpec> {
    vec![
        PartSpec {
            id: "spur_gear",
            label: "Involute spur gear",
            category: "Gears & sprockets",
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
            id: "sprocket",
            label: "Roller chain sprocket",
            category: "Gears & sprockets",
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
    Sprocket(SprocketParams),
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
            Part::Sprocket(p) => p.figures(),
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
    fn out_of_range_and_unknown_inputs_are_refused() {
        assert!(refusal("sprocket", r#"{"teeth": 3}"#).contains("between 7 and 240"));
        assert!(refusal("sprocket", r#"{"chain": "99Z"}"#).contains("must be one of"));
        assert!(refusal("spur_gear", r#"{"module": "big"}"#).contains("must be a number"));
        assert!(refusal("spur_gear", r#"{"colour": "red"}"#).contains("no parameter called 'colour'"));
        assert!(matches!(resolve("widget", &Map::new()), Err(PartError::UnknownPart(_))));
    }
}
