//! Typed static target-prohibition rules (`ability.static.target-prohibition.v1`,
//! CR 601.2c / 702.11 / 702.18 / 303.4).
//!
//! Covers static prohibitions such as:
//! - "Cards in graveyards can't be the targets of spells or abilities."
//! - "This creature can't be the target of nongreen spells or abilities from nongreen sources."
//! - "This creature can't be the target of black or red spells your opponents control."
//! - "Enchanted creature can't be the target of spells or abilities your opponents control."
//! - "Enchanted creature can't be the target of spells and can't be enchanted by other Auras."
//! - "Creatures you control can't be the targets of blue spells or abilities from blue sources."
//! - "Creatures can't be the targets of spells."
//! - "This permanent can't be the target of Aura spells."

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use crate::game::actions::TargetContext;
use crate::game::artifacts::{AbilityKind, CardType, ManaColor};
use crate::game::layers::{CharacteristicFacts, CharacteristicRead, active_source_abilities};
use crate::game::scheduler::{StackKind, stack};
use crate::game::state::{AttachmentTarget, Card, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode};

/// Affected entity scope in `ability.static.target-prohibition.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TargetProhibitionAffected {
    Source,
    AttachedCreature,
    GraveyardCards,
    ControlledCreatures,
    Creatures,
}

/// Source controller relation in `ability.static.target-prohibition.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TargetProhibitionControllerRelation {
    Any,
    ActingOpponent,
    SourceOpponent,
}

/// Stack source kind prohibited by `ability.static.target-prohibition.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TargetProhibitionSourceKind {
    Ability,
    Spell,
}

/// One restriction entry inside `ability.static.target-prohibition.v1`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TargetProhibitionRestriction {
    pub schema_version: u8,
    pub affected: TargetProhibitionAffected,
    pub controller_relation: TargetProhibitionControllerRelation,
    pub kinds: Vec<TargetProhibitionSourceKind>,
    pub colors_any: Vec<ManaColor>,
    pub colors_none: Vec<ManaColor>,
    pub types_all: Vec<CardType>,
    pub subtypes_all: Vec<String>,
    #[serde(default)]
    pub excludes_other_auras: bool,
}

impl TargetProhibitionRestriction {
    pub fn validate(&self) -> Result<(), Error> {
        if self.schema_version != 1 && self.schema_version != 2 {
            return Err(invalid(format!(
                "target-prohibition restriction schema_version must be 1 or 2, got {}",
                self.schema_version
            )));
        }
        if self.schema_version == 1 && self.excludes_other_auras {
            return Err(invalid(
                "target-prohibition restriction schema_version 1 cannot set excludes_other_auras",
            ));
        }
        if self.kinds.is_empty() {
            return Err(invalid(
                "target-prohibition restriction requires at least one source kind",
            ));
        }
        let mut seen_kinds = BTreeSet::new();
        for kind in &self.kinds {
            if !seen_kinds.insert(*kind) {
                return Err(invalid(format!(
                    "target-prohibition restriction has duplicate kind {kind:?}"
                )));
            }
        }
        let mut any_colors = BTreeSet::new();
        for color in &self.colors_any {
            validate_actual_color(*color, "colors_any")?;
            if !any_colors.insert(*color) {
                return Err(invalid(format!(
                    "target-prohibition restriction has duplicate colors_any entry {color:?}"
                )));
            }
        }
        let mut none_colors = BTreeSet::new();
        for color in &self.colors_none {
            validate_actual_color(*color, "colors_none")?;
            if !none_colors.insert(*color) {
                return Err(invalid(format!(
                    "target-prohibition restriction has duplicate colors_none entry {color:?}"
                )));
            }
            if any_colors.contains(color) {
                return Err(invalid(format!(
                    "target-prohibition restriction color {color:?} appears in both colors_any and colors_none"
                )));
            }
        }
        let mut seen_types = BTreeSet::new();
        for ty in &self.types_all {
            if !seen_types.insert(*ty) {
                return Err(invalid(format!(
                    "target-prohibition restriction has duplicate type {ty:?}"
                )));
            }
        }
        let mut seen_subtypes = BTreeSet::new();
        for subtype in &self.subtypes_all {
            if subtype.is_empty()
                || !subtype
                    .bytes()
                    .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_' || b == b'-')
            {
                return Err(invalid(format!(
                    "target-prohibition restriction subtype must be a non-empty lowercase token, got {subtype:?}"
                )));
            }
            if !seen_subtypes.insert(subtype.as_str()) {
                return Err(invalid(format!(
                    "target-prohibition restriction has duplicate subtype {subtype:?}"
                )));
            }
        }
        Ok(())
    }

    pub fn needs_source_facts(&self) -> bool {
        !self.colors_any.is_empty()
            || !self.colors_none.is_empty()
            || !self.types_all.is_empty()
            || !self.subtypes_all.is_empty()
    }

    /// Returns whether this restriction applies to the target described by
    /// `(target_ref, target_controller, target_zone, target_facts)` given the
    /// rule's battlefield source `(rule_source_ref, rule_source_controller, rule_source_attached_to)`.
    #[allow(clippy::too_many_arguments)]
    pub fn affects(
        &self,
        rule_source_ref: ObjectRef,
        rule_source_controller: SeatId,
        rule_source_attached_to: Option<AttachmentTarget>,
        target_ref: ObjectRef,
        target_controller: SeatId,
        target_zone: Zone,
        target_facts: &CharacteristicFacts,
    ) -> bool {
        match self.affected {
            TargetProhibitionAffected::Source => {
                target_zone == Zone::Battlefield && target_ref == rule_source_ref
            }
            TargetProhibitionAffected::AttachedCreature => {
                target_zone == Zone::Battlefield
                    && rule_source_attached_to == Some(AttachmentTarget::Object(target_ref))
                    && target_facts.has_type(CardType::Creature)
            }
            TargetProhibitionAffected::GraveyardCards => target_zone == Zone::Graveyard,
            TargetProhibitionAffected::ControlledCreatures => {
                target_zone == Zone::Battlefield
                    && target_controller == rule_source_controller
                    && target_facts.has_type(CardType::Creature)
            }
            TargetProhibitionAffected::Creatures => {
                target_zone == Zone::Battlefield && target_facts.has_type(CardType::Creature)
            }
        }
    }

    /// Returns whether this restriction blocks a targeting spell or ability with the
    /// given controller, stack kind, and optional source characteristics.
    pub fn matches_source(
        &self,
        rule_controller: SeatId,
        actor: SeatId,
        source_kind: TargetProhibitionSourceKind,
        source_facts: Option<&CharacteristicFacts>,
    ) -> bool {
        if !self.kinds.contains(&source_kind) {
            return false;
        }
        let relation_ok = match self.controller_relation {
            TargetProhibitionControllerRelation::Any => true,
            TargetProhibitionControllerRelation::ActingOpponent
            | TargetProhibitionControllerRelation::SourceOpponent => actor != rule_controller,
        };
        if !relation_ok {
            return false;
        }
        if !self.needs_source_facts() {
            return true;
        }
        let Some(facts) = source_facts else {
            return false;
        };
        if !self.colors_any.is_empty()
            && !facts.colors.iter().any(|color| self.colors_any.contains(color))
        {
            return false;
        }
        if !self.colors_none.is_empty()
            && facts
                .colors
                .iter()
                .any(|color| self.colors_none.contains(color))
        {
            return false;
        }
        if !self
            .types_all
            .iter()
            .all(|required| facts.has_type(*required))
        {
            return false;
        }
        if !self.subtypes_all.iter().all(|required| {
            facts
                .subtypes
                .iter()
                .any(|sub| sub.eq_ignore_ascii_case(required))
        }) {
            return false;
        }
        true
    }
}

/// Typed static rule for `ability.static.target-prohibition.v1`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TargetProhibitionRule {
    pub restrictions: Vec<TargetProhibitionRestriction>,
}

impl TargetProhibitionRule {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> Result<(), Error> {
        if self.restrictions.is_empty() {
            return Err(invalid(
                "target-prohibition rule requires at least one restriction",
            ));
        }
        for restriction in &self.restrictions {
            restriction.validate()?;
        }
        Ok(())
    }

    pub fn has_excludes_other_auras(&self) -> bool {
        self.restrictions.iter().any(|r| r.excludes_other_auras)
    }
}

fn validate_actual_color(color: ManaColor, label: &str) -> Result<(), Error> {
    if matches!(color, ManaColor::Colorless) {
        return Err(invalid(format!(
            "target-prohibition restriction {label} forbids colorless"
        )));
    }
    Ok(())
}

fn invalid(message: impl Into<String>) -> Error {
    Error::new(ErrorCode::InvalidArtifact, message)
}

fn classify_targeting_source_kind(
    state: &State,
    context: TargetContext,
) -> Option<TargetProhibitionSourceKind> {
    if let Some(stack_id) = context.source_stack {
        let entry = stack(state).iter().find(|entry| entry.id == stack_id)?;
        return match entry.object.kind {
            StackKind::Spell => Some(TargetProhibitionSourceKind::Spell),
            StackKind::ActivatedAbility | StackKind::TriggeredAbility => {
                Some(TargetProhibitionSourceKind::Ability)
            }
        };
    }
    let source_ref = context.source?;
    let source_card = state.object(source_ref).ok()?;
    if source_card.zone == Zone::Battlefield {
        Some(TargetProhibitionSourceKind::Ability)
    } else {
        Some(TargetProhibitionSourceKind::Spell)
    }
}

/// Returns `true` when any active battlefield permanent's `AbilityKind::TargetProhibition`
/// rule prohibits `context` from targeting `target_card` (CR 601.2c).
pub fn blocked_by_target_prohibitions(
    state: &State,
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    target_card: &Card,
    target_facts: &CharacteristicFacts,
    source_facts: Option<&CharacteristicFacts>,
) -> Result<bool, Error> {
    if !matches!(target_card.zone, Zone::Battlefield | Zone::Graveyard) {
        return Ok(false);
    }
    let Some(source_kind) = classify_targeting_source_kind(state, context) else {
        return Ok(false);
    };
    for permanent in state.battlefield() {
        let source_ref = permanent.reference();
        let Some(abilities) = active_source_abilities(frame, source_ref)? else {
            continue;
        };
        for ability in abilities.programs {
            let AbilityKind::TargetProhibition { rule } = &ability.kind else {
                continue;
            };
            for restriction in &rule.restrictions {
                if !restriction.affects(
                    source_ref,
                    permanent.controller,
                    permanent.attached_to,
                    target_card.reference(),
                    target_card.controller,
                    target_card.zone,
                    target_facts,
                ) {
                    continue;
                }
                if restriction.matches_source(
                    permanent.controller,
                    context.actor,
                    source_kind,
                    source_facts,
                ) {
                    return Ok(true);
                }
            }
        }
    }
    Ok(false)
}

/// Returns `true` when an active battlefield Aura/permanent with
/// `excludes_other_auras` prohibits `candidate_aura` from enchanting `target_object`
/// (CR 303.4, e.g. Anti-Magic Aura).
pub fn excludes_other_auras_for(
    frame: &CharacteristicRead<'_>,
    target_object: ObjectRef,
    candidate_aura: ObjectRef,
) -> Result<bool, Error> {
    let state = frame.state();
    let Ok(target_card) = state.object(target_object) else {
        return Ok(false);
    };
    let Some(target_facts) = frame.current(target_object)? else {
        return Ok(false);
    };
    for permanent in state.battlefield() {
        let source_ref = permanent.reference();
        if source_ref == candidate_aura {
            continue;
        }
        let Some(abilities) = active_source_abilities(frame, source_ref)? else {
            continue;
        };
        for ability in abilities.programs {
            let AbilityKind::TargetProhibition { rule } = &ability.kind else {
                continue;
            };
            if rule.restrictions.iter().any(|r| {
                r.excludes_other_auras
                    && r.affects(
                        source_ref,
                        permanent.controller,
                        permanent.attached_to,
                        target_card.reference(),
                        target_card.controller,
                        target_card.zone,
                        &target_facts,
                    )
            }) {
                return Ok(true);
            }
        }
    }
    Ok(false)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::ObjectId;

    fn obj_ref(id: u64) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation: 0,
        }
    }

    fn dummy_facts(
        reference: ObjectRef,
        controller: u8,
        types: Vec<CardType>,
        subtypes: Vec<&str>,
        colors: Vec<ManaColor>,
    ) -> CharacteristicFacts {
        CharacteristicFacts {
            reference,
            zone: Zone::Battlefield,
            controller: SeatId(u16::from(controller)),
            name: String::new(),
            types,
            subtypes: subtypes.into_iter().map(str::to_string).collect(),
            all_creature_types: false,
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            colors,
            mana_value: None,
            power: None,
            toughness: None,
            keywords: Vec::new(),
            protection: Vec::new(),
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            toxic_value: 0,
            declaration_rules: Vec::new(),
            band_qualities: Vec::new(),
        }
    }

    #[test]
    fn target_prohibition_rule_validates_v1_v2_and_rejects_invalid() {
        let ground_seal = TargetProhibitionRule {
            restrictions: vec![TargetProhibitionRestriction {
                schema_version: 1,
                affected: TargetProhibitionAffected::GraveyardCards,
                controller_relation: TargetProhibitionControllerRelation::Any,
                kinds: vec![
                    TargetProhibitionSourceKind::Ability,
                    TargetProhibitionSourceKind::Spell,
                ],
                colors_any: Vec::new(),
                colors_none: Vec::new(),
                types_all: Vec::new(),
                subtypes_all: Vec::new(),
                excludes_other_auras: false,
            }],
        };
        ground_seal.validate().expect("ground seal valid");
        let encoded = serde_json::to_string(&ground_seal).expect("serialize");
        let decoded: TargetProhibitionRule = serde_json::from_str(&encoded).expect("deserialize");
        assert_eq!(decoded, ground_seal);

        let anti_magic = TargetProhibitionRule {
            restrictions: vec![TargetProhibitionRestriction {
                schema_version: 2,
                affected: TargetProhibitionAffected::AttachedCreature,
                controller_relation: TargetProhibitionControllerRelation::Any,
                kinds: vec![TargetProhibitionSourceKind::Spell],
                colors_any: Vec::new(),
                colors_none: Vec::new(),
                types_all: Vec::new(),
                subtypes_all: Vec::new(),
                excludes_other_auras: true,
            }],
        };
        anti_magic.validate().expect("anti-magic aura valid");
        assert!(anti_magic.has_excludes_other_auras());

        // Reject empty restrictions
        assert!(TargetProhibitionRule { restrictions: vec![] }.validate().is_err());

        // Reject v1 with excludes_other_auras = true
        let mut bad_v1 = anti_magic.clone();
        bad_v1.restrictions[0].schema_version = 1;
        assert!(bad_v1.validate().is_err());

        // Reject overlapping colors_any / colors_none
        let mut overlap = ground_seal.clone();
        overlap.restrictions[0].colors_any = vec![ManaColor::Green];
        overlap.restrictions[0].colors_none = vec![ManaColor::Green];
        assert!(overlap.validate().is_err());

        // Reject colorless
        let mut colorless = ground_seal.clone();
        colorless.restrictions[0].colors_any = vec![ManaColor::Colorless];
        assert!(colorless.validate().is_err());

        // Reject unknown fields
        let unknown: Result<TargetProhibitionRule, _> = serde_json::from_str(
            r#"{"restrictions":[],"extra":true}"#,
        );
        assert!(unknown.is_err());
    }

    #[test]
    fn target_prohibition_matches_source_qualities_and_relations() {
        let rule_source = obj_ref(1);
        let gy_card = obj_ref(2);
        let opp_creature = obj_ref(3);
        let own_creature = obj_ref(4);

        let creature_facts =
            dummy_facts(own_creature, 0, vec![CardType::Creature], vec![], vec![]);
        let nongreen_spell =
            dummy_facts(obj_ref(10), 1, vec![CardType::Instant], vec![], vec![ManaColor::Black]);
        let green_spell =
            dummy_facts(obj_ref(11), 1, vec![CardType::Instant], vec![], vec![ManaColor::Green]);
        let aura_spell =
            dummy_facts(obj_ref(12), 1, vec![CardType::Enchantment], vec!["aura"], vec![ManaColor::White]);
        let artifact_ability =
            dummy_facts(obj_ref(13), 1, vec![CardType::Artifact], vec![], vec![]);

        // Ground Seal: graveyard only, any spell or ability
        let ground_seal = TargetProhibitionRestriction {
            schema_version: 1,
            affected: TargetProhibitionAffected::GraveyardCards,
            controller_relation: TargetProhibitionControllerRelation::Any,
            kinds: vec![
                TargetProhibitionSourceKind::Ability,
                TargetProhibitionSourceKind::Spell,
            ],
            colors_any: Vec::new(),
            colors_none: Vec::new(),
            types_all: Vec::new(),
            subtypes_all: Vec::new(),
            excludes_other_auras: false,
        };
        assert!(ground_seal.affects(
            rule_source,
            SeatId(0),
            None,
            gy_card,
            SeatId(1),
            Zone::Graveyard,
            &creature_facts,
        ));
        assert!(!ground_seal.affects(
            rule_source,
            SeatId(0),
            None,
            own_creature,
            SeatId(0),
            Zone::Battlefield,
            &creature_facts,
        ));
        assert!(ground_seal.matches_source(SeatId(0), SeatId(0), TargetProhibitionSourceKind::Spell, None));
        assert!(ground_seal.matches_source(SeatId(0), SeatId(1), TargetProhibitionSourceKind::Ability, None));

        // Gaea's Revenge: nongreen spells
        let gaea_spell = TargetProhibitionRestriction {
            schema_version: 1,
            affected: TargetProhibitionAffected::Source,
            controller_relation: TargetProhibitionControllerRelation::Any,
            kinds: vec![TargetProhibitionSourceKind::Spell],
            colors_any: Vec::new(),
            colors_none: vec![ManaColor::Green],
            types_all: Vec::new(),
            subtypes_all: Vec::new(),
            excludes_other_auras: false,
        };
        assert!(gaea_spell.affects(
            rule_source,
            SeatId(0),
            None,
            rule_source,
            SeatId(0),
            Zone::Battlefield,
            &creature_facts,
        ));
        assert!(!gaea_spell.affects(
            rule_source,
            SeatId(0),
            None,
            opp_creature,
            SeatId(1),
            Zone::Battlefield,
            &creature_facts,
        ));
        assert!(gaea_spell.matches_source(
            SeatId(0),
            SeatId(1),
            TargetProhibitionSourceKind::Spell,
            Some(&nongreen_spell),
        ));
        assert!(!gaea_spell.matches_source(
            SeatId(0),
            SeatId(1),
            TargetProhibitionSourceKind::Spell,
            Some(&green_spell),
        ));

        // Fiendslayer Paladin: black or red spells opponents control
        let fiendslayer = TargetProhibitionRestriction {
            schema_version: 1,
            affected: TargetProhibitionAffected::Source,
            controller_relation: TargetProhibitionControllerRelation::ActingOpponent,
            kinds: vec![TargetProhibitionSourceKind::Spell],
            colors_any: vec![ManaColor::Black, ManaColor::Red],
            colors_none: Vec::new(),
            types_all: Vec::new(),
            subtypes_all: Vec::new(),
            excludes_other_auras: false,
        };
        assert!(fiendslayer.matches_source(
            SeatId(0),
            SeatId(1),
            TargetProhibitionSourceKind::Spell,
            Some(&nongreen_spell),
        ));
        assert!(!fiendslayer.matches_source(
            SeatId(0),
            SeatId(0),
            TargetProhibitionSourceKind::Spell,
            Some(&nongreen_spell),
        ));

        // Bartel Runeaxe / Tetsuo Umezawa: Aura spells
        let no_auras = TargetProhibitionRestriction {
            schema_version: 1,
            affected: TargetProhibitionAffected::Source,
            controller_relation: TargetProhibitionControllerRelation::Any,
            kinds: vec![TargetProhibitionSourceKind::Spell],
            colors_any: Vec::new(),
            colors_none: Vec::new(),
            types_all: Vec::new(),
            subtypes_all: vec!["aura".to_string()],
            excludes_other_auras: false,
        };
        assert!(no_auras.matches_source(
            SeatId(0),
            SeatId(1),
            TargetProhibitionSourceKind::Spell,
            Some(&aura_spell),
        ));
        assert!(!no_auras.matches_source(
            SeatId(0),
            SeatId(1),
            TargetProhibitionSourceKind::Spell,
            Some(&nongreen_spell),
        ));

        // Artifact Ward: abilities from artifact sources
        let artifact_ward = TargetProhibitionRestriction {
            schema_version: 1,
            affected: TargetProhibitionAffected::AttachedCreature,
            controller_relation: TargetProhibitionControllerRelation::Any,
            kinds: vec![TargetProhibitionSourceKind::Ability],
            colors_any: Vec::new(),
            colors_none: Vec::new(),
            types_all: vec![CardType::Artifact],
            subtypes_all: Vec::new(),
            excludes_other_auras: false,
        };
        assert!(artifact_ward.matches_source(
            SeatId(0),
            SeatId(1),
            TargetProhibitionSourceKind::Ability,
            Some(&artifact_ability),
        ));
        assert!(!artifact_ward.matches_source(
            SeatId(0),
            SeatId(1),
            TargetProhibitionSourceKind::Spell,
            Some(&artifact_ability),
        ));
    }
}
