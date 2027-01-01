//! Immutable entry-time facts for the existing zone transaction.

pub(super) mod mana_spend;

mod external_tap_state;

use crate::game::artifacts::CardDefinitionExt as _;
use super::EventError;
use super::zone::{
    ZoneChoiceKind, ZoneDeparture, ZoneProposal, ZoneSelection, madness_discard_redirect,
};
use super::{EventKind, event_at};
use crate::game::artifacts::cost::{KickerEntryCounterSpec, KickerEntryCounterSpecExt, PaidCostReceipt};
use crate::game::artifacts::entry::{
    BasicLandType, CounterReplacementCondition, DevourMultiplier, DevourQuality,
    EntryCounterEffectScope, EntryCounterRelation, EntryCounterTargetKind, EntryRule,
    ExternalEntryCounterAmount, ExternalEntryRelation, LandCountMetric,
    compute_dynamic_entry_amount, kicker_entry_keyword_counter,
};
use crate::game::artifacts::quantity::{
    AmountExpr, BoundAmountRef, ObjectRead, QueryDomain, TurnMetric, ZoneScope,
};
use crate::game::artifacts::{
    AbilityDefinition, AbilityId, AbilityKind, CardDefinition, CardType, Catalog, CounterKind,
    Keyword, ManaColor,
};
use crate::game::layers::{
    CharacteristicFacts, MatchContext, ReadStage, current_characteristics, read_quantity_wide,
    select_battlefield,
};
use crate::game::scheduler::{SchedulerEvent, StackKind, stack};
use crate::game::state::{Card, ObjectRef, SeatId, SiegeMode, State, Zone};
use serde::{Deserialize, Serialize};

pub(super) const ENTRY_COLORS: [ManaColor; 5] = [
    ManaColor::White,
    ManaColor::Blue,
    ManaColor::Black,
    ManaColor::Red,
    ManaColor::Green,
];

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct LifeOption {
    ability: AbilityId,
    amount: u32,
    before: i32,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct CreatureTypeOption {
    ability: AbilityId,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    options: Vec<String>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct SeatOption {
    ability: AbilityId,
    candidates: Vec<SeatId>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct RevealHandOption {
    ability: AbilityId,
    candidates: Vec<ObjectRef>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
#[allow(dead_code)]
struct OptionalCountersOption {
    ability: AbilityId,
    counter: CounterKind,
    amount: u32,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct KeywordCounterOption {
    ability: AbilityId,
    options: [crate::game::artifacts::instruction::CounterKeyword; 2],
    // Replacement effects are applied independently to each alternative.
    amounts: [Option<EntryCounters>; 2],
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
#[allow(dead_code)]
struct RiotOption {
    ability: AbilityId,
    amount: u32,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
#[allow(dead_code)]
struct TributeOption {
    ability: AbilityId,
    amount: u32,
    link_id: String,
    candidates: Vec<SeatId>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct ReadAheadOption {
    ability: AbilityId,
    chapters: Vec<u8>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    provider: Option<ObjectRef>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
#[allow(dead_code)]
enum TributeActorStep {
    /// 3P+ step 1: controller chooses which live opponent answers tribute.
    ChooseOpponent {
        actor: SeatId,
        candidates: Vec<SeatId>,
    },
    /// Sole opponent (auto-bound) or chosen opponent (step 2) answers tribute.
    ChooseTribute { actor: SeatId },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct EntryPlan {
    pub subject: ObjectRef,
    pub controller: SeatId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    mana_paid_haste: Option<mana_spend::PaidEntryHaste>,
    tapped: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    prepared: bool,
    counters: Option<EntryCounters>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    keyword_counter: Option<EntryCounters>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    keyword_choice: Option<KeywordCounterOption>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    optional_counters: Option<OptionalCountersOption>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    riot: Option<RiotOption>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    granted_riot: Vec<(ObjectRef, AbilityId)>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    tribute: Option<TributeOption>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    read_ahead: Option<ReadAheadOption>,
    life: Option<LifeOption>,
    color: Option<AbilityId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    excluded_color: Option<ManaColor>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    creature_type: Option<CreatureTypeOption>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    player: Option<SeatOption>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    opponent: Option<SeatOption>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    siege_mode: Option<AbilityId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    reveal_hand: Option<RevealHandOption>,
    // Even with an automatic answer, the live check-land outcome is part
    // of the immutable draft and must still match at completion.
    pub extended: bool,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct EntryCounters {
    pub kind: CounterKind,
    pub amount: u32,
}

#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub(super) struct EntryResult {
    pub tapped: bool,
    pub prepared: bool,
    pub counters: Option<EntryCounters>,
    #[allow(dead_code)]
    pub keyword_counter: Option<EntryCounters>,
    pub color: Option<ManaColor>,
    pub creature_type: Option<String>,
    pub player: Option<SeatId>,
    pub opponent: Option<SeatId>,
    pub unpaid_tribute_link: Option<String>,
    pub siege_mode: Option<SiegeMode>,
    pub revealed_card: Option<ObjectRef>,
    pub granted_keyword: Option<Keyword>,
    pub(super) mana_paid_haste: Option<mana_spend::PaidEntryHaste>,
    pub life_paid: u32,
}

fn destination_controller(proposal: &ZoneProposal, before: &ZoneDeparture) -> SeatId {
    proposal
        .controller
        .unwrap_or(if before.origin == Zone::Stack {
            before.controller
        } else {
            before.owner
        })
}

/// Validate Wave R22's `discard_actor` origin fact across a hand `ZoneProposal`
/// and `ZoneDeparture`. Returns `Ok(None)` for non-hand entries, fails closed
/// with `Unsupported` when `discard_actor` is absent, and rejects mismatched
/// proposal/departure actors or owners.
fn validate_discard_origin(
    proposal: &ZoneProposal,
    before: &ZoneDeparture,
    missing_message: &'static str,
) -> Result<Option<SeatId>, EventError> {
    if before.origin != Zone::Hand {
        return Ok(None);
    }
    if proposal.owner != before.owner {
        return Err(EventError::Invalid(
            "discard-origin receipt owner does not match the departing card",
        ));
    }
    if let (Some(proposal_actor), Some(departure_actor)) =
        (proposal.discard_actor, before.discard_actor)
        && proposal_actor != departure_actor
    {
        return Err(EventError::Invalid(
            "discard-origin receipt disagrees between proposal and departure",
        ));
    }
    let actor = before
        .discard_actor
        .or(proposal.discard_actor)
        .ok_or(EventError::Unsupported(missing_message))?;
    Ok(Some(actor))
}

fn resolve_opponent_discard_entry(
    state: &State,
    plan: &mut EntryPlan,
    proposal: &ZoneProposal,
    before: &ZoneDeparture,
    entry_counters: u32,
) -> Result<(), EventError> {
    let Some(actor) = validate_discard_origin(
        proposal,
        before,
        "opponent-discard battlefield entry requires discard_actor origin receipt",
    )?
    else {
        return Ok(());
    };
    if !state.player(actor)?.in_game || !state.player(before.owner)?.in_game {
        return Err(EventError::Invalid(
            "discard-origin receipt names an inactive participant",
        ));
    }
    if actor == before.owner {
        return Err(EventError::Invalid(
            "opponent-discard battlefield entry requires a discard caused by an opponent",
        ));
    }
    if entry_counters > 0 {
        push_planned_counter(
            plan,
            EntryCounters {
                kind: CounterKind::PlusOnePlusOne,
                amount: entry_counters,
            },
        )?;
    }
    Ok(())
}

pub(super) fn merge_entry_counters(
    placed: &mut Vec<EntryCounters>,
    incoming: EntryCounters,
) -> Result<(), EventError> {
    if incoming.amount == 0 {
        return Ok(());
    }
    if let Some(existing) = placed
        .iter_mut()
        .find(|existing| existing.kind == incoming.kind)
    {
        existing.amount = existing
            .amount
            .checked_add(incoming.amount)
            .ok_or(EventError::Invalid("entry counter result overflow"))?;
    } else {
        placed.push(incoming);
    }
    Ok(())
}

fn merge_counter_slot(
    slot: &mut Option<EntryCounters>,
    entry: EntryCounters,
    overflow_message: &'static str,
) -> Result<bool, EventError> {
    match slot {
        None => {
            *slot = Some(entry);
            Ok(true)
        }
        Some(existing) if existing.kind == entry.kind => {
            existing.amount = existing
                .amount
                .checked_add(entry.amount)
                .ok_or(EventError::Invalid(overflow_message))?;
            Ok(true)
        }
        Some(_) => Ok(false),
    }
}

fn push_planned_counter(plan: &mut EntryPlan, entry: EntryCounters) -> Result<(), EventError> {
    if entry.amount == 0 {
        return Ok(());
    }
    if merge_counter_slot(
        &mut plan.counters,
        entry,
        "entry counter total overflow",
    )? {
        return Ok(());
    }
    if merge_counter_slot(
        &mut plan.keyword_counter,
        entry,
        "secondary entry counter total overflow",
    )? {
        return Ok(());
    }
    Err(EventError::Unsupported(
        "more than two distinct entry counter kinds require multi-counter zone commit support",
    ))
}

pub(super) fn prepare_entry_plan(
    state: &State,
    catalog: &Catalog,
    proposal: &ZoneProposal,
    before: &ZoneDeparture,
) -> Result<Option<EntryPlan>, EventError> {
    prepare_entry_plan_for_face(state, catalog, proposal, before, false, false, false, false, false, false, false, None, None)
}

/// CR 712.14a: Prepare battlefield entry replacements for either the primary
/// face (`transformed == false`) or the transforming back face (`transformed == true`).
pub(super) fn prepare_entry_plan_for_face(
    state: &State,
    catalog: &Catalog,
    proposal: &ZoneProposal,
    before: &ZoneDeparture,
    transformed: bool,
    declared_back_land: bool,
    counterless_stun_return: bool,
    distinct_land_entry: bool,
    throne_entry: bool,
    face_down: bool,
    enchantment_return: bool,
    fixed_entry_counter: Option<crate::game::artifacts::instruction::LinkedEntryCounter>,
    reanimated_form: Option<crate::game::artifacts::instruction::ReanimatedForm>,
) -> Result<Option<EntryPlan>, EventError> {
    if proposal.destination != Zone::Battlefield || before.origin == Zone::Battlefield {
        return Ok(None);
    }
    let definition = catalog
        .card(&before.definition)
        .ok_or(EventError::Invalid("entry source has no loaded definition"))?;
    // CR 708.2: external entry replacements see the prospective 2/2.
    // Printed self-entry abilities are not present on this face.
    let mut anonymous;
    let definition = if face_down {
        if transformed || declared_back_land || counterless_stun_return || distinct_land_entry
            || throne_entry || fixed_entry_counter.is_some()
        {
            return Err(EventError::Invalid("conflicting face-down entry options"));
        }
        anonymous = definition.clone();
        anonymous.name.clear();
        anonymous.layout = Default::default();
        anonymous.card_types = vec![CardType::Creature];
        anonymous.legendary = false;
        anonymous.basic = false;
        anonymous.snow = false;
        anonymous.world = false;
        anonymous.subtypes.clear();
        anonymous.power = Some(2);
        anonymous.toughness = Some(2);
        anonymous.keywords.clear();
        anonymous.colors.clear();
        anonymous.color_identity.clear();
        anonymous.mana_cost = None;
        anonymous.secondary_face = None;
        anonymous.aura_enchant = None;
        anonymous.saga_final_chapter = None;
        anonymous.abilities.clear();
        &anonymous
    } else { definition };
    let uses_back = !face_down && (transformed || declared_back_land || before.origin == Zone::Stack
        && state.object(proposal.object).is_ok_and(|source| {
            definition.modal_back_resolves_to_battlefield(source)
        }));
    // Entry replacements consider the actual permanent-to-be. Preserve the
    // resolving spell's Layer 5 effect separately from its printed mana cost.
    let color_preview;
    let definition = if before.origin == Zone::Stack
        && crate::game::layers::is_current_resolving_spell(state, before.object)
        && let Some(colors) = crate::game::layers::stack_spell_color(state, before.object)
    {
        color_preview = {
            let mut result = definition.clone();
            // Only the prospective face changes. Keep the other printed face intact.
            if uses_back {
                let face = result.secondary_face.as_mut().ok_or(EventError::Invalid(
                    "back-face color preview requires an authored reverse face",
                ))?;
                face.colors = colors.to_vec();
            } else {
                result.colors = colors.to_vec();
            }
            result
        };
        &color_preview
    } else { definition };
    let transformed_face = if uses_back {
        Some(definition.secondary_face.as_ref().ok_or(EventError::Invalid(
            "back-face entry requires a secondary face",
        ))?)
    } else {
        None
    };
    // This is the same prospective permanent selected by the land-play
    // announcement. Both its own and external replacements see that face.
    let back_land_preview;
    let definition = if declared_back_land {
        let back = transformed_face.ok_or(EventError::Invalid("declared land lost its prospective face"))?;
        back_land_preview = CardDefinition {
            name: back.name.clone(),
            layout: crate::game::artifacts::CardLayout::Single,
            secondary_face: None,
            card_types: back.card_types.clone(),
            legendary: back.legendary,
            basic: back.basic,
            snow: back.snow,
            world: back.world,
            subtypes: back.subtypes.clone(),
            power: back.power,
            toughness: back.toughness,
            keywords: back.keywords.clone(),
            colors: back.colors.clone(),
            mana_cost: back.mana_cost,
            aura_enchant: back.aura_enchant.clone(),
            saga_final_chapter: back.saga_final_chapter,
            abilities: back.abilities.clone(),
            ..definition.clone()
        };
        &back_land_preview
    } else { definition };
    let enchantment_preview;
    let definition = if enchantment_return {
        if face_down || uses_back {
            return Err(EventError::Invalid("conflicting enchantment return entry form"));
        }
        enchantment_preview = {
            let mut form = definition.clone();
            form.card_types = vec![CardType::Enchantment];
            form.subtypes.retain(|subtype| crate::game::layers::is_enchantment_subtype(subtype));
            form.power = None;
            form.toughness = None;
            form
        };
        &enchantment_preview
    } else {
        definition
    };
    let controller = destination_controller(proposal, before);
    let mut plan = EntryPlan {
        subject: proposal.object,
        controller,
        tapped: false,
        prepared: false,
        mana_paid_haste: None,
        counters: None,
        keyword_counter: None,
        keyword_choice: None,
        optional_counters: None,
        riot: None,
        granted_riot: Vec::new(),
        tribute: None,
        read_ahead: None,
        life: None,
        color: None,
        excluded_color: None,
        creature_type: None,
        player: None,
        opponent: None,
        siege_mode: None,
        reveal_hand: None,
        extended: false,
    };
    let mut has_tap_rule = false;
    let mut has_counter_rule = false;
    let mut has_intrinsic_rule = false;
    let mut has_copy_rule = false;
    let mut has_creature_type_rule = false;
    let mut has_player_rule = false;
    let mut has_opponent_rule = false;
    let mut has_siege_mode_rule = false;
    let face_abilities = transformed_face
        .map(|face| face.abilities.as_slice())
        .unwrap_or(definition.abilities.as_slice());
    for ability in face_abilities {
        let AbilityKind::Entry { rule } = &ability.kind else {
            continue;
        };
        if transformed_face.is_some() {
            rule.validate().map_err(EventError::Dependency)?;
        } else {
            rule.validate_for_definition(definition)
                .map_err(EventError::Dependency)?;
        }
        if rule.is_tap_replacement() {
            if has_tap_rule {
                return Err(EventError::Unsupported("competing entry tap replacements"));
            }
            has_tap_rule = true;
        }
        if matches!(
            rule,
            EntryRule::MeasuredCounters { .. }
                | EntryRule::DynamicCounters { .. }
                | EntryRule::ThresholdCounters { .. }
                | EntryRule::IfKickedCounters { .. }
        ) {
            if has_counter_rule {
                return Err(EventError::Unsupported(
                    "competing entry counter replacements",
                ));
            }
            has_counter_rule = true;
        }
        match rule {
            EntryRule::Tapped => plan.tapped = true,
            EntryRule::PlusOneCounters { amount } => {
                push_planned_counter(
                    &mut plan,
                    EntryCounters {
                        kind: CounterKind::PlusOnePlusOne,
                        amount: *amount,
                    },
                )?;
            }
            EntryRule::Counters { counter, amount } => {
                plan.extended = true;
                push_planned_counter(
                    &mut plan,
                    EntryCounters {
                        kind: *counter,
                        amount: *amount,
                    },
                )?;
            }
            EntryRule::IntrinsicCounter {
                counter,
                amount,
                required_type,
            } => {
                if has_intrinsic_rule {
                    return Err(EventError::Unsupported(
                        "competing intrinsic entry counter rules",
                    ));
                }
                has_intrinsic_rule = true;
                let type_mismatch = if let Some(face) = transformed_face {
                    required_type.is_some_and(|req| !req.matches_face(face))
                } else {
                    required_type.is_some_and(|req| !req.matches_definition(definition))
                };
                if type_mismatch {
                    return Err(EventError::Invalid(
                        "intrinsic entry counter does not match the entering card type",
                    ));
                }
                plan.extended = true;
                push_planned_counter(
                    &mut plan,
                    EntryCounters {
                        kind: *counter,
                        amount: *amount,
                    },
                )?;
            }
            EntryRule::MeasuredCounters { measure } => {
                plan.extended = true;
                let amount = measured_entry_count(state, catalog, definition, proposal, before, controller, *measure)?;
                push_planned_counter(&mut plan, EntryCounters { kind: measure.counter(), amount })?;
            }
            EntryRule::DynamicCounters {
                counter,
                amount,
                coefficient,
                offset,
            } => {
                plan.extended = true;
                let resolved = resolve_dynamic_entry_counters(
                    state,
                    catalog,
                    definition,
                    proposal,
                    before,
                    controller,
                    amount,
                    *coefficient,
                    *offset,
                )?;
                push_planned_counter(
                    &mut plan,
                    EntryCounters {
                        kind: *counter,
                        amount: resolved,
                    },
                )?;
            }
            EntryRule::ThresholdCounters {
                counter,
                amount,
                source,
                minimum,
                comparison,
            } => {
                plan.extended = true;
                let resolved = resolve_threshold_entry_counters(
                    state,
                    catalog,
                    definition,
                    proposal,
                    before,
                    controller,
                    *amount,
                    *source,
                    *minimum,
                    *comparison,
                )?;
                if resolved > 0 {
                    push_planned_counter(
                        &mut plan,
                        EntryCounters {
                            kind: *counter,
                            amount: resolved,
                        },
                    )?;
                }
            }
            EntryRule::IfKickedCounters { spec } => {
                plan.extended = true;
                let amount =
                    resolve_kicked_entry_counters(state, definition, proposal, before, *spec)?;
                if amount > 0 {
                    push_planned_counter(
                        &mut plan,
                        EntryCounters {
                            kind: CounterKind::PlusOnePlusOne,
                            amount,
                        },
                    )?;
                    if let Some(keyword) = spec.keyword {
                        push_planned_counter(
                            &mut plan,
                            EntryCounters {
                                kind: kicker_entry_keyword_counter(keyword),
                                amount: 1,
                            },
                        )?;
                    }
                }
            }
            EntryRule::Bloodthirst { amount } => {
                plan.extended = true;
                if super::turn_occurrences::opponent_dealt_damage_this_turn(state, controller)? {
                    push_planned_counter(
                        &mut plan,
                        EntryCounters {
                            kind: CounterKind::PlusOnePlusOne,
                            amount: *amount,
                        },
                    )?;
                }
            }
            EntryRule::Sunburst { counter } => {
                plan.extended = true;
                let amount = resolve_sunburst_entry_counters(state, definition, proposal, before)?;
                if amount > 0 {
                    push_planned_counter(
                        &mut plan,
                        EntryCounters {
                            kind: *counter,
                            amount,
                        },
                    )?;
                }
            }
            EntryRule::IfMultikickedCounters { counter } => {
                plan.extended = true;
                let amount =
                    resolve_multikicked_entry_counters(state, definition, proposal, before)?;
                if amount > 0 {
                    push_planned_counter(
                        &mut plan,
                        EntryCounters {
                            kind: *counter,
                            amount,
                        },
                    )?;
                }
            }
            EntryRule::OptionalCounters { counter, amount } => {
                if plan.optional_counters.is_some() {
                    return Err(EventError::Unsupported(
                        "competing optional entry counter choices",
                    ));
                }
                plan.extended = true;
                plan.optional_counters = Some(OptionalCountersOption {
                    ability: ability.id.clone(),
                    counter: *counter,
                    amount: *amount,
                });
            }
            EntryRule::KeywordCounterChoice { options } => {
                if plan.keyword_choice.is_some() || options[0] == options[1] {
                    return Err(EventError::Invalid("ambiguous keyword counter choice"));
                }
                plan.extended = true;
                plan.keyword_choice = Some(KeywordCounterOption {
                    ability: ability.id.clone(),
                    options: *options,
                    amounts: options.map(|keyword| Some(EntryCounters {
                        kind: CounterKind::Keyword(keyword), amount: 1,
                    })),
                });
            }
            EntryRule::Riot { amount } => {
                if plan.riot.is_some() {
                    return Err(EventError::Unsupported("competing riot entry choices"));
                }
                plan.extended = true;
                plan.riot = Some(RiotOption {
                    ability: ability.id.clone(),
                    amount: *amount,
                });
            }
            EntryRule::Tribute { amount, link_id } => {
                if plan.tribute.is_some() {
                    return Err(EventError::Unsupported("competing tribute entry choices"));
                }
                let live_opponents: Vec<SeatId> = state
                    .players()
                    .iter()
                    .filter(|player| player.in_game && player.id != controller)
                    .map(|player| player.id)
                    .collect();
                if live_opponents.is_empty() {
                    return Err(EventError::Invalid(
                        "no live opponent available for tribute entry choice",
                    ));
                }
                plan.extended = true;
                if plan.opponent.is_none() {
                    plan.opponent = Some(SeatOption {
                        ability: ability.id.clone(),
                        candidates: live_opponents.clone(),
                    });
                }
                plan.tribute = Some(TributeOption {
                    ability: ability.id.clone(),
                    amount: *amount,
                    link_id: link_id.clone(),
                    candidates: live_opponents,
                });
            }
            EntryRule::Devour {
                quality,
                multiplier,
            } => {
                if catalog.schema_version() < 6 {
                    return Err(EventError::Unsupported(
                        "devour entry rule requires schema-v6",
                    ));
                }
                if definition.has_type(CardType::Instant) || definition.has_type(CardType::Sorcery)
                {
                    return Err(EventError::Invalid(
                        "devour entry rule requires a permanent card definition",
                    ));
                }
                let amount = resolve_devour_entry_counters(
                    state,
                    catalog,
                    controller,
                    proposal.object,
                    *quality,
                    *multiplier,
                    None,
                )?;
                plan.extended = true;
                if amount > 0 {
                    push_planned_counter(
                        &mut plan,
                        EntryCounters {
                            kind: CounterKind::PlusOnePlusOne,
                            amount,
                        },
                    )?;
                }
            }
            EntryRule::Amplify { multiplier } => {
                if catalog.schema_version() < 6 {
                    return Err(EventError::Unsupported(
                        "amplify entry rule requires schema-v6",
                    ));
                }
                if definition.has_type(CardType::Instant) || definition.has_type(CardType::Sorcery)
                {
                    return Err(EventError::Invalid(
                        "amplify entry rule requires a permanent card definition",
                    ));
                }
                let amount = resolve_amplify_entry_counters(
                    state,
                    catalog,
                    definition,
                    controller,
                    proposal.object,
                    *multiplier,
                    None,
                )?;
                plan.extended = true;
                if amount > 0 {
                    push_planned_counter(
                        &mut plan,
                        EntryCounters {
                            kind: CounterKind::PlusOnePlusOne,
                            amount,
                        },
                    )?;
                }
            }
            EntryRule::OpponentDiscardToBattlefield { entry_counters } => {
                plan.extended = true;
                resolve_opponent_discard_entry(
                    state,
                    &mut plan,
                    proposal,
                    before,
                    *entry_counters,
                )?;
            }
            EntryRule::MadnessDiscard { .. } => {
                let _ = madness_discard_redirect(definition)?;
                let _ = validate_discard_origin(
                    proposal,
                    before,
                    "madness discard replacement requires discard_actor origin receipt",
                )?;
                return Err(EventError::Unsupported(
                    "madness discard replacement applies to hand-to-graveyard discards, not direct battlefield entry",
                ));
            }
            EntryRule::TappedUnlessLifePaid { amount } => {
                if !definition.card_types.contains(&CardType::Land) {
                    return Err(EventError::Unsupported(
                        "entry life rule requires its authored land",
                    ));
                }
                plan.extended = true;
                plan.life = Some(LifeOption {
                    ability: ability.id.clone(),
                    amount: *amount,
                    before: state.player(controller)?.life,
                });
            }
            EntryRule::TappedUnlessControlledBasicType { basic_land_types } => {
                if !definition.card_types.contains(&CardType::Land) {
                    return Err(EventError::Unsupported(
                        "entry subtype rule requires its authored land",
                    ));
                }
                plan.extended = true;
                plan.tapped = !controls_matching_land(
                    state,
                    catalog,
                    controller,
                    proposal.object,
                    basic_land_types,
                )?;
            }
            EntryRule::ChooseColor if plan.color.is_none() => {
                plan.extended = true;
                plan.color = Some(ability.id.clone());
            }
            EntryRule::ChooseColor => {
                return Err(EventError::Unsupported(
                    "competing entry designation rules",
                ));
            }
            EntryRule::ChooseColorExcluding { excluded } if plan.color.is_none() => {
                if catalog.schema_version() < 6 {
                    return Err(EventError::Unsupported(
                        "color-excluding entry choice requires schema-v6",
                    ));
                }
                let _ = offered_entry_colors(Some(*excluded))?;
                plan.extended = true;
                plan.color = Some(ability.id.clone());
                plan.excluded_color = Some(*excluded);
            }
            EntryRule::ChooseColorExcluding { .. } => {
                return Err(EventError::Unsupported(
                    "competing entry designation rules",
                ));
            }
            EntryRule::ChooseSiegeMode => {
                if has_siege_mode_rule {
                    return Err(EventError::Unsupported(
                        "competing siege mode entry choices",
                    ));
                }
                has_siege_mode_rule = true;
                if !definition.has_type(CardType::Battle)
                    || !definition
                        .subtypes
                        .iter()
                        .any(|subtype| subtype.eq_ignore_ascii_case("siege"))
                {
                    return Err(EventError::Invalid(
                        "siege entry mode choice requires a Battle Siege card definition",
                    ));
                }
                plan.extended = true;
                plan.siege_mode = Some(ability.id.clone());
            }
            EntryRule::TappedUnlessControlledBasicTypes {
                basic_land_types,
                minimum_opponents,
            } => {
                plan.extended = true;
                if !basic_land_types.is_empty() {
                    plan.tapped = !controls_matching_land(
                        state,
                        catalog,
                        controller,
                        proposal.object,
                        basic_land_types,
                    )?;
                } else if let Some(minimum) = minimum_opponents {
                    let opponents = state
                        .players()
                        .iter()
                        .filter(|player| player.in_game && player.id != controller)
                        .count();
                    plan.tapped = u64::try_from(opponents)
                        .map_err(|_| EventError::Invalid("opponent count overflow"))?
                        < u64::from(*minimum);
                } else {
                    return Err(EventError::Invalid(
                        "multi-type or opponent-count entry rule requires exactly one condition",
                    ));
                }
            }
            EntryRule::TappedUnlessRevealFromHand {
                subtypes_any,
                unless_controls_subtype,
            } => {
                plan.extended = true;
                if *unless_controls_subtype
                    && controls_any_subtype(
                        state,
                        catalog,
                        controller,
                        proposal.object,
                        subtypes_any,
                    )?
                {
                    plan.tapped = false;
                } else {
                    let candidates = revealable_hand_cards(
                        state,
                        catalog,
                        controller,
                        proposal.object,
                        subtypes_any,
                    )?;
                    if candidates.is_empty() {
                        plan.tapped = true;
                    } else {
                        plan.reveal_hand = Some(RevealHandOption {
                            ability: ability.id.clone(),
                            candidates,
                        });
                    }
                }
            }
            EntryRule::TappedUnlessControlledLandCount {
                metric,
                minimum,
                maximum,
                tapped_when_met,
            } => {
                plan.extended = true;
                let value = evaluate_land_count_metric(
                    state,
                    catalog,
                    controller,
                    proposal.object,
                    *metric,
                )?;
                let met = minimum.is_none_or(|min| value >= i64::from(min))
                    && maximum.is_none_or(|max| value <= i64::from(max));
                plan.tapped = if *tapped_when_met { met } else { !met };
            }
            EntryRule::EntersAsCopy { selection, .. } => {
                if has_copy_rule {
                    return Err(EventError::Unsupported(
                        "competing enters-as-copy replacements",
                    ));
                }
                has_copy_rule = true;
                if selection.zones.as_slice() != [Zone::Battlefield] {
                    return Err(EventError::Unsupported(
                        "enters-as-copy currently requires a battlefield selection domain",
                    ));
                }
                let candidates: Vec<ObjectRef> = select_battlefield(
                    state,
                    catalog,
                    selection,
                    MatchContext {
                        controller,
                        source: Some(proposal.object),
                    },
                )
                .map_err(EventError::Dependency)?
                .into_iter()
                .filter(|&candidate| candidate != proposal.object)
                .collect();
                if !candidates.is_empty() {
                    return Err(EventError::Unsupported(
                        "enters-as-copy with eligible targets requires ZoneChoiceKind::EntryCopy, permanent copy-form installation, and CR 616 EntersCopy wiring in events/zone.rs",
                    ));
                }
            }
            EntryRule::ChooseCreatureType {
                options,
                counter_per_controlled,
            } => {
                if has_creature_type_rule {
                    return Err(EventError::Unsupported(
                        "competing creature-type entry choices",
                    ));
                }
                has_creature_type_rule = true;
                if definition.has_type(CardType::Instant) || definition.has_type(CardType::Sorcery)
                {
                    return Err(EventError::Invalid(
                        "creature-type entry choice requires a permanent card definition",
                    ));
                }
                if counter_per_controlled.is_some() {
                    return Err(EventError::Unsupported(
                        "choose-creature-type with counter_per_controlled requires post-choice counter scaling in events/zone.rs",
                    ));
                }
                plan.extended = true;
                let options = if options.is_empty() && super::chosen_type::requires_receipt(definition) {
                    crate::game::effects::CREATURE_SUBTYPES.iter().map(|name| (*name).to_owned()).collect()
                } else {
                    options.clone()
                };
                plan.creature_type = Some(CreatureTypeOption {
                    ability: ability.id.clone(),
                    options,
                });
            }
            EntryRule::ChoosePlayer { count } => {
                if has_player_rule {
                    return Err(EventError::Unsupported(
                        "competing player entry choices",
                    ));
                }
                has_player_rule = true;
                let live_players: Vec<SeatId> = state
                    .players()
                    .iter()
                    .filter(|player| player.in_game)
                    .map(|player| player.id)
                    .collect();
                if live_players.len() < usize::from(*count) {
                    return Err(EventError::Invalid(
                        "not enough live players for entry player choice",
                    ));
                }
                if *count != 1 {
                    return Err(EventError::Unsupported(
                        "choose-player with count > 1 requires upgrading Card.chosen_player from Option<SeatId> to a bounded seat list",
                    ));
                }
                plan.extended = true;
                plan.player = Some(SeatOption {
                    ability: ability.id.clone(),
                    candidates: live_players,
                });
            }
            EntryRule::ChooseOpponent {
                changes_entry_controller,
                counter_per_controlled_creature,
            } => {
                if has_opponent_rule {
                    return Err(EventError::Unsupported(
                        "competing opponent entry choices",
                    ));
                }
                has_opponent_rule = true;
                let live_opponents: Vec<SeatId> = state
                    .players()
                    .iter()
                    .filter(|player| player.in_game && player.id != controller)
                    .map(|player| player.id)
                    .collect();
                if live_opponents.is_empty() {
                    return Err(EventError::Invalid(
                        "no live opponent available for entry opponent choice",
                    ));
                }
                if *changes_entry_controller {
                    return Err(EventError::Unsupported(
                        "choose-opponent with changes_entry_controller requires controller redirect wiring in ResolvedZoneMove",
                    ));
                }
                if counter_per_controlled_creature.is_some() {
                    return Err(EventError::Unsupported(
                        "choose-opponent with counter_per_controlled_creature requires post-choice counter scaling in events/zone.rs",
                    ));
                }
                plan.extended = true;
                plan.opponent = Some(SeatOption {
                    ability: ability.id.clone(),
                    candidates: live_opponents,
                });
            }
            EntryRule::ModifiesEntryCounters { .. } => {
                // Under CR 614.12, a permanent's own static counter-placement
                // replacement does not modify its own entry before it is on the
                // battlefield; active battlefield modifiers are evaluated below.
            }
            EntryRule::SacrificeLandAsEntry { .. }
            | EntryRule::ExternalEntryTapped { .. }
            | EntryRule::OtherPermanentsEnterWithSourceTapState { .. }
            | EntryRule::ExternalEntryCounters { .. }
            | EntryRule::ControlledLandsEnterUntapped => {
                // Under CR 614.12, a permanent's own external-entry replacement
                // does not apply to its own entry before it is on the
                // battlefield; active battlefield sources are evaluated below.
            }
            EntryRule::SelfGraveyardShuffle
            | EntryRule::GraveyardExileReplacement { .. }
            | EntryRule::SelfDeathToLibrary { .. }
            | EntryRule::NoncastCreatureEntryExile { .. } => {
                // Graveyard exile and noncast entry exile replacements apply in
                // events/zone.rs, not battlefield entry precommit.
            }
            EntryRule::DrawReplacement { .. } | EntryRule::DrawLimit { .. } | EntryRule::RevealFirstDraw => {
                // Draw replacements apply to draw events via draw_progress.rs,
                // not battlefield entry precommit.
            }
            EntryRule::InitialDay => {
                // The exact accepted battlefield arrival establishes day in events/zone.rs.
            }
            EntryRule::EntersPrepared => {
                plan.prepared = true;
            }
            EntryRule::ReadAhead { chapters } => {
                if plan.read_ahead.is_some() {
                    return Err(EventError::Unsupported(
                        "competing read ahead entry choices",
                    ));
                }
                if chapters.is_empty()
                    || chapters[0] == 0
                    || chapters.windows(2).any(|pair| pair[0] >= pair[1])
                {
                    return Err(EventError::Invalid(
                        "read ahead chapters must be nonempty, positive, and strictly increasing",
                    ));
                }
                plan.extended = true;
                plan.read_ahead = Some(ReadAheadOption {
                    ability: ability.id.clone(),
                    chapters: chapters.clone(),
                    provider: None,
                });
            }
        }
    }
    if catalog.schema_version() >= 6 {
        use crate::game::artifacts::{ControllerRelation, ObjectPredicate, RecipientBinding};
        use crate::game::layers::{CharacteristicRead, active_source_abilities};
        let creature = transformed_face.map_or_else(
            || definition.has_type(CardType::Creature),
            |face| face.card_types.contains(&CardType::Creature),
        );
        if creature {
            let read = CharacteristicRead::new(state, catalog);
            let common = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                ..Default::default()
            };
            let nontoken = ObjectPredicate { token: Some(false), ..common.clone() };
            let spiders = ObjectPredicate {
                exclude_source: true, subtypes_any: vec!["spider".into()], ..common
            };
            let subtypes = transformed_face.map_or(&definition.subtypes, |face| &face.subtypes);
            let keywords = transformed_face.map_or(&definition.keywords, |face| &face.keywords);
            let printed_spider = subtypes.iter().any(|s| s.eq_ignore_ascii_case("spider"))
                || keywords.contains(&Keyword::Changeling);
            for source in state.battlefield() {
                if source.controller != controller || source.reference() == proposal.object
                    || source.phased_out || source.face_down { continue; }
                let Some(active) = active_source_abilities(&read, source.reference())
                    .map_err(EventError::Dependency)? else { continue };
                for ability in active.programs {
                    let AbilityKind::Continuous { modifier } = &ability.kind else { continue };
                    let RecipientBinding::Battlefield { predicate } = &modifier.recipients else { continue };
                    if modifier.modifier.keywords.as_slice() != [Keyword::Riot] { continue; }
                    let matches = (predicate == &nontoken && before.physical.is_some())
                        || (predicate == &spiders && (printed_spider || (!transformed &&
                            current_characteristics(state, catalog, proposal.object)
                                .map_err(EventError::Dependency)?.is_some_and(|facts|
                                    facts.all_creature_types || facts.subtypes.iter().any(|s| s.eq_ignore_ascii_case("spider"))))));
                    if matches {
                        if plan.riot.as_ref().is_some_and(|r| r.amount != 1)
                            || plan.granted_riot.iter().any(|(provider, _)| *provider == source.reference())
                        {
                            return Err(EventError::Unsupported("ambiguous granted riot occurrence"));
                        }
                        plan.granted_riot.push((source.reference(), ability.id.clone()));
                        plan.extended = true;
                    }
                }
            }
        }
    }
    if catalog.schema_version() == 6 && plan.read_ahead.is_none()
        && let Some(last) = transformed_face.map_or(definition.saga_final_chapter, |face| face.saga_final_chapter)
    {
        plan.read_ahead = granted_read_ahead(state, catalog, proposal.object, controller, last)?;
        plan.extended |= plan.read_ahead.is_some();
    }
    let form_preview;
    let definition = if let Some(form) = reanimated_form {
        use crate::game::artifacts::instruction::ReanimatedForm;
        form_preview = {
            let mut prospective = definition.clone();
            if (form == ReanimatedForm::FlyingSpiritCreature || prospective.has_type(CardType::Creature)
                || prospective.has_type(CardType::Kindred))
                && !prospective.subtypes.iter().any(|kind| kind == form.subtype())
            {
                prospective.subtypes.push(form.subtype().into());
            }
            if form == ReanimatedForm::BlackZombie && !prospective.colors.contains(&ManaColor::Black) {
                prospective.colors.push(ManaColor::Black);
            }
            if form == ReanimatedForm::FlyingSpiritCreature {
                if !prospective.card_types.contains(&CardType::Creature) {
                    prospective.card_types.push(CardType::Creature);
                }
                if !prospective.keywords.contains(&Keyword::Flying) {
                    prospective.keywords.push(Keyword::Flying);
                }
                prospective.power = Some(1);
                prospective.toughness = Some(1);
            }
            prospective
        };
        &form_preview
    } else {
        definition
    };
    apply_battlefield_external_entry_tapped(
        state,
        catalog,
        controller,
        proposal.object,
        definition,
        &mut plan,
    )?;
    external_tap_state::apply(state, catalog, proposal.object, &mut plan)?;
    apply_battlefield_controlled_lands_enter_untapped(
        state,
        catalog,
        controller,
        proposal.object,
        definition,
        &mut plan,
    )?;
    apply_battlefield_external_entry_counters(
        state,
        catalog,
        controller,
        proposal.object,
        definition,
        &mut plan,
    )?;
    if reanimated_form == Some(crate::game::artifacts::instruction::ReanimatedForm::FlyingSpiritCreature) {
        push_planned_counter(&mut plan, EntryCounters { kind: CounterKind::Finality, amount: 1 })?;
        plan.extended = true;
    }
    if counterless_stun_return {
        // Installed as part of entry, before replacement modifiers and before
        // the public arrival. This is independent of the resulting card types.
        push_planned_counter(&mut plan, EntryCounters { kind: CounterKind::Stun, amount: 2 })?;
        plan.extended = true;
    }
    if distinct_land_entry {
        let read = crate::game::layers::CharacteristicRead::new(state, catalog);
        let mut names = std::collections::BTreeSet::new();
        for land in state.battlefield().filter(|c| c.controller == controller && !c.phased_out) {
            if let Some(facts) = read.current(land.reference()).map_err(EventError::Dependency)?
                && facts.has_type(CardType::Land) && !facts.name.is_empty()
            {
                names.insert(facts.name);
            }
        }
        let amount = u32::try_from(names.len())
            .map_err(|_| EventError::Invalid("distinct land count overflow"))?;
        add_distinct_land_counters(&mut plan, definition, amount)?;
    }
    if throne_entry {
        push_planned_counter(&mut plan, EntryCounters { kind: CounterKind::PlusOnePlusOne, amount: 3 })?;
        plan.extended = true;
    }
    if let Some(counter) = fixed_entry_counter {
        push_planned_counter(&mut plan, EntryCounters { kind: counter.kind, amount: counter.count })?;
        plan.extended = true;
    }
    if catalog.schema_version() >= 6 && before.origin == Zone::Stack {
        let result = mana_spend::paid_entry_mana(state, before.object)?;
        plan.mana_paid_haste = result.haste;
        if result.plus_one_counters > 0 {
            push_planned_counter(&mut plan, EntryCounters {
                kind: CounterKind::PlusOnePlusOne,
                amount: result.plus_one_counters,
            })?;
        }
        plan.extended |= result.haste.is_some() || result.plus_one_counters > 0;
    }
    if plan.riot.is_none() && plan.granted_riot.is_empty()
        && (plan.counters.is_some() || plan.keyword_counter.is_some() || plan.keyword_choice.is_some())
    {
        apply_battlefield_entry_counter_modifiers(
            state,
            catalog,
            controller,
            proposal.object,
            definition,
            throne_entry,
            &mut plan,
        )?;
    }
    Ok(Some(plan))
}

/// Shared CR 614.12 stack-spell receipt verifier for both kicked and X-based
/// self-entry counter rules. Non-stack arrivals yield ``Ok(None)``. Stack
/// arrivals fail closed if the resolving spell, paid cost receipt, or
/// committed ``SpellCast`` announcement is missing, mismatched, or forged.
fn verified_stack_spell_receipt<'a>(
    state: &'a State,
    definition: &'a CardDefinition,
    proposal: &ZoneProposal,
    before: &ZoneDeparture,
) -> Result<Option<(&'a PaidCostReceipt, &'a AbilityDefinition, bool)>, EventError> {
    if before.origin != Zone::Stack {
        return Ok(None);
    }
    let entry = stack(state)
        .iter()
        .find(|candidate| {
            candidate.object.kind == StackKind::Spell
                && candidate.object.source == Some(before.object)
                && candidate.object.source == Some(proposal.object)
        })
        .ok_or(EventError::Invalid(
            "self-entry counter rule requires its resolving stack spell",
        ))?;
    let paid = entry.paid_cost.as_ref().ok_or(EventError::Invalid(
        "self-entry counter rule requires a paid cost receipt",
    ))?;
    if paid.payer != entry.object.controller
        || paid.announced_source.id != before.object.id
        || paid.announced_source.incarnation.checked_add(1) != Some(before.object.incarnation)
        || entry.object.program.ability.as_deref() != Some(paid.ability.as_str())
    {
        return Err(EventError::Invalid(
            "paid entry receipt does not bind the resolving stack spell",
        ));
    }
    let spell_ability = definition
        .abilities
        .iter()
        .find(|ability| {
            ability.id == paid.ability
                && matches!(
                    ability.kind,
                    AbilityKind::Spell
                        | AbilityKind::OverloadedSpell { .. }
                        | AbilityKind::CleavedSpell { .. }
                        | AbilityKind::AwakenedSpell { .. }
                )
        })
        .ok_or(EventError::Invalid(
            "paid entry receipt names an unknown spell ability",
        ))?;
    let priced = crate::game::artifacts::cast_permissions::priced_spell(
        definition, spell_ability, paid.declaration.cast_method,
    ).map_err(EventError::Dependency)?;
    paid.validate_for(priced.costs.as_ref())
        .map_err(EventError::Dependency)?;
    let cast_event = entry.action_announcement.ok_or(EventError::Invalid(
        "self-entry spell lacks its committed SpellCast announcement",
    ))?;
    let kicker_event = match event_at(state, cast_event).map(|row| &row.kind) {
        Some(EventKind::SpellCast {
            seat,
            source,
            ability,
            spent,
            kicker_paid,
            addons,
            ..
        }) if *seat == paid.payer
            && *source == before.object
            && ability == &paid.ability
            && *spent == paid.mana_spent
            && addons == &paid.declaration.addons =>
        {
            *kicker_paid
        }
        _ => {
            return Err(EventError::Invalid(
                "paid entry receipt differs from its committed SpellCast event",
            ));
        }
    };
    Ok(Some((paid, spell_ability, kicker_event)))
}

#[allow(clippy::too_many_arguments)]
fn resolve_threshold_entry_counters(
    state: &State,
    catalog: &Catalog,
    definition: &CardDefinition,
    proposal: &ZoneProposal,
    before: &ZoneDeparture,
    controller: SeatId,
    amount: u32,
    source: crate::game::artifacts::entry::ThresholdEntrySource,
    minimum: u32,
    comparison: crate::game::artifacts::entry::ThresholdEntryComparison,
) -> Result<u32, EventError> {
    use crate::game::artifacts::entry::{ThresholdEntryComparison, ThresholdEntrySource};
    use crate::game::artifacts::quantity::{
        QueryDomain, QueryQuantity, QueryReduction, TurnMetric, ZoneScope,
    };
    let read_metric = |metric: TurnMetric| -> Result<i64, EventError> {
        let quantity = QueryQuantity {
            domain: QueryDomain::TurnHistory(metric),
            predicate: crate::game::artifacts::ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        };
        read_quantity_wide(
            state,
            catalog,
            &quantity,
            MatchContext {
                controller,
                source: Some(proposal.object),
            },
            ReadStage::StablePublic,
        )
        .map(|opt| opt.unwrap_or(0))
        .map_err(EventError::Dependency)
    };
    let raw: i64 = match source {
        ThresholdEntrySource::ControllerAttacked => read_metric(TurnMetric::OpponentsAttacked)?,
        ThresholdEntrySource::CreaturesDied => read_metric(TurnMetric::CreaturesDied {
            scope: ZoneScope::AllPlayers,
        })?,
        ThresholdEntrySource::ControllerPermanentsLeft => read_metric(TurnMetric::PermanentsLeft {
            scope: ZoneScope::Controller,
            exclude_lands: false,
        })?,
        ThresholdEntrySource::OpponentsLifeLost => read_metric(TurnMetric::LifeLost {
            scope: ZoneScope::Opponent,
        })?,
        // CR / Effortless Master: counts its own cast spell toward minimum=2.
        ThresholdEntrySource::ControllerSpellsCast => read_metric(TurnMetric::SpellsCast {
            scope: ZoneScope::Controller,
        })?,
        ThresholdEntrySource::ManaWasSpent => {
            let cast = verified_stack_spell_receipt(state, definition, proposal, before)?;
            i64::from(cast.is_some_and(|(paid, _, _)| paid.mana_spent.iter().any(|n| *n > 0)))
        }
        ThresholdEntrySource::ManaColorsSpent =>
            i64::from(resolve_sunburst_entry_counters(state, definition, proposal, before)?),
        ThresholdEntrySource::ManaOfColorSpent(color) => {
            match verified_stack_spell_receipt(state, definition, proposal, before)? {
                None => 0,
                Some((paid, _, _)) => i64::from(paid.mana_spent[color.index()]),
            }
        }
        ThresholdEntrySource::CastFromHand => {
            if verified_stack_spell_receipt(state, definition, proposal, before)?.is_none() {
                0
            } else {
                let from_hand = stack(state)
                    .iter()
                    .find(|c| {
                        c.object.kind == StackKind::Spell
                            && c.object.source == Some(before.object)
                    })
                    .and_then(|c| c.action_announcement)
                    .and_then(|ev_id| event_at(state, ev_id))
                    .is_some_and(|row| {
                        matches!(row.kind, EventKind::SpellCast { origin: Zone::Hand, .. })
                    });
                i64::from(from_hand)
            }
        }
        ThresholdEntrySource::Escaped => {
            match verified_stack_spell_receipt(state, definition, proposal, before)? {
                None => 0,
                Some((paid, _, _)) => i64::from(
                    paid.declaration.cast_method
                        == crate::game::artifacts::CastMethod::Escape,
                ),
            }
        }
    };
    let met = match comparison {
        ThresholdEntryComparison::AtLeast => raw >= i64::from(minimum),
        ThresholdEntryComparison::Below => raw < i64::from(minimum),
    };
    Ok(if met { amount } else { 0 })
}

fn resolve_sunburst_entry_counters(
    state: &State,
    definition: &CardDefinition,
    proposal: &ZoneProposal,
    before: &ZoneDeparture,
) -> Result<u32, EventError> {
    let Some((paid, _, _)) = verified_stack_spell_receipt(state, definition, proposal, before)?
    else {
        return Ok(0);
    };
    u32::try_from(paid.mana_colors_spent().count())
        .map_err(|_| EventError::Invalid("sunburst color count overflow"))
}

fn measured_entry_count(
    state: &State, catalog: &Catalog, definition: &CardDefinition,
    proposal: &ZoneProposal, before: &ZoneDeparture, controller: SeatId,
    measure: crate::game::artifacts::entry::EntryCounterMeasure,
) -> Result<u32, EventError> {
    use crate::game::artifacts::entry::EntryCounterMeasure as Measure;
    use crate::game::artifacts::quantity::{QueryQuantity, QueryReduction};
    use crate::game::layers::CharacteristicRead;
    let overflow = || EventError::Invalid("entry counter measurement overflow");
    match measure {
        Measure::ManaSpent => {
            let Some((paid, _, _)) = verified_stack_spell_receipt(state, definition, proposal, before)?
                else { return Ok(0) };
            return paid.total_mana_spent().map_err(|_| overflow());
        }
        Measure::PaidColors | Measure::TwicePaidColors => {
            let colors = resolve_sunburst_entry_counters(state, definition, proposal, before)?;
            return colors.checked_mul(if measure == Measure::TwicePaidColors { 2 } else { 1 })
                .ok_or_else(overflow);
        }
        Measure::ControllerLife => return Ok(state.player(controller)?.life.max(0) as u32),
        Measure::GreatestOpponentDrawCount => {
            let quantity = QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::CardsDrawn { scope: ZoneScope::Controller }),
                predicate: Default::default(), reduction: QueryReduction::Count,
            };
            let mut highest = 0;
            for seat in state.live_seats().filter(|seat| *seat != controller) {
                let draws = read_quantity_wide(state, catalog, &quantity,
                    MatchContext { controller: seat, source: None }, ReadStage::StablePublic)
                    .map_err(EventError::Dependency)?
                    .ok_or(EventError::Invalid("opponent draw count unavailable"))?;
                highest = highest.max(u32::try_from(draws).map_err(|_| overflow())?);
            }
            return Ok(highest);
        }
        _ => {}
    }
    let read = CharacteristicRead::new(state, catalog);
    let mut total = 0i64;
    let mut counts = std::collections::BTreeMap::<SeatId,u32>::new();
    for card in state.battlefield() {
        if card.phased_out || card.reference() == proposal.object { continue; }
        let Some(facts) = read.current(card.reference()).map_err(EventError::Dependency)? else { continue };
        if !facts.has_type(CardType::Creature) { continue; }
        if measure == Measure::GreatestCreatureCount {
            let n = counts.entry(facts.controller).or_default();
            *n = n.checked_add(1).ok_or_else(overflow)?;
            total = total.max(i64::from(*n));
            continue;
        }
        if facts.controller != controller { continue; }
        let add = match measure {
            Measure::GreatestControlledPower | Measure::GreatestControlledOrGraveyardPower => {
                total = total.max(i64::from(facts.power.unwrap_or(0)));
                continue;
            }
            Measure::RedAndGreenCreatures => i64::from(facts.colors.contains(&ManaColor::Red))
                + i64::from(facts.colors.contains(&ManaColor::Green)),
            Measure::ControlledPlusOneCounters => i64::from(state.counter_count(card.reference(), "+1/+1")?),
            Measure::ControlledToughness => i64::from(facts.toughness.unwrap_or(0)),
            _ => return Err(EventError::Invalid("invalid creature measurement")),
        };
        total = total.checked_add(add).ok_or_else(overflow)?;
    }
    if measure == Measure::GreatestControlledOrGraveyardPower {
        for &id in state.objects_in(controller, Zone::Graveyard) {
            let Some(card) = state.card(id) else { continue };
            if !card.kind.is_card() { continue; }
            let Some(facts) = read.current(card.reference()).map_err(EventError::Dependency)? else { continue };
            if facts.has_type(CardType::Creature) {
                total = total.max(i64::from(facts.power.unwrap_or(0)));
            }
        }
    }
    u32::try_from(total.max(0)).map_err(|_| overflow())
}

fn resolve_multikicked_entry_counters(
    state: &State,
    definition: &CardDefinition,
    proposal: &ZoneProposal,
    before: &ZoneDeparture,
) -> Result<u32, EventError> {
    let Some((paid, spell_ability, _)) =
        verified_stack_spell_receipt(state, definition, proposal, before)?
    else {
        return Ok(0);
    };
    let Some(cost) = spell_ability.costs.as_ref() else {
        return Err(EventError::Invalid(
            "multikicker entry counter requires an authored repeatable addon cost",
        ));
    };
    match cost.addons.as_slice() {
        [] => Err(EventError::Invalid(
            "multikicker entry counter requires an authored repeatable addon cost",
        )),
        [addon] => paid
            .checked_addon_count(Some(cost), addon.slot)
            .map_err(EventError::Dependency),
        _ => Err(EventError::Unsupported(
            "multikicker entry counter supports only one repeatable addon slot",
        )),
    }
}

fn resolve_kicked_entry_counters(
    state: &State,
    definition: &CardDefinition,
    proposal: &ZoneProposal,
    before: &ZoneDeparture,
    spec: KickerEntryCounterSpec,
) -> Result<u32, EventError> {
    spec.validate().map_err(EventError::Dependency)?;
    let Some((paid, spell_ability, kicker_event)) =
        verified_stack_spell_receipt(state, definition, proposal, before)?
    else {
        return Ok(0);
    };
    let amount = spec
        .counters_for(paid, spell_ability.costs.as_ref())
        .map_err(EventError::Dependency)?;
    if amount == 0 {
        return Ok(0);
    }
    if !kicker_event {
        return Err(EventError::Invalid(
            "kicked entry receipt differs from its committed SpellCast event",
        ));
    }
    Ok(amount)
}

/// Count how many `EventKind::SpellCast` rows in the current turn represent
/// the entering stack object itself within `scope` relative to `controller`.
/// Used for self-exclusion on `TurnMetric::SpellsCast` dynamic entry counters
/// (e.g., Storm Entity: "enters with a +1/+1 counter on it for each other spell
/// cast this turn").
fn current_turn_self_spell_cast_count(
    state: &State,
    controller: SeatId,
    entering: ObjectRef,
    scope: ZoneScope,
) -> Result<i64, EventError> {
    let current_turn = state.turn_sequence();
    let journal = super::journal(state);
    let mut self_count = 0i64;
    if super::has_event_time(state) {
        for row in journal {
            let stamp = super::event_time(state, row.id).ok_or(EventError::Invalid(
                "event time index lacks a retained journal row",
            ))?;
            if stamp.turn_sequence != current_turn {
                continue;
            }
            if let EventKind::SpellCast { seat, source, .. } = &row.kind
                && *source == entering
                && scope.matches(controller, *seat)
            {
                self_count = self_count
                    .checked_add(1)
                    .ok_or(EventError::Invalid("self spell cast count overflow"))?;
            }
        }
        return Ok(self_count);
    }
    let mut seen_turn = (current_turn == 0).then_some(0);
    let mut found_current = current_turn == 0;
    for row in journal {
        if let EventKind::Scheduler(SchedulerEvent::TurnBegan { number, .. }) = &row.kind {
            seen_turn = Some(*number);
            if *number == current_turn {
                found_current = true;
            }
            continue;
        }
        if seen_turn == Some(current_turn)
            && let EventKind::SpellCast { seat, source, .. } = &row.kind
            && *source == entering
            && scope.matches(controller, *seat)
        {
            self_count = self_count
                .checked_add(1)
                .ok_or(EventError::Invalid("self spell cast count overflow"))?;
        }
    }
    if !found_current {
        return Err(EventError::Invalid(
            "turn history lacks its current turn boundary",
        ));
    }
    Ok(self_count)
}

#[allow(clippy::too_many_arguments)]
fn resolve_dynamic_entry_counters(
    state: &State,
    catalog: &Catalog,
    definition: &CardDefinition,
    proposal: &ZoneProposal,
    before: &ZoneDeparture,
    controller: SeatId,
    amount: &AmountExpr,
    coefficient: u32,
    offset: u32,
) -> Result<u32, EventError> {
    let raw = match amount {
        AmountExpr::Captured(BoundAmountRef::AnnouncedX) => {
            match verified_stack_spell_receipt(state, definition, proposal, before)? {
                None => 0i64,
                Some((paid, _, _)) => {
                    let announced_x = paid.declaration.announced_x.ok_or(EventError::Invalid(
                        "dynamic X entry counter requires an announced X cost declaration",
                    ))?;
                    i64::from(announced_x)
                }
            }
        }
        AmountExpr::PublicQuery {
            quantity,
            read: ObjectRead::Current,
        } => {
            let value = read_quantity_wide(
                state,
                catalog,
                quantity,
                MatchContext {
                    controller,
                    source: Some(proposal.object),
                },
                ReadStage::StablePublic,
            )
            .map_err(EventError::Dependency)?
            .ok_or(EventError::Invalid(
                "dynamic entry counter public query is unavailable",
            ))?;
            if before.origin == Zone::Stack
                && let QueryDomain::TurnHistory(TurnMetric::SpellsCast { scope }) = &quantity.domain
            {
                let self_count = current_turn_self_spell_cast_count(
                    state,
                    controller,
                    before.object,
                    *scope,
                )?;
                value.checked_sub(self_count).ok_or(EventError::Invalid(
                    "turn spell count underflow during self-exclusion",
                ))?
            } else {
                value
            }
        }
        _ => {
            return Err(EventError::Unsupported(
                "unsupported dynamic entry counter amount source",
            ));
        }
    };
    compute_dynamic_entry_amount(raw, coefficient, offset).map_err(EventError::Dependency)
}

fn has_subtype_label(subtypes: &[String], expected: &str) -> bool {
    subtypes
        .iter()
        .any(|subtype| subtype.eq_ignore_ascii_case(expected))
}

fn add_distinct_land_counters(
    plan: &mut EntryPlan,
    definition: &CardDefinition,
    amount: u32,
) -> Result<(), EventError> {
    let creature = definition.has_type(CardType::Creature);
    let spacecraft = has_subtype_label(&definition.subtypes, "spacecraft");
    if !creature && !spacecraft {
        return Err(EventError::Invalid("distinct-land entry lost its qualifying card"));
    }
    if creature {
        push_planned_counter(plan, EntryCounters { kind: CounterKind::PlusOnePlusOne, amount })?;
    }
    if spacecraft {
        push_planned_counter(plan, EntryCounters { kind: CounterKind::Charge, amount })?;
    }
    plan.extended = true;
    Ok(())
}

fn card_type_matches_label(card_type: CardType, label: &str) -> bool {
    let expected = match card_type {
        CardType::Land => "land",
        CardType::Creature => "creature",
        CardType::Artifact => "artifact",
        CardType::Enchantment => "enchantment",
        CardType::Instant => "instant",
        CardType::Sorcery => "sorcery",
        CardType::Planeswalker => "planeswalker",
        CardType::Battle => "battle",
        CardType::Kindred => "kindred",
        CardType::Dungeon => "dungeon",
    };
    expected.eq_ignore_ascii_case(label)
}

fn definition_matches_type_label(definition: &CardDefinition, label: &str) -> bool {
    definition
        .card_types
        .iter()
        .any(|&card_type| card_type_matches_label(card_type, label))
        || has_subtype_label(&definition.subtypes, label)
}

fn controls_matching_land(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    entering: ObjectRef,
    types: &[BasicLandType],
) -> Result<bool, EventError> {
    for &id in state.objects_in(controller, Zone::Battlefield) {
        let card = state
            .card(id)
            .ok_or(EventError::Invalid("entry land check roster is stale"))?;
        let reference = card.reference();
        if reference == entering || card.phased_out || card.face_down {
            continue;
        }
        let Some(facts) =
            current_characteristics(state, catalog, reference).map_err(EventError::Dependency)?
        else {
            continue;
        };
        if facts.controller == controller
            && facts.has_type(CardType::Land)
            && types
                .iter()
                .any(|kind| has_subtype_label(&facts.subtypes, kind.as_str()))
        {
            return Ok(true);
        }
    }
    Ok(false)
}

fn controls_any_subtype(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    entering: ObjectRef,
    subtypes_any: &[String],
) -> Result<bool, EventError> {
    for &id in state.objects_in(controller, Zone::Battlefield) {
        let card = state
            .card(id)
            .ok_or(EventError::Invalid("entry subtype check roster is stale"))?;
        let reference = card.reference();
        if reference == entering || card.phased_out || card.face_down {
            continue;
        }
        let Some(facts) =
            current_characteristics(state, catalog, reference).map_err(EventError::Dependency)?
        else {
            continue;
        };
        if facts.controller == controller
            && subtypes_any
                .iter()
                .any(|expected| has_subtype_label(&facts.subtypes, expected))
        {
            return Ok(true);
        }
    }
    Ok(false)
}

fn revealable_hand_cards(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    entering: ObjectRef,
    subtypes_any: &[String],
) -> Result<Vec<ObjectRef>, EventError> {
    let mut candidates = Vec::new();
    for &id in state.objects_in(controller, Zone::Hand) {
        let card = state
            .card(id)
            .ok_or(EventError::Invalid("entry hand reveal roster is stale"))?;
        if card.reference() == entering {
            continue;
        }
        let definition = catalog
            .card(&card.definition)
            .ok_or(EventError::Invalid("hand card has no loaded definition"))?;
        if subtypes_any
            .iter()
            .any(|expected| has_subtype_label(&definition.subtypes, expected))
        {
            candidates.push(card.reference());
        }
    }
    Ok(candidates)
}

fn count_controlled_battlefield(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    entering: ObjectRef,
    predicate: impl Fn(&Card, &CharacteristicFacts) -> bool,
) -> Result<i64, EventError> {
    let mut count = 0i64;
    for &id in state.objects_in(controller, Zone::Battlefield) {
        let card = state
            .card(id)
            .ok_or(EventError::Invalid("entry count check roster is stale"))?;
        let reference = card.reference();
        if reference == entering || card.phased_out {
            continue;
        }
        let Some(facts) =
            current_characteristics(state, catalog, reference).map_err(EventError::Dependency)?
        else {
            continue;
        };
        if facts.controller == controller && predicate(card, &facts) {
            count = count
                .checked_add(1)
                .ok_or(EventError::Invalid("entry metric count overflow"))?;
        }
    }
    Ok(count)
}

fn card_is_printed_basic(state: &State, catalog: &Catalog, card: &Card) -> bool {
    let definition_id = state
        .copied_token_form(card.reference())
        .map_or(&card.definition, |form| &form.definition);
    catalog
        .card(definition_id)
        .is_some_and(|definition| definition.basic)
}

fn evaluate_land_count_metric(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    entering: ObjectRef,
    metric: LandCountMetric,
) -> Result<i64, EventError> {
    match metric {
        LandCountMetric::ControllerLands => {
            count_controlled_battlefield(state, catalog, controller, entering, |_, facts| {
                facts.has_type(CardType::Land)
            })
        }
        LandCountMetric::ControllerBasicLands => {
            count_controlled_battlefield(state, catalog, controller, entering, |card, facts| {
                facts.has_type(CardType::Land) && card_is_printed_basic(state, catalog, card)
            })
        }
        LandCountMetric::ControllerPlains => {
            count_controlled_battlefield(state, catalog, controller, entering, |_, facts| {
                facts.has_type(CardType::Land) && has_subtype_label(&facts.subtypes, "plains")
            })
        }
        LandCountMetric::ControllerIslands => {
            count_controlled_battlefield(state, catalog, controller, entering, |_, facts| {
                facts.has_type(CardType::Land) && has_subtype_label(&facts.subtypes, "island")
            })
        }
        LandCountMetric::ControllerSwamps => {
            count_controlled_battlefield(state, catalog, controller, entering, |_, facts| {
                facts.has_type(CardType::Land) && has_subtype_label(&facts.subtypes, "swamp")
            })
        }
        LandCountMetric::ControllerMountains => {
            count_controlled_battlefield(state, catalog, controller, entering, |_, facts| {
                facts.has_type(CardType::Land) && has_subtype_label(&facts.subtypes, "mountain")
            })
        }
        LandCountMetric::ControllerForests => {
            count_controlled_battlefield(state, catalog, controller, entering, |_, facts| {
                facts.has_type(CardType::Land) && has_subtype_label(&facts.subtypes, "forest")
            })
        }
        LandCountMetric::ControllerLegendaryCreatures => {
            count_controlled_battlefield(state, catalog, controller, entering, |_, facts| {
                facts.legendary && facts.has_type(CardType::Creature)
            })
        }
        LandCountMetric::ControllerLegendaryGreenCreatures => {
            count_controlled_battlefield(state, catalog, controller, entering, |_, facts| {
                facts.legendary
                    && facts.has_type(CardType::Creature)
                    && facts.colors.contains(&ManaColor::Green)
            })
        }
        LandCountMetric::ControllerMountsOrVehicles => {
            count_controlled_battlefield(state, catalog, controller, entering, |_, facts| {
                has_subtype_label(&facts.subtypes, "mount")
                    || has_subtype_label(&facts.subtypes, "vehicle")
            })
        }
        LandCountMetric::ControllerPlaneswalkers => {
            count_controlled_battlefield(state, catalog, controller, entering, |_, facts| {
                facts.has_type(CardType::Planeswalker)
            })
        }
        LandCountMetric::ControllerEquipment => {
            count_controlled_battlefield(state, catalog, controller, entering, |_, facts| {
                has_subtype_label(&facts.subtypes, "equipment")
            })
        }
        LandCountMetric::OpponentLands => {
            let mut count = 0i64;
            for card in state.battlefield() {
                let reference = card.reference();
                if reference == entering || card.phased_out {
                    continue;
                }
                let Some(facts) = current_characteristics(state, catalog, reference)
                    .map_err(EventError::Dependency)?
                else {
                    continue;
                };
                if facts.controller != controller
                    && state.player(facts.controller)?.in_game
                    && facts.has_type(CardType::Land)
                {
                    count = count
                        .checked_add(1)
                        .ok_or(EventError::Invalid("opponent land count overflow"))?;
                }
            }
            Ok(count)
        }
        LandCountMetric::MinimumPlayerLife => state
            .players()
            .iter()
            .filter(|player| player.in_game)
            .map(|player| i64::from(player.life))
            .min()
            .ok_or(EventError::Invalid(
                "minimum life entry condition requires a live player",
            )),
        LandCountMetric::ControllerActiveTurnNumber => {
            if state.active_player() != controller {
                Ok(0)
            } else {
                i64::try_from(state.player(controller)?.turns_begun)
                    .map_err(|_| EventError::Invalid("controller turn count overflow"))
            }
        }
        LandCountMetric::ControllerIsActive => Ok(i64::from(state.active_player() == controller)),
    }
}

pub(super) fn modify_entry_counter_amount(
    amount: u32,
    multiplier: u32,
    additional: i32,
    halve_round_down: bool,
) -> Result<u32, EventError> {
    if amount == 0 {
        return Ok(0);
    }
    if halve_round_down {
        if multiplier != 1 || additional != 0 {
            return Err(EventError::Invalid(
                "halving counter replacement cannot also scale or add counters",
            ));
        }
        return Ok(amount / 2);
    }
    let scaled = i64::from(amount)
        .checked_mul(i64::from(multiplier))
        .and_then(|value| value.checked_add(i64::from(additional)))
        .ok_or(EventError::Invalid("modified entry counter amount overflow"))?;
    if scaled <= 0 {
        return Ok(0);
    }
    u32::try_from(scaled).map_err(|_| EventError::Invalid("modified entry counter amount overflow"))
}

fn matches_entry_counter_modifier_def(
    condition: &CounterReplacementCondition,
    source: ObjectRef,
    source_controller: SeatId,
    target: ObjectRef,
    target_controller: SeatId,
    target_definition: &CardDefinition,
    counter: CounterKind,
    placing_player: SeatId,
    known_effect: bool,
) -> Result<bool, EventError> {
    if !condition
        .target_kinds
        .contains(&EntryCounterTargetKind::Permanent)
    {
        return Ok(false);
    }
    if (condition.exclude_source && target == source)
        || (condition.only_source && target != source)
    {
        return Ok(false);
    }
    match condition.placing_player_relation {
        EntryCounterRelation::Any => {}
        EntryCounterRelation::SourceController if placing_player == source_controller => {}
        EntryCounterRelation::Opponent if placing_player != source_controller => {}
        _ => return Ok(false),
    }
    match condition.target_controller_relation {
        EntryCounterRelation::Any => {}
        EntryCounterRelation::SourceController if target_controller == source_controller => {}
        EntryCounterRelation::Opponent if target_controller != source_controller => {}
        _ => return Ok(false),
    }
    if !condition.counter_names.is_empty() && !condition.counter_names.contains(&counter) {
        return Ok(false);
    }
    if !condition
        .target_types_all
        .iter()
        .all(|label| definition_matches_type_label(target_definition, label))
    {
        return Ok(false);
    }
    if !condition.target_types_any.is_empty()
        && !condition
            .target_types_any
            .iter()
            .any(|label| definition_matches_type_label(target_definition, label))
    {
        return Ok(false);
    }
    if condition.effect_scope == EntryCounterEffectScope::EffectOnly && !known_effect {
        return Err(EventError::Unsupported(
            "effect-scoped entry counter modifier requires exact counter placement provenance",
        ));
    }
    Ok(true)
}

fn apply_battlefield_external_entry_tapped(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    entering: ObjectRef,
    entering_definition: &CardDefinition,
    plan: &mut EntryPlan,
) -> Result<(), EventError> {
    for card in state.battlefield() {
        let reference = card.reference();
        if reference == entering || card.phased_out || card.face_down {
            continue;
        }
        if !state.player(card.controller)?.in_game {
            continue;
        }
        let source_definition_id = state
            .copied_token_form(reference)
            .map_or(&card.definition, |form| &form.definition);
        let source_definition = catalog.card(source_definition_id).ok_or(EventError::Invalid(
            "external entry tapped source has no loaded definition",
        ))?;
        for ability in source_definition.live_programs(card) {
            let AbilityKind::Entry {
                rule:
                    EntryRule::ExternalEntryTapped {
                        source_relation,
                        types_any,
                        subject_queries,
                    },
            } = &ability.kind
            else {
                continue;
            };
            let relation_matches = match source_relation {
                ExternalEntryRelation::All => true,
                ExternalEntryRelation::Controller => controller == card.controller,
                ExternalEntryRelation::Opponents => controller != card.controller,
            };
            if !relation_matches {
                continue;
            }
            let subject_matches = if !subject_queries.is_empty() {
                subject_queries.iter().any(|query| {
                    query
                        .types_all
                        .iter()
                        .all(|label| definition_matches_type_label(entering_definition, label))
                        && query.excluded_supertypes.iter().all(|st| match st.as_str() {
                            "basic" => !entering_definition.basic,
                            "legendary" => !entering_definition.legendary,
                            "snow" => !entering_definition.snow,
                            "world" => !entering_definition.world,
                            _ => false,
                        })
                })
            } else {
                types_any.is_empty()
                    || types_any
                        .iter()
                        .any(|label| definition_matches_type_label(entering_definition, label))
            };
            if !subject_matches {
                continue;
            }
            plan.tapped = true;
            plan.extended = true;
            return Ok(());
        }
    }
    Ok(())
}

fn apply_battlefield_controlled_lands_enter_untapped(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    entering: ObjectRef,
    entering_definition: &CardDefinition,
    plan: &mut EntryPlan,
) -> Result<(), EventError> {
    if !entering_definition.has_type(CardType::Land) {
        return Ok(());
    }
    for card in state.battlefield() {
        let reference = card.reference();
        if reference == entering || card.phased_out || card.face_down {
            continue;
        }
        if card.controller != controller || !state.player(card.controller)?.in_game {
            continue;
        }
        let source_definition_id = state
            .copied_token_form(reference)
            .map_or(&card.definition, |form| &form.definition);
        let source_definition = catalog.card(source_definition_id).ok_or(EventError::Invalid(
            "controlled lands enter untapped source has no loaded definition",
        ))?;
        if source_definition.live_programs(card).iter().any(|ability| {
            matches!(
                ability.kind,
                AbilityKind::Entry {
                    rule: EntryRule::ControlledLandsEnterUntapped,
                }
            )
        }) {
            plan.tapped = false;
            plan.life = None;
            plan.reveal_hand = None;
            plan.extended = true;
            return Ok(());
        }
    }
    Ok(())
}

fn apply_battlefield_external_entry_counters(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    entering: ObjectRef,
    entering_definition: &CardDefinition,
    plan: &mut EntryPlan,
) -> Result<(), EventError> {
    let entering_is_token = state
        .object(entering)
        .is_ok_and(|obj| obj.kind == crate::game::state::ObjectKind::Token);
    let mut added = false;
    for card in state.battlefield() {
        let reference = card.reference();
        if reference == entering || card.phased_out || card.face_down {
            continue;
        }
        if !state.player(card.controller)?.in_game {
            continue;
        }
        if controller != card.controller {
            continue;
        }
        let source_definition_id = state
            .copied_token_form(reference)
            .map_or(&card.definition, |form| &form.definition);
        let source_definition = catalog.card(source_definition_id).ok_or(EventError::Invalid(
            "external entry counter source has no loaded definition",
        ))?;
        for ability in source_definition.live_programs(card) {
            let AbilityKind::Entry {
                rule:
                    EntryRule::ExternalEntryCounters {
                        amount_source,
                        required_subtype,
                        excluded_subtype,
                        add_mutant,
                        nontoken_only,
                    },
            } = &ability.kind
            else {
                continue;
            };
            if *nontoken_only && entering_is_token {
                continue;
            }
            if matches!(amount_source, ExternalEntryCounterAmount::ControllerCreatureDeathsThisTurn
                | ExternalEntryCounterAmount::FixedOneCreature)
                && !entering_definition.has_type(CardType::Creature)
            {
                continue;
            }
            if let Some(required) = required_subtype
                && !has_subtype_label(&entering_definition.subtypes, required)
            {
                continue;
            }
            if let Some(excluded) = excluded_subtype
                && has_subtype_label(&entering_definition.subtypes, excluded)
            {
                continue;
            }
            if *add_mutant {
                return Err(EventError::Unsupported(
                    "external entry counters with add_mutant requires a granted_subtypes field on EntryPlan and EntryResult",
                ));
            }
            let (kind, amount) = match amount_source {
                ExternalEntryCounterAmount::FixedOne | ExternalEntryCounterAmount::FixedOneCreature =>
                    (CounterKind::PlusOnePlusOne, 1u32),
                // This condition needs the actual successor's type, after that
                // object's own as-enters designation has been installed.
                ExternalEntryCounterAmount::SourceChosenCreatureType => continue,
                ExternalEntryCounterAmount::FixedTwo => (CounterKind::PlusOnePlusOne, 2u32),
                ExternalEntryCounterAmount::FixedOneLoyalty => (CounterKind::Loyalty, 1u32),
                ExternalEntryCounterAmount::SourcePower => {
                    let power = current_characteristics(state, catalog, reference)
                        .map_err(EventError::Dependency)?
                        .and_then(|facts| facts.power)
                        .unwrap_or(0);
                    let amount = u32::try_from(power.max(0)).map_err(|_| {
                        EventError::Invalid("external entry source power overflow")
                    })?;
                    (CounterKind::PlusOnePlusOne, amount)
                }
                ExternalEntryCounterAmount::SourceToughness => {
                    let toughness = current_characteristics(state, catalog, reference)
                        .map_err(EventError::Dependency)?
                        .and_then(|facts| facts.toughness)
                        .unwrap_or(0);
                    let amount = u32::try_from(toughness.max(0)).map_err(|_| {
                        EventError::Invalid("external entry source toughness overflow")
                    })?;
                    (CounterKind::PlusOnePlusOne, amount)
                }
                ExternalEntryCounterAmount::SourcePlusOneCounters => {
                    let amount = card
                        .counters
                        .get(CounterKind::PlusOnePlusOne.name())
                        .copied()
                        .unwrap_or(0);
                    (CounterKind::PlusOnePlusOne, amount)
                }
                ExternalEntryCounterAmount::ControllerCreatureDeathsThisTurn => {
                    let quantity = crate::game::artifacts::quantity::QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::CreaturesDied {
                            scope: ZoneScope::Controller,
                        }),
                        predicate: crate::game::artifacts::ObjectPredicate::default(),
                        reduction: crate::game::artifacts::quantity::QueryReduction::Count,
                    };
                    let raw = read_quantity_wide(
                        state,
                        catalog,
                        &quantity,
                        MatchContext {
                            controller: card.controller,
                            source: Some(reference),
                        },
                        ReadStage::StablePublic,
                    )
                    .map(|opt| opt.unwrap_or(0))
                    .map_err(EventError::Dependency)?;
                    let amount = u32::try_from(raw.max(0)).map_err(|_| {
                        EventError::Invalid(
                            "external entry controller creature deaths count overflow",
                        )
                    })?;
                    (CounterKind::PlusOnePlusOne, amount)
                }
                ExternalEntryCounterAmount::ControlledSubtypeAlreadyPresent => {
                    let mut count = 0u32;
                    for other_id in state.objects_in(card.controller, Zone::Battlefield) {
                        let Some(other) = state.card(*other_id) else {
                            continue;
                        };
                        let other_ref = other.reference();
                        if other_ref == entering || other.phased_out || other.face_down {
                            continue;
                        }
                        let Some(facts) = current_characteristics(state, catalog, other_ref)
                            .map_err(EventError::Dependency)?
                        else {
                            continue;
                        };
                        if facts.controller != card.controller {
                            continue;
                        }
                        let shares = if let Some(required) = required_subtype {
                            has_subtype_label(&facts.subtypes, required)
                        } else {
                            entering_definition.subtypes.iter().any(|subtype| {
                                !subtype.is_empty() && has_subtype_label(&facts.subtypes, subtype)
                            })
                        };
                        if shares {
                            count = count.saturating_add(1);
                        }
                    }
                    (CounterKind::PlusOnePlusOne, count)
                }
            };
            if amount == 0 {
                continue;
            }
            push_planned_counter(plan, EntryCounters { kind, amount })?;
            added = true;
        }
    }
    if added {
        plan.extended = true;
    }
    Ok(())
}

/// Snapshot each live replacement's chosen subtype before a cohort moves.
pub(super) fn chosen_subtype_counter_sources(
    state: &State,
    catalog: &Catalog,
    excluded: &[ObjectRef],
) -> Result<Vec<(SeatId, String)>, EventError> {
    let mut sources = Vec::new();
    if catalog.schema_version() < 6 {
        return Ok(sources);
    }
    for source in state.battlefield() {
        let reference = source.reference();
        if source.phased_out || excluded.contains(&reference)
            || !state.player(source.controller)?.in_game
        {
            continue;
        }
        let Some(chosen) = state.chosen_creature_type(reference) else { continue };
        let definition_id = state.copied_token_form(reference)
            .map_or(&source.definition, |form| &form.definition);
        let definition = catalog.card(definition_id).ok_or(EventError::Invalid(
            "chosen subtype counter source has no loaded definition",
        ))?;
        for ability in definition.live_programs(source) {
            if crate::game::layers::component_ability_active(state, source, definition, &ability.id)
                && matches!(&ability.kind, AbilityKind::Entry {
                rule: EntryRule::ExternalEntryCounters {
                    amount_source: ExternalEntryCounterAmount::SourceChosenCreatureType, ..
                },
            }) {
                sources.push((source.controller, chosen.to_owned()));
            }
        }
    }
    Ok(sources)
}

pub(super) fn chosen_subtype_entry_counters(
    state: &State,
    catalog: &Catalog,
    subject: ObjectRef,
    sources: &[(SeatId, String)],
) -> Result<Option<EntryCounters>, EventError> {
    if sources.is_empty() {
        return Ok(None);
    }
    let Some(facts) = current_characteristics(state, catalog, subject)
        .map_err(EventError::Dependency)?
    else { return Ok(None) };
    if facts.zone != Zone::Battlefield || !facts.has_type(CardType::Creature) {
        return Ok(None);
    }
    let count = sources.iter().filter(|(controller, subtype)|
        *controller == facts.controller
            && (facts.all_creature_types || has_subtype_label(&facts.subtypes, subtype))
    ).count();
    let amount = u32::try_from(count)
        .map_err(|_| EventError::Invalid("chosen subtype entry counter count overflow"))?;
    Ok((amount != 0).then_some(EntryCounters { kind: CounterKind::PlusOnePlusOne, amount }))
}

fn apply_battlefield_entry_counter_modifiers(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    entering: ObjectRef,
    entering_definition: &CardDefinition,
    throne_entry: bool,
    plan: &mut EntryPlan,
) -> Result<(), EventError> {
    let mut modifiers = Vec::new();
    for card in state.battlefield() {
        let reference = card.reference();
        if reference == entering || card.phased_out || card.face_down {
            continue;
        }
        if !state.player(card.controller)?.in_game {
            continue;
        }
        let source_definition_id = state
            .copied_token_form(reference)
            .map_or(&card.definition, |form| &form.definition);
        let source_definition = catalog.card(source_definition_id).ok_or(EventError::Invalid(
            "entry counter modifier source has no loaded definition",
        ))?;
        for ability in source_definition.live_programs(card) {
            if !crate::game::layers::component_ability_active(
                state,
                card,
                source_definition,
                &ability.id,
            ) {
                continue;
            }
            let AbilityKind::Entry {
                rule:
                    EntryRule::ModifiesEntryCounters {
                        condition,
                        multiplier,
                        additional,
                        halve_round_down,
                    },
            } = &ability.kind
            else {
                continue;
            };
            condition.validate().map_err(EventError::Dependency)?;
            modifiers.push((
                reference,
                card.controller,
                condition,
                *multiplier,
                *additional,
                *halve_round_down,
            ));
        }
    }
    if modifiers.is_empty() {
        return Ok(());
    }
    let mut modified = false;
    let choices = plan.keyword_choice.iter_mut().flat_map(|choice| choice.amounts.iter_mut());
    let throne_slot = if throne_entry {
        // push_planned_counter selects the first compatible slot.
        [&plan.counters, &plan.keyword_counter].into_iter().position(|slot|
            slot.is_some_and(|entry| entry.kind == CounterKind::PlusOnePlusOne))
    } else {
        None
    };
    let base_slots = [&mut plan.counters, &mut plan.keyword_counter];
    for (index, slot) in base_slots.into_iter().chain(choices).enumerate() {
        let Some(entry) = *slot else {
            continue;
        };
        // ZoneOptions authenticated the exact Throne arrival. Its three
        // counters are added to a base slot before any modifiers run.
        // A larger, merged placement and any independent choice still
        // require additional provenance for effect-only replacements.
        let known_effect = throne_slot == Some(index) && entry.amount == 3;
        let mut matching = Vec::new();
        for &(source, source_controller, condition, multiplier, additional, halve_round_down) in
            &modifiers
        {
            if matches_entry_counter_modifier_def(
                condition,
                source,
                source_controller,
                entering,
                controller,
                entering_definition,
                entry.kind,
                controller,
                known_effect,
            )? {
                matching.push((multiplier, additional, halve_round_down));
            }
        }
        match matching.as_slice() {
            [] => {}
            &[(multiplier, additional, halve_round_down)] => {
                let updated = modify_entry_counter_amount(
                    entry.amount,
                    multiplier,
                    additional,
                    halve_round_down,
                )?;
                *slot = (updated > 0).then_some(EntryCounters {
                    kind: entry.kind,
                    amount: updated,
                });
                modified = true;
            }
            _ => {
                return Err(EventError::Unsupported(
                    "multiple applicable entry counter modifiers require CR 616 player-ordered choice in events/zone.rs",
                ));
            }
        }
    }
    if modified {
        plan.extended = true;
    }
    Ok(())
}

fn devour_candidate_matches(facts: &CharacteristicFacts, quality: DevourQuality) -> bool {
    match quality {
        DevourQuality::Creature => facts.has_type(CardType::Creature),
        DevourQuality::Artifact => facts.has_type(CardType::Artifact),
        DevourQuality::Food => has_subtype_label(&facts.subtypes, "food"),
    }
}

/// Compute +1/+1 counters from a verified devour sacrifice count (CR 702.82a).
fn resolve_devour_counters(
    quality: DevourQuality,
    multiplier: DevourMultiplier,
    devoured_count: u32,
) -> Result<u32, EventError> {
    match multiplier {
        DevourMultiplier::Fixed(amount) => {
            if amount > i32::MAX as u32 {
                return Err(EventError::Invalid(
                    "devour multiplier exceeds native bounds",
                ));
            }
            compute_dynamic_entry_amount(i64::from(devoured_count), amount, 0)
                .map_err(EventError::Dependency)
        }
        DevourMultiplier::DevouredCount => {
            if quality != DevourQuality::Creature {
                return Err(EventError::Invalid(
                    "devoured-count devour multiplier requires creature quality",
                ));
            }
            compute_dynamic_entry_amount(i64::from(devoured_count), devoured_count, 0)
                .map_err(EventError::Dependency)
        }
    }
}

/// Validate a devour sacrifice selection against the live battlefield (CR 702.82a).
/// Fails closed when no explicit sacrifice selection is provided.
fn resolve_devour_entry_counters(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    entering: ObjectRef,
    quality: DevourQuality,
    multiplier: DevourMultiplier,
    sacrificed: Option<&[ObjectRef]>,
) -> Result<u32, EventError> {
    let Some(targets) = sacrificed else {
        return Err(EventError::Unsupported(
            "devour entry choice requires explicit sacrificed permanent selection",
        ));
    };
    let mut seen = Vec::with_capacity(targets.len());
    for &target in targets {
        if target == entering {
            return Err(EventError::Invalid(
                "devour cannot sacrifice the entering permanent itself",
            ));
        }
        if seen.contains(&target) {
            return Err(EventError::Invalid(
                "devour sacrifice selection contains duplicate permanents",
            ));
        }
        seen.push(target);
        let card = state.object(target)?;
        if card.zone != Zone::Battlefield || card.phased_out {
            return Err(EventError::Invalid(
                "devour sacrifice target must be a phased-in permanent on the battlefield",
            ));
        }
        let Some(facts) =
            current_characteristics(state, catalog, target).map_err(EventError::Dependency)?
        else {
            return Err(EventError::Invalid(
                "devour sacrifice target has no readable battlefield characteristics",
            ));
        };
        if facts.controller != controller {
            return Err(EventError::Invalid(
                "devour sacrifice target must be controlled by the entering permanent's controller",
            ));
        }
        if !devour_candidate_matches(&facts, quality) {
            return Err(EventError::Invalid(
                "devour sacrifice target does not match the required devour quality",
            ));
        }
    }
    let count =
        u32::try_from(targets.len()).map_err(|_| EventError::Invalid("devour count overflow"))?;
    resolve_devour_counters(quality, multiplier, count)
}

fn amplify_card_shares_creature_type(
    entering: &CardDefinition,
    candidate: &CardDefinition,
) -> bool {
    let is_creature_typed = |def: &CardDefinition| {
        def.has_type(CardType::Creature) || def.has_type(CardType::Kindred)
    };
    if !is_creature_typed(entering) || !is_creature_typed(candidate) {
        return false;
    }
    entering.subtypes.iter().any(|subtype| {
        let trimmed = subtype.trim();
        !trimmed.is_empty() && has_subtype_label(&candidate.subtypes, trimmed)
    })
}

/// Compute +1/+1 counters from a verified amplify reveal count (CR 702.38a).
fn resolve_amplify_counters(multiplier: u32, revealed_count: u32) -> Result<u32, EventError> {
    if multiplier > i32::MAX as u32 {
        return Err(EventError::Invalid(
            "amplify multiplier exceeds native bounds",
        ));
    }
    compute_dynamic_entry_amount(i64::from(revealed_count), multiplier, 0)
        .map_err(EventError::Dependency)
}

/// Validate an amplify hand-reveal selection against the controller's live hand
/// (CR 702.38a). Fails closed when no explicit reveal selection is provided.
fn resolve_amplify_entry_counters(
    state: &State,
    catalog: &Catalog,
    entering_definition: &CardDefinition,
    controller: SeatId,
    entering: ObjectRef,
    multiplier: u32,
    revealed: Option<&[ObjectRef]>,
) -> Result<u32, EventError> {
    let Some(targets) = revealed else {
        return Err(EventError::Unsupported(
            "amplify entry choice requires explicit revealed hand card selection",
        ));
    };
    let mut seen = Vec::with_capacity(targets.len());
    for &target in targets {
        if target == entering {
            return Err(EventError::Invalid(
                "amplify cannot reveal the entering card itself",
            ));
        }
        if seen.contains(&target) {
            return Err(EventError::Invalid(
                "amplify reveal selection contains duplicate hand cards",
            ));
        }
        seen.push(target);
        let card = state.object(target)?;
        if card.zone != Zone::Hand || card.owner != controller {
            return Err(EventError::Invalid(
                "amplify reveal target must be a card in the entering permanent's controller's hand",
            ));
        }
        let candidate_definition = catalog.card(&card.definition).ok_or(EventError::Invalid(
            "amplify reveal target has no loaded definition",
        ))?;
        if !amplify_card_shares_creature_type(entering_definition, candidate_definition) {
            return Err(EventError::Invalid(
                "amplify reveal target must share a creature type with the entering permanent",
            ));
        }
    }
    let count =
        u32::try_from(targets.len()).map_err(|_| EventError::Invalid("amplify count overflow"))?;
    resolve_amplify_counters(multiplier, count)
}

/// Return the admitted WUBRG color options after removing an optional excluded
/// color (e.g., the Thriving land cycle: "choose a color other than <color>").
pub(super) fn offered_entry_colors(
    excluded: Option<ManaColor>,
) -> Result<Vec<ManaColor>, EventError> {
    if let Some(excluded_color) = excluded
        && !ENTRY_COLORS.contains(&excluded_color)
    {
        return Err(EventError::Invalid(
            "excluded entry color must be one of the five colors",
        ));
    }
    Ok(ENTRY_COLORS
        .into_iter()
        .filter(|&color| Some(color) != excluded)
        .collect())
}

/// Validate a chosen color against an `EntryPlan`'s color-designation rule
/// and an optional excluded color (e.g., the Thriving land cycle: "choose a
/// color other than <color>").
pub(super) fn apply_choose_color_excluding(
    plan: &EntryPlan,
    excluded: Option<ManaColor>,
    chosen: ManaColor,
) -> Result<ManaColor, EventError> {
    if plan.color.is_none() {
        return Err(EventError::Invalid(
            "entry answer does not match an authored rule",
        ));
    }
    if let Some(excluded_color) = excluded
        && !ENTRY_COLORS.contains(&excluded_color)
    {
        return Err(EventError::Invalid(
            "excluded entry color must be one of the five colors",
        ));
    }
    if !ENTRY_COLORS.contains(&chosen) {
        return Err(EventError::Invalid(
            "entry color must be one of the five colors",
        ));
    }
    if excluded == Some(chosen) {
        return Err(EventError::Invalid(
            "entry color cannot match the excluded color",
        ));
    }
    Ok(chosen)
}

/// Validate a public Read Ahead (CR 702.155b / 714.3b) initial chapter choice
/// against the Saga's authored chapter list and return the exact initial lore
/// counter count to place on entry (hidden-info safe: depends only on public
/// chapter bounds and the controller's declared choice).
fn granted_read_ahead(
    state: &State, catalog: &Catalog, entrant: ObjectRef, controller: SeatId, last: u32,
) -> Result<Option<ReadAheadOption>, EventError> {
    use crate::game::artifacts::continuous::GrantedAbility;
    use crate::game::layers::{CharacteristicRead, active_source_abilities};

    let read = CharacteristicRead::new(state, catalog);
    for provider in state.battlefield() {
        let object = provider.reference();
        if provider.controller != controller || object == entrant || provider.phased_out || provider.face_down {
            continue;
        }
        let Some(active) = active_source_abilities(&read, object).map_err(EventError::Dependency)?
            else { continue; };
        if let Some(grant) = active.programs.iter().find(|ability| matches!(&ability.kind,
            AbilityKind::QualifiedContinuous { modifier }
                if modifier.granted_abilities == [GrantedAbility::SagaReadAhead]))
        {
            let last = u8::try_from(last).ok().filter(|&last| last > 0)
                .ok_or(EventError::Invalid("read ahead needs the Saga's bounded final chapter"))?;
            return Ok(Some(ReadAheadOption {
                ability: grant.id.clone(), chapters: (1..=last).collect(), provider: Some(object),
            }));
        }
    }
    Ok(None)
}

pub(crate) fn validate_read_ahead_choice(chapters: &[u8], chosen: u8) -> Result<u32, EventError> {
    if chapters.is_empty()
        || chapters[0] == 0
        || chapters.windows(2).any(|pair| pair[0] >= pair[1])
    {
        return Err(EventError::Invalid(
            "read ahead chapters must be nonempty, positive, and strictly increasing",
        ));
    }
    if chosen == 0 || chapters.binary_search(&chosen).is_err() {
        return Err(EventError::Invalid(
            "read ahead chapter choice is outside the Saga's legal chapter range",
        ));
    }
    Ok(u32::from(chosen))
}

impl EntryPlan {
    /// Deterministic lowest legal Read Ahead chapter for this entry plan, or
    /// `Ok(None)` when the entering permanent has no Read Ahead rule.
    #[allow(dead_code)]
    pub(super) fn default_read_ahead_chapter(&self) -> Result<Option<u8>, EventError> {
        let Some(option) = &self.read_ahead else {
            return Ok(None);
        };
        let chapter = option
            .chapters
            .first()
            .copied()
            .ok_or(EventError::Invalid(
                "read ahead chapters must be nonempty, positive, and strictly increasing",
            ))?;
        let _ = validate_read_ahead_choice(&option.chapters, chapter)?;
        Ok(Some(chapter))
    }

    /// Apply a validated Read Ahead chapter choice (CR 702.155b / 714.3b) by
    /// replacing the intrinsic Saga lore counter slot with `chosen` rather than
    /// adding to it. Fails closed if a non-lore counter occupies the slot.
    pub(super) fn apply_read_ahead_chapter(
        &self,
        chosen: u8,
        counters: &mut Option<EntryCounters>,
    ) -> Result<u32, EventError> {
        let option = self.read_ahead.as_ref().ok_or(EventError::Invalid(
            "read ahead answer does not match an authored rule",
        ))?;
        let amount = validate_read_ahead_choice(&option.chapters, chosen)?;
        match counters {
            None => {
                *counters = Some(EntryCounters {
                    kind: CounterKind::Lore,
                    amount,
                });
            }
            Some(existing) if existing.kind == CounterKind::Lore => {
                existing.amount = amount;
            }
            Some(_) => {
                return Err(EventError::Unsupported(
                    "read ahead lore counter conflicts with a different planned counter kind",
                ));
            }
        }
        Ok(amount)
    }

    /// Resolve a pure, replay-deterministic `EntryResult` for a Read Ahead Saga
    /// with the controller's declared initial chapter choice.
    #[allow(dead_code)]
    pub(super) fn resolve_read_ahead_entry(&self, chosen: u8) -> Result<EntryResult, EventError> {
        let mut counters = self.counters;
        let _ = self.apply_read_ahead_chapter(chosen, &mut counters)?;
        Ok(EntryResult {
            tapped: self.tapped,
            prepared: self.prepared,
            counters,
            keyword_counter: self.keyword_counter,
            color: None,
            creature_type: None,
            player: None,
            opponent: None,
            unpaid_tribute_link: None,
            siege_mode: None,
            revealed_card: None,
            granted_keyword: None,
            mana_paid_haste: self.mana_paid_haste,
            life_paid: 0,
        })
    }

    #[allow(dead_code)]
    pub(super) fn keyword_counter(&self) -> Option<EntryCounters> {
        self.keyword_counter
    }

    #[allow(dead_code)]
    pub(super) fn color_options(&self) -> Result<Vec<ManaColor>, EventError> {
        if self.color.is_none() {
            return Ok(Vec::new());
        }
        offered_entry_colors(self.excluded_color)
    }

    #[allow(dead_code)]
    fn tribute_actor_step(
        &self,
        chosen_opponent: Option<SeatId>,
    ) -> Result<Option<TributeActorStep>, EventError> {
        let Some(tribute) = &self.tribute else {
            return Ok(None);
        };
        if tribute.candidates.is_empty() {
            return Err(EventError::Invalid(
                "no live opponent available for tribute entry choice",
            ));
        }
        if let [sole] = tribute.candidates.as_slice() {
            if let Some(chosen) = chosen_opponent
                && chosen != *sole
            {
                return Err(EventError::Invalid(
                    "tribute opponent choice does not match the sole live opponent",
                ));
            }
            return Ok(Some(TributeActorStep::ChooseTribute { actor: *sole }));
        }
        match chosen_opponent {
            None => Ok(Some(TributeActorStep::ChooseOpponent {
                actor: self.controller,
                candidates: tribute.candidates.clone(),
            })),
            Some(chosen) if tribute.candidates.contains(&chosen) => {
                Ok(Some(TributeActorStep::ChooseTribute { actor: chosen }))
            }
            Some(_) => Err(EventError::Invalid(
                "tribute opponent is outside the live choice domain",
            )),
        }
    }

    pub(super) fn finish_riot_counters(
        &mut self,
        state: &State,
        catalog: &Catalog,
        before: &ZoneDeparture,
        result: &mut EntryResult,
        throne_entry: bool,
    ) -> Result<(), EventError> {
        if self.riot.is_none() && self.granted_riot.is_empty() { return Ok(()); }
        self.counters = result.counters;
        self.keyword_counter = result.keyword_counter;
        self.keyword_choice = None;
        let entering = catalog.card(&before.definition)
            .ok_or(EventError::Invalid("riot entry lacks its definition"))?;
        apply_battlefield_entry_counter_modifiers(
            state, catalog, self.controller, self.subject, entering, throne_entry, self,
        )?;
        result.counters = self.counters;
        result.keyword_counter = self.keyword_counter;
        Ok(())
    }

    pub(super) fn choices(
        &self,
        paid_this_batch: u32,
    ) -> impl Iterator<Item = (&AbilityId, ZoneChoiceKind)> {
        let life = self
            .life
            .iter()
            .filter(move |life| {
                i64::from(life.before) - i64::from(paid_this_batch) >= i64::from(life.amount)
            })
            .map(|life| {
                (
                    &life.ability,
                    ZoneChoiceKind::EntryPayLife {
                        amount: life.amount,
                    },
                )
            });
        let excluded_color = self.excluded_color;
        let color = self
            .color
            .iter()
            .filter_map(move |ability| {
                offered_entry_colors(excluded_color)
                    .ok()
                    .map(|colors| (ability, ZoneChoiceKind::EntryColor { colors }))
            });
        let creature_type = self.creature_type.iter().map(|option| {
            (
                &option.ability,
                ZoneChoiceKind::EntryCreatureType {
                    options: option.options.clone(),
                },
            )
        });
        let player = self.player.iter().map(|option| {
            (
                &option.ability,
                ZoneChoiceKind::EntryPlayer {
                    candidates: option.candidates.clone(),
                },
            )
        });
        let opponent = self.opponent.iter().map(|option| {
            (
                &option.ability,
                ZoneChoiceKind::EntryOpponent {
                    candidates: option.candidates.clone(),
                },
            )
        });
        let siege_mode = self
            .siege_mode
            .iter()
            .map(|ability| (ability, ZoneChoiceKind::EntrySiegeMode));
        let reveal_hand = self.reveal_hand.iter().map(|option| {
            (
                &option.ability,
                ZoneChoiceKind::RevealFromHand {
                    candidates: option.candidates.clone(),
                },
            )
        });
        let optional_counters = self.optional_counters.iter().map(|option| {
            (
                &option.ability,
                ZoneChoiceKind::EntryOptionalCounters {
                    counter: option.counter,
                    amount: option.amount,
                },
            )
        });
        let riot = self.riot.iter().map(|option| {
            (
                &option.ability,
                ZoneChoiceKind::EntryRiot {
                    amount: option.amount, provider: None,
                },
            )
        }).chain(self.granted_riot.iter().map(|(provider, ability)| (
            ability, ZoneChoiceKind::EntryRiot { amount: 1, provider: Some(*provider) },
        )));
        let tribute = self.tribute.iter().map(|option| {
            (
                &option.ability,
                ZoneChoiceKind::EntryTribute {
                    amount: option.amount,
                },
            )
        });
        let read_ahead = self.read_ahead.iter().map(|option| {
            (
                &option.ability,
                ZoneChoiceKind::EntryReadAhead {
                    chapters: option.chapters.clone(),
                },
            )
        });
        life.chain(color)
            .chain(creature_type)
            .chain(player)
            .chain(opponent)
            .chain(siege_mode)
            .chain(reveal_hand)
            .chain(self.keyword_choice.iter().map(|choice| (
                &choice.ability, ZoneChoiceKind::EntryKeywordCounter { options: choice.options },
            )))
            .chain(optional_counters)
            .chain(riot)
            .chain(tribute)
            .chain(read_ahead)
    }

    pub(super) fn result(
        &self,
        selections: impl IntoIterator<Item = ZoneSelection>,
    ) -> Result<EntryResult, EventError> {
        #[derive(Clone, Copy, Eq, PartialEq)]
        enum RiotChoice {
            Counters,
            Haste,
        }
        let mut life = None;
        let mut color = None;
        let mut creature_type = None;
        let mut player = None;
        let mut opponent = None;
        let mut siege_mode = None;
        let mut revealed_card = None;
        let mut reveal_answered = false;
        let mut chosen_counter = None;
        let mut optional_counters = None;
        let riot_count = usize::from(self.riot.is_some()) + self.granted_riot.len();
        let mut riot = Vec::new();
        let mut tribute = None;
        let mut read_ahead = None;
        for selection in selections {
            match selection {
                ZoneSelection::PayLife if self.life.is_some() && life.is_none() => {
                    life = Some(true)
                }
                ZoneSelection::EnterTapped if self.life.is_some() && life.is_none() => {
                    life = Some(false)
                }
                ZoneSelection::ChooseColor { color: value }
                    if self.color.is_some() && color.is_none() =>
                {
                    color = Some(apply_choose_color_excluding(
                        self,
                        self.excluded_color,
                        value,
                    )?);
                }
                ZoneSelection::ChooseCreatureType {
                    creature_type: value,
                } if creature_type.is_none() => {
                    let Some(option) = &self.creature_type else {
                        return Err(EventError::Invalid(
                            "entry answer does not match an authored rule",
                        ));
                    };
                    let normalized = value.trim();
                    if normalized.is_empty()
                        || normalized.chars().count() > 256
                        || normalized.chars().any(char::is_control)
                        || (!option.options.is_empty()
                            && !option
                                .options
                                .iter()
                                .any(|allowed| allowed.eq_ignore_ascii_case(normalized)))
                    {
                        return Err(EventError::Invalid(
                            "entry creature type is outside the admitted choice",
                        ));
                    }
                    creature_type = Some(normalized.to_owned());
                }
                ZoneSelection::ChoosePlayer { seat } if player.is_none() => {
                    let Some(option) = &self.player else {
                        return Err(EventError::Invalid(
                            "entry answer does not match an authored rule",
                        ));
                    };
                    if !option.candidates.contains(&seat) {
                        return Err(EventError::Invalid(
                            "entry player is outside the live choice domain",
                        ));
                    }
                    player = Some(seat);
                }
                ZoneSelection::ChooseOpponent { seat } if opponent.is_none() => {
                    let Some(option) = &self.opponent else {
                        return Err(EventError::Invalid(
                            "entry answer does not match an authored rule",
                        ));
                    };
                    if !option.candidates.contains(&seat) {
                        return Err(EventError::Invalid(
                            "entry opponent is outside the live choice domain",
                        ));
                    }
                    opponent = Some(seat);
                }
                ZoneSelection::ChooseSiegeMode { mode }
                    if self.siege_mode.is_some() && siege_mode.is_none() =>
                {
                    siege_mode = Some(mode);
                }
                ZoneSelection::RevealFromHand { object } if !reveal_answered => {
                    let Some(option) = &self.reveal_hand else {
                        return Err(EventError::Invalid(
                            "entry answer does not match an authored rule",
                        ));
                    };
                    if let Some(card) = object
                        && !option.candidates.contains(&card)
                    {
                        return Err(EventError::Invalid(
                            "revealed hand card is outside the admitted reveal domain",
                        ));
                    }
                    revealed_card = object;
                    reveal_answered = true;
                }
                ZoneSelection::EnterWithKeywordCounter { counter } if chosen_counter.is_none() => {
                    let option = self.keyword_choice.as_ref()
                        .ok_or(EventError::Invalid("unexpected keyword counter choice"))?;
                    let index = option.options.iter().position(|keyword| *keyword == counter)
                        .ok_or(EventError::Invalid("unoffered entry counter keyword"))?;
                    chosen_counter = Some(option.amounts[index]);
                }
                ZoneSelection::EnterWithCounters => {
                    if self.optional_counters.is_some() && optional_counters.is_none() {
                        optional_counters = Some(true);
                    } else if riot.len() < riot_count {
                        riot.push(RiotChoice::Counters);
                    } else if self.tribute.is_some() && tribute.is_none() {
                        tribute = Some(true);
                    } else {
                        return Err(EventError::Invalid(
                            "entry answer does not match an authored rule",
                        ));
                    }
                }
                ZoneSelection::DeclineEntryCounters => {
                    if self.optional_counters.is_some() && optional_counters.is_none() {
                        optional_counters = Some(false);
                    } else if self.tribute.is_some() && tribute.is_none() {
                        tribute = Some(false);
                    } else {
                        return Err(EventError::Invalid(
                            "entry answer does not match an authored rule",
                        ));
                    }
                }
                ZoneSelection::EnterWithKeyword { keyword }
                    if riot.len() < riot_count && keyword == Keyword::Haste =>
                {
                    riot.push(RiotChoice::Haste);
                }
                ZoneSelection::ChooseReadAheadChapter { chapter } if read_ahead.is_none() => {
                    let Some(option) = &self.read_ahead else {
                        return Err(EventError::Invalid(
                            "read ahead answer does not match an authored rule",
                        ));
                    };
                    let _ = validate_read_ahead_choice(&option.chapters, chapter)?;
                    read_ahead = Some(chapter);
                }
                _ => {
                    return Err(EventError::Invalid(
                        "entry answer does not match an authored rule",
                    ));
                }
            }
        }
        if self.color.is_some() && color.is_none() {
            return Err(EventError::Invalid("entry color is missing"));
        }
        if self.creature_type.is_some() && creature_type.is_none() {
            return Err(EventError::Invalid("entry creature type is missing"));
        }
        if self.player.is_some() && player.is_none() {
            return Err(EventError::Invalid("entry player choice is missing"));
        }
        if self.opponent.is_some() && opponent.is_none() {
            return Err(EventError::Invalid("entry opponent choice is missing"));
        }
        if self.siege_mode.is_some() && siege_mode.is_none() {
            return Err(EventError::Invalid("entry siege mode is missing"));
        }
        if self.reveal_hand.is_some() && !reveal_answered {
            return Err(EventError::Invalid("entry hand reveal choice is missing"));
        }
        if self.keyword_choice.is_some() && chosen_counter.is_none() {
            return Err(EventError::Invalid("entry counter keyword choice is missing"));
        }
        if self.optional_counters.is_some() && optional_counters.is_none() {
            return Err(EventError::Invalid(
                "optional entry counter choice is missing",
            ));
        }
        if riot.len() < riot_count {
            return Err(EventError::Invalid("riot entry choice is missing"));
        }
        if self.tribute.is_some() && tribute.is_none() {
            return Err(EventError::Invalid("tribute entry choice is missing"));
        }
        if self.read_ahead.is_some() && read_ahead.is_none() {
            return Err(EventError::Invalid("read ahead chapter choice is missing"));
        }
        let mut counters = self.counters;
        let mut keyword_counter = self.keyword_counter;
        if let Some(selected) = chosen_counter.flatten()
            && !merge_counter_slot(&mut counters, selected, "entry counter overflow")?
            && !merge_counter_slot(&mut keyword_counter, selected, "entry counter overflow")?
        {
            return Err(EventError::Unsupported("third distinct entry counter kind"));
        }
        if let Some(chosen) = read_ahead {
            let _ = self.apply_read_ahead_chapter(chosen, &mut counters)?;
        }
        if optional_counters == Some(true)
            && let Some(option) = &self.optional_counters
            && !merge_counter_slot(
                &mut counters,
                EntryCounters {
                    kind: option.counter,
                    amount: option.amount,
                },
                "entry counter total overflow",
            )?
        {
            return Err(EventError::Unsupported(
                "optional entry counter conflicts with a different planned counter kind",
            ));
        }
        let mut granted_keyword = None;
        for choice in riot {
            let amount = self.riot.as_ref().map_or(1, |r| r.amount);
            match choice {
                RiotChoice::Counters => {
                    if !merge_counter_slot(
                        &mut counters,
                        EntryCounters {
                            kind: CounterKind::PlusOnePlusOne,
                            amount,
                        },
                        "entry counter total overflow",
                    )? {
                        return Err(EventError::Unsupported(
                            "riot +1/+1 counter conflicts with a different planned counter kind",
                        ));
                    }
                }
                RiotChoice::Haste => {
                    granted_keyword = Some(Keyword::Haste);
                }
            }
        }
        if tribute == Some(true)
            && let Some(option) = &self.tribute
            && !merge_counter_slot(
                &mut counters,
                EntryCounters {
                    kind: CounterKind::PlusOnePlusOne,
                    amount: option.amount,
                },
                "entry counter total overflow",
            )?
        {
            return Err(EventError::Unsupported(
                "tribute +1/+1 counter conflicts with a different planned counter kind",
            ));
        }
        let life_paid = self
            .life
            .as_ref()
            .filter(|_| life == Some(true))
            .map_or(0, |life| life.amount);
        Ok(EntryResult {
            tapped: self.tapped
                || (self.life.is_some() && life_paid == 0)
                || (self.reveal_hand.is_some() && revealed_card.is_none()),
            prepared: self.prepared,
            counters,
            keyword_counter,
            color,
            creature_type,
            player,
            opponent,
            // A counter replacement can change the final counter total. Only
            // the answering opponent's actual choice establishes nonpayment.
            unpaid_tribute_link: self.tribute.as_ref()
                .filter(|_| tribute == Some(false))
                .map(|option| option.link_id.clone()),
            siege_mode,
            revealed_card,
            granted_keyword,
            mana_paid_haste: self.mana_paid_haste,
            life_paid,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::ObjectId;

    fn sample_proposal(
        owner: SeatId,
        origin: Zone,
        destination: Zone,
        discard_actor: Option<SeatId>,
    ) -> ZoneProposal {
        ZoneProposal {
            object: ObjectRef {
                id: ObjectId(1),
                incarnation: 1,
            },
            origin,
            owner,
            destination,
            controller: None,
            discard_actor,
        }
    }

    fn sample_departure(
        owner: SeatId,
        origin: Zone,
        discard_actor: Option<SeatId>,
    ) -> ZoneDeparture {
        ZoneDeparture {
            object: ObjectRef {
                id: ObjectId(1),
                incarnation: 1,
            },
            origin,
            definition: "test-card".into(),
            owner,
            controller: owner,
            physical: None,
            commander: None,
            discard_actor,
        }
    }

    fn sample_plan(controller: SeatId) -> EntryPlan {
        EntryPlan {
            subject: ObjectRef {
                id: ObjectId(1),
                incarnation: 1,
            },
            controller,
            tapped: false,
            prepared: false,
        mana_paid_haste: None,
            counters: None,
            keyword_counter: None,
            keyword_choice: None,
            optional_counters: None,
            riot: None,
        granted_riot: Vec::new(),
            tribute: None,
            read_ahead: None,
            life: None,
            color: None,
            excluded_color: None,
            creature_type: None,
            player: None,
            opponent: None,
            siege_mode: None,
            reveal_hand: None,
            extended: true,
        }
    }

    #[test]
    fn discard_origin_validation_agrees_with_zone_discard_actor() {
        let [a, b] = [SeatId(0), SeatId(1)];
        let missing_msg = "missing discard_actor";

        let hand_none_prop = sample_proposal(a, Zone::Hand, Zone::Battlefield, None);
        let hand_none_dep = sample_departure(a, Zone::Hand, None);
        assert!(matches!(
            validate_discard_origin(&hand_none_prop, &hand_none_dep, missing_msg),
            Err(EventError::Unsupported(_))
        ));

        let hand_mismatch_prop = sample_proposal(a, Zone::Hand, Zone::Battlefield, Some(a));
        let hand_mismatch_dep = sample_departure(a, Zone::Hand, Some(b));
        assert!(matches!(
            validate_discard_origin(&hand_mismatch_prop, &hand_mismatch_dep, missing_msg),
            Err(EventError::Invalid(_))
        ));

        let wrong_owner_prop = sample_proposal(b, Zone::Hand, Zone::Battlefield, Some(b));
        assert!(matches!(
            validate_discard_origin(&wrong_owner_prop, &hand_mismatch_dep, missing_msg),
            Err(EventError::Invalid(_))
        ));

        let opp_prop = sample_proposal(a, Zone::Hand, Zone::Battlefield, None);
        let opp_dep = sample_departure(a, Zone::Hand, Some(b));
        assert_eq!(
            validate_discard_origin(&opp_prop, &opp_dep, missing_msg).unwrap(),
            Some(b)
        );
        assert!(opp_dep.is_opponent_discard());

        let self_dep = sample_departure(a, Zone::Hand, Some(a));
        assert!(!self_dep.is_opponent_discard());
        assert_eq!(
            validate_discard_origin(&hand_none_prop, &self_dep, missing_msg).unwrap(),
            Some(a)
        );

        let stack_prop = sample_proposal(a, Zone::Stack, Zone::Battlefield, None);
        let stack_dep = sample_departure(a, Zone::Stack, None);
        assert_eq!(
            validate_discard_origin(&stack_prop, &stack_dep, missing_msg).unwrap(),
            None
        );
    }

    #[test]
    fn merge_counter_slot_combines_same_kind_and_rejects_third_kind() {
        let mut plan = sample_plan(SeatId(0));
        push_planned_counter(
            &mut plan,
            EntryCounters {
                kind: CounterKind::PlusOnePlusOne,
                amount: 1,
            },
        )
        .unwrap();
        push_planned_counter(
            &mut plan,
            EntryCounters {
                kind: CounterKind::PlusOnePlusOne,
                amount: 2,
            },
        )
        .unwrap();
        assert_eq!(
            plan.counters,
            Some(EntryCounters {
                kind: CounterKind::PlusOnePlusOne,
                amount: 3,
            })
        );
        push_planned_counter(
            &mut plan,
            EntryCounters {
                kind: CounterKind::Loyalty,
                amount: 4,
            },
        )
        .unwrap();
        assert_eq!(
            plan.keyword_counter,
            Some(EntryCounters {
                kind: CounterKind::Loyalty,
                amount: 4,
            })
        );
        assert!(matches!(
            push_planned_counter(
                &mut plan,
                EntryCounters {
                    kind: CounterKind::Charge,
                    amount: 1,
                },
            ),
            Err(EventError::Unsupported(_))
        ));
    }

    #[test]
    fn shockland_life_choice_and_choose_color_enforced() {
        let mut shock = sample_plan(SeatId(0));
        shock.life = Some(LifeOption {
            ability: "shock".into(),
            amount: 2,
            before: 1,
        });
        // Insufficient life hides the pay-life option and enters tapped.
        assert_eq!(shock.choices(0).count(), 0);
        assert!(shock.result([]).unwrap().tapped);
        assert_eq!(shock.result([]).unwrap().life_paid, 0);

        shock.life.as_mut().unwrap().before = 2;
        assert_eq!(shock.choices(0).count(), 1);
        let paid = shock.result([ZoneSelection::PayLife]).unwrap();
        assert!(!paid.tapped);
        assert_eq!(paid.life_paid, 2);
        let tapped = shock.result([ZoneSelection::EnterTapped]).unwrap();
        assert!(tapped.tapped);
        assert_eq!(tapped.life_paid, 0);
        // Prior life already spent in the same batch hides the second shock payment.
        assert_eq!(shock.choices(1).count(), 0);

        let mut colored = sample_plan(SeatId(0));
        colored.color = Some("choose_color".into());
        assert!(colored.result([]).is_err());
        assert!(
            colored
                .result([ZoneSelection::ChooseColor {
                    color: ManaColor::Colorless
                }])
                .is_err()
        );
        assert_eq!(
            colored
                .result([ZoneSelection::ChooseColor {
                    color: ManaColor::Green
                }])
                .unwrap()
                .color,
            Some(ManaColor::Green)
        );
    }

    #[test]
    fn distinct_land_counters_add_both_kinds_before_replacements() {
        let mut def = creature_def("test", vec![]);
        let mut plan = sample_plan(SeatId(0));
        plan.counters = Some(EntryCounters { kind: CounterKind::PlusOnePlusOne, amount: 1 });
        def.subtypes.push("Spacecraft".into());
        add_distinct_land_counters(&mut plan, &def, 3).unwrap();
        assert_eq!(plan.counters.unwrap().amount, 4);
        let charge = plan.keyword_counter.unwrap();
        assert_eq!((charge.kind, charge.amount), (CounterKind::Charge, 3));
        def.card_types = vec![CardType::Artifact];
        let mut zero = sample_plan(SeatId(0));
        add_distinct_land_counters(&mut zero, &def, 0).unwrap();
        assert!(zero.counters.is_none() && zero.keyword_counter.is_none());
        def.subtypes.clear();
        assert!(add_distinct_land_counters(&mut zero, &def, 1).is_err());
    }

    #[test]
    fn entry_counter_modifier_math_matches_cr614_and_fails_closed() {
        assert_eq!(modify_entry_counter_amount(0, 2, 1, false).unwrap(), 0);
        assert_eq!(modify_entry_counter_amount(1, 1, 1, false).unwrap(), 2);
        assert_eq!(modify_entry_counter_amount(3, 2, 0, false).unwrap(), 6);
        assert_eq!(modify_entry_counter_amount(3, 1, 0, true).unwrap(), 1);
        assert_eq!(modify_entry_counter_amount(1, 1, 0, true).unwrap(), 0);
        assert_eq!(modify_entry_counter_amount(1, 1, -1, false).unwrap(), 0);
        assert!(modify_entry_counter_amount(u32::MAX, 2, 0, false).is_err());
        assert!(modify_entry_counter_amount(2, 2, 0, true).is_err());
    }

    fn creature_def(id: &str, abilities: Vec<AbilityDefinition>) -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: "Wave3 Creature".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(crate::game::artifacts::ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities,
            source: crate::game::artifacts::fixture_card_provenance(),
            saga_final_chapter: None,
        }
    }

    fn test_state_players(catalog: &Catalog, count: usize) -> State {
        let players = (0..count)
            .map(|idx| crate::game::state::FixturePlayer {
                label: format!("P{idx}"),
                life: 40,
            })
            .collect();
        State::from_fixture(
            catalog,
            crate::game::state::Fixture {
                game_id: "entry-wave3-test".into(),
                seed: 1,
                first_player: SeatId(0),
                config: crate::game::state::GameConfig::default(),
                players,
                cards: Vec::new(),
            },
        )
        .unwrap()
    }

    fn emit_spell_stack(
        state: &mut State,
        controller: SeatId,
        card_id: &str,
        ability_id: &str,
        obj: ObjectRef,
        mana_spent: [u32; 6],
        paid_addons: Vec<crate::game::artifacts::cost::DeclaredAddon>,
        event_addons: Vec<crate::game::artifacts::cost::DeclaredAddon>,
    ) {
        let announced = ObjectRef {
            id: obj.id,
            incarnation: obj.incarnation - 1,
        };
        let cast_event = super::super::emit(
            state,
            EventKind::SpellCast {
                seat: controller,
                source: obj,
                origin: Zone::Hand,
                ability: ability_id.into(),
                targets: Vec::new(),
                spent: mana_spent,
                spent_sources: Vec::new(),
                kicker_paid: false,
                warped: false,
                evoked: false,
                offering: None,
                announced_x: None,
                addons: event_addons,
                default_destination: None,
                facts: None,
            },
        )
        .unwrap();
        let paid = PaidCostReceipt {
            payer: controller,
            announced_source: announced,
            ability: ability_id.into(),
            declaration: crate::game::artifacts::cost::CostDeclaration {
                addons: paid_addons,
                ..Default::default()
            },
            mana_spent,
            spent_sources: Vec::new(),
            default_destination: None,
            intrinsic_counter_prohibition: false,
            objects: Vec::new(),
            source_damage: None,
            source_payment: None,
            counter: None,
            activation_price: None,
            granted_play: None,
        };
        state.scheduler.stack.push(crate::game::scheduler::StackEntry {
            id: crate::game::state::StackId(1),
            trigger_context: super::super::TriggerContext::None,
            trigger_source_damage: None,
            trigger_occurrence: None,
            public_announcement: None,
            paid_cost: Some(paid),
            action_announcement: Some(cast_event),
            note: None,
            previous_effect_result: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            ward_payment: None,
            counter_target_snapshot: None,
            is_copy: false,
            object: crate::game::scheduler::StackObject {
                controller,
                kind: StackKind::Spell,
                source: Some(obj),
                program: crate::game::scheduler::ProgramRef {
                    card: card_id.into(),
                    ability: Some(ability_id.into()),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        });
    }

    #[test]
    fn paid_creature_mana_changes_entry_only_for_a_committed_cast_and_matching_production() {
        use crate::game::artifacts::activation::CreatureCastManaRider;
        use crate::game::artifacts::ManaSpendRestriction;
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SpentManaPortion};
        let id="00000000-0000-0000-0000-000000000938";
        let spell_id=format!("{id}:spell");
        let producer_id="00000000-0000-0000-0000-000000000939";
        let mana_id=format!("{producer_id}:mana");
        let player=SeatId(0);
        let mana=[0,0,0,0,2,0];
        let restriction=ManaSpendRestriction::CreatureCastRider(CreatureCastManaRider::EntryPlusOneCounter);
        use crate::game::artifacts::{ActivationAccess,ActivationCost,ActivationResult,ActivationSpec,ActivationTiming,ManaCost,ManaOutput};
        let catalog=crate::game::artifacts::fixture_catalog_v6(vec![
            creature_def(id,vec![
                crate::game::artifacts::fixture_ability(spell_id.clone(),AbilityKind::Spell,vec![],vec![]),
            ]),
            creature_def(producer_id,vec![
                crate::game::artifacts::fixture_ability(format!("{producer_id}:spell"),AbilityKind::Spell,vec![],vec![]),
                crate::game::artifacts::fixture_ability(mana_id.clone(),AbilityKind::Activated { activation:ActivationSpec {
                    access:ActivationAccess::BattlefieldController,timing:ActivationTiming::Priority,
                    cost:ActivationCost { mana:ManaCost {generic:0,colored:[0;6]},tap_source:true,untap_source:false,
                        sacrifice_source:false,exile_source:false,discard_source:false,life_payment:0,energy_payment:0,
                        loyalty_delta:None,crew_power:None,selected_cost:None,station:None },
                    result:ActivationResult::Mana(ManaOutput::FixedBundle(mana)),
                    spend_restriction:Some(restriction.clone()), requirements:Default::default(),
                }},vec![],vec![]),
            ]),
        ]).unwrap();
        let mut state=State::from_fixture(&catalog,Fixture {
            game_id:"paid-entry-mana".into(),seed:1,first_player:player,config:GameConfig::default(),
            players: vec![FixturePlayer {label:"A".into(),life:40}, FixturePlayer {label:"B".into(),life:40}],
            cards:vec![FixtureCard {definition:id.into(),owner:player,controller:player,
                zone:Zone::Hand,tapped:false,commander:false},
                FixtureCard {definition:producer_id.into(),owner:player,controller:player,
                    zone:Zone::Battlefield,tapped:false,commander:false}],
        }).unwrap();
        super::super::enable_event_time(&mut state).unwrap();
        let producer=state.battlefield().next().unwrap().reference();
        let proposal=super::super::ManaProductionProposal {
            actor:player,source:producer,ability:mana_id,paid_tap:true,
            replaced_bundle:mana,input_spent:None,restriction:Some(restriction),
        };
        let prepared=super::super::prepare_mana_production(&state,&catalog,&proposal,&Default::default()).unwrap();
        let production=super::super::commit_mana_production(&mut state,&catalog,prepared).unwrap();
        let hand=state.card(state.objects_in(player,Zone::Hand)[0]).unwrap().reference();
        let source=state.move_object(hand,Zone::Stack,Some(player)).unwrap();
        let portion=SpentManaPortion { source:producer,production_event:Some(production.base),amounts:mana };
        emit_spell_stack(&mut state,player,id,&spell_id,source,mana,vec![],vec![]);
        let facts=crate::game::layers::current_characteristics(&state,&catalog,source).unwrap();
        let receipt=super::super::emit(&mut state,EventKind::SpellCast {
            seat:player,source,origin:Zone::Hand,ability:spell_id,
            targets:vec![],spent:mana,spent_sources:vec![portion.clone()],
            kicker_paid:false,warped:false,evoked:false,offering:None,announced_x:None,
            addons:vec![],default_destination:None,facts,
        }).unwrap();
        let entry=state.scheduler.stack.last_mut().unwrap();
        entry.action_announcement=Some(receipt);
        entry.paid_cost.as_mut().unwrap().spent_sources=vec![portion];
        let proposal=super::super::ZoneProposal::for_object(&state,source,Zone::Battlefield,Some(player)).unwrap();
        let super::super::ZoneProgress::Complete(draft)=
            super::super::prepare_zone_change(&state,&catalog,vec![proposal.clone()]).unwrap()
        else { panic!("ordinary creature entry has no decision") };
        let mut malformed=state.clone();
        malformed.scheduler.stack.last_mut().unwrap().paid_cost.as_mut().unwrap().spent_sources[0].source=source;
        assert!(super::super::prepare_zone_change(&malformed,&catalog,vec![proposal]).is_err());
        let arrivals=super::super::commit_zone_change(&mut state,&catalog,draft).unwrap();
        assert_eq!(state.counter_kind_count(arrivals[0].object,CounterKind::PlusOnePlusOne).unwrap(),1);
    }

    #[test]
    fn bloodthirst_reads_turn_damage_and_fails_closed_without_event_time() {
        let card_id = "00000000-0000-0000-0000-000000000001";
        let def = creature_def(
            card_id,
            vec![
                crate::game::artifacts::fixture_ability(
                    format!("{card_id}:spell"),
                    AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                ),
                crate::game::artifacts::fixture_ability(
                    format!("{card_id}:entry"),
                    AbilityKind::Entry {
                        rule: EntryRule::Bloodthirst { amount: 2 },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
        );
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![def]).unwrap();
        let mut state = test_state_players(&catalog, 2);
        let prop = sample_proposal(SeatId(0), Zone::Stack, Zone::Battlefield, None);
        let mut dep = sample_departure(SeatId(0), Zone::Stack, None);
        dep.definition = card_id.into();

        assert!(matches!(
            prepare_entry_plan(&state, &catalog, &prop, &dep),
            Err(EventError::Unsupported(_))
        ));

        super::super::enable_event_time(&mut state).unwrap();
        let no_damage = prepare_entry_plan(&state, &catalog, &prop, &dep)
            .unwrap()
            .unwrap();
        assert_eq!(no_damage.counters, None);

        super::super::emit(
            &mut state,
            EventKind::Damage {
                source: super::super::DamageSource {
                    object: None,
                    controller: SeatId(0),
                    keywords: Default::default(),
                    colors: Default::default(),
                    protection_creature: None,
                },
                target: super::super::DamageTarget::Player(SeatId(1)),
                attempted: 1,
                dealt: 1,
                combat: false,
                assigned_target: None,
                combat_source: None,
                affected: None,
                equipment: Vec::new(),
            },
        )
        .unwrap();
        let damaged = prepare_entry_plan(&state, &catalog, &prop, &dep)
            .unwrap()
            .unwrap();
        assert_eq!(
            damaged.counters,
            Some(EntryCounters {
                kind: CounterKind::PlusOnePlusOne,
                amount: 2,
            })
        );
    }

    #[test]
    fn sunburst_counts_distinct_colored_mana_and_non_stack_yields_zero() {
        let card_id = "00000000-0000-0000-0000-000000000002";
        let spell_id = format!("{card_id}:spell");
        let def = creature_def(
            card_id,
            vec![
                crate::game::artifacts::fixture_ability(
                    spell_id.clone(),
                    AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                ),
                crate::game::artifacts::fixture_ability(
                    format!("{card_id}:entry"),
                    AbilityKind::Entry {
                        rule: EntryRule::Sunburst {
                            counter: CounterKind::Charge,
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
        );
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![def]).unwrap();
        let mut state = test_state_players(&catalog, 2);

        let hand_prop = sample_proposal(SeatId(0), Zone::Hand, Zone::Battlefield, None);
        let mut hand_dep = sample_departure(SeatId(0), Zone::Hand, None);
        hand_dep.definition = card_id.into();
        let non_stack = prepare_entry_plan(&state, &catalog, &hand_prop, &hand_dep)
            .unwrap()
            .unwrap();
        assert_eq!(non_stack.counters, None);

        let stack_prop = sample_proposal(SeatId(0), Zone::Stack, Zone::Battlefield, None);
        let mut stack_dep = sample_departure(SeatId(0), Zone::Stack, None);
        stack_dep.definition = card_id.into();
        // Two white, one red, one colorless -> 2 distinct WUBRG colors.
        emit_spell_stack(
            &mut state,
            SeatId(0),
            card_id,
            &spell_id,
            stack_prop.object,
            [2, 0, 0, 1, 0, 1],
            Vec::new(),
            Vec::new(),
        );
        use crate::game::artifacts::entry::EntryCounterMeasure::*;
        for (measure, expected) in [(ManaSpent, 4), (TwicePaidColors, 4), (PaidColors, 2)] {
            assert_eq!(measured_entry_count(&state, &catalog, catalog.card(card_id).unwrap(),
                &stack_prop, &stack_dep, SeatId(0), measure).unwrap(), expected);
        }
        let plan = prepare_entry_plan(&state, &catalog, &stack_prop, &stack_dep)
            .unwrap()
            .unwrap();
        assert_eq!(
            plan.counters,
            Some(EntryCounters {
                kind: CounterKind::Charge,
                amount: 2,
            })
        );
    }

    #[test]
    fn measured_entry_counts_use_current_controllers_and_separate_colors() {
        use crate::game::artifacts::entry::EntryCounterMeasure::*;
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
        use crate::game::artifacts::fixture_ability;
        let c = "00000000-0000-0000-0000-000000000311";
        let other = "00000000-0000-0000-0000-000000000312";
        let creature = |id: &str| creature_def(id, vec![
            fixture_ability(format!("{id}:spell"), AbilityKind::Spell, vec![], vec![]),
        ]);
        let mut first = creature(c);
        first.colors = vec![ManaColor::Red, ManaColor::Green];
        first.color_identity = first.colors.clone();
        let mut big = creature(other);
        big.power = Some(8);
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![first,big]).unwrap();
        let card = |id: &str, actor, zone| FixtureCard {
            definition: id.into(), owner: actor, controller: actor, zone, tapped: false, commander: false,
        };
        let a = SeatId(0);
        let b = SeatId(1);
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "measured-entry".into(), seed: 7, first_player: a, config: GameConfig::default(),
            players: vec![FixturePlayer { label:"A".into(), life:21 }, FixturePlayer { label:"B".into(), life:32 }],
            cards: vec![card(c,a,Zone::Hand), card(c,a,Zone::Battlefield), card(other,a,Zone::Graveyard),
                card(other,b,Zone::Battlefield), card(c,b,Zone::Battlefield)],
        }).unwrap();
        let existing = state.card(state.objects_in(a,Zone::Battlefield)[0]).unwrap().reference();
        state.add_counters(existing, "+1/+1", 3).unwrap();
        let source = state.card(state.objects_in(a,Zone::Hand)[0]).unwrap().reference();
        let proposal = ZoneProposal::for_object(&state,source,Zone::Battlefield,Some(a)).unwrap();
        let before = ZoneDeparture::from_card(state.object(source).unwrap(),None);
        for (measure, expected) in [
            (GreatestControlledPower,5), (GreatestControlledOrGraveyardPower,8),
            (ControlledToughness,5), (ControlledPlusOneCounters,3),
            (GreatestCreatureCount,2), (RedAndGreenCreatures,2),
            (ControllerLife,21), (ManaSpent,0), (TwicePaidColors,0),
        ] {
            assert_eq!(measured_entry_count(&state,&catalog,catalog.card(c).unwrap(),
                &proposal,&before,a,measure).unwrap(),expected);
        }
    }

    #[test]
    fn multikicker_uses_verified_addon_repetitions_and_rejects_mismatch() {
        let card_id = "00000000-0000-0000-0000-000000000003";
        let spell_id = format!("{card_id}:spell");
        let slot = crate::game::artifacts::cost::CostSlotId(0);
        let mut spell = crate::game::artifacts::fixture_ability(
            spell_id.clone(),
            AbilityKind::Spell,
            Vec::new(),
            Vec::new(),
        );
        spell.costs = Some(crate::game::artifacts::cost::CostSpec {
            objects: Vec::new(),
            x_units: 0,
            kicker: None,
            addons: vec![crate::game::artifacts::cost::RepeatableAddon {
                slot,
                mana: crate::game::artifacts::ManaCost {
                    generic: 1,
                    colored: [0, 0, 0, 0, 1, 0],
                },
            }],
            payment_modifiers: Vec::new(),
            extended_mana: None,
            ..Default::default()
        });
        let def = creature_def(
            card_id,
            vec![
                spell,
                crate::game::artifacts::fixture_ability(
                    format!("{card_id}:entry"),
                    AbilityKind::Entry {
                        rule: EntryRule::IfMultikickedCounters {
                            counter: CounterKind::PlusOnePlusOne,
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
        );
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![def]).unwrap();
        let mut state = test_state_players(&catalog, 2);

        let hand_prop = sample_proposal(SeatId(0), Zone::Hand, Zone::Battlefield, None);
        let mut hand_dep = sample_departure(SeatId(0), Zone::Hand, None);
        hand_dep.definition = card_id.into();
        let non_stack = prepare_entry_plan(&state, &catalog, &hand_prop, &hand_dep)
            .unwrap()
            .unwrap();
        assert_eq!(non_stack.counters, None);

        let stack_prop = sample_proposal(SeatId(0), Zone::Stack, Zone::Battlefield, None);
        let mut stack_dep = sample_departure(SeatId(0), Zone::Stack, None);
        stack_dep.definition = card_id.into();
        let declared = vec![crate::game::artifacts::cost::DeclaredAddon {
            slot,
            repetitions: 3,
        }];
        emit_spell_stack(
            &mut state,
            SeatId(0),
            card_id,
            &spell_id,
            stack_prop.object,
            [0, 0, 0, 0, 3, 3],
            declared.clone(),
            declared,
        );
        let plan = prepare_entry_plan(&state, &catalog, &stack_prop, &stack_dep)
            .unwrap()
            .unwrap();
        assert_eq!(
            plan.counters,
            Some(EntryCounters {
                kind: CounterKind::PlusOnePlusOne,
                amount: 3,
            })
        );

        state.scheduler.stack.clear();
        emit_spell_stack(
            &mut state,
            SeatId(0),
            card_id,
            &spell_id,
            stack_prop.object,
            [0, 0, 0, 0, 3, 3],
            vec![crate::game::artifacts::cost::DeclaredAddon {
                slot,
                repetitions: 3,
            }],
            vec![crate::game::artifacts::cost::DeclaredAddon {
                slot,
                repetitions: 1,
            }],
        );
        assert!(matches!(
            prepare_entry_plan(&state, &catalog, &stack_prop, &stack_dep),
            Err(EventError::Invalid(_))
        ));
    }

    #[test]
    fn granted_riot_keeps_separate_providers_and_rejects_missing_choices() {
        use crate::game::artifacts::{ContinuousModifier, ControllerRelation, ObjectPredicate,
            RecipientBinding, fixture_ability, fixture_catalog_v6};
        use crate::game::state::{FixtureCard, ObjectKind};
        let id = "00000000-0000-0000-0000-000000000041";
        let source_id = "00000000-0000-0000-0000-000000000042";
        let mut source = creature_def(source_id, vec![fixture_ability(
            format!("{source_id}:spell"), AbilityKind::Spell, vec![], vec![],
        )]);
        source.abilities.push(fixture_ability(format!("{source_id}:static"),
            AbilityKind::Continuous { modifier: ContinuousModifier {
                recipients: RecipientBinding::Battlefield { predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature], token: Some(false), ..Default::default()
                }},
                modifier: crate::game::layers::Modifier { keywords: vec![Keyword::Riot], ..Default::default() }
            }}, vec![], vec![]));
        let target = creature_def(id, vec![fixture_ability(format!("{id}:spell"),
            AbilityKind::Spell, vec![], vec![])]);
        let catalog = fixture_catalog_v6(vec![source, target]).unwrap();
        let mut state = test_state_players(&catalog, 2);
        let seat = SeatId(0);
        let make = |definition: &str, zone| FixtureCard {
            definition: definition.into(), zone, controller: seat, owner: seat, tapped: false, commander: false,
        };
        let first = state.insert_card(make(source_id, Zone::Battlefield), ObjectKind::Card).unwrap();
        let second = state.insert_card(make(source_id, Zone::Battlefield), ObjectKind::Card).unwrap();
        let subject = state.insert_card(make(id, Zone::Hand), ObjectKind::Card).unwrap();
        let proposal = ZoneProposal::for_object(&state, subject, Zone::Battlefield, Some(seat)).unwrap();
        let mut before = ZoneDeparture::from_card(state.object(subject).unwrap(), None);
        let plan = prepare_entry_plan(&state, &catalog, &proposal, &before).unwrap().unwrap();
        assert_eq!(plan.choices(0).count(), 2);
        assert!(plan.result([ZoneSelection::EnterWithCounters]).is_err());
        let both = plan.result([ZoneSelection::EnterWithCounters, ZoneSelection::EnterWithCounters]).unwrap();
        assert_eq!(both.counters.unwrap().amount, 2);
        let mixed = plan.result([ZoneSelection::EnterWithCounters,
            ZoneSelection::EnterWithKeyword { keyword: Keyword::Haste }]).unwrap();
        assert_eq!(mixed.counters.unwrap().amount, 1);
        assert_eq!(mixed.granted_keyword, Some(Keyword::Haste));
        let round: EntryPlan = serde_json::from_value(serde_json::to_value(&plan).unwrap()).unwrap();
        assert_eq!(round, plan);
        state.change_control(first, SeatId(1)).unwrap();
        assert_eq!(prepare_entry_plan(&state,&catalog,&proposal,&before).unwrap().unwrap().choices(0).count(), 1);
        before.physical = None;
        assert_eq!(prepare_entry_plan(&state,&catalog,&proposal,&before).unwrap().unwrap().choices(0).count(), 0);
        state.object_mut(second).unwrap().phased_out = true;
        let before = ZoneDeparture::from_card(state.object(subject).unwrap(), None);
        assert_eq!(prepare_entry_plan(&state,&catalog,&proposal,&before).unwrap().unwrap().choices(0).count(), 0);
    }

    #[test]
    fn keyword_counter_choice_restores_exact_option_and_quantity() {
        use crate::game::artifacts::instruction::CounterKeyword::{Flying, FirstStrike, Reach};
        let mut plan = sample_plan(SeatId(0));
        plan.keyword_choice = Some(KeywordCounterOption {
            ability: "entry".into(), options: [Flying, FirstStrike],
            amounts: [Some(EntryCounters { kind: CounterKind::Keyword(Flying), amount: 2 }), None],
        });
        let saved = serde_json::to_vec(&plan).unwrap();
        let restored: EntryPlan = serde_json::from_slice(&saved).unwrap();
        assert_eq!(restored, plan);
        let choose = |counter| ZoneSelection::EnterWithKeywordCounter { counter };
        assert!(restored.result([]).is_err());
        assert!(restored.result([choose(Reach)]).is_err());
        assert!(restored.result([choose(Flying), choose(FirstStrike)]).is_err());
        assert!(restored.result([choose(FirstStrike)]).unwrap().counters.is_none());
        let entry = restored.result([choose(Flying)]).unwrap();
        assert_eq!(entry.counters, Some(EntryCounters { kind: CounterKind::Keyword(Flying), amount: 2 }));
        assert_eq!(entry.granted_keyword, None);
    }

    #[test]
    fn wave3_choice_rules_fail_closed_and_tribute_routing_is_snapshot_compat() {
        let riot_id = "00000000-0000-0000-0000-000000000004";
        let opt_id = "00000000-0000-0000-0000-000000000005";
        let trib_id = "00000000-0000-0000-0000-000000000006";
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            creature_def(
                riot_id,
                vec![
                    crate::game::artifacts::fixture_ability(
                        format!("{riot_id}:spell"),
                        AbilityKind::Spell,
                        Vec::new(),
                        Vec::new(),
                    ),
                    crate::game::artifacts::fixture_ability(
                        format!("{riot_id}:entry"),
                        AbilityKind::Entry {
                            rule: EntryRule::Riot { amount: 1 },
                        },
                        Vec::new(),
                        Vec::new(),
                    ),
                ],
            ),
            creature_def(
                opt_id,
                vec![
                    crate::game::artifacts::fixture_ability(
                        format!("{opt_id}:spell"),
                        AbilityKind::Spell,
                        Vec::new(),
                        Vec::new(),
                    ),
                    crate::game::artifacts::fixture_ability(
                        format!("{opt_id}:entry"),
                        AbilityKind::Entry {
                            rule: EntryRule::OptionalCounters {
                                counter: CounterKind::PlusOnePlusOne,
                                amount: 2,
                            },
                        },
                        Vec::new(),
                        Vec::new(),
                    ),
                ],
            ),
            creature_def(
                trib_id,
                vec![
                    crate::game::artifacts::fixture_ability(
                        format!("{trib_id}:spell"),
                        AbilityKind::Spell,
                        Vec::new(),
                        Vec::new(),
                    ),
                    crate::game::artifacts::fixture_ability(
                        format!("{trib_id}:entry"),
                        AbilityKind::Entry {
                            rule: EntryRule::Tribute {
                                amount: 3,
                                link_id: "trib_1".into(),
                            },
                        },
                        Vec::new(),
                        Vec::new(),
                    ),
                ],
            ),
        ])
        .unwrap();
        let state = test_state_players(&catalog, 2);
        let prop = sample_proposal(SeatId(0), Zone::Stack, Zone::Battlefield, None);

        let mut riot_dep = sample_departure(SeatId(0), Zone::Stack, None);
        riot_dep.definition = riot_id.into();
        let riot_plan = prepare_entry_plan(&state, &catalog, &prop, &riot_dep)
            .unwrap()
            .unwrap();
        assert_eq!(riot_plan.choices(0).count(), 1);
        assert!(riot_plan.result([]).is_err());
        assert!(
            riot_plan
                .result([ZoneSelection::EnterWithKeyword {
                    keyword: Keyword::Flying,
                }])
                .is_err()
        );
        let riot_counter = riot_plan
            .result([ZoneSelection::EnterWithCounters])
            .unwrap();
        assert_eq!(
            riot_counter.counters,
            Some(EntryCounters {
                kind: CounterKind::PlusOnePlusOne,
                amount: 1,
            })
        );
        assert_eq!(riot_counter.granted_keyword, None);
        let riot_haste = riot_plan
            .result([ZoneSelection::EnterWithKeyword {
                keyword: Keyword::Haste,
            }])
            .unwrap();
        assert_eq!(riot_haste.counters, None);
        assert_eq!(riot_haste.granted_keyword, Some(Keyword::Haste));

        let mut opt_dep = sample_departure(SeatId(0), Zone::Stack, None);
        opt_dep.definition = opt_id.into();
        let opt_plan = prepare_entry_plan(&state, &catalog, &prop, &opt_dep)
            .unwrap()
            .unwrap();
        assert_eq!(opt_plan.choices(0).count(), 1);
        assert!(opt_plan.result([]).is_err());
        assert_eq!(
            opt_plan
                .result([ZoneSelection::EnterWithCounters])
                .unwrap()
                .counters,
            Some(EntryCounters {
                kind: CounterKind::PlusOnePlusOne,
                amount: 2,
            })
        );
        assert_eq!(
            opt_plan
                .result([ZoneSelection::DeclineEntryCounters])
                .unwrap()
                .counters,
            None
        );

        let mut trib_dep = sample_departure(SeatId(0), Zone::Stack, None);
        trib_dep.definition = trib_id.into();
        let trib_plan = prepare_entry_plan(&state, &catalog, &prop, &trib_dep)
            .unwrap()
            .unwrap();
        assert_eq!(trib_plan.choices(0).count(), 2);
        assert!(trib_plan.result([ZoneSelection::EnterWithCounters]).is_err());
        let paid_tribute = trib_plan
            .result([
                ZoneSelection::ChooseOpponent { seat: SeatId(1) },
                ZoneSelection::EnterWithCounters,
            ])
            .unwrap();
        assert_eq!(paid_tribute.opponent, Some(SeatId(1)));
        assert_eq!(
            paid_tribute.counters,
            Some(EntryCounters {
                kind: CounterKind::PlusOnePlusOne,
                amount: 3,
            })
        );
        let declined_tribute = trib_plan
            .result([
                ZoneSelection::ChooseOpponent { seat: SeatId(1) },
                ZoneSelection::DeclineEntryCounters,
            ])
            .unwrap();
        assert_eq!(declined_tribute.opponent, Some(SeatId(1)));
        assert_eq!(declined_tribute.counters, None);
        assert_eq!(paid_tribute.unpaid_tribute_link, None);
        assert_eq!(declined_tribute.unpaid_tribute_link.as_deref(), Some("trib_1"));

        // Snapshot compatibility: optional fields omitted when None.
        let legacy_plan = sample_plan(SeatId(0));
        let json = serde_json::to_value(&legacy_plan).unwrap();
        assert!(json.get("optional_counters").is_none());
        assert!(json.get("riot").is_none());
        assert!(json.get("tribute").is_none());
        let decoded: EntryPlan = serde_json::from_value(json).unwrap();
        assert_eq!(decoded, legacy_plan);

        // Two-step tribute actor routing: sole opponent auto-binds.
        let mut two_player = sample_plan(SeatId(0));
        two_player.tribute = Some(TributeOption {
            ability: "trib".into(),
            amount: 3,
            link_id: "trib_1".into(),
            candidates: vec![SeatId(1)],
        });
        assert_eq!(
            two_player.tribute_actor_step(None).unwrap(),
            Some(TributeActorStep::ChooseTribute { actor: SeatId(1) })
        );
        assert!(two_player.tribute_actor_step(Some(SeatId(2))).is_err());

        // 3P+: controller chooses opponent, then chosen opponent answers tribute.
        let mut three_player = sample_plan(SeatId(0));
        three_player.tribute = Some(TributeOption {
            ability: "trib".into(),
            amount: 3,
            link_id: "trib_1".into(),
            candidates: vec![SeatId(1), SeatId(2)],
        });
        assert_eq!(
            three_player.tribute_actor_step(None).unwrap(),
            Some(TributeActorStep::ChooseOpponent {
                actor: SeatId(0),
                candidates: vec![SeatId(1), SeatId(2)],
            })
        );
        assert_eq!(
            three_player.tribute_actor_step(Some(SeatId(2))).unwrap(),
            Some(TributeActorStep::ChooseTribute { actor: SeatId(2) })
        );
        assert!(three_player.tribute_actor_step(Some(SeatId(0))).is_err());
    }

    #[test]
    fn storm_entity_other_spells_cast_excludes_self_on_stack_entry() {
        use crate::game::artifacts::quantity::{QueryQuantity, QueryReduction};

        let all_id = "00000000-0000-0000-0000-000000000007";
        let ctrl_id = "00000000-0000-0000-0000-000000000008";
        let all_spell_id = format!("{all_id}:spell");
        let ctrl_spell_id = format!("{ctrl_id}:spell");
        let make_def = |id: &str, scope: ZoneScope| {
            creature_def(
                id,
                vec![
                    crate::game::artifacts::fixture_ability(
                        format!("{id}:spell"),
                        AbilityKind::Spell,
                        Vec::new(),
                        Vec::new(),
                    ),
                    crate::game::artifacts::fixture_ability(
                        format!("{id}:entry"),
                        AbilityKind::Entry {
                            rule: EntryRule::DynamicCounters {
                                counter: CounterKind::PlusOnePlusOne,
                                amount: AmountExpr::PublicQuery {
                                    quantity: QueryQuantity {
                                        domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                                            scope,
                                        }),
                                        predicate: crate::game::artifacts::ObjectPredicate::default(),
                                        reduction: QueryReduction::Count,
                                    },
                                    read: ObjectRead::Current,
                                },
                                coefficient: 1,
                                offset: 0,
                            },
                        },
                        Vec::new(),
                        Vec::new(),
                    ),
                ],
            )
        };
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            make_def(all_id, ZoneScope::AllPlayers),
            make_def(ctrl_id, ZoneScope::Controller),
        ])
        .unwrap();

        for use_event_time in [false, true] {
            let mut state = test_state_players(&catalog, 2);
            if use_event_time {
                super::super::enable_event_time(&mut state).unwrap();
            }
            let stack_prop = sample_proposal(SeatId(0), Zone::Stack, Zone::Battlefield, None);
            let mut all_stack_dep = sample_departure(SeatId(0), Zone::Stack, None);
            all_stack_dep.definition = all_id.into();

            // Only Storm Entity itself cast this turn -> 0 counters after self-exclusion.
            emit_spell_stack(
                &mut state,
                SeatId(0),
                all_id,
                &all_spell_id,
                stack_prop.object,
                [0; 6],
                Vec::new(),
                Vec::new(),
            );
            let solo_plan = prepare_entry_plan(&state, &catalog, &stack_prop, &all_stack_dep)
                .unwrap()
                .unwrap();
            assert_eq!(solo_plan.counters, None);

            // Emit one other spell cast by opponent (SeatId(1)).
            super::super::emit(
                &mut state,
                EventKind::SpellCast {
                    seat: SeatId(1),
                    source: ObjectRef {
                        id: ObjectId(99),
                        incarnation: 1,
                    },
                    origin: Zone::Hand,
                    ability: "other:spell".into(),
                    targets: Vec::new(),
                    spent: [0; 6],
                    spent_sources: Vec::new(),
                    kicker_paid: false,
                    warped: false,
                    evoked: false,
                    offering: None,
                    announced_x: None,
                    addons: Vec::new(),
                    default_destination: None,
                    facts: None,
                },
            )
            .unwrap();

            // Resolving from stack excludes self (2 total - 1 self = 1 counter).
            let stack_plan = prepare_entry_plan(&state, &catalog, &stack_prop, &all_stack_dep)
                .unwrap()
                .unwrap();
            assert_eq!(
                stack_plan.counters,
                Some(EntryCounters {
                    kind: CounterKind::PlusOnePlusOne,
                    amount: 1,
                })
            );

            // Entering from hand does not exclude self (2 total).
            let hand_prop = sample_proposal(SeatId(0), Zone::Hand, Zone::Battlefield, None);
            let mut hand_dep = sample_departure(SeatId(0), Zone::Hand, None);
            hand_dep.definition = all_id.into();
            let hand_plan = prepare_entry_plan(&state, &catalog, &hand_prop, &hand_dep)
                .unwrap()
                .unwrap();
            assert_eq!(
                hand_plan.counters,
                Some(EntryCounters {
                    kind: CounterKind::PlusOnePlusOne,
                    amount: 2,
                })
            );

            // Stack entry with no matching SpellCast event (e.g., copy) keeps all 2.
            let copy_obj = ObjectRef {
                id: ObjectId(2),
                incarnation: 1,
            };
            let mut copy_prop = sample_proposal(SeatId(0), Zone::Stack, Zone::Battlefield, None);
            copy_prop.object = copy_obj;
            let mut copy_dep = sample_departure(SeatId(0), Zone::Stack, None);
            copy_dep.object = copy_obj;
            copy_dep.definition = all_id.into();
            let copy_plan = prepare_entry_plan(&state, &catalog, &copy_prop, &copy_dep)
                .unwrap()
                .unwrap();
            assert_eq!(
                copy_plan.counters,
                Some(EntryCounters {
                    kind: CounterKind::PlusOnePlusOne,
                    amount: 2,
                })
            );

            // Controller-scoped query entering under opponent's control does not
            // subtract a SpellCast event cast by a different seat.
            state.scheduler.stack.clear();
            let ctrl_obj = ObjectRef {
                id: ObjectId(3),
                incarnation: 1,
            };
            emit_spell_stack(
                &mut state,
                SeatId(0),
                ctrl_id,
                &ctrl_spell_id,
                ctrl_obj,
                [0; 6],
                Vec::new(),
                Vec::new(),
            );
            let mut ctrl_prop = sample_proposal(SeatId(0), Zone::Stack, Zone::Battlefield, None);
            ctrl_prop.object = ctrl_obj;
            ctrl_prop.controller = Some(SeatId(1));
            let mut ctrl_dep = sample_departure(SeatId(0), Zone::Stack, None);
            ctrl_dep.object = ctrl_obj;
            ctrl_dep.definition = ctrl_id.into();
            let ctrl_plan = prepare_entry_plan(&state, &catalog, &ctrl_prop, &ctrl_dep)
                .unwrap()
                .unwrap();
            assert_eq!(
                ctrl_plan.counters,
                Some(EntryCounters {
                    kind: CounterKind::PlusOnePlusOne,
                    amount: 1,
                })
            );
        }
    }

    #[test]
    fn choose_color_excluding_validates_wubrg_and_excluded_color() {
        let unplanned = sample_plan(SeatId(0));
        assert!(matches!(
            apply_choose_color_excluding(&unplanned, None, ManaColor::Blue),
            Err(EventError::Invalid(_))
        ));

        let mut plan = sample_plan(SeatId(0));
        plan.color = Some("thriving".into());
        assert_eq!(
            apply_choose_color_excluding(&plan, None, ManaColor::Blue).unwrap(),
            ManaColor::Blue
        );
        assert!(matches!(
            apply_choose_color_excluding(&plan, None, ManaColor::Colorless),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            apply_choose_color_excluding(&plan, Some(ManaColor::Colorless), ManaColor::Blue),
            Err(EventError::Invalid(_))
        ));

        for excluded in ENTRY_COLORS {
            assert!(matches!(
                apply_choose_color_excluding(&plan, Some(excluded), excluded),
                Err(EventError::Invalid(_))
            ));
            assert!(matches!(
                apply_choose_color_excluding(&plan, Some(excluded), ManaColor::Colorless),
                Err(EventError::Invalid(_))
            ));
            for chosen in ENTRY_COLORS {
                if chosen != excluded {
                    assert_eq!(
                        apply_choose_color_excluding(&plan, Some(excluded), chosen).unwrap(),
                        chosen
                    );
                }
            }
        }
    }

    #[test]
    fn choose_color_excluding_plan_offers_four_colors_and_gates_pre_v6() {
        let thriving_id = "00000000-0000-0000-0000-000000000011";
        let thriving = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: thriving_id.into(),
            name: "Thriving Isle".into(),
            card_types: vec![CardType::Land],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![
                crate::game::artifacts::fixture_ability(
                    format!("{thriving_id}:tapped"),
                    AbilityKind::Entry {
                        rule: EntryRule::Tapped,
                    },
                    Vec::new(),
                    Vec::new(),
                ),
                crate::game::artifacts::fixture_ability(
                    format!("{thriving_id}:color"),
                    AbilityKind::Entry {
                        rule: EntryRule::ChooseColorExcluding {
                            excluded: ManaColor::Blue,
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
                crate::game::artifacts::fixture_ability(
                    format!("{thriving_id}:mana"),
                    AbilityKind::Activated {
                        activation: crate::game::artifacts::ActivationSpec {
                            access: crate::game::artifacts::ActivationAccess::BattlefieldController,
                            timing: crate::game::artifacts::ActivationTiming::Priority,
                            cost: crate::game::artifacts::ActivationCost {
                                mana: crate::game::artifacts::ManaCost {
                                    generic: 0,
                                    colored: [0; 6],
                                },
                                tap_source: true,
                                untap_source: false,
                                sacrifice_source: false,
                                exile_source: false,
                                discard_source: false,
                                life_payment: 0,
                                loyalty_delta: None,
                                crew_power: None,
                                energy_payment: 0,
                                selected_cost: None,
                                station: None,
                            },
                            result: crate::game::artifacts::ActivationResult::Mana(
                                crate::game::artifacts::ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]),
                            ),
                            spend_restriction: None,
                            requirements: crate::game::artifacts::ActivationRequirements::default(),
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
            source: crate::game::artifacts::fixture_card_provenance(),
            saga_final_chapter: None,
        };
        // Pre-v6 catalogs reject ChooseColorExcluding.
        assert!(crate::game::artifacts::fixture_catalog(vec![thriving.clone()]).is_err());

        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![thriving]).unwrap();
        let state = test_state_players(&catalog, 2);
        let prop = sample_proposal(SeatId(0), Zone::Hand, Zone::Battlefield, None);
        let mut dep = sample_departure(SeatId(0), Zone::Hand, None);
        dep.definition = thriving_id.into();

        let plan = prepare_entry_plan(&state, &catalog, &prop, &dep)
            .unwrap()
            .unwrap();
        assert!(plan.tapped);
        assert!(plan.extended);
        assert_eq!(plan.excluded_color, Some(ManaColor::Blue));
        assert_eq!(
            plan.color_options().unwrap(),
            vec![
                ManaColor::White,
                ManaColor::Black,
                ManaColor::Red,
                ManaColor::Green,
            ]
        );
        // Emits the 4 non-excluded WUBRG colors via widened ZoneChoiceKind::EntryColor.
        let offered: Vec<_> = plan.choices(0).collect();
        assert_eq!(offered.len(), 1);
        assert!(matches!(
            &offered[0].1,
            ZoneChoiceKind::EntryColor { colors }
                if *colors == vec![
                    ManaColor::White,
                    ManaColor::Black,
                    ManaColor::Red,
                    ManaColor::Green,
                ]
        ));
        // Fails closed when missing, excluded, or colorless.
        assert!(matches!(plan.result([]), Err(EventError::Invalid(_))));
        assert!(matches!(
            plan.result([ZoneSelection::ChooseColor {
                color: ManaColor::Blue,
            }]),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            plan.result([ZoneSelection::ChooseColor {
                color: ManaColor::Colorless,
            }]),
            Err(EventError::Invalid(_))
        ));
        for chosen in [
            ManaColor::White,
            ManaColor::Black,
            ManaColor::Red,
            ManaColor::Green,
        ] {
            assert_eq!(
                plan.result([ZoneSelection::ChooseColor { color: chosen }])
                    .unwrap()
                    .color,
                Some(chosen)
            );
        }

        // Snapshot compatibility: excluded_color omitted when None.
        let legacy = sample_plan(SeatId(0));
        let json = serde_json::to_value(&legacy).unwrap();
        assert!(json.get("excluded_color").is_none());
        let decoded: EntryPlan = serde_json::from_value(json).unwrap();
        assert_eq!(decoded, legacy);
    }

    #[test]
    fn devour_precommit_fails_closed_validates_targets_and_gates_pre_v6() {
        let devour_id = "00000000-0000-0000-0000-000000000012";
        let creature_id = "00000000-0000-0000-0000-000000000013";
        let artifact_id = "00000000-0000-0000-0000-000000000014";
        let food_id = "00000000-0000-0000-0000-000000000015";
        let devour_def = creature_def(
            devour_id,
            vec![
                crate::game::artifacts::fixture_ability(
                    format!("{devour_id}:spell"),
                    AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                ),
                crate::game::artifacts::fixture_ability(
                    format!("{devour_id}:entry"),
                    AbilityKind::Entry {
                        rule: EntryRule::Devour {
                            quality: DevourQuality::Creature,
                            multiplier: DevourMultiplier::Fixed(2),
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
        );
        // Pre-v6 catalogs reject Devour.
        assert!(crate::game::artifacts::fixture_catalog(vec![devour_def.clone()]).is_err());

        let token_creature = creature_def(
            creature_id,
            vec![crate::game::artifacts::fixture_ability(
                format!("{creature_id}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
        );
        let artifact = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: artifact_id.into(),
            name: "Plain Artifact".into(),
            card_types: vec![CardType::Artifact],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(crate::game::artifacts::ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![crate::game::artifacts::fixture_ability(
                format!("{artifact_id}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
            source: crate::game::artifacts::fixture_card_provenance(),
            saga_final_chapter: None,
        };
        let food = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: food_id.into(),
            name: "Food Artifact".into(),
            card_types: vec![CardType::Artifact],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec!["Food".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(crate::game::artifacts::ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![crate::game::artifacts::fixture_ability(
                format!("{food_id}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
            source: crate::game::artifacts::fixture_card_provenance(),
            saga_final_chapter: None,
        };

        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            devour_def,
            token_creature,
            artifact,
            food,
        ])
        .unwrap();
        let state = State::from_fixture(
            &catalog,
            crate::game::state::Fixture {
                game_id: "devour-precommit-test".into(),
                seed: 1,
                first_player: SeatId(0),
                config: crate::game::state::GameConfig::default(),
                players: vec![
                    crate::game::state::FixturePlayer {
                        label: "P0".into(),
                        life: 40,
                    },
                    crate::game::state::FixturePlayer {
                        label: "P1".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    crate::game::state::FixtureCard {
                        definition: creature_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    crate::game::state::FixtureCard {
                        definition: creature_id.into(),
                        owner: SeatId(1),
                        controller: SeatId(1),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    crate::game::state::FixtureCard {
                        definition: artifact_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    crate::game::state::FixtureCard {
                        definition: food_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    crate::game::state::FixtureCard {
                        definition: creature_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();

        let prop = sample_proposal(SeatId(0), Zone::Stack, Zone::Battlefield, None);
        let mut dep = sample_departure(SeatId(0), Zone::Stack, None);
        dep.definition = devour_id.into();
        // Unprovided sacrifice selection fails closed in prepare_entry_plan.
        assert!(matches!(
            prepare_entry_plan(&state, &catalog, &prop, &dep),
            Err(EventError::Unsupported(_))
        ));

        // Pure counter calculation (CR 702.82a).
        assert_eq!(
            resolve_devour_counters(DevourQuality::Creature, DevourMultiplier::Fixed(0), 3).unwrap(),
            0
        );
        assert_eq!(
            resolve_devour_counters(DevourQuality::Creature, DevourMultiplier::Fixed(2), 0).unwrap(),
            0
        );
        assert_eq!(
            resolve_devour_counters(DevourQuality::Creature, DevourMultiplier::Fixed(2), 3).unwrap(),
            6
        );
        assert_eq!(
            resolve_devour_counters(
                DevourQuality::Creature,
                DevourMultiplier::DevouredCount,
                0
            )
            .unwrap(),
            0
        );
        assert_eq!(
            resolve_devour_counters(
                DevourQuality::Creature,
                DevourMultiplier::DevouredCount,
                3
            )
            .unwrap(),
            9
        );
        assert!(matches!(
            resolve_devour_counters(
                DevourQuality::Artifact,
                DevourMultiplier::DevouredCount,
                2
            ),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            resolve_devour_counters(
                DevourQuality::Creature,
                DevourMultiplier::DevouredCount,
                50_000
            ),
            Err(EventError::Dependency(_))
        ));
        assert!(matches!(
            resolve_devour_counters(
                DevourQuality::Creature,
                DevourMultiplier::Fixed(u32::MAX),
                0
            ),
            Err(EventError::Invalid(_))
        ));

        let ref_of = |owner: SeatId, zone: Zone, def_id: &str| {
            state
                .objects_in(owner, zone)
                .iter()
                .map(|&id| state.card(id).unwrap())
                .find(|card| card.definition == def_id)
                .unwrap()
                .reference()
        };
        let p0_creature = ref_of(SeatId(0), Zone::Battlefield, creature_id);
        let p1_creature = ref_of(SeatId(1), Zone::Battlefield, creature_id);
        let p0_artifact = ref_of(SeatId(0), Zone::Battlefield, artifact_id);
        let p0_food = ref_of(SeatId(0), Zone::Battlefield, food_id);
        let p0_hand_creature = ref_of(SeatId(0), Zone::Hand, creature_id);
        let entering = ObjectRef {
            id: ObjectId(999),
            incarnation: 1,
        };

        assert!(matches!(
            resolve_devour_entry_counters(
                &state,
                &catalog,
                SeatId(0),
                entering,
                DevourQuality::Creature,
                DevourMultiplier::Fixed(2),
                None
            ),
            Err(EventError::Unsupported(_))
        ));
        assert_eq!(
            resolve_devour_entry_counters(
                &state,
                &catalog,
                SeatId(0),
                entering,
                DevourQuality::Creature,
                DevourMultiplier::Fixed(2),
                Some(&[])
            )
            .unwrap(),
            0
        );
        assert_eq!(
            resolve_devour_entry_counters(
                &state,
                &catalog,
                SeatId(0),
                entering,
                DevourQuality::Creature,
                DevourMultiplier::Fixed(2),
                Some(&[p0_creature])
            )
            .unwrap(),
            2
        );
        assert_eq!(
            resolve_devour_entry_counters(
                &state,
                &catalog,
                SeatId(0),
                entering,
                DevourQuality::Food,
                DevourMultiplier::Fixed(3),
                Some(&[p0_food])
            )
            .unwrap(),
            3
        );
        assert!(matches!(
            resolve_devour_entry_counters(
                &state,
                &catalog,
                SeatId(0),
                entering,
                DevourQuality::Food,
                DevourMultiplier::Fixed(3),
                Some(&[p0_artifact])
            ),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            resolve_devour_entry_counters(
                &state,
                &catalog,
                SeatId(0),
                entering,
                DevourQuality::Creature,
                DevourMultiplier::Fixed(2),
                Some(&[p0_creature, p0_creature])
            ),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            resolve_devour_entry_counters(
                &state,
                &catalog,
                SeatId(0),
                p0_creature,
                DevourQuality::Creature,
                DevourMultiplier::Fixed(2),
                Some(&[p0_creature])
            ),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            resolve_devour_entry_counters(
                &state,
                &catalog,
                SeatId(0),
                entering,
                DevourQuality::Creature,
                DevourMultiplier::Fixed(2),
                Some(&[p1_creature])
            ),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            resolve_devour_entry_counters(
                &state,
                &catalog,
                SeatId(0),
                entering,
                DevourQuality::Creature,
                DevourMultiplier::Fixed(2),
                Some(&[p0_hand_creature])
            ),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            resolve_devour_entry_counters(
                &state,
                &catalog,
                SeatId(0),
                entering,
                DevourQuality::Creature,
                DevourMultiplier::Fixed(2),
                Some(&[p0_artifact])
            ),
            Err(EventError::Invalid(_))
        ));
    }

    #[test]
    fn amplify_precommit_fails_closed_validates_reveals_and_gates_pre_v6() {
        let amplify_id = "00000000-0000-0000-0000-000000000016";
        let dragon_id = "00000000-0000-0000-0000-000000000017";
        let goblin_id = "00000000-0000-0000-0000-000000000018";
        let enchantment_id = "00000000-0000-0000-0000-000000000019";

        let mut amplify_def = creature_def(
            amplify_id,
            vec![
                crate::game::artifacts::fixture_ability(
                    format!("{amplify_id}:spell"),
                    AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                ),
                crate::game::artifacts::fixture_ability(
                    format!("{amplify_id}:entry"),
                    AbilityKind::Entry {
                        rule: EntryRule::Amplify { multiplier: 2 },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
        );
        amplify_def.subtypes = vec!["Dragon".into()];
        // Pre-v6 catalogs reject Amplify.
        assert!(crate::game::artifacts::fixture_catalog(vec![amplify_def.clone()]).is_err());

        let mut dragon = creature_def(
            dragon_id,
            vec![crate::game::artifacts::fixture_ability(
                format!("{dragon_id}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
        );
        dragon.subtypes = vec!["dragon".into()];
        let mut goblin = creature_def(
            goblin_id,
            vec![crate::game::artifacts::fixture_ability(
                format!("{goblin_id}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
        );
        goblin.subtypes = vec!["Goblin".into()];
        let non_creature_same_subtype = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: enchantment_id.into(),
            name: "Non-Creature Dragon Label".into(),
            card_types: vec![CardType::Enchantment],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec!["Dragon".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(crate::game::artifacts::ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![crate::game::artifacts::fixture_ability(
                format!("{enchantment_id}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
            source: crate::game::artifacts::fixture_card_provenance(),
            saga_final_chapter: None,
        };

        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            amplify_def.clone(),
            dragon,
            goblin,
            non_creature_same_subtype,
        ])
        .unwrap();
        let state = State::from_fixture(
            &catalog,
            crate::game::state::Fixture {
                game_id: "amplify-precommit-test".into(),
                seed: 1,
                first_player: SeatId(0),
                config: crate::game::state::GameConfig::default(),
                players: vec![
                    crate::game::state::FixturePlayer {
                        label: "P0".into(),
                        life: 40,
                    },
                    crate::game::state::FixturePlayer {
                        label: "P1".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    crate::game::state::FixtureCard {
                        definition: dragon_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    crate::game::state::FixtureCard {
                        definition: goblin_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    crate::game::state::FixtureCard {
                        definition: enchantment_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    crate::game::state::FixtureCard {
                        definition: dragon_id.into(),
                        owner: SeatId(1),
                        controller: SeatId(1),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    crate::game::state::FixtureCard {
                        definition: dragon_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();

        let prop = sample_proposal(SeatId(0), Zone::Stack, Zone::Battlefield, None);
        let mut dep = sample_departure(SeatId(0), Zone::Stack, None);
        dep.definition = amplify_id.into();
        // Unprovided reveal selection fails closed in prepare_entry_plan.
        assert!(matches!(
            prepare_entry_plan(&state, &catalog, &prop, &dep),
            Err(EventError::Unsupported(_))
        ));

        // Pure counter calculation (CR 702.38a).
        assert_eq!(resolve_amplify_counters(0, 3).unwrap(), 0);
        assert_eq!(resolve_amplify_counters(2, 0).unwrap(), 0);
        assert_eq!(resolve_amplify_counters(2, 3).unwrap(), 6);
        assert!(matches!(
            resolve_amplify_counters(i32::MAX as u32, 2),
            Err(EventError::Dependency(_))
        ));
        assert!(matches!(
            resolve_amplify_counters(u32::MAX, 0),
            Err(EventError::Invalid(_))
        ));

        let ref_of = |owner: SeatId, zone: Zone, def_id: &str| {
            state
                .objects_in(owner, zone)
                .iter()
                .map(|&id| state.card(id).unwrap())
                .find(|card| card.definition == def_id)
                .unwrap()
                .reference()
        };
        let p0_hand_dragon = ref_of(SeatId(0), Zone::Hand, dragon_id);
        let p0_hand_goblin = ref_of(SeatId(0), Zone::Hand, goblin_id);
        let p0_hand_enchant = ref_of(SeatId(0), Zone::Hand, enchantment_id);
        let p1_hand_dragon = ref_of(SeatId(1), Zone::Hand, dragon_id);
        let p0_bf_dragon = ref_of(SeatId(0), Zone::Battlefield, dragon_id);
        let entering = ObjectRef {
            id: ObjectId(999),
            incarnation: 1,
        };

        assert!(matches!(
            resolve_amplify_entry_counters(
                &state,
                &catalog,
                &amplify_def,
                SeatId(0),
                entering,
                2,
                None
            ),
            Err(EventError::Unsupported(_))
        ));
        assert_eq!(
            resolve_amplify_entry_counters(
                &state,
                &catalog,
                &amplify_def,
                SeatId(0),
                entering,
                2,
                Some(&[])
            )
            .unwrap(),
            0
        );
        assert_eq!(
            resolve_amplify_entry_counters(
                &state,
                &catalog,
                &amplify_def,
                SeatId(0),
                entering,
                2,
                Some(&[p0_hand_dragon])
            )
            .unwrap(),
            2
        );
        assert!(matches!(
            resolve_amplify_entry_counters(
                &state,
                &catalog,
                &amplify_def,
                SeatId(0),
                entering,
                2,
                Some(&[p0_hand_dragon, p0_hand_dragon])
            ),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            resolve_amplify_entry_counters(
                &state,
                &catalog,
                &amplify_def,
                SeatId(0),
                p0_hand_dragon,
                2,
                Some(&[p0_hand_dragon])
            ),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            resolve_amplify_entry_counters(
                &state,
                &catalog,
                &amplify_def,
                SeatId(0),
                entering,
                2,
                Some(&[p0_hand_goblin])
            ),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            resolve_amplify_entry_counters(
                &state,
                &catalog,
                &amplify_def,
                SeatId(0),
                entering,
                2,
                Some(&[p0_hand_enchant])
            ),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            resolve_amplify_entry_counters(
                &state,
                &catalog,
                &amplify_def,
                SeatId(0),
                entering,
                2,
                Some(&[p1_hand_dragon])
            ),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            resolve_amplify_entry_counters(
                &state,
                &catalog,
                &amplify_def,
                SeatId(0),
                entering,
                2,
                Some(&[p0_bf_dragon])
            ),
            Err(EventError::Invalid(_))
        ));
    }

    #[test]
    fn read_ahead_chapter_choice_replaces_intrinsic_lore_and_validates_bounds() {
        let mut plan = sample_plan(SeatId(0));
        assert_eq!(plan.default_read_ahead_chapter().unwrap(), None);
        assert!(plan.resolve_read_ahead_entry(1).is_err());

        // Omit-when-None serde backward compatibility.
        let encoded = serde_json::to_value(&plan).unwrap();
        assert!(encoded.get("read_ahead").is_none());
        let decoded: EntryPlan = serde_json::from_value(encoded).unwrap();
        assert_eq!(decoded.read_ahead, None);

        // Intrinsic 1-lore counter (CR 714.3a) is replaced by chosen chapter (NOT summed).
        plan.counters = Some(EntryCounters {
            kind: CounterKind::Lore,
            amount: 1,
        });
        plan.read_ahead = Some(ReadAheadOption {
            provider: None,
            ability: AbilityId::from("static:front:read-ahead"),
            chapters: vec![1, 2, 3],
        });
        assert_eq!(plan.default_read_ahead_chapter().unwrap(), Some(1));

        for chosen in [1u8, 2, 3] {
            let first = plan.resolve_read_ahead_entry(chosen).unwrap();
            let replay = plan.resolve_read_ahead_entry(chosen).unwrap();
            assert_eq!(first, replay);
            assert_eq!(
                first.counters,
                Some(EntryCounters {
                    kind: CounterKind::Lore,
                    amount: u32::from(chosen),
                })
            );
        }

        // Out-of-range and malformed chapter choices fail closed.
        assert!(matches!(
            plan.resolve_read_ahead_entry(0),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            plan.resolve_read_ahead_entry(4),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            validate_read_ahead_choice(&[1, 3], 2),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            validate_read_ahead_choice(&[], 1),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            validate_read_ahead_choice(&[0, 1], 1),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            validate_read_ahead_choice(&[2, 2], 2),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            validate_read_ahead_choice(&[3, 2, 1], 2),
            Err(EventError::Invalid(_))
        ));

        // Conflicting non-lore counter slot fails closed instead of silently clobbering.
        let mut conflicting = plan.clone();
        conflicting.counters = Some(EntryCounters {
            kind: CounterKind::PlusOnePlusOne,
            amount: 1,
        });
        assert!(matches!(
            conflicting.resolve_read_ahead_entry(2),
            Err(EventError::Unsupported(_))
        ));
    }

    #[test]
    fn read_ahead_end_to_end_entry_choice_replaces_lore_and_gates_entry_turn_triggers() {
        let saga_id = "00000000-0000-0000-0000-000000000099";
        let ch1_id = format!("{saga_id}:ch:1");
        let ch2_id = format!("{saga_id}:ch:2");
        let ch3_id = format!("{saga_id}:ch:3");
        let saga_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: saga_id.into(),
            name: "Read Ahead Test Saga".into(),
            card_types: vec![CardType::Enchantment],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec!["saga".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(crate::game::artifacts::ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![
                crate::game::artifacts::fixture_ability(
                    format!("{saga_id}:spell"),
                    AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                ),
                crate::game::artifacts::fixture_ability(
                    format!("{saga_id}:entry:lore"),
                    AbilityKind::Entry {
                        rule: EntryRule::IntrinsicCounter {
                            counter: CounterKind::Lore,
                            amount: 1,
                            required_type: Some(
                                crate::game::artifacts::entry::IntrinsicCounterType::Saga,
                            ),
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
                crate::game::artifacts::fixture_ability(
                    format!("{saga_id}:entry:read_ahead"),
                    AbilityKind::Entry {
                        rule: EntryRule::ReadAhead {
                            chapters: vec![1, 2, 3],
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
                crate::game::artifacts::fixture_ability(
                    ch1_id.clone(),
                    AbilityKind::Triggered {
                        event: crate::game::artifacts::TriggerEvent::SagaChapter { chapter: 1 },
                    },
                    Vec::new(),
                    vec![crate::game::artifacts::Operation::Draw { amount: 1 }],
                ),
                crate::game::artifacts::fixture_ability(
                    ch2_id.clone(),
                    AbilityKind::Triggered {
                        event: crate::game::artifacts::TriggerEvent::SagaChapter { chapter: 2 },
                    },
                    Vec::new(),
                    vec![crate::game::artifacts::Operation::Draw { amount: 1 }],
                ),
                crate::game::artifacts::fixture_ability(
                    ch3_id.clone(),
                    AbilityKind::Triggered {
                        event: crate::game::artifacts::TriggerEvent::SagaChapter { chapter: 3 },
                    },
                    Vec::new(),
                    vec![crate::game::artifacts::Operation::Draw { amount: 1 }],
                ),
            ],
            source: crate::game::artifacts::fixture_card_provenance(),
            saga_final_chapter: Some(3),
        };
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![saga_def]).unwrap();
        let mut state = State::from_fixture(
            &catalog,
            crate::game::state::Fixture {
                game_id: "read-ahead-entry-test".into(),
                seed: 7,
                first_player: SeatId(0),
                config: crate::game::state::GameConfig::default(),
                players: vec![
                    crate::game::state::FixturePlayer {
                        label: "P0".into(),
                        life: 40,
                    },
                    crate::game::state::FixturePlayer {
                        label: "P1".into(),
                        life: 40,
                    },
                ],
                cards: vec![crate::game::state::FixtureCard {
                    definition: saga_id.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        state.scheduler.turn.number = 1;
        let saga_ref = state
            .card(state.objects_in(SeatId(0), Zone::Hand)[0])
            .unwrap()
            .reference();
        let proposal =
            ZoneProposal::for_object(&state, saga_ref, Zone::Battlefield, Some(SeatId(0))).unwrap();

        let crate::game::events::zone::ZoneProgress::Awaiting(held) =
            crate::game::events::zone::prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
        else {
            panic!("Read Ahead Saga entry must await chapter choice");
        };
        assert_eq!(
            held.choice().kind,
            ZoneChoiceKind::EntryReadAhead {
                chapters: vec![1, 2, 3],
            }
        );
        assert!(
            crate::game::events::zone::resume_zone_change(
                &state,
                &catalog,
                held.clone(),
                ZoneSelection::ChooseReadAheadChapter { chapter: 0 },
            )
            .is_err()
        );
        assert!(
            crate::game::events::zone::resume_zone_change(
                &state,
                &catalog,
                held.clone(),
                ZoneSelection::ChooseReadAheadChapter { chapter: 4 },
            )
            .is_err()
        );
        let crate::game::events::zone::ZoneProgress::Complete(draft) =
            crate::game::events::zone::resume_zone_change(
                &state,
                &catalog,
                held,
                ZoneSelection::ChooseReadAheadChapter { chapter: 2 },
            )
            .unwrap()
        else {
            panic!("valid Read Ahead chapter choice must complete entry draft");
        };
        let arrived = crate::game::events::zone::commit_zone_change(&mut state, &catalog, draft)
            .unwrap()
            .pop()
            .unwrap();
        let permanent = state.object(arrived.object).unwrap();
        assert_eq!(permanent.entered_on, state.turn_sequence());
        assert_eq!(permanent.counters.get("lore").copied(), Some(2));

        // CR 702.155a/b: only chapter 2 triggers on entry turn; skipped chapter 1 and unreached chapter 3 do not.
        let triggered: Vec<&str> = state
            .events
            .triggers
            .waiting()
            .filter(|trigger| trigger.source == Some(arrived.object))
            .map(|trigger| trigger.ability.as_str())
            .collect();
        assert_eq!(triggered, vec![ch2_id.as_str()]);

        // CR 702.155b: on entry turn, jumping 1 -> 3 triggers only 3; on next turn, 1 -> 3 triggers 2 and 3.
        let entry_turn = state.turn_sequence();
        assert!(!crate::game::scheduler::read_ahead_allows_chapter_trigger(
            true,
            Some(entry_turn),
            entry_turn,
            1,
            3,
            2,
        ));
        assert!(crate::game::scheduler::read_ahead_allows_chapter_trigger(
            true,
            Some(entry_turn),
            entry_turn,
            1,
            3,
            3,
        ));
        assert!(crate::game::scheduler::read_ahead_allows_chapter_trigger(
            true,
            Some(entry_turn),
            entry_turn + 1,
            1,
            3,
            2,
        ));
        assert!(crate::game::scheduler::read_ahead_allows_chapter_trigger(
            true,
            Some(entry_turn),
            entry_turn + 1,
            1,
            3,
            3,
        ));
    }

    #[test]
    fn external_entry_tapped_v2_and_subtype_count_match_cr_rules() {
        use crate::game::artifacts::entry::ExternalEntrySubjectQuery;
        use crate::game::artifacts::{
            ManaCost, fixture_ability, fixture_card_provenance, fixture_catalog_v6,
        };
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        let spell = |id: &str| {
            fixture_ability(format!("{id}:spell"), AbilityKind::Spell, Vec::new(), Vec::new())
        };
        let thalia_id = "00000000-0000-0000-0000-000000000201";
        let plains_id = "00000000-0000-0000-0000-000000000202";
        let dual_id = "00000000-0000-0000-0000-000000000203";
        let giada_id = "00000000-0000-0000-0000-000000000204";
        let angel_id = "00000000-0000-0000-0000-000000000205";

        let thalia_def = CardDefinition {
            id: thalia_id.into(),
            name: "Thalia, Heretic Cathar".into(),
            card_types: vec![CardType::Creature],
            legendary: true,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec!["human".into(), "soldier".into()],
            power: Some(3),
            toughness: Some(2),
            keywords: Vec::new(),
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![
                spell(thalia_id),
                fixture_ability(
                    format!("{thalia_id}:tap_opp"),
                    AbilityKind::Entry {
                        rule: EntryRule::ExternalEntryTapped {
                            source_relation: ExternalEntryRelation::Opponents,
                            types_any: Vec::new(),
                            subject_queries: vec![
                                ExternalEntrySubjectQuery {
                                    types_all: vec!["creature".into()],
                                    excluded_supertypes: Vec::new(),
                                },
                                ExternalEntrySubjectQuery {
                                    types_all: vec!["land".into()],
                                    excluded_supertypes: vec!["basic".into()],
                                },
                            ],
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
            source: fixture_card_provenance(),
            saga_final_chapter: None,
            layout: Default::default(),
            secondary_face: None,
        };
        let basic_land = CardDefinition {
            id: plains_id.into(),
            name: "Plains".into(),
            card_types: vec![CardType::Land],
            legendary: false,
            basic: true,
            subtypes: vec!["plains".into()],
            power: None,
            toughness: None,
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: None,
            abilities: vec![fixture_ability(
                format!("{plains_id}:mana"),
                AbilityKind::Activated {
                    activation: crate::game::artifacts::ActivationSpec {
                        access: crate::game::artifacts::ActivationAccess::BattlefieldController,
                        timing: crate::game::artifacts::ActivationTiming::Priority,
                        cost: crate::game::artifacts::ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
                            tap_source: true,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: crate::game::artifacts::ActivationResult::Mana(
                            crate::game::artifacts::ManaOutput::FixedBundle([1, 0, 0, 0, 0, 0]),
                        ),
                        spend_restriction: None,
                        requirements: crate::game::artifacts::ActivationRequirements::default(),
                    },
                },
                Vec::new(),
                Vec::new(),
            )],
            ..thalia_def.clone()
        };
        let nonbasic_land = CardDefinition {
            id: dual_id.into(),
            name: "Command Tower".into(),
            basic: false,
            subtypes: Vec::new(),
            abilities: vec![fixture_ability(
                format!("{dual_id}:mana"),
                AbilityKind::Activated {
                    activation: crate::game::artifacts::ActivationSpec {
                        access: crate::game::artifacts::ActivationAccess::BattlefieldController,
                        timing: crate::game::artifacts::ActivationTiming::Priority,
                        cost: crate::game::artifacts::ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
                            tap_source: true,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: crate::game::artifacts::ActivationResult::Mana(
                            crate::game::artifacts::ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]),
                        ),
                        spend_restriction: None,
                        requirements: crate::game::artifacts::ActivationRequirements::default(),
                    },
                },
                Vec::new(),
                Vec::new(),
            )],
            ..basic_land.clone()
        };
        let giada_def = CardDefinition {
            id: giada_id.into(),
            name: "Giada, Font of Hope".into(),
            subtypes: vec!["angel".into()],
            abilities: vec![
                spell(giada_id),
                fixture_ability(
                    format!("{giada_id}:entry_count"),
                    AbilityKind::Entry {
                        rule: EntryRule::ExternalEntryCounters {
                            amount_source:
                                ExternalEntryCounterAmount::ControlledSubtypeAlreadyPresent,
                            required_subtype: Some("angel".into()),
                            excluded_subtype: None,
                            add_mutant: false,
                            nontoken_only: false,
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
            ..thalia_def.clone()
        };
        let angel_def = CardDefinition {
            id: angel_id.into(),
            name: "Angel".into(),
            legendary: false,
            subtypes: vec!["angel".into()],
            abilities: vec![spell(angel_id)],
            ..thalia_def.clone()
        };
        let catalog = fixture_catalog_v6(vec![
            thalia_def,
            basic_land.clone(),
            nonbasic_land.clone(),
            giada_def,
            angel_def.clone(),
        ])
        .unwrap();
        let card = |def: &str, seat: SeatId, zone: Zone| FixtureCard {
            definition: def.into(),
            owner: seat,
            controller: seat,
            zone,
            tapped: false,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w7-016-entry-precommit".into(),
                seed: 9,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    card(thalia_id, SeatId(0), Zone::Battlefield),
                    card(giada_id, SeatId(0), Zone::Battlefield),
                    card(angel_id, SeatId(0), Zone::Battlefield),
                    card(angel_id, SeatId(0), Zone::Hand),
                    card(plains_id, SeatId(1), Zone::Hand),
                    card(dual_id, SeatId(1), Zone::Hand),
                    card(angel_id, SeatId(1), Zone::Hand),
                ],
            },
        )
        .unwrap();
        let p1_hand = state.objects_in(SeatId(1), Zone::Hand);
        let opp_basic = state.card(p1_hand[0]).unwrap().reference();
        let opp_nonbasic = state.card(p1_hand[1]).unwrap().reference();
        let opp_creature = state.card(p1_hand[2]).unwrap().reference();
        let mut p_basic = sample_plan(SeatId(1));
        apply_battlefield_external_entry_tapped(&state, &catalog, SeatId(1), opp_basic, &basic_land, &mut p_basic).unwrap();
        assert!(!p_basic.tapped);
        // The printed basic land has no tap replacement. Manifesting it gives
        // the external creature-entry replacement an anonymous creature.
        let masked = |reference| {
            let prior = ZoneDeparture::from_card(state.object(reference).unwrap(), None);
            let proposal = ZoneProposal::for_object(
                &state, reference, Zone::Battlefield, Some(prior.owner),
            ).unwrap();
            prepare_entry_plan_for_face(
                &state, &catalog, &proposal, &prior, false, false, false, false, false, true, false, None, None,
            ).unwrap().unwrap()
        };
        assert!(masked(opp_basic).tapped);
        let mut p_nonbasic = sample_plan(SeatId(1));
        apply_battlefield_external_entry_tapped(&state, &catalog, SeatId(1), opp_nonbasic, &nonbasic_land, &mut p_nonbasic).unwrap();
        assert!(p_nonbasic.tapped);
        let mut p_creature = sample_plan(SeatId(1));
        apply_battlefield_external_entry_tapped(&state, &catalog, SeatId(1), opp_creature, &angel_def, &mut p_creature).unwrap();
        assert!(p_creature.tapped);

        // Giada + 1 Angel already controlled -> entering Angel gets 2 +1/+1 counters (not 1).
        let entering_angel = state
            .card(state.objects_in(SeatId(0), Zone::Hand)[0])
            .unwrap()
            .reference();
        let mut p_angel = sample_plan(SeatId(0));
        apply_battlefield_external_entry_counters(&state, &catalog, SeatId(0), entering_angel, &angel_def, &mut p_angel).unwrap();
        assert_eq!(p_angel.counters.as_ref().map(|c| c.amount), Some(2));
        assert!(masked(entering_angel).counters.is_none());
    }
}
