//! Exact-incarnation status values and their authenticated changes.

pub use np_rules_state_data::layers::state_marks::{PermanentStatuses};


use np_rules_state_data::wire::{Error, ErrorCode};


#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PermanentStatusChange {
    BecomeMonstrous(u32),
    BecomeRenowned,
    Harness,
    SetClassLevel { expected: Option<u8>, level: u8 },
    Unearth,
    BecomeSaddled,
    SolveCase,
}

pub trait PermanentStatusesExt: Sized {
    fn is_empty(&self) -> bool;
    fn validate(self) -> Result<(), Error>;
    fn applying(self, change: PermanentStatusChange) -> Result<Self, Error>;
}

impl PermanentStatusesExt for PermanentStatuses {
    fn is_empty(&self) -> bool {
        *self == Self::default()
    }
    fn validate(self) -> Result<(), Error> {
        if self.class_level == Some(0) {
            return Err(invalid("a current Class has a positive level"));
        }
        Ok(())
    }
    fn applying(self, change: PermanentStatusChange) -> Result<Self, Error> {
        self.validate()?;
        let mut next = self;
        match change {
            PermanentStatusChange::BecomeMonstrous(value) => {
                next.monstrous_value.get_or_insert(value);
            }
            PermanentStatusChange::BecomeRenowned => next.renowned = true,
            PermanentStatusChange::Harness => next.harnessed = true,
            PermanentStatusChange::SetClassLevel { expected, level } => {
                if level == 0 || self.class_level != expected {
                    return Err(invalid("Class level change has a stale or invalid level"));
                }
                next.class_level = Some(level);
            }
            PermanentStatusChange::Unearth => next.unearthed = true,
            PermanentStatusChange::BecomeSaddled => next.saddled = true,
            PermanentStatusChange::SolveCase => next.case_solved = true,
        }
        Ok(next)
    }
}

fn invalid(detail: &'static str) -> Error {
    Error::new(ErrorCode::InvalidState, detail)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn zero_monstrosity_is_a_real_once_only_designation() {
        let printed = PermanentStatuses::default();
        let marked = printed.applying(PermanentStatusChange::BecomeMonstrous(0)).unwrap();
        assert_eq!(marked.monstrous_value, Some(0));
        assert_eq!(marked.applying(PermanentStatusChange::BecomeMonstrous(5)).unwrap(), marked);
        let saved = serde_json::to_vec(&marked).unwrap();
        assert_eq!(serde_json::from_slice::<PermanentStatuses>(&saved).unwrap(), marked);
        assert_eq!(printed.monstrous_value, None);
        assert!(marked.applying(PermanentStatusChange::SetClassLevel { expected: Some(1), level: 2 }).is_err());
    }

    #[test]
    fn saddled_designation_defaults_false_and_roundtrips_serde() {
        let printed = PermanentStatuses::default();
        assert!(!printed.saddled);
        assert!(printed.is_empty());
        let printed_json = serde_json::to_string(&printed).unwrap();
        assert!(!printed_json.contains("saddled"));

        let saddled = printed.applying(PermanentStatusChange::BecomeSaddled).unwrap();
        assert!(saddled.saddled);
        assert!(!saddled.is_empty());
        let saved = serde_json::to_vec(&saddled).unwrap();
        assert_eq!(serde_json::from_slice::<PermanentStatuses>(&saved).unwrap(), saddled);
    }
}
