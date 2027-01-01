//! Traverse the compiled child path without interpreting an effect body twice.

use super::invalid_state;
use crate::game::artifacts::cast_permissions::CastMethod;
use crate::game::artifacts::instruction_path::{
    EffectCondition, InstructionBranch, InstructionPath, MAX_CHILD_DEPTH,
};
use crate::game::artifacts::quantity::{
    CastOriginFilter, PaidObjectCharacteristic, PublicCondition,
};
use crate::game::artifacts::{CardType, Catalog, Operation};
use crate::game::events::{self, DepartureCause, EventKind, EventTimePhase, PaidDepartureKind};
use crate::game::scheduler::{StackEntry, StackKind};
use crate::game::state::{State, Zone};
use crate::game::wire::{Error, ErrorCode};

fn unsupported(detail: &'static str) -> Error {
    Error::new(ErrorCode::UnsupportedCapability, detail)
}

fn children(operation: &Operation, branch: InstructionBranch) -> Result<&[Operation], Error> {
    branch
        .body(operation)
        .ok_or_else(|| invalid_state("child path does not match the actual authored branch"))
}

pub(crate) fn operation_at<'a>(
    catalog: &'a Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<&'a Operation, Error> {
    let current = super::current_instruction(catalog, entry)?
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
            && paid_kicker_branch(catalog, entry)? != child.branch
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
pub(super) fn select_branch(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    path: &InstructionPath,
) -> Result<Option<InstructionPath>, Error> {
    let branch = match operation {
        Operation::Sequence { .. } => InstructionBranch::Sequence,
        Operation::Conditional { condition, .. } => {
            conditional_branch(state, catalog, entry, condition)?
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
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    condition: &EffectCondition,
) -> Result<InstructionBranch, Error> {
    let matches = match condition {
        EffectCondition::PaidKicker => return paid_kicker_branch(catalog, entry),
        EffectCondition::OtherSpellCastThisTurn => other_spell_cast_this_turn(state, entry)?,
        EffectCondition::NamedHandCastAfterAnother { name } =>
            super::spell_names::named_hand_cast_after_another(state, entry, name)?,
        EffectCondition::AnnouncedXAtLeast { minimum } =>
            super::bindings::paid_announced_x(state, catalog, entry)? >= *minimum,
        EffectCondition::PriorZoneCardType {
            slot,
            origin,
            card_type,
        } => super::zone_results::prior_zone_has_card_type(
            state,
            catalog,
            entry,
            usize::from(*slot),
            *origin,
            *card_type,
        )?,
        EffectCondition::PriorZonePermanentCard { slot, origin } => {
            super::zone_results::prior_zone_is_permanent_card(
                state,
                catalog,
                entry,
                usize::from(*slot),
                *origin,
            )?
        }
        EffectCondition::ReturnToHandResult { slot, check } =>
            super::zone_results::return_to_hand_result(state, catalog, entry, *slot, check)?,
        EffectCondition::PublicCondition(cond) => {
            eval_public_condition(state, catalog, entry, cond)?
        }
    };
    Ok(if matches {
        InstructionBranch::Then
    } else {
        InstructionBranch::Else
    })
}

fn eval_public_condition(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    cond: &PublicCondition,
) -> Result<bool, Error> {
    match cond {
        PublicCondition::All { conditions } => {
            for child in conditions {
                if !eval_public_condition(state, catalog, entry, child)? {
                    return Ok(false);
                }
            }
            Ok(true)
        }
        PublicCondition::Any { conditions } => {
            for child in conditions {
                if eval_public_condition(state, catalog, entry, child)? {
                    return Ok(true);
                }
            }
            Ok(false)
        }
        PublicCondition::ManaSpentAtLeast { mana_type, minimum } => {
            let Some((_source, spent)) = crate::game::actions::spell_mana_spent(entry)
            else {
                return Ok(false);
            };
            Ok(spent[mana_type.index()] >= *minimum)
        }
        PublicCondition::CastDuringOwnMainPhase => cast_during_own_main_phase(state, entry),
        PublicCondition::CastFromOrigin { origin } => cast_from_origin(state, entry, *origin),
        PublicCondition::PaidSacrificeCharacteristic {
            subject,
            r#trait,
            suspected,
        } => paid_sacrifice_characteristic(state, entry, subject, r#trait, *suspected),
        PublicCondition::DeclaredCastCost {
            cost_kind,
            instance_id,
        } => declared_cast_cost(catalog, entry, cost_kind, instance_id.as_deref()),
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
            let crate::game::wire::Target::Object { object } = target else {
                return Ok(false);
            };
            Ok(
                super::bindings::bound_object_controller(state, entry, object)?
                    == Some(entry.object.controller),
            )
        }
        PublicCondition::TargetEnteredThisTurn { slot } => {
            let Some(crate::game::wire::Target::Object { object }) =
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
            let Some(crate::game::wire::Target::Object { object }) =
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
                crate::game::layers::current_characteristics(state, catalog, object)?
            else {
                return Ok(false);
            };
            Ok(crate::game::layers::matches_with_state(
                state,
                catalog,
                card,
                &facts,
                predicate,
                crate::game::layers::MatchContext {
                    controller: entry.object.controller,
                    source: entry.object.source,
                },
            ))
        }
        other => crate::game::layers::public_effect_condition_holds(
            state,
            catalog,
            other,
            crate::game::layers::MatchContext {
                controller: entry.object.controller,
                source: entry.object.source,
            },
            None,
        ),
    }
}

fn target_characteristic_at_most(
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
    let crate::game::wire::Target::Object { object } = target else {
        return Ok(false);
    };
    let read_stat = |facts: &crate::game::layers::CharacteristicFacts| -> Option<i64> {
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
        let value = match crate::game::layers::current_characteristics(state, catalog, object)? {
            Some(facts) => match read_stat(&facts) {
                Some(v) => Some(v),
                None if characteristic == PaidObjectCharacteristic::ManaValue => {
                    crate::game::layers::predicates::mana_value_of(state, catalog, object)?
                        .map(i64::from)
                }
                None => None,
            },
            None if characteristic == PaidObjectCharacteristic::ManaValue => {
                crate::game::layers::predicates::mana_value_of(state, catalog, object)?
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
    let Some(receipt) = events::departure(state, object) else {
        return Err(unsupported(
            "target characteristic last known information is unavailable",
        ));
    };
    let value = match receipt.effective().and_then(read_stat) {
        Some(v) => Some(v),
        None if characteristic == PaidObjectCharacteristic::ManaValue => catalog
            .card(&receipt.before.definition)
            .map(|def| i64::from(crate::game::layers::printed_mana_value(def)))
            .or(crate::game::layers::predicates::mana_value_of(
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
) -> Option<(&'a events::Event, Zone, crate::game::state::SeatId)> {
    if entry.object.kind != StackKind::Spell {
        return None;
    }
    let event_id = entry.action_announcement?;
    let event = events::event_at(state, event_id)?;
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

fn other_spell_cast_this_turn(state: &State, entry: &StackEntry) -> Result<bool, Error> {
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
    let turn = crate::game::scheduler::turn(state).number;
    for event in events::journal(state).iter().rev() {
        if matches!(event.kind, EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::TurnBegan { .. })) {
            break;
        }
        if Some(event.id) == own_cast
            || !matches!(event.kind, EventKind::SpellCast { seat, .. } if seat == entry.object.controller)
        {
            continue;
        }
        let time = events::event_time(state, event.id)
            .ok_or_else(|| invalid_state("other-spell cast lacks recorded event time"))?;
        if time.turn_sequence == turn {
            return Ok(true);
        }
    }
    Ok(false)
}

pub(super) fn cast_during_own_main_phase(state: &State, entry: &StackEntry) -> Result<bool, Error> {
    let Some((event, _origin, seat)) = spell_cast_announcement(state, entry) else {
        return Ok(false);
    };
    let stamp = events::event_time(state, event.id)
        .ok_or_else(|| unsupported("cast-during-own-main-phase requires recorded event time"))?;
    Ok(stamp.active_player == Some(seat)
        && matches!(
            stamp.phase,
            EventTimePhase::PrecombatMain | EventTimePhase::PostcombatMain
        ))
}

fn cast_from_origin(
    state: &State,
    entry: &StackEntry,
    filter: CastOriginFilter,
) -> Result<bool, Error> {
    let Some((event, spell_origin, _seat)) = spell_cast_announcement(state, entry) else {
        return Ok(false);
    };
    let origin = match event.cause.and_then(|id| events::event_at(state, id)) {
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
        let Some(receipt) = events::departure(state, obj_cost.object) else {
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

fn declared_cast_cost(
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
                let (costs, _) = super::bindings::paid_spell_declaration(catalog, entry)?;
                return Ok(declaration.is_bargained(Some(id), Some(costs)));
            }
            Ok(true)
        }
        "addon" | "repeatable_addon" => match instance_id {
            None => Ok(declaration.addons.iter().any(|addon| addon.repetitions > 0)),
            Some(raw) => {
                let slot = crate::game::artifacts::cost::CostSlotId(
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

pub(super) fn validate_held_conditions(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    active: &InstructionPath,
) -> Result<(), Error> {
    let mut parent = InstructionPath::flat(active.root())
        .ok_or_else(|| invalid_state("invalid held instruction root"))?;
    for step in active.children() {
        if let Operation::CounterUnlessPaidAmount { amount, result: Some(result), .. } =
            operation_at(catalog, entry, &parent)?
        {
            let price = super::amounts::magnitude(state, catalog, entry, amount)?;
            let paid_only = matches!(result,
                crate::game::artifacts::instruction::CounterPaymentResult::Paid { .. });
            if !super::conditional_counter::result_due(state, entry, price, paid_only) {
                return Err(invalid_state("counter result lacks the exact payment or counter receipt"));
            }
        }
        if let Operation::CounterStackFollowup { follow_if_uncounterable: true, body, .. } =
            operation_at(catalog, entry, &parent)?
            && matches!(body.as_slice(), [Operation::OptionalControlled { optional }]
                if optional.is_counter_controller_draw())
            && !super::counter_followup::optional_draw_receipt_matches(state, entry)
        {
            return Err(invalid_state("held counter draw lost its exact stack target or conclusion"));
        }
        if let Operation::CollectiveSourceDamage { opponents_only, .. } = operation_at(catalog, entry, &parent)?
            && !super::choose_option::result_due(state, entry, &parent, *opponents_only)?
        {
            return Err(invalid_state("Held collective damage result contradicts recorded replies"));
        }
        if let Operation::Conditional { condition, .. } = operation_at(catalog, entry, &parent)?
            && !matches!(condition, EffectCondition::PublicCondition(_))
            && conditional_branch(state, catalog, entry, condition)? != step.branch
        {
            return Err(invalid_state(
                "held branch contradicts its authenticated condition",
            ));
        }
        parent = parent
            .child(step.branch, usize::from(step.slot))
            .ok_or_else(|| invalid_state("invalid held child"))?;
    }
    let _ = operation_at(catalog, entry, active)?;
    Ok(())
}

fn paid_kicker_branch(catalog: &Catalog, entry: &StackEntry) -> Result<InstructionBranch, Error> {
    let (costs, declaration) = super::bindings::paid_spell_declaration(catalog, entry)?;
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
pub(super) fn enter_branch(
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
pub(super) fn enter_optional_mana_branch(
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
pub(super) fn after_child_commit(
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<Option<InstructionPath>, Error> {
    operation_at(catalog, entry, path)?;
    let mut current = path.clone();
    while let Some(child) = current.children().last().copied() {
        let parent = current
            .parent()
            .ok_or_else(|| invalid_state("child path lost its parent"))?;
        let parent_operation = operation_at(catalog, entry, &parent)?;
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
    use super::*;
    use crate::game::artifacts::quantity::PublicCondition;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, CounterKind,
        ManaColor, ManaCost, TriggerEvent, fixture_catalog_v6,
    };
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, StackId, Zone,
    };

    const SOURCE_ID: &str = "50000000-0000-0000-0000-000000000001";

    fn conditional_op() -> Operation {
        Operation::Conditional {
            condition: EffectCondition::PublicCondition(PublicCondition::SourceCounterAtLeast {
                counter: CounterKind::PlusOnePlusOne,
                minimum: 1,
            }),
            then_body: vec![Operation::GainLife { amount: 2 }],
            else_body: vec![Operation::GainLife { amount: 1 }],
        }
    }

    fn test_catalog() -> Catalog {
        let pin = "1".repeat(64);
        fixture_catalog_v6(vec![CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: SOURCE_ID.into(),
            name: "Counter Probe".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(1),
            toughness: Some(1),
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![
                AbilityDefinition {
                    id: format!("{SOURCE_ID}:spell"),
                    kind: AbilityKind::Spell,
                    targets: vec![],
                    instructions: vec![],
                    costs: None,
                    modes: vec![],
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: vec![],
                },
                AbilityDefinition {
                    id: format!("{SOURCE_ID}:trigger"),
                    kind: AbilityKind::Triggered {
                        event: TriggerEvent::SelfEnteredBattlefield,
                    },
                    targets: vec![],
                    instructions: vec![conditional_op()],
                    costs: None,
                    modes: vec![],
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: vec![],
                },
            ],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }])
        .unwrap()
    }

    fn test_state(catalog: &Catalog, owner: SeatId) -> (State, ObjectRef) {
        let state = State::from_fixture(
            catalog,
            Fixture {
                game_id: "path-public-condition-test".into(),
                seed: 7,
                first_player: owner,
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
                cards: vec![FixtureCard {
                    definition: SOURCE_ID.into(),
                    owner,
                    controller: owner,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let source_id = state.objects_in(owner, Zone::Battlefield)[0];
        let source = state.card(source_id).unwrap().reference();
        (state, source)
    }

    fn test_entry(controller: SeatId, source: Option<ObjectRef>) -> StackEntry {
        StackEntry {
            id: StackId(1),
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller,
                kind: StackKind::TriggeredAbility,
                source,
                program: ProgramRef {
                    card: SOURCE_ID.into(),
                    ability: Some(format!("{SOURCE_ID}:trigger")),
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
    fn public_condition_selects_then_or_else_from_live_state() {
        let catalog = test_catalog();
        let owner = SeatId(0);
        let (mut state, source) = test_state(&catalog, owner);
        let entry = test_entry(owner, Some(source));
        let root = InstructionPath::flat(0).unwrap();
        let op = conditional_op();

        assert_eq!(
            select_branch(&state, &catalog, &entry, &op, &root).unwrap(),
            root.child(InstructionBranch::Else, 0)
        );

        state.add_counters(source, "+1/+1", 1).unwrap();
        assert_eq!(
            select_branch(&state, &catalog, &entry, &op, &root).unwrap(),
            root.child(InstructionBranch::Then, 0)
        );
    }

    #[test]
    fn validate_held_conditions_skips_public_condition_after_board_mutation() {
        let catalog = test_catalog();
        let owner = SeatId(0);
        let (mut state, source) = test_state(&catalog, owner);
        let entry = test_entry(owner, Some(source));
        let root = InstructionPath::flat(0).unwrap();
        let held_then = root.child(InstructionBranch::Then, 0).unwrap();
        let held_else = root.child(InstructionBranch::Else, 0).unwrap();

        // Live counter is absent, yet a held `Then` path must remain valid on resume.
        validate_held_conditions(&state, &catalog, &entry, &held_then).unwrap();

        // Live counter is present, yet a held `Else` path must remain valid on resume.
        state.add_counters(source, "+1/+1", 1).unwrap();
        validate_held_conditions(&state, &catalog, &entry, &held_else).unwrap();
    }

    #[test]
    fn controller_max_speed_reports_unsupported() {
        let catalog = test_catalog();
        let owner = SeatId(0);
        let (state, source) = test_state(&catalog, owner);
        let entry = test_entry(owner, Some(source));
        let root = InstructionPath::flat(0).unwrap();
        let op = Operation::Conditional {
            condition: EffectCondition::PublicCondition(PublicCondition::ControllerMaxSpeed),
            then_body: vec![Operation::GainLife { amount: 2 }],
            else_body: vec![Operation::GainLife { amount: 1 }],
        };

        let err = select_branch(&state, &catalog, &entry, &op, &root).unwrap_err();
        assert_eq!(err.code, ErrorCode::UnsupportedCapability);
    }

    #[test]
    fn ability_resolution_ordinal_matches_exact_turn_count() {
        let catalog = test_catalog();
        let owner = SeatId(0);
        let (mut state, source) = test_state(&catalog, owner);
        let entry = test_entry(owner, Some(source));
        let ability_id = entry.object.program.ability.as_deref().unwrap();

        assert!(!eval_public_condition(
            &state,
            &catalog,
            &entry,
            &PublicCondition::AbilityResolutionOrdinal { ordinal: 1 },
        )
        .unwrap());

        state.record_ability_resolution(source, ability_id);
        assert!(eval_public_condition(
            &state,
            &catalog,
            &entry,
            &PublicCondition::AbilityResolutionOrdinal { ordinal: 1 },
        )
        .unwrap());
        assert!(!eval_public_condition(
            &state,
            &catalog,
            &entry,
            &PublicCondition::AbilityResolutionOrdinal { ordinal: 2 },
        )
        .unwrap());

        state.record_ability_resolution(source, ability_id);
        assert!(!eval_public_condition(
            &state,
            &catalog,
            &entry,
            &PublicCondition::AbilityResolutionOrdinal { ordinal: 1 },
        )
        .unwrap());
        assert!(eval_public_condition(
            &state,
            &catalog,
            &entry,
            &PublicCondition::AbilityResolutionOrdinal { ordinal: 2 },
        )
        .unwrap());

        state.expire_ability_resolutions();
        assert!(!eval_public_condition(
            &state,
            &catalog,
            &entry,
            &PublicCondition::AbilityResolutionOrdinal { ordinal: 2 },
        )
        .unwrap());
    }

    #[test]
    fn target_characteristic_at_most_evaluates_live_and_departed_mana_value() {
        let catalog = test_catalog();
        let owner = SeatId(0);
        let (mut state, target) = test_state(&catalog, owner);
        let mut entry = test_entry(owner, Some(target));
        entry.object.targets = vec![crate::game::wire::Target::Object { object: target }];

        // SOURCE_ID costs {1}{G} (mana value 2) and is a 1/1 creature.
        assert!(eval_public_condition(
            &state,
            &catalog,
            &entry,
            &PublicCondition::TargetCharacteristicAtMost {
                slot: 0,
                characteristic: PaidObjectCharacteristic::ManaValue,
                maximum: 2,
            },
        )
        .unwrap());
        assert!(!eval_public_condition(
            &state,
            &catalog,
            &entry,
            &PublicCondition::TargetCharacteristicAtMost {
                slot: 0,
                characteristic: PaidObjectCharacteristic::ManaValue,
                maximum: 1,
            },
        )
        .unwrap());
        assert!(eval_public_condition(
            &state,
            &catalog,
            &entry,
            &PublicCondition::TargetCharacteristicAtMost {
                slot: 0,
                characteristic: PaidObjectCharacteristic::Power,
                maximum: 1,
            },
        )
        .unwrap());

        // Move target to graveyard through committed zone change (CR 608.2h LKI).
        let events::ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
            &mut state,
            &catalog,
            vec![events::ZoneProposal {
                object: target,
                origin: Zone::Battlefield,
                owner,
                destination: Zone::Graveyard,
                controller: None,
                discard_actor: None,
            }],
            events::ZoneOptions::default(),
        )
        .unwrap() else {
            panic!("expected complete zone draft");
        };
        events::commit_zone_change_with_demands(
            &mut state,
            &catalog,
            draft,
            std::collections::BTreeMap::from([(
                target,
                events::DepartureDemand {
                    effective: true,
                    ..Default::default()
                },
            )]),
        )
        .unwrap();

        assert!(eval_public_condition(
            &state,
            &catalog,
            &entry,
            &PublicCondition::TargetCharacteristicAtMost {
                slot: 0,
                characteristic: PaidObjectCharacteristic::ManaValue,
                maximum: 2,
            },
        )
        .unwrap());
        assert!(!eval_public_condition(
            &state,
            &catalog,
            &entry,
            &PublicCondition::TargetCharacteristicAtMost {
                slot: 0,
                characteristic: PaidObjectCharacteristic::ManaValue,
                maximum: 1,
            },
        )
        .unwrap());
    }

    #[test]
    fn original_target_controller_equals_resolver_handles_live_optional_and_departed() {
        let catalog = test_catalog();
        let owner = SeatId(0);
        let opponent = SeatId(1);
        let (mut state, target) = test_state(&catalog, owner);
        let mut entry = test_entry(owner, Some(target));

        // Optional absent target returns Ok(false); mandatory absent target fails closed.
        assert!(!eval_public_condition(
            &state,
            &catalog,
            &entry,
            &PublicCondition::OriginalTargetControllerEqualsResolver {
                slot: 0,
                optional: true,
            },
        )
        .unwrap());
        assert!(eval_public_condition(
            &state,
            &catalog,
            &entry,
            &PublicCondition::OriginalTargetControllerEqualsResolver {
                slot: 0,
                optional: false,
            },
        )
        .is_err());

        entry.object.targets = vec![crate::game::wire::Target::Object { object: target }];
        assert!(eval_public_condition(
            &state,
            &catalog,
            &entry,
            &PublicCondition::OriginalTargetControllerEqualsResolver {
                slot: 0,
                optional: false,
            },
        )
        .unwrap());

        entry.object.controller = opponent;
        assert!(!eval_public_condition(
            &state,
            &catalog,
            &entry,
            &PublicCondition::OriginalTargetControllerEqualsResolver {
                slot: 0,
                optional: false,
            },
        )
        .unwrap());

        // After target departs the battlefield, LKI retains its original controller.
        entry.object.controller = owner;
        let events::ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
            &mut state,
            &catalog,
            vec![events::ZoneProposal {
                object: target,
                origin: Zone::Battlefield,
                owner,
                destination: Zone::Graveyard,
                controller: None,
                discard_actor: None,
            }],
            events::ZoneOptions::default(),
        )
        .unwrap() else {
            panic!("expected complete zone draft");
        };
        events::commit_zone_change_with_demands(
            &mut state,
            &catalog,
            draft,
            std::collections::BTreeMap::from([(
                target,
                events::DepartureDemand {
                    effective: true,
                    ..Default::default()
                },
            )]),
        )
        .unwrap();
        assert!(eval_public_condition(
            &state,
            &catalog,
            &entry,
            &PublicCondition::OriginalTargetControllerEqualsResolver {
                slot: 0,
                optional: false,
            },
        )
        .unwrap());
    }

    #[test]
    fn declared_cast_cost_bargain_checks_paid_sacrifice_and_instance_id() {
        use crate::game::artifacts::cost::{
            BargainCostSpec, CostDeclaration, CostSpec, PaidCostReceipt,
        };

        let pin = "2".repeat(64);
        let spell_card_id = "50000000-0000-0000-0000-000000000099";
        let spell_ability_id = format!("{spell_card_id}:spell");
        let catalog = fixture_catalog_v6(vec![CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: spell_card_id.into(),
            name: "Bargain Probe".into(),
            card_types: vec![CardType::Instant],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::Black],
            color_identity: vec![ManaColor::Black],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 1, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: spell_ability_id.clone(),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![Operation::GainLife { amount: 1 }],
                costs: Some(CostSpec {
                    bargain: Some(BargainCostSpec {
                        instance_id: "front:bargain:1".into(),
                        generic_reduction: 0,
                    }),
                    ..CostSpec::default()
                }),
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }])
        .unwrap();
        let owner = SeatId(0);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "path-bargain-condition-test".into(),
                seed: 11,
                first_player: owner,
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
                cards: vec![FixtureCard {
                    definition: spell_card_id.into(),
                    owner,
                    controller: owner,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let hand_id = state.objects_in(owner, Zone::Hand)[0];
        let announced = state.card(hand_id).unwrap().reference();
        let stack_ref = state
            .move_object(announced, Zone::Stack, Some(owner))
            .unwrap();
        let make_entry = |declaration: CostDeclaration| StackEntry {
            id: StackId(1),
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            note: None,
            public_announcement: None,
            paid_cost: Some(PaidCostReceipt {
                payer: owner,
                announced_source: announced,
                ability: spell_ability_id.clone(),
                declaration,
                mana_spent: [1, 0, 1, 0, 0, 0],
                spent_sources: vec![],
                default_destination: None,
                intrinsic_counter_prohibition: false,
                objects: vec![],
                source_damage: None,
                source_payment: None,
                counter: None,
                activation_price: None,
                granted_play: None,
            }),
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: owner,
                kind: StackKind::Spell,
                source: Some(stack_ref),
                program: ProgramRef {
                    card: spell_card_id.into(),
                    ability: Some(spell_ability_id.clone()),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        let cond_any = PublicCondition::DeclaredCastCost {
            cost_kind: "bargain".into(),
            instance_id: None,
        };
        let cond_match = PublicCondition::DeclaredCastCost {
            cost_kind: "bargain".into(),
            instance_id: Some("front:bargain:1".into()),
        };
        let cond_other = PublicCondition::DeclaredCastCost {
            cost_kind: "bargain".into(),
            instance_id: Some("front:bargain:2".into()),
        };

        let unpaid = make_entry(CostDeclaration::default());
        assert!(!eval_public_condition(&state, &catalog, &unpaid, &cond_any).unwrap());
        assert!(!eval_public_condition(&state, &catalog, &unpaid, &cond_match).unwrap());

        let paid = make_entry(CostDeclaration {
            bargain_sacrifice: Some(ObjectRef {
                id: crate::game::state::ObjectId(99),
                incarnation: 0,
            }),
            ..CostDeclaration::default()
        });
        assert!(eval_public_condition(&state, &catalog, &paid, &cond_any).unwrap());
        assert!(eval_public_condition(&state, &catalog, &paid, &cond_match).unwrap());
        assert!(!eval_public_condition(&state, &catalog, &paid, &cond_other).unwrap());
    }
}
