use std::fmt;

/// Why a part could not be made. `Invalid` is the caller's input and carries a
/// sentence fit to show them; `Geometry` is the kernel failing on input that
/// passed validation, which is ours to fix.
#[derive(Debug, Clone, PartialEq)]
pub enum PartError {
    UnknownPart(String),
    Invalid(String),
    Geometry(String),
}

impl PartError {
    pub fn invalid(message: impl Into<String>) -> Self {
        PartError::Invalid(message.into())
    }

    pub fn geometry(message: impl Into<String>) -> Self {
        PartError::Geometry(message.into())
    }
}

impl fmt::Display for PartError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            PartError::UnknownPart(id) => write!(f, "There is no part called '{id}'"),
            PartError::Invalid(message) | PartError::Geometry(message) => f.write_str(message),
        }
    }
}

impl std::error::Error for PartError {}
