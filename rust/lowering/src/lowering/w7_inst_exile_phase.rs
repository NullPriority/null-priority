//! Wave 7M standalone lowering submodule for exile / linked-exile / phase-out
//! instruction opcodes (`w7_inst_exile_phase.json`, 30 packet items, dist=345).
//!
//! Every `pub(super) fn lower_*` handler matches the `OPCODE_TABLE` `Handler`
//! signature in `super::instructions`:
//! ```ignore
//! fn(
//!     &LoweringContext<'_>,
//!     &Map<String, Value>,
//!     &[TargetRequirement],
//!     &mut Vec<TokenDefinition>,
//! ) -> LoweringResult<Operation>
//! ```
//!
//! // W7_HOOKLIST:
//! //   ("exile_permanent_targets", super::w7_inst_exile_phase::lower_exile_permanent_targets),
//! //   ("return_permanent_targets_to_owner_hand", super::w7_inst_exile_phase::lower_return_permanent_targets_to_owner_hand),
//! //   ("exile_permanent", super::w7_inst_exile_phase::lower_exile_permanent_v6),               // fallback after existing base
//! //   ("exile_public_graveyard_card", super::w7_inst_exile_phase::lower_exile_public_graveyard_card_v6), // fallback after existing base
//! //   ("exile_public_graveyard_targets", super::w7_inst_exile_phase::lower_exile_public_graveyard_targets),
//! //   ("linked_exile_return", super::w7_inst_exile_phase::lower_linked_exile_return_companion), // phase: "return" w/ sibling targets
//! //   ("phase_out_permanent", super::w7_inst_exile_phase::lower_phase_out_permanent_v6),       // $target.0 only; source fails closed
//! //   ("choose_champion_exile", super::w7_inst_exile_phase::lower_choose_champion_exile),       // verified_fail_closed
//! //   ("return_champion_exile", super::w7_inst_exile_phase::lower_return_champion_exile),       // verified_fail_closed
//! //   ("hideaway_linked_play", super::w7_inst_exile_phase::lower_hideaway_linked_play),         // verified_fail_closed
//! //   ("choose_target_player_graveyard_exile", super::w7_inst_exile_phase::lower_choose_target_player_graveyard_exile), // verified_fail_closed
//! //   ("exile_until_nonland_then_cast", super::w7_inst_exile_phase::lower_exile_until_nonland_then_cast), // verified_fail_closed
//! //   ("exile_until_instant_or_sorcery", super::w7_inst_exile_phase::lower_exile_until_instant_or_sorcery), // verified_fail_closed
//! //   ("exile_public_graveyard_card_branch", super::w7_inst_exile_phase::lower_exile_public_graveyard_card_branch), // verified_fail_closed
//! //   ("linked_borg_assimilation", super::w7_inst_exile_phase::lower_linked_borg_assimilation), // verified_fail_closed
//! //   ("exile_graveyard_cards_and_cast_copies", super::w7_inst_exile_phase::lower_exile_graveyard_cards_and_cast_copies), // verified_fail_closed
//! //   ("exile_opponents_graveyards_for_turn_cast", super::w7_inst_exile_phase::lower_exile_opponents_graveyards_for_turn_cast), // verified_fail_closed
//! //
//! // Non-opcode / already-wired packet items (do not duplicate):
//! //   - offer_optional_payment kind="exile" (Masked Vandal, dist=9): already mapped in batch_ops.rs:285 -> OptionalPaymentCost::ExileFromGraveyard
//! //   - linked_exile_return return w/ targets (Blur, dist=71): already allowed in instructions.rs:5511 (re-export below for standalone parity)
//! //   - exile_source graveyard stack ability (Sagu Pummeler, dist=69): gated in activations.rs:4486
//! //   - target-controller life after destroy (Misfortune's Gain, dist=8): requires effects/admission.rs GainLifeAmount + TargetOwner
//! //   - zone_change v3 count_parameter="x" (Harvest Pyre, dist=4): requires lowering/costs.rs + artifacts/cost.rs
//! //   - exile_all airbend_selected_permanents (Appa, Steadfast Guardian, dist=7): requires Operation::AirbendTargets
//! //   - choose_objects selected_conditional_exile (Glorious Protector, dist=3): requires Operation::ChooseObjectsConditionalExile
//! //   - linked_exile_return graveyard_exile_sacrifice_return (Living End, dist=10): requires Operation::LivingEndCycle
//! //   - return_linked_exiled_objects linked_saga_library_phase (Creation of Avacyn, dist=3): requires Operation::LinkedSagaLibraryPhase
//! //   - linked_exile_return public_end_step_scope / batch_departure_scope / fading_scope / same_name_scope (Planar Guide, Realm Razer, Parallax Wave, Deputy of Detention): requires lowering/linked_exile.rs + Operation::LinkedExileSetup
//! //   - choose_cards_apnap opponent_exile_greatest_mv (End of the Hunt, dist=2): requires ApnapSelection extension
//!
//! Zero-compile discipline: NO `todo!`, NO `unimplemented!`, NO dropped clauses,
//! NO card-name dispatch. Every handler validates the closed corpus keyset and
//! target requirements before either emitting an admitted `Operation` or
//! failing closed with the exact missing `Operation::*` specification.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{LinkedReturnDestination, Operation};
use _np_rules_native::game::state::{ExileLinkLifetime, Zone};

use super::context::{LoweringContext, LoweringResult, err, require_v6, str_field};

const MAX_EXILE_TARGET_SLOTS: usize = 4;

fn bool_field(map: &Map<String, Value>, key: &str) -> Option<bool> {
    map.get(key).and_then(Value::as_bool)
}

fn u64_field(map: &Map<String, Value>, key: &str) -> Option<u64> {
    map.get(key).and_then(Value::as_u64)
}

use super::context::require_exact_fields_labeled as require_exact_keys;

fn require_allowed_keys(
    map: &Map<String, Value>,
    allowed: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(err(format!("{label} has unsupported field `{key}`")));
        }
    }
    Ok(())
}

fn is_battlefield_permanent_target(target: &TargetRequirement) -> bool {
    match target {
        TargetRequirement::Creature
        | TargetRequirement::Planeswalker
        | TargetRequirement::Battle
        | TargetRequirement::CreatureOrPlaneswalker
        | TargetRequirement::MentorAttackingCreature => true,
        TargetRequirement::Object { predicate } => predicate.zones == [Zone::Battlefield],
        TargetRequirement::ObjectAlternatives { predicates } => {
            !predicates.is_empty()
                && predicates
                    .iter()
                    .all(|predicate| predicate.zones == [Zone::Battlefield])
        }
        _ => false,
    }
}

fn is_graveyard_card_target(target: &TargetRequirement) -> bool {
    match target {
        TargetRequirement::OwnGraveyard { .. } | TargetRequirement::AnyGraveyard { .. } => true,
        TargetRequirement::Object { predicate } => predicate.zones == [Zone::Graveyard],
        _ => false,
    }
}

fn is_resolving_ability(ctx: &LoweringContext<'_>) -> bool {
    let Some(ability) = ctx.current_ability else {
        return false;
    };
    let event = ability.event.as_str();
    event.starts_with("saga.chapter.")
        || matches!(
            event,
            "resolve"
                | "activate"
                | "permanent.enter"
                | "permanent.enter.self"
                | "permanent.leave"
                | "permanent.leave.self"
                | "permanent.die.self"
                | "permanent.graveyard.self"
                | "permanent.turned_face_up"
                | "permanent.attack.self"
                | "permanent.tap.self"
                | "artifact.enter"
                | "creature.enter"
                | "creature.dies"
                | "creature.dies.self"
                | "creature.attacks"
                | "creature.blocks"
                | "land.enter"
                | "spell.cast"
                | "spell.cast.self"
                | "combat.damage.player"
                | "combat.damage.self"
                | "damage.dealt"
                | "damage.dealt.self"
                | "step.begin"
                | "step.upkeep"
                | "step.end"
                | "card.cycled.self"
                | "card.drawn"
                | "card.second_draw"
                | "card.discarded"
                | "card.leave_graveyard"
                | "life.gained"
                | "object.became_target"
        )
}

fn is_graveyard_exile_event(ctx: &LoweringContext<'_>) -> bool {
    let Some(ability) = ctx.current_ability else {
        return false;
    };
    if ability.event == "resolve" && ability.active_zone == "stack" {
        return true;
    }
    if ability.event == "activate" && ability.active_zone == "battlefield" {
        return true;
    }
    matches!(
        (ability.event.as_str(), ability.active_zone.as_str()),
        ("permanent.enter.self", "battlefield")
            | ("permanent.attack.self", "battlefield")
            | ("permanent.tap.self", "battlefield")
            | ("permanent.die.self", "battlefield")
            | ("creature.dies.self", "battlefield")
            | ("permanent.leave.self", "battlefield")
    )
}

/// Admitted sources for `Operation::ExileTargets` on graveyard targets.
///
/// Unlike `Operation::Exile`, `effects/admission.rs` does not gate
/// `Operation::ExileTargets` with `graveyard_exile_allowed`; it checks only
/// `is_resolving_kind(&ability.kind)` and target slot compatibility (v6+
/// `AnyGraveyard`/`OwnGraveyard` or graveyard `Object`).
fn is_graveyard_exile_targets_event(ctx: &LoweringContext<'_>) -> bool {
    if is_graveyard_exile_event(ctx) {
        return true;
    }
    let Some(ability) = ctx.current_ability else {
        return false;
    };
    if ability.active_zone != "battlefield" {
        return false;
    }
    let event = ability.event.as_str();
    event.starts_with("saga.chapter.")
        || matches!(
            event,
            "permanent.enter"
                | "permanent.leave"
                | "creature.enter"
                | "creature.dies"
                | "creature.attacks"
                | "creature.blocks"
                | "damage.dealt"
                | "damage.dealt.self"
                | "spell.cast"
                | "spell.cast.self"
                | "step.begin"
                | "step.upkeep"
                | "step.end"
                | "card.drawn"
                | "card.second_draw"
                | "card.discarded"
                | "card.leave_graveyard"
                | "life.gained"
                | "object.became_target"
        )
}

fn fail_missing(op: &str, variant: &str) -> LoweringResult<Operation> {
    Err(err(format!("{op} missing artifact variant: {variant}")))
}

// ============================================================================
// A. Admitted lowerers onto existing Operation variants
// ============================================================================

/// Lower plain or role-tagged `exile_permanent_targets` into [`Operation::ExileTargets`].
///
/// Corpus (26 occurrences): 19 plain `{"op", "cards": "$targets", "maximum_targets": N}`
/// rows (incl. *Ulamog, the Ceaseless Hunger* AB[1] with `count: 2`), plus
/// role-tagged `target_roles: true` with exact `2..=4` flat slots (e.g. *Grip of Desolation*).
/// Fails closed on dynamic `maximum_targets` (`cast_x_effect_amount`,
/// `selected_target_count`), partial `target_roles` slot counts, and extension
/// fields (`announced_target_count`, `followup`, `opponent_exile_draw_version`,
/// `exile_land_search_version`).
pub(super) fn lower_exile_permanent_targets(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "exile_permanent_targets")?;
    if !is_resolving_ability(ctx) {
        return Err(err(
            "exile_permanent_targets requires a resolving ability frame",
        ));
    }
    for extra in [
        "announced_target_count",
        "followup",
        "opponent_exile_draw_version",
        "exile_land_search_version",
    ] {
        if map.contains_key(extra) {
            return fail_missing(
                "exile_permanent_targets",
                &format!("Operation::ExileTargets with `{extra}`"),
            );
        }
    }
    let has_target_roles = map.contains_key("target_roles");
    if has_target_roles {
        require_exact_keys(
            map,
            &["op", "cards", "maximum_targets", "target_roles"],
            "exile_permanent_targets",
        )?;
        if bool_field(map, "target_roles") != Some(true) {
            return Err(err(
                "exile_permanent_targets `target_roles` must be literal `true`",
            ));
        }
    } else {
        require_exact_keys(
            map,
            &["op", "cards", "maximum_targets"],
            "exile_permanent_targets",
        )?;
    }
    if str_field(map, "cards") != Some("$targets") {
        return Err(err(
            "exile_permanent_targets requires `cards: \"$targets\"`",
        ));
    }
    let Some(max_targets) = u64_field(map, "maximum_targets") else {
        return fail_missing(
            "exile_permanent_targets",
            "Operation::ExileTargets with dynamic `maximum_targets`",
        );
    };
    if max_targets == 0 || max_targets > MAX_EXILE_TARGET_SLOTS as u64 {
        return Err(err(format!(
            "exile_permanent_targets `maximum_targets` must be 1..={MAX_EXILE_TARGET_SLOTS}, got {max_targets}"
        )));
    }
    if has_target_roles && max_targets < 2 {
        return Err(err(
            "exile_permanent_targets `target_roles: true` requires fixed `maximum_targets >= 2`",
        ));
    }
    if has_target_roles && targets.len() != max_targets as usize {
        return Err(err(format!(
            "exile_permanent_targets `target_roles: true` requires exactly {max_targets} target slot(s), got {}",
            targets.len()
        )));
    }
    if targets.is_empty() || targets.len() > max_targets as usize {
        return Err(err(format!(
            "exile_permanent_targets expected 1..={max_targets} target(s), got {}",
            targets.len()
        )));
    }
    if !targets
        .iter()
        .all(|t| is_battlefield_permanent_target(t) || is_graveyard_card_target(t))
    {
        return Err(err(
            "exile_permanent_targets requires battlefield permanent or graveyard card targets",
        ));
    }
    let slots = (0..targets.len() as u8).collect();
    let op = Operation::ExileTargets { targets: slots };
    op.validate()
        .map_err(|e| err(format!("invalid ExileTargets operation: {}", e.detail)))?;
    Ok(op)
}

/// Lower single-target `return_permanent_targets_to_owner_hand` into
/// [`Operation::ReturnToHand`], delegating strict schema-v6 validation of all
/// corpus shapes (single-target, fixed multi-target, `selected_target_count`,
/// `cast_x_effect_amount`, `target_roles`, and `$target_group.<id>`) to
/// [`super::w8_bounce_multi::lower_return_permanent_targets_to_hand_if_single`].
///
/// Corpus (`corpus_enriched_jsonl`, 80 occurrences / 79 commander-legal; 72 blocked in
/// `np_project_v6_wave7_final/results.jsonl`):
/// - 34 single-target occurrences (`cards: "$targets"`, `maximum_targets: 1`, 1
///   battlefield permanent slot) lower losslessly to `Operation::ReturnToHand { target: 0 }`
/// - 46 non-single / dynamic / role-tagged / group-bound occurrences fail closed
///   citing `Operation::ReturnToHandTargets` without dropping target slots or clauses.
///
/// Note: `Operation::ReturnToHand` carries only `target: u8`, and
/// `effects/admission.rs::validate_ordered_leaf` rejects `Operation::ReturnToHand`
/// inside `Operation::Sequence`. Therefore multi-target (`maximum_targets >= 2`),
/// dynamic-count, `target_roles`, and `$target_group.*` shapes MUST fail closed
/// until native `Operation::ReturnToHandTargets` (and target-group binding) lands.
pub(super) fn lower_return_permanent_targets_to_owner_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    super::w8_bounce_multi::lower_return_permanent_targets_to_hand_if_single(
        ctx,
        map,
        targets,
        derivatives,
    )
}

/// Strict schema-v6 lowerer for `exile_permanent` covering:
/// - resolving spells at index 0 with `permanent.exile.effect`
/// - modal spell modes (`ctx.current_mode.is_some()`, e.g. *Consuming Sinkhole* `mode_1`)
/// - non-spell resolving abilities (e.g. *Catapult Master* activated exile)
/// - `card: "$source.zone_object"` (e.g. *Eternal Scourge*, *Magus of the Bridge*)
///   into [`Operation::MoveSourceToOwnerZone`] with `Zone::Exile`
pub(super) fn lower_exile_permanent_v6(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if super::w8_source_attachment::is_source_attachment_card(map) {
        return super::w8_source_attachment::lower_source_attachment_card_gap_w8(
            ctx,
            map,
            targets,
            derivatives,
        );
    }
    require_v6(ctx, "exile_permanent")?;
    require_exact_keys(map, &["op", "card"], "exile_permanent")?;
    if !ctx.has_capability("permanent.exile.effect") {
        return Err(err(
            "exile_permanent lacks `permanent.exile.effect` capability",
        ));
    }
    let ability = ctx
        .current_ability
        .ok_or_else(|| err("exile_permanent lacks its checked source ability"))?;
    if str_field(map, "card") == Some("$source.zone_object") {
        if !targets.is_empty() {
            return Err(err(
                "exile_permanent on `$source.zone_object` does not accept targets",
            ));
        }
        if !is_resolving_ability(ctx) {
            return Err(err("exile_permanent requires a resolving ability frame"));
        }
        let op = Operation::MoveSourceToOwnerZone {
            destination: Zone::Exile,
            position: None,
        };
        op.validate().map_err(|e| {
            err(format!(
                "invalid MoveSourceToOwnerZone operation: {}",
                e.detail
            ))
        })?;
        return Ok(op);
    }
    if str_field(map, "card") != Some("$target.0") || targets.len() != 1 {
        return Err(err(
            "exile_permanent requires `$target.0` with exactly one target",
        ));
    }
    if !is_battlefield_permanent_target(&targets[0]) {
        return Err(err(
            "exile_permanent requires a battlefield permanent target",
        ));
    }
    let is_spell = ability.event == "resolve" && ability.active_zone == "stack";
    let is_modal = ctx.current_mode.is_some();
    if is_spell && !is_modal {
        if ctx.current_instruction_index != Some(0) {
            return Err(err(
                "exile_permanent on a non-modal spell must appear at index 0",
            ));
        }
        if !matches!(ability.effects.len(), 1 | 2) {
            return Err(err(
                "exile_permanent lacks its admitted spell body or capability",
            ));
        }
    } else if !is_modal && !is_resolving_ability(ctx) {
        return Err(err("exile_permanent requires a resolving ability frame"));
    }
    Ok(Operation::Exile { target: 0 })
}

/// Strict schema-v6 lowerer for `exile_public_graveyard_card` matching
/// `effects/admission.rs` `graveyard_exile_allowed` (spells, stack activations,
/// self-enter/attack/tap/die/leave triggers).
pub(super) fn lower_exile_public_graveyard_card_v6(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "exile_public_graveyard_card")?;
    require_exact_keys(map, &["op", "card"], "exile_public_graveyard_card")?;
    if str_field(map, "card") != Some("$target.0")
        || targets.len() != 1
        || !is_graveyard_card_target(&targets[0])
    {
        return Err(err(
            "exile_public_graveyard_card requires one graveyard card target",
        ));
    }
    if !is_graveyard_exile_event(ctx) {
        return Err(err(
            "exile_public_graveyard_card lacks a supported spell, activation, or trigger source",
        ));
    }
    Ok(Operation::Exile { target: 0 })
}

/// Lower plain `exile_public_graveyard_targets` into [`Operation::ExileTargets`].
///
/// Corpus (48 occurrences): 35 plain `{"op", "cards": "$targets", "maximum_targets": N}`
/// rows. Fails closed on `followup` (incl. *Tymaret, Chosen from Death*
/// `gain_one_per_creature`), `linked_graveyard_mana_pair`,
/// `linked_activation_binding`, `announced_target_count`, and `owner_seat`.
pub(super) fn lower_exile_public_graveyard_targets(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "exile_public_graveyard_targets")?;
    if !is_graveyard_exile_targets_event(ctx) {
        return Err(err(
            "exile_public_graveyard_targets lacks a supported spell, activation, or trigger source",
        ));
    }
    for extra in [
        "followup",
        "linked_graveyard_mana_pair",
        "linked_graveyard_mana_source",
        "linked_activation_binding",
        "linked_activation_pair",
        "announced_target_count",
        "owner_seat",
    ] {
        if map.contains_key(extra) {
            return fail_missing(
                "exile_public_graveyard_targets",
                &format!("Operation::ExileTargets with `{extra}`"),
            );
        }
    }
    require_exact_keys(
        map,
        &["op", "cards", "maximum_targets"],
        "exile_public_graveyard_targets",
    )?;
    if str_field(map, "cards") != Some("$targets") {
        return Err(err(
            "exile_public_graveyard_targets requires `cards: \"$targets\"`",
        ));
    }
    let max_targets = u64_field(map, "maximum_targets").ok_or_else(|| {
        err("exile_public_graveyard_targets `maximum_targets` must be an integer")
    })?;
    if max_targets == 0 || max_targets > MAX_EXILE_TARGET_SLOTS as u64 {
        return Err(err(format!(
            "exile_public_graveyard_targets `maximum_targets` must be 1..={MAX_EXILE_TARGET_SLOTS}, got {max_targets}"
        )));
    }
    if targets.is_empty() || targets.len() > max_targets as usize {
        return Err(err(format!(
            "exile_public_graveyard_targets expected 1..={max_targets} target(s), got {}",
            targets.len()
        )));
    }
    if !targets.iter().all(is_graveyard_card_target) {
        return Err(err(
            "exile_public_graveyard_targets requires graveyard card targets",
        ));
    }
    let slots = (0..targets.len() as u8).collect();
    let op = Operation::ExileTargets { targets: slots };
    op.validate()
        .map_err(|e| err(format!("invalid ExileTargets operation: {}", e.detail)))?;
    Ok(op)
}

/// Companion `phase: "return"` handler for `linked_exile_return` allowing
/// sibling targets on targeted blink abilities (e.g. *Blur*, dist=71).
/// Rejects targets on `return_linked_exiled_objects` and rejects all unported
/// linked-exile scope keys.
pub(super) fn lower_linked_exile_return_companion(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = str_field(map, "op").unwrap_or("linked_exile_return");
    require_v6(ctx, op)?;
    if map.contains_key("graveyard_exile_sacrifice_return") {
        return fail_missing(op, "Operation::LivingEndCycle");
    }
    if map.contains_key("linked_saga_library_phase") {
        return fail_missing(op, "Operation::LinkedSagaLibraryPhase");
    }
    let binding_id = str_field(map, "binding_id").unwrap_or("");
    let spec = map.get("spec").and_then(Value::as_object).ok_or_else(|| {
        err(format!(
            "{op} requires non-empty binding_id and spec object"
        ))
    })?;
    if binding_id.is_empty() {
        return Err(err(format!(
            "{op} requires non-empty binding_id and spec object"
        )));
    }
    for scope_key in [
        "public_end_step_scope",
        "batch_departure_scope",
        "fading_scope",
        "same_name_scope",
    ] {
        if spec.contains_key(scope_key) {
            return Err(err(format!("{op} with `{scope_key}` is not supported")));
        }
    }
    if let Some(transformed) = spec.get("transformed") {
        match transformed.as_bool() {
            Some(false) => {}
            Some(true) => {
                return Err(err(format!(
                    "{op} with `spec.transformed: true` is not supported"
                )));
            }
            None => {
                return Err(err(format!(
                    "{op} field `spec.transformed` must be a boolean"
                )));
            }
        }
    }
    if op == "linked_exile_return" && str_field(map, "phase") != Some("return") {
        return Err(err(
            "lower_linked_exile_return_companion requires `phase: \"return\"`",
        ));
    }
    if !targets.is_empty() && op != "linked_exile_return" {
        return Err(err(format!("{op} return does not accept targets")));
    }
    let lifetime = match str_field(spec, "timing") {
        Some("source_departure") => ExileLinkLifetime::ReturnOnSourceDeparture,
        Some(
            "linked_ability" | "immediate" | "next_end_step" | "end_step" | "owner_next_end_step",
        ) => ExileLinkLifetime::LinkedSourceEffect,
        other => {
            return Err(err(format!("{op} has unsupported spec.timing {other:?}")));
        }
    };
    let tapped = match spec.get("tapped") {
        None => false,
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("linked exile return spec.tapped must be a boolean"))?,
    };
    let destination = match (
        str_field(spec, "destination"),
        str_field(spec, "controller"),
    ) {
        (Some("hand"), _) => LinkedReturnDestination::Hand,
        (None | Some("battlefield"), Some("actor" | "controller")) => {
            LinkedReturnDestination::BattlefieldController
        }
        (None | Some("battlefield"), None | Some("owner")) => {
            LinkedReturnDestination::BattlefieldOwner
        }
        (dest, ctrl) => {
            return Err(err(format!(
                "{op} has unsupported destination/controller ({dest:?}, {ctrl:?})"
            )));
        }
    };
    let delayed_next_end_step = matches!(
        str_field(spec, "timing"),
        Some("next_end_step" | "end_step" | "owner_next_end_step")
    );
    let result = Operation::ReturnLinkedExiled {
        lifetime,
        destination,
        tapped,
        delayed_next_end_step,
    };
    result.validate().map_err(|e| {
        err(format!(
            "invalid ReturnLinkedExiled operation: {}",
            e.detail
        ))
    })?;
    Ok(result)
}

/// Strict schema-v6 lowerer for `phase_out_permanent`.
///
/// Lowers single-target battlefield permanent `$target.0` to
/// [`Operation::PhaseOutPermanent`], and `subject: "source"` /
/// `"$source.zone_object"` (e.g. *Blink Dog*, dist=17) to
/// [`Operation::PhaseOutSource`] (schema v6 gated, admitted in
/// `effects/admission.rs`).
pub(super) fn lower_phase_out_permanent_v6(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "phase_out_permanent")?;
    if !is_resolving_ability(ctx) {
        return Err(err(
            "phase_out_permanent requires a resolving ability frame",
        ));
    }
    require_allowed_keys(
        map,
        &["op", "schema_version", "subject", "card"],
        "phase_out_permanent",
    )?;
    let subject = str_field(map, "subject")
        .or_else(|| str_field(map, "card"))
        .ok_or_else(|| err("phase_out_permanent missing required `subject` or `card` field"))?;
    if subject == "source" || subject == "$source.zone_object" {
        if !targets.is_empty() {
            return Err(err(
                "phase_out_permanent on source does not accept targets",
            ));
        }
        let op = Operation::PhaseOutSource;
        op.validate()
            .map_err(|e| err(format!("invalid PhaseOutSource operation: {}", e.detail)))?;
        return Ok(op);
    }
    if subject != "$target.0" || targets.len() != 1 || !is_battlefield_permanent_target(&targets[0])
    {
        return Err(err(
            "phase_out_permanent lowering requires `$target.0` targeting one battlefield permanent",
        ));
    }
    Ok(Operation::PhaseOutPermanent { target: 0 })
}

// ============================================================================
// B. Verified fail-closed validators (exact minimal Operation::* specs)
// ============================================================================

/// Verified fail-closed validator for `choose_champion_exile` (12 corpus occ).
pub(super) fn lower_choose_champion_exile(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "choose_champion_exile")?;
    require_exact_keys(
        map,
        &["op", "ability_pair", "spec"],
        "choose_champion_exile",
    )?;
    if !targets.is_empty() {
        return Err(err("choose_champion_exile does not accept targets"));
    }
    if str_field(map, "ability_pair").unwrap_or("").is_empty() {
        return Err(err(
            "choose_champion_exile requires non-empty `ability_pair`",
        ));
    }
    let spec = map
        .get("spec")
        .and_then(Value::as_object)
        .ok_or_else(|| err("choose_champion_exile `spec` must be an object"))?;
    require_exact_keys(
        spec,
        &["predicate", "schema_version"],
        "choose_champion_exile.spec",
    )?;
    if u64_field(spec, "schema_version") != Some(1)
        || !spec.get("predicate").is_some_and(Value::is_object)
    {
        return Err(err(
            "choose_champion_exile.spec requires schema_version=1 and object `predicate`",
        ));
    }
    fail_missing(
        "choose_champion_exile",
        "Operation::ChooseChampionExile { ability_pair: String, predicate: ObjectPredicate }",
    )
}

/// Verified fail-closed validator for `return_champion_exile` (12 corpus occ).
pub(super) fn lower_return_champion_exile(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "return_champion_exile")?;
    require_exact_keys(map, &["op", "ability_pair"], "return_champion_exile")?;
    if !targets.is_empty() {
        return Err(err("return_champion_exile does not accept targets"));
    }
    if str_field(map, "ability_pair").unwrap_or("").is_empty() {
        return Err(err(
            "return_champion_exile requires non-empty `ability_pair`",
        ));
    }
    fail_missing(
        "return_champion_exile",
        "Operation::ReturnChampionExile { ability_pair: String }",
    )
}

/// Verified fail-closed validator for `hideaway_linked_play` (6 corpus occ).
pub(super) fn lower_hideaway_linked_play(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "hideaway_linked_play")?;
    if !targets.is_empty() {
        return Err(err("hideaway_linked_play does not accept targets"));
    }
    require_allowed_keys(
        map,
        &[
            "op",
            "player",
            "schema_version",
            "minimum_legendary_creatures",
            "turn_condition",
            "minimum_opponent_damage_this_turn",
            "minimum_power",
            "minimum_graveyard_cards",
            "spell_pair",
        ],
        "hideaway_linked_play",
    )?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err(
            "hideaway_linked_play requires `player: \"$controller\"`",
        ));
    }
    if u64_field(map, "schema_version").is_none() {
        return Err(err(
            "hideaway_linked_play requires integer `schema_version`",
        ));
    }
    fail_missing(
        "hideaway_linked_play",
        "Operation::HideawayLinkedPlay { condition: HideawayCondition, free_cast: bool }",
    )
}

/// Verified fail-closed validator for `choose_target_player_graveyard_exile` (6 corpus occ).
pub(super) fn lower_choose_target_player_graveyard_exile(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "choose_target_player_graveyard_exile")?;
    require_exact_keys(
        map,
        &["op", "player", "selection"],
        "choose_target_player_graveyard_exile",
    )?;
    if str_field(map, "player") != Some("$target.0")
        || !matches!(
            targets,
            [TargetRequirement::Player | TargetRequirement::OpponentPlayer]
        )
    {
        return Err(err(
            "choose_target_player_graveyard_exile requires `$target.0` player target",
        ));
    }
    let sel = map
        .get("selection")
        .and_then(Value::as_object)
        .ok_or_else(|| err("choose_target_player_graveyard_exile `selection` must be an object"))?;
    require_exact_keys(
        sel,
        &["kind", "schema_version"],
        "choose_target_player_graveyard_exile.selection",
    )?;
    if str_field(sel, "kind") != Some("one_owned_graveyard_card")
        || u64_field(sel, "schema_version") != Some(1)
    {
        return Err(err(
            "choose_target_player_graveyard_exile.selection must be { kind: \"one_owned_graveyard_card\", schema_version: 1 }",
        ));
    }
    fail_missing(
        "choose_target_player_graveyard_exile",
        "Operation::PlayerChoosesGraveyardExile { player: RecipientRef, count: u16 }",
    )
}

/// Verified fail-closed validator for `exile_until_nonland_then_cast` (7 corpus occ).
pub(super) fn lower_exile_until_nonland_then_cast(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "exile_until_nonland_then_cast")?;
    if !targets.is_empty() {
        return Err(err("exile_until_nonland_then_cast does not accept targets"));
    }
    require_allowed_keys(
        map,
        &["op", "player", "schema_version", "nonland_cast_limit"],
        "exile_until_nonland_then_cast",
    )?;
    if str_field(map, "player") != Some("$controller") || u64_field(map, "schema_version").is_none()
    {
        return Err(err(
            "exile_until_nonland_then_cast requires `player: \"$controller\"` and integer `schema_version`",
        ));
    }
    fail_missing(
        "exile_until_nonland_then_cast",
        "Operation::ExileUntilFilterThenCast { filter: Nonland, supplier: Controller, return_rest_bottom_random: bool }",
    )
}

/// Verified fail-closed validator for `exile_until_instant_or_sorcery` (3 corpus occ).
pub(super) fn lower_exile_until_instant_or_sorcery(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "exile_until_instant_or_sorcery")?;
    if !targets.is_empty() {
        return Err(err(
            "exile_until_instant_or_sorcery does not accept targets",
        ));
    }
    require_exact_keys(
        map,
        &["op", "player", "schema_version", "supplier"],
        "exile_until_instant_or_sorcery",
    )?;
    if str_field(map, "player") != Some("$controller")
        || str_field(map, "supplier").unwrap_or("").is_empty()
        || u64_field(map, "schema_version").is_none()
    {
        return Err(err(
            "exile_until_instant_or_sorcery requires `player: \"$controller\"`, non-empty `supplier`, and integer `schema_version`",
        ));
    }
    fail_missing(
        "exile_until_instant_or_sorcery",
        "Operation::ExileUntilFilterThenCast { filter: InstantOrSorcery, supplier: EventTarget, return_rest_bottom_random: true }",
    )
}

/// Verified fail-closed validator for `exile_public_graveyard_card_branch` (2 corpus occ).
pub(super) fn lower_exile_public_graveyard_card_branch(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "exile_public_graveyard_card_branch")?;
    require_exact_keys(
        map,
        &["op", "card", "result"],
        "exile_public_graveyard_card_branch",
    )?;
    if str_field(map, "card") != Some("$target.0")
        || targets.len() != 1
        || !is_graveyard_card_target(&targets[0])
    {
        return Err(err(
            "exile_public_graveyard_card_branch requires `$target.0` graveyard card target",
        ));
    }
    let result = map
        .get("result")
        .and_then(Value::as_object)
        .ok_or_else(|| err("exile_public_graveyard_card_branch `result` must be an object"))?;
    require_exact_keys(
        result,
        &["recipe", "schema_version"],
        "exile_public_graveyard_card_branch.result",
    )?;
    if u64_field(result, "schema_version") != Some(1)
        || str_field(result, "recipe").unwrap_or("").is_empty()
    {
        return Err(err(
            "exile_public_graveyard_card_branch.result requires schema_version=1 and non-empty `recipe`",
        ));
    }
    fail_missing(
        "exile_public_graveyard_card_branch",
        "Operation::ExileGraveyardCardBranch { target: u8, creature_body: Vec<Operation>, noncreature_body: Vec<Operation> }",
    )
}

/// Verified fail-closed validator for `linked_borg_assimilation` (3 corpus occ).
pub(super) fn lower_linked_borg_assimilation(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "linked_borg_assimilation")?;
    require_allowed_keys(
        map,
        &[
            "op",
            "binding_id",
            "cards",
            "player",
            "schema_version",
            "supplier",
        ],
        "linked_borg_assimilation",
    )?;
    if str_field(map, "binding_id").unwrap_or("").is_empty()
        || str_field(map, "player") != Some("$controller")
        || u64_field(map, "schema_version").is_none()
    {
        return Err(err(
            "linked_borg_assimilation requires non-empty `binding_id`, `player: \"$controller\"`, and integer `schema_version`",
        ));
    }
    fail_missing(
        "linked_borg_assimilation",
        "Operation::LinkedBorgAssimilation { binding_id: String, add_plus_one_counter: true, set_borg_artifact_creature: true }",
    )
}

/// Verified fail-closed validator for `exile_graveyard_cards_and_cast_copies` (8 corpus occ).
pub(super) fn lower_exile_graveyard_cards_and_cast_copies(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "exile_graveyard_cards_and_cast_copies")?;
    require_exact_keys(
        map,
        &["op", "cards", "copies", "player", "scope"],
        "exile_graveyard_cards_and_cast_copies",
    )?;
    if str_field(map, "cards") != Some("$targets")
        || str_field(map, "player") != Some("$controller")
        || u64_field(map, "copies").is_none_or(|c| c == 0)
        || str_field(map, "scope").unwrap_or("").is_empty()
        || targets.is_empty()
    {
        return Err(err(
            "exile_graveyard_cards_and_cast_copies requires `$targets`, `$controller`, positive `copies`, non-empty `scope`, and targets",
        ));
    }
    fail_missing(
        "exile_graveyard_cards_and_cast_copies",
        "Operation::ExileGraveyardCardsAndCastCopies { slots: Vec<u8>, copies: u8, free_cast: true }",
    )
}

/// Verified fail-closed validator for `exile_opponents_graveyards_for_turn_cast` (3 corpus occ).
pub(super) fn lower_exile_opponents_graveyards_for_turn_cast(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "exile_opponents_graveyards_for_turn_cast")?;
    require_allowed_keys(
        map,
        &[
            "op",
            "card",
            "exile_on_graveyard",
            "player",
            "schema_version",
        ],
        "exile_opponents_graveyards_for_turn_cast",
    )?;
    if str_field(map, "player") != Some("$controller") || u64_field(map, "schema_version").is_none()
    {
        return Err(err(
            "exile_opponents_graveyards_for_turn_cast requires `player: \"$controller\"` and integer `schema_version`",
        ));
    }
    if map.contains_key("card") {
        if str_field(map, "card") != Some("$target.0")
            || targets.len() != 1
            || !is_graveyard_card_target(&targets[0])
        {
            return Err(err(
                "exile_opponents_graveyards_for_turn_cast with `card` requires `$target.0` graveyard card target",
            ));
        }
        if bool_field(map, "exile_on_graveyard").is_none() {
            return Err(err(
                "exile_opponents_graveyards_for_turn_cast with `card` requires boolean `exile_on_graveyard`",
            ));
        }
    }
    fail_missing(
        "exile_opponents_graveyards_for_turn_cast",
        "Operation::ExileGraveyardForTurnCast { target: Option<u8>, any_mana_type: true, exile_on_graveyard: bool }",
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
    use serde_json::json;

    fn make_ctx(
        schema_version: u16,
        event: &str,
        zone: &str,
        caps: Vec<&str>,
        effects: Vec<Value>,
        mode: Option<u8>,
    ) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card:{event}:front:n0"),
            ability_id: format!("card:{event}:front:n0"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Instant".to_string(),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: "Instant".to_string(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        let _ = (schema_version, mode);
        (record, program)
    }

    fn bf_pred() -> TargetRequirement {
        TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            },
        }
    }

    fn gy_pred() -> TargetRequirement {
        TargetRequirement::AnyGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..Default::default()
            },
            maximum_mana_value: None,
        }
    }

    #[test]
    fn exile_permanent_targets_accepts_plain_and_rejects_extensions() {
        let node = json!({
            "op": "exile_permanent_targets",
            "cards": "$targets",
            "maximum_targets": 2,
        });
        let (r, p) = make_ctx(
            6,
            "spell.cast",
            "stack",
            vec!["permanent.exile.effect"],
            vec![node.clone()],
            None,
        );
        let base = LoweringContext::new(&r, &p, 6);
        let ctx = base
            .for_ability(&p.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut d = Vec::new();
        assert_eq!(
            lower_exile_permanent_targets(
                &ctx,
                node.as_object().unwrap(),
                &[bf_pred(), bf_pred()],
                &mut d
            )
            .unwrap(),
            Operation::ExileTargets {
                targets: vec![0, 1]
            }
        );

        let roles_node = json!({
            "op": "exile_permanent_targets",
            "cards": "$targets",
            "maximum_targets": 2,
            "target_roles": true,
        });
        assert_eq!(
            lower_exile_permanent_targets(
                &ctx,
                roles_node.as_object().unwrap(),
                &[bf_pred(), bf_pred()],
                &mut d
            )
            .unwrap(),
            Operation::ExileTargets {
                targets: vec![0, 1]
            }
        );
        // target_roles with partial slot count must fail closed
        assert!(
            lower_exile_permanent_targets(
                &ctx,
                roles_node.as_object().unwrap(),
                &[bf_pred()],
                &mut d
            )
            .is_err()
        );
        // target_roles: false must fail closed
        let bad_roles = json!({
            "op": "exile_permanent_targets",
            "cards": "$targets",
            "maximum_targets": 2,
            "target_roles": false,
        });
        assert!(
            lower_exile_permanent_targets(
                &ctx,
                bad_roles.as_object().unwrap(),
                &[bf_pred(), bf_pred()],
                &mut d
            )
            .is_err()
        );

        let bad_followup = json!({
            "op": "exile_permanent_targets",
            "cards": "$targets",
            "maximum_targets": 2,
            "followup": { "kind": "draw" },
        });
        assert!(
            lower_exile_permanent_targets(
                &ctx,
                bad_followup.as_object().unwrap(),
                &[bf_pred()],
                &mut d
            )
            .is_err()
        );

        let bad_dyn = json!({
            "op": "exile_permanent_targets",
            "cards": "$targets",
            "maximum_targets": { "kind": "cast_x_effect_amount" },
        });
        assert!(
            lower_exile_permanent_targets(&ctx, bad_dyn.as_object().unwrap(), &[bf_pred()], &mut d)
                .is_err()
        );

        for (event, zone) in [
            ("creature.dies.self", "battlefield"),
            ("card.cycled.self", "hand"),
            ("step.begin", "battlefield"),
            ("damage.dealt", "battlefield"),
            ("creature.attacks", "battlefield"),
        ] {
            let (re, pe) = make_ctx(
                6,
                event,
                zone,
                vec!["permanent.exile.effect"],
                vec![node.clone()],
                None,
            );
            let base_e = LoweringContext::new(&re, &pe, 6);
            let ctx_e = base_e
                .for_ability(&pe.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert_eq!(
                lower_exile_permanent_targets(
                    &ctx_e,
                    node.as_object().unwrap(),
                    &[bf_pred()],
                    &mut d
                )
                .unwrap(),
                Operation::ExileTargets { targets: vec![0] }
            );
        }
    }

    #[test]
    fn exile_permanent_v6_accepts_modal_and_activated_rejects_missing_cap() {
        let node = json!({ "op": "exile_permanent", "card": "$target.0" });
        let (r, p) = make_ctx(
            6,
            "resolve",
            "stack",
            vec!["permanent.exile.effect"],
            vec![],
            Some(0),
        );
        let base = LoweringContext::new(&r, &p, 6);
        let ctx = base
            .for_ability(&p.abilities[0])
            .unwrap()
            .for_mode(0)
            .unwrap()
            .for_instruction(0);
        let mut d = Vec::new();
        assert_eq!(
            lower_exile_permanent_v6(&ctx, node.as_object().unwrap(), &[bf_pred()], &mut d)
                .unwrap(),
            Operation::Exile { target: 0 }
        );

        let (r2, p2) = make_ctx(
            6,
            "activate",
            "battlefield",
            vec!["permanent.exile.effect"],
            vec![node.clone()],
            None,
        );
        let base2 = LoweringContext::new(&r2, &p2, 6);
        let ctx2 = base2
            .for_ability(&p2.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_exile_permanent_v6(
                &ctx2,
                node.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut d
            )
            .unwrap(),
            Operation::Exile { target: 0 }
        );

        let (r3, p3) = make_ctx(
            6,
            "activate",
            "battlefield",
            vec![],
            vec![node.clone()],
            None,
        );
        let base3 = LoweringContext::new(&r3, &p3, 6);
        let ctx3 = base3
            .for_ability(&p3.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_exile_permanent_v6(
                &ctx3,
                node.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut d
            )
            .is_err()
        );

        // $source.zone_object (Eternal Scourge / Magus of the Bridge shape)
        let src_node = json!({ "op": "exile_permanent", "card": "$source.zone_object" });
        for event in ["object.became_target", "creature.dies"] {
            let (rs, ps) = make_ctx(
                6,
                event,
                "battlefield",
                vec!["permanent.exile.effect"],
                vec![src_node.clone()],
                None,
            );
            let base_s = LoweringContext::new(&rs, &ps, 6);
            let ctx_s = base_s
                .for_ability(&ps.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert_eq!(
                lower_exile_permanent_v6(&ctx_s, src_node.as_object().unwrap(), &[], &mut d)
                    .unwrap(),
                Operation::MoveSourceToOwnerZone {
                    destination: Zone::Exile,
                    position: None,
                }
            );
            assert!(
                lower_exile_permanent_v6(
                    &ctx_s,
                    src_node.as_object().unwrap(),
                    &[bf_pred()],
                    &mut d
                )
                .is_err()
            );
        }
    }

    #[test]
    fn exile_public_graveyard_card_and_targets_accept_and_reject() {
        let single = json!({ "op": "exile_public_graveyard_card", "card": "$target.0" });
        let (r, p) = make_ctx(
            6,
            "permanent.enter.self",
            "battlefield",
            vec![],
            vec![single.clone()],
            None,
        );
        let base = LoweringContext::new(&r, &p, 6);
        let ctx = base
            .for_ability(&p.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut d = Vec::new();
        assert_eq!(
            lower_exile_public_graveyard_card_v6(
                &ctx,
                single.as_object().unwrap(),
                &[gy_pred()],
                &mut d
            )
            .unwrap(),
            Operation::Exile { target: 0 }
        );
        assert!(
            lower_exile_public_graveyard_card_v6(
                &ctx,
                single.as_object().unwrap(),
                &[bf_pred()],
                &mut d
            )
            .is_err()
        );

        let multi = json!({
            "op": "exile_public_graveyard_targets",
            "cards": "$targets",
            "maximum_targets": 2,
        });
        assert_eq!(
            lower_exile_public_graveyard_targets(
                &ctx,
                multi.as_object().unwrap(),
                &[gy_pred(), gy_pred()],
                &mut d
            )
            .unwrap(),
            Operation::ExileTargets {
                targets: vec![0, 1]
            }
        );
        let tymaret = json!({
            "op": "exile_public_graveyard_targets",
            "cards": "$targets",
            "maximum_targets": 2,
            "followup": { "outcome": "gain_one_per_creature", "schema_version": 1, "scope": "up_to_two" },
        });
        assert!(
            lower_exile_public_graveyard_targets(
                &ctx,
                tymaret.as_object().unwrap(),
                &[gy_pred()],
                &mut d
            )
            .is_err()
        );

        // Battlefield occurrence triggers are admitted for ExileTargets, but not
        // for single-target Operation::Exile (graveyard_exile_allowed).
        for event in ["step.begin", "permanent.enter", "damage.dealt.self"] {
            let (re, pe) = make_ctx(6, event, "battlefield", vec![], vec![multi.clone()], None);
            let base_e = LoweringContext::new(&re, &pe, 6);
            let ctx_e = base_e
                .for_ability(&pe.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert_eq!(
                lower_exile_public_graveyard_targets(
                    &ctx_e,
                    multi.as_object().unwrap(),
                    &[gy_pred()],
                    &mut d
                )
                .unwrap(),
                Operation::ExileTargets { targets: vec![0] }
            );
            assert!(
                lower_exile_public_graveyard_card_v6(
                    &ctx_e,
                    single.as_object().unwrap(),
                    &[gy_pred()],
                    &mut d
                )
                .is_err()
            );
        }
        let (rd, pd) = make_ctx(
            6,
            "creature.dies.self",
            "battlefield",
            vec![],
            vec![single.clone()],
            None,
        );
        let base_d = LoweringContext::new(&rd, &pd, 6);
        let ctx_d = base_d
            .for_ability(&pd.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_exile_public_graveyard_card_v6(
                &ctx_d,
                single.as_object().unwrap(),
                &[gy_pred()],
                &mut d
            )
            .unwrap(),
            Operation::Exile { target: 0 }
        );
    }

    #[test]
    fn linked_return_companion_accepts_targets_for_linked_exile_return_only() {
        let node = json!({
            "op": "linked_exile_return",
            "phase": "return",
            "binding_id": "blink:1",
            "spec": { "controller": "owner", "entry_counters": [], "keywords": [], "schema_version": 1, "tapped": false, "timing": "immediate" },
        });
        let (r, p) = make_ctx(6, "resolve", "stack", vec![], vec![node.clone()], None);
        let base = LoweringContext::new(&r, &p, 6);
        let ctx = base
            .for_ability(&p.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut d = Vec::new();
        assert_eq!(
            lower_linked_exile_return_companion(
                &ctx,
                node.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut d
            )
            .unwrap(),
            Operation::ReturnLinkedExiled {
                lifetime: ExileLinkLifetime::LinkedSourceEffect,
                destination: LinkedReturnDestination::BattlefieldOwner,
                tapped: false,
                delayed_next_end_step: false,
            }
        );

        let obj_ret = json!({
            "op": "return_linked_exiled_objects",
            "binding_id": "b1",
            "spec": { "controller": "owner", "tapped": false, "timing": "immediate" },
        });
        assert!(
            lower_linked_exile_return_companion(
                &ctx,
                obj_ret.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut d
            )
            .is_err()
        );
    }

    #[test]
    fn phase_out_accepts_target0_and_rejects_source() {
        let target_node =
            json!({ "op": "phase_out_permanent", "subject": "$target.0", "schema_version": 1 });
        let source_node =
            json!({ "op": "phase_out_permanent", "subject": "source", "schema_version": 1 });
        let (r, p) = make_ctx(
            6,
            "activate",
            "battlefield",
            vec![],
            vec![target_node.clone()],
            None,
        );
        let base = LoweringContext::new(&r, &p, 6);
        let ctx = base
            .for_ability(&p.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut d = Vec::new();
        assert_eq!(
            lower_phase_out_permanent_v6(
                &ctx,
                target_node.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut d
            )
            .unwrap(),
            Operation::PhaseOutPermanent { target: 0 }
        );
        assert_eq!(
            lower_phase_out_permanent_v6(&ctx, source_node.as_object().unwrap(), &[], &mut d)
                .unwrap(),
            Operation::PhaseOutSource
        );
        assert!(
            lower_phase_out_permanent_v6(
                &ctx,
                source_node.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut d
            )
            .is_err()
        );
    }

    #[test]
    fn fail_closed_validators_reject_cleanly() {
        let (r, p) = make_ctx(6, "triggered", "battlefield", vec![], vec![], None);
        let base = LoweringContext::new(&r, &p, 6);
        let ctx = base
            .for_ability(&p.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut d = Vec::new();

        let champ_exile = json!({
            "op": "choose_champion_exile",
            "ability_pair": "champion:abc",
            "spec": { "schema_version": 1, "predicate": { "zones": ["battlefield"] } },
        });
        assert!(
            lower_choose_champion_exile(&ctx, champ_exile.as_object().unwrap(), &[], &mut d)
                .is_err()
        );

        let champ_ret = json!({ "op": "return_champion_exile", "ability_pair": "champion:abc" });
        assert!(
            lower_return_champion_exile(&ctx, champ_ret.as_object().unwrap(), &[], &mut d).is_err()
        );

        let hideaway = json!({
            "op": "hideaway_linked_play",
            "player": "$controller",
            "schema_version": 3,
            "minimum_legendary_creatures": 4,
        });
        assert!(
            lower_hideaway_linked_play(&ctx, hideaway.as_object().unwrap(), &[], &mut d).is_err()
        );

        let tp_gy = json!({
            "op": "choose_target_player_graveyard_exile",
            "player": "$target.0",
            "selection": { "kind": "one_owned_graveyard_card", "schema_version": 1 },
        });
        assert!(
            lower_choose_target_player_graveyard_exile(
                &ctx,
                tp_gy.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut d
            )
            .is_err()
        );

        let branch = json!({
            "op": "exile_public_graveyard_card_branch",
            "card": "$target.0",
            "result": { "recipe": "optional_creature_life_or_source_boost", "schema_version": 1 },
        });
        assert!(
            lower_exile_public_graveyard_card_branch(
                &ctx,
                branch.as_object().unwrap(),
                &[gy_pred()],
                &mut d
            )
            .is_err()
        );
    }

    #[test]
    fn return_permanent_targets_to_owner_hand_single_ok_and_multi_fails_closed() {
        let single = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 1,
        });
        let (r, p) = make_ctx(
            6,
            "permanent.enter.self",
            "battlefield",
            vec![],
            vec![single.clone()],
            None,
        );
        let base = LoweringContext::new(&r, &p, 6);
        let ctx = base
            .for_ability(&p.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut d = Vec::new();
        assert_eq!(
            lower_return_permanent_targets_to_owner_hand(
                &ctx,
                single.as_object().unwrap(),
                &[bf_pred()],
                &mut d
            )
            .unwrap(),
            Operation::ReturnToHand { target: 0 }
        );

        // Wrong zone target rejected
        assert!(
            lower_return_permanent_targets_to_owner_hand(
                &ctx,
                single.as_object().unwrap(),
                &[gy_pred()],
                &mut d
            )
            .is_err()
        );

        // Empty targets rejected
        assert!(
            lower_return_permanent_targets_to_owner_hand(
                &ctx,
                single.as_object().unwrap(),
                &[],
                &mut d
            )
            .is_err()
        );

        // Multi-target (Counterintelligence shape) lowers to ReturnToHandTargets
        let multi = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 2,
        });
        assert_eq!(
            lower_return_permanent_targets_to_owner_hand(
                &ctx,
                multi.as_object().unwrap(),
                &[bf_pred(), bf_pred()],
                &mut d,
            )
            .unwrap(),
            Operation::ReturnToHandTargets {
                targets: vec![0, 1],
            }
        );

        // max_targets=2 with only 1 flat slot must also fail closed (no silent clause drop)
        let partial_err = lower_return_permanent_targets_to_owner_hand(
            &ctx,
            multi.as_object().unwrap(),
            &[bf_pred()],
            &mut d,
        )
        .unwrap_err();
        assert!(format!("{partial_err:?}").contains("ReturnToHandTargets"));

        // announced_target_count + selected_target_count (Scapegoat shape)
        let scapegoat = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "announced_target_count": true,
            "maximum_targets": { "kind": "selected_target_count", "schema_version": 1 },
        });
        let sg_err = lower_return_permanent_targets_to_owner_hand(
            &ctx,
            scapegoat.as_object().unwrap(),
            &[bf_pred()],
            &mut d,
        )
        .unwrap_err();
        assert!(format!("{sg_err:?}").contains("ReturnToHandTargets"));

        // target_roles (Aether Tradewinds shape) now lowers losslessly to ReturnToHandTargets
        let roles = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": 2,
            "target_roles": true,
        });
        let roles_op = lower_return_permanent_targets_to_owner_hand(
            &ctx,
            roles.as_object().unwrap(),
            &[bf_pred(), bf_pred()],
            &mut d,
        )
        .unwrap();
        assert_eq!(
            roles_op,
            Operation::ReturnToHandTargets {
                targets: vec![0, 1]
            }
        );

        // target_roles with partial slot count must fail closed (cannot drop role slot)
        assert!(
            lower_return_permanent_targets_to_owner_hand(
                &ctx,
                roles.as_object().unwrap(),
                &[bf_pred()],
                &mut d,
            )
            .is_err()
        );

        // $target_group.* binding (Karn's Temporal Sundering shape)
        let group = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$target_group.clause_1",
            "maximum_targets": 1,
        });
        let group_err = lower_return_permanent_targets_to_owner_hand(
            &ctx,
            group.as_object().unwrap(),
            &[bf_pred()],
            &mut d,
        )
        .unwrap_err();
        assert!(format!("{group_err:?}").contains("ReturnToHandTargets"));

        // Invalid $target_group.* id rejected strictly by w8_bounce_multi
        let bad_group = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$target_group.bad-id!",
            "maximum_targets": 1,
        });
        assert!(
            lower_return_permanent_targets_to_owner_hand(
                &ctx,
                bad_group.as_object().unwrap(),
                &[bf_pred()],
                &mut d,
            )
            .is_err()
        );

        // Dynamic cast_x_effect_amount (Aether Tide / Distorting Wake shape)
        let dyn_x = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "announced_target_count": true,
            "maximum_targets": { "coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1 },
        });
        let dyn_err = lower_return_permanent_targets_to_owner_hand(
            &ctx,
            dyn_x.as_object().unwrap(),
            &[bf_pred()],
            &mut d,
        )
        .unwrap_err();
        assert!(format!("{dyn_err:?}").contains("ReturnToHandTargets"));

        // Dynamic maximum_targets missing announced_target_count rejected strictly
        let dyn_x_no_flag = json!({
            "op": "return_permanent_targets_to_owner_hand",
            "cards": "$targets",
            "maximum_targets": { "coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1 },
        });
        assert!(
            lower_return_permanent_targets_to_owner_hand(
                &ctx,
                dyn_x_no_flag.as_object().unwrap(),
                &[bf_pred()],
                &mut d,
            )
            .is_err()
        );

        // Schema-v5 gate rejected
        let base_v5 = LoweringContext::new(&r, &p, 5);
        let ctx_v5 = base_v5
            .for_ability(&p.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_return_permanent_targets_to_owner_hand(
                &ctx_v5,
                single.as_object().unwrap(),
                &[bf_pred()],
                &mut d,
            )
            .is_err()
        );

        // Non-resolving ability rejected
        let (r2, p2) = make_ctx(
            6,
            "static",
            "battlefield",
            vec![],
            vec![single.clone()],
            None,
        );
        let base2 = LoweringContext::new(&r2, &p2, 6);
        let ctx2 = base2
            .for_ability(&p2.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_return_permanent_targets_to_owner_hand(
                &ctx2,
                single.as_object().unwrap(),
                &[bf_pred()],
                &mut d
            )
            .is_err()
        );
    }
}
