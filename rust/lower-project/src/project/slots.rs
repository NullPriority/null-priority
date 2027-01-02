//! Projection card-slot construction and static/triggered/delayed receipt helpers.

use super::*;

pub(super) fn attached_goad_slots<'a>(
    card: &CardDefinition,
    findings: &'a [AbilityFinding],
    version: u16,
) -> Result<std::borrow::Cow<'a, [AbilityFinding]>, String> {
    use np_lowering::lowering::continuous::{
        HANDLER_ATTACHED, HANDLER_BOUND_DECLARATION_RULES, HANDLER_FIXED_SETTING_V1,
        attachment::goad::{CAP_ATTACHED_GOAD, HANDLER_ATTACHED_GOAD_V1},
    };
    let mut expanded = std::borrow::Cow::Borrowed(findings);
    for finding in findings {
        let invalid = || format!("{}: invalid attached goad provenance for {}", card.id, finding.key);
        if finding.key.ends_with(":attached-goad") {
            return Err(invalid());
        }
        let Some((last, primary)) = finding.handler_ids.split_last() else { continue };
        if last != HANDLER_ATTACHED_GOAD_V1 || primary.is_empty() {
            continue;
        }
        let expected = match primary {
            [fixed] if fixed == HANDLER_ATTACHED => "continuous",
            [setting] if setting == HANDLER_FIXED_SETTING_V1 => "qualified_continuous",
            [fixed, rule] if fixed == HANDLER_ATTACHED && rule == HANDLER_BOUND_DECLARATION_RULES =>
                "qualified_continuous_group",
            _ => return Err(invalid()),
        };
        let Some(line @ 1..) = finding.line else { return Err(invalid()) };
        let Some(index) = card.abilities.iter().position(|a| a.id == finding.key) else {
            return Err(invalid());
        };
        let sibling = card.abilities.get(index + 1).ok_or_else(invalid)?;
        if version != 6 || finding.face_id.as_deref() != Some("front")
            || finding.ability_id != format!("static:front:n{line}")
            || finding.key != format!("{}:{}", card.id, finding.ability_id)
            || finding.template_id.as_deref() != Some("static-attached-goad-composition-v1")
            || finding.event != "characteristics.evaluate" || finding.active_zone != "battlefield"
            || finding.native_kind.as_deref() != Some(expected)
            || card.abilities[index].kind.kind_name() != expected
            || !finding.capabilities.iter().any(|cap| cap == CAP_ATTACHED_GOAD)
            || !finding.effect_ops.is_empty() || !finding.native_ops.is_empty()
            || !finding.keywords.is_empty() || !finding.qualified_keyword_tags.is_empty()
            || finding.nonfunctional_ability_word.is_some()
            || sibling.id != format!("{}:attached-goad", finding.key)
            || !matches!(sibling.kind, artifacts::AbilityKind::AttachedGoad { .. })
        {
            return Err(invalid());
        }
        let mut derived = finding.clone();
        derived.key.clone_from(&sibling.id);
        derived.native_kind = Some(sibling.kind.kind_name().to_owned());
        expanded.to_mut().push(derived);
    }
    Ok(expanded)
}

/// Ordinary Equip has two independently audited sources. The static line
/// supplies the keyword, and the pinned catalog entry supplies its activation.
/// Keep the native ability's own wire hash and never invent a keyword enum.
pub(super) fn printed_equip_source<'a>(
    card: &CardDefinition,
    findings: &'a [AbilityFinding],
    face_id: &str,
    secondary: Option<&artifacts::CardFaceDefinition>,
) -> Result<Option<&'a str>, String> {
    let (abilities, types, subtypes) = secondary.map_or(
        (&card.abilities, &card.card_types, &card.subtypes),
        |face| (&face.abilities, &face.card_types, &face.subtypes),
    );
    let mut ordinary = abilities.iter().filter(|ab| projection::is_ordinary_equip_ability(ab));
    let Some(ability) = ordinary.next() else { return Ok(None) };
    let invalid = || format!("{}: ordinary Equip lacks its unique printed line and catalog activation", card.id);
    if ordinary.next().is_some()
        || !types.contains(&CardType::Artifact)
        || !subtypes.iter().any(|ty| ty.eq_ignore_ascii_case("equipment"))
        || (secondary.is_some() && face_id == "back")
        || ability.costs.is_some() || !ability.target_groups.is_empty() || ability.has_mode_shape()
    {
        return Err(invalid());
    }
    let mut printed = findings.iter().filter(|row| {
        row.face_id.as_deref() == Some(face_id)
            && row.template_id.as_deref() == Some("printed-keyword-list-v1")
            && row.capabilities == ["attachment.equip.fixed_mana"]
    });
    let source = printed.next().ok_or_else(invalid)?;
    let line = source.line.filter(|line| *line > 0).ok_or_else(invalid)?;
    let local = format!("static:{face_id}:n{line}");
    if printed.next().is_some()
        || source.ability_id != local || source.key != format!("{}:{local}", card.id)
        || source.event != "continuous" || source.active_zone != "battlefield"
        || source.status != CardStatus::Lowered || source.native_kind.is_some()
        || !source.native_ops.is_empty() || !source.effect_ops.is_empty()
        || !source.handler_ids.is_empty() || !source.keywords.is_empty()
        || !source.qualified_keyword_tags.is_empty() || source.reason.is_some()
    {
        return Err(invalid());
    }
    let mut catalogs = findings.iter().filter(|row| row.key == ability.id);
    let catalog = catalogs.next().ok_or_else(invalid)?;
    if catalogs.next().is_some()
        || ability.id != format!("{}:catalog:{face_id}:ability:ab{line}", card.id)
        || catalog.ability_id != format!("ability:catalog:{face_id}:ab{line}")
        || catalog.face_id != source.face_id || catalog.line.is_some()
        || catalog.template_id.as_deref() != Some("activated-ability-catalog-v1")
        || catalog.event != "activate" || catalog.active_zone != "battlefield"
        || catalog.status != CardStatus::Lowered || catalog.native_kind.as_deref() != Some("activated")
        || catalog.native_ops != ["attach_source"] || catalog.handler_ids != ["activation.catalog.pinned.v1"]
        || !catalog.effect_ops.is_empty() || !catalog.keywords.is_empty()
        || !catalog.capabilities.is_empty() || !catalog.qualified_keyword_tags.is_empty()
        || catalog.reason.is_some()
    {
        return Err(invalid());
    }
    Ok(Some(&source.key))
}

fn is_pseudo_or_action_keyword_tag(tag: &str) -> bool {
    let normalized = tag.trim().to_ascii_lowercase().replace(['-', ' '], "_");
    matches!(
        normalized.as_str(),
        "scry"
            | "mill"
            | "surveil"
            | "landwalk"
            | "explore"
            | "treasure"
            | "food"
            | "investigate"
            | "ability_word"
    )
}

/// Only the catalog carrier verified by lower_single_ability's cycling shadow
/// check is eligible. Its native activation is covered by its own ordinary slot.
fn cycling_companion<'a>(
    card: &CardDefinition,
    shell: &AbilityFinding,
    findings: &'a [AbilityFinding],
) -> Option<&'a str> {
    let index = shell.ability_id.strip_prefix("ability:catalog:front:ab")?.parse::<u32>().ok()?;
    if index == 0 || shell.ability_id != format!("ability:catalog:front:ab{index}")
        || shell.key != format!("{}:catalog:front:ability:ab{index}", card.id)
        || shell.face_id.as_deref() != Some("front") || shell.line.is_some()
        || shell.template_id.as_deref() != Some("activated-ability-catalog-v1")
        || shell.event != "activate" || shell.active_zone != "hand"
        || shell.handler_ids != ["activation.catalog.pinned.v1"]
        || shell.native_kind.is_some() || !shell.effect_ops.is_empty()
        || !shell.native_ops.is_empty() || !shell.capabilities.is_empty() || !shell.keywords.is_empty()
    {
        return None;
    }
    let key = format!("{}:ability:ab{index}", card.id);
    let mut hosts = findings.iter().filter(|candidate| candidate.key == key);
    let host = hosts.next()?;
    (hosts.next().is_none() && host.status == CardStatus::Lowered
        && host.ability_id == format!("ability:ab{index}")
        && host.face_id == shell.face_id && host.line == Some(index)
        && host.event == "activate" && host.active_zone == "hand"
        && host.template_id.as_deref() == Some("ordinary-cycling-activation-v1")
        && host.native_kind.as_deref() == Some("activated")
        && host.effect_ops == ["draw"] && host.native_ops == ["draw"]
        && host.handler_ids == ["ability.activated.cycling.v1", "activation.catalog.pinned.v1"]
        && host.capabilities == ["activation.cycling.hand", "zone.draw.library_to_hand"])
        .then_some(host.key.as_str())
}

/// Stock checked these source lines once. Bind each known production to its
/// full native composition without fabricating additional finding rows.
pub(super) fn checked_static_composition(finding: &AbilityFinding) -> Option<projection::StaticComposition> {
    use projection::StaticComposition::*;
    let (event, zone, native, composition, handlers, caps):
        (&str, &str, &str, _, &[&str], &[&str]) = match finding.template_id.as_deref()? {
        "attached-object-untap-activation-prohibition-v1" => (
            "activation.permission", "battlefield", "attached_activation_rule", AttachedActivationAndUntap,
            &["restriction.activation.fixed-public.v1"],
            &["activation.restriction.fixed_public_query", "untap.step.static_participation"]),
        "attached-static-untap-restraint-v1" if finding.native_kind.as_deref() == Some("continuous") => (
            "characteristics.evaluate", "battlefield", "continuous", AttachedStatsAndUntap,
            &["continuous.attached.fixed-characteristics.v1", "ability.static.attached-untap-restraint.v1"],
            &["continuous.attached.fixed_characteristics", "untap.permission.attached_static_restraint",
              "untap.step.static_participation"]),
        "attached-static-untap-restraint-v1" => (
            "characteristics.evaluate", "battlefield", "qualified_continuous", AttachedAbilityRemovalAndUntap,
            &["continuous.characteristics.fixed-public-setting.v1", "ability.static.attached-untap-restraint.v1"],
            &["continuous.characteristics.fixed_public_setting", "untap.permission.attached_static_restraint",
              "untap.step.static_participation"]),
        "static-fixed-target-prohibition-v1" => (
            "characteristics.evaluate", "battlefield", "continuous", AttachedStatsAndSpellProhibition,
            &["continuous.attached.fixed-characteristics.v1", "ability.static.target-prohibition.v1"],
            &["continuous.attached.fixed_characteristics", "target.prohibition.fixed_source_quality"]),
        "static-attached-restraint-rules-v2" => (
            "characteristics.evaluate", "battlefield", "qualified_continuous", AttachedCombatAndActivation,
            &["ability.static.declaration-restriction-component.v1", "ability.static.attached-activation-rule.v1"],
            &["activation.restriction.attached_static_rule", "combat.declaration.typed_components"]),
        "static-toughness-assignment-composition-v1" if finding.native_kind.as_deref() == Some("continuous") => (
            "characteristics.evaluate", "battlefield", "continuous", AttachedToughnessAssignment,
            &["continuous.attached.fixed-characteristics.v1", "ability.static.toughness-assignment.v1"],
            &["combat.damage.assignment.toughness", "continuous.attached.fixed_characteristics"]),
        "static-toughness-assignment-composition-v1" => (
            "characteristics.evaluate", "battlefield", "qualified_continuous", DefenderToughnessAssignment,
            &["continuous.ability.fixed-query-grant.v1", "ability.static.toughness-assignment.v1"],
            &["combat.attack.defender_permission", "combat.damage.assignment.toughness",
              "continuous.ability.fixed_query_grant"]),
        "controller-turn-player-and-source-hexproof-v1" => (
            "characteristics.evaluate", "battlefield", "controller_player_target_protection",
            ControllerTurnPlayerAndSourceHexproof,
            &["ability.static.controller-turn-player-hexproof.v1", "continuous.characteristics.fixed-public-state.v1"],
            &["continuous.ability.fixed_query_keyword_grant", "continuous.characteristics.fixed_public_state",
              "target.player.static_hexproof_shroud", "target.protection.hexproof_permanent"]),
        "controller-player-human-hexproof-v1" => (
            "characteristics.evaluate", "battlefield", "controller_player_target_protection", PlayerAndHumanHexproof,
            &["ability.static.controller-player-target-protection.v1", "continuous.ability.fixed-query-keyword-grant.v1"],
            &["continuous.ability.fixed_query_keyword_grant", "target.player.static_hexproof_shroud",
              "target.protection.hexproof_permanent"]),
        "controller-player-planeswalker-creature-hexproof-v1" => (
            "characteristics.evaluate", "battlefield", "controller_player_target_protection",
            PlayerAndPlaneswalkerCreatureHexproof,
            &["ability.static.controller-player-target-protection.v1", "continuous.ability.fixed-query-keyword-grant.v1",
              "continuous.ability.fixed-query-keyword-grant.v1"],
            &["continuous.ability.fixed_query_keyword_grant", "target.player.static_hexproof_shroud",
              "target.protection.hexproof_permanent"]),
        "read-ahead-saga-entry-choice-v1" => (
            "zone.change", "all", "entry", ReadAheadLore, &["replacement.entry.read-ahead.v1"],
            &["counter.producer.saga_lore", "state_based.saga_final_chapter"]),
        "fixed-mana-evoke-v2" => (
            "cast.cost", "stack", "cast_permission", EvokeManaEntry,
            &["casting.evoke.fixed-mana.v1"], &["casting.evoke.fixed_mana"]),
        "fixed-hand-exile-evoke-v1" => (
            "cast.cost", "stack", "cast_permission", EvokeHandExileEntry,
            &["casting.evoke.fixed-hand-exile.v1"],
            &["casting.additional_cost.zone_change.fixed_exile",
              "casting.evoke.fixed_hand_exile", "casting.evoke.fixed_mana"]),
        _ => return None,
    };
    let native_ops: &[&str] = match composition {
        EvokeManaEntry | EvokeHandExileEntry => &["sacrifice_source_by_current_controller"],
        _ => &[],
    };
    (finding.event == event && finding.active_zone == zone
        && finding.native_kind.as_deref() == Some(native)
        && finding.handler_ids.iter().map(String::as_str).eq(handlers.iter().copied())
        && finding.capabilities.iter().map(String::as_str).eq(caps.iter().copied())
        && finding.effect_ops.is_empty()
        && finding.native_ops.iter().map(String::as_str).eq(native_ops.iter().copied())
        && finding.keywords.is_empty()
        && finding.qualified_keyword_tags.is_empty() && finding.nonfunctional_ability_word.is_none()
        && finding.reason.is_none())
        .then_some(composition)
}

pub(super) fn printed_combat_keyword(finding: &AbilityFinding) -> Option<projection::PrintedCombatKeyword> {
    use projection::PrintedCombatKeyword::{Bushido, Dethrone, DynamicBushido, Melee, Mentor, Training};
    let [tag] = finding.qualified_keyword_tags.as_slice() else { return None; };
    let (keyword, handler, capability, operation) = match tag.as_str() {
        "bushido" if finding.template_id.as_deref() == Some("attacking-creature-count-bushido-v1") =>
            (DynamicBushido, "ability.trigger.bushido.v1", "combat.trigger.bushido", "modify_source_dynamic"),
        "bushido" => (Bushido, "ability.trigger.bushido.v1", "combat.trigger.bushido", "modify_source"),
        "dethrone" => (Dethrone, "ability.trigger.dethrone.v1", "counter.producer.dethrone", "add_source_counters"),
        "melee" => (Melee, "ability.trigger.melee.v1", "combat.trigger.melee", "modify_source_per_distinct_defending_player"),
        "mentor" => (Mentor, "ability.trigger.mentor.v1", "counter.producer.mentor", "add_counters"),
        "training" => (Training, "ability.trigger.training.v1", "counter.producer.training", "add_source_counters"),
        _ => return None,
    };
    ((keyword == DynamicBushido || finding.template_id.as_deref() == Some("printed-keyword-list-v1"))
        && finding.native_kind.as_deref() == Some("triggered")
        && finding.event == "continuous" && finding.active_zone == "battlefield"
        && finding.handler_ids == [handler] && finding.capabilities == [capability]
        && finding.native_ops == [operation] && finding.effect_ops.is_empty()
        && finding.keywords.is_empty()).then_some(keyword)
}

fn leveler_slot_owner<'a>(card: &'a CardDefinition, key: &str)
    -> Option<(&'a artifacts::AbilityDefinition, u8, &'a [Keyword])>
{
    let mut matches = card.abilities.iter().flat_map(|owner| {
        let bands = match &owner.kind {
            artifacts::AbilityKind::QualifiedContinuous { modifier } => modifier.leveler_bands.as_ref(),
            _ => None,
        };
        bands.into_iter().flat_map(move |bands| bands.bands.iter().enumerate()
            .map(move |(band, data)| (owner, band, data)))
    }).filter(|(_, _, band)| !band.keywords.is_empty()
        && band.semantic_keys.iter().any(|child| child == key));
    let (owner, band, data) = matches.next()?;
    matches.next().is_none().then_some((owner, band as u8, data.keywords.as_slice()))
}

/// Source-specific proof for the two target-free triggered schedules that
/// synthesize a sole boundary instruction on their printed source line.
fn exact_triggered_delayed_pair(
    parent: &artifacts::AbilityDefinition,
    child: &artifacts::AbilityDefinition,
    equipped_return: bool,
) -> bool {
    use artifacts::{AbilityKind, Operation};
    use artifacts::instruction::{
        DelayedFixedObjectAction, DelayedObjectBinding, DelayedScheduleTiming, NextCastSpellScope,
        StackCopySource, StackCopyTargetMode,
    };
    use np_card_program::event_spec::{
        Cardinality, SelfCombatDamageRecipient, SourceRoster, Subscription, Timing,
        death_observers::{DiesObserverFilter, DiesSubjectFilter},
    };
    if parent.has_mode_shape() || parent.costs.is_some() || !parent.targets.is_empty()
        || !parent.target_groups.is_empty() || child.has_mode_shape() || child.costs.is_some()
        || !child.targets.is_empty() || !child.target_groups.is_empty()
    {
        return false;
    }
    let [Operation::ScheduleDelayedTrigger {
        timing, ability_id, bind_source: false, object_binding,
    }] = parent.instructions.as_slice() else { return false; };
    if ability_id != &child.id {
        return false;
    }
    if equipped_return {
        let expected = DiesObserverFilter {
            subject: DiesSubjectFilter::AttachedToSource,
            ..DiesObserverFilter::default()
        };
        return *timing == DelayedScheduleTiming::NextEndStep
            && *object_binding == Some(DelayedObjectBinding::EquippedCreatureDeathArrival)
            && matches!(&parent.kind, AbilityKind::Triggered {
                event: artifacts::TriggerEvent::DiesObserverFiltered {
                    source: SourceRoster::Battlefield, filter, intervening: None,
                },
            } if *filter == expected)
            && matches!(child.instructions.as_slice(), [Operation::ApplyDelayedReferredObject {
                action: DelayedFixedObjectAction::ReturnDeathArrivalToOwnerBattlefield,
            }]);
    }
    *timing == (DelayedScheduleTiming::SameTurnNextSpellCast {
        scope: NextCastSpellScope::InstantOrSorcery, maximum_mana_value: None,
    }) && object_binding.is_none()
        && matches!(&parent.kind, AbilityKind::Triggered {
            event: artifacts::TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                limit: None, intervening: None,
                timing: Timing::SelfCombatDamage {
                    recipient: SelfCombatDamageRecipient::Player, opponents_only: false,
                },
            }),
        })
        && matches!(child.instructions.as_slice(), [Operation::CopyStackItem {
            source: StackCopySource::EventSpellCopySource, target_mode: StackCopyTargetMode::Retarget,
        }])
}

pub(super) fn build_card_slots_for_projection(
    card: &CardDefinition,
    findings: &[AbilityFinding],
    metadata: &ProgramMetadata,
    schema_version: u16,
) -> Result<ProjectionCardSlots, String> {
    let ability_by_id: BTreeMap<&str, _> = card
        .abilities
        .iter()
        .map(|ability| (ability.id.as_str(), ability))
        .collect();
    let primary_face = projection::primary_slot_face(card, schema_version)
        .map_err(|error| error.to_string())?;
    let implicit_spell_id = projection::implicit_spell_id(card, schema_version)
        .map_err(|error| error.to_string())?;
    let secondary = card.secondary_face.as_ref();
    let secondary_by_id: BTreeMap<&str, _> = secondary.into_iter()
        .flat_map(|face| &face.abilities)
        .map(|ability| (ability.id.as_str(), ability)).collect();
    if ability_by_id.len() != card.abilities.len()
        || secondary_by_id.len() != secondary.map_or(0, |face| face.abilities.len())
        || secondary_by_id.keys().any(|id| ability_by_id.contains_key(id))
    {
        return Err(format!("{}: duplicate native ability id across card faces", card.id));
    }
    let mut secondary_keywords = BTreeSet::new();
    let mut represented_ids = BTreeSet::new();
    let mut equip_sources = BTreeSet::new();
    if let Some(source) = printed_equip_source(card, findings, primary_face, None)? {
        equip_sources.insert(source);
    }
    if let Some(face) = secondary
        && let Some(source) = printed_equip_source(card, findings, &face.face_id, Some(face))?
    {
        equip_sources.insert(source);
    }
    let mut equip_emitted = BTreeSet::new();
    let mut emitted_keywords = BTreeSet::new();
    let goad_findings = attached_goad_slots(card, findings, schema_version)?;
    let findings = goad_findings.as_ref();
    let mut slots = Vec::with_capacity(findings.len() + metadata.printed_special_prices.len());
    let mut printed_special_spells = BTreeSet::new();
    for price in &metadata.printed_special_prices {
        let (mana, abilities) = if price.face_id == primary_face {
            (card.mana_cost, card.abilities.as_slice())
        } else if let Some(face) = secondary.filter(|face| face.face_id == price.face_id) {
            (face.mana_cost, face.abilities.as_slice())
        } else {
            return Err(format!("{}: printed mana names a foreign face", card.id));
        };
        let mut ordinary_spells = abilities.iter().filter(|ability| ability.kind == artifacts::AbilityKind::Spell);
        let spell = ordinary_spells.next().ok_or_else(|| format!("{}: printed mana has no ordinary spell", card.id))?;
        if ordinary_spells.next().is_some() || mana != Some(price.ordinary)
            || !spell.costs.as_ref().is_some_and(|native| native.x_units == price.x_units
                && native.extended_mana.as_ref() == Some(&price.extended))
            || !printed_special_spells.insert(spell.id.as_str())
        {
            return Err(format!("{}: executable face price differs from the printed mana", card.id));
        }
        let wire = serde_json::to_value(spell).map_err(|error| error.to_string())?;
        let spell_wire_sha256 = projection::canonical_json_sha256(&wire, "")
            .map_err(|error| error.to_string())?;
        slots.push(ProjectionSourceSlot {
            key: format!("{}:printed-mana:{}", card.id, price.face_id),
            face_id: price.face_id.clone(),
            source_line: None,
            representation: ProjectionSlotRepresentation::PrintedSpecialMana {
                spell: spell.id.clone(),
                ordinary: price.ordinary,
                x_units: price.x_units,
                extended: price.extended.clone(),
                spell_wire_sha256,
            },
        });
    }
    let declared_price = |spell: &artifacts::AbilityDefinition| {
        let mut cost = spell.costs.clone();
        if printed_special_spells.contains(spell.id.as_str())
            && let Some(price) = &mut cost
        {
            price.extended_mana = None;
            if *price == artifacts::CostSpec::default() {
                return None;
            }
        }
        cost
    };
    let mut printed_x_claimed = false;

    for finding in findings {
        if finding.status != CardStatus::Lowered {
            return Err(format!(
                "{}: finding {} is not lowered ({:?})",
                card.id, finding.key, finding.status
            ));
        }
        let face_id = finding
            .face_id
            .as_deref()
            .ok_or_else(|| format!("{}: finding {} is missing face_id", card.id, finding.key))?;
        if finding.line == Some(0) {
            return Err(format!(
                "{}: finding {} has invalid zero source_line",
                card.id, finding.key
            ));
        }

        if schema_version == 6 && let Some([left, right]) = card.printed_room_faces()
            && finding.template_id.as_deref() == Some("shared_type_split_permanent")
        {
            let invalid = || format!("{}: Room marker differs from its checked source", card.id);
            if face_id != left || finding.line != Some(1) || finding.event != "intrinsic_ability"
                || finding.active_zone != "all" || finding.native_kind.is_some()
                || !finding.native_ops.is_empty() || !finding.effect_ops.is_empty()
                || !finding.keywords.is_empty() || !finding.handler_ids.is_empty()
                || finding.capabilities != ["permanent.shared_type_doors.lifecycle"]
                || finding.ability_id != format!("static:{left}:shared-type-doors")
                || finding.key != format!("{}:{}", card.id, finding.ability_id)
            {
                return Err(invalid());
            }
            let mut spell_wire_sha256 = [String::new(), String::new()];
            for ((face, programs), digest) in [left, right].into_iter()
                .zip([&ability_by_id, &secondary_by_id]).zip(&mut spell_wire_sha256)
            {
                let key = format!("{}:spell:{face}", card.id);
                let program = programs.get(key.as_str()).ok_or_else(invalid)?;
                if !represented_ids.insert(program.id.as_str()) {
                    return Err(invalid());
                }
                let raw = serde_json::to_value(program).map_err(|_| invalid())?;
                *digest = projection::canonical_json_sha256(&raw, "").map_err(|_| invalid())?;
            }
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: left.into(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::SharedRoomDoors { spell_wire_sha256 },
            });
            continue;
        }
        let on_secondary = secondary.is_some_and(|face| face_id == face.face_id);
        if !on_secondary && face_id != primary_face {
            return Err(format!("{}: finding {} names a foreign face", card.id, finding.key));
        }
        if finding.event == np_lowering::lowering::miracle::REVEAL {
            slots.push(np_lowering::lowering::miracle::reveal_source_slot(card, finding, findings, schema_version)?);
            continue;
        }
        let emitted_keywords = if on_secondary {
            &mut secondary_keywords
        } else {
            &mut emitted_keywords
        };
        let mut slot_keywords_set = BTreeSet::new();
        for kw_name in &finding.keywords {
            if let Some(keyword) = keyword_from_name(kw_name) {
                slot_keywords_set.insert(keyword);
            }
        }
        let slot_keywords: Vec<Keyword> = slot_keywords_set.into_iter().collect();

        let digest = |ability: &artifacts::AbilityDefinition| -> Result<String, String> {
            let raw = serde_json::to_value(ability).map_err(|error| error.to_string())?;
            projection::canonical_json_sha256(&raw, "").map_err(|error| error.to_string())
        };
        if schema_version == 6 && face_id == "front"
            && let Some((key, line, amount)) = &metadata.bargain_reduction
            && finding.key == *key && finding.line == Some(*line)
            && finding.ability_id == format!("static:front:n{line}")
            && finding.event == "cast.cost.modify" && finding.active_zone == "all"
            && finding.template_id.as_deref() == Some("linked-declared-cost-generic-reduction-v1")
            && finding.native_kind.is_none() && finding.native_ops.is_empty()
            && finding.keywords.is_empty() && finding.qualified_keyword_tags.is_empty()
            && finding.effect_ops.is_empty()
            && finding.handler_ids == ["modification.cast-cost.declared-instance.v1"]
            && finding.capabilities == ["casting.additional_cost.bargain",
                "casting.additional_cost.declared_instance", "casting.cost.self_public_reduction"]
            && let Some(spell) = ability_by_id.get(implicit_spell_id.as_str())
            && spell.costs.as_ref().and_then(|price| price.bargain.as_ref())
                .is_some_and(|price| price.generic_reduction == *amount)
        {
            slots.push(ProjectionSourceSlot {
                key: key.clone(), face_id: face_id.into(), source_line: Some(*line),
                representation: ProjectionSlotRepresentation::BargainPriceReduction {
                    spell_wire_sha256: digest(spell)?,
                },
            });
            continue;
        }
        if schema_version == 6 && face_id == "front"
            && let Some((key, line, price)) = &metadata.authored_spell_price
            && finding.key == *key && finding.line == Some(*line)
            && finding.event == "cast.cost" && finding.active_zone == "all"
            && finding.native_ops.is_empty() && finding.effect_ops.is_empty() && finding.keywords.is_empty()
            && if price.kicker_object.is_some() {
                finding.native_kind.is_none()
                    && finding.template_id.as_deref() == Some("single-fixed-nonmana-kicker-v1")
                    && finding.handler_ids == ["casting.kicker.fixed-nonmana.v1"]
            } else if price.kicker.is_some() {
                finding.native_kind.is_none()
                    && finding.template_id.as_deref() == Some("single-fixed-mana-kicker-v1")
                    && finding.handler_ids == ["casting.kicker.fixed-mana.v1"]
                    && finding.capabilities == ["casting.kicker.fixed_mana"]
            } else if price.bargain.is_some() {
                finding.native_kind.as_deref() == Some("bargain")
                    && finding.template_id.as_deref() == Some("printed-bargain-declaration-v1")
                    && finding.handler_ids == ["casting.bargain.optional-sacrifice.v1"]
                    && finding.capabilities == ["casting.additional_cost.bargain"]
            } else {
                finding.native_kind.is_none()
            }
            && let Some(spell) = ability_by_id.get(implicit_spell_id.as_str())
            && declared_price(spell).as_ref() == Some(price)
        {
            if price.kicker.is_some() {
                let mut result = card.abilities.iter().filter(|ability|
                    projection::is_kicked_targeted_entry_result(ability));
                if let Some(result_ability) = result.next()
                    && (result.next().is_some()
                        || !findings.iter().any(|source| {
                            let Some(result_line) = source.line else { return false; };
                            source.key == result_ability.id && result_line > *line
                                && source.ability_id == format!("trigger:front:n{result_line}")
                                && source.face_id.as_deref() == Some(face_id)
                                && source.active_zone == "battlefield"
                                && source.event == "permanent.enter.self"
                                && source.template_id.as_deref() == Some("fixed-kicked-entry-trigger-v1")
                                && source.native_kind.as_deref() == Some("triggered")
                                && source.handler_ids.is_empty()
                                && source.capabilities.iter().any(|cap|
                                    cap == "trigger.entry.fixed_kicked_result")
                                && match result_ability.instructions.as_slice() {
                                    [artifacts::Operation::SetTargetBasicLandType { .. }] =>
                                        source.effect_ops == ["apply_source_characteristics_until_end_of_turn"]
                                            && source.native_ops == ["set_target_basic_land_type"],
                                    [artifacts::Operation::ReanimateWithFollowup { .. }] =>
                                        source.effect_ops == ["reanimate"]
                                            && source.native_ops == ["reanimate_with_followup"],
                                    _ => false,
                                }
                        }))
                {
                    return Err(format!("{}: targeted kicked entry lacks its audited result source", card.id));
                }
            }
            slots.push(ProjectionSourceSlot {
                key: key.clone(), face_id: face_id.to_owned(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::AuthoredSpellPrice {
                    ability: spell.id.clone(), price: price.clone(), spell_wire_sha256: digest(spell)?,
                },
            });
            continue;
        }
        if schema_version == 6 && face_id == "front"
            && let Some((key, line, price)) = &metadata.multikicker_price
            && finding.key == *key && finding.line == Some(*line)
            && finding.event == "cast.cost" && finding.active_zone == "all"
            && finding.native_kind.is_none() && finding.native_ops.is_empty()
            && finding.keywords.is_empty() && finding.effect_ops.is_empty()
            && finding.capabilities == ["casting.multikicker.fixed_mana"]
            && finding.handler_ids == ["casting.multikicker.fixed-mana.v1"]
            && let Some(spell) = ability_by_id.get(implicit_spell_id.as_str())
        {
            slots.push(ProjectionSourceSlot {
                key: key.clone(), face_id: face_id.to_owned(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::RepeatableCastPrice {
                    ability: spell.id.clone(), price: *price, spell_wire_sha256: digest(spell)?,
                },
            });
            continue;
        }
        if schema_version == 6 && face_id == "front"
            && let Some((key, line, keyword, price)) = &metadata.keyword_cast_price
            && finding.key == *key && finding.line == Some(*line)
            && finding.event == "cast.cost" && finding.active_zone == "all"
            && finding.native_kind.is_none() && finding.native_ops.is_empty()
            && finding.effect_ops.is_empty() && finding.keywords.is_empty()
        {
            use projection::KeywordCastPrice;
            let invalid = || format!("{}: keyword cast price differs from the lowered source", card.id);
            let spell = ability_by_id.get(implicit_spell_id.as_str()).ok_or_else(invalid)?;
            let [addon] = price.addons.as_slice() else { return Err(invalid()); };
            let (handler, caps): (&str, &[&str]) = match keyword {
                KeywordCastPrice::Replicate => ("casting.replicate.fixed-mana.v1",
                    &["casting.additional_cost.replicate_fixed_mana"]),
                KeywordCastPrice::Offspring => ("casting.additional.paid-entry-copy.v1",
                    &["casting.additional.paid_entry_copy"]),
                KeywordCastPrice::Squad => ("casting.additional.paid-entry-copy.v1",
                    &["casting.additional.paid_entry_copy", "casting.additional.squad_fixed_mana"]),
            };
            if declared_price(spell).as_ref() != Some(price) || finding.handler_ids != [handler]
                || finding.capabilities.iter().map(String::as_str).ne(caps.iter().copied())
            {
                return Err(invalid());
            }
            let entry_wire_sha256 = if *keyword == KeywordCastPrice::Replicate {
                None
            } else {
                let trigger = format!("{}:trigger:front:n{line}", card.id);
                Some(digest(ability_by_id.get(trigger.as_str()).ok_or_else(invalid)?)?)
            };
            slots.push(ProjectionSourceSlot {
                key: key.clone(), face_id: face_id.to_owned(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::KeywordCastPrice {
                    keyword: *keyword, price: addon.mana, spell_wire_sha256: digest(spell)?, entry_wire_sha256,
                },
            });
            continue;
        }
        if schema_version == 6 && face_id == "front" && !card.legendary
            && let Some((key, line, partner)) = &metadata.nonlegendary_partner
            && finding.key == *key && finding.line == Some(*line)
            && finding.event == "game.setup" && finding.active_zone == "all"
            && finding.native_kind.is_none() && finding.effect_ops.is_empty()
            && finding.handler_ids == ["ability.static.partner-with.v1"]
        {
            let companion = format!("{}:trigger:front:n{line}", card.id);
            let trigger = ability_by_id.get(companion.as_str()).ok_or_else(||
                format!("{}: partner-with has no matching entry search", card.id))?;
            slots.push(ProjectionSourceSlot {
                key: key.clone(), face_id: face_id.to_owned(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::NonlegendaryPartnerWith {
                    companion, partner: partner.clone(), wire_sha256: digest(trigger)?,
                },
            });
            continue;
        }
        if schema_version == 6 && face_id == "front" && finding.line.is_some()
            && finding.native_kind.as_deref() == Some("triggered")
            && finding.event == "permanent.enter.self" && finding.active_zone == "battlefield"
            && finding.capabilities.iter().any(|cap| cap == "keyword.squad.fixed_mana_and_discard")
            && finding.handler_ids.is_empty() && finding.native_ops == ["create_token_copy"]
            && finding.key == format!("{}:{}", card.id, finding.ability_id)
            && let Some(entry) = ability_by_id.get(finding.key.as_str())
            && let Some(spell) = ability_by_id.get(implicit_spell_id.as_str())
        {
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.to_owned(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::DiscardSquadPrice {
                    wire_sha256: digest(entry)?, spell_wire_sha256: digest(spell)?,
                },
            });
            represented_ids.insert(entry.id.as_str());
            continue;
        }

        if schema_version == 6 && card.layout == artifacts::CardLayout::Single && !card.token
            && face_id == "front" && let Some(line) = finding.line
            && finding.key == format!("{}:{}", card.id, finding.ability_id)
            && finding.keywords.is_empty() && finding.qualified_keyword_tags.is_empty()
            && let Some(spell) = ability_by_id.get(implicit_spell_id.as_str())
        {
            if finding.template_id.as_deref() == Some("ordinary-conspire-v1")
                && finding.event == "cast.cost" && finding.active_zone == "all"
                && finding.native_kind.as_deref() == Some("conspire_cost")
                && finding.handler_ids == ["casting.conspire.fixed-tap.v1"]
                && finding.capabilities == ["casting.additional_cost.conspire_fixed_tap"]
                && finding.native_ops.is_empty() && finding.effect_ops.is_empty()
                && finding.ability_id == format!("static:front:n{line}")
                && projection::conspire_instance_matches(spell, line)
            {
                slots.push(ProjectionSourceSlot {
                    key: finding.key.clone(), face_id: face_id.into(), source_line: Some(line),
                    representation: ProjectionSlotRepresentation::ConspireCost {
                        spell_wire_sha256: digest(spell)?,
                    },
                });
                continue;
            }
            if finding.template_id.as_deref() == Some("gift-permanent-etb-conditional-v1")
                && finding.event == "permanent.enter.self" && finding.active_zone == "battlefield"
                && finding.native_kind.as_deref() == Some("triggered")
                && finding.handler_ids.is_empty()
                && finding.capabilities == ["casting.additional_cost.gift_card_spell", "token.creation.fixed_definition"]
                && finding.native_ops == ["create_promised_token"] && finding.effect_ops == ["create_token"]
                && finding.ability_id == format!("trigger:front:n{line}")
                && let Some(entry) = ability_by_id.get(finding.key.as_str())
                && projection::permanent_gift_pair(entry, spell)
                && represented_ids.insert(entry.id.as_str())
            {
                slots.push(ProjectionSourceSlot {
                    key: finding.key.clone(), face_id: face_id.into(), source_line: Some(line),
                    representation: ProjectionSlotRepresentation::PermanentGiftPrice {
                        wire_sha256: digest(entry)?, spell_wire_sha256: digest(spell)?,
                    },
                });
                continue;
            }
        }

        if let Some(composition) = checked_static_composition(finding)
            && (composition != projection::StaticComposition::ReadAheadLore
                || ability_by_id.contains_key(format!("{}:intrinsic-lore", finding.key).as_str()))
        {
            let invalid = || format!("{}: static composition differs from checked source {}", card.id, finding.key);
            let line = finding.line.ok_or_else(invalid)?;
            if finding.ability_id != format!("static:front:n{line}") {
                return Err(invalid());
            }
            let members = projection::static_composition_members(
                card, &finding.key, face_id, line, composition, schema_version,
            ).ok_or_else(invalid)?;
            let wire_sha256 = members.iter().copied().map(digest)
                .collect::<Result<Vec<_>, _>>()?;
            if members.into_iter().any(|ability| !represented_ids.insert(ability.id.as_str())) {
                return Err(invalid());
            }
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.to_owned(), source_line: Some(line),
                representation: ProjectionSlotRepresentation::StaticComposition { composition, wire_sha256 },
            });
            continue;
        }

        // One exact entry source binds the implicit spell's printed X. Further
        // X consumers retain their own ordinary ability slots and wire digests.
        if !printed_x_claimed
            && let Some((oracle_id, printed_mana, x_units)) = &metadata.printed_front_x
            && oracle_id == &card.id && face_id == "front"
            && finding.key == format!("{}:{}", card.id, finding.ability_id)
            && ((finding.native_kind.as_deref() == Some("entry")
                && finding.event == "zone.change" && finding.active_zone == "all"
                && finding.keywords.is_empty() && finding.effect_ops.is_empty()
                && ((finding.template_id.as_deref() == Some("dynamic-self-entry-counter-v1")
                    && finding.handler_ids == ["replacement.zone.dynamic-self-entry-counter.v1"]
                    && (finding.capabilities == ["counter.producer.dynamic_self_entry"]
                        || finding.capabilities == ["casting.payment.mana_unit_counts", "counter.producer.dynamic_self_entry"]
                        || ravenous_printed_x_entry(card, finding)))
                    || (finding.template_id.as_deref() == Some("sunburst-cast-entry-counter-v1")
                        && finding.handler_ids == ["replacement.zone.sunburst.v1"]
                        && finding.capabilities == ["counter.producer.sunburst"])))
                || (finding.native_kind.as_deref() == Some("triggered")
                    && finding.event == "permanent.enter.self" && finding.active_zone == "battlefield"
                    && finding.handler_ids.is_empty() && finding.keywords.is_empty()
                    && finding.capabilities.iter().any(|cap| cap == "quantity_expression.source_entry_x")
                    && ((finding.effect_ops == ["damage"] && finding.native_ops == ["damage_amount"])
                        || (finding.effect_ops == ["place_counters"]
                            && finding.native_ops == ["counter_enchanted_permanent_by_entry_x"])
                        || (finding.effect_ops == ["draw"] && finding.native_ops == ["draw_amount"])
                        || (finding.effect_ops == ["create_token"]
                            && (finding.native_ops == ["create_token_amount"]
                                || finding.native_ops == ["create_token_dynamic_p_t"]))
                        || (finding.effect_ops == ["create_token_batch"]
                            && finding.native_ops == ["entry_x_token_cohort"]
                            && finding.template_id.as_deref() == Some("entry-x-token-definition-batch-v1")
                            && ["quantity_expression.declared_effect_amount", "token.creation.fixed_definition",
                                "trigger.event.normalized_zone_change", "trigger.placement.apnap"]
                                .into_iter().all(|required| finding.capabilities.iter().any(|cap| cap == required)))
                        || (finding.effect_ops == ["fixed_impulse_access"] && finding.native_ops == ["library"])
                        || (finding.effect_ops == ["modify_all_matching_permanents_until_end_of_turn"]
                            && finding.native_ops == ["modify_selection_dynamic"]))))
            && let Some(entry) = ability_by_id.get(finding.key.as_str())
            && let Some(spell) = ability_by_id.get(implicit_spell_id.as_str())
        {
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(),
                face_id: face_id.to_owned(),
                source_line: finding.line,
                representation: ProjectionSlotRepresentation::PrintedXEntry {
                    printed_mana: *printed_mana,
                    x_units: *x_units,
                    wire_sha256: digest(entry)?,
                    spell_wire_sha256: digest(spell)?,
                },
            });
            represented_ids.insert(entry.id.as_str());
            printed_x_claimed = true;
            continue;
        }
        let key = finding.key.as_str();
        if secondary.is_some() && (if on_secondary {
            ability_by_id.contains_key(key)
        } else {
            secondary_by_id.contains_key(key)
        }) {
            return Err(format!("{}: finding {key} crosses its native face", card.id));
        }
        let owned = if on_secondary { &secondary_by_id } else { &ability_by_id };
        if let Some(ability) = owned.get(key) {
            if finding.native_kind.as_deref() != Some(ability.kind.kind_name()) {
                return Err(format!("{}: finding {key} has a different native kind", card.id));
            }
            let raw_ability = serde_json::to_value(ability).map_err(|error| {
                format!(
                    "{}: failed to serialize ability {}: {error}",
                    card.id, ability.id
                )
            })?;
            let wire_sha256 = projection::canonical_json_sha256(&raw_ability, "")
                .map_err(|error| format!("{}: {error}", card.id))?;
            let cycling = projection::is_cycling_ability(ability);
            let has_scry = projection::ability_has_scry(ability)
                .map_err(|error| format!("{}: {error}", card.id))?;
            let scry = has_scry
                && finding
                    .keywords
                    .iter()
                    .any(|kw| kw.trim().eq_ignore_ascii_case("scry"));
            represented_ids.insert(ability.id.as_str());
            emitted_keywords.extend(slot_keywords.iter().copied());
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(),
                face_id: face_id.to_owned(),
                source_line: finding.line,
                representation: ProjectionSlotRepresentation::Ability {
                    keywords: slot_keywords,
                    equip: false,
                    scry,
                    cycling,
                    wire_sha256,
                },
            });
        } else if let Some(proof) = metadata.token_trigger.as_ref()
            && finding.key == proof.key && on_secondary
            && finding.key == format!("{}:{}", card.id, finding.ability_id)
            && finding.native_kind.as_deref() == Some("triggered")
            && finding.template_id.as_deref() == Some("fixed-keyword-firebending-event-effect-v1")
            && finding.event == "creature.attacks" && finding.active_zone == "battlefield"
            && finding.native_ops == ["add_mana"] && finding.effect_ops == ["mana"]
            && finding.keywords.is_empty()
        {
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.into(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::TokenGrantedTrigger {
                    parent: proof.parent.clone(), token: proof.token.clone(),
                    amount: proof.amount, wire_sha256: proof.wire_sha256.clone(),
                },
            });
        } else if let Some(proof) = metadata.derivative_abilities.iter().find(|proof|
            proof.key == finding.key && proof.face == face_id && Some(proof.line) == finding.line)
            && finding.keywords.is_empty() && finding.qualified_keyword_tags.is_empty()
            && finding.native_kind.as_deref() == Some(match proof.child {
                DerivativeAbilityKind::Triggered => "triggered",
                DerivativeAbilityKind::SacrificeMana => "token_granted_activated",
                DerivativeAbilityKind::EquipmentStatic | DerivativeAbilityKind::EquipmentEquip
                    | DerivativeAbilityKind::EquipmentAttack | DerivativeAbilityKind::EquipmentEquipAfterAttack =>
                    "equipment_token_child",
                DerivativeAbilityKind::RoleModifier | DerivativeAbilityKind::RoleDeparture =>
                    "role_token_modifier",
            })
        {
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.into(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::DerivativeAbility {
                    parent: proof.parent.clone(), token: proof.token.clone(), child: proof.child,
                    wire_sha256: proof.wire_sha256.clone(),
                },
            });
        } else if finding.native_kind.as_deref() == Some("granted_equipment_static_component") {
            let failure = || format!("{}: no exact Aura Equipment grant for {}", card.id, finding.key);
            let line = finding.line.ok_or_else(failure)?;
            let child_id = format!("static:granted:{face_id}:n{line}");
            let parent_id = format!("static:{face_id}:n{line}");
            let parent_key = format!("{}:{parent_id}", card.id);
            let parent = owned.get(parent_key.as_str()).ok_or_else(failure)?;
            let modifier = projection::enchanted_equipment_static_modifier(
                card, parent, face_id, line, schema_version,
            ).ok_or_else(failure)?;
            if finding.ability_id != child_id || finding.key != format!("{}:{child_id}", card.id)
                || finding.event != "characteristics.evaluate" || finding.active_zone != "battlefield"
                || finding.template_id.as_deref() != Some("continuous-attached-fixed-characteristics-v1")
                || finding.handler_ids != ["continuous.attached.fixed-characteristics.v1"]
                || !finding.effect_ops.is_empty() || !finding.native_ops.is_empty()
                || !finding.keywords.is_empty() || !finding.qualified_keyword_tags.is_empty()
                || !["continuous.ability.static_characteristic_grant", "continuous.attached.fixed_characteristics"]
                    .iter().all(|required| finding.capabilities.iter().any(|cap| cap == *required))
                || !findings.iter().any(|source| {
                    source.key == parent_key && source.ability_id == parent_id
                        && source.face_id == finding.face_id && source.line == finding.line
                        && source.native_kind.as_deref() == Some(parent.kind.kind_name())
                        && source.template_id.as_deref() == Some("continuous-public-conditional-typed-grant-v1")
                        && source.event == "characteristics.evaluate" && source.active_zone == "battlefield"
                        && source.handler_ids == ["continuous.characteristics.fixed-public-state.v2"]
                        && source.effect_ops.is_empty()
                        && ["continuous.ability.fixed_public_state_grant", "continuous.ability.static_characteristic_grant",
                            "continuous.attached.fixed_characteristics", "continuous.characteristics.fixed_public_state"]
                            .iter().all(|required| source.capabilities.iter().any(|cap| cap == *required))
                })
            {
                return Err(failure());
            }
            let raw = serde_json::to_value(modifier).map_err(|_| failure())?;
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.to_owned(), source_line: Some(line),
                representation: ProjectionSlotRepresentation::EnchantedEquipmentStatic {
                    parent: parent_key,
                    wire_sha256: projection::canonical_json_sha256(&raw, "").map_err(|_| failure())?,
                },
            });
        } else if finding.native_kind.as_deref() == Some("spell_granted_bounce_activation") {
            let fail = || format!("{}: no exact temporary bounce grant for {}", card.id, finding.key);
            let parent = ability_by_id.get(implicit_spell_id.as_str()).ok_or_else(fail)?;
            let child = artifacts::temporary_activation::bound_bounce(parent).ok_or_else(fail)?;
            let line = finding.line.ok_or_else(fail)?;
            let local = format!("ability:granted:front:n{line}");
            if schema_version != 6 || card.layout != artifacts::CardLayout::Single || face_id != "front"
                || finding.ability_id != local || finding.key != child.id
                || finding.key != format!("{}:{local}", card.id)
                || finding.event != "activate" || finding.active_zone != "battlefield"
                || finding.capabilities != ["permanent.return.owner_hand",
                    "target.permanent.characteristic_predicate", "target.revalidate_resolution"]
                || !finding.handler_ids.is_empty() || finding.effect_ops != ["bounce"]
                || !finding.keywords.is_empty()
                || !findings.iter().any(|source| source.key == parent.id
                    && source.native_kind.as_deref() == Some("spell")
                    && source.event == "resolve" && source.active_zone == "stack"
                    && source.face_id == finding.face_id && source.line == Some(line))
            { return Err(fail()); }
            let wire = serde_json::to_value(&parent.instructions[0]).map_err(|_| fail())?;
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.to_owned(), source_line: Some(line),
                representation: ProjectionSlotRepresentation::SpellGrantedBounceActivation {
                    parent: parent.id.clone(),
                    wire_sha256: projection::canonical_json_sha256(&wire, "").map_err(|_| fail())?,
                },
            });
        } else if finding.native_kind.as_deref() == Some("spell_granted_land_mana") {
            let fail = || format!("{}: no exact temporary land mana grant for {}", card.id, finding.key);
            let parent = ability_by_id.get(implicit_spell_id.as_str()).ok_or_else(fail)?;
            let line = finding.line.ok_or_else(fail)?;
            let local = format!("ability:granted:front:n{line}");
            let [operation @ artifacts::Operation::GrantTemporaryLandMana { .. }] = parent.instructions.as_slice()
                else { return Err(fail()); };
            if schema_version != 6 || card.layout != artifacts::CardLayout::Single || face_id != "front"
                || finding.ability_id != local || finding.key != format!("{}:{local}", card.id)
                || finding.event != "activate" || finding.active_zone != "battlefield"
                || finding.capabilities != ["mana.activated.fixed_output", "mana.activated.restricted_fixed_output"]
                || finding.handler_ids != ["ability.activated.mana.fixed-output.v1", "activation.catalog.pinned.v1"]
                || !finding.effect_ops.is_empty() || !finding.keywords.is_empty()
                || !findings.iter().any(|source| source.key == parent.id
                    && source.native_kind.as_deref() == Some("spell")
                    && source.event == "resolve" && source.active_zone == "stack"
                    && source.face_id == finding.face_id && source.line == finding.line)
            {
                return Err(fail());
            }
            let raw = serde_json::to_value(operation).map_err(|_| fail())?;
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.to_owned(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::SpellGrantedLandMana {
                    parent: parent.id.clone(),
                    wire_sha256: projection::canonical_json_sha256(&raw, "").map_err(|_| fail())?,
                },
            });
        } else if finding.native_kind.as_deref() == Some("spell_granted_triggered") {
            let fail = || format!("{}: no exact embedded spell trigger for {}", card.id, finding.key);
            let parent = ability_by_id.get(implicit_spell_id.as_str()).ok_or_else(fail)?;
            let Some((index, grant @ artifacts::GrantedAbility::Triggered {
                ability_id, event, body: Some(body), ..
            })) = projection::granted_spell_trigger(parent) else { return Err(fail()) };
            let line = finding.line.ok_or_else(fail)?;
            if schema_version != 6 || face_id != primary_face || (index == 0 && face_id != "front")
                || *ability_id != format!("trigger:{face_id}:n{line}:granted")
                || finding.key != format!("{}:{ability_id}", card.id)
                || finding.ability_id != *ability_id || body.id != *ability_id
                || finding.event != *event || finding.active_zone != "battlefield"
                || !finding.keywords.is_empty() || !finding.qualified_keyword_tags.is_empty()
                || !findings.iter().any(|source| source.key == parent.id
                    && source.native_kind.as_deref() == Some("spell")
                    && source.event == "resolve" && source.active_zone == "stack"
                    && source.face_id == finding.face_id && source.line == finding.line)
            {
                return Err(fail());
            }
            let raw = serde_json::to_value(grant).map_err(|_| fail())?;
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.to_owned(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::SpellGrantedTrigger {
                    parent: parent.id.clone(),
                    wire_sha256: projection::canonical_json_sha256(&raw, "").map_err(|_| fail())?,
                },
            });
        } else if on_secondary && schema_version == 6
            && secondary.and_then(|face| face.aura_enchant.as_ref())
                .is_some_and(|aura| aura.ability == finding.key)
            && projection::secondary_permanent_spell(card).is_some()
            && finding.line.is_some_and(|line| finding.ability_id == format!("static:{face_id}:n{line}"))
            && finding.key == format!("{}:{}", card.id, finding.ability_id)
            && finding.template_id.as_deref() == Some("printed-keyword-list-v1")
            && finding.event == "continuous" && finding.active_zone == "battlefield"
            && finding.native_kind.is_none() && finding.native_ops.is_empty() && finding.effect_ops.is_empty()
            && finding.keywords.is_empty() && finding.qualified_keyword_tags.is_empty()
            && finding.handler_ids == ["ability.static.enchant.v1"]
            && finding.capabilities == ["attachment.aura.simple_object"]
        {
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.into(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::AuraEnchant,
            });
        } else if !on_secondary && card
            .aura_enchant
            .as_ref()
            .is_some_and(|aura| aura.ability == finding.key)
        {
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(),
                face_id: face_id.to_owned(),
                source_line: finding.line,
                representation: ProjectionSlotRepresentation::AuraEnchant,
            });
        } else if equip_sources.contains(finding.key.as_str()) {
            if !equip_emitted.insert(finding.key.as_str()) {
                return Err(format!("{}: duplicate printed Equip source", card.id));
            }
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(),
                face_id: face_id.to_owned(),
                source_line: finding.line,
                representation: ProjectionSlotRepresentation::PrintedKeywords {
                    keywords: Vec::new(),
                    equip: true,
                },
            });
        } else if !slot_keywords.is_empty() {
            emitted_keywords.extend(slot_keywords.iter().copied());
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(),
                face_id: face_id.to_owned(),
                source_line: finding.line,
                representation: ProjectionSlotRepresentation::PrintedKeywords {
                    keywords: slot_keywords,
                    equip: false,
                },
            });
        } else if schema_version == 6 && !card.token && face_id == "front"
            && finding.template_id.as_deref() == Some("printed-keyword-list-v1")
            && finding.native_kind.is_none() && finding.keywords.is_empty()
            && finding.effect_ops.is_empty() && finding.handler_ids.is_empty()
            && let Some((owner, band, keywords)) = leveler_slot_owner(card, &finding.key)
        {
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.to_owned(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::LevelerBandKeywords {
                    owner: owner.id.clone(), band, keywords: keywords.to_vec(), wire_sha256: digest(owner)?,
                },
            });
        } else if schema_version == 6 && !card.token && face_id == "front"
            && finding.template_id.as_deref() == Some("printed-keyword-list-v1")
            && finding.event == "continuous" && finding.active_zone == "battlefield"
            && finding.native_kind.is_none() && finding.keywords.is_empty()
            && finding.qualified_keyword_tags.is_empty() && finding.native_ops.is_empty()
            && finding.effect_ops.is_empty() && finding.handler_ids.is_empty()
            && finding.capabilities.iter().any(|capability|
                capability == "continuous.characteristics.station_symbols")
        {
            let fail = || format!("{}: inconsistent Station keyword source {}", card.id, finding.key);
            let line = finding.line.ok_or_else(fail)?;
            let (owner, owner_line, activation, activation_line, symbol) =
                projection::station_keyword_members(card, &finding.key, face_id, line, schema_version)
                    .ok_or_else(fail)?;
            let parent = findings.iter().any(|source|
                source.key == owner.id && source.face_id == finding.face_id
                    && source.line == Some(owner_line) && source.active_zone == "battlefield"
                    && source.event == "characteristics.evaluate"
                    && source.template_id.as_deref() == Some("station-symbol-scopes-v1")
                    && source.native_kind.as_deref() == Some("qualified_continuous")
                    && source.effect_ops.is_empty() && source.native_ops.is_empty()
                    && source.capabilities == ["continuous.characteristics.station_symbols"]
                    && source.handler_ids == ["continuous.characteristics.station-symbols.v1",
                        "ability.static.component-scope.v1"]);
            let producer = findings.iter().any(|source|
                source.key == activation.id && source.face_id == finding.face_id
                    && source.line == Some(activation_line) && source.active_zone == "battlefield"
                    && source.event == "activate"
                    && source.template_id.as_deref() == Some("ordinary-station-activation-v1")
                    && source.native_kind.as_deref() == Some("activated")
                    && source.effect_ops == ["station"] && source.native_ops == ["station"]
                    && source.capabilities == ["counter.producer.station"]
                    && source.handler_ids == ["ability.activated.station.v1", "activation.catalog.pinned.v1"]);
            let printed = metadata.station_keyword_lines.get(&line).is_some_and(|(threshold, keywords)|
                *threshold == symbol.minimum && keywords.len() == symbol.keywords.len()
                    && symbol.keywords.iter().all(|keyword| keywords.contains(keyword)));
            if finding.ability_id != format!("static:front:n{line}") || !parent || !producer || !printed {
                return Err(fail());
            }
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.to_owned(), source_line: Some(line),
                representation: ProjectionSlotRepresentation::StationSymbolKeywords {
                    owner: owner.id.clone(), minimum: symbol.minimum,
                    keywords: symbol.keywords.clone(), wire_sha256: digest(owner)?,
                },
            });
        } else if schema_version == 6 && !card.token && face_id == "front"
            && let Some(keyword) = printed_combat_keyword(finding)
        {
            let bad = || format!("{}: inconsistent printed combat keyword source {}", card.id, finding.key);
            let line = finding.line.ok_or_else(bad)?;
            if finding.ability_id != format!("static:front:n{line}")
                || finding.key != format!("{}:{}", card.id, finding.ability_id)
            {
                return Err(bad());
            }
            let child_id = format!("{}:{}", finding.key, keyword.suffix());
            let child = ability_by_id.get(child_id.as_str()).ok_or_else(bad)?;
            if !represented_ids.insert(child.id.as_str()) {
                return Err(bad());
            }
            let raw = serde_json::to_value(child).map_err(|_| bad())?;
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.to_owned(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::PrintedCombatTrigger {
                    keyword, wire_sha256: projection::canonical_json_sha256(&raw, "").map_err(|_| bad())?,
                },
            });
        } else if schema_version == 6 && !card.token
            && finding.active_zone == "all"
            && finding.keywords.is_empty() && finding.effect_ops.is_empty() && finding.native_ops.is_empty()
            && (matches!(finding.template_id.as_deref(),
                Some("continuous-query-power-toughness-definition-v1"
                    | "continuous-query-life-power-toughness-definition-v1"))
                || (face_id == "front" && matches!(finding.template_id.as_deref(),
                    Some("intrinsic-tapped-entry-color-composition-v1"
                        | "fixed-self-tapped-counter-entry-v2"
                        | "continuous-linked-opponent-characteristic-definition-v1"
                        | "continuous-opponent-chosen-color-definition-v1"))))
        {
            use artifacts::entry::EntryRule;
            let bad = || format!("{}: inconsistent derived static source {}", card.id, finding.key);
            let line = finding.line.ok_or_else(bad)?;
            if finding.ability_id != format!("static:{face_id}:n{line}")
                || finding.key != format!("{}:{}", card.id, finding.ability_id)
            {
                return Err(bad());
            }
            let definitions = if on_secondary { &secondary_by_id } else { &ability_by_id };
            let child = |suffix: &str| {
                definitions.get(format!("{}:{suffix}", finding.key).as_str()).copied()
            };
            let mut claim = |suffix: &str| -> Result<String, String> {
                let ab = child(suffix).ok_or_else(bad)?;
                if !represented_ids.insert(ab.id.as_str()) { return Err(bad()); }
                let raw = serde_json::to_value(ab).map_err(|_| bad())?;
                projection::canonical_json_sha256(&raw, "").map_err(|_| bad())
            };
            let representation = match finding.template_id.as_deref() {
                Some("intrinsic-tapped-entry-color-composition-v1")
                    if finding.event == "zone.change" && finding.native_kind.as_deref() == Some("entry")
                        && finding.capabilities == ["zone.entry.color_designation_composition",
                            "zone.entry.public_designation", "zone.entry.tapped_state"] =>
                {
                    let excluded = match &child("entry").ok_or_else(bad)?.kind {
                        artifacts::AbilityKind::Entry { rule: EntryRule::ChooseColor }
                            if finding.handler_ids == ["replacement.zone.entry-state.v1",
                                "replacement.zone.entry-designation.v1"] => None,
                        artifacts::AbilityKind::Entry { rule: EntryRule::ChooseColorExcluding { excluded } }
                            if finding.handler_ids == ["replacement.zone.entry-state.v1",
                                "replacement.zone.entry-color-exclusion.v2"] => Some(*excluded),
                        _ => return Err(bad()),
                    };
                    ProjectionSlotRepresentation::TappedColorEntry {
                        tapped_sha256: claim("tapped")?, color_sha256: claim("entry")?, excluded,
                    }
                }
                Some("fixed-self-tapped-counter-entry-v2")
                    if finding.event == "zone.change" && finding.native_kind.as_deref() == Some("entry")
                        && finding.capabilities == ["counter.placement.quantity_replacement",
                            "counter.producer.fixed_self_entry", "zone.entry.tapped_state"]
                        && finding.handler_ids == ["replacement.zone.self-tapped-counter-entry.v2"] =>
                {
                    let mana_line = line.checked_add(1).ok_or_else(bad)?;
                    let mana_ability = format!("ability:ab{mana_line}");
                    let mana_key = format!("{}:{mana_ability}", card.id);
                    if child("counters").is_some_and(|ability| matches!(ability.kind,
                        artifacts::AbilityKind::Entry { rule: EntryRule::Counters {
                            counter: artifacts::CounterKind::Time, amount: 1,
                        }}))
                    {
                        if card.layout != artifacts::CardLayout::Single || card.card_types != [CardType::Artifact]
                            || !child("tapped").is_some_and(|ability| matches!(ability.kind,
                                artifacts::AbilityKind::Entry { rule: EntryRule::Tapped }))
                            || !definitions.get(mana_key.as_str())
                                .is_some_and(|ability| projection::time_counter_mana(ability, schema_version))
                            || !findings.iter().any(|source| source.key == mana_key
                                && source.ability_id == mana_ability && source.face_id == finding.face_id
                                && source.line == Some(mana_line) && source.event == "activate"
                                && source.active_zone == "battlefield" && source.status == CardStatus::Lowered
                                && source.native_kind.as_deref() == Some("activated")
                                && source.template_id.as_deref() == Some("activated-mana-public-quantity-v1")
                                && source.handler_ids == ["ability.activated.mana.public-quantity.v1", "activation.catalog.pinned.v1"]
                                && source.capabilities == ["mana.production.public_quantity"]
                                && source.effect_ops.is_empty() && source.native_ops.is_empty())
                        {
                            return Err(bad());
                        }
                        ProjectionSlotRepresentation::TappedTimeEntry {
                            tapped_sha256: claim("tapped")?, counters_sha256: claim("counters")?,
                        }
                    } else {
                    if !findings.iter().any(|source| source.key == mana_key
                        && source.ability_id == mana_ability && source.face_id == finding.face_id
                        && source.line == Some(mana_line) && source.event == "activate"
                        && source.active_zone == "battlefield" && source.status == CardStatus::Lowered
                        && source.native_kind.as_deref() == Some("activated")
                        && source.template_id.as_deref() == Some("activated-mana-fixed-result-v2")
                        && source.handler_ids == ["ability.activated.mana.fixed-result.v2", "activation.catalog.pinned.v1"]
                        && source.capabilities == ["activation.source_counter_removal.fixed",
                            "mana.activated.counter_depletion_result", "mana.activated.fixed_output",
                            "mana.activated.fixed_result", "mana.activated.restricted_fixed_output"])
                    {
                        return Err(bad());
                    }
                    ProjectionSlotRepresentation::TappedDepletionEntry {
                        tapped_sha256: claim("tapped")?, counters_sha256: claim("counters")?,
                    }
                    }
                }
                Some("continuous-opponent-chosen-color-definition-v1")
                    if finding.event == "continuous" && finding.native_kind.as_deref() == Some("stat_definition")
                        && finding.handler_ids == ["ability.static.query-power-toughness-definition.v1"]
                        && finding.capabilities == ["continuous.characteristics.query_power_toughness_definition",
                            "quantity_expression.opponent_chosen_color_permanents", "zone.entry.public_designation"] =>
                {
                    use artifacts::quantity::OpponentCharacteristicMetric::PermanentsOfSourceChosenColor;
                    let prior = line.checked_sub(1).filter(|line| *line != 0).ok_or_else(bad)?;
                    let entry_id = format!("static:front:n{prior}");
                    let entry_key = format!("{}:{entry_id}", card.id);
                    if !definitions.get(entry_key.as_str()).is_some_and(|ability| matches!(ability.kind,
                            artifacts::AbilityKind::Entry { rule: EntryRule::ChooseColor }))
                        || !findings.iter().any(|source| source.key == entry_key && source.ability_id == entry_id
                            && source.face_id == finding.face_id && source.line == Some(prior)
                            && source.status == CardStatus::Lowered
                            && source.event == "zone.change" && source.active_zone == "all"
                            && source.native_kind.as_deref() == Some("entry")
                            && source.template_id.as_deref() == Some("intrinsic-entry-designation-v1")
                            && source.capabilities == ["zone.entry.public_designation"]
                            && source.handler_ids == ["replacement.zone.entry-designation.v1"]
                            && source.effect_ops.is_empty() && source.native_ops.is_empty())
                    {
                        return Err(bad());
                    }
                    for (suffix, axis) in [("power", artifacts::EffectiveStat::Power),
                        ("toughness", artifacts::EffectiveStat::Toughness)]
                    {
                        if !child(suffix).is_some_and(|ability|
                            projection::is_opponent_stat_definition(ability, axis, PermanentsOfSourceChosenColor))
                        {
                            return Err(bad());
                        }
                    }
                    ProjectionSlotRepresentation::OpponentDerivedStat {
                        metric: PermanentsOfSourceChosenColor,
                        power_sha256: claim("power")?, toughness_sha256: claim("toughness")?,
                    }
                }
                Some("continuous-query-life-power-toughness-definition-v1")
                    if finding.event == "continuous" && finding.native_kind.as_deref() == Some("stat_definition")
                        && finding.handler_ids == ["ability.static.query-power-toughness-definition.v1"]
                        && finding.capabilities == ["continuous.characteristics.query_power_toughness_definition",
                            "quantity_expression.current_player_value"] =>
                {
                    use artifacts::quantity::OpponentCharacteristicMetric::HalfHighestLifeRoundedUp;
                    let axes = [("power", artifacts::EffectiveStat::Power),
                        ("toughness", artifacts::EffectiveStat::Toughness)];
                    if axes.iter().all(|(suffix, axis)| child(suffix).is_some_and(|ability|
                        projection::is_opponent_stat_definition(ability, *axis, HalfHighestLifeRoundedUp)))
                    {
                        ProjectionSlotRepresentation::OpponentDerivedStat {
                            metric: HalfHighestLifeRoundedUp,
                            power_sha256: claim("power")?, toughness_sha256: claim("toughness")?,
                        }
                    } else if axes.iter().all(|(suffix, axis)| child(suffix).is_some_and(|ability|
                        projection::is_life_total_stat_definition(ability, *axis)))
                    {
                        ProjectionSlotRepresentation::DerivedStat {
                            power_sha256: Some(claim("power")?), toughness_sha256: Some(claim("toughness")?),
                        }
                    } else {
                        return Err(bad());
                    }
                }
                Some(template @ ("continuous-query-power-toughness-definition-v1"
                    | "continuous-linked-opponent-characteristic-definition-v1"))
                    if finding.event == "continuous" && finding.native_kind.as_deref() == Some("stat_definition")
                        && finding.handler_ids == ["ability.static.query-power-toughness-definition.v1"]
                        && finding.capabilities.iter().any(|c| c == "continuous.characteristics.query_power_toughness_definition") =>
                {
                    if template == "continuous-linked-opponent-characteristic-definition-v1" {
                        let prior = line.checked_sub(1).filter(|line| *line != 0).ok_or_else(bad)?;
                        let entry_key = format!("{}:static:front:n{prior}", card.id);
                        if finding.capabilities != ["continuous.characteristics.query_power_toughness_definition",
                            "zone.entry.public_designation"]
                            || !child("power").is_some_and(|ability| matches!(&ability.kind,
                                artifacts::AbilityKind::StatDefinition { definition }
                                    if matches!(definition.quantity.domain, artifacts::quantity::QueryDomain::LinkedOpponentDefinition(_))))
                            || !findings.iter().any(|source| source.key == entry_key
                                && source.ability_id == format!("static:front:n{prior}")
                                && source.template_id.as_deref() == Some("linked-entry-opponent-v1")
                                && source.face_id == finding.face_id && source.line == Some(prior)
                                && source.event == "zone.change" && source.active_zone == "all"
                                && source.native_kind.as_deref() == Some("entry")
                                && source.capabilities == ["zone.entry.public_designation"]
                                && source.handler_ids == ["replacement.zone.linked-entry-opponent.v1"])
                        {
                            return Err(bad());
                        }
                    }
                    ProjectionSlotRepresentation::DerivedStat {
                        power_sha256: child("power").map(|_| claim("power")).transpose()?,
                        toughness_sha256: child("toughness").map(|_| claim("toughness")).transpose()?,
                    }
                }
                _ => return Err(bad()),
            };
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.to_owned(), source_line: finding.line, representation,
            });
        } else if schema_version == 6 && !card.token
            && let Some(host) = cycling_companion(card, finding, findings)
            && ability_by_id.get(host).is_some_and(|ab| projection::is_cycling_ability(ab))
        {
            slots.push(ProjectionSourceSlot {
                key: finding.key.clone(), face_id: face_id.to_owned(), source_line: finding.line,
                representation: ProjectionSlotRepresentation::CyclingCatalog { ability: host.to_owned() },
            });
        } else if card.abilities.iter().any(|ability| {
            ability
                .costs
                .as_ref()
                .is_some_and(|cost| cost.kicker.is_some())
        }) {
            return Err(format!(
                "{}: kicker/CastCost source-slot synthesis requires lowering/mod.rs follow-up (finding {})",
                card.id, finding.key
            ));
        } else if finding.native_kind.as_deref() == Some("printed_keywords")
            && !finding.keywords.is_empty()
            && finding
                .keywords
                .iter()
                .all(|tag| is_pseudo_or_action_keyword_tag(tag))
        {
            // Pseudo-keyword or action tags (e.g. scry, mill, surveil) do not map to `Keyword`
            // enum variants and `source_slots` rejects empty `PrintedKeywords`.
            continue;
        } else {
            return Err(format!(
                "{}: unmapped lowered finding {} (native_kind={:?}, keywords={:?})",
                card.id, finding.key, finding.native_kind, finding.keywords
            ));
        }
    }

    if equip_sources != equip_emitted {
        return Err(format!("{}: ordinary Equip lacks its printed source slot", card.id));
    }

    // Delayed companions borrow the audited printed line, with independent wire digests.
    if schema_version == 6 {
        for child in &card.abilities {
            if !matches!(child.kind, artifacts::AbilityKind::Triggered {
                event: artifacts::TriggerEvent::DelayedBoundary,
            }) {
                continue;
            }
            let fail = || format!("{}: invalid delayed companion {}", card.id, child.id);
            let (parent_key, index) = child.id.rsplit_once(":delayed:").ok_or_else(fail)?;
            let source = findings.iter().find(|finding| finding.key == parent_key).ok_or_else(fail)?;
            let line = source.line.ok_or_else(fail)?;
            let source_bound_death = ability_by_id.get(parent_key).is_some_and(|parent|
                matches!(parent.instructions.as_slice(), [artifacts::Operation::ScheduleDelayedTrigger {
                    object_binding: Some(artifacts::instruction::DelayedObjectBinding::SmallOwnedDeathArrival), ..
                }]));
            if source_bound_death && source.event != "permanent.graveyard" {
                return Err(fail());
            }
            if child.is_created_group_sacrifice()
                && !matches!(source.event.as_str(), "creature.attacks" | "step.begin")
            {
                return Err(fail());
            }
            let linked_return = ability_by_id.get(parent_key).is_some_and(|parent| {
                let body = parent.instructions.as_slice();
                let body = if matches!(body, [artifacts::Operation::CreatePromisedToken { .. }, ..])
                    && parent.costs.as_ref().and_then(|cost| cost.gift)
                        .is_some_and(|gift| gift.kind == artifacts::cost::GiftKind::Fish)
                    && source.capabilities.iter().any(|cap| cap == "casting.additional_cost.gift_fish_counter_return")
                { &body[1..] } else { body };
                matches!(body, [
                    artifacts::Operation::LinkedExileSetup { subject: artifacts::instruction::LinkedExileSubject::DelayedBlinkSet { .. }, .. },
                    artifacts::Operation::ScheduleDelayedTrigger {
                        timing: artifacts::instruction::DelayedScheduleTiming::LinkedReturnNextEndStep
                            | artifacts::instruction::DelayedScheduleTiming::LinkedReturnNextCombat,
                        ability_id, bind_source: true, object_binding: None,
                    }
                ] if *ability_id == child.id)
                && matches!(child.instructions.as_slice(), [artifacts::Operation::ReturnDelayedLinkedCohort { .. }])
            }) && source.capabilities.iter().any(|capability| capability == "zone.linked_exile_return.fixed");
            let (zone, kind, expected_source) = match (source.event.as_str(), index, source.effect_ops.as_slice()) {
                ("resolve", "0", [op]) if op == "extra_turn"
                    && ["game.loss.effect","turn.extra.fixed_after_current","trigger.placement.apnap"]
                        .iter().all(|capability| source.capabilities.iter().any(|authored| authored == *capability))
                    && ability_by_id.get(parent_key).is_some_and(|parent|
                        matches!(parent.instructions.as_slice(), [
                            artifacts::Operation::ExtraTurnWithEndStepLoss { ability_id },
                        ] if ability_id == &child.id)
                            && child.instructions == [artifacts::Operation::LoseControllerAtGrantedEndStep]) =>
                    ("stack", "spell", "spell:front".to_owned()),
                ("resolve", "1", [exile, returned]) if linked_return
                    && exile == "linked_exile_return" && returned == exile =>
                    ("stack", "spell", "spell:front".to_owned()),
                ("activate", "1", [exile, returned]) if linked_return
                    && exile == "linked_exile_return" && returned == exile
                    && source.capabilities.iter().any(|capability| capability == "activation.source_zone_change.fixed") =>
                    ("battlefield", "activated", format!("ability:ab{line}")),
                ("step.begin", "0", [op]) if op == "populate"
                    && child.is_created_group_sacrifice()
                    && ability_by_id.get(parent_key).is_some_and(|parent| parent.is_combat_populate_cleanup()
                        && parent.created_group_sacrifice_companion().as_deref() == Some(child.id.as_str()))
                    && ["token.creation.fixed_copy", "continuous.resolution.fixed_keyword_zone_object",
                        "trigger.delayed.fixed_object_action"].into_iter().all(|required|
                            source.capabilities.iter().any(|cap| cap == required)) =>
                    ("battlefield", "triggered", format!("trigger:front:n{line}")),
                ("creature.attacks", "0", [op]) if op == "choose_attacking_token_destinations"
                    && child.is_created_group_sacrifice()
                    && source.template_id.as_deref() == Some("fixed-keyword-mobilize-event-effect-v1")
                    && source.capabilities.iter().any(|cap| cap == "trigger.keyword.mobilize.fixed") =>
                    ("battlefield", "triggered", format!("trigger:front:n{line}")),
                ("resolve", "0", [schedule]) if schedule == "delayed_trigger"
                    && source.capabilities.iter().any(|capability|
                        capability == "trigger.delayed.same_turn_creature_enchantment_draw")
                    && ability_by_id.get(parent_key).is_some_and(|parent|
                        matches!(parent.instructions.as_slice(), [artifacts::Operation::ScheduleDelayedTrigger {
                            timing: artifacts::instruction::DelayedScheduleTiming::SameTurnCreatureOrEnchantmentEntries,
                            ability_id, bind_source: false, object_binding: None,
                        }] if ability_id == &child.id)) =>
                    ("stack", "spell", "spell:front".to_owned()),
                ("resolve", "0", [schedule]) if schedule == "delayed_trigger"
                    && ability_by_id.get(parent_key).is_some_and(|parent|
                        matches!(parent.instructions.as_slice(), [artifacts::Operation::ScheduleDelayedTrigger {
                            timing: artifacts::instruction::DelayedScheduleTiming::SameTurnCreatureCasts,
                            ability_id, bind_source: false, object_binding: None,
                        }] if ability_id == &child.id)) =>
                    ("stack", "spell", "spell:front".to_owned()),
                ("resolve", "1", [_, schedule]) if schedule == "delayed_trigger" =>
                    ("stack", "spell", "spell:front".to_owned()),
                ("activate", "0", [schedule]) if schedule == "delayed_trigger"
                    && source.template_id.as_deref() == Some("fixed-next-cast-spell-copy-v1")
                    && source.handler_ids == ["activation.catalog.pinned.v1"]
                    && source.capabilities == ["activation.source_counter_removal.fixed",
                        "trigger.delayed.next_cast_spell_copy", "trigger.placement.apnap"]
                    && source.native_ops == ["schedule_delayed_trigger", "copy_stack_item"]
                    && ability_by_id.get(parent_key).is_some_and(|parent|
                        artifacts::cast_watch::charge_next_cast_copy_pair(parent, child)) =>
                    ("battlefield", "activated", format!("ability:ab{line}")),
                ("activate", "0", [schedule]) if schedule == "schedule_fixed_object_action" =>
                    ("battlefield", "activated", format!("ability:ab{line}")),
                ("permanent.graveyard.self", "0", [schedule]) if schedule == "schedule_fixed_object_action" =>
                    ("battlefield", "triggered", format!("trigger:front:n{line}")),
                ("permanent.graveyard", "0", [schedule]) if source_bound_death
                    && schedule == "schedule_fixed_object_action" && source.native_ops == ["schedule_delayed_trigger", "optional_controlled"]
                    && ["effect.choice.optional_fixed", "trigger.delayed.fixed_object_action",
                        "trigger.delayed.source_bound_graveyard_return"].into_iter()
                        .all(|proof| source.capabilities.iter().any(|capability| capability == proof)) =>
                    ("battlefield", "triggered", format!("trigger:front:n{line}")),
                ("permanent.graveyard", "0", [schedule]) if schedule == "schedule_fixed_object_action"
                    && ["trigger.delayed.fixed_object_action", "trigger.delayed.source_death_owner_hand",
                        "trigger.effect.fixed_event", "trigger.event.normalized_zone_change",
                        "trigger.event.qualified_zone_change", "trigger.placement.apnap"]
                        .into_iter().all(|proof| source.capabilities.iter().any(|cap| cap == proof))
                    && ability_by_id.get(parent_key).is_some_and(|parent| {
                        use artifacts::instruction::{DelayedFixedObjectAction as Action,
                            DelayedObjectBinding as Binding, DelayedScheduleTiming as Timing};
                        matches!(&parent.kind, artifacts::AbilityKind::Triggered { event }
                            if event.is_observed_death_owner_hand())
                            && matches!(parent.instructions.as_slice(), [artifacts::Operation::ScheduleDelayedTrigger {
                                timing: Timing::NextEndStep, ability_id, bind_source: false,
                                object_binding: Some(Binding::ObservedCreatureDeathArrival),
                            }] if ability_id == &child.id)
                            && matches!(child.instructions.as_slice(), [artifacts::Operation::ApplyDelayedReferredObject {
                                action: Action::ReturnDeathArrivalToOwnerHand,
                            }])
                    }) => ("battlefield", "triggered", format!("trigger:front:n{line}")),
                ("damage.dealt.self", "0", [op]) if op == "delayed_trigger"
                    && source.template_id.as_deref() == Some("fixed-typed-effect-source-combat-damage-player-trigger-v1")
                    && ["trigger.delayed.next_cast_spell_copy", "trigger.effect.fixed_event",
                        "trigger.event.normalized_damage", "trigger.placement.apnap"].into_iter()
                        .all(|proof| source.capabilities.iter().any(|capability| capability == proof))
                    && ability_by_id.get(parent_key).is_some_and(|parent|
                        exact_triggered_delayed_pair(parent, child, false)) =>
                    ("battlefield", "triggered", format!("trigger:front:n{line}")),
                ("creature.dies", "0", [op]) if op == "reanimate"
                    && card.has_type(CardType::Artifact)
                    && card.subtypes.iter().any(|subtype| subtype.eq_ignore_ascii_case("equipment"))
                    && source.template_id.as_deref() == Some("fixed-typed-effect-public-zone-trigger-v1")
                    && ["attachment.reference.current_or_lki", "trigger.delayed.fixed_object_action",
                        "trigger.effect.fixed_event", "trigger.event.normalized_zone_change", "trigger.placement.apnap",
                        "zone.change.destination_replacement", "zone.composition.destination_result",
                        "zone.return.equipped_death_owner_next_end_step"].into_iter()
                        .all(|proof| source.capabilities.iter().any(|capability| capability == proof))
                    && ability_by_id.get(parent_key).is_some_and(|parent|
                        exact_triggered_delayed_pair(parent, child, true)) =>
                    ("battlefield", "triggered", format!("trigger:front:n{line}")),
                (event, "0", [schedule]) if schedule == "delayed_trigger"
                    && source.native_ops == ["schedule_delayed_trigger", "copy_stack_item"]
                    && ["counter.producer.saga_lore", "trigger.delayed.next_cast_spell_copy", "trigger.placement.apnap"]
                        .into_iter().all(|required| source.capabilities.iter().any(|cap| cap == required))
                    && ability_by_id.get(parent_key).is_some_and(|parent|
                        artifacts::cast_watch::saga_next_cast_copy_pair(parent, child)
                            .is_some_and(|chapter| event == format!("saga.chapter.{chapter}")
                                && source.template_id.as_deref() == Some(format!("ordinary-saga-chapter-{chapter}-v1").as_str()))) =>
                    ("battlefield", "triggered", format!("trigger:front:n{line}")),
                (event, "0", [schedule]) if event.starts_with("saga.chapter.") && schedule == "delayed_trigger"
                    && ability_by_id.get(parent_key).is_some_and(|parent| {
                        use artifacts::instruction::DelayedScheduleTiming;
                        let [
                            artifacts::Operation::ScheduleDelayedTrigger { timing: DelayedScheduleTiming::SagaCastRider { rider }, .. }
                        ] = parent.instructions.as_slice() else { return false; };
                        let Ok(chapter) = event["saga.chapter.".len()..].parse::<u8>() else { return false; };
                        rider.matches_pair(parent, child) && rider.valid_chapter(chapter)
                            && source.template_id.as_deref() == Some(format!("ordinary-saga-chapter-{chapter}-v1").as_str())
                            && source.capabilities.iter().any(|capability| capability == rider.capability())
                    }) => {
                        let chapter = &event["saga.chapter.".len()..];
                        let base = format!("trigger:front:n{line}");
                        let exact = if source.ability_id == format!("{base}:chapter:{chapter}") {
                            source.ability_id.clone()
                        } else { base };
                        ("battlefield", "triggered", exact)
                    }
                ("permanent.enter.self", "0", [schedule]) if schedule == "delayed_trigger" =>
                    ("battlefield", "triggered", format!("trigger:front:n{line}")),
                ("card.discarded.opponent_effect.self", "1", [life, schedule])
                    if life == "life" && schedule == "schedule_fixed_object_action" =>
                    ("public_discard_destination", "triggered", format!("trigger:front:n{line}")),
                _ => return Err(fail()),
            };
            if source.face_id.as_deref() != Some("front") || source.active_zone != zone || source.native_kind.as_deref() != Some(kind)
                || source.ability_id != expected_source || parent_key != format!("{}:{expected_source}", card.id)
                || !represented_ids.contains(parent_key) || !represented_ids.insert(child.id.as_str())
            {
                return Err(fail());
            }
            let raw = serde_json::to_value(child).map_err(|_| fail())?;
            slots.push(ProjectionSourceSlot {
                key: child.id.clone(), face_id: "front".to_owned(), source_line: Some(line),
                representation: ProjectionSlotRepresentation::Ability {
                    keywords: Vec::new(), equip: false, scry: false, cycling: false,
                    wire_sha256: projection::canonical_json_sha256(&raw, "").map_err(|_| fail())?,
                },
            });
        }
    }

    if let Some(face) = secondary {
        if let Some((spell, companion)) = projection::prepared_next_cast_pair(card) {
            let fail = || format!("{}: Prepared delayed companion lacks its audited inset spell", card.id);
            let source = findings.iter().find(|finding| finding.key == spell.id).ok_or_else(fail)?;
            let line = source.line.ok_or_else(fail)?;
            if schema_version != 6 || source.face_id.as_deref() != Some(face.face_id.as_str())
                || source.ability_id != format!("spell:{}", face.face_id)
                || source.event != "resolve" || source.active_zone != "stack"
                || source.native_kind.as_deref() != Some("spell")
                || source.effect_ops != ["delayed_trigger"]
                || source.native_ops != ["schedule_delayed_trigger", "copy_stack_item"]
                || !["trigger.delayed.next_cast_spell_copy","trigger.placement.apnap"].into_iter()
                    .all(|capability| source.capabilities.iter().any(|have| have == capability))
                || !represented_ids.contains(spell.id.as_str())
                || !represented_ids.insert(companion.id.as_str())
            {
                return Err(fail());
            }
            let wire_sha256 = projection::canonical_json_sha256(companion, "").map_err(|_| fail())?;
            slots.push(ProjectionSourceSlot {
                key: companion.id.clone(), face_id: face.face_id.clone(), source_line: Some(line),
                representation: ProjectionSlotRepresentation::Ability {
                    keywords: vec![], equip: false, scry: false, cycling: false, wire_sha256,
                },
            });
        }
        if let Some((defense, trigger, spell, amount)) =
            projection::intrinsic_siege_source_members(card, primary_face, schema_version)
        {
            let fail = || format!("{}: intrinsic Siege differs from its printed faces or defense source", card.id);
            let printed = metadata.printed_siege.as_ref().ok_or_else(fail)?;
            if printed.front != primary_face || printed.reverse != face.face_id || printed.defense != amount
                || !findings.iter().any(|source| source.key == defense.id
                    && source.face_id.as_deref() == Some(primary_face) && source.line.is_some()
                    && source.event == "intrinsic_entry" && source.active_zone == "all"
                    && source.template_id.as_deref() == Some("intrinsic_entry_counter")
                    && source.native_kind.as_deref() == Some("entry")
                    && source.effect_ops.is_empty() && source.handler_ids.is_empty()
                    && source.capabilities == ["counter.producer.intrinsic_entry"])
                || !represented_ids.contains(defense.id.as_str())
                || findings.iter().any(|finding| finding.key == trigger.id || finding.key == spell.id)
                || !represented_ids.insert(trigger.id.as_str()) || !represented_ids.insert(spell.id.as_str())
            {
                return Err(fail());
            }
            let digest = |ability| projection::canonical_json_sha256(ability, "").map_err(|_| fail());
            slots.push(ProjectionSourceSlot {
                key: trigger.id.clone(), face_id: primary_face.into(), source_line: None,
                representation: ProjectionSlotRepresentation::IntrinsicSiegeDefeat {
                    defense_entry: defense.id.clone(), printed_defense: amount, reverse_spell: spell.id.clone(),
                    trigger_wire_sha256: digest(trigger)?, spell_wire_sha256: digest(spell)?,
                },
            });
        }
        if schema_version == 6 && let Some(spell) = projection::secondary_permanent_spell(card)
            && !represented_ids.contains(spell.id.as_str())
        {
            if findings.iter().any(|finding| finding.key == spell.id) {
                return Err(format!("{}: synthesized secondary spell carries an authored source", card.id));
            }
            let raw = serde_json::to_value(spell).map_err(|error| error.to_string())?;
            let wire_sha256 = projection::canonical_json_sha256(&raw, "").map_err(|error| error.to_string())?;
            represented_ids.insert(spell.id.as_str());
            slots.push(ProjectionSourceSlot {
                key: spell.id.clone(), face_id: face.face_id.clone(), source_line: None,
                representation: ProjectionSlotRepresentation::SecondaryPermanentSpell { wire_sha256 },
            });
        }
        if let Some(id) = secondary_by_id.keys().find(|id| !represented_ids.contains(**id)) {
            return Err(format!("{}: unrepresented secondary ability {id}", card.id));
        }
        if secondary_keywords != face.keywords.iter().copied().collect() {
            return Err(format!("{}: source keywords differ on face {}", card.id, face.face_id));
        }
    }

    let unrepresented: Vec<&str> = card
        .abilities
        .iter()
        .map(|ability| ability.id.as_str())
        .filter(|id| !represented_ids.contains(id))
        .collect();
    let implicit_permanent_spell = if unrepresented.is_empty() {
        false
    } else if unrepresented == [implicit_spell_id.as_str()]
        && ![CardType::Instant, CardType::Sorcery, CardType::Land]
            .into_iter()
            .any(|form| card.has_type(form))
    {
        true
    } else {
        return Err(format!(
            "{}: unrepresented native ability id(s) {unrepresented:?} (expected empty or [{implicit_spell_id:?}] for non-instant/sorcery/land)",
            card.id
        ));
    };

    let card_keywords: BTreeSet<Keyword> = card.keywords.iter().copied().collect();
    if emitted_keywords != card_keywords {
        return Err(format!(
            "{}: emitted source-slot keywords {emitted_keywords:?} do not match card.keywords {card_keywords:?}",
            card.id
        ));
    }

    let stock_preflight_program_fingerprint = metadata
        .stock_preflight_program_fingerprint
        .clone()
        .unwrap_or_else(|| card.source.card_program_fingerprint.clone());

    projection::build_card_source_slots(
        card,
        stock_preflight_program_fingerprint,
        implicit_permanent_spell,
        slots,
        schema_version,
    )
    .map_err(|error| error.to_string())
}
