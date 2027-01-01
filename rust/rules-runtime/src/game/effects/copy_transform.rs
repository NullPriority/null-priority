//! Reusable V6 copy-token override, *Mishra, Eminent One* temporary warform
//! copy-token, and CR 712.8 / CR 707.2 copy-layer preservation helpers.
//!
//! Standalone module — not yet wired into `game/effects.rs`. See the module
//! wiring notes returned with this artifact for the exact `mod w9_copy_transform;`
//! declaration and dispatch sites.

use std::collections::BTreeSet;

use super::{effect_error, invalid_artifact, invalid_state};
use crate::game::artifacts::instruction::{CopySpecOrigin, TokenCleanup, TokenCopyException};
use crate::game::artifacts::{CardId, CardType, Catalog, Keyword};
use crate::game::layers::{self, Modifier};
use crate::game::scheduler::{self, StackEntry, Step, TurnGrantSource};
use crate::game::state::{CopiedTokenForm, FaceState, ObjectKind, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

/// Canonical name used by *Mishra, Eminent One*'s copied artifact-creature token.
pub const MISHRA_WARFORM_NAME: &str = "Mishra's Warform";

/// Canonical subtype used by *Mishra, Eminent One*'s copied artifact-creature token.
pub const MISHRA_WARFORM_SUBTYPE: &str = "construct";

/// Characteristic overrides applied on top of a CR 707.2 `CreateTokenCopy` plan
/// (CR 707.9a / CR 707.9b "except ..." clauses).
///
/// The underlying `State::create_token_copy_of_permanent` API currently stores
/// `additional_type: Option<CardType>` (admitted values: `None | Some(CardType::Artifact)`).
/// Name, full type-line replacement, subtype replacement, and P/T overrides are
/// represented here as typed V6 data so callers and future Layer 1 wiring share
/// a single validated contract.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TokenCopyOverrides {
    /// Additive card type persisted into `CopiedTokenForm::additional_type`.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub additional_type: Option<CardType>,
    /// Optional replacement name (e.g. `"Mishra's Warform"`).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub override_name: Option<String>,
    /// Optional replacement card types (e.g. `[Artifact, Creature]`).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub override_types: Option<Vec<CardType>>,
    /// Optional replacement subtypes (e.g. `["construct"]`).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub override_subtypes: Option<Vec<String>>,
    /// Optional replacement base power/toughness (e.g. `(4, 4)`).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub override_pt: Option<(i32, i32)>,
    /// Keywords granted until end of turn in Layer 6 (e.g. `[Keyword::Haste]`).
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub granted_keywords: Vec<Keyword>,
    /// Delayed cleanup scheduled on `ScheduledEndCleanupQueue`.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub cleanup: Option<TokenCleanup>,
}

impl TokenCopyOverrides {
    /// Returns the *Mishra, Eminent One* copy-token preset:
    /// a 4/4 Construct artifact creature named "Mishra's Warform" that gains
    /// haste until end of turn and is sacrificed at the beginning of the next
    /// end step.
    pub fn mishra_warform() -> Self {
        Self {
            additional_type: Some(CardType::Artifact),
            override_name: Some(MISHRA_WARFORM_NAME.to_string()),
            override_types: Some(vec![CardType::Artifact, CardType::Creature]),
            override_subtypes: Some(vec![MISHRA_WARFORM_SUBTYPE.to_string()]),
            override_pt: Some((4, 4)),
            granted_keywords: vec![Keyword::Haste],
            cleanup: Some(TokenCleanup::SacrificeAtEndStep),
        }
    }

    /// Returns `true` when no override, keyword grant, or cleanup is set.
    pub fn is_empty(&self) -> bool {
        self.additional_type.is_none()
            && self.override_name.is_none()
            && self.override_types.is_none()
            && self.override_subtypes.is_none()
            && self.override_pt.is_none()
            && self.granted_keywords.is_empty()
            && self.cleanup.is_none()
    }

    /// Validate that all override fields are well-formed and compatible with
    /// the currently admitted `CopiedTokenForm::additional_type` contract.
    pub fn validate(&self) -> Result<(), Error> {
        if !matches!(self.additional_type, None | Some(CardType::Artifact)) {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "token copy additional_type only admits None or CardType::Artifact",
            ));
        }
        if let Some(name) = &self.override_name {
            if name.trim().is_empty() {
                return Err(invalid_artifact(
                    "token copy override_name must not be empty",
                ));
            }
        }
        if let Some(types) = &self.override_types {
            if types.is_empty() {
                return Err(invalid_artifact(
                    "token copy override_types must not be empty",
                ));
            }
            let mut seen = BTreeSet::new();
            for &kind in types {
                if !seen.insert(format!("{kind:?}")) {
                    return Err(invalid_artifact(
                        "token copy override_types contains duplicate card types",
                    ));
                }
            }
        }
        if let Some(subtypes) = &self.override_subtypes {
            let mut seen = BTreeSet::new();
            for subtype in subtypes {
                if subtype.trim().is_empty() {
                    return Err(invalid_artifact(
                        "token copy override_subtypes must not contain empty entries",
                    ));
                }
                if !seen.insert(subtype.as_str()) {
                    return Err(invalid_artifact(
                        "token copy override_subtypes contains duplicate subtypes",
                    ));
                }
            }
        }
        if let Some((power, toughness)) = self.override_pt {
            if power < 0 || toughness < 0 {
                return Err(invalid_artifact(
                    "token copy override_pt must be non-negative",
                ));
            }
        }
        let mut seen_keywords = BTreeSet::new();
        for &keyword in &self.granted_keywords {
            if !seen_keywords.insert(format!("{keyword:?}")) {
                return Err(invalid_artifact(
                    "token copy granted_keywords contains duplicate keywords",
                ));
            }
        }
        Ok(())
    }

    /// Returns `true` when this override requires schema v6+.
    pub const fn requires_v6(&self) -> bool {
        self.additional_type.is_some()
            || self.override_name.is_some()
            || self.override_types.is_some()
            || self.override_subtypes.is_some()
            || self.override_pt.is_some()
            || !self.granted_keywords.is_empty()
            || self.cleanup.is_some()
    }

    /// Build a CR 707.9 [`TokenCopyException`] representing this override's
    /// copiable changes so `State` persists them on `CopiedTokenForm::exception`
    /// for Layer 1 projection.
    pub fn to_copy_exception(&self) -> Option<TokenCopyException> {
        let mut add_card_types = Vec::new();
        if let Some(types) = &self.override_types {
            for &kind in types {
                if !add_card_types.contains(&kind) {
                    add_card_types.push(kind);
                }
            }
        }
        if let Some(extra) = self.additional_type {
            if !add_card_types.contains(&extra) {
                add_card_types.push(extra);
            }
        }
        let (power, toughness) = match self.override_pt {
            Some((p, t)) => (Some(p), Some(t)),
            None => (None, None),
        };
        TokenCopyException {
            name: self.override_name.clone(),
            add_card_types,
            add_subtypes: Vec::new(),
            add_keywords: Vec::new(),
            add_colors: Vec::new(),
            set_colors: None,
            set_creature_subtypes: self.override_subtypes.clone(),
            power,
            toughness,
            remove_legendary: false,
            add_legendary: false,
            remove_mana_cost: false,
        }
        .into_option()
    }
}

/// Effective CR 707.2 / CR 707.9 characteristics resolved for a token copy
/// before downstream Layer 6/7 effects are evaluated.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ResolvedCopyCharacteristics {
    pub definition: CardId,
    pub source: ObjectRef,
    pub name: String,
    pub card_types: Vec<CardType>,
    pub subtypes: Vec<String>,
    pub power: Option<i32>,
    pub toughness: Option<i32>,
    pub additional_type: Option<CardType>,
    pub granted_keywords: Vec<Keyword>,
}

/// Apply `TokenCopyOverrides` to a base `CopiedTokenForm` and its printed
/// characteristics, preserving CR 707.2 provenance (`source`, `definition`,
/// and `additional_type`).
pub fn resolve_copy_characteristics(
    form: &CopiedTokenForm,
    base_name: &str,
    base_types: &[CardType],
    base_subtypes: &[String],
    base_pt: Option<(i32, i32)>,
    overrides: &TokenCopyOverrides,
) -> Result<ResolvedCopyCharacteristics, Error> {
    overrides.validate()?;
    let exc = form.exception.as_ref();
    let mut card_types = overrides.override_types.clone().unwrap_or_else(|| {
        let mut types = base_types.to_vec();
        if let Some(exc) = exc {
            for &kind in &exc.add_card_types {
                if !types.contains(&kind) {
                    types.push(kind);
                }
            }
        }
        types
    });
    let effective_additional = overrides.additional_type.or(form.additional_type);
    if let Some(extra) = effective_additional {
        if !card_types.contains(&extra) {
            card_types.push(extra);
        }
    }
    let name = overrides
        .override_name
        .clone()
        .or_else(|| exc.and_then(|e| e.name.clone()))
        .unwrap_or_else(|| base_name.to_string());
    let subtypes = overrides
        .override_subtypes
        .clone()
        .or_else(|| exc.and_then(|e| e.set_creature_subtypes.clone()))
        .unwrap_or_else(|| {
            let mut values = base_subtypes.to_vec();
            if let Some(exc) = exc {
                for subtype in &exc.add_subtypes {
                    if !values
                        .iter()
                        .any(|existing| existing.eq_ignore_ascii_case(subtype))
                    {
                        values.push(subtype.clone());
                    }
                }
            }
            values
        });
    let effective_pt = overrides.override_pt.or_else(|| {
        let base_p = base_pt.map(|(p, _)| p);
        let base_t = base_pt.map(|(_, t)| t);
        let power = exc.and_then(|e| e.power).or(base_p);
        let toughness = exc.and_then(|e| e.toughness).or(base_t);
        match (power, toughness) {
            (Some(p), Some(t)) => Some((p, t)),
            _ => None,
        }
    });
    let (power, toughness) = match effective_pt {
        Some((p, t)) => (Some(p), Some(t)),
        None => (None, None),
    };
    Ok(ResolvedCopyCharacteristics {
        definition: form.definition.clone(),
        source: form.source,
        name,
        card_types,
        subtypes,
        power,
        toughness,
        additional_type: effective_additional,
        granted_keywords: overrides.granted_keywords.clone(),
    })
}

/// Outcome returned by [`create_copy_token_with_overrides`].
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct CopyTokenResult {
    pub tokens: Vec<ObjectRef>,
    pub scheduled_cleanup_ids: Vec<u64>,
    pub granted_keywords: Vec<Keyword>,
    pub effective_characteristics: Vec<ResolvedCopyCharacteristics>,
}

/// Compute the due turn for a delayed token cleanup, rolling over to the next
/// turn when the game is already in or past the target step.
pub fn token_cleanup_due_turn(state: &State, cleanup: TokenCleanup) -> u64 {
    let current = scheduler::turn(state);
    let base_turn = current.number.max(1);
    let past_step = if cleanup.is_end_of_combat() {
        matches!(
            current.step,
            Step::EndCombat | Step::PostcombatMain | Step::End | Step::Cleanup
        )
    } else {
        matches!(current.step, Step::End | Step::Cleanup)
    };
    if past_step {
        base_turn.saturating_add(1)
    } else {
        base_turn
    }
}

/// Schedule delayed end-step or end-of-combat cleanups directly on
/// `state.scheduler.end_cleanups` (`ScheduledEndCleanupQueue`), returning the
/// assigned entry IDs in creation order.
pub fn schedule_copy_token_cleanups(
    state: &mut State,
    created: &[ObjectRef],
    cleanup: TokenCleanup,
    source: Option<TurnGrantSource>,
) -> Result<Vec<u64>, Error> {
    let kind = scheduler::delayed_cleanup_for_token(cleanup);
    let due_turn = token_cleanup_due_turn(state, cleanup);
    let mut to_schedule = Vec::with_capacity(created.len());
    for &token in created {
        if let Ok(card) = state.object(token) {
            if card.zone == Zone::Battlefield
                && state.player(card.controller).is_ok_and(|p| p.in_game)
            {
                to_schedule.push((token, card.controller));
            }
        }
    }
    let live: Vec<SeatId> = state
        .players()
        .iter()
        .filter(|player| player.in_game)
        .map(|player| player.id)
        .collect();
    let mut ids = Vec::with_capacity(to_schedule.len());
    for (token, controller) in to_schedule {
        let id = state.scheduler.end_cleanups.schedule(
            token,
            controller,
            due_turn,
            kind,
            source.clone(),
            |seat| live.contains(&seat),
        )?;
        ids.push(id);
    }
    Ok(ids)
}

/// Create V6 token copy/copies through the canonical `super::tokens::create_token_copy`
/// pipeline, grant Layer 6 temporary keywords (e.g. haste until end of turn),
/// and schedule delayed end-step / end-of-combat cleanup via
/// `ScheduledEndCleanupQueue`.
///
/// Cleanup is intentionally passed as `None` to `tokens::create_token_copy` so
/// this helper schedules each entry exactly once and returns the exact
/// `scheduled_cleanup_ids` (with optional `cleanup_source` provenance).
#[allow(clippy::too_many_arguments)]
pub(super) fn create_copy_token_with_overrides(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    source: ObjectRef,
    controller: SeatId,
    count: u32,
    tapped: bool,
    attacking: bool,
    overrides: &TokenCopyOverrides,
    cleanup_source: Option<TurnGrantSource>,
) -> Result<CopyTokenResult, Error> {
    if catalog.schema_version() < 6 {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "copy-token overrides require catalog schema v6 or newer",
        ));
    }
    overrides.validate()?;
    if count == 0 {
        return Ok(CopyTokenResult {
            tokens: Vec::new(),
            scheduled_cleanup_ids: Vec::new(),
            granted_keywords: Vec::new(),
            effective_characteristics: Vec::new(),
        });
    }

    let source_definition = state
        .object(source)
        .map_err(|error| effect_error(entry, error))?
        .definition
        .clone();
    let source_def = catalog.card(&source_definition).ok_or_else(|| {
        invalid_artifact(format!(
            "missing definition {} for copy token override",
            source_definition
        ))
    })?;
    let base_name = source_def.name.clone();
    let base_types = source_def.card_types.clone();
    let base_subtypes = source_def.subtypes.clone();
    let base_pt = match (source_def.power, source_def.toughness) {
        (Some(p), Some(t)) => Some((p, t)),
        _ => None,
    };

    let copy_exception = overrides.to_copy_exception();
    let created = super::tokens::create_token_copy_extended(
        state,
        catalog,
        entry,
        source,
        controller,
        count,
        tapped,
        attacking,
        None,
        CopySpecOrigin::Target,
        copy_exception.as_ref(),
        &[],
        None,
    )?;
    if created.is_empty() {
        return Ok(CopyTokenResult {
            tokens: Vec::new(),
            scheduled_cleanup_ids: Vec::new(),
            granted_keywords: Vec::new(),
            effective_characteristics: Vec::new(),
        });
    }

    let mut effective_characteristics = Vec::with_capacity(created.len());
    for &token in &created {
        let form = state
            .copied_token_form(token)
            .cloned()
            .unwrap_or(CopiedTokenForm {
                definition: source_definition.clone(),
                source,
                additional_type: overrides.additional_type,
                exception: copy_exception.clone(),
            });
        effective_characteristics.push(resolve_copy_characteristics(
            &form,
            &base_name,
            &base_types,
            &base_subtypes,
            base_pt,
            overrides,
        )?);
    }

    let granted_keywords = if !overrides.granted_keywords.is_empty() {
        let modifier = Modifier {
            granted_abilities: Vec::new(),
            power: 0,
            toughness: 0,
            keywords: overrides.granted_keywords.clone(),
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        };
        layers::add_until_end_of_turn_set(state, catalog, &created, modifier)?;
        overrides.granted_keywords.clone()
    } else {
        Vec::new()
    };

    let scheduled_cleanup_ids = if let Some(cleanup) = overrides.cleanup {
        schedule_copy_token_cleanups(state, &created, cleanup, cleanup_source)?
    } else {
        Vec::new()
    };

    Ok(CopyTokenResult {
        tokens: created,
        scheduled_cleanup_ids,
        granted_keywords,
        effective_characteristics,
    })
}

/// Snapshot of CR 707.2 copy-layer and CR 712.8 face metadata for a permanent.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct CopyLayerSnapshot {
    pub object: ObjectRef,
    pub kind: ObjectKind,
    pub definition: CardId,
    pub face_state: FaceState,
    pub transformed_timestamp: Option<u64>,
    pub additional_type: Option<CardType>,
    pub copied_form: Option<CopiedTokenForm>,
    pub can_transform: bool,
}

/// CR 712.16 / CR 707.2: Check whether `object` is eligible to transform.
/// Face-down permanents, non-token copies (`ObjectKind::Copy`), phased-out
/// permanents, and non-battlefield objects cannot transform.
pub fn can_copy_transform(state: &State, object: ObjectRef) -> bool {
    let Ok(card) = state.object(object) else {
        return false;
    };
    card.zone == Zone::Battlefield
        && !card.phased_out
        && !card.face_down
        && !matches!(card.kind, ObjectKind::Copy)
}

/// Capture the current CR 707.2 copy-layer and CR 712.8 active-face metadata
/// for `object`.
pub fn snapshot_copy_layer(
    state: &State,
    catalog: &Catalog,
    object: ObjectRef,
) -> Result<CopyLayerSnapshot, Error> {
    if catalog.schema_version() < 6 {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "copy-layer snapshots require catalog schema v6 or newer",
        ));
    }
    let card = state.object(object)?;
    let copied_form = state.copied_token_form(object).cloned();
    let additional_type = copied_form.as_ref().and_then(|form| form.additional_type);
    let face_state = state.face_state(object).unwrap_or(FaceState::Front);
    let transformed_timestamp = card.transformed_timestamp();
    Ok(CopyLayerSnapshot {
        object: card.reference(),
        kind: card.kind,
        definition: card.definition.clone(),
        face_state,
        transformed_timestamp,
        additional_type,
        copied_form,
        can_transform: can_copy_transform(state, object),
    })
}

/// Validate CR 712.18 identity preservation and CR 707.2 / CR 712.8 copy-layer
/// continuity across a transform transition.
///
/// Returns `Ok(true)` when the face actually flipped, `Ok(false)` when the face
/// stayed unchanged, and `Err` if object identity or copy-layer provenance was
/// lost.
pub fn preserve_copy_layer_across_transform(
    before: &CopyLayerSnapshot,
    after: &CopyLayerSnapshot,
) -> Result<bool, Error> {
    if before.object != after.object {
        return Err(invalid_state(
            "transform must preserve exact ObjectRef identity (CR 712.18)",
        ));
    }
    if before.kind != after.kind {
        return Err(invalid_state(
            "transform must not alter ObjectKind (CR 712.18)",
        ));
    }
    if before.definition != after.definition {
        return Err(invalid_state(
            "transform must preserve underlying CardId definition (CR 707.2 / CR 712.8)",
        ));
    }
    if before.additional_type != after.additional_type {
        return Err(invalid_state(
            "transform must preserve copy-layer additional_type (CR 707.2)",
        ));
    }
    if before.copied_form.is_some() && before.copied_form != after.copied_form {
        return Err(invalid_state(
            "transform must preserve CopiedTokenForm provenance (CR 707.2)",
        ));
    }
    Ok(before.face_state != after.face_state)
}

/// CR 712.14a: Place a fresh battlefield arrival directly onto its transformed
/// (`Back`) face and return the verified [`CopyLayerSnapshot`] confirming
/// copy-layer continuity.
pub(super) fn install_transformed_return(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    occurrence: ObjectRef,
) -> Result<CopyLayerSnapshot, Error> {
    let before = snapshot_copy_layer(state, catalog, occurrence)?;
    if !before.can_transform {
        return Err(invalid_state(
            "transformed return requires a transform-eligible battlefield permanent",
        ));
    }
    state
        .install_transformed_entry(catalog, occurrence)
        .map_err(|error| effect_error(entry, error))?;
    let after = snapshot_copy_layer(state, catalog, occurrence)?;
    let flipped = preserve_copy_layer_across_transform(&before, &after)?;
    if !flipped || after.face_state != FaceState::Back || after.transformed_timestamp.is_none() {
        return Err(invalid_state(
            "transformed return failed to install Back face with transform timestamp",
        ));
    }
    Ok(after)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, ManaColor, ManaCost, TokenDefinition,
        fixture_ability, fixture_catalog, fixture_catalog_v6_with_tokens,
    };
    use crate::game::events::occurrences::TriggerContext;
    use crate::game::scheduler::{
        DelayedCleanupKind, ProgramRef, ScheduledEndCleanupQueue, StackKind, StackObject,
    };
    use crate::game::state::{Fixture, FixturePlayer, GameConfig, StackId};

    const SPELL_ID: &str = "90000000-0000-0000-0000-000000000001";
    const ARTIFACT_ID: &str = "90000000-0000-0000-0000-000000000002";

    fn dummy_card(id: &str, name: &str, card_types: Vec<CardType>) -> CardDefinition {
        let pin = "1".repeat(64);
        let is_creature = card_types.contains(&CardType::Creature);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types,
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: vec![ManaColor::Red],
            color_identity: vec![ManaColor::Red],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{id}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![],
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn dummy_parent_card_with_token(
        id: &str,
        name: &str,
        card_types: Vec<CardType>,
        token_id: &str,
    ) -> CardDefinition {
        let mut card = dummy_card(id, name, card_types);
        card.abilities = vec![fixture_ability(
            format!("{id}:spell"),
            AbilityKind::Spell,
            vec![],
            vec![crate::game::artifacts::instruction::Operation::CreateToken {
                token: token_id.to_string(),
                count: 1,
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
            }],
        )];
        card
    }

    fn dummy_token_def(token_id: &str, name: &str, card_types: Vec<CardType>) -> TokenDefinition {
        TokenDefinition {
            id: token_id.into(),
            parent_card: SPELL_ID.into(),
            parent_ability: format!("{SPELL_ID}:spell"),
            instruction_path: None,
            definition_sha256: String::new(),
            name: name.into(),
            card_types,
            subtypes: vec!["servo".into()],
            colors: vec![ManaColor::White],
            power: Some(1),
            toughness: Some(1),
            keywords: vec![],
            abilities: vec![],
            legendary: false,
        }
    }

    fn test_state(catalog: &Catalog, step: Step, turn_number: u64) -> State {
        let mut state = State::from_fixture(
            catalog,
            Fixture {
                game_id: "w9-copy-transform-test".into(),
                seed: 19,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![],
            },
        )
        .unwrap();
        state.scheduler.turn.number = turn_number;
        state.scheduler.turn.step = step;
        state
    }

    fn dummy_entry(controller: SeatId) -> StackEntry {
        StackEntry {
            id: StackId(1),
            trigger_context: TriggerContext::None,
            trigger_source_damage: None,
            trigger_occurrence: None,
            public_announcement: None,
            paid_cost: None,
            action_announcement: None,
            note: None,
            previous_effect_result: None,
            triggered_modes: vec![],
            triggered_target_groups: vec![],
            triggered_damage_shares: vec![],
            trigger_declaration: None,
            ward_payment: None,
            counter_target_snapshot: None,
            is_copy: false,
            object: StackObject {
                controller,
                kind: StackKind::TriggeredAbility,
                source: None,
                program: ProgramRef {
                    card: SPELL_ID.into(),
                    ability: Some(format!("{SPELL_ID}:spell")),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    #[test]
    fn mishra_warform_preset_validates_and_resolves_overrides() {
        let preset = TokenCopyOverrides::mishra_warform();
        preset.validate().unwrap();
        assert_eq!(preset.override_name.as_deref(), Some(MISHRA_WARFORM_NAME));
        assert_eq!(
            preset.override_types.as_deref(),
            Some([CardType::Artifact, CardType::Creature].as_slice())
        );
        assert_eq!(
            preset.override_subtypes.as_deref(),
            Some([MISHRA_WARFORM_SUBTYPE.to_string()].as_slice())
        );
        assert_eq!(preset.override_pt, Some((4, 4)));
        assert_eq!(preset.granted_keywords, vec![Keyword::Haste]);
        assert_eq!(preset.cleanup, Some(TokenCleanup::SacrificeAtEndStep));

        let form = CopiedTokenForm {
            definition: ARTIFACT_ID.into(),
            source: ObjectRef {
                id: crate::game::state::ObjectId(7),
                incarnation: 1,
            },
            additional_type: None,
            exception: None,
        };
        let resolved = resolve_copy_characteristics(
            &form,
            "Sol Ring",
            &[CardType::Artifact],
            &[],
            None,
            &preset,
        )
        .unwrap();
        assert_eq!(resolved.name, MISHRA_WARFORM_NAME);
        assert_eq!(
            resolved.card_types,
            vec![CardType::Artifact, CardType::Creature]
        );
        assert_eq!(resolved.subtypes, vec![MISHRA_WARFORM_SUBTYPE.to_string()]);
        assert_eq!(resolved.power, Some(4));
        assert_eq!(resolved.toughness, Some(4));
        assert_eq!(resolved.additional_type, Some(CardType::Artifact));
        assert_eq!(resolved.granted_keywords, vec![Keyword::Haste]);
    }

    #[test]
    fn token_copy_overrides_rejects_malformed_inputs() {
        let mut bad_type = TokenCopyOverrides::default();
        bad_type.additional_type = Some(CardType::Land);
        assert_eq!(
            bad_type.validate().unwrap_err().code,
            ErrorCode::UnsupportedCapability
        );

        let mut bad_name = TokenCopyOverrides::default();
        bad_name.override_name = Some("   ".into());
        assert!(bad_name.validate().is_err());

        let mut bad_pt = TokenCopyOverrides::default();
        bad_pt.override_pt = Some((-1, 4));
        assert!(bad_pt.validate().is_err());

        let mut dup_kw = TokenCopyOverrides::default();
        dup_kw.granted_keywords = vec![Keyword::Haste, Keyword::Haste];
        assert!(dup_kw.validate().is_err());
    }

    #[test]
    fn mishra_copy_token_grants_haste_and_schedules_end_step_sacrifice() {
        let token_id = format!("token:{SPELL_ID}:spell:0");
        let catalog = fixture_catalog_v6_with_tokens(
            vec![dummy_parent_card_with_token(
                SPELL_ID,
                "Mishra",
                vec![CardType::Sorcery],
                &token_id,
            )],
            vec![dummy_token_def(&token_id, "Servo", vec![CardType::Creature])],
        )
        .unwrap();
        let mut state = test_state(&catalog, Step::BeginningCombat, 4);
        let original = state.create_token(token_id, SeatId(0)).unwrap();
        let entry = dummy_entry(SeatId(0));

        let result = create_copy_token_with_overrides(
            &mut state,
            &catalog,
            &entry,
            original,
            SeatId(0),
            1,
            false,
            false,
            &TokenCopyOverrides::mishra_warform(),
            None,
        )
        .unwrap();

        assert_eq!(result.tokens.len(), 1);
        assert_eq!(result.scheduled_cleanup_ids.len(), 1);
        assert_eq!(result.granted_keywords, vec![Keyword::Haste]);
        let copy = result.tokens[0];

        let facts = layers::current_characteristics(&state, &catalog, copy)
            .unwrap()
            .unwrap();
        assert!(facts.has_keyword(Keyword::Haste));
        assert!(facts.has_type(CardType::Artifact));
        assert!(facts.has_type(CardType::Creature));
        assert_eq!(facts.power, Some(4));
        assert_eq!(facts.toughness, Some(4));
        assert!(state.copied_token_form(copy).unwrap().exception.is_some());

        let queue = &state.scheduler.end_cleanups;
        assert_eq!(queue.entries().len(), 1);
        let scheduled = &queue.entries()[0];
        assert_eq!(scheduled.id, result.scheduled_cleanup_ids[0]);
        assert_eq!(scheduled.object, copy);
        assert_eq!(scheduled.due_turn, 4);
        assert_eq!(scheduled.kind, DelayedCleanupKind::TokenSacrificeAtEndStep);

        let encoded = serde_json::to_vec(queue).unwrap();
        let restored: ScheduledEndCleanupQueue = serde_json::from_slice(&encoded).unwrap();
        assert_eq!(&restored, queue);

        assert!(
            state
                .scheduler
                .end_cleanups
                .drain_due_for_step(Step::EndCombat, 4, |_| true)
                .is_empty()
        );
        let due = state
            .scheduler
            .end_cleanups
            .drain_due_for_step(Step::End, 4, |_| true);
        assert_eq!(due.len(), 1);
        assert_eq!(due[0].object, copy);
    }

    #[test]
    fn copy_token_override_rejects_v3_catalog() {
        let v3 = fixture_catalog(vec![dummy_card(
            SPELL_ID,
            "Mishra",
            vec![CardType::Creature],
        )])
        .unwrap();
        let state = test_state(&v3, Step::BeginningCombat, 1);
        let err = snapshot_copy_layer(
            &state,
            &v3,
            ObjectRef {
                id: crate::game::state::ObjectId(1),
                incarnation: 0,
            },
        )
        .unwrap_err();
        assert_eq!(err.code, ErrorCode::UnsupportedCapability);
    }

    #[test]
    fn copy_layer_snapshot_and_transformed_return_preserve_identity_and_layer() {
        let token_id = format!("token:{SPELL_ID}:spell:0");
        let catalog = fixture_catalog_v6_with_tokens(
            vec![dummy_parent_card_with_token(
                SPELL_ID,
                "DFC",
                vec![CardType::Sorcery],
                &token_id,
            )],
            vec![dummy_token_def(&token_id, "Front", vec![CardType::Creature])],
        )
        .unwrap();
        let mut state = test_state(&catalog, Step::PrecombatMain, 2);
        let mut arrival = state.create_token(token_id, SeatId(0)).unwrap();
        state.object_mut(arrival).unwrap().incarnation = 1;
        arrival.incarnation = 1;
        let entry = dummy_entry(SeatId(0));

        let before = snapshot_copy_layer(&state, &catalog, arrival).unwrap();
        assert_eq!(before.face_state, FaceState::Front);
        assert!(before.can_transform);

        let after = install_transformed_return(&mut state, &catalog, &entry, arrival).unwrap();
        assert_eq!(after.object, before.object);
        assert_eq!(after.definition, before.definition);
        assert_eq!(after.face_state, FaceState::Back);
        assert!(after.transformed_timestamp.is_some());

        let mut forged = after.clone();
        forged.additional_type = Some(CardType::Artifact);
        assert!(preserve_copy_layer_across_transform(&before, &forged).is_err());

        let mut wrong_id = after.clone();
        wrong_id.object = ObjectRef {
            id: crate::game::state::ObjectId(before.object.id.0.saturating_add(99)),
            incarnation: before.object.incarnation,
        };
        assert!(preserve_copy_layer_across_transform(&before, &wrong_id).is_err());
    }
}
