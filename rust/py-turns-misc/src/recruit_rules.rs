//! Scope for the existing controller Recruit continuation.

pub(crate) const OP: &str = "recruit";
pub(crate) const MECHANIC: &str = "fixed-recruit";
pub(crate) const BASE_CAPABILITY: &str = "hand.recruit.fixed_controller";
pub(crate) const CAST_CAPABILITY: &str = "hand.recruit.opposing_qualified_cast";
pub(crate) const CAST_TEMPLATE: &str = "recruit-opposing-qualified-cast-v1";
pub(crate) const STAGE: &str = "_recruit_stage";

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum Scope {
    Entry,
    OpponentCast,
}

impl Scope {
    pub(crate) fn read(version: i64) -> Option<Self> {
        match version {
            1 => Some(Self::Entry),
            2 => Some(Self::OpponentCast),
            _ => None,
        }
    }

    pub(crate) fn event(self) -> &'static str {
        match self {
            Self::Entry => "permanent.enter.self",
            Self::OpponentCast => "spell.cast",
        }
    }
}

pub(crate) fn stage_fields(stage: &str) -> Option<&'static [&'static str]> {
    match stage {
        "draw" | "discard" => Some(&[]),
        "choose_discard" => Some(&["_hand", "_stack_label"]),
        "token" => Some(&["_discards"]),
        _ => None,
    }
}

pub(crate) fn valid_cast_witness(
    cast_controller: &str,
    resolving_controller: &str,
    copied: bool,
    types: impl IntoIterator<Item = impl AsRef<str>>,
) -> bool {
    !cast_controller.is_empty()
        && (copied || cast_controller != resolving_controller)
        && !types.into_iter().any(|value| value.as_ref() == "creature")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn opponent_cast_scope_cannot_alias_the_old_entry_envelope() {
        assert_eq!(Scope::read(1).unwrap().event(), "permanent.enter.self");
        assert_eq!(Scope::read(2).unwrap().event(), "spell.cast");
        assert!(Scope::read(3).is_none());
    }

    #[test]
    fn a_committed_opposing_noncreature_is_required_on_the_cast_route() {
        assert!(valid_cast_witness("B", "A", false, ["instant"]));
        assert!(!valid_cast_witness("A", "A", false, ["instant"]));
        assert!(!valid_cast_witness(
            "B",
            "A",
            false,
            ["artifact", "creature"]
        ));
        assert!(valid_cast_witness("B", "B", true, ["enchantment"]));
    }
}
