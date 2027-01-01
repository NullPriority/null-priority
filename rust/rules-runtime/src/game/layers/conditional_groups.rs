//! Reusable evaluation helpers for `#19` (`continuous.characteristics.conditional_recipients`).
//!
//! Handles mixed static continuous groups that combine characteristic modifiers
//! (Layer 6 keywords / protection / hexproof-from / Layer 7c P/T deltas / all creature types)
//! with combat declaration restrictions, goad posture, and untap-step rules gated by
//! distinct recipient roles and optional [`PublicCondition`] guards.
//!
//! # Wiring notes (not yet wired — standalone module)
//! - Module export: add `pub mod w9_conditional_groups;` (or `mod w9_conditional_groups;` with
//!   re-exports) in `rust/rules-runtime/src/game/layers.rs`.
//! - Lowering (`rust/rules-runtime/src/game/lowering/continuous.rs` around line 3268,
//!   `CAP_CONDITIONAL_RECIPIENTS`):
//!   - Extend `role` dispatch beyond `"source"` and `"other_creatures"` using
//!     [`ConditionalRecipientRole::parse`] when additional role strings are lowered.
//!   - Lower optional declaration-restriction, goad, and untap handler components into
//!     `ConditionalGroupMember` descriptors (or extend `QualifiedContinuousModifier` with
//!     optional `goad_policy` / `untap_policy` fields alongside existing `declaration_rules`).
//!   - Validate distinct role uniqueness via [`collect_distinct_roles`] (matching the
//!     existing `BTreeSet` check at `lowering/continuous.rs:3294`).
//! - Artifact schema (`rust/rules-runtime/src/game/artifacts/continuous.rs`):
//!   - `QualifiedContinuousModifier` already carries `condition`, `declaration_rules`,
//!     `protection`, `hexproof_from`, `all_creature_types`, and `base.modifier`.
//!   - Add `#[serde(default)]` fields only if persistent artifact serialization of
//!     `GoadPolicy` / `UntapPolicy` is required.
//! - Validation & the 6 strict wave-6 `qualified modifier has no qualifier` cards
//!   (`artifacts/continuous.rs:824`):
//!   - *Wall Crawl* (`static-query-anthem-bound-rules-v1`),
//!   - *Frost Fair Lure Fish* (`static-query-keywords-bound-rules-v1`),
//!   - *Hold the Gates* (`continuous-public-query-anthem-v1`),
//!   - *Akroma's Memorial* (`continuous-fixed-query-keywords-and-color-protection-v1`),
//!   - *Coppercoat Vanguard* (`continuous-fixed-query-anthem-and-ward-v1`),
//!   - *Tenza, Godo's Maul* (`attached-base-with-conditionals-v1`).
//!   All six emit a multi-handler `qualified_continuous_group` that pairs an unqualified
//!   base modifier (fixed anthem, keyword grant, or attached base stats) with qualified
//!   siblings (bound declaration rules, live quantity, color protection, ward, or
//!   public-state conditionals). Use [`validate_conditional_group`] /
//!   [`validate_group_member`] to admit unqualified base members only when paired with a
//!   qualified sibling in the same group (or carrying an explicit member condition / mixed
//!   payload).
//! - Remaining wave-6 conditional-recipient gaps:
//!   - *Angelic Field Marshal* / *Sylvan Advocate*: `unsupported conditional modifier
//!     recipient role` (`lowering/continuous.rs:4173`).
//!   - *Homicidal Seclusion*: unexpected extra fields on `continuous-conditional-recipients-v1`.
//!   - *Skyhunter Strike Force*: `continuous.characteristics.public-state-keywords.v1` v7
//!     missing required key `"condition"`.
//!   - *Demon of Wailing Agonies* / *Tyrant's Familiar* / *Stormsurge Kraken*:
//!     `unsupported fixed-query public-state target` on `continuous-public-conditional-typed-grant-v1`.
//! - Layer evaluation (`rust/rules-runtime/src/game/layers/modifiers.rs`):
//!   - Call [`evaluate_conditional_group_for_recipient`] to fold active conditional group
//!     members for a given `(source, recipient)` pair using live `public_condition_holds`.
//! - Combat / Untap consumers:
//!   - `combat/declaration_rules.rs`: consume `EvaluatedGroupEffects::declaration_rules`.
//!   - `combat/attack_obligations.rs` / `state/goad.rs`: consume `goad_active` /
//!     `goad_controller` alongside committed `State::goad_designations_for`.
//!   - Untap step (`scheduler/turn.rs` / `layers/phasing.rs`): consume
//!     `EvaluatedGroupEffects::untap_policy` merged via [`merge_untap_policies`] (CR 101.2:
//!     "can't beats can").

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use super::predicates::MatchContext;
use super::quantities::public_condition_holds;
use crate::game::artifacts::continuous::{
    GrantedAbility, HexproofQuality, QualifiedContinuousModifier,
};
use crate::game::artifacts::protection::ProtectionQuality;
use crate::game::artifacts::quantity::PublicCondition;
use crate::game::artifacts::{Catalog, Keyword, ManaColor};
use crate::game::combat::declaration_rules::DeclarationRestriction;
use crate::game::state::{ObjectRef, SeatId, State};
use crate::game::wire::{Error, ErrorCode};

/// Distinct recipient roles recognized within a conditional continuous group.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ConditionalRecipientRole {
    /// Only the source permanent itself.
    Source,
    /// Other creatures controlled by the source's controller.
    OtherCreatures,
    /// The permanent the source Aura/Equipment/Fortification is currently attached to.
    AttachedObject,
    /// All creatures controlled by the source's controller (including the source).
    ControlledCreatures,
    /// All creatures on the battlefield regardless of controller.
    AllCreatures,
    /// Creatures controlled by opponents of the source's controller.
    OpponentsCreatures,
}

impl ConditionalRecipientRole {
    /// Parse a wire role string emitted by `lowering/continuous.rs`.
    pub fn parse(raw: &str) -> Option<Self> {
        match raw {
            "source" => Some(Self::Source),
            "other_creatures" => Some(Self::OtherCreatures),
            "attached_object" | "attached" => Some(Self::AttachedObject),
            "controlled_creatures" => Some(Self::ControlledCreatures),
            "all_creatures" => Some(Self::AllCreatures),
            "opponents_creatures" => Some(Self::OpponentsCreatures),
            _ => None,
        }
    }

    /// Canonical wire identifier matching `serde(rename_all = "snake_case")`.
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Source => "source",
            Self::OtherCreatures => "other_creatures",
            Self::AttachedObject => "attached_object",
            Self::ControlledCreatures => "controlled_creatures",
            Self::AllCreatures => "all_creatures",
            Self::OpponentsCreatures => "opponents_creatures",
        }
    }
}

/// Static or conditional goad posture supplied by a group member.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GoadPolicy {
    #[default]
    None,
    /// Recipient is treated as goaded by the source's controller while the condition holds.
    GoadedBySourceController,
    /// Recipient is treated as goaded by its own controller's opponent(s).
    GoadedByOpponents,
}

/// Static or conditional untap-step posture supplied by a group member.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum UntapPolicy {
    #[default]
    Normal,
    /// Recipient untaps during each other player's untap step as well ("can").
    UntapDuringEachUntapStep,
    /// Recipient doesn't untap during its controller's untap step ("can't" — beats "can").
    DoesntUntapDuringControllerUntap,
}

/// Merge two untap policies using CR 101.2 ("can't beats can") precedence.
pub const fn merge_untap_policies(current: UntapPolicy, next: UntapPolicy) -> UntapPolicy {
    match (current, next) {
        (UntapPolicy::DoesntUntapDuringControllerUntap, _)
        | (_, UntapPolicy::DoesntUntapDuringControllerUntap) => {
            UntapPolicy::DoesntUntapDuringControllerUntap
        }
        (UntapPolicy::UntapDuringEachUntapStep, _)
        | (_, UntapPolicy::UntapDuringEachUntapStep) => UntapPolicy::UntapDuringEachUntapStep,
        (UntapPolicy::Normal, UntapPolicy::Normal) => UntapPolicy::Normal,
    }
}

/// One branch of a `continuous.characteristics.conditional_recipients` group.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ConditionalGroupMember {
    pub role: ConditionalRecipientRole,
    /// Optional explicit guard overriding or supplementing `modifier.condition`.
    pub condition: Option<PublicCondition>,
    /// Underlying continuous characteristic modifier.
    pub modifier: QualifiedContinuousModifier,
    /// Extra declaration restrictions contributed when this branch is active.
    pub declaration_rules: Vec<DeclarationRestriction>,
    /// Optional static goad effect contributed when this branch is active.
    pub goad_policy: GoadPolicy,
    /// Optional untap-step modifier contributed when this branch is active.
    pub untap_policy: UntapPolicy,
}

impl ConditionalGroupMember {
    /// Construct a member from a `QualifiedContinuousModifier`, lifting its `condition`.
    pub fn from_qualified(
        role: ConditionalRecipientRole,
        modifier: QualifiedContinuousModifier,
    ) -> Self {
        let condition = modifier.condition.clone();
        Self {
            role,
            condition,
            modifier,
            declaration_rules: Vec::new(),
            goad_policy: GoadPolicy::None,
            untap_policy: UntapPolicy::Normal,
        }
    }

    /// True if this member carries any non-characteristic combat, goad, or untap payload.
    pub fn has_mixed_ability_payload(&self) -> bool {
        !self.declaration_rules.is_empty()
            || !self.modifier.declaration_rules.is_empty()
            || self.goad_policy != GoadPolicy::None
            || self.untap_policy != UntapPolicy::Normal
    }

    /// Return the effective guard condition for this member, if any.
    pub fn effective_condition(&self) -> Option<&PublicCondition> {
        self.condition.as_ref().or(self.modifier.condition.as_ref())
    }

    /// True if this member carries any qualifier on itself, its underlying
    /// [`QualifiedContinuousModifier`], or its mixed ability payload.
    pub fn has_effective_qualifier(&self) -> bool {
        self.condition.is_some()
            || self.modifier.has_qualifier()
            || self.has_mixed_ability_payload()
    }
}

/// Aggregated effects of all active branches for one `(source, recipient)` pair.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct EvaluatedGroupEffects {
    pub power_delta: i32,
    pub toughness_delta: i32,
    pub keywords: Vec<Keyword>,
    pub protection: Vec<ProtectionQuality>,
    pub hexproof_from: Vec<ManaColor>,
    pub hexproof_from_qualities: Vec<HexproofQuality>,
    pub granted_abilities: Vec<GrantedAbility>,
    pub declaration_rules: Vec<DeclarationRestriction>,
    pub goad_active: bool,
    pub goad_controller: Option<SeatId>,
    pub untap_policy: UntapPolicy,
    pub all_creature_types: bool,
    pub matched_roles: Vec<ConditionalRecipientRole>,
}

impl EvaluatedGroupEffects {
    /// True if no branch contributed any active effect for the recipient.
    pub fn is_empty(&self) -> bool {
        self.matched_roles.is_empty()
    }
}

/// Check whether `recipient` satisfies the structural scope of `role`.
pub fn recipient_role_matches(
    role: ConditionalRecipientRole,
    source: ObjectRef,
    recipient: ObjectRef,
    source_controller: SeatId,
    recipient_controller: SeatId,
    attached_to: Option<ObjectRef>,
) -> bool {
    match role {
        ConditionalRecipientRole::Source => recipient == source,
        ConditionalRecipientRole::OtherCreatures => {
            recipient != source && recipient_controller == source_controller
        }
        ConditionalRecipientRole::AttachedObject => attached_to == Some(recipient),
        ConditionalRecipientRole::ControlledCreatures => recipient_controller == source_controller,
        ConditionalRecipientRole::AllCreatures => true,
        ConditionalRecipientRole::OpponentsCreatures => recipient_controller != source_controller,
    }
}

/// Validate that every member in a group declares a distinct [`ConditionalRecipientRole`].
///
/// Mirrors the uniqueness guard in `lowering/continuous.rs` (`CAP_CONDITIONAL_RECIPIENTS`).
pub fn collect_distinct_roles(
    members: &[ConditionalGroupMember],
) -> Result<Vec<ConditionalRecipientRole>, Error> {
    let mut seen = BTreeSet::new();
    let mut ordered = Vec::with_capacity(members.len());
    for member in members {
        if !seen.insert(member.role) {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                format!(
                    "conditional group contains duplicate recipient role: {}",
                    member.role.as_str()
                ),
            ));
        }
        ordered.push(member.role);
    }
    Ok(ordered)
}

/// True if any member in the group mixes static continuous effects with
/// declaration restrictions, goad posture, or untap-step overrides.
pub fn has_mixed_group_components(members: &[ConditionalGroupMember]) -> bool {
    members
        .iter()
        .any(ConditionalGroupMember::has_mixed_ability_payload)
}

/// True if at least one member in the group is an unqualified base continuous modifier.
pub fn has_unqualified_base_member(members: &[ConditionalGroupMember]) -> bool {
    members
        .iter()
        .any(|member| !member.has_effective_qualifier())
}

/// Validate one member of a conditional or multi-handler continuous group.
///
/// Mirrors `QualifiedContinuousModifier::validate` while allowing an unqualified base
/// modifier when `allow_unqualified_base` is true (as in the six wave-6
/// `qualified_continuous_group` cards that pair a plain anthem, keyword grant, or
/// attached base modifier with qualified sibling handlers).
pub fn validate_group_member(
    member: &ConditionalGroupMember,
    schema_version: u16,
    allow_unqualified_base: bool,
) -> Result<(), Error> {
    if member.modifier.has_qualifier() {
        member.modifier.validate(schema_version)?;
    } else if !allow_unqualified_base
        && member.condition.is_none()
        && !member.has_mixed_ability_payload()
    {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "qualified modifier has no qualifier",
        ));
    }
    if let Some(condition) = &member.condition {
        condition.validate()?;
    }
    for rule in &member.declaration_rules {
        rule.validate(schema_version)?;
    }
    Ok(())
}

/// Validate all members of a multi-handler continuous group.
///
/// Unqualified base members are permitted in multi-member groups when at least
/// one sibling carries an effective qualifier, or under `schema_version >= 6`
/// for multi-member plain continuous groups (e.g., Scion of Draco). Standalone
/// unqualified modifiers and pre-v6 all-unqualified groups are still rejected
/// with `"qualified modifier has no qualifier"`.
pub fn validate_conditional_group(
    members: &[ConditionalGroupMember],
    schema_version: u16,
) -> Result<(), Error> {
    let allow_unqualified = members.len() >= 2
        && (schema_version >= 6
            || members
                .iter()
                .any(ConditionalGroupMember::has_effective_qualifier));
    for member in members {
        validate_group_member(member, schema_version, allow_unqualified)?;
    }
    Ok(())
}

/// Context identifying the source and recipient of a conditional group evaluation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct GroupRecipientContext {
    pub source: ObjectRef,
    pub recipient: ObjectRef,
    pub source_controller: SeatId,
    pub recipient_controller: SeatId,
    pub attached_to: Option<ObjectRef>,
}

/// Fold a single active member's payload into `out`.
fn fold_member(
    out: &mut EvaluatedGroupEffects,
    member: &ConditionalGroupMember,
    source_controller: SeatId,
) {
    let base_mod = &member.modifier.base.modifier;
    out.power_delta = out.power_delta.saturating_add(base_mod.power);
    out.toughness_delta = out.toughness_delta.saturating_add(base_mod.toughness);

    for keyword in &base_mod.keywords {
        if !out.keywords.contains(keyword) {
            out.keywords.push(*keyword);
        }
    }
    for quality in &member.modifier.protection {
        if !out.protection.contains(quality) {
            out.protection.push(quality.clone());
        }
    }
    for color in &member.modifier.hexproof_from {
        if !out.hexproof_from.contains(color) {
            out.hexproof_from.push(*color);
        }
    }
    for quality in &member.modifier.hexproof_from_qualities {
        if !out.hexproof_from_qualities.contains(quality) {
            out.hexproof_from_qualities.push(*quality);
        }
    }
    for ability in &member.modifier.granted_abilities {
        // CR 702.21a: Ward instances stack; other granted abilities deduplicate.
        let is_ward = matches!(
            ability,
            GrantedAbility::WardGeneric { .. }
                | GrantedAbility::WardLife { .. }
                | GrantedAbility::WardCollectEvidence { .. }
                | GrantedAbility::WardDiscardOrGeneric { .. }
                | GrantedAbility::WardDiscardOne | GrantedAbility::WardDiscardRandom
                | GrantedAbility::WardSacrifice { .. }
                | GrantedAbility::WardSacrificePermanent
        );
        if is_ward || !out.granted_abilities.contains(ability) {
            out.granted_abilities.push(ability.clone());
        }
    }
    for rule in member
        .modifier
        .declaration_rules
        .iter()
        .chain(member.declaration_rules.iter())
    {
        if !out.declaration_rules.contains(rule) {
            out.declaration_rules.push(rule.clone());
        }
    }

    match member.goad_policy {
        GoadPolicy::None => {}
        GoadPolicy::GoadedBySourceController => {
            out.goad_active = true;
            if out.goad_controller.is_none() {
                out.goad_controller = Some(source_controller);
            }
        }
        GoadPolicy::GoadedByOpponents => {
            out.goad_active = true;
        }
    }

    out.untap_policy = merge_untap_policies(out.untap_policy, member.untap_policy);
    out.all_creature_types |= member.modifier.all_creature_types;
    out.matched_roles.push(member.role);
}

/// Evaluate a conditional recipient group using a caller-supplied condition predicate.
///
/// Useful for unit tests, static projections, and callers that have already evaluated
/// [`PublicCondition`] values at a layer boundary.
pub fn evaluate_conditional_group_with_predicate<F>(
    members: &[ConditionalGroupMember],
    ctx: GroupRecipientContext,
    mut condition_holds: F,
) -> EvaluatedGroupEffects
where
    F: FnMut(&PublicCondition) -> bool,
{
    let mut out = EvaluatedGroupEffects::default();
    for member in members {
        if !recipient_role_matches(
            member.role,
            ctx.source,
            ctx.recipient,
            ctx.source_controller,
            ctx.recipient_controller,
            ctx.attached_to,
        ) {
            continue;
        }
        let active = member
            .effective_condition()
            .is_none_or(&mut condition_holds);
        if active {
            fold_member(&mut out, member, ctx.source_controller);
        }
    }
    out
}

/// Evaluate a conditional recipient group against live game `state` and `catalog`.
pub fn evaluate_conditional_group_for_recipient(
    state: &State,
    catalog: &Catalog,
    members: &[ConditionalGroupMember],
    ctx: GroupRecipientContext,
) -> Result<EvaluatedGroupEffects, Error> {
    let match_ctx = MatchContext {
        controller: ctx.source_controller,
        source: Some(ctx.source),
    };
    let mut out = EvaluatedGroupEffects::default();
    for member in members {
        if !recipient_role_matches(
            member.role,
            ctx.source,
            ctx.recipient,
            ctx.source_controller,
            ctx.recipient_controller,
            ctx.attached_to,
        ) {
            continue;
        }
        let active = match member.effective_condition() {
            Some(condition) => {
                public_condition_holds(state, catalog, condition, match_ctx, Some(ctx.recipient))?
            }
            None => true,
        };
        if active {
            fold_member(&mut out, member, ctx.source_controller);
        }
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::continuous::{ContinuousModifier, RecipientBinding};
    use crate::game::artifacts::{CardType, ObjectPredicate};
    use crate::game::layers::Modifier;
    use crate::game::state::{ObjectId, Zone};

    fn obj(id: u64) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation: 1,
        }
    }

    fn creature_predicate() -> ObjectPredicate {
        ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        }
    }

    fn qualified(
        power: i32,
        toughness: i32,
        keywords: Vec<Keyword>,
        condition: Option<PublicCondition>,
    ) -> QualifiedContinuousModifier {
        QualifiedContinuousModifier {
            base: ContinuousModifier {
                recipients: RecipientBinding::Battlefield {
                    predicate: creature_predicate(),
                },
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power,
                    toughness,
                    keywords,
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
            },
            condition,
            quantity: None,
            exclude_recipient_from_quantity: false,
            recipient_quantity: None,
            protection: Vec::new(),
            declaration_rules: Vec::new(),
            form: None,
            form_changes: Vec::new(),
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            granted_abilities: Vec::new(),
            all_creature_types: false,
            leveler_bands: None,
            control_change: None,
            station_symbols: None,
        }
    }

    #[test]
    fn role_parse_and_roundtrip() {
        for role in [
            ConditionalRecipientRole::Source,
            ConditionalRecipientRole::OtherCreatures,
            ConditionalRecipientRole::AttachedObject,
            ConditionalRecipientRole::ControlledCreatures,
            ConditionalRecipientRole::AllCreatures,
            ConditionalRecipientRole::OpponentsCreatures,
        ] {
            assert_eq!(ConditionalRecipientRole::parse(role.as_str()), Some(role));
        }
        assert_eq!(
            ConditionalRecipientRole::parse("attached"),
            Some(ConditionalRecipientRole::AttachedObject)
        );
        assert_eq!(ConditionalRecipientRole::parse("unknown_role"), None);
    }

    #[test]
    fn recipient_role_matching_boundaries() {
        let source = obj(10);
        let ally = obj(20);
        let foe = obj(30);
        let p0 = SeatId(0);
        let p1 = SeatId(1);

        assert!(recipient_role_matches(
            ConditionalRecipientRole::Source,
            source,
            source,
            p0,
            p0,
            None
        ));
        assert!(!recipient_role_matches(
            ConditionalRecipientRole::Source,
            source,
            ally,
            p0,
            p0,
            None
        ));
        assert!(!recipient_role_matches(
            ConditionalRecipientRole::OtherCreatures,
            source,
            source,
            p0,
            p0,
            None
        ));
        assert!(recipient_role_matches(
            ConditionalRecipientRole::OtherCreatures,
            source,
            ally,
            p0,
            p0,
            None
        ));
        assert!(!recipient_role_matches(
            ConditionalRecipientRole::OtherCreatures,
            source,
            foe,
            p0,
            p1,
            None
        ));
        assert!(recipient_role_matches(
            ConditionalRecipientRole::AttachedObject,
            source,
            ally,
            p0,
            p0,
            Some(ally)
        ));
        assert!(recipient_role_matches(
            ConditionalRecipientRole::OpponentsCreatures,
            source,
            foe,
            p0,
            p1,
            None
        ));
        assert!(recipient_role_matches(
            ConditionalRecipientRole::AllCreatures,
            source,
            foe,
            p0,
            p1,
            None
        ));
    }

    #[test]
    fn merge_untap_policies_cant_beats_can() {
        assert_eq!(
            merge_untap_policies(UntapPolicy::Normal, UntapPolicy::Normal),
            UntapPolicy::Normal
        );
        assert_eq!(
            merge_untap_policies(UntapPolicy::Normal, UntapPolicy::UntapDuringEachUntapStep),
            UntapPolicy::UntapDuringEachUntapStep
        );
        assert_eq!(
            merge_untap_policies(
                UntapPolicy::UntapDuringEachUntapStep,
                UntapPolicy::DoesntUntapDuringControllerUntap
            ),
            UntapPolicy::DoesntUntapDuringControllerUntap
        );
        assert_eq!(
            merge_untap_policies(
                UntapPolicy::DoesntUntapDuringControllerUntap,
                UntapPolicy::UntapDuringEachUntapStep
            ),
            UntapPolicy::DoesntUntapDuringControllerUntap
        );
    }

    #[test]
    fn collect_distinct_roles_rejects_duplicates() {
        let m1 = ConditionalGroupMember::from_qualified(
            ConditionalRecipientRole::Source,
            qualified(1, 1, vec![], None),
        );
        let m2 = ConditionalGroupMember::from_qualified(
            ConditionalRecipientRole::OtherCreatures,
            qualified(1, 1, vec![], None),
        );
        assert_eq!(
            collect_distinct_roles(&[m1.clone(), m2]).unwrap(),
            vec![
                ConditionalRecipientRole::Source,
                ConditionalRecipientRole::OtherCreatures
            ]
        );
        let err = collect_distinct_roles(&[m1.clone(), m1]).unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidArtifact);
    }

    #[test]
    fn mixed_group_evaluation_folds_stats_keywords_rules_goad_and_untap() {
        let source = obj(1);
        let ally = obj(2);
        let foe = obj(3);
        let p0 = SeatId(0);
        let p1 = SeatId(1);

        let mut source_member = ConditionalGroupMember::from_qualified(
            ConditionalRecipientRole::Source,
            qualified(
                2,
                2,
                vec![Keyword::Vigilance],
                Some(PublicCondition::ControllerCreatedTokenThisTurn),
            ),
        );
        source_member.declaration_rules.push(DeclarationRestriction::CantBlock);

        let mut other_member = ConditionalGroupMember::from_qualified(
            ConditionalRecipientRole::OtherCreatures,
            qualified(1, 0, vec![Keyword::Haste, Keyword::Vigilance], None),
        );
        other_member.untap_policy = UntapPolicy::UntapDuringEachUntapStep;

        let mut foe_member = ConditionalGroupMember::from_qualified(
            ConditionalRecipientRole::OpponentsCreatures,
            qualified(0, 0, vec![], Some(PublicCondition::ControllerControlsOwnCommander)),
        );
        foe_member.goad_policy = GoadPolicy::GoadedBySourceController;
        foe_member.untap_policy = UntapPolicy::DoesntUntapDuringControllerUntap;
        foe_member.declaration_rules.push(DeclarationRestriction::CantAttack);

        let group = vec![source_member, other_member, foe_member];
        assert!(has_mixed_group_components(&group));

        // Source when condition holds
        let src_effects = evaluate_conditional_group_with_predicate(
            &group,
            GroupRecipientContext {
                source,
                recipient: source,
                source_controller: p0,
                recipient_controller: p0,
                attached_to: None,
            },
            |cond| matches!(cond, PublicCondition::ControllerCreatedTokenThisTurn),
        );
        assert_eq!(src_effects.power_delta, 2);
        assert_eq!(src_effects.toughness_delta, 2);
        assert_eq!(src_effects.keywords, vec![Keyword::Vigilance]);
        assert_eq!(
            src_effects.declaration_rules,
            vec![DeclarationRestriction::CantBlock]
        );
        assert!(!src_effects.goad_active);
        assert_eq!(src_effects.untap_policy, UntapPolicy::Normal);
        assert_eq!(src_effects.matched_roles, vec![ConditionalRecipientRole::Source]);

        // Source when condition fails
        let src_inactive = evaluate_conditional_group_with_predicate(
            &group,
            GroupRecipientContext {
                source,
                recipient: source,
                source_controller: p0,
                recipient_controller: p0,
                attached_to: None,
            },
            |_| false,
        );
        assert!(src_inactive.is_empty());

        // Opponent creature when commander condition holds
        let foe_effects = evaluate_conditional_group_with_predicate(
            &group,
            GroupRecipientContext {
                source,
                recipient: foe,
                source_controller: p0,
                recipient_controller: p1,
                attached_to: None,
            },
            |cond| matches!(cond, PublicCondition::ControllerControlsOwnCommander),
        );
        assert!(foe_effects.goad_active);
        assert_eq!(foe_effects.goad_controller, Some(p0));
        assert_eq!(
            foe_effects.untap_policy,
            UntapPolicy::DoesntUntapDuringControllerUntap
        );
        assert_eq!(
            foe_effects.declaration_rules,
            vec![DeclarationRestriction::CantAttack]
        );

        // Ally creature gets unconditional other_creatures grant
        let ally_effects = evaluate_conditional_group_with_predicate(
            &group,
            GroupRecipientContext {
                source,
                recipient: ally,
                source_controller: p0,
                recipient_controller: p0,
                attached_to: None,
            },
            |_| false,
        );
        assert_eq!(ally_effects.power_delta, 1);
        assert_eq!(ally_effects.toughness_delta, 0);
        assert_eq!(ally_effects.keywords, vec![Keyword::Haste, Keyword::Vigilance]);
        assert_eq!(ally_effects.untap_policy, UntapPolicy::UntapDuringEachUntapStep);
    }

    #[test]
    fn unqualified_base_member_allowed_only_with_qualified_sibling() {
        let base_anthem = ConditionalGroupMember::from_qualified(
            ConditionalRecipientRole::ControlledCreatures,
            qualified(1, 1, vec![], None),
        );
        assert!(!base_anthem.has_effective_qualifier());

        // Standalone unqualified modifier is still rejected.
        let err = validate_conditional_group(std::slice::from_ref(&base_anthem), 6).unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidArtifact);
        assert_eq!(err.detail, "qualified modifier has no qualifier");

        // Wall Crawl shape: unqualified anthem + qualified bound declaration rules.
        let mut bound_rules = qualified(0, 0, vec![], None);
        bound_rules
            .declaration_rules
            .push(DeclarationRestriction::CantBeBlocked);
        let wall_crawl_group = vec![
            base_anthem.clone(),
            ConditionalGroupMember::from_qualified(
                ConditionalRecipientRole::ControlledCreatures,
                bound_rules,
            ),
        ];
        assert!(has_unqualified_base_member(&wall_crawl_group));
        assert!(validate_conditional_group(&wall_crawl_group, 6).is_ok());

        // Two unqualified members are allowed under v6 (e.g. Scion of Draco) and rejected pre-v6.
        let two_plain = vec![base_anthem.clone(), base_anthem];
        assert!(validate_conditional_group(&two_plain, 6).is_ok());
        assert_eq!(
            validate_conditional_group(&two_plain, 5)
                .unwrap_err()
                .detail,
            "qualified modifier has no qualifier"
        );
    }

    #[test]
    fn folds_coppercoat_ward_stacking_and_hexproof_qualities() {
        let source = obj(1);
        let ally = obj(2);
        let p0 = SeatId(0);

        let base_anthem = ConditionalGroupMember::from_qualified(
            ConditionalRecipientRole::OtherCreatures,
            qualified(1, 1, vec![], None),
        );
        let mut ward_and_hexproof = qualified(0, 0, vec![], None);
        ward_and_hexproof
            .granted_abilities
            .push(GrantedAbility::WardGeneric { mana_cost: 1 });
        ward_and_hexproof
            .granted_abilities
            .push(GrantedAbility::Flash);
        ward_and_hexproof
            .hexproof_from_qualities
            .push(HexproofQuality::Color {
                color: ManaColor::Black,
            });
        let mut second_ward_and_flash = qualified(0, 0, vec![], None);
        second_ward_and_flash
            .granted_abilities
            .push(GrantedAbility::WardGeneric { mana_cost: 1 });
        second_ward_and_flash
            .granted_abilities
            .push(GrantedAbility::Flash);
        second_ward_and_flash
            .hexproof_from_qualities
            .push(HexproofQuality::Color {
                color: ManaColor::Black,
            });

        let group = vec![
            base_anthem,
            ConditionalGroupMember::from_qualified(
                ConditionalRecipientRole::OtherCreatures,
                ward_and_hexproof,
            ),
            ConditionalGroupMember::from_qualified(
                ConditionalRecipientRole::OtherCreatures,
                second_ward_and_flash,
            ),
        ];
        assert!(validate_conditional_group(&group, 6).is_ok());

        let effects = evaluate_conditional_group_with_predicate(
            &group,
            GroupRecipientContext {
                source,
                recipient: ally,
                source_controller: p0,
                recipient_controller: p0,
                attached_to: None,
            },
            |_| false,
        );
        assert_eq!(effects.power_delta, 1);
        assert_eq!(effects.toughness_delta, 1);
        assert_eq!(
            effects.granted_abilities,
            vec![
                GrantedAbility::WardGeneric { mana_cost: 1 },
                GrantedAbility::Flash,
                GrantedAbility::WardGeneric { mana_cost: 1 },
            ]
        );
        assert_eq!(
            effects.hexproof_from_qualities,
            vec![HexproofQuality::Color {
                color: ManaColor::Black
            }]
        );
    }

    #[test]
    fn tenza_attached_base_with_two_conditionals_evaluates_incrementally() {
        let eq = obj(5);
        let bearer = obj(6);
        let p0 = SeatId(0);

        let base = ConditionalGroupMember::from_qualified(
            ConditionalRecipientRole::AttachedObject,
            qualified(1, 1, vec![], None),
        );
        let cond_a = ConditionalGroupMember::from_qualified(
            ConditionalRecipientRole::AttachedObject,
            qualified(
                2,
                2,
                vec![],
                Some(PublicCondition::ControllerControlsOwnCommander),
            ),
        );
        let cond_b = ConditionalGroupMember::from_qualified(
            ConditionalRecipientRole::AttachedObject,
            qualified(
                0,
                0,
                vec![Keyword::Trample],
                Some(PublicCondition::ControllerCreatedTokenThisTurn),
            ),
        );
        let group = vec![base, cond_a, cond_b];
        assert!(validate_conditional_group(&group, 6).is_ok());

        let ctx = GroupRecipientContext {
            source: eq,
            recipient: bearer,
            source_controller: p0,
            recipient_controller: p0,
            attached_to: Some(bearer),
        };
        let base_only = evaluate_conditional_group_with_predicate(&group, ctx, |_| false);
        assert_eq!(base_only.power_delta, 1);
        assert_eq!(base_only.toughness_delta, 1);
        assert!(base_only.keywords.is_empty());

        let all_on = evaluate_conditional_group_with_predicate(&group, ctx, |_| true);
        assert_eq!(all_on.power_delta, 3);
        assert_eq!(all_on.toughness_delta, 3);
        assert_eq!(all_on.keywords, vec![Keyword::Trample]);
    }
}
