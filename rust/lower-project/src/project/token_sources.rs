//! Bind projected token children to the exact creator and source span.

use super::{
    CardDefinition, DerivativeAbilityKind, DerivativeAbilitySource, ProjectionInput,
    TokenDefinition, artifacts, projection,
};

/// The mana grant is in the token-creation line. The parent continues through
/// the next printed draw instruction, so its source span is longer.
pub(super) fn sacrifice_mana_child_span(
    ctx: &np_lowering::lowering::context::LoweringContext<'_>,
    parent: &np_lowering::lowering::input::AbilityIR,
    sibling: &np_lowering::lowering::input::AbilityIR,
) -> bool {
    let check = || {
        let line = usize::try_from(parent.source_line()?.checked_sub(1)?).ok()?;
        let oracle = ctx.face.map_or(ctx.record.oracle_text.as_str(), |face| {
            face.oracle_text.as_str()
        });
        let mut lines = oracle.lines().skip(line);
        let printed = lines.next()?;
        let tail = lines.next()?;
        let parent_span = &parent.provenance["source_span"];
        let sibling_span = &sibling.provenance["source_span"];
        let start = parent_span["start"].as_u64()?;
        let prefix_chars = u64::try_from(
            oracle
                .lines()
                .take(line)
                .map(|line| line.chars().count() + 1)
                .sum::<usize>(),
        )
        .ok()?;
        let sibling_end = start.checked_add(u64::try_from(printed.chars().count()).ok()?)?;
        let parent_end = sibling_end.checked_add(1 + u64::try_from(tail.chars().count()).ok()?)?;
        Some(
            parent.source_line() == sibling.source_line()
                && start == prefix_chars
                && sibling_span["start"].as_u64()? == start
                && sibling_span["end"].as_u64()? == sibling_end
                && parent_span["end"].as_u64()? == parent_end
                && printed.ends_with("It has \"Sacrifice this token: Add {C}.\"")
                && tail == "Draw a card.",
        )
    };
    check() == Some(true)
}

/// Authenticate a granted mana child against the actual printed modal branch.
pub(super) fn modal_sacrifice_mana_source(
    input: &ProjectionInput,
    ctx: &np_lowering::lowering::context::LoweringContext<'_>,
    creator: &artifacts::AbilityDefinition,
    parent: &np_lowering::lowering::input::AbilityIR,
    token: &TokenDefinition,
    mode: usize,
    root: usize,
) -> Option<DerivativeAbilitySource> {
    use DerivativeAbilityKind::SacrificeMana;
    use projection::ModalSacrificeManaChoice;
    let choice = DerivativeAbilityKind::modal_sacrifice_mana_choice(creator)?;
    if !parent.effects.is_empty() || root != 0
        || token.instruction_path != artifacts::instruction_path::InstructionPath::flat(root)
        || !parent.has_capability("token.creation.typed_ability_definition")
    {
        return None;
    }
    let creator_ctx = ctx.for_ability(parent).ok()?;
    let schema = np_lowering::lowering::targets::lower_mode_schema(&creator_ctx, parent.target_schema.as_ref()?).ok()?;
    let exact_selection = match choice {
        ModalSacrificeManaChoice::ChooseOne =>
            (schema.mode_count, schema.min_modes, schema.max_modes, schema.allow_repeat_modes)
                == (1, 1, 1, false),
        ModalSacrificeManaChoice::RepeatableThree =>
            (schema.mode_count, schema.min_modes, schema.max_modes, schema.allow_repeat_modes)
                == (3, 3, 3, true)
                && parent.has_capability("casting.modal.fixed_repeatable_choices"),
    };
    if !exact_selection || schema.branches.len() != creator.modes.len() {
        return None;
    }
    let branch = schema.branches.get(mode)?;
    let native_mode = creator.modes.get(mode)?;
    let [authored] = branch.effects.as_slice() else { return None; };
    if !branch.targets.is_empty() || !branch.target_groups.is_empty()
        || authored["op"] != "create_token" || authored["controller"] != "$controller"
    {
        return None;
    }
    let [fragment] = authored.pointer("/characteristics/ability_fragments")?.as_array()?.as_slice()
        else { return None; };
    if fragment["kind"] != "granted_activated" { return None; }
    let key = fragment["value"]["semantic_key"].as_str()?;
    let mut siblings = input.program.abilities.iter().filter(|ability| ability.key == key);
    let sibling = siblings.next()?;
    let face = parent.resolved_face_id()?;
    let line = parent.source_line()?.checked_add(u32::try_from(mode).ok()?)?.checked_add(1)?;
    if siblings.next().is_some() || sibling.resolved_face_id() != Some(face)
        || sibling.source_line() != Some(line) || sibling.requires_arbiter || sibling.trust_level != "trusted"
        || sibling.event != "activate" || sibling.active_zone != "battlefield"
        || sibling.provenance["granted_only"] != true
        || sibling.ability_id != SacrificeMana.source_ability_id(face, line)
        || key != format!("{}:{}", token.parent_card, sibling.ability_id)
        || fragment["value"]["ability_id"] != sibling.ability_id.as_str()
        || !modal_sacrifice_mana_printed_line(&creator_ctx, parent, sibling, line, choice)
    {
        return None;
    }
    let index = SacrificeMana.child_index(token, key)?;
    let native_child = &token.abilities[index];
    if np_lowering::lowering::activations::lower_activation(&ctx.for_ability(sibling).ok()?, sibling)
        .ok().flatten().as_ref() != Some(&native_child.kind)
    {
        return None;
    }
    let body_ctx = creator_ctx.for_mode(u8::try_from(mode).ok()?).ok()?.for_instruction(root);
    let mut derivatives = Vec::new();
    let expected = np_lowering::lowering::instructions::lower_instruction_with_groups(
        &body_ctx, authored, &branch.targets, &branch.target_groups, &mut derivatives,
    ).ok()?;
    if native_mode.instructions != [expected] || derivatives.as_slice() != std::slice::from_ref(token) {
        return None;
    }
    Some(DerivativeAbilitySource {
        key: key.into(), face: face.into(), line, parent: parent.key.clone(), token: token.id.clone(),
        child: SacrificeMana, wire_sha256: projection::canonical_json_sha256(native_child, "").ok()?,
    })
}

fn modal_sacrifice_mana_printed_line(
    ctx: &np_lowering::lowering::context::LoweringContext<'_>,
    parent: &np_lowering::lowering::input::AbilityIR,
    sibling: &np_lowering::lowering::input::AbilityIR,
    line: u32,
    choice: projection::ModalSacrificeManaChoice,
) -> bool {
    use projection::ModalSacrificeManaChoice;
    let Some(index) = line.checked_sub(1).and_then(|index| usize::try_from(index).ok()) else { return false; };
    let oracle = ctx.face.map_or(ctx.record.oracle_text.as_str(), |face| face.oracle_text.as_str());
    let Some(printed) = oracle.lines().nth(index) else { return false; };
    let start = oracle.lines().take(index).map(|line| line.chars().count() + 1).sum::<usize>();
    let end = start + printed.chars().count();
    let span = &sibling.provenance["source_span"];
    let parent_span = &parent.provenance["source_span"];
    let matches_clause = match choice {
        ModalSacrificeManaChoice::ChooseOne =>
            printed.starts_with("• ") && printed.ends_with(r#"It has "Sacrifice this token: Add {C}.""#),
        ModalSacrificeManaChoice::RepeatableThree => {
            let header = parent.source_line().and_then(|line| line.checked_sub(1))
                .and_then(|line| usize::try_from(line).ok())
                .and_then(|line| oracle.lines().nth(line));
            header == Some("Choose three. You may choose the same mode more than once.")
                && printed.starts_with("• Create ")
                && printed.ends_with(r#"with "Sacrifice this token: Add {C}.""#)
        }
    };
    matches_clause
        && span["start"].as_u64() == u64::try_from(start).ok()
        && span["end"].as_u64() == u64::try_from(end).ok()
        && parent_span["start"].as_u64().zip(parent_span["end"].as_u64())
            .is_some_and(|(first, last)| first < start as u64 && last >= end as u64)
}

#[cfg(test)]
#[test]
fn modal_sacrifice_mana_requires_the_exact_printed_branch_span() {
    use np_lowering::lowering::context::LoweringContext;
    use np_lowering::lowering::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;
    let header = "Choose one —";
    let first = "• Draw a card.";
    let last = r#"• Create a 1/1 creature token. It has "Sacrifice this token: Add {C}.""#;
    let start = header.chars().count() + first.chars().count() + 2;
    let end = start + last.chars().count();
    let record = CardRecord {
        oracle_text: format!("{header}
{first}
{last}"),
        ..CardRecord::default()
    };
    let program = CardProgram::default();
    let ctx = LoweringContext::new(&record,&program,6);
    let parent=AbilityIR { provenance:json!({"source_span":{"line":1,"start":0,"end":end}}),
        ..AbilityIR::default() };
    let mut child=AbilityIR { provenance:json!({"source_span":{"line":3,"start":start,"end":end}}),
        ..AbilityIR::default() };
    assert!(modal_sacrifice_mana_printed_line(&ctx,&parent,&child,3,projection::ModalSacrificeManaChoice::ChooseOne));
    assert!(!modal_sacrifice_mana_printed_line(&ctx,&parent,&child,2,projection::ModalSacrificeManaChoice::ChooseOne));
    child.provenance["source_span"]["start"]=json!(start+1);
    assert!(!modal_sacrifice_mana_printed_line(&ctx,&parent,&child,3,projection::ModalSacrificeManaChoice::ChooseOne));
}

pub(super) fn exact_triggered_derivative_sibling(
    source: &np_lowering::lowering::input::AbilityIR,
    native: &artifacts::AbilityDefinition,
) -> bool {
    use artifacts::{AbilityKind, Operation, TargetRequirement, TriggerEvent};
    use serde_json::json;
    if source.trigger_limit.is_some()
        || source.cost_schema.is_some()
        || !source.handlers.is_empty()
        || !source.modes.is_empty()
    {
        return false;
    }
    match (&native.kind, native.instructions.as_slice()) {
        (
            AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
            },
            [Operation::GainLife { amount: 1 }],
        ) => {
            source.event == "creature.attacks"
                && source.event_condition.as_ref()
                    == Some(&json!({"field":"card","op":"eq","value":"$source.ref"}))
                && source.target_schema.is_none()
                && native.targets.is_empty()
                && source.effects == [json!({"op":"life","delta":1,"player":"$controller"})]
        }
        (
            AbilityKind::Triggered { .. },
            [
                Operation::Damage {
                    amount: 1,
                    target: 0,
                },
            ],
        ) => {
            source.event == "creature.dies.self"
                && source.event_condition.is_none()
                && native.targets == [TargetRequirement::AnyTarget]
                && source.target_schema.as_ref()
                    == Some(&json!({
                        "categories":["player","permanent"],"count":1,"predicate":"damageable","zones":["player","battlefield"]
                    }))
                && source.effects
                    == [json!({"op":"damage","amount":1,"target":"$target.0","source":"$source"})]
        }
        _ => {
            source.target_schema.is_none()
                && source.event_condition.is_none()
                && source.effects == [json!({"op":"life","delta":1,"player":"$controller"})]
        }
    }
}

pub(super) fn role_derivative_sources(
    input: &ProjectionInput,
    card: &CardDefinition,
    ctx: &np_lowering::lowering::context::LoweringContext<'_>,
    token: &TokenDefinition,
) -> Option<Vec<DerivativeAbilitySource>> {
    use np_lowering::lowering::tokens::roles::{role_child_parent, role_creation};
    use DerivativeAbilityKind::{RoleDeparture, RoleModifier};

    let mut parents = input
        .program
        .abilities
        .iter()
        .filter(|ab| ab.key == token.parent_ability);
    let parent = parents.next()?;
    let face = parent.resolved_face_id()?;
    if parents.next().is_some() || token.parent_card != card.id {
        return None;
    }
    let abilities = match &card.secondary_face {
        Some(secondary) if secondary.face_id == face => &secondary.abilities,
        _ if projection::primary_slot_face(card, ctx.schema_version).ok()? == face => {
            &card.abilities
        }
        _ => return None,
    };
    let creator = abilities.iter().find(|ability| ability.id == parent.key)?;
    let (mode, root) = DerivativeAbilityKind::role_creator_address(creator, &token.id)?;
    let raw = role_creation(parent, mode, root)?;
    let spec = np_lowering::lowering::tokens::parse_create_role_token_spec(raw, ctx.schema_version).ok()?;
    let mut creator_ctx = ctx.for_ability(parent).ok()?;
    let (targets, groups, instructions) = if let Some(mode) = mode {
        creator_ctx = creator_ctx.for_mode(u8::try_from(mode).ok()?).ok()?;
        let mode = creator.modes.get(mode)?;
        (&mode.targets, &mode.target_groups, &mode.instructions)
    } else {
        (
            &creator.targets,
            &creator.target_groups,
            &creator.instructions,
        )
    };
    let creator_ctx = creator_ctx.for_instruction(root);
    let mut derivatives = Vec::new();
    let expected = np_lowering::lowering::instructions::lower_instruction_with_groups(
        &creator_ctx,
        raw,
        targets,
        groups,
        &mut derivatives,
    )
    .ok()?;
    if &expected != instructions.get(root)? || derivatives.as_slice() != std::slice::from_ref(token)
    {
        return None;
    }

    let mut sources = Vec::new();
    for (child, key) in [
        (RoleModifier, Some(spec.static_semantic_key)),
        (RoleDeparture, spec.wicked_trigger_semantic_key),
    ] {
        let Some(key) = key else { continue };
        let mut matching = input
            .program
            .abilities
            .iter()
            .filter(|ability| ability.key == key);
        let source = matching.next()?;
        if matching.next().is_some()
            || role_child_parent(&input.program, source).map(|ability| &ability.key)
                != Some(&parent.key)
        {
            return None;
        }
        let line = source.source_line()?;
        let index = child.child_index(token, &key)?;
        sources.push(DerivativeAbilitySource {
            key,
            face: face.into(),
            line,
            parent: parent.key.clone(),
            token: token.id.clone(),
            child,
            wire_sha256: projection::canonical_json_sha256(&token.abilities[index], "").ok()?,
        });
    }
    Some(sources)
}
