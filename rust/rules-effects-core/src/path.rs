//! Traverse the compiled child path without interpreting an effect body twice.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use super::invalid_state;
use np_rules_state_data::artifacts::cast_permissions::CastMethod;
use np_rules_state_data::artifacts::instruction_path::{
    EffectCondition, InstructionBranch, InstructionPath, MAX_CHILD_DEPTH,
};
use np_rules_state_data::artifacts::quantity::{
    CastOriginFilter, PaidObjectCharacteristic, PublicCondition,
};
use np_rules_state_data::artifacts::{CardType, Catalog, Operation};
use crate::compat::{event_at, event_journal, turn_state};
use crate::host::{EffectsCoreHost, MatchContext};
use np_card_program::event_spec::EventTimePhase;
use np_rules_state_data::events::{DepartureCause, Event, EventKind, PaidDepartureKind};
use np_rules_state_data::scheduler::{StackEntry, StackKind};
use np_rules_state_data::state::{State, Zone};
use np_rules_state_data::wire::{Error, ErrorCode};

fn unsupported(detail: &'static str) -> Error {
    Error::new(ErrorCode::UnsupportedCapability, detail)
}

fn children(operation: &Operation, branch: InstructionBranch) -> Result<&[Operation], Error> {
    branch
        .body(operation)
        .ok_or_else(|| invalid_state("child path does not match the actual authored branch"))
}

pub fn operation_at<'a>(
    host: &dyn EffectsCoreHost,
    catalog: &'a Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<&'a Operation, Error> {
    let current = super::current_instruction(host, catalog, entry)?
        .ok_or_else(|| invalid_state("instruction path has no active root"))?;
    if path.root() != current.path.root() || path.children().len() > MAX_CHILD_DEPTH {
        return Err(invalid_state(
            "instruction path is outside the active stack cursor",
        ));
    }
    let mut operation = current.operation;
    for child in path.children() {
        if let Operation::Conditional {
            condition: EffectCondition::PaidKicker,
            ..
        } = operation
            && paid_kicker_branch(host, catalog, entry)? != child.branch
        {
            return Err(invalid_state(
                "restored branch contradicts its paid declaration",
            ));
        }
        operation = children(operation, child.branch)?
            .get(usize::from(child.slot))
            .ok_or_else(|| invalid_state("instruction path names an absent authored child"))?;
    }
    Ok(operation)
}

/// Condition selection runs only when the parent is first evaluated.
/// Pending child requests retain the selected path, never the predicate.
pub fn select_branch(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    path: &InstructionPath,
) -> Result<Option<InstructionPath>, Error> {
    let branch = match operation {
        Operation::Sequence { .. } => InstructionBranch::Sequence,
        Operation::Conditional { condition, .. } => {
            conditional_branch(host, state, catalog, entry, condition)?
        }
        _ => {
            return Err(invalid_state(
                "instruction does not select a mandatory child branch",
            ));
        }
    };
    enter_branch(operation, path, branch)
}

fn conditional_branch(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    condition: &EffectCondition,
) -> Result<InstructionBranch, Error> {
    let matches = match condition {
        EffectCondition::PaidKicker => return paid_kicker_branch(host, catalog, entry),
        EffectCondition::OtherSpellCastThisTurn => other_spell_cast_this_turn(host, state, entry)?,
        EffectCondition::NamedHandCastAfterAnother { name } =>
            host.named_hand_cast_after_another(state, entry, name)?,
        EffectCondition::AnnouncedXAtLeast { minimum } =>
            super::bindings::paid_announced_x(host, state, catalog, entry)? >= *minimum,
        EffectCondition::PriorZoneCardType {
            slot,
            origin,
            card_type,
        } => host.zone_results_prior_zone_has_card_type(
            state,
            catalog,
            entry,
            usize::from(*slot),
            *origin,
            *card_type,
        )?,
        EffectCondition::PriorZonePermanentCard { slot, origin } => {
            host.zone_results_prior_zone_is_permanent_card(
                state,
                catalog,
                entry,
                usize::from(*slot),
                *origin,
            )?
        }
        EffectCondition::ReturnToHandResult { slot, check } =>
            host.zone_results_return_to_hand_result(state, catalog, entry, *slot, check)?,
        EffectCondition::PublicCondition(cond) => {
            eval_public_condition(host, state, catalog, entry, cond)?
        }
    };
    Ok(if matches {
        InstructionBranch::Then
    } else {
        InstructionBranch::Else
    })
}

fn eval_public_condition(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    cond: &PublicCondition,
) -> Result<bool, Error> {
    match cond {
        PublicCondition::All { conditions } => {
            for child in conditions {
                if !eval_public_condition(host, state, catalog, entry, child)? {
                    return Ok(false);
                }
            }
            Ok(true)
        }
        PublicCondition::Any { conditions } => {
            for child in conditions {
                if eval_public_condition(host, state, catalog, entry, child)? {
                    return Ok(true);
                }
            }
            Ok(false)
        }
        PublicCondition::ManaSpentAtLeast { mana_type, minimum } => {
            let Some((_source, spent)) = host.spell_mana_spent(entry)
            else {
                return Ok(false);
            };
            Ok(spent[mana_type.index()] >= *minimum)
        }
        PublicCondition::CastDuringOwnMainPhase => cast_during_own_main_phase(host, state, entry),
        PublicCondition::CastFromOrigin { origin } => cast_from_origin(host, state, entry, *origin),
        PublicCondition::PaidSacrificeCharacteristic {
            subject,
            r#trait,
            suspected,
        } => paid_sacrifice_characteristic(host, state, entry, subject, r#trait, *suspected),
        PublicCondition::DeclaredCastCost {
            cost_kind,
            instance_id,
        } => declared_cast_cost(host, catalog, entry, cost_kind, instance_id.as_deref()),
        PublicCondition::ControllerMaxSpeed => Err(unsupported(
            "controller max speed condition requires speed tracking",
        )),
        PublicCondition::SourceAttackedThisTurn => Err(unsupported(
            "source attacked this turn condition requires attack history tracking",
        )),
        PublicCondition::PermanentColorIsMostCommon { .. } => Err(unsupported(
            "permanent color is most common condition requires runtime evaluation",
        )),
        PublicCondition::ControllerMoreLifeThanOpponent => Err(unsupported(
            "controller more life than opponent condition requires runtime evaluation",
        )),
        PublicCondition::UniquePlayerMaximum { .. } => Err(unsupported(
            "unique player maximum condition requires runtime evaluation",
        )),
        PublicCondition::SourceDealtDamageToOpponentThisTurn { .. }
        | PublicCondition::SourceEnteredBeforeThisTurn
        | PublicCondition::ControllerLifeAboveStartingAtLeast { .. }
        | PublicCondition::OpponentIsMonarch
        | PublicCondition::AnyOpponentCreatureCountAtLeast { .. }
        | PublicCondition::SourceReceivedCounterThisTurn
        | PublicCondition::OtherCreatureEnteredThisTurnAtLeast { .. }
        | PublicCondition::ControlsGreatestManaValueArtifact
        | PublicCondition::ControlsEachGreatestPowerCreature
        | PublicCondition::OtherPermanentSubtypeEnteredThisTurn { .. }
        | PublicCondition::OtherPermanentSubtypeDiedThisTurn { .. }
        | PublicCondition::ArtifactSubtypeSacrificedThisTurn { .. }
        | PublicCondition::ControllerBelowStartingLife
        | PublicCondition::ControllerAtOrBelowHalfStartingLife
        | PublicCondition::ControllerLargestCreatureTypeGroup { .. }
        | PublicCondition::NamedEquipmentOnControlledCreature { .. }
        | PublicCondition::ControllerHasOtherNamedCreature { .. }
        | PublicCondition::AttachedControllerHasOtherCreature { .. }
        | PublicCondition::AttachedCreatureHasGreatestPower
        | PublicCondition::ControllerLacksRingBearer
        | PublicCondition::NoCurrentMonarch
        | PublicCondition::ControllerHasTheInitiative
        | PublicCondition::SourceSiegeModeEquals { .. }
        | PublicCondition::ActivePlayerControlsMoreOfTypeThanController { .. } => Err(unsupported(
            "step intervening condition requires runtime evaluation",
        )),
        PublicCondition::IsNight => Ok(state.is_night()),
        PublicCondition::AbilityResolutionOrdinal { ordinal } => {
            let (Some(source), Some(ability_id)) = (
                entry.object.source,
                entry.object.program.ability.as_deref(),
            ) else {
                return Ok(false);
            };
            Ok(state.ability_resolution_count(source, ability_id) == *ordinal)
        }
        PublicCondition::TargetCharacteristicAtMost {
            slot,
            characteristic,
            maximum,
        } => target_characteristic_at_most(
            host,
            state,
            catalog,
            entry,
            usize::from(*slot),
            *characteristic,
            *maximum,
        ),
        PublicCondition::OriginalTargetControllerEqualsResolver { slot, optional } => {
            let target = match entry.object.targets.get(usize::from(*slot)) {
                Some(target) => *target,
                None if *optional => return Ok(false),
                None => return Err(invalid_state("missing announced instruction target")),
            };
            let np_rules_state_data::wire::Target::Object { object } = target else {
                return Ok(false);
            };
            Ok(
                super::bindings::bound_object_controller(host, state, entry, object)?
                    == Some(entry.object.controller),
            )
        }
        PublicCondition::TargetEnteredThisTurn { slot } => {
            let Some(np_rules_state_data::wire::Target::Object { object }) =
                super::bindings::current_bound_target(state, entry, usize::from(*slot))?
            else {
                return Ok(false);
            };
            let turn = state.turn_sequence();
            Ok(state.object(object).is_ok_and(|card| {
                card.zone == Zone::Battlefield
                    && !card.phased_out
                    && turn > 0
                    && card.entered_on == turn
            }))
        }
        PublicCondition::TargetMatches { slot, predicate } => {
            let Some(np_rules_state_data::wire::Target::Object { object }) =
                super::bindings::current_bound_target(state, entry, usize::from(*slot))?
            else {
                return Ok(false);
            };
            let Ok(card) = state.object(object) else {
                return Ok(false);
            };
            if card.zone != Zone::Battlefield || card.phased_out {
                return Ok(false);
            }
            let Some(facts) =
                host.current_characteristics(state, catalog, object)?
            else {
                return Ok(false);
            };
            Ok(host.matches_with_state(
                state,
                catalog,
                card,
                &facts,
                predicate,
                MatchContext {
                    controller: entry.object.controller,
                    source: entry.object.source,
                },
            ))
        }
        other => host.public_effect_condition_holds(
            state,
            catalog,
            other,
            MatchContext {
                controller: entry.object.controller,
                source: entry.object.source,
            },
            None,
        ),
    }
}

fn target_characteristic_at_most(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    slot: usize,
    characteristic: PaidObjectCharacteristic,
    maximum: i32,
) -> Result<bool, Error> {
    let target = *entry
        .object
        .targets
        .get(slot)
        .ok_or_else(|| invalid_state("missing announced instruction target"))?;
    let np_rules_state_data::wire::Target::Object { object } = target else {
        return Ok(false);
    };
    let read_stat = |facts: &np_rules_state_data::layers::CharacteristicFacts| -> Option<i64> {
        match characteristic {
            PaidObjectCharacteristic::Power => facts.power.map(i64::from),
            PaidObjectCharacteristic::Toughness => facts.toughness.map(i64::from),
            PaidObjectCharacteristic::ManaValue => facts.mana_value.map(i64::from),
        }
    };
    if let Ok(card) = state.object(object)
        && card.zone == Zone::Battlefield
        && !card.phased_out
    {
        let value = match host.current_characteristics(state, catalog, object)? {
            Some(facts) => match read_stat(&facts) {
                Some(v) => Some(v),
                None if characteristic == PaidObjectCharacteristic::ManaValue => {
                    host.mana_value_of(state, catalog, object)?
                        .map(i64::from)
                }
                None => None,
            },
            None if characteristic == PaidObjectCharacteristic::ManaValue => {
                host.mana_value_of(state, catalog, object)?
                    .map(i64::from)
            }
            None => None,
        };
        let Some(value) = value else {
            return Err(unsupported(
                "target characteristic value is unavailable on battlefield",
            ));
        };
        return Ok(value <= i64::from(maximum));
    }
    // CR 608.2h: target already departed during an earlier instruction in this resolution.
    let Some(receipt) = host.departure(state, object) else {
        return Err(unsupported(
            "target characteristic last known information is unavailable",
        ));
    };
    let value = match receipt.effective().and_then(read_stat) {
        Some(v) => Some(v),
        None if characteristic == PaidObjectCharacteristic::ManaValue => catalog
            .card(&receipt.before.definition)
            .map(|def| i64::from(host.printed_mana_value(def)))
            .or(host.mana_value_of(
                state,
                catalog,
                receipt.arrival,
            )?
            .map(i64::from)),
        None => None,
    };
    let Some(value) = value else {
        return Err(unsupported(
            "target characteristic last known information is unavailable",
        ));
    };
    Ok(value <= i64::from(maximum))
}

fn spell_cast_announcement<'a>(
    state: &'a State,
    entry: &StackEntry,
) -> Option<(&'a Event, Zone, np_rules_state_data::state::SeatId)> {
    if entry.object.kind != StackKind::Spell {
        return None;
    }
    let event_id = entry.action_announcement?;
    let event = event_at(state, event_id)?;
    let EventKind::SpellCast {
        seat,
        source,
        origin,
        ref ability,
        ..
    } = event.kind
    else {
        return None;
    };
    if seat != entry.object.controller
        || Some(source) != entry.object.source
        || Some(ability) != entry.object.program.ability.as_ref()
    {
        return None;
    }
    Some((event, origin, seat))
}

fn other_spell_cast_this_turn(host: &dyn EffectsCoreHost, state: &State, entry: &StackEntry) -> Result<bool, Error> {
    if entry.object.kind != StackKind::Spell {
        return Err(invalid_state("other-spell condition requires a spell frame"));
    }
    let own_cast = if entry.is_copy {
        None
    } else {
        let (cast, _, _) = spell_cast_announcement(state, entry)
            .ok_or_else(|| invalid_state("other-spell condition lacks its cast announcement"))?;
        Some(cast.id)
    };
    let turn = turn_state(state).number;
    for event in event_journal(state).iter().rev() {
        if matches!(event.kind, EventKind::Scheduler(np_rules_state_data::scheduler::SchedulerEvent::TurnBegan { .. })) {
            break;
        }
        if Some(event.id) == own_cast
            || !matches!(event.kind, EventKind::SpellCast { seat, .. } if seat == entry.object.controller)
        {
            continue;
        }
        let time = host.event_time_info(state, event.id)
            .ok_or_else(|| invalid_state("other-spell cast lacks recorded event time"))?;
        if time.turn_sequence == turn {
            return Ok(true);
        }
    }
    Ok(false)
}

pub fn cast_during_own_main_phase(host: &dyn EffectsCoreHost, state: &State, entry: &StackEntry) -> Result<bool, Error> {
    let Some((event, _origin, seat)) = spell_cast_announcement(state, entry) else {
        return Ok(false);
    };
    let stamp = host.event_time_info(state, event.id)
        .ok_or_else(|| unsupported("cast-during-own-main-phase requires recorded event time"))?;
    Ok(stamp.active_player == Some(seat)
        && matches!(
            stamp.phase,
            EventTimePhase::PrecombatMain | EventTimePhase::PostcombatMain
        ))
}

fn cast_from_origin(
    host: &dyn EffectsCoreHost,
    state: &State,
    entry: &StackEntry,
    filter: CastOriginFilter,
) -> Result<bool, Error> {
    let Some((event, spell_origin, _seat)) = spell_cast_announcement(state, entry) else {
        return Ok(false);
    };
    let origin = match event.cause.and_then(|id| event_at(state, id)) {
        Some(cause_row) => match cause_row.kind {
            EventKind::ZoneChanged {
                origin,
                destination: Zone::Stack,
                ..
            } => origin,
            _ => spell_origin,
        },
        None => spell_origin,
    };
    Ok(match filter {
        CastOriginFilter::Graveyard => origin == Zone::Graveyard,
        CastOriginFilter::Exile => origin == Zone::Exile,
        CastOriginFilter::Nonhand => origin != Zone::Hand,
    })
}

fn parse_card_type_name(name: &str) -> Option<CardType> {
    match name {
        "artifact" => Some(CardType::Artifact),
        "battle" => Some(CardType::Battle),
        "creature" => Some(CardType::Creature),
        "enchantment" => Some(CardType::Enchantment),
        "instant" => Some(CardType::Instant),
        "kindred" => Some(CardType::Kindred),
        "land" => Some(CardType::Land),
        "planeswalker" => Some(CardType::Planeswalker),
        "sorcery" => Some(CardType::Sorcery),
        _ => None,
    }
}

fn paid_sacrifice_characteristic(
    host: &dyn EffectsCoreHost,
    state: &State,
    entry: &StackEntry,
    subject: &str,
    trait_name: &str,
    suspected: bool,
) -> Result<bool, Error> {
    if suspected || trait_name.eq_ignore_ascii_case("suspected") {
        return Err(unsupported(
            "paid sacrifice suspected designation is not recorded on DepartureFacts",
        ));
    }
    let Some(paid) = entry.paid_cost.as_ref() else {
        return Ok(false);
    };
    let mut matched = false;
    for obj_cost in &paid.objects {
        let Some(receipt) = host.departure(state, obj_cost.object) else {
            continue;
        };
        if receipt.event != obj_cost.departure_event {
            continue;
        }
        let is_sacrifice = matches!(
            receipt.cause,
            DepartureCause::PaidCost {
                operation: PaidDepartureKind::Sacrifice,
                ..
            } | DepartureCause::SelectedPaidCost {
                operation: PaidDepartureKind::Sacrifice,
                ..
            }
        );
        if !is_sacrifice {
            continue;
        }
        let facts = receipt.effective().ok_or_else(|| {
            unsupported("paid sacrifice departure lacks effective characteristic facts")
        })?;
        let subject_matches = match subject {
            "permanent" => true,
            "creature" => facts.has_type(CardType::Creature),
            "artifact" => facts.has_type(CardType::Artifact),
            _ => {
                return Err(unsupported(
                    "paid sacrifice characteristic subject is not supported",
                ));
            }
        };
        if !subject_matches {
            continue;
        }
        let trait_lower = trait_name.to_ascii_lowercase();
        let trait_matches = if let Some(card_type) = parse_card_type_name(&trait_lower) {
            facts.has_type(card_type)
        } else {
            match trait_lower.as_str() {
                "legendary" => facts.legendary,
                "basic" => facts.basic,
                "snow" => facts.snow,
                "world" => facts.world,
                _ => facts
                    .subtypes
                    .iter()
                    .any(|s| s.eq_ignore_ascii_case(&trait_lower)),
            }
        };
        if trait_matches {
            matched = true;
            break;
        }
    }
    Ok(matched)
}

fn declared_cast_cost(host: &dyn EffectsCoreHost, 
    catalog: &Catalog,
    entry: &StackEntry,
    cost_kind: &str,
    instance_id: Option<&str>,
) -> Result<bool, Error> {
    let Some(paid) = entry.paid_cost.as_ref() else {
        return Ok(false);
    };
    let declaration = &paid.declaration;
    match cost_kind {
        "kicker" => {
            if instance_id.is_some() {
                return Err(unsupported(
                    "declared cast kicker does not record an instance_id on CostDeclaration",
                ));
            }
            Ok(declaration.kicker_paid)
        }
        "bargain" => {
            if declaration.bargain_sacrifice.is_none() {
                return Ok(false);
            }
            if let Some(id) = instance_id {
                let (costs, _) = super::bindings::paid_spell_declaration(host, catalog, entry)?;
                return Ok(declaration.is_bargained(Some(id), Some(costs)));
            }
            Ok(true)
        }
        "addon" | "repeatable_addon" => match instance_id {
            None => Ok(declaration.addons.iter().any(|addon| addon.repetitions > 0)),
            Some(raw) => {
                let slot = np_rules_state_data::artifacts::cost::CostSlotId(
                    raw.parse::<u16>().map_err(|_| {
                        unsupported("declared cast addon instance_id is not a numeric slot")
                    })?,
                );
                Ok(declaration
                    .addons
                    .iter()
                    .any(|addon| addon.slot == slot && addon.repetitions > 0))
            }
        },
        other => {
            let method = match other {
                "printed" => CastMethod::Printed,
                "flashback" => CastMethod::Flashback,
                "escape" => CastMethod::Escape,
                "evoke" => CastMethod::Evoke,
                "bestow" => CastMethod::Bestow,
                "madness" => CastMethod::Madness,
                "spectacle" => CastMethod::Spectacle,
                "foretell" => CastMethod::Foretell,
                "plot" => CastMethod::Plot,
                "disguise" => CastMethod::Disguise,
                "warp" => CastMethod::Warp,
                "alternative_fixed_mana" => CastMethod::AlternativeFixedMana,
                "web_slinging" => CastMethod::WebSlinging,
                "graveyard_discard" => CastMethod::GraveyardDiscard,
                "graveyard_paid" => CastMethod::GraveyardPaid,
                "jump_start" => CastMethod::JumpStart,
                "aftermath" => CastMethod::Aftermath,
                "harmonize" => CastMethod::Harmonize,
                "offering" => CastMethod::Offering,
                "sneak" => CastMethod::Sneak,
                "without_mana_cost" => CastMethod::WithoutManaCost,
                "overload" => CastMethod::Overload,
                "cleave" => CastMethod::Cleave,
                "awaken" => CastMethod::Awaken,
                _ => {
                    return Err(unsupported(
                        "declared cast cost kind is not recorded on CostDeclaration",
                    ));
                }
            };
            if instance_id.is_some() {
                return Err(unsupported(
                    "declared cast method does not record an instance_id on CostDeclaration",
                ));
            }
            Ok(declaration.cast_method == method)
        }
    }
}

pub fn validate_held_conditions(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    active: &InstructionPath,
) -> Result<(), Error> {
    let mut parent = InstructionPath::flat(active.root())
        .ok_or_else(|| invalid_state("invalid held instruction root"))?;
    for step in active.children() {
        if let Operation::CounterUnlessPaidAmount { amount, result: Some(result), .. } =
            operation_at(host, catalog, entry, &parent)?
        {
            let price = super::amounts::magnitude(host, state, catalog, entry, amount)?;
            let paid_only = matches!(result,
                np_rules_state_data::artifacts::instruction::CounterPaymentResult::Paid { .. });
            if !host.conditional_counter_result_due(state, entry, price, paid_only) {
                return Err(invalid_state("counter result lacks the exact payment or counter receipt"));
            }
        }
        if let Operation::CounterStackFollowup { follow_if_uncounterable: true, body, .. } =
            operation_at(host, catalog, entry, &parent)?
            && matches!(body.as_slice(), [Operation::OptionalControlled { optional }]
                if optional.is_counter_controller_draw())
            && !host.counter_followup_optional_draw_matches(state, entry)
        {
            return Err(invalid_state("held counter draw lost its exact stack target or conclusion"));
        }
        if let Operation::CollectiveSourceDamage { opponents_only, .. } = operation_at(host, catalog, entry, &parent)?
            && !host.choose_option_result_due(state, entry, &parent, *opponents_only)?
        {
            return Err(invalid_state("Held collective damage result contradicts recorded replies"));
        }
        if let Operation::Conditional { condition, .. } = operation_at(host, catalog, entry, &parent)?
            && !matches!(condition, EffectCondition::PublicCondition(_))
            && conditional_branch(host, state, catalog, entry, condition)? != step.branch
        {
            return Err(invalid_state(
                "held branch contradicts its authenticated condition",
            ));
        }
        parent = parent
            .child(step.branch, usize::from(step.slot))
            .ok_or_else(|| invalid_state("invalid held child"))?;
    }
    let _ = operation_at(host, catalog, entry, active)?;
    Ok(())
}

fn paid_kicker_branch(host: &dyn EffectsCoreHost, catalog: &Catalog, entry: &StackEntry) -> Result<InstructionBranch, Error> {
    let (costs, declaration) = super::bindings::paid_spell_declaration(host, catalog, entry)?;
    if costs.kicker.is_none() {
        return Err(invalid_state(
            "conditional instruction lacks its authored kicker cost",
        ));
    }
    Ok(if declaration.kicker_paid {
        InstructionBranch::Then
    } else {
        InstructionBranch::Else
    })
}

/// Optional callers use this only after scheduler validates and consumes
/// the authorized Apply response. It cannot switch a running branch.
pub fn enter_branch(
    operation: &Operation,
    path: &InstructionPath,
    branch: InstructionBranch,
) -> Result<Option<InstructionPath>, Error> {
    if children(operation, branch)?.is_empty() {
        return Ok(None);
    }
    path.child(branch, 0)
        .map(Some)
        .ok_or_else(|| invalid_state("authored child exceeds the admitted continuation depth"))
}

/// Enter the `Then` or `Else` branch of `Operation::OfferOptionalManaPayment`
/// only after the player's payment decision has been validated and consumed.
#[allow(dead_code)]
pub fn enter_optional_mana_branch(
    operation: &Operation,
    path: &InstructionPath,
    paid: bool,
) -> Result<Option<InstructionPath>, Error> {
    if !matches!(operation, Operation::OfferOptionalManaPayment { .. }) {
        return Err(invalid_state(
            "optional mana branch requires OfferOptionalManaPayment",
        ));
    }
    let branch = if paid {
        InstructionBranch::Then
    } else {
        InstructionBranch::Else
    };
    enter_branch(operation, path, branch)
}

/// Advance only after the ordinary executor reports Applied or Skipped.
/// None means the whole root completed and scheduler may advance it once.
/// Sibling lookup stays in the chosen branch, including Then/Else.
pub fn after_child_commit(
    host: &dyn EffectsCoreHost,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<Option<InstructionPath>, Error> {
    operation_at(host, catalog, entry, path)?;
    let mut current = path.clone();
    while let Some(child) = current.children().last().copied() {
        let parent = current
            .parent()
            .ok_or_else(|| invalid_state("child path lost its parent"))?;
        let parent_operation = operation_at(host, catalog, entry, &parent)?;
        let next = usize::from(child.slot) + 1;
        if next < children(parent_operation, child.branch)?.len() {
            return parent
                .child(child.branch, next)
                .map(Some)
                .ok_or_else(|| invalid_state("next sibling exceeds the admitted path"));
        }
        current = parent;
    }
    Ok(None)
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn public_condition_selects_then_or_else_from_live_state() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn validate_held_conditions_skips_public_condition_after_board_mutation() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn controller_max_speed_reports_unsupported() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn ability_resolution_ordinal_matches_exact_turn_count() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn target_characteristic_at_most_evaluates_live_and_departed_mana_value() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn original_target_controller_equals_resolver_handles_live_optional_and_departed() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn declared_cast_cost_bargain_checks_paid_sacrifice_and_instance_id() {}

}
