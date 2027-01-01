//! Exile / graveyard-exile / linked-exile-return lowerers split verbatim from `w7_inst_exile_phase.rs`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::{
    ApnapAction, ApnapSelection, ApnapZone, CardType, ObjectPredicate, RecipientRef, TokenDefinition,
};
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{LinkedReturnDestination, Operation};
use _np_rules_native::game::state::{ExileLinkLifetime, Zone};

use crate::lowering::context::{
    LoweringContext, LoweringResult, err, require_exact_fields_labeled as require_exact_keys,
    require_v6, str_field,
};

const MAX_EXILE_TARGET_SLOTS: usize = 4;


fn bool_field(map: &Map<String, Value>, key: &str) -> Option<bool> {
    map.get(key).and_then(Value::as_bool)
}


fn u64_field(map: &Map<String, Value>, key: &str) -> Option<u64> {
    map.get(key).and_then(Value::as_u64)
}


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


/// Lower plain or role-tagged `exile_permanent_targets` into [`Operation::ExileTargets`].
///
/// Corpus (26 occurrences): 19 plain `{"op", "cards": "$targets", "maximum_targets": N}`
/// rows (incl. *Ulamog, the Ceaseless Hunger* AB[1] with `count: 2`), plus
/// role-tagged `target_roles: true` with exact `2..=4` flat slots (e.g. *Grip of Desolation*).
/// Fails closed on dynamic `maximum_targets` (`cast_x_effect_amount`,
/// `selected_target_count`), partial `target_roles` slot counts, and extension
/// fields (`announced_target_count`, `followup`, `opponent_exile_draw_version`,
/// `exile_land_search_version`).
pub(crate) fn lower_optional_exile_power_life(
    ctx: &LoweringContext<'_>, effect: &Value, targets: &[TargetRequirement],
    groups: &[_np_rules_native::game::artifacts::action_targets::TargetGroup],
) -> LoweringResult<Option<Operation>> {
    use _np_rules_native::game::artifacts::{
        optional_exile_power_life_body, optional_exile_power_life_groups,
    };
    let Some(ability) = ctx.current_ability else { return Ok(None); };
    if !matches!(ability.effects.as_slice(), [exile, life]
        if exile["op"] == "exile_permanent_targets" && life["op"] == "life"
            && life.get("optional_target_result").is_some())
    {
        return Ok(None);
    }
    let expected = [
        serde_json::json!({"op":"exile_permanent_targets","cards":"$targets","maximum_targets":1}),
        serde_json::json!({
            "op":"life", "optional_target_result":{"index":0,"schema_version":1},
            "player":{"index":0,"kind":"target_controller_information","schema_version":1},
            "delta":{"binding_id":null,"characteristic":"power","coefficient":1,
                "history_fact":null,"kind":"scalar_effect_amount","origin":"target_characteristic",
                "schema_version":1},
        }),
    ];
    let fail = || err("optional exile life requires its exact other creature and controller power result");
    if ctx.schema_version != 6 || ability.event != "permanent.enter.self"
        || ability.active_zone != "battlefield" || ctx.has_instruction_children()
        || !ability.modes.is_empty()
        || !ctx.has_capability("resolution.effect_program.optional_target_result")
        || !ctx.has_capability("resolution.target_controller_information")
        || !ctx.has_capability("permanent.exile.effect") || !ctx.has_capability("life.change.effect")
        || !ctx.has_capability("target.revalidate_resolution")
        || !optional_exile_power_life_groups(targets, groups)
        || ability.effects != expected
    {
        return Err(fail());
    }
    let index = ctx.current_instruction_index.ok_or_else(fail)?;
    if expected.get(index) != Some(effect) { return Err(fail()); }
    optional_exile_power_life_body().get(index).cloned().map(Some).ok_or_else(fail)
}

pub(crate) fn lower_exile_permanent_targets(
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


/// Strict schema-v6 lowerer for `exile_permanent` covering:
/// - resolving spells at index 0 with `permanent.exile.effect`
/// - modal spell modes (`ctx.current_mode.is_some()`, e.g. *Consuming Sinkhole* `mode_1`)
/// - non-spell resolving abilities (e.g. *Catapult Master* activated exile)
/// - `card: "$source.zone_object"` (e.g. *Eternal Scourge*, *Magus of the Bridge*)
///   into [`Operation::MoveSourceToOwnerZone`] with `Zone::Exile`
pub(crate) fn lower_exile_permanent_v6(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if crate::lowering::attachments::source_source_attachment::is_source_attachment_card(map) {
        return crate::lowering::attachments::source_source_attachment::lower_source_attachment_card_gap_w8(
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
pub(crate) fn lower_exile_public_graveyard_card_v6(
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
pub(crate) fn lower_exile_public_graveyard_targets(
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
pub(crate) fn lower_linked_exile_return_companion(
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
    let transformed = match spec.get("transformed") {
        None => false,
        Some(raw) => raw.as_bool().ok_or_else(|| {
            err(format!("{op} field `spec.transformed` must be a boolean"))
        })?,
    };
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
    let entry_counters = crate::lowering::linked_exile::parse_linked_entry_counters(
        spec,
        ctx.schema_version,
        "linked_exile_return spec",
    )?;
    if !entry_counters.is_empty() && destination == LinkedReturnDestination::Hand {
        return Err(err(
            "linked exile returned to hand cannot enter with counters",
        ));
    }
    if !entry_counters.is_empty()
        && !matches!(
            str_field(spec, "timing"),
            Some("immediate" | "next_end_step")
        )
    {
        return Err(err(
            "linked_exile_return spec with non-empty `entry_counters` is only supported for immediate or next_end_step timing",
        ));
    }
    if transformed {
        let expected_version = match destination {
            LinkedReturnDestination::BattlefieldController => 4,
            LinkedReturnDestination::BattlefieldOwner => 16,
            LinkedReturnDestination::Hand => {
                return Err(err(
                    "linked_exile_return with `spec.transformed: true` cannot return to hand",
                ));
            }
        };
        if str_field(spec, "timing") != Some("immediate") {
            return Err(err(
                "linked_exile_return with `spec.transformed: true` requires immediate timing",
            ));
        }
        if tapped {
            return Err(err(
                "linked_exile_return with `spec.transformed: true` cannot enter tapped",
            ));
        }
        if !entry_counters.is_empty() {
            return Err(err(
                "linked_exile_return with `spec.transformed: true` cannot carry entry counters",
            ));
        }
        if spec
            .get("keywords")
            .and_then(Value::as_array)
            .is_some_and(|kws| !kws.is_empty())
        {
            return Err(err(
                "linked_exile_return with `spec.transformed: true` cannot carry keywords",
            ));
        }
        if spec.get("schema_version").and_then(Value::as_u64) != Some(expected_version) {
            return Err(err(format!(
                "{op} with `spec.transformed: true` requires spec.schema_version {expected_version}"
            )));
        }
    }
    let delayed_next_end_step = matches!(
        str_field(spec, "timing"),
        Some("next_end_step" | "end_step" | "owner_next_end_step")
    );
    let result = Operation::ReturnLinkedExiled {
        lifetime,
        destination,
        tapped,
        delayed_next_end_step,
        entry_counters,
        transformed,
    };
    result.validate().map_err(|e| {
        err(format!(
            "invalid ReturnLinkedExiled operation: {}",
            e.detail
        ))
    })?;
    Ok(result)
}


/// A targeted player chooses one card from their own graveyard during resolution.
pub(crate) fn lower_choose_target_player_graveyard_exile(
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
    if let Some(result) = sel.get("result") {
        use _np_rules_native::game::artifacts::instruction::ChooseGraveyardReturnSpec;

        require_exact_keys(sel, &["kind", "schema_version", "result"], "graveyard exile with result")?;
        let result = result.as_object().ok_or_else(|| err("graveyard exile result must be an object"))?;
        require_exact_keys(result, &["card_type", "life_gain", "schema_version"], "graveyard exile result")?;
        if str_field(sel, "kind") != Some("one_owned_graveyard_card")
            || u64_field(sel, "schema_version") != Some(2)
            || str_field(result, "card_type") != Some("creature")
            || u64_field(result, "schema_version") != Some(1)
            || !ctx.current_ability.is_some_and(|ability| {
                ability.event == "activate" && ability.active_zone == "battlefield"
                    && ability.template_id() == Some("target-player-graveyard-exile-choice-result-v2")
                    && ability.has_capability("choice.affected_player.graveyard_exile_creature_life")
            })
        {
            return Err(err("unsupported graveyard exile choice/result envelope"));
        }
        let amount = u64_field(result, "life_gain").and_then(|n| u32::try_from(n).ok())
            .ok_or_else(|| err("graveyard exile life gain requires u32"))?;
        let spec = ChooseGraveyardReturnSpec::exile_with_life(CardType::Creature, amount);
        spec.validate().map_err(|error| err(error.detail))?;
        return Ok(Operation::ChooseGraveyardCardToZone { spec: Box::new(spec) });
    }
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
    if !ctx.current_ability.is_some_and(|ability| {
        matches!(
            (ability.event.as_str(), ability.active_zone.as_str()),
            ("resolve", "stack") | ("activate", "battlefield")
        )
    }) {
        return Err(err("graveyard exile choice requires a resolving spell or battlefield activation"));
    }
    let selection = ApnapSelection {
        players: RecipientRef::AnnouncedTarget { slot: 0 },
        zone: ApnapZone::Graveyard,
        predicate: ObjectPredicate {
            zones: vec![Zone::Graveyard],
            ..Default::default()
        },
        count: 1,
        count_expr: None,
        alternative_discard: None,
        minimum: None,
        hidden: false,
        action: ApnapAction::Exile,
    };
    selection.validate().map_err(|error| err(error.detail))?;
    Ok(Operation::ChooseCardsApnap { selection })
}


/// Verified fail-closed validator for `exile_public_graveyard_card_branch` (2 corpus occ).
pub(crate) fn lower_exile_public_graveyard_card_branch(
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
    if str_field(result, "recipe") == Some("creature_life_or_draw")
        && ctx.current_ability.is_some_and(|ability| {
            ability.event == "resolve" && ability.active_zone == "stack" && ability.effects.len() == 1
        })
        && ctx.current_mode.is_none() && ctx.instruction_child_depth == 0
    {
        use _np_rules_native::game::artifacts::instruction_path::EffectCondition;
        use _np_rules_native::game::artifacts::CardType;
        return Ok(Operation::Sequence { body: vec![
            Operation::Exile { target: 0 },
            Operation::Conditional {
                condition: EffectCondition::PriorZoneCardType {
                    slot: 0, origin: Zone::Graveyard, card_type: CardType::Creature,
                },
                then_body: vec![Operation::GainLife { amount: 3 }],
                else_body: vec![Operation::Draw { amount: 1 }],
            },
        ]});
    }
    if str_field(result, "recipe") == Some("optional_creature_life_or_source_boost")
        && ctx.current_mode.is_none()
        && ctx.instruction_child_depth == 1
        && ctx.current_ability.is_some_and(|ability| {
            ability.active_zone == "battlefield"
                && ability.event == "permanent.enter"
                && ability.effects == [serde_json::json!({
                    "op": "offer_optional_effect", "player": "$controller",
                    "effects": [Value::Object(map.clone())],
                })]
                && ability.target_schema.as_ref() == Some(&serde_json::json!({
                    "categories":["card"],"count":1,"owner_relation":"any","zones":["graveyard"]
                }))
                && ["card.exile.public_graveyard", "card.exile.public_graveyard_exclusive_outcome",
                    "continuous.resolution.fixed_characteristics_until_end_of_turn",
                    "life.change.effect", "effect.choice.optional_fixed",
                    "target.revalidate_resolution", "trigger.subscription.fixed_multi_event"]
                    .into_iter().all(|capability| ability.has_capability(capability))
        })
    {
        return Ok(Operation::ExileGraveyardGroupWithLife {
            outcome: _np_rules_native::game::artifacts::instruction::GraveyardExileLife::GainTwoIfCreatureOtherwiseBoostSource,
        });
    }
    fail_missing(
        "exile_public_graveyard_card_branch",
        "Operation::ExileGraveyardCardBranch { target: u8, creature_body: Vec<Operation>, noncreature_body: Vec<Operation> }",
    )
}


/// Verified fail-closed validator for `exile_graveyard_cards_and_cast_copies` (8 corpus occ).
pub(crate) fn lower_exile_graveyard_cards_and_cast_copies(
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
pub(crate) fn lower_exile_opponents_graveyards_for_turn_cast(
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
                entry_counters: Vec::new(),
                transformed: false,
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
    fn targeted_graveyard_exile_lowers_to_the_bound_players_public_choice() {
        let (r, p) = make_ctx(6, "activate", "battlefield", vec![], vec![], None);
        let base = LoweringContext::new(&r, &p, 6);
        let ctx = base.for_ability(&p.abilities[0]).unwrap().for_instruction(0);
        let mut node = json!({
            "op": "choose_target_player_graveyard_exile",
            "player": "$target.0",
            "selection": { "kind": "one_owned_graveyard_card", "schema_version": 1 },
        });
        let lower = |value: &Value, targets: &[TargetRequirement]| {
            lower_choose_target_player_graveyard_exile(
                &ctx,
                value.as_object().unwrap(),
                targets,
                &mut Vec::new(),
            )
        };
        let Operation::ChooseCardsApnap { selection } =
            lower(&node, &[TargetRequirement::Player]).unwrap()
        else {
            panic!("graveyard exile needs a resolution choice");
        };
        assert_eq!(selection.players, RecipientRef::AnnouncedTarget { slot: 0 });
        assert_eq!(selection.zone, ApnapZone::Graveyard);
        assert_eq!(selection.action, ApnapAction::Exile);
        assert_eq!(selection.count, 1);
        assert_eq!(selection.minimum, None);
        assert!(!selection.hidden);
        assert!(lower(&node, &[TargetRequirement::Creature]).is_err());
        node["selection"]["result"] = json!({"schema_version": 1});
        assert!(lower(&node, &[TargetRequirement::Player]).is_err());
    }

    #[test]
    fn targeted_graveyard_exile_lowers_the_committed_creature_life_result() {
        use _np_rules_native::game::artifacts::instruction::ChooseGraveyardReturnSpec;
        let (record, mut program) = make_ctx(6, "activate", "battlefield",
            vec!["choice.affected_player.graveyard_exile_creature_life"], vec![], None);
        program.abilities[0].provenance["template_id"] = json!("target-player-graveyard-exile-choice-result-v2");
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        let mut node = json!({
            "op": "choose_target_player_graveyard_exile", "player": "$target.0",
            "selection": { "kind": "one_owned_graveyard_card", "schema_version": 2,
                "result": {"schema_version": 1, "card_type": "creature", "life_gain": 2} },
        });
        let lower = |node: &Value| lower_choose_target_player_graveyard_exile(
            &ctx, node.as_object().unwrap(), &[TargetRequirement::Player], &mut Vec::new(),
        );
        assert_eq!(lower(&node).unwrap(), Operation::ChooseGraveyardCardToZone {
            spec: Box::new(ChooseGraveyardReturnSpec::exile_with_life(CardType::Creature, 2)),
        });
        node["selection"]["result"]["life_gain"] = json!(0);
        assert!(lower(&node).is_err());
        node["selection"]["result"]["life_gain"] = json!(2);
        node["selection"]["result"]["card_type"] = json!("artifact");
        assert!(lower(&node).is_err());
    }

    #[test]
    fn graveyard_exile_life_or_draw_lowers_only_the_resolving_spell_recipe() {
        let mut node = json!({
            "op":"exile_public_graveyard_card_branch","card":"$target.0",
            "result":{"recipe":"creature_life_or_draw","schema_version":1}
        });
        let (rec, prog) = make_ctx(6, "resolve", "stack", vec![], vec![node.clone()], None);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let lower = |node: &Value, targets: &[TargetRequirement]| {
            lower_exile_public_graveyard_card_branch(&ctx, node.as_object().unwrap(), targets, &mut Vec::new())
        };
        assert!(matches!(lower(&node, &[gy_pred()]).unwrap(), Operation::Sequence { body }
            if matches!(body.as_slice(), [Operation::Exile { target: 0 }, Operation::Conditional {
                then_body, else_body, ..
            }] if then_body == &[Operation::GainLife { amount: 3 }] && else_body == &[Operation::Draw { amount: 1 }])));
        assert!(lower(&node, &[TargetRequirement::Creature]).is_err());
        node["result"]["recipe"] = json!("optional_creature_life_or_source_boost");
        assert!(lower(&node, &[gy_pred()]).is_err());
    }

    #[test]
    fn graveyard_exile_fail_closed_validators_reject_cleanly() {
        let (r, p) = make_ctx(6, "triggered", "battlefield", vec![], vec![], None);
        let base = LoweringContext::new(&r, &p, 6);
        let ctx = base
            .for_ability(&p.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut d = Vec::new();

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
    fn linked_exile_return_companion_lowers_entry_counters() {
        use _np_rules_native::game::artifacts::instruction::{CounterKind, LinkedEntryCounter};
        let (r, p) = make_ctx(6, "resolve", "stack", vec![], vec![], None);
        let base = LoweringContext::new(&r, &p, 6);
        let ctx = base
            .for_ability(&p.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut d = Vec::new();
        let node = json!({
            "op": "linked_exile_return",
            "phase": "return",
            "binding_id": "blink:daydream",
            "spec": {
                "controller": "owner",
                "entry_counters": [["+1/+1", 1]],
                "keywords": [],
                "schema_version": 1,
                "tapped": false,
                "timing": "next_end_step",
            },
        });
        assert_eq!(
            lower_linked_exile_return_companion(&ctx, node.as_object().unwrap(), &[], &mut d)
                .unwrap(),
            Operation::ReturnLinkedExiled {
                lifetime: ExileLinkLifetime::LinkedSourceEffect,
                destination: LinkedReturnDestination::BattlefieldOwner,
                tapped: false,
                delayed_next_end_step: true,
                entry_counters: vec![LinkedEntryCounter {
                    kind: CounterKind::PlusOnePlusOne,
                    count: 1,
                }],
                transformed: false,
            }
        );
    }

    #[test]
    fn linked_exile_return_companion_lowers_transformed_v4_and_v16() {
        let (r, p) = make_ctx(6, "saga.chapter.3", "battlefield", vec![], vec![], None);
        let base = LoweringContext::new(&r, &p, 6);
        let ctx = base
            .for_ability(&p.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut d = Vec::new();
        for (controller, version, expected_dest) in [
            ("actor", 4, LinkedReturnDestination::BattlefieldController),
            ("owner", 16, LinkedReturnDestination::BattlefieldOwner),
        ] {
            let node = json!({
                "op": "linked_exile_return",
                "phase": "return",
                "binding_id": "blink:transformed-saga",
                "spec": {
                    "controller": controller,
                    "entry_counters": [],
                    "keywords": [],
                    "schema_version": version,
                    "tapped": false,
                    "timing": "immediate",
                    "transformed": true,
                },
            });
            assert_eq!(
                lower_linked_exile_return_companion(&ctx, node.as_object().unwrap(), &[], &mut d)
                    .unwrap(),
                Operation::ReturnLinkedExiled {
                    lifetime: ExileLinkLifetime::LinkedSourceEffect,
                    destination: expected_dest,
                    tapped: false,
                    delayed_next_end_step: false,
                    entry_counters: Vec::new(),
                    transformed: true,
                }
            );
        }
    }
}
