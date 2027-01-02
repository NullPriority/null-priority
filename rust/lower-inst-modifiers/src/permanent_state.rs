//! Phase out, tap/untap, prohibit-next-untap, regenerate, combat restrictions, and attachments.

use np_card_program::OperationValidateExt;
pub mod counter_reset;
pub mod phasing;
pub mod phasing_copy_clone_phase;
pub mod phasing_exile_phase;
pub mod regeneration;
pub mod suspect_misc_tail;
pub mod tap;
pub mod group_restrictions;
pub mod untap_copy_clone_phase;

pub mod detain;
pub mod goad;
pub mod suspect;
pub mod untap;

use serde_json::{Map, Value};
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{EventObjectRef, Operation};
use np_card_program::artifacts::recipient::RegenerationPolicy;
use np_card_program::artifacts::TokenDefinition;
use np_game_types::object::Zone;
use np_lower_combat_rules::combat_restrictions;
use np_lowering_input::context::{LoweringContext, LoweringResult, as_u16, err, exact_keys, str_field};
use np_lower_queries::predicates::lower_object_predicate_ext;
use np_lower_targets::targets::is_permanent_target_list;

use np_lower_inst_helpers::helpers::*;

pub fn lower_phase_out_permanent_with_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::ModifiersHooks,
) -> LoweringResult<Operation> {
    match crate::permanent_state::phasing::lower_phase_out_permanent(ctx, map, targets, derivatives, hooks)
    {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            crate::permanent_state::phasing_exile_phase::lower_phase_out_permanent_v6(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

pub fn lower_prohibit_next_untap_with_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::ModifiersHooks,
) -> LoweringResult<Operation> {
    match crate::permanent_state::untap_copy_clone_phase::lower_prohibit_next_untap(ctx, map, targets, derivatives, hooks) {
        Ok(op) => Ok(op),
        Err(existing_err) => match crate::permanent_state::tap::lower_prohibit_next_untap_player_scope(
            ctx,
            map,
            targets,
            derivatives,
            hooks,
        ) {
            Ok(op) => Ok(op),
            Err(player_scope_err) if map.contains_key("player") || map.contains_key("scope") => {
                Err(player_scope_err)
            }
            Err(_) => Err(existing_err),
        },
    }
}

pub fn parse_regeneration(map: &Map<String, Value>) -> LoweringResult<RegenerationPolicy> {
    match map.get("regeneration_prohibited") {
        None => Ok(RegenerationPolicy::Allowed),
        Some(v) if v.as_bool() == Some(true) => Ok(RegenerationPolicy::Prohibited),
        Some(_) => Err(err("regeneration_prohibited must be `true` when present")),
    }
}

pub fn lower_controlled_tap(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    groups: &[np_card_program::artifacts::action_targets::TargetGroup],
) -> LoweringResult<Operation> {
    let ab = require_ability(ctx)?;
    let optional = match map.get("controlled_source_untap_restraint_version").and_then(Value::as_u64) {
        Some(1) => false,
        Some(2) => true,
        _ => return Err(err("unknown controlled-source untap restraint version")),
    };
    let mut expected = serde_json::json!({
        "categories": ["permanent"], "zones": ["battlefield"], "types_any": ["creature"]
    });
    if optional {
        expected["up_to"] = Value::from(1);
    } else {
        expected["count"] = Value::from(1);
        expected["controller_relation"] = Value::from("opponent");
        if let Some(colors) = ab.target_schema.as_ref().and_then(|schema| schema.get("colors_any")) {
            if colors != &serde_json::json!(["G","R"]) && colors != &serde_json::json!(["R","G"]) {
                return Err(err("unsupported controlled-source creature color filter"));
            }
            expected["colors_any"] = colors.clone();
        }
    }
    let entry_trigger = ab.event == "permanent.enter.self" || (optional && ab.event == "permanent.enter");
    let saga_chapter = !optional && matches!(ab.event.as_str(), "saga.chapter.1" | "saga.chapter.2")
        && ab.has_capability("counter.producer.saga_lore") && ab.has_capability("trigger.placement.apnap");
    if ctx.schema_version < 6 || ab.active_zone != "battlefield"
        || !(entry_trigger || saga_chapter)
        || !exact_keys(map, &["op","card","controlled_source_untap_restraint_version"])
        || str_field(map, "op") != Some("tap") || str_field(map, "card") != Some("$target.0")
        || !has_all_caps(ctx, &["permanent.tap.effect", "target.revalidate_resolution",
            "untap.step.while_source_remains_controlled"])
        || (entry_trigger && !ab.has_capability("trigger.event.normalized_zone_change"))
        || ab.effects.len() != 1 || ab.effects[0].as_object() != Some(map)
        || ab.target_schema.as_ref() != Some(&expected)
        || !Operation::controlled_tap_targets_match(optional, targets, groups)
    {
        return Err(err("controlled-source restraint requires an admitted entry or chapter trigger and creature target"));
    }
    Ok(Operation::TapWhileSourceControlled { optional })
}

pub fn lower_tap(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::ModifiersHooks,
) -> LoweringResult<Operation> {
    if map.contains_key("if_tapped_add_colorless_mana_value") {
        let raw = serde_json::json!({"op":"tap","card":"$target.0","if_tapped_add_colorless_mana_value":1});
        let valid_target = matches!(targets, [TargetRequirement::Object { predicate }]
            if predicate.tapped == Some(false)
                && predicate.controller == np_card_program::artifacts::ControllerRelation::ContextController);
        if ctx.schema_version < 6 || !is_event_zone(ctx,"resolve","stack")
            || raw.as_object() != Some(map) || !valid_target
            || !np_lower_targets::targets::is_creature_target_list(targets)
            || !ctx.has_capability("state_query.permanent.public_state_predicate")
            || !ctx.has_capability("permanent.tap.effect") || !ctx.has_capability("target.revalidate_resolution")
            || !ctx.has_capability("mana.production.fixed_resolution")
        {
            return Err(err("tap-for-mana-value needs its exact untapped controlled creature"));
        }
        return Ok(Operation::TapTargetForManaValue);
    }
    if map.contains_key("controlled_source_untap_restraint_version") {
        return lower_controlled_tap(ctx, map, targets, &[]);
    }
    if ctx.schema_version >= 6
        && np_lower_attachments::attachments::source_source_attachment::is_source_attachment_card(map)
    {
        if map.contains_key("tap_enchanted_unattach_equipment") {
            let ability = ctx.current_ability.ok_or_else(|| err("missing Aura entry trigger"))?;
            if ability.template_id() != Some("tap-enchanted-permanent-unattach-equipment-v1")
                || !ability.has_capability("object.reference.source_attachment_information")
                || !ability.has_capability("permanent.tap.effect")
                || !ability.has_capability("trigger.effect.fixed_event")
                || map.get("card") != Some(&serde_json::json!({
                    "kind": "source_attachment", "relation": "enchanted_object",
                    "required_card_type": "permanent", "schema_version": 1
                }))
            {
                return Err(err("unattach rider requires the enchanted permanent entry trigger"));
            }
        }
        return np_lower_attachments::attachments::source_source_attachment::lower_source_attachment_card_gap_w8(
            ctx,
            map,
            targets,
            derivatives,
        );
    }
    match lower_tap_base(ctx, map, targets, derivatives, hooks) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            crate::permanent_state::tap::lower_tap_ext(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_tap_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::ModifiersHooks,
) -> LoweringResult<Operation> {
    let while_source_remains_tapped = if map.contains_key("while_source_remains_tapped") {
        if ctx.schema_version < 6 {
            return Err(err(
                "tap with `while_source_remains_tapped` requires schema version 6+",
            ));
        }
        require_exact_keys(map, &["op", "card", "while_source_remains_tapped"])?;
        if map.get("while_source_remains_tapped").and_then(Value::as_bool) != Some(true) {
            return Err(err(
                "tap `while_source_remains_tapped` must be `true` when present",
            ));
        }
        true
    } else {
        require_exact_keys(map, &["op", "card"])?;
        false
    };
    if ctx.schema_version >= 6 && targets.is_empty() {
        let source = match str_field(map, "card") {
            Some("$event.damaged_permanent") => Some(EventObjectRef::DamagedPermanent),
            Some("$event.block_counterpart") => Some(EventObjectRef::BlockCounterpart),
            Some("$event.damage_dealer_permanent") => Some(EventObjectRef::DamageDealer),
            Some("$event.entry_object") => Some(EventObjectRef::EntryObject),
            _ => None,
        };
        if let Some(source) = source {
            let op = Operation::TapEventObject { source };
            op.validate().map_err(|e| err(e.to_string()))?;
            return Ok(op);
        }
    }
    if ctx.schema_version >= 6 && !while_source_remains_tapped
        && let Some(card) = str_field(map, "card").filter(|card| card.starts_with("$target_group."))
    {
        require_resolving_source(ctx, true, true, &hooks.inst_helpers)?;
        if !has_all_caps(ctx, &["permanent.tap.effect", "target.revalidate_resolution"]) {
            return Err(err("target-group tap requires its exact battlefield target"));
        }
        let target = (hooks.resolve_target_group_slot_ref)(ctx, card, targets)?;
        if !is_permanent_target_list(std::slice::from_ref(&targets[usize::from(target)])) {
            return Err(err("target-group tap requires a battlefield permanent"));
        }
        return Ok(Operation::TapTarget { target });
    }
    if str_field(map, "card") != Some("$target.0") || targets.len() != 1 {
        return Err(err("tap requires `$target.0` and exactly one target"));
    }
    if ctx.schema_version >= 6 {
        require_resolving_source(ctx, true, true, &hooks.inst_helpers)?;
        if !is_permanent_target_list(targets) {
            return Err(err("tap requires a battlefield permanent target"));
        }
        if while_source_remains_tapped {
            return Ok(Operation::TapTargetWhileSourceRemainsTapped { target: 0 });
        }
        return Ok(Operation::TapTarget { target: 0 });
    }
    if ctx.schema_version < 4
        || !is_event_zone(ctx, "permanent.enter.self", "battlefield")
        || !has_all_caps(
            ctx,
            &["permanent.tap.effect", "target.revalidate_resolution"],
        )
    {
        return Err(err(
            "tap requires a V4+ self-entry trigger targeting one creature",
        ));
    }
    Ok(Operation::TapTarget { target: 0 })
}

pub fn lower_untap(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::ModifiersHooks,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("untap requires schema version 6+"));
    }
    if map.contains_key("extra_combat_after_untap") {
        return (hooks.lower_untap_extra_combat_after_untap)(ctx, map, targets);
    }
    if np_lower_attachments::attachments::source_source_attachment::is_source_attachment_card(map) {
        return np_lower_attachments::attachments::source_source_attachment::lower_source_attachment_card_gap_w8(
            ctx,
            map,
            targets,
            derivatives,
        );
    }
    require_exact_keys(map, &["op", "card"])?;
    let card = req_str(map, "card")?;
    if card == "$event.entry_object" && ctx.has_capability("trigger.event.tapped_entry_untap") {
        if !targets.is_empty() || ctx.has_instruction_children()
            || !is_event_zone(ctx, "permanent.enter", "battlefield")
            || !has_all_caps(ctx, &["permanent.untap.effect","resolution.event_object.fixed_entry_permanent_result"])
        {
            return Err(err("untap entrant requires its tapped arrival and no announced target"));
        }
        return Ok(Operation::UntapTappedEntrant);
    }
    // Untap source (e.g. Thermo-Alchemist trigger).
    if (card == "$source.zone_object" || card == "$source") && targets.is_empty() {
        let ab = require_ability(ctx)?;
        if ab.active_zone != "battlefield" || ab.event == "resolve" {
            return Err(err(
                "untap_source requires a battlefield non-resolve ability",
            ));
        }
        return Ok(Operation::UntapSource);
    }
    if card == "$target.0" && targets.len() == 1 {
        require_resolving_source(ctx, true, true, &hooks.inst_helpers)?;
        return Ok(Operation::UntapTarget { target: 0 });
    }
    // Use the same flat-slot binding as other fixed target-group consumers.
    if card.starts_with("$target_group.") {
        require_resolving_source(ctx, true, true, &hooks.inst_helpers)?;
        let target = (hooks.resolve_target_group_slot_ref)(ctx, card, targets)?;
        if !is_permanent_target_list(&targets[usize::from(target)..=usize::from(target)]) {
            return Err(err("untap requires a battlefield permanent target"));
        }
        return Ok(Operation::UntapTarget { target });
    }
    Err(err("untap lacks an admitted source or target binding"))
}

pub fn lower_regenerate(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::ModifiersHooks,
) -> LoweringResult<Operation> {
    if map.contains_key("scope") {
        let ab = require_ability(ctx)?;
        let expected = serde_json::json!({"op":"regenerate","player":"$controller",
            "schema_version":2,"scope":"controller_creatures"});
        let standalone = ctx.current_mode.is_none()
            && ab.target_schema.is_none() && ab.modes.is_empty() && ab.effects == [expected.clone()];
        let modal = if let (Some(mode), Some(schema)) = (ctx.current_mode, ab.target_schema.as_ref())
            && np_lowering_input::context::is_spell_source(ctx) && ab.effects.is_empty()
        {
            let modes = (hooks.lower_mode_schema)(ctx, schema)?;
            !modes.allow_repeat_modes && modes.branches.iter().any(|branch|
                branch.mode_id == u16::from(mode) && branch.targets.is_empty()
                    && branch.target_groups.is_empty() && branch.effects == [expected.clone()])
        } else {
            false
        };
        if ctx.schema_version != 6 || !targets.is_empty() || !(standalone || modal)
            || ctx.has_instruction_children() || ctx.current_instruction_index != Some(0)
            || expected.as_object() != Some(map)
            || !has_all_caps(ctx, &["permanent.regeneration.controlled_creature_set",
                "permanent.regeneration.self_activation"])
            || !(np_lowering_input::context::is_spell_source(ctx) || is_event_zone(ctx,"activate","battlefield")
                && ab.has_capability("activation.source_zone_change.fixed")
                && ab.cost_schema.as_ref().and_then(|cost| cost.get("sacrifice_source")) == Some(&Value::Bool(true)))
        {
            return Err(err("cohort regeneration requires its own untargeted spell or self-sacrifice activation"));
        }
        return Ok(Operation::RegenerateControlledCreatures);
    }
    if np_lower_attachments::attachments::source_source_attachment::is_source_attachment_card(map) {
        return np_lower_attachments::attachments::source_source_attachment::lower_source_attachment_card_gap_w8(
            ctx,
            map,
            targets,
            derivatives,
        );
    }
    require_exact_keys(map, &["op", "card"])?;
    let card = req_str(map, "card")?;
    // Self-regeneration (e.g. Thrun).
    if ctx.schema_version >= 6
        && card == "$source.zone_object"
        && targets.is_empty()
        && is_event_zone(ctx, "activate", "battlefield")
        && ctx.has_capability("permanent.regeneration.self_activation")
    {
        return Ok(Operation::RegenerateSource);
    }
    if ctx.schema_version >= 5
        && card == "$target.0"
        && targets == [TargetRequirement::Creature]
        && is_event_zone(ctx, "activate", "battlefield")
        && ctx.has_capability("permanent.regeneration.fixed_effect")
    {
        return Ok(Operation::Regenerate { target: 0 });
    }
    if ctx.schema_version >= 6
        && let Some(ab) = ctx.current_ability
        && let Ok(spec) = crate::permanent_state::regeneration::parse_regenerate_spec(
            map,
            ctx.schema_version,
            &ab.event,
            &ab.active_zone,
            targets,
            ctx.has_capability(crate::permanent_state::regeneration::CAP_REGEN_SELF),
            ctx.has_capability(crate::permanent_state::regeneration::CAP_REGEN_FIXED),
        )
    {
        return crate::permanent_state::regeneration::lower_admitted_regenerate(&spec, targets);
    }
    Err(err(
        "regenerate requires an exact activated source or target creature",
    ))
}

fn declaration_restriction_cap_ok(
    ctx: &LoweringContext<'_>,
    raw_restriction: &Value,
    restriction: &np_card_program::combat_spec::declaration::DeclarationRestriction,
) -> bool {
    use np_card_program::combat_spec::declaration::DeclarationRestriction;
    if raw_restriction.is_string() {
        ctx.has_capability("continuous.resolution.declaration_rules_until_end_of_turn")
    } else {
        let kind = raw_restriction.get("kind").and_then(Value::as_str);
        match (kind, restriction) {
            (
                Some("all_able_blockers"),
                DeclarationRestriction::MustBeBlockedByAllIfAble,
            ) => {
                ctx.has_capability("continuous.resolution.declaration_rules_until_end_of_turn")
                    && ctx.has_capability("combat.requirement.resolved_all_blockers")
            }
            (
                Some("attack_each_combat_this_turn"),
                DeclarationRestriction::AttackEachCombatIfAble,
            ) => {
                ctx.has_capability("continuous.resolution.declaration_rules_until_end_of_turn")
                    && ctx.has_capability("combat.requirement.resolved_attack_this_turn")
            }
            _ => ctx.has_capability("combat.declaration.temporary_blocker_predicate"),
        }
    }
}

pub fn lower_declaration_restriction(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 5 {
        return Err(err(
            "declaration restriction grant requires schema version 5+",
        ));
    }
    if let Some(op) = combat_restrictions::declaration_restrictions_global::try_lower_directed_attack(ctx, map, targets)? {
        return Ok(op);
    }
    if np_lower_attachments::attachments::source_source_attachment::is_source_attachment_card(map) {
        return np_lower_attachments::attachments::source_source_attachment::lower_source_attachment_card_gap_w8(
            ctx,
            map,
            targets,
            derivatives,
        );
    }
    if map.get("restriction").and_then(|r| r.get("kind")).and_then(Value::as_str)
        == Some("source_block_pair")
    {
        require_exact_keys(map, &["op", "card", "restriction"])?;
        if req_str(map, "card")? != "$target.0"
            || targets != [TargetRequirement::Creature]
            || !ctx.has_capability("combat.declaration.source_block_pair")
            || !ctx.has_capability("combat.declaration.typed_components")
        {
            return Err(err("directed blocking requires its combat capabilities and one target creature"));
        }
        return Ok(Operation::GrantDeclarationRestriction {
            target: 0,
            restriction: combat_restrictions::lower_declaration_restriction(
                &map["restriction"], ctx.schema_version,
            )?,
        });
    }
    if exact_keys(map, &["op", "restriction", "set"]) {
        if ctx.schema_version < 6 {
            return Err(err(
                "set declaration restriction grant requires schema version 6+",
            ));
        }
        let restriction = combat_restrictions::lower_declaration_restriction(
            &map["restriction"],
            ctx.schema_version,
        )?;
        let predicate = lower_object_predicate_ext(
            &map["set"],
            None,
            None,
            None,
            ctx.schema_version,
            true,
            true,
            true,
        )?;
        if predicate.zones != [Zone::Battlefield] {
            return Err(err(
                "set declaration restriction requires battlefield-only `set` predicate",
            ));
        }
        let op = Operation::GrantSetDeclarationRestriction {
            predicate,
            restriction,
        };
        op.validate().map_err(|e| err(e.to_string()))?;
        return Ok(op);
    }
    if exact_keys(map, &["op", "cards", "restriction"]) {
        if ctx.schema_version < 6 {
            return Err(err(
                "plural declaration restriction grant requires schema version 6+",
            ));
        }
        if str_field(map, "cards") != Some("$targets") {
            return Err(err(
                "declaration restriction grant requires `cards: \"$targets\"`",
            ));
        }
        if targets.is_empty() || targets.len() > usize::from(u8::MAX) {
            return Err(err(format!(
                "declaration restriction target count {} is outside 1..={}",
                targets.len(),
                u8::MAX
            )));
        }
        if !targets.iter().all(TargetRequirement::is_battlefield_object) {
            return Err(err(
                "declaration restriction `cards: \"$targets\"` requires battlefield permanent targets only",
            ));
        }
        let restriction = combat_restrictions::lower_declaration_restriction(
            &map["restriction"],
            ctx.schema_version,
        )?;
        if !declaration_restriction_cap_ok(ctx, &map["restriction"], &restriction) {
            return Err(err(
                "declaration restriction grant lacks its required capability",
            ));
        }
        if targets.len() == 1 {
            return Ok(Operation::GrantDeclarationRestriction {
                target: 0,
                restriction,
            });
        }
        let body = (0..targets.len() as u8)
            .map(|slot| Operation::GrantDeclarationRestriction {
                target: slot,
                restriction: restriction.clone(),
            })
            .collect();
        return Ok(Operation::Sequence { body });
    }
    require_exact_keys(map, &["op", "card", "restriction"])?;
    let card = req_str(map, "card")?;
    let restriction = combat_restrictions::lower_declaration_restriction(
        &map["restriction"],
        ctx.schema_version,
    )?;
    if matches!(card, "$source.zone_object" | "$source")
        && targets.is_empty()
        && ctx.schema_version >= 6
    {
        return Ok(Operation::GrantSelfDeclarationRestriction { restriction });
    }
    if card == "$target.0" && is_permanent_target_list(targets) {
        if !declaration_restriction_cap_ok(ctx, &map["restriction"], &restriction) {
            return Err(err(
                "declaration restriction grant lacks its required capability",
            ));
        }
        return Ok(Operation::GrantDeclarationRestriction {
            target: 0,
            restriction,
        });
    }
    Err(err(
        "declaration restriction requires `$target.0` battlefield permanent or V6 `$source`/`$source.zone_object`",
    ))
}

pub fn lower_controlled_attachment_set(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6
        || targets.len() != 1
        || !ctx.has_capability("attachment.action.controlled_set_to_target")
    {
        return Err(err(
            "controlled_attachment_set lacks V6, target, or capability",
        ));
    }
    require_exact_keys(map, &["op", "schema_version", "target"])?;
    if as_u16(&map["schema_version"]) != Some(1) || str_field(map, "target") != Some("$target.0") {
        return Err(err(
            "controlled_attachment_set requires version 1 and `$target.0`",
        ));
    }
    Ok(Operation::ControlledAttachmentSet { target: 0 })
}

pub fn lower_attach_source(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("targeted_equipment_version") {
        require_exact_keys(map, &["op", "source", "target", "attachment_kind", "targeted_equipment_version"])?;
        let ability = ctx.current_ability.ok_or_else(|| err("missing attachment ability"))?;
        let to_source = match str_field(map, "target") {
            Some("$source.zone_object") => true,
            Some("$target_group.target_1") => false,
            _ => return Err(err("invalid targeted equipment recipient")),
        };
        let controlled = match (ability.event.as_str(), ability.active_zone.as_str()) {
            ("activate", "battlefield") => true,
            ("resolve", "stack") if !to_source => false,
            _ => return Err(err("targeted equipment requires a battlefield activation or spell")),
        };
        let aura_or_equipment = map.get("targeted_equipment_version").and_then(Value::as_u64) == Some(2)
            && str_field(map, "attachment_kind") == Some("aura_or_equipment")
            && controlled && !to_source
            && ctx.has_capability("attachment.action.controlled_aura_or_equipment")
            && ctx.has_capability("attachment.aura.simple_object")
            && ctx.has_capability("attachment.aura.typed_restriction");
        let equipment_only = map.get("targeted_equipment_version").and_then(Value::as_u64) == Some(1)
            && str_field(map, "attachment_kind") == Some("equipment")
            && ctx.has_capability("attachment.action.targeted_equipment");
        if ctx.schema_version < 6
            || !(aura_or_equipment || equipment_only)
            || str_field(map, "op") != Some("attach")
            || str_field(map, "source") != Some("$target_group.target_0")
            || !ctx.has_capability("attachment.action.fixed_source")
            || !ctx.has_capability("target.revalidate_resolution")
            || ability.effects.len() != 1
            || ability.effects[0].as_object() != Some(map)
        {
            return Err(err("expected one v6 targeted equipment instruction"));
        }
        // Scalar lowering erases group labels and cardinality. Verify them before
        // assigning slots so an optional, reordered or repeated group cannot alias.
        let mut groups = vec![serde_json::json!({
            "id": "target_0", "count": 1, "categories": ["permanent"],
            "zones": ["battlefield"], "subtypes_any": ["equipment"]
        })];
        if aura_or_equipment {
            groups[0]["subtypes_any"] = serde_json::json!(["aura", "equipment"]);
        }
        if !to_source {
            groups.push(serde_json::json!({
                "id": "target_1", "count": 1, "categories": ["permanent"],
                "zones": ["battlefield"], "types_any": ["creature"]
            }));
        }
        if controlled {
            for group in &mut groups {
                group["controller_relation"] = Value::from("you");
            }
        }
        let targets_match = if aura_or_equipment {
            Operation::controlled_aura_or_equipment_targets_match(targets)
        } else {
            Operation::equipment_targets_match(targets, controlled, to_source)
        };
        if ability.target_schema.as_ref() != Some(&serde_json::json!({"groups": groups}))
            || !targets_match
        {
            return Err(err("invalid targeted equipment groups or target domains"));
        }
        return Ok(if aura_or_equipment {
            Operation::AttachTargetAuraOrEquipment
        } else {
            Operation::AttachTargetEquipment { to_source }
        });
    }
    if map.contains_key("entry_attachment_version") {
        if ctx.schema_version < 6 {
            return Err(err("entry_attachment_version requires schema V6"));
        }
        use np_lower_attachments::attachments::source_source_attachment::{parse_entry_attachment_instruction, EntryAttachmentSpec};
        let op = match parse_entry_attachment_instruction(map)? {
            EntryAttachmentSpec::SourceEquipmentToEntry
            | EntryAttachmentSpec::SourceAuraToEntry => {
                if !targets.is_empty() {
                    return Err(err(
                        "entry attachment to event object requires no targets",
                    ));
                }
                Operation::AttachSourceToEntry
            }
            EntryAttachmentSpec::EntryEquipmentToTarget { target } => {
                if usize::from(target) >= targets.len() {
                    return Err(err(
                        "entry attachment target index is out of bounds",
                    ));
                }
                Operation::AttachEntryToTarget { target }
            }
        };
        op.validate().map_err(|e| err(e.to_string()))?;
        return Ok(op);
    }
    if exact_keys(map, &["op", "creature", "equipment", "reason"]) {
        if str_field(map, "equipment") != Some("$source.zone_object")
            || str_field(map, "creature") != Some("$target.0")
            || str_field(map, "reason") != Some("Equip")
            || targets.len() != 1
            || !ctx.has_capability("attachment.action.fixed_source")
        {
            return Err(err(
                "attach Equip shape requires `equipment: \"$source.zone_object\"`, `creature: \"$target.0\"`, `reason: \"Equip\"`, one target, and `attachment.action.fixed_source`",
            ));
        }
        let op = Operation::AttachSource { target: 0 };
        op.validate().map_err(|e| err(e.to_string()))?;
        return Ok(op);
    }
    require_exact_keys(map, &["op", "source", "target", "attachment_kind"])?;
    if str_field(map, "attachment_kind") == Some("aura") {
        let ability = ctx.current_ability.ok_or_else(|| err("Aura relocation needs its activation"))?;
        let type_line = ctx.face.map_or(ctx.record.type_line.as_str(), |face| face.type_line.as_str());
        let (_, types, subtypes) = np_lowering_input::input::parse_type_line(type_line);
        let aura = types.iter().any(|value| value == "enchantment")
            && subtypes.iter().any(|value| value == "aura");
        if ctx.schema_version < 6 || !aura
            || ability.event != "activate" || ability.active_zone != "battlefield"
            || !np_lower_targets::targets::is_creature_target_list(targets)
            || !matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map))
            || str_field(map, "op") != Some("attach")
            || str_field(map, "source") != Some("$source.zone_object")
            || str_field(map, "target") != Some("$target.0")
            || !ctx.has_capability("attachment.action.fixed_source")
            || !ctx.has_capability("target.revalidate_resolution")
        {
            return Err(err("Aura relocation requires its own battlefield activation and one creature target"));
        }
        return Ok(Operation::AttachSourceAura);
    }
    let has_attach_cap = ctx.has_capability("attachment.action.fixed_source")
        || (ctx.schema_version >= 6
            && ctx.has_capability("attachment.reconfigure.fixed_mana")
            && ctx
                .current_ability
                .is_some_and(|ab| ab.event == "activate" && ab.active_zone == "battlefield"));
    if targets.len() != 1
        || str_field(map, "source") != Some("$source.zone_object")
        || str_field(map, "target") != Some("$target.0")
        || str_field(map, "attachment_kind") != Some("equipment")
        || !has_attach_cap
    {
        return Err(err(
            "attach requires fixed `$source.zone_object` equipment and `$target.0`",
        ));
    }
    Ok(Operation::AttachSource { target: 0 })
}

pub fn lower_unattach(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 || !targets.is_empty() {
        return Err(err("unattach requires V6 and no targets"));
    }
    let ab = require_ability(ctx)?;
    if ab.active_zone != "battlefield" || ab.event == "resolve" {
        return Err(err("unattach requires a battlefield non-resolve ability"));
    }
    require_exact_keys(map, &["op", "source"])?;
    if str_field(map, "source") != Some("$source.zone_object") {
        return Err(err("unattach requires `$source.zone_object`"));
    }
    Ok(Operation::UnattachSource)
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};
    use np_card_program::artifacts::instruction::SourceAttachmentRelation;
    use serde_json::json;

    fn parse_obj(value: Value) -> Map<String, Value> {
        value.as_object().expect("json object").clone()
    }

    fn make_ability(event: &str, active_zone: &str) -> AbilityIR {
        serde_json::from_value(json!({
            "ability_id": "ab1",
            "key": "test:ab1",
            "event": event,
            "active_zone": active_zone,
            "coverage": [],
            "capability_dependencies": [],
            "effects": []
        }))
        .expect("minimal AbilityIR")
    }

    fn make_record_and_program() -> (CardRecord, CardProgram) {
        let record: CardRecord = serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "name": "Synthetic Permanent State Card",
            "faces": []
        }))
        .expect("minimal CardRecord");
        let program: CardProgram = serde_json::from_value(json!({
            "faces": [{
                "face_id": "front",
                "name": "Synthetic Permanent State Card",
                "type_line": "Enchantment — Aura"
            }],
            "abilities": []
        }))
        .expect("minimal CardProgram");
        (record, program)
    }

    #[test]
    fn controlled_tap_preserves_optional_and_opponent_target_domains() {
        use np_lower_targets::targets::lower_target_groups;
        let (record, program) = make_record_and_program();
        // The target and tap nodes are from Icefall Regent, Tidebinder Mage,
        // Ty Lee, Chi Blocker, and Merchant Raiders respectively.
        for (optional, colored, event) in [
            (false, false, "permanent.enter.self"), (false, true, "permanent.enter.self"),
            (true, false, "permanent.enter.self"), (true, false, "permanent.enter"),
        ] {
            let mut ab = make_ability(event, "battlefield");
            ab.capability_dependencies = vec![
                "permanent.tap.effect".into(), "target.revalidate_resolution".into(),
                "untap.step.while_source_remains_controlled".into(),
                "trigger.event.normalized_zone_change".into(),
            ];
            let mut schema = json!({
                "categories":["permanent"],"types_any":["creature"],"zones":["battlefield"]
            });
            if optional {
                schema["up_to"] = json!(1);
            } else {
                schema["controller_relation"] = json!("opponent");
                schema["count"] = json!(1);
                if colored { schema["colors_any"] = json!(["G","R"]); }
            }
            ab.target_schema = Some(schema.clone());
            ab.effects = vec![json!({
                "op":"tap", "card":"$target.0",
                "controlled_source_untap_restraint_version":if optional {2} else {1}
            })];
            let ctx = LoweringContext::new(&record, &program, 6);
            let (targets, groups) = if optional {
                (vec![], lower_target_groups(&ctx, &schema).unwrap())
            } else {
                (vec![TargetRequirement::Object { predicate: np_card_program::artifacts::ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![np_card_program::artifacts::CardType::Creature],
                controller: np_card_program::artifacts::ControllerRelation::Opponent,
                colors_any: if colored { vec![np_card_program::artifacts::ManaColor::Green, np_card_program::artifacts::ManaColor::Red] } else { vec![] },
                ..Default::default()
            }}], vec![])
            };
            let run = |ability: &AbilityIR, version| {
                let mut ctx = LoweringContext::new(&record, &program, version);
                ctx.current_ability = Some(ability);
                lower_controlled_tap(&ctx, ability.effects[0].as_object().unwrap(), &targets, &groups)
            };
            assert_eq!(run(&ab, 6).unwrap(), Operation::TapWhileSourceControlled { optional });
            assert!(run(&ab, 5).is_err());
            ab.effects[0]["extra"] = json!(true);
            assert!(run(&ab, 6).is_err());
            ab.effects[0].as_object_mut().unwrap().remove("extra");
            ab.target_schema.as_mut().unwrap()["controller_relation"] = json!("you");
            assert!(run(&ab, 6).is_err());
            ab.target_schema = Some(schema);
            ab.capability_dependencies.clear();
            assert!(run(&ab, 6).is_err());
        }
    }

    #[test]
    fn lower_tap_routes_v6_source_attachment_and_gates_unattach_and_v5() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("permanent.enter.self", "battlefield");
        let mut ctx_v6 = LoweringContext::new(&record, &program, 6);
        ctx_v6.current_ability = Some(&ab);

        // Enchanted object (e.g. Waterknot / Hold for Questioning).
        let enchanted = parse_obj(json!({
            "op": "tap",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1
            }
        }));
        let mut derivs = Vec::new();
        assert_eq!(
            lower_tap(&ctx_v6, &enchanted, &[], &mut derivs, &crate::test_hooks()).unwrap(),
            Operation::TapSourceAttachment {
                relation: SourceAttachmentRelation::EnchantedObject,
                unattach_equipment: false,
            }
        );

        // Equipped object (e.g. Sword of the Paruns).
        let equipped = parse_obj(json!({
            "op": "tap",
            "card": {
                "kind": "source_attachment",
                "relation": "equipped_object",
                "required_card_type": "creature",
                "schema_version": 2
            }
        }));
        assert_eq!(
            lower_tap(&ctx_v6, &equipped, &[], &mut derivs, &crate::test_hooks()).unwrap(),
            Operation::TapSourceAttachment {
                relation: SourceAttachmentRelation::EquippedObject,
                unattach_equipment: false,
            }
        );

        // Unattachment requires the complete entry trigger and the exact relation.
        let unattach_rider = parse_obj(json!({
            "op": "tap",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "permanent",
                "schema_version": 1
            },
            "tap_enchanted_unattach_equipment": 1
        }));
        assert!(lower_tap(&ctx_v6, &unattach_rider, &[], &mut derivs, &crate::test_hooks()).is_err());

        let mut rider = ab.clone();
        rider.provenance = json!({"template_id": "tap-enchanted-permanent-unattach-equipment-v1"});
        rider.capability_dependencies = [
            "object.reference.source_attachment_information",
            "permanent.tap.effect",
            "trigger.effect.fixed_event",
        ].into_iter().map(String::from).collect();
        let mut rider_ctx = LoweringContext::new(&record, &program, 6);
        rider_ctx.current_ability = Some(&rider);
        assert_eq!(
            lower_tap(&rider_ctx, &unattach_rider, &[], &mut derivs, &crate::test_hooks()).unwrap(),
            Operation::TapSourceAttachment {
                relation: SourceAttachmentRelation::EnchantedObject,
                unattach_equipment: true,
            }
        );
        let mut wrong = unattach_rider.clone();
        wrong.insert("card".into(), equipped["card"].clone());
        assert!(lower_tap(&rider_ctx, &wrong, &[], &mut derivs, &crate::test_hooks()).is_err());

        // Non-empty targets stay rejected.
        assert!(lower_tap(&ctx_v6, &enchanted, &[TargetRequirement::Creature], &mut derivs, &crate::test_hooks()).is_err());

        // Pre-v6 schema stays rejected.
        let mut ctx_v5 = LoweringContext::new(&record, &program, 5);
        ctx_v5.current_ability = Some(&ab);
        assert!(lower_tap(&ctx_v5, &enchanted, &[], &mut derivs, &crate::test_hooks()).is_err());
    }

    #[test]
    fn targeted_equipment_preserves_fixed_groups_and_fails_closed() {
        let (record, program) = make_record_and_program();
        for (controlled, to_source) in [(true, false), (true, true), (false, false)] {
            let map = parse_obj(json!({
                "op":"attach", "attachment_kind":"equipment", "targeted_equipment_version":1,
                "source":"$target_group.target_0",
                "target": if to_source { "$source.zone_object" } else { "$target_group.target_1" }
            }));
            let mut schema = json!({"groups":[
                {"categories":["permanent"],"count":1,"id":"target_0","zones":["battlefield"],"subtypes_any":["equipment"]},
                {"categories":["permanent"],"count":1,"id":"target_1","zones":["battlefield"],"types_any":["creature"]}
            ]});
            if to_source {
                schema["groups"].as_array_mut().unwrap().pop();
            }
            if controlled {
                for group in schema["groups"].as_array_mut().unwrap() {
                    group["controller_relation"] = json!("you");
                }
            }
            let mut ability = if controlled {
                make_ability("activate", "battlefield")
            } else {
                make_ability("resolve", "stack")
            };
            ability.capability_dependencies = vec![
                "attachment.action.fixed_source".into(), "attachment.action.targeted_equipment".into(),
                "target.revalidate_resolution".into()
            ];
            ability.target_schema = Some(schema.clone());
            ability.effects = vec![Value::Object(map.clone())];
            let ctx = LoweringContext::new(&record, &program, 6);
            let targets: Vec<TargetRequirement> = np_lower_targets::targets::lower_target_groups(&ctx, &schema).unwrap().into_iter().map(|g| g.requirement).collect();
            let run = |ab: &AbilityIR, version, slots: &[TargetRequirement]| {
                let mut ctx = LoweringContext::new(&record, &program, version);
                ctx.current_ability = Some(ab);
                lower_attach_source(&ctx, ab.effects[0].as_object().unwrap(), slots, &mut Vec::new())
            };
            assert_eq!(run(&ability, 6, &targets).unwrap(), Operation::AttachTargetEquipment { to_source });
            assert!(run(&ability, 5, &targets).is_err());
            assert!(run(&ability, 6, &[]).is_err());
            ability.target_schema.as_mut().unwrap()["groups"][0]["count"] = json!(2);
            assert!(run(&ability, 6, &targets).is_err());
            ability.target_schema = Some(schema);
            ability.effects[0]["extra"] = json!(true);
            assert!(run(&ability, 6, &targets).is_err());
            ability.effects = vec![Value::Object(map)];
            ability.capability_dependencies.clear();
            assert!(run(&ability, 6, &targets).is_err());
        }
    }

    #[test]
    fn controlled_aura_or_equipment_requires_ordered_two_target_binding() {
        let (record, program) = make_record_and_program();
        let mut ability = make_ability("activate", "battlefield");
        let schema = json!({"groups":[
            {"categories":["permanent"], "controller_relation":"you", "count":1,
                "id":"target_0", "subtypes_any":["aura","equipment"], "zones":["battlefield"]},
            {"categories":["permanent"], "controller_relation":"you", "count":1,
                "id":"target_1", "types_any":["creature"], "zones":["battlefield"]}
        ]});
        ability.target_schema = Some(schema.clone());
        ability.effects = vec![json!({
            "attachment_kind":"aura_or_equipment","op":"attach",
            "source":"$target_group.target_0","target":"$target_group.target_1",
            "targeted_equipment_version":2,
        })];
        ability.capability_dependencies = [
            "attachment.action.controlled_aura_or_equipment", "attachment.action.fixed_source",
            "attachment.aura.simple_object", "attachment.aura.typed_restriction", "target.revalidate_resolution",
        ].into_iter().map(str::to_owned).collect();
        let ctx = LoweringContext::new(&record, &program, 6);
        let targets: Vec<TargetRequirement> = np_lower_targets::targets::lower_target_groups(&ctx, &schema).unwrap().into_iter().map(|g| g.requirement).collect();
        let lower = |ability: &AbilityIR, slots: &[TargetRequirement]| {
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(ability);
            lower_attach_source(&ctx, ability.effects[0].as_object().unwrap(), slots, &mut vec![])
        };
        let result = lower(&ability, &targets).unwrap();
        result.validate().unwrap();
        assert_eq!(result, Operation::AttachTargetAuraOrEquipment);
        assert_eq!(result.target_slots(), vec![0, 1]);
        assert!(lower(&ability, &[targets[1].clone(), targets[0].clone()]).is_err());
        let mut bad = ability.clone();
        bad.target_schema.as_mut().unwrap()["groups"][0]["count"] = json!(2);
        assert!(lower(&bad, &targets).is_err());
        let mut bad = ability.clone();
        bad.effects[0]["target"] = json!("$source.zone_object");
        assert!(lower(&bad, &targets).is_err());
        let mut bad = ability;
        bad.capability_dependencies.retain(|capability| capability != "attachment.aura.typed_restriction");
        assert!(lower(&bad, &targets).is_err());
    }

    #[test]
    fn lower_attach_source_routes_entry_attachment_versions_and_bounds() {
        let (record, program) = make_record_and_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let mut derivs = Vec::new();

        let v1 = parse_obj(json!({
            "op": "attach",
            "entry_attachment_version": 1,
            "attachment_kind": "equipment",
            "source": "$source.zone_object",
            "target": "$event.entry_object"
        }));
        let v2 = parse_obj(json!({
            "op": "attach",
            "entry_attachment_version": 2,
            "attachment_kind": "equipment",
            "source": "$event.entry_object",
            "target": "$target.0"
        }));
        let v3 = parse_obj(json!({
            "op": "attach",
            "entry_attachment_version": 3,
            "attachment_kind": "aura",
            "source": "$source.zone_object",
            "target": "$event.entry_object"
        }));

        assert_eq!(
            lower_attach_source(&ctx_v6, &v1, &[], &mut derivs).unwrap(),
            Operation::AttachSourceToEntry
        );
        assert_eq!(
            lower_attach_source(&ctx_v6, &v3, &[], &mut derivs).unwrap(),
            Operation::AttachSourceToEntry
        );
        assert_eq!(
            lower_attach_source(&ctx_v6, &v2, &[TargetRequirement::Creature], &mut derivs).unwrap(),
            Operation::AttachEntryToTarget { target: 0 }
        );

        // Target bounds and schema V6 gate.
        assert!(lower_attach_source(&ctx_v6, &v1, &[TargetRequirement::Creature], &mut derivs).is_err());
        assert!(lower_attach_source(&ctx_v6, &v3, &[TargetRequirement::Creature], &mut derivs).is_err());
        assert!(lower_attach_source(&ctx_v6, &v2, &[], &mut derivs).is_err());
        assert!(lower_attach_source(&ctx_v5, &v1, &[], &mut derivs).is_err());
        assert!(lower_attach_source(&ctx_v5, &v2, &[TargetRequirement::Creature], &mut derivs).is_err());
    }

    #[test]
    fn tap_for_mana_value_preserves_the_untapped_controlled_creature_requirement() {
        use np_card_program::artifacts::{CardType, ControllerRelation, ObjectPredicate};
        let (record, program) = make_record_and_program();
        let mut ability = make_ability("resolve","stack");
        ability.capability_dependencies=["permanent.tap.effect","state_query.permanent.public_state_predicate",
            "target.revalidate_resolution","mana.production.fixed_resolution"].map(str::to_owned).to_vec();
        let mut ctx=LoweringContext::new(&record,&program,6);
        ctx.current_ability=Some(&ability);
        let mut predicate=ObjectPredicate {zones:vec![Zone::Battlefield],
            types_any:vec![CardType::Creature],controller:ControllerRelation::ContextController,
            tapped:Some(false),..ObjectPredicate::default()};
        let node=parse_obj(json!({"op":"tap","card":"$target.0","if_tapped_add_colorless_mana_value":1}));
        assert_eq!(lower_tap(&ctx,&node,&[TargetRequirement::Object {predicate:predicate.clone()}],&mut vec![], &crate::test_hooks())
            .unwrap(),Operation::TapTargetForManaValue);
        predicate.tapped=None;
        assert!(lower_tap(&ctx,&node,&[TargetRequirement::Object {predicate}],&mut vec![], &crate::test_hooks()).is_err());
    }

    #[test]
    fn aura_relocation_requires_the_fixed_source_and_exact_creature_role() {
        let (mut record, mut program) = make_record_and_program();
        record.type_line = "Enchantment — Aura".into();
        for face in &mut program.faces {
            face.type_line = record.type_line.clone();
        }
        let mut ability = make_ability("activate", "battlefield");
        ability.capability_dependencies = ["attachment.action.fixed_source","target.revalidate_resolution"].map(str::to_owned).to_vec();
        ability.effects = vec![json!({"op":"attach","attachment_kind":"aura",
            "source":"$source.zone_object","target":"$target.0"})];
        let lower = |ability: &AbilityIR, targets: &[TargetRequirement]| {
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(ability);
            lower_attach_source(&ctx, ability.effects[0].as_object().unwrap(), targets, &mut Vec::new())
        };
        assert_eq!(lower(&ability, &[TargetRequirement::Creature]).unwrap(), Operation::AttachSourceAura);
        assert!(lower(&ability, &[TargetRequirement::Player]).is_err());
        ability.effects[0]["target"] = json!("$target.1");
        assert!(lower(&ability, &[TargetRequirement::Creature]).is_err());
    }

    #[test]
    fn lower_attach_source_routes_equip_activation_and_fails_closed() {
        let (record, program) = make_record_and_program();
        let ab_with_cap: AbilityIR = serde_json::from_value(json!({
            "ability_id": "ab1",
            "key": "test:ab1",
            "event": "activate",
            "active_zone": "battlefield",
            "coverage": [],
            "capability_dependencies": ["attachment.action.fixed_source"],
            "effects": []
        }))
        .expect("AbilityIR with attachment.action.fixed_source");
        let ab_no_cap = make_ability("activate", "battlefield");
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab_with_cap);
        let mut ctx_no_cap = LoweringContext::new(&record, &program, 6);
        ctx_no_cap.current_ability = Some(&ab_no_cap);
        let mut derivs = Vec::new();
        let one_target = [TargetRequirement::Creature];

        let equip = parse_obj(json!({
            "op": "attach",
            "creature": "$target.0",
            "equipment": "$source.zone_object",
            "reason": "Equip"
        }));
        assert_eq!(
            lower_attach_source(&ctx, &equip, &one_target, &mut derivs).unwrap(),
            Operation::AttachSource { target: 0 }
        );

        // Reject missing capability and wrong target counts.
        assert!(lower_attach_source(&ctx_no_cap, &equip, &one_target, &mut derivs).is_err());
        assert!(lower_attach_source(&ctx, &equip, &[], &mut derivs).is_err());
        assert!(
            lower_attach_source(
                &ctx,
                &equip,
                &[TargetRequirement::Creature, TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );

        // Reject non-self equipment, wrong creature binding, and unknown keys.
        for bad in [
            json!({
                "op": "attach",
                "creature": "$target.0",
                "equipment": "$target.0",
                "reason": "Equip"
            }),
            json!({
                "op": "attach",
                "creature": "$target.0",
                "equipment": "$event.entry_object",
                "reason": "Equip"
            }),
            json!({
                "op": "attach",
                "creature": "$source.zone_object",
                "equipment": "$source.zone_object",
                "reason": "Equip"
            }),
            json!({
                "op": "attach",
                "creature": "$target.0",
                "equipment": "$source.zone_object",
                "reason": "Equip",
                "extra": true
            }),
            // Keep Aura and Reconfigure (M2b292f0726d822) deferred and fail-closed.
            json!({
                "op": "attach",
                "creature": "$target.0",
                "equipment": "$source.zone_object",
                "reason": "Reconfigure"
            }),
            json!({
                "op": "attach",
                "creature": "$target.0",
                "equipment": "$source.zone_object",
                "reason": "Aura"
            }),
            json!({
                "op": "attach",
                "source": "$source.zone_object",
                "target": "$target.0",
                "attachment_kind": "aura"
            }),
            json!({
                "op": "attach",
                "source": "$source.zone_object",
                "target": "$target.0",
                "attachment_kind": "reconfigure"
            }),
        ] {
            let map = parse_obj(bad);
            assert!(
                lower_attach_source(&ctx, &map, &one_target, &mut derivs).is_err(),
                "expected fail-closed rejection for {map:?}"
            );
        }
    }

    #[test]
    fn lower_attach_source_routes_reconfigure_attach_and_fails_closed() {
        let (record, program) = make_record_and_program();
        let make_reconf_ab = |event: &str, active_zone: &str| -> AbilityIR {
            serde_json::from_value(json!({
                "ability_id": "ability:ab3-reconfigure-attach",
                "key": "test:ab3-reconfigure-attach",
                "event": event,
                "active_zone": active_zone,
                "coverage": [],
                "capability_dependencies": ["attachment.reconfigure.fixed_mana"],
                "effects": []
            }))
            .expect("AbilityIR with attachment.reconfigure.fixed_mana")
        };
        let ab_ok = make_reconf_ab("activate", "battlefield");
        let ab_resolve = make_reconf_ab("resolve", "battlefield");
        let ab_hand = make_reconf_ab("activate", "hand");
        let ab_no_cap = make_ability("activate", "battlefield");
        let mut derivs = Vec::new();
        let one_target = [TargetRequirement::Creature];
        let attach = parse_obj(json!({
            "op": "attach",
            "source": "$source.zone_object",
            "target": "$target.0",
            "attachment_kind": "equipment"
        }));

        let mut ctx_v6 = LoweringContext::new(&record, &program, 6);
        ctx_v6.current_ability = Some(&ab_ok);
        assert_eq!(
            lower_attach_source(&ctx_v6, &attach, &one_target, &mut derivs).unwrap(),
            Operation::AttachSource { target: 0 }
        );

        let mut ctx_v5 = LoweringContext::new(&record, &program, 5);
        ctx_v5.current_ability = Some(&ab_ok);
        assert!(lower_attach_source(&ctx_v5, &attach, &one_target, &mut derivs).is_err());

        let mut ctx_resolve = LoweringContext::new(&record, &program, 6);
        ctx_resolve.current_ability = Some(&ab_resolve);
        assert!(lower_attach_source(&ctx_resolve, &attach, &one_target, &mut derivs).is_err());

        let mut ctx_hand = LoweringContext::new(&record, &program, 6);
        ctx_hand.current_ability = Some(&ab_hand);
        assert!(lower_attach_source(&ctx_hand, &attach, &one_target, &mut derivs).is_err());

        let mut ctx_no_cap = LoweringContext::new(&record, &program, 6);
        ctx_no_cap.current_ability = Some(&ab_no_cap);
        assert!(lower_attach_source(&ctx_no_cap, &attach, &one_target, &mut derivs).is_err());

        assert!(lower_attach_source(&ctx_v6, &attach, &[], &mut derivs).is_err());
        assert!(
            lower_attach_source(
                &ctx_v6,
                &attach,
                &[TargetRequirement::Creature, TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );
        for bad in [
            json!({
                "op": "attach",
                "source": "$source.zone_object",
                "target": "$target.0",
                "attachment_kind": "aura"
            }),
            json!({
                "op": "attach",
                "source": "$target.0",
                "target": "$target.0",
                "attachment_kind": "equipment"
            }),
        ] {
            let map = parse_obj(bad);
            assert!(lower_attach_source(&ctx_v6, &map, &one_target, &mut derivs).is_err());
        }
    }

    #[test]
    fn lower_prohibit_next_untap_with_w7_surfaces_player_scope_error() {
        let (record, program) = make_record_and_program();
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let mut derivs = Vec::new();
        let player_scope = parse_obj(json!({
            "op": "prohibit_next_untap",
            "player": "$target.0",
            "scope": "all_creatures"
        }));
        let message = lower_prohibit_next_untap_with_w7(&ctx_v5, &player_scope, &[], &mut derivs, &crate::test_hooks())
            .unwrap_err()
            .message;
        assert!(
            message.contains("scope: all_creatures"),
            "expected player-scope error to surface, got: {message}"
        );
    }

    #[test]
    fn lower_declaration_restriction_checks_requirement_capabilities() {
        use np_card_program::combat_spec::declaration::DeclarationRestriction;

        let (record, program) = make_record_and_program();
        let targets = [TargetRequirement::Creature];
        let mut derivs = Vec::new();

        let make_ab = |caps: &[&str]| -> AbilityIR {
            serde_json::from_value(json!({
                "ability_id": "ab1",
                "key": "test:ab1",
                "event": "resolve",
                "active_zone": "stack",
                "coverage": [],
                "capability_dependencies": caps,
                "effects": []
            }))
            .expect("AbilityIR")
        };

        let pair = parse_obj(json!({
            "op": "grant_declaration_restriction_until_end_of_turn",
            "card": "$target.0",
            "restriction": { "kind": "source_block_pair", "schema_version": 2, "required": true }
        }));
        let mut pair_ctx = LoweringContext::new(&record, &program, 6);
        let pair_ab = make_ab(&["combat.declaration.source_block_pair", "combat.declaration.typed_components"]);
        assert!(lower_declaration_restriction(&pair_ctx, &pair, &targets, &mut derivs).is_err());
        pair_ctx.current_ability = Some(&pair_ab);
        assert_eq!(
            lower_declaration_restriction(&pair_ctx, &pair, &targets, &mut derivs).unwrap(),
            Operation::GrantDeclarationRestriction {
                target: 0,
                restriction: DeclarationRestriction::SourceBlockPair { required: true },
            }
        );
        assert!(lower_declaration_restriction(&pair_ctx, &pair, &[], &mut derivs).is_err());

        let all_blockers = parse_obj(json!({
            "op": "grant_declaration_restriction_until_end_of_turn",
            "card": "$target.0",
            "restriction": { "kind": "all_able_blockers", "schema_version": 1 }
        }));
        let ab_lure = make_ab(&[
            "continuous.resolution.declaration_rules_until_end_of_turn",
            "combat.requirement.resolved_all_blockers",
        ]);
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab_lure);
        assert_eq!(
            lower_declaration_restriction(&ctx, &all_blockers, &targets, &mut derivs).unwrap(),
            Operation::GrantDeclarationRestriction {
                target: 0,
                restriction: DeclarationRestriction::MustBeBlockedByAllIfAble,
            }
        );

        let ab_cont_only = make_ab(&["continuous.resolution.declaration_rules_until_end_of_turn"]);
        ctx.current_ability = Some(&ab_cont_only);
        assert!(
            lower_declaration_restriction(&ctx, &all_blockers, &targets, &mut derivs)
                .unwrap_err()
                .message
                .contains("lacks its required capability")
        );

        let ab_req_only = make_ab(&["combat.requirement.resolved_all_blockers"]);
        ctx.current_ability = Some(&ab_req_only);
        assert!(
            lower_declaration_restriction(&ctx, &all_blockers, &targets, &mut derivs)
                .unwrap_err()
                .message
                .contains("lacks its required capability")
        );

        let attack_v1 = parse_obj(json!({
            "op": "grant_declaration_restriction_until_end_of_turn",
            "card": "$target.0",
            "restriction": { "kind": "attack_each_combat_this_turn", "schema_version": 1 }
        }));
        let attack_v2 = parse_obj(json!({
            "op": "grant_declaration_restriction_until_end_of_turn",
            "card": "$target.0",
            "restriction": { "kind": "attack_each_combat_this_turn", "schema_version": 2 }
        }));
        let ab_attack = make_ab(&[
            "continuous.resolution.declaration_rules_until_end_of_turn",
            "combat.requirement.resolved_attack_this_turn",
        ]);
        ctx.current_ability = Some(&ab_attack);
        for op in [&attack_v1, &attack_v2] {
            assert_eq!(
                lower_declaration_restriction(&ctx, op, &targets, &mut derivs).unwrap(),
                Operation::GrantDeclarationRestriction {
                    target: 0,
                    restriction: DeclarationRestriction::AttackEachCombatIfAble,
                }
            );
        }
        ctx.current_ability = Some(&ab_cont_only);
        assert!(
            lower_declaration_restriction(&ctx, &attack_v1, &targets, &mut derivs)
                .unwrap_err()
                .message
                .contains("lacks its required capability")
        );

        // String restriction continues to require only the continuous EOT declaration cap.
        let string_block = parse_obj(json!({
            "op": "grant_declaration_restriction_until_end_of_turn",
            "card": "$target.0",
            "restriction": "block_this_turn"
        }));
        assert_eq!(
            lower_declaration_restriction(&ctx, &string_block, &targets, &mut derivs).unwrap(),
            Operation::GrantDeclarationRestriction {
                target: 0,
                restriction: DeclarationRestriction::BlockEachCombatIfAble,
            }
        );

        // Non-requirement object restrictions still require temporary_blocker_predicate.
        let block_only = parse_obj(json!({
            "op": "grant_declaration_restriction_until_end_of_turn",
            "card": "$target.0",
            "restriction": {
                "kind": "block_only",
                "allow": { "zones": ["battlefield"], "types_all": ["creature"] }
            }
        }));
        ctx.current_ability = Some(&ab_lure);
        assert!(
            lower_declaration_restriction(&ctx, &block_only, &targets, &mut derivs)
                .unwrap_err()
                .message
                .contains("lacks its required capability")
        );
    }

    #[test]
    fn lower_declaration_restriction_supports_plural_cards_targets() {
        use np_card_program::combat_spec::declaration::DeclarationRestriction;

        let (record, program) = make_record_and_program();
        let mut derivs = Vec::new();
        let ab: AbilityIR = serde_json::from_value(json!({
            "ability_id": "spell:front",
            "key": "test:spell:front",
            "event": "resolve",
            "active_zone": "stack",
            "coverage": [],
            "capability_dependencies": [
                "combat.declaration.typed_components",
                "continuous.resolution.declaration_rules_until_end_of_turn",
                "target.revalidate_resolution"
            ],
            "effects": []
        }))
        .expect("AbilityIR");

        let plural_cant_block = parse_obj(json!({
            "op": "grant_declaration_restriction_until_end_of_turn",
            "cards": "$targets",
            "restriction": "cant_block"
        }));
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);

        // Single target collapses to direct GrantDeclarationRestriction.
        let one_target = [TargetRequirement::Creature];
        assert_eq!(
            lower_declaration_restriction(&ctx, &plural_cant_block, &one_target, &mut derivs)
                .unwrap(),
            Operation::GrantDeclarationRestriction {
                target: 0,
                restriction: DeclarationRestriction::CantBlock,
            }
        );

        // Two targets (Markov Warlord / Unearthly Blizzard / Abandon the Post shape).
        let two_targets = [TargetRequirement::Creature, TargetRequirement::Creature];
        assert_eq!(
            lower_declaration_restriction(&ctx, &plural_cant_block, &two_targets, &mut derivs)
                .unwrap(),
            Operation::Sequence {
                body: vec![
                    Operation::GrantDeclarationRestriction {
                        target: 0,
                        restriction: DeclarationRestriction::CantBlock,
                    },
                    Operation::GrantDeclarationRestriction {
                        target: 1,
                        restriction: DeclarationRestriction::CantBlock,
                    },
                ],
            }
        );

        // Rejects schema v5, empty targets, non-battlefield targets, malformed cards, extra keys.
        let mut ctx_v5 = LoweringContext::new(&record, &program, 5);
        ctx_v5.current_ability = Some(&ab);
        assert!(
            lower_declaration_restriction(&ctx_v5, &plural_cant_block, &two_targets, &mut derivs)
                .is_err()
        );
        assert!(lower_declaration_restriction(&ctx, &plural_cant_block, &[], &mut derivs).is_err());
        assert!(
            lower_declaration_restriction(
                &ctx,
                &plural_cant_block,
                &[TargetRequirement::Creature, TargetRequirement::Player],
                &mut derivs
            )
            .is_err()
        );
        let bad_cards = parse_obj(json!({
            "op": "grant_declaration_restriction_until_end_of_turn",
            "cards": "$target.0",
            "restriction": "cant_block"
        }));
        assert!(
            lower_declaration_restriction(&ctx, &bad_cards, &two_targets, &mut derivs).is_err()
        );
        let extra_key = parse_obj(json!({
            "op": "grant_declaration_restriction_until_end_of_turn",
            "cards": "$targets",
            "restriction": "cant_block",
            "extra": true
        }));
        assert!(
            lower_declaration_restriction(&ctx, &extra_key, &two_targets, &mut derivs).is_err()
        );
    }

    #[test]
    fn lower_tap_while_source_remains_tapped_lowers_and_fails_closed() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("activate", "battlefield");
        let mut ctx_v6 = LoweringContext::new(&record, &program, 6);
        ctx_v6.current_ability = Some(&ab);
        let targets = vec![TargetRequirement::Creature];
        let mut derivs = Vec::new();
        let valid = parse_obj(json!({
            "op": "tap",
            "card": "$target.0",
            "while_source_remains_tapped": true
        }));
        assert_eq!(
            lower_tap_base(&ctx_v6, &valid, &targets, &mut derivs, &crate::test_hooks()).unwrap(),
            Operation::TapTargetWhileSourceRemainsTapped { target: 0 }
        );

        let false_flag = parse_obj(json!({
            "op": "tap",
            "card": "$target.0",
            "while_source_remains_tapped": false
        }));
        assert!(lower_tap_base(&ctx_v6, &false_flag, &targets, &mut derivs, &crate::test_hooks()).is_err());

        let extra_key = parse_obj(json!({
            "op": "tap",
            "card": "$target.0",
            "while_source_remains_tapped": true,
            "extra": 1
        }));
        assert!(lower_tap_base(&ctx_v6, &extra_key, &targets, &mut derivs, &crate::test_hooks()).is_err());

        let mut ctx_v5 = LoweringContext::new(&record, &program, 5);
        ctx_v5.current_ability = Some(&ab);
        assert!(lower_tap_base(&ctx_v5, &valid, &targets, &mut derivs, &crate::test_hooks()).is_err());
    }

    #[test]
    fn saga_restraint_requires_the_bound_chapter_and_exact_opponent_target() {
        use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};
        use np_card_program::artifacts::{CardType, ControllerRelation, ObjectPredicate};
        let record = CardRecord::default();
        let program = CardProgram::default();
        let target = TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
            controller: ControllerRelation::Opponent, ..Default::default()
        }};
        let effect = serde_json::json!({"op":"tap","card":"$target.0","controlled_source_untap_restraint_version":1});
        let ab = AbilityIR {
            event: "saga.chapter.2".into(), active_zone: "battlefield".into(),
            capability_dependencies: vec!["counter.producer.saga_lore","permanent.tap.effect",
                "target.revalidate_resolution","trigger.placement.apnap","untap.step.while_source_remains_controlled"]
                .into_iter().map(str::to_owned).collect(),
            target_schema: Some(serde_json::json!({"categories":["permanent"],"count":1,
                "controller_relation":"opponent","types_any":["creature"],"zones":["battlefield"]})),
            effects: vec![effect.clone()],
            ..Default::default()
        };
        let run = |ability, targets| {
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_ability = Some(ability);
            lower_controlled_tap(&ctx,effect.as_object().unwrap(),targets,&[])
        };
        assert_eq!(run(&ab, std::slice::from_ref(&target)).unwrap(),
            Operation::TapWhileSourceControlled { optional: false });
        assert!(run(&ab, &[TargetRequirement::Creature]).is_err());
        let mut wrong_event = ab.clone();
        wrong_event.event = "saga.chapter.3".into();
        assert!(run(&wrong_event, std::slice::from_ref(&target)).is_err());
    }

    #[test]
    #[ignore = "deferred to np-lowering integration: requires tap_state::lower_untap_extra_combat_after_untap hook"]
    fn lower_untap_extra_combat_after_untap_v8_lowers_and_fails_closed() {
        use np_card_program::artifacts::instruction::{
            ExtraCombatPhaseMode, ExtraCombatPlan, ExtraCombatRider, ExtraCombatUntapScope,
        };

        let (record, program) = make_record_and_program();
        let ab = make_ability("creature.attacks", "battlefield");
        let mut ctx_v6 = LoweringContext::new(&record, &program, 6);
        ctx_v6.current_ability = Some(&ab);
        let mut derivs = Vec::new();
        let valid = parse_obj(json!({
            "op": "untap",
            "extra_combat_after_untap": {
                "schema_version": 8,
                "first_combat_equipped_attacker": {
                    "kind": "source_attachment",
                    "relation": "equipped_object",
                    "required_card_type": "creature",
                    "schema_version": 1
                }
            }
        }));
        assert_eq!(
            lower_untap(&ctx_v6, &valid, &[], &mut derivs, &crate::test_hooks()).unwrap(),
            Operation::ScheduleExtraCombat {
                plan: ExtraCombatPlan {
                    untap: ExtraCombatUntapScope::EquippedCreature,
                    phase_mode: ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat,
                    rider: ExtraCombatRider::None,
                }
            }
        );

        let mut ctx_v5 = LoweringContext::new(&record, &program, 5);
        ctx_v5.current_ability = Some(&ab);
        assert!(lower_untap(&ctx_v5, &valid, &[], &mut derivs, &crate::test_hooks()).is_err());

        let unknown_sv = parse_obj(json!({
            "op": "untap",
            "extra_combat_after_untap": {
                "schema_version": 99,
                "first_combat_equipped_attacker": true
            }
        }));
        assert!(lower_untap(&ctx_v6, &unknown_sv, &[], &mut derivs, &crate::test_hooks()).is_err());
    }
}


pub fn lower_extra_blocker_shrink(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use serde_json::json;
    let bad = || err("extra blocker shrink requires one exact self-becomes-blocked trigger");
    let ability = ctx.current_ability.ok_or_else(bad)?;
    let exact = json!({"op":"modify_pt_per_blocker_beyond_first_eot","blocked_shrink_beyond_first_version":1,
        "blocked_shrink_beyond_first":{"duration":"until_end_of_turn","power_delta":-2,"toughness_delta":-1}});
    if ctx.schema_version < 6 || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || ctx.current_instruction_index != Some(0) || !targets.is_empty() || ability.target_schema.is_some()
        || ability.event != "creature.becomes_blocked" || ability.active_zone != "battlefield"
        || !ability.modes.is_empty() || exact.as_object() != Some(map) || ability.effects != [exact]
        || ability.event_condition.as_ref() != Some(&json!({"field":"card","op":"eq","value":"$source.ref"}))
        || !["continuous.resolution.fixed_characteristics_until_end_of_turn","trigger.event.normalized_public_action",
            "trigger.effect.fixed_event","trigger.placement.apnap"].iter().all(|cap| ability.has_capability(cap))
    {
        return Err(bad());
    }
    Ok(Operation::ModifySourcePerExtraBlocker { amount: 0, shrink: Some([-2, -1]) })
}
