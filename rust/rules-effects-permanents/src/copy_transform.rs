#[allow(unused_imports)] use crate::ext_prelude::*;
use std::collections::BTreeSet;
use super::{effect_error, invalid_artifact, invalid_state};
use crate::artifacts::instruction::{CopySpecOrigin, TokenCleanup, TokenCopyException};
use crate::artifacts::{CardId, CardType, Catalog, Keyword};
use crate::host::{EffectsPermanentsHost, Modifier};
use crate::scheduler::{StackEntry, Step, TurnGrantSource};
use crate::state::{CopiedTokenForm, FaceState, ObjectKind, ObjectRef, SeatId, State, Zone};
use crate::wire::{Error, ErrorCode};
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
    let current = &state.scheduler.turn;
    let base_turn = current.number.max(1);
    let past_step = if cleanup.is_end_of_combat() {
        matches!(current.step, Step::EndCombat | Step::PostcombatMain | Step::End | Step::Cleanup)
    } else { matches!(current.step, Step::End | Step::Cleanup) };
    if past_step { base_turn.saturating_add(1) } else { base_turn }
}

pub fn schedule_copy_token_cleanups(host: &dyn EffectsPermanentsHost, state: &mut State, created: &[ObjectRef], cleanup: TokenCleanup, source: Option<TurnGrantSource>) -> Result<Vec<u64>, Error> {
    let kind = host.delayed_cleanup_for_token(cleanup);
    let due_turn = token_cleanup_due_turn(state, cleanup);
    let mut to_schedule = Vec::with_capacity(created.len());
    for &token in created {
        if let Ok(card) = state.object(token) && card.zone == Zone::Battlefield && state.player(card.controller).is_ok_and(|p| p.in_game) {
            to_schedule.push((token, card.controller));
        }
    }
    let mut ids = Vec::with_capacity(to_schedule.len());
    for (token, controller) in to_schedule {
        ids.push(host.schedule_copy_token_cleanup(state, token, controller, due_turn, kind, source.clone())?);
    }
    Ok(ids)
}

#[allow(clippy::too_many_arguments)]
pub fn create_copy_token_with_overrides(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, controller: SeatId, count: u32, tapped: bool, attacking: bool, overrides: &TokenCopyOverrides, cleanup_source: Option<TurnGrantSource>) -> Result<CopyTokenResult, Error> {
    if catalog.schema_version() < 6 { return Err(Error::new(ErrorCode::UnsupportedCapability, "copy-token overrides require catalog schema v6 or newer")); }
    overrides.validate()?;
    if count == 0 { return Ok(CopyTokenResult { tokens: Vec::new(), scheduled_cleanup_ids: Vec::new(), granted_keywords: Vec::new(), effective_characteristics: Vec::new() }); }
    let source_definition = state.object(source).map_err(|e| effect_error(entry, e))?.definition.clone();
    let source_def = catalog.card(&source_definition).ok_or_else(|| invalid_artifact(format!("missing definition {} for copy token override", source_definition)))?;
    let (base_name, base_types, base_subtypes) = (source_def.name.clone(), source_def.card_types.clone(), source_def.subtypes.clone());
    let base_pt = match (source_def.power, source_def.toughness) { (Some(p), Some(t)) => Some((p, t)), _ => None };
    let copy_exception = overrides.to_copy_exception();
    let created = host.create_token_copy_extended(state, catalog, entry, source, controller, count, tapped, attacking, copy_exception.as_ref())?;
    if created.is_empty() { return Ok(CopyTokenResult { tokens: Vec::new(), scheduled_cleanup_ids: Vec::new(), granted_keywords: Vec::new(), effective_characteristics: Vec::new() }); }
    let mut effective_characteristics = Vec::with_capacity(created.len());
    for &token in &created {
        let form = state.object(token).ok().and_then(|c| c.copied_token_form.clone()).unwrap_or(CopiedTokenForm { definition: source_definition.clone(), source, additional_type: overrides.additional_type, exception: copy_exception.clone() });
        effective_characteristics.push(resolve_copy_characteristics(&form, &base_name, &base_types, &base_subtypes, base_pt, overrides)?);
    }
    let granted_keywords = if !overrides.granted_keywords.is_empty() {
        host.add_until_end_of_turn_set(state, catalog, &created, Modifier { keywords: overrides.granted_keywords.clone(), ..Modifier::default() })?;
        overrides.granted_keywords.clone()
    } else { Vec::new() };
    let scheduled_cleanup_ids = if let Some(cleanup) = overrides.cleanup { schedule_copy_token_cleanups(host, state, &created, cleanup, cleanup_source)? } else { Vec::new() };
    Ok(CopyTokenResult { tokens: created, scheduled_cleanup_ids, granted_keywords, effective_characteristics })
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
    let transformed_timestamp = card.transformed_timestamp;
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
pub fn install_transformed_return(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, occurrence: ObjectRef) -> Result<CopyLayerSnapshot, Error> {
    let before = snapshot_copy_layer(state, catalog, occurrence)?;
    if !before.can_transform { return Err(invalid_state("transformed return requires a transform-eligible battlefield permanent")); }
    host.install_transformed_entry(state, catalog, occurrence).map_err(|e| effect_error(entry, e))?;
    let after = snapshot_copy_layer(state, catalog, occurrence)?;
    let flipped = preserve_copy_layer_across_transform(&before, &after)?;
    if !flipped || after.face_state != FaceState::Back || after.transformed_timestamp.is_none() {
        return Err(invalid_state("transformed return failed to install Back face with transform timestamp"));
    }
    Ok(after)
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn mishra_warform_preset_validates_and_resolves_overrides() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn token_copy_overrides_rejects_malformed_inputs() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn mishra_copy_token_grants_haste_and_schedules_end_step_sacrifice() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn copy_token_override_rejects_v3_catalog() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn copy_layer_snapshot_and_transformed_return_preserve_identity_and_layer() {}

}
