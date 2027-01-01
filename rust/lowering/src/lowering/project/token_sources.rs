//! Bind projected token children to the exact creator and source span.

use super::{
    CardDefinition, DerivativeAbilityKind, DerivativeAbilitySource, ProjectionInput,
    TokenDefinition, artifacts, projection,
};

/// The mana grant is in the token-creation line. The parent continues through
/// the next printed draw instruction, so its source span is longer.
pub(super) fn sacrifice_mana_child_span(
    ctx: &super::super::context::LoweringContext<'_>,
    parent: &super::super::input::AbilityIR,
    sibling: &super::super::input::AbilityIR,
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

pub(super) fn exact_triggered_derivative_sibling(
    source: &super::super::input::AbilityIR,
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
    ctx: &super::super::context::LoweringContext<'_>,
    token: &TokenDefinition,
) -> Option<Vec<DerivativeAbilitySource>> {
    use super::super::tokens::roles::{role_child_parent, role_creation};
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
    let spec = super::super::tokens::parse_create_role_token_spec(raw, ctx.schema_version).ok()?;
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
    let expected = super::super::instructions::lower_instruction_with_groups(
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
