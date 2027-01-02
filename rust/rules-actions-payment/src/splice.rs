//! CR 702.47 Splice offer, declaration, cost commitment, and continuation verification.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use std::collections::BTreeSet;

use crate::game::artifacts::cost::{
    CostSlotId, PaidCostReceipt, SpliceCostSpec, SplicePayment,
    SpliceTapCostSpec, SpliceZoneChangeOp, SpliceZoneChangeSpec,
};
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardDefinition, CardType, Catalog, ManaColor, ManaCost,
};
use crate::game::events::{self, DepartureCause, DepartureDemand, EventId, PaidDepartureKind, ZoneProposal};
use crate::game::layers::{CharacteristicRead, MatchContext};
use crate::game::scheduler::StackEntry;
use crate::game::state::{FaceState, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

use crate::game::actions::declaration;
use crate::game::actions::targets::TargetContext;
use crate::game::actions::{choice_values, reject};
use crate::host::ActionsPaymentHost;

/// Offered choice slots and aggregate mana upper bound for eligible splice cards.
#[derive(Debug, Default)]
pub struct SpliceOffer {
    pub slots: Vec<ChoiceSlot>,
    pub extra_mana: Vec<ManaCost>,
}

/// Validated, ordered CR 702.47 Splice selection ready for pricing and commitment.
#[derive(Debug, Default)]
pub struct DeclaredSplicePlan {
    pub payments: Vec<SplicePayment>,
    pub cost_specs: Vec<(ObjectRef, SpliceCostSpec)>,
    pub extra_mana: Vec<ManaCost>,
    pub extra_targets: Vec<Target>,
    pub missing_slots: Vec<ChoiceSlot>,
}

fn invalid_state(detail: &'static str) -> Error {
    Error::new(ErrorCode::InvalidState, detail)
}

fn find_splice_spec(def: &CardDefinition) -> Option<&SpliceCostSpec> {
    def.abilities.iter().find_map(|ability| match &ability.kind {
        // The cost slot represents one kind of nonmana payment. Never
        // silently waive the other component of a compound cost.
        AbilityKind::Splice { spec } if !(spec.tap.is_some() && spec.zone_change.is_some()) => Some(spec),
        _ => None,
    })
}

// SplicePayment binds only fixed targets. A modal or grouped spell needs
// its own retained declaration before its text can safely be appended.
pub fn splice_body(def: &CardDefinition) -> Option<&AbilityDefinition> {
    def.spell_ability().filter(|spell| {
        !spell.has_mode_shape() && spell.target_groups.is_empty()
    })
}

fn host_types_and_subtypes(
    frame: &CharacteristicRead<'_>,
    host_source: ObjectRef,
    host_def: &CardDefinition,
    face: FaceState,
) -> Result<(Vec<CardType>, Vec<String>), Error> {
    // CR 709.3 and 702.47 use the proposed spell, not the combined
    // characteristics of a split card while it is still in hand.
    if face == FaceState::Back {
        let selected = host_def.secondary_face.as_ref()
            .ok_or_else(|| invalid_state("Splice host lost its chosen face"))?;
        return Ok((selected.card_types.clone(), selected.subtypes.clone()));
    }
    if host_def.layout == crate::game::artifacts::CardLayout::Split {
        return Ok((host_def.card_types.clone(), host_def.subtypes.clone()));
    }
    if let Some(facts) = frame.current(host_source)? {
        Ok((facts.types, facts.subtypes))
    } else {
        Ok((host_def.card_types.clone(), host_def.subtypes.clone()))
    }
}

fn parse_card_type(name: &str) -> Option<CardType> {
    match name.to_ascii_lowercase().as_str() {
        "land" => Some(CardType::Land),
        "creature" => Some(CardType::Creature),
        "artifact" => Some(CardType::Artifact),
        "enchantment" => Some(CardType::Enchantment),
        "instant" => Some(CardType::Instant),
        "sorcery" => Some(CardType::Sorcery),
        "planeswalker" => Some(CardType::Planeswalker),
        "battle" => Some(CardType::Battle),
        "kindred" | "tribal" => Some(CardType::Kindred),
        _ => None,
    }
}

fn parse_mana_color(code: &str) -> Option<ManaColor> {
    match code.to_ascii_uppercase().as_str() {
        "W" | "WHITE" => Some(ManaColor::White),
        "U" | "BLUE" => Some(ManaColor::Blue),
        "B" | "BLACK" => Some(ManaColor::Black),
        "R" | "RED" => Some(ManaColor::Red),
        "G" | "GREEN" => Some(ManaColor::Green),
        "C" | "COLORLESS" => Some(ManaColor::Colorless),
        _ => None,
    }
}

fn splice_zone_change_zone(op: SpliceZoneChangeOp) -> Zone {
    match op {
        SpliceZoneChangeOp::ExileOneFromGraveyard => Zone::Graveyard,
        SpliceZoneChangeOp::ReturnOneToOwnerHand | SpliceZoneChangeOp::SacrificeOne => {
            Zone::Battlefield
        }
    }
}

fn splice_zone_change_dest_and_kind(op: SpliceZoneChangeOp) -> (Zone, PaidDepartureKind) {
    match op {
        SpliceZoneChangeOp::ExileOneFromGraveyard => (Zone::Exile, PaidDepartureKind::Exile),
        SpliceZoneChangeOp::ReturnOneToOwnerHand => {
            (Zone::Hand, PaidDepartureKind::ReturnToOwnerHand)
        }
        SpliceZoneChangeOp::SacrificeOne => (Zone::Graveyard, PaidDepartureKind::Sacrifice),
    }
}

fn is_tap_cost_candidate(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    host_source: ObjectRef,
    tap: &SpliceTapCostSpec,
    chosen: ObjectRef,
) -> Result<bool, Error> {
    if chosen.id == host_source.id {
        return Ok(false);
    }
    let Ok(card) = frame.state().object(chosen) else {
        return Ok(false);
    };
    if card.zone != Zone::Battlefield
        || card.controller != actor
        || card.phased_out
        || card.tapped
        || !card.known_to.contains(&actor)
    {
        return Ok(false);
    }
    let Some(facts) = frame.current(chosen)? else {
        return Ok(false);
    };
    let type_ok = tap.permanent_types.iter().all(|name| {
        parse_card_type(name).is_some_and(|card_type| facts.has_type(card_type))
    });
    let color_ok = tap.colors_all.iter().all(|code| {
        parse_mana_color(code).is_some_and(|color| facts.colors.contains(&color))
    });
    Ok(type_ok && color_ok)
}

fn is_zone_change_cost_candidate(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    host_source: ObjectRef,
    zc: &SpliceZoneChangeSpec,
    chosen: ObjectRef,
) -> Result<bool, Error> {
    if chosen.id == host_source.id {
        return Ok(false);
    }
    let Ok(card) = frame.state().object(chosen) else {
        return Ok(false);
    };
    let expected_zone = splice_zone_change_zone(zc.operation);
    if card.zone != expected_zone || !card.known_to.contains(&actor) {
        return Ok(false);
    }
    match zc.operation {
        SpliceZoneChangeOp::ExileOneFromGraveyard => {
            if card.owner != actor || card.physical.is_none() || card.face_down {
                return Ok(false);
            }
        }
        SpliceZoneChangeOp::ReturnOneToOwnerHand | SpliceZoneChangeOp::SacrificeOne => {
            if card.controller != actor || card.phased_out {
                return Ok(false);
            }
        }
    }
    let Some(facts) = frame.current(chosen)? else {
        return Ok(false);
    };
    Ok(frame.host().matches_with_state(
        frame.state(),
        frame.catalog(),
        card,
        &facts,
        &zc.predicate,
        MatchContext {
            controller: actor,
            source: Some(host_source),
        },
    ))
}

fn nonmana_cost_objects_for(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    host_source: ObjectRef,
    spec: &SpliceCostSpec,
) -> Result<Vec<ChoiceValue>, Error> {
    let mut options = Vec::new();
    if let Some(tap) = &spec.tap {
        for &id in frame.state().objects_in(actor, Zone::Battlefield) {
            let Some(card) = frame.state().card(id) else {
                continue;
            };
            let candidate = card.reference();
            if is_tap_cost_candidate(frame, actor, host_source, tap, candidate)? {
                options.push(ChoiceValue::CostObject { object: candidate });
            }
        }
    } else if let Some(zc) = &spec.zone_change {
        let zone = splice_zone_change_zone(zc.operation);
        for &id in frame.state().objects_in(actor, zone) {
            let Some(card) = frame.state().card(id) else {
                continue;
            };
            let candidate = card.reference();
            if is_zone_change_cost_candidate(frame, actor, host_source, zc, candidate)? {
                options.push(ChoiceValue::CostObject { object: candidate });
            }
        }
    }
    Ok(options)
}

fn nonmana_required_count(spec: &SpliceCostSpec) -> usize {
    if let Some(tap) = &spec.tap {
        usize::from(tap.count)
    } else if let Some(zc) = &spec.zone_change {
        usize::from(zc.count)
    } else {
        0
    }
}

/// Enumerate eligible CR 702.47 Splice cards in `actor`'s hand for `host_source`.
fn eligible_splice_cards<'a>(
    frame: &CharacteristicRead<'a>,
    actor: SeatId,
    host_source: ObjectRef,
    host_def: &CardDefinition,
    face: FaceState,
) -> Result<Vec<(ObjectRef, &'a CardDefinition, &'a SpliceCostSpec)>, Error> {
    if frame.catalog().schema_version() < 6 {
        return Ok(Vec::new());
    }
    let (host_types, host_subtypes) = host_types_and_subtypes(frame, host_source, host_def, face)?;
    let mut eligible = Vec::new();
    for &id in frame.state().objects_in(actor, Zone::Hand) {
        if id == host_source.id {
            continue;
        }
        let Some(card) = frame.state().card(id) else {
            continue;
        };
        if card.owner != actor || !card.known_to.contains(&actor) {
            continue;
        }
        let Some(def) = frame.catalog().card(&card.definition) else {
            continue;
        };
        let Some(spec) = find_splice_spec(def) else {
            continue;
        };
        if !spec.quality.matches_host_spell(&host_types, &host_subtypes) {
            continue;
        }
        // Only admit splice cards whose spell body exists and whose nonmana/target
        // requirements currently have enough legal candidates.
        let Some(spell_ab) = splice_body(def) else {
            continue;
        };
        let needed_cost = nonmana_required_count(spec);
        if needed_cost > 0 {
            let cost_opts = nonmana_cost_objects_for(frame, actor, host_source, spec)?;
            if cost_opts.len() < needed_cost {
                continue;
            }
        }
        let target_ctx = TargetContext::announcing(actor, host_source);
        let mut targets_ok = true;
        for req in &spell_ab.targets {
            if frame.host().legal_target_candidates(frame.state(), frame.catalog(), target_ctx, req)?
                .is_empty()
            {
                targets_ok = false;
                break;
            }
        }
        if !targets_ok {
            continue;
        }
        eligible.push((card.reference(), def, spec));
    }
    Ok(eligible)
}

/// Build CR 702.47 Splice offer slots for casting `host_source`.
pub fn offer_splice_slots(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    host_source: ObjectRef,
    host_def: &CardDefinition,
    face: FaceState,
) -> Result<SpliceOffer, Error> {
    let eligible = eligible_splice_cards(frame, actor, host_source, host_def, face)?;
    if eligible.is_empty() {
        return Ok(SpliceOffer::default());
    }
    let max_splice = u16::try_from(eligible.len()).map_err(|_| {
        Error::new(
            ErrorCode::UnsupportedCapability,
            "Too many simultaneous splice candidates in hand",
        )
    })?;
    let mut slots = Vec::new();
    let mut extra_mana = Vec::new();
    slots.push(ChoiceSlot {
        id: declaration::SPLICE_SLOT.into(),
        min: 0,
        max: max_splice,
        options: eligible
            .iter()
            .map(|(obj, _, _)| ChoiceValue::CostObject { object: *obj })
            .collect(),
    });
    let target_ctx = TargetContext::announcing(actor, host_source);
    for (obj, def, spec) in eligible {
        if let Some(mana) = spec.mana {
            extra_mana.push(mana);
        }
        let needed_cost = nonmana_required_count(spec);
        if needed_cost > 0 {
            let cost_opts = nonmana_cost_objects_for(frame, actor, host_source, spec)?;
            let max_cost = u16::try_from(needed_cost).map_err(|_| {
                Error::new(
                    ErrorCode::UnsupportedCapability,
                    "Splice nonmana cost count exceeds slot width",
                )
            })?;
            slots.push(ChoiceSlot {
                id: declaration::splice_cost_slot_name(obj),
                min: 0,
                max: max_cost,
                options: cost_opts,
            });
        }
        if let Some(spell_ab) = def.spell_ability() {
            for (idx, req) in spell_ab.targets.iter().enumerate() {
                let candidates =
                    frame.host().legal_target_candidates(frame.state(), frame.catalog(), target_ctx, req)?;
                slots.push(ChoiceSlot {
                    id: declaration::splice_target_slot_name(obj, idx),
                    min: 0,
                    max: 1,
                    options: candidates
                        .into_iter()
                        .map(|target| ChoiceValue::Target { target })
                        .collect(),
                });
            }
        }
    }
    Ok(SpliceOffer { slots, extra_mana })
}

/// Validate and parse selected CR 702.47 Splice sources, extra mana, nonmana cost
/// objects, and appended spell targets from `selection`.
pub fn declare_splice(
    frame: &CharacteristicRead<'_>,
    actor: SeatId,
    host_source: ObjectRef,
    host_def: &CardDefinition,
    face: FaceState,
    selection: &Selection,
    require_complete: bool,
) -> Result<DeclaredSplicePlan, Error> {
    let sources = declaration::read_splice_sources(selection)?;
    let selected_ids: BTreeSet<_> = sources.iter().map(|obj| obj.id).collect();
    for input in &selection.choices {
        if declaration::is_splice_cost_slot(&input.slot) {
            let allowed = sources
                .iter()
                .any(|obj| declaration::splice_cost_slot_name(*obj) == input.slot);
            if !allowed {
                return Err(reject(
                    "Splice cost selection names a card that is not being spliced",
                ));
            }
        } else if declaration::is_splice_target_slot(&input.slot) {
            let allowed = sources.iter().any(|obj| {
                frame
                    .state()
                    .card(obj.id)
                    .and_then(|card| frame.catalog().card(&card.definition))
                    .and_then(|def| def.spell_ability())
                    .is_some_and(|ab| {
                        (0..ab.targets.len())
                            .any(|idx| declaration::splice_target_slot_name(*obj, idx) == input.slot)
                    })
            });
            if !allowed {
                return Err(reject(
                    "Splice target selection names an unauthored or unselected splice card",
                ));
            }
        }
    }
    if sources.is_empty() {
        return Ok(DeclaredSplicePlan::default());
    }
    if frame.catalog().schema_version() < 6 {
        return Err(reject("Splice requires schema version 6"));
    }
    let (host_types, host_subtypes) = host_types_and_subtypes(frame, host_source, host_def, face)?;
    let target_ctx = TargetContext::announcing(actor, host_source);
    let mut used_cost_ids = BTreeSet::new();
    let mut plan = DeclaredSplicePlan::default();
    for source in sources {
        if source.id == host_source.id {
            return Err(reject("A spell cannot be spliced onto itself"));
        }
        let card = frame
            .state()
            .object(source)
            .map_err(|_| reject("Selected splice card is no longer in hand"))?;
        if card.zone != Zone::Hand || card.owner != actor || !card.known_to.contains(&actor) {
            return Err(reject(
                "Splice requires revealing an eligible card from your hand",
            ));
        }
        let def = frame
            .catalog()
            .card(&card.definition)
            .ok_or_else(|| reject("Selected splice card has no catalog definition"))?;
        let spec = find_splice_spec(def)
            .ok_or_else(|| reject("Selected hand card does not have a Splice ability"))?;
        if !spec.quality.matches_host_spell(&host_types, &host_subtypes) {
            return Err(reject(
                "Host spell does not match the selected card's Splice quality",
            ));
        }
        let spell_ab = splice_body(def)
            .ok_or_else(|| reject("Selected splice card lacks an authored spell body"))?;
        if let Some(mana) = spec.mana {
            plan.extra_mana.push(mana);
        }
        // Validate nonmana splice cost objects (tap / zone_change).
        let needed_cost = nonmana_required_count(spec);
        let cost_slot_id = declaration::splice_cost_slot_name(source);
        let chosen_values = choice_values(selection, &cost_slot_id);
        let mut cost_objects = Vec::with_capacity(chosen_values.len());
        if needed_cost == 0 {
            if !chosen_values.is_empty() {
                return Err(reject(
                    "Selected splice card does not accept nonmana splice cost objects",
                ));
            }
        } else if chosen_values.is_empty() && !require_complete {
            let options = nonmana_cost_objects_for(frame, actor, host_source, spec)?;
            let count = u16::try_from(needed_cost).map_err(|_| {
                Error::new(
                    ErrorCode::UnsupportedCapability,
                    "Splice nonmana cost count exceeds slot width",
                )
            })?;
            plan.missing_slots.push(ChoiceSlot {
                id: cost_slot_id,
                min: count,
                max: count,
                options,
            });
        } else {
            if chosen_values.len() != needed_cost {
                return Err(reject(
                    "Selected splice card requires its exact nonmana splice cost count",
                ));
            }
            for value in chosen_values {
                let ChoiceValue::CostObject { object } = value else {
                    return Err(reject(
                        "Splice nonmana cost choice must be a cost object",
                    ));
                };
                if !used_cost_ids.insert(object.id) {
                    return Err(reject(
                        "Splice nonmana cost payments must use distinct objects",
                    ));
                }
                if selected_ids.contains(&object.id) && spec.zone_change.is_some() {
                    let op = spec.zone_change.as_ref().expect("checked").operation;
                    if op == SpliceZoneChangeOp::ExileOneFromGraveyard {
                        return Err(reject("Cannot pay graveyard splice cost with a hand card"));
                    }
                }
                let ok = if let Some(tap) = &spec.tap {
                    is_tap_cost_candidate(frame, actor, host_source, tap, *object)?
                } else if let Some(zc) = &spec.zone_change {
                    is_zone_change_cost_candidate(frame, actor, host_source, zc, *object)?
                } else {
                    false
                };
                if !ok {
                    return Err(reject(
                        "Selected object is not legal for the splice card's nonmana cost",
                    ));
                }
                cost_objects.push(*object);
            }
        }
        // Validate extra targets contributed by this spliced card (CR 702.47c).
        for (idx, req) in spell_ab.targets.iter().enumerate() {
            let slot_id = declaration::splice_target_slot_name(source, idx);
            let values = choice_values(selection, &slot_id);
            match values {
                [] if !require_complete => {
                    let candidates =
                        frame.host().legal_target_candidates(frame.state(), frame.catalog(), target_ctx, req)?;
                    plan.missing_slots.push(ChoiceSlot {
                        id: slot_id,
                        min: 1,
                        max: 1,
                        options: candidates
                            .into_iter()
                            .map(|target| ChoiceValue::Target { target })
                            .collect(),
                    });
                }
                [ChoiceValue::Target { target }] => {
                    if !frame.host().target_is_legal(frame.state(), frame.catalog(), target_ctx, req, target)? {
                        return Err(reject("Selected splice target is not legal"));
                    }
                    plan.extra_targets.push(target.clone());
                }
                _ => {
                    return Err(reject(
                        "Selected splice card requires an exact legal target for each target slot",
                    ));
                }
            }
        }
        plan.payments.push(SplicePayment {
            source,
            card: def.id.clone(),
            cost_objects,
        });
        plan.cost_specs.push((source, spec.clone()));
    }
    Ok(plan)
}

/// Commit nonmana CR 702.47 Splice costs (tap / exile / return / sacrifice).
///
/// CR 702.47d: spliced cards themselves are revealed and remain in their owner's
/// hand — this function never moves any `payment.source`.
pub fn commit_splice_costs(
    host: &dyn ActionsPaymentHost,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    host_source: ObjectRef,
    host_ability_id: &str,
    plan: &DeclaredSplicePlan,
) -> Result<(), Error> {
    if plan.payments.is_empty() {
        return Ok(());
    }
    if catalog.schema_version() < 6 {
        return Err(reject("Splice requires schema version 6"));
    }
    if plan.payments.len() != plan.cost_specs.len() {
        return Err(invalid_state("Splice payment count diverged from validated specs"));
    }
    // Pre-validate every nonmana cost object before mutating state so rejection is atomic.
    {
        let frame = CharacteristicRead::new(host, state, catalog);
        for (payment, (expected_src, spec)) in plan.payments.iter().zip(&plan.cost_specs) {
            if payment.source != *expected_src {
                return Err(invalid_state("Splice payment order diverged from validated specs"));
            }
            if payment.cost_objects.len() != nonmana_required_count(spec) {
                return Err(reject("Splice nonmana cost count changed before payment"));
            }
            for &obj in &payment.cost_objects {
                let ok = if let Some(tap) = &spec.tap {
                    is_tap_cost_candidate(&frame, actor, host_source, tap, obj)?
                } else if let Some(zc) = &spec.zone_change {
                    is_zone_change_cost_candidate(&frame, actor, host_source, zc, obj)?
                } else {
                    false
                };
                if !ok {
                    return Err(reject("Splice nonmana cost object changed before payment"));
                }
            }
        }
    }
    // CR 702.47b reveals all selected cards together. Retain their exact
    // incarnations without making the rest of the player's hand public.
    host.publish_hand_disclosure(
        state,
        None,
        events::EventKind::HandRevealed {
            owner: actor,
            contents: plan.payments.iter().map(|payment| events::ExileFace {
                object: payment.source,
                definition: payment.card.clone(),
            }).collect(),
        },
    )?;
    let mut occ: u16 = 0;
    for (payment, (_, spec)) in plan.payments.iter().zip(&plan.cost_specs) {
        if spec.tap.is_some() {
            for &obj in &payment.cost_objects {
                host.pay_selected_tap(
                    state,
                    catalog,
                    obj,
                    actor,
                    host_ability_id,
                    CostSlotId::SPLICE_COST,
                    occ,
                )?;
                occ = occ.checked_add(1).ok_or_else(|| {
                    invalid_state("Splice tap payment occurrence overflow")
                })?;
            }
        } else if let Some(zc) = &spec.zone_change {
            let (dest, op_kind) = splice_zone_change_dest_and_kind(zc.operation);
            for &obj in &payment.cost_objects {
                let movement =
                    ZoneProposal::for_object(state, obj, dest, None).map_err(Error::from)?;
                let cause = DepartureCause::SelectedPaidCost {
                    payer: actor,
                    ability: host_ability_id.to_owned(),
                    cost_slot: CostSlotId::SPLICE_COST,
                    occurrence: occ,
                    operation: op_kind,
                };
                let arrivals =
                    host.move_zones_for_cost(state, catalog, vec![(movement, cause, DepartureDemand::default())])?;
                if arrivals.len() != 1 || arrivals[0].previous != obj {
                    return Err(reject(
                        "Splice zone-change cost did not retain the exact paid object",
                    ));
                }
                occ = occ.checked_add(1).ok_or_else(|| {
                    invalid_state("Splice zone-change payment occurrence overflow")
                })?;
            }
        }
    }
    Ok(())
}

/// Verify retained CR 702.47 Splice payment receipts against pre-announcement events.
pub fn validate_paid_splice(
    host: &dyn ActionsPaymentHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    ability: &AbilityDefinition,
    paid: &PaidCostReceipt,
    action_event: EventId,
) -> Result<(), Error> {
    let splice_paid = &paid.declaration.splice_paid;
    if splice_paid.is_empty() {
        return Ok(());
    }
    if catalog.schema_version() < 6 {
        return Err(invalid_state("Splice payment requires schema version 6"));
    }
    use crate::game::artifacts::cast_permissions::CastMethod;
    let host_matches = match paid.declaration.cast_method {
        CastMethod::Overload => matches!(ability.kind, AbilityKind::OverloadedSpell { .. }),
        CastMethod::Cleave => matches!(ability.kind, AbilityKind::CleavedSpell { .. }),
        CastMethod::Awaken => matches!(ability.kind, AbilityKind::AwakenedSpell { .. }),
        _ => matches!(ability.kind, AbilityKind::Spell),
    };
    if entry.object.kind != crate::game::scheduler::StackKind::Spell || !host_matches {
        return Err(invalid_state("Only a spell can retain splice payments"));
    }
    // The card may have changed zones since announcement. Check the reveal
    // from this cast, never its current hand membership or an older cast.
    let reveal = events::journal(state).iter().rev()
        .filter(|ev| ev.id < action_event)
        .take_while(|ev| !matches!(ev.kind, events::EventKind::SpellCast { .. }))
        .find(|ev| matches!(&ev.kind, events::EventKind::HandRevealed { owner, contents }
            if *owner == paid.payer && contents.len() == splice_paid.len()
                && contents.iter().zip(splice_paid).all(|(face, payment)|
                    face.object == payment.source && face.definition == payment.card)))
        .ok_or_else(|| invalid_state("Splice payment lacks its ordered hand reveal"))?;
    let mut seen_ids = BTreeSet::new();
    let mut occ: u16 = 0;
    for payment in splice_paid {
        if payment.source.id == paid.announced_source.id {
            return Err(invalid_state("Spell cannot be spliced onto itself"));
        }
        if !seen_ids.insert(payment.source.id) {
            return Err(invalid_state("Duplicate spliced card in paid receipt"));
        }
        let def = catalog
            .card(&payment.card)
            .ok_or_else(|| invalid_state("Spliced card missing from catalog"))?;
        let spec = find_splice_spec(def)
            .ok_or_else(|| invalid_state("Spliced card lacks AbilityKind::Splice"))?;
        let _ = splice_body(def)
            .ok_or_else(|| invalid_state("Spliced card lacks a spell ability"))?;
        if payment.cost_objects.len() != nonmana_required_count(spec) {
            return Err(invalid_state(
                "Spliced card cost_objects count mismatches SpliceCostSpec",
            ));
        }
        if spec.tap.is_some() {
            for &obj in &payment.cost_objects {
                let matched = events::journal(state).iter().any(|ev| {
                    reveal.id < ev.id && ev.id < action_event
                        && host.validate_selected_tap_payment(
                            state,
                            ev.id,
                            obj,
                            paid.payer,
                            &paid.ability,
                            CostSlotId::SPLICE_COST,
                            occ,
                        )
                        .is_ok()
                });
                if !matched {
                    return Err(invalid_state(
                        "Splice tap payment lacks a matching pre-announcement tap event",
                    ));
                }
                occ = occ
                    .checked_add(1)
                    .ok_or_else(|| invalid_state("Splice tap occurrence overflow"))?;
            }
        } else if let Some(zc) = &spec.zone_change {
            let expected_zone = splice_zone_change_zone(zc.operation);
            let (_, expected_op) = splice_zone_change_dest_and_kind(zc.operation);
            for &obj in &payment.cost_objects {
                let matched = events::journal(state).iter().any(|ev| {
                    reveal.id < ev.id && ev.id < action_event
                        && host.paid_selected_departure(
                            state,
                            obj,
                            ev.id,
                            paid.payer,
                            &paid.ability,
                            CostSlotId::SPLICE_COST,
                            occ,
                            expected_op,
                        )
                        .is_ok_and(|receipt| receipt.before.origin == expected_zone)
                });
                if !matched {
                    return Err(invalid_state(
                        "Splice zone-change payment lacks a matching pre-announcement event",
                    ));
                }
                occ = occ
                    .checked_add(1)
                    .ok_or_else(|| invalid_state("Splice zone-change occurrence overflow"))?;
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native"]
    fn splice_onto_arcane_keeps_card_in_hand_pays_mana_appends_targets_and_resolves_both() {}
    #[test]
    #[ignore = "requires full np-rules-native"]
    fn splice_tap_cost_pays_tapped_creature_and_rejects_wrong_color() {}
    #[test]
    #[ignore = "requires full np-rules-native"]
    fn blue_creature_return_splice_pays_the_owners_hand_and_replays_the_cast() {}
    #[test]
    #[ignore = "requires full np-rules-native"]
    fn splice_validation_allows_instant_or_sorcery_and_rejects_creature() {}
}

// UNIQUE-DEFERRED-TO-RUNTIME: 4 splice tests require apply_priority_offer, priority_offers, effects execution, and np-rules-runtime Game fixtures.
#[cfg(any())]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use crate::game::actions::*;
    use crate::game::actions::{PriorityContext, apply_priority_offer, priority_offers};
    use crate::game::wire::Action;
    use crate::game::artifacts::cost::{SpliceQuality, SpliceTapCostSpec};
    use crate::game::artifacts::instruction::Operation;
    use crate::game::artifacts::{
        AbilityDefinition, CardProvenance, TargetRequirement, fixture_catalog_v6,
    };
    use crate::game::effects;
    use crate::game::scheduler::StackEntry;
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, StackId};
    use crate::game::wire::ChoiceInput;

    fn card_prov() -> CardProvenance {
        let pin = "3".repeat(64);
        CardProvenance {
            oracle_source_hash: pin.clone(),
            rulings_source_hash: pin.clone(),
            card_program_fingerprint: pin,
            commander_legal: true,
        }
    }

    fn simple_ability(
        id: &str,
        kind: AbilityKind,
        targets: Vec<TargetRequirement>,
        instructions: Vec<Operation>,
    ) -> AbilityDefinition {
        AbilityDefinition {
            id: id.into(),
            kind,
            targets,
            instructions,
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }
    }

    fn instant_def(
        id: &str,
        name: &str,
        subtypes: Vec<String>,
        colors: Vec<ManaColor>,
        mana_cost: ManaCost,
        targets: Vec<TargetRequirement>,
        instructions: Vec<Operation>,
        splice: Option<SpliceCostSpec>,
    ) -> CardDefinition {
        let mut abilities = vec![simple_ability(
            &format!("{id}:spell"),
            AbilityKind::Spell,
            targets,
            instructions,
        )];
        if let Some(spec) = splice {
            abilities.push(simple_ability(
                &format!("{id}:splice"),
                AbilityKind::Splice { spec },
                Vec::new(),
                Vec::new(),
            ));
        }
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Instant],
            legendary: false,
            basic: false,
            token: false,
            snow: false,
            world: false,
            subtypes,
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: colors.clone(),
            color_identity: colors,
            mana_cost: Some(mana_cost),
            aura_enchant: None,
            abilities,
            source: card_prov(),
            saga_final_chapter: None,
        }
    }

    fn main_phase_ctx() -> PriorityContext {
        PriorityContext {
            is_active_player: true,
            in_main_phase: true,
            stack_is_empty: true,
        }
    }

    #[test]
    fn splice_onto_arcane_keeps_card_in_hand_pays_mana_appends_targets_and_resolves_both() {
        let host_id = "00000000-0000-0000-0000-000000000701";
        let splice_id = "00000000-0000-0000-0000-000000000702";
        let non_arcane_id = "00000000-0000-0000-0000-000000000703";

        let catalog = fixture_catalog_v6(vec![
            instant_def(
                host_id,
                "Arcane Host",
                vec!["arcane".into()],
                vec![ManaColor::Red],
                ManaCost {
                    generic: 0,
                    colored: [0, 0, 0, 1, 0, 0],
                },
                vec![TargetRequirement::Player],
                vec![Operation::Damage {
                    amount: 1,
                    target: 0,
                }],
                None,
            ),
            instant_def(
                splice_id,
                "Glacial Splice",
                vec!["arcane".into()],
                vec![ManaColor::Red],
                ManaCost {
                    generic: 1,
                    colored: [0, 0, 0, 1, 0, 0],
                },
                vec![TargetRequirement::Player],
                vec![Operation::Damage {
                    amount: 2,
                    target: 0,
                }],
                Some(SpliceCostSpec {
                    quality: SpliceQuality::Arcane,
                    mana: Some(ManaCost {
                        generic: 1,
                        colored: [0, 0, 0, 1, 0, 0],
                    }),
                    zone_change: None,
                    tap: None,
                }),
            ),
            instant_def(
                non_arcane_id,
                "Plain Instant",
                Vec::new(),
                vec![ManaColor::Red],
                ManaCost {
                    generic: 0,
                    colored: [0, 0, 0, 1, 0, 0],
                },
                Vec::new(),
                vec![Operation::Draw { amount: 1 }],
                None,
            ),
        ])
        .expect("v6 splice catalog");

        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "splice-arcane-test".into(),
                seed: 7,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life: 20,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 20,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: host_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: splice_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: non_arcane_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .expect("fixture state");
        // Seed {2}{R}{R}: {R} host + {1}{R} splice = {1}{R}{R}, leaving {1} unspent.
        state
            .add_mana(SeatId(0), [0, 0, 0, 2, 0, 2])
            .expect("seed mana pool");

        let hand: Vec<_> = state
            .objects_in(SeatId(0), Zone::Hand)
            .iter()
            .map(|&id| state.card(id).unwrap().reference())
            .collect();
        let host_ref = hand[0];
        let splice_ref = hand[1];
        let plain_ref = hand[2];

        let offers =
            priority_offers(&state, &catalog, &SeatId(0), main_phase_ctx()).expect("offers");

        // Only the selected half has Arcane. Use the existing hand fixture
        // so an accidental read of the hand object's facts would pick Arcane
        // for both choices.
        {
            let mut split = catalog.card(host_id).unwrap().clone();
            split.layout = crate::game::artifacts::CardLayout::Split;
            split.subtypes.clear();
            split.secondary_face = Some(crate::game::artifacts::CardFaceDefinition {
                face_id: "back".into(), name: "Other half".into(),
                card_types: vec![CardType::Instant], subtypes: vec!["Arcane".into()],
                legendary: false, basic: false, snow: false, world: false,
                power: None, toughness: None, loyalty: None, defense: None,
                keywords: vec![], colors: split.colors.clone(), mana_cost: split.mana_cost,
                aura_enchant: None, saga_final_chapter: None, abilities: split.abilities.clone(),
            });
            let frame = CharacteristicRead::new(&state, &catalog);
            let prefix = Selection { choices: vec![ChoiceInput {
                slot: declaration::SPLICE_SLOT.into(),
                values: vec![ChoiceValue::CostObject { object: splice_ref }],
            }] };
            for (face, eligible) in [(FaceState::Front, false), (FaceState::Back, true)] {
                let offered = offer_splice_slots(&frame, SeatId(0), host_ref, &split, face).unwrap();
                assert_eq!(!offered.slots.is_empty(), eligible);
                assert_eq!(declare_splice(&frame, SeatId(0), host_ref, &split, face, &prefix, false).is_ok(), eligible);
            }
        }

        // Wrong subtype: plain non-Arcane instant MUST NOT receive a splice slot.
        let plain_offer = offers
            .iter()
            .find(|o| matches!(&o.action, Action::Cast { source, .. } if *source == plain_ref))
            .expect("plain instant cast offer");
        assert!(
            !plain_offer
                .choices
                .iter()
                .any(|slot| slot.id == declaration::SPLICE_SLOT)
        );
        let bad_selection = Selection {
            choices: vec![
                ChoiceInput {
                    slot: declaration::SPLICE_SLOT.into(),
                    values: vec![ChoiceValue::CostObject { object: splice_ref }],
                },
                ChoiceInput {
                    slot: declaration::splice_target_slot_name(splice_ref, 0),
                    values: vec![ChoiceValue::Target {
                        target: Target::Player { seat: SeatId(1) },
                    }],
                },
            ],
        };
        assert!(
            apply_priority_offer(
                &mut state,
                &catalog,
                &SeatId(0),
                main_phase_ctx(),
                plain_offer,
                &bad_selection,
            )
            .is_err()
        );
        // Spliced card remains untouched in hand after rejected cast.
        assert!(state.objects_in(SeatId(0), Zone::Hand).contains(&splice_ref.id));

        // Legal splice onto Arcane host targeting P0 (host 1 dmg) and P1 (splice 2 dmg).
        let arcane_offer = offers
            .iter()
            .find(|o| matches!(&o.action, Action::Cast { source, .. } if *source == host_ref))
            .expect("arcane cast offer");
        assert!(
            arcane_offer
                .choices
                .iter()
                .any(|slot| slot.id == declaration::SPLICE_SLOT)
        );
        let selection = Selection {
            choices: vec![
                ChoiceInput {
                    slot: "target_0".into(),
                    values: vec![ChoiceValue::Target {
                        target: Target::Player { seat: SeatId(0) },
                    }],
                },
                ChoiceInput {
                    slot: declaration::SPLICE_SLOT.into(),
                    values: vec![ChoiceValue::CostObject { object: splice_ref }],
                },
                ChoiceInput {
                    slot: declaration::splice_target_slot_name(splice_ref, 0),
                    values: vec![ChoiceValue::Target {
                        target: Target::Player { seat: SeatId(1) },
                    }],
                },
            ],
        };
        let outcome = apply_priority_offer(
            &mut state,
            &catalog,
            &SeatId(0),
            main_phase_ctx(),
            arcane_offer,
            &selection,
        )
        .expect("cast arcane with splice");

        // CR 702.47d: spliced card MUST stay in hand while host leaves hand.
        assert!(state.objects_in(SeatId(0), Zone::Hand).contains(&splice_ref.id));
        assert!(!state.objects_in(SeatId(0), Zone::Hand).contains(&host_ref.id));
        // Total mana paid: {1}{R}{R} from {2}{R}{R} leaves 1 colorless.
        assert_eq!(state.player(SeatId(0)).unwrap().mana, [0, 0, 0, 0, 0, 1]);

        let paid = outcome.paid_cost.expect("paid cost receipt");
        assert_eq!(paid.splice_paid().len(), 1);
        assert_eq!(paid.splice_paid()[0].source, splice_ref);
        assert_eq!(paid.splice_paid()[0].card, splice_id);

        // Resolve both host (1 dmg to P0) and spliced (2 dmg to P1) instructions.
        let mut entry = StackEntry {
            id: StackId(1),
            trigger_context: Default::default(),
            trigger_source_damage: None,
            trigger_occurrence: None,
            public_announcement: None,
            paid_cost: Some(paid),
            action_announcement: None,
            note: None,
            previous_effect_result: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            ward_payment: None,
            counter_target_snapshot: None,
            is_copy: false,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            object: outcome.stack.or_else(|| {
                let placed = outcome.provisional_cast.as_ref()?;
                crate::game::scheduler::stack(&state).iter()
                    .find(|item| item.id == placed.id())
                    .map(|item| item.object.clone())
            }).expect("cast produces the actual host stack object"),
            instruction: 0,
            targets_checked: true,
        };
        let reveals: Vec<_> = events::journal(&state).iter().filter_map(|ev| match &ev.kind {
            events::EventKind::HandRevealed { owner, contents } => Some((*owner, contents)),
            _ => None,
        }).collect();
        assert_eq!(reveals.len(), 1);
        assert_eq!(reveals[0].0, SeatId(0));
        assert_eq!(reveals[0].1.len(), 1);
        assert_eq!(reveals[0].1[0].object, splice_ref);
        assert_eq!(reveals[0].1[0].definition, splice_id);
        let host = catalog.card(host_id).unwrap().spell_ability().unwrap();
        let paid = entry.paid_cost.as_ref().unwrap();
        let action = EventId(events::journal(&state).last().unwrap().id.0 + 1);
        validate_paid_splice(&state, &catalog, &entry, host, paid, action).unwrap();
        // One host instruction and one spliced instruction, each with its
        // own target. Restoring must account for both and no extra slots.
        let validate = |saved: &StackEntry| {
            crate::game::actions::validate_stack_declaration(&catalog, saved, host)
        };
        assert_eq!(validate(&entry).unwrap(), 2);
        let mut malformed = entry.clone();
        malformed.object.targets.pop();
        assert!(validate(&malformed).is_err());
        malformed = entry.clone();
        malformed.object.targets.push(Target::Player { seat: SeatId(0) });
        assert!(validate(&malformed).is_err());
        let mut modal = catalog.card(splice_id).unwrap().clone();
        modal.abilities[0].mode_count = Some(1);
        assert!(splice_body(&modal).is_none());
        use crate::game::artifacts::cast_permissions::CastMethod;
        let mana = ManaCost { generic: 1, colored: [0; 6] };
        for (method, kind) in [
            (CastMethod::Overload, AbilityKind::OverloadedSpell { mana }),
            (CastMethod::Cleave, AbilityKind::CleavedSpell { mana }),
        ] {
            let mut alternate = host.clone();
            alternate.kind = kind;
            let mut receipt = paid.clone();
            receipt.declaration.cast_method = method;
            validate_paid_splice(&state, &catalog, &entry, &alternate, &receipt, action).unwrap();
            assert!(validate_paid_splice(&state, &catalog, &entry, host, &receipt, action).is_err());
        }
        let mut forged = paid.clone();
        forged.declaration.splice_paid[0].source.incarnation += 1;
        assert!(validate_paid_splice(&state, &catalog, &entry, host, &forged, action).is_err());
        assert!(effects::validate_resolution_targets(&state, &catalog, &entry).unwrap());
        let _ = effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
        entry.instruction = 1;
        let _ = effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
        assert_eq!(state.player(SeatId(0)).unwrap().life, 19);
        assert_eq!(state.player(SeatId(1)).unwrap().life, 18);
    }

    #[test]
    fn splice_tap_cost_pays_tapped_creature_and_rejects_wrong_color() {
        let host_id = "00000000-0000-0000-0000-000000000711";
        let tap_splice_id = "00000000-0000-0000-0000-000000000712";
        let white_cre_id = "00000000-0000-0000-0000-000000000713";
        let red_cre_id = "00000000-0000-0000-0000-000000000714";

        let creature_def = |id: &str, name: &str, color: ManaColor| CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            snow: false,
            world: false,
            subtypes: Vec::new(),
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            colors: vec![color],
            color_identity: vec![color],
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![simple_ability(
                &format!("{id}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
            source: card_prov(),
            saga_final_chapter: None,
        };

        let catalog = fixture_catalog_v6(vec![
            instant_def(
                host_id,
                "Arcane Host",
                vec!["arcane".into()],
                vec![ManaColor::White],
                ManaCost {
                    generic: 0,
                    colored: [1, 0, 0, 0, 0, 0],
                },
                Vec::new(),
                vec![Operation::Draw { amount: 1 }],
                None,
            ),
            instant_def(
                tap_splice_id,
                "Tap Splice",
                vec!["arcane".into()],
                vec![ManaColor::White],
                ManaCost {
                    generic: 1,
                    colored: [1, 0, 0, 0, 0, 0],
                },
                Vec::new(),
                vec![Operation::Draw { amount: 1 }],
                Some(SpliceCostSpec {
                    quality: SpliceQuality::Arcane,
                    mana: None,
                    zone_change: None,
                    tap: Some(SpliceTapCostSpec {
                        colors_all: vec!["W".into()],
                        count: 1,
                        permanent_types: vec!["creature".into()],
                    }),
                }),
            ),
            creature_def(white_cre_id, "White Soldier", ManaColor::White),
            creature_def(red_cre_id, "Red Goblin", ManaColor::Red),
        ])
        .expect("v6 tap splice catalog");

        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "splice-tap-test".into(),
                seed: 9,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life: 20,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 20,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: host_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: tap_splice_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: white_cre_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: red_cre_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .expect("fixture state");
        state
            .add_mana(SeatId(0), [1, 0, 0, 0, 0, 0])
            .expect("seed W mana");

        let hand: Vec<_> = state
            .objects_in(SeatId(0), Zone::Hand)
            .iter()
            .map(|&id| state.card(id).unwrap().reference())
            .collect();
        let bf: Vec<_> = state
            .objects_in(SeatId(0), Zone::Battlefield)
            .iter()
            .map(|&id| state.card(id).unwrap().reference())
            .collect();
        let host_ref = hand[0];
        let splice_ref = hand[1];
        let white_cre = bf[0];
        let red_cre = bf[1];

        let offers =
            priority_offers(&state, &catalog, &SeatId(0), main_phase_ctx()).expect("offers");
        let arcane_offer = offers
            .iter()
            .find(|o| matches!(&o.action, Action::Cast { source, .. } if *source == host_ref))
            .expect("arcane offer");

        // Wrong color creature rejected atomically.
        let bad_sel = Selection {
            choices: vec![
                ChoiceInput {
                    slot: declaration::SPLICE_SLOT.into(),
                    values: vec![ChoiceValue::CostObject { object: splice_ref }],
                },
                ChoiceInput {
                    slot: declaration::splice_cost_slot_name(splice_ref),
                    values: vec![ChoiceValue::CostObject { object: red_cre }],
                },
            ],
        };
        assert!(
            apply_priority_offer(
                &mut state,
                &catalog,
                &SeatId(0),
                main_phase_ctx(),
                arcane_offer,
                &bad_sel,
            )
            .is_err()
        );
        assert!(!state.object(red_cre).unwrap().tapped);

        // Legal white creature tap succeeds and keeps spliced card in hand.
        let good_sel = Selection {
            choices: vec![
                ChoiceInput {
                    slot: declaration::SPLICE_SLOT.into(),
                    values: vec![ChoiceValue::CostObject { object: splice_ref }],
                },
                ChoiceInput {
                    slot: declaration::splice_cost_slot_name(splice_ref),
                    values: vec![ChoiceValue::CostObject { object: white_cre }],
                },
            ],
        };
        let outcome = apply_priority_offer(
            &mut state,
            &catalog,
            &SeatId(0),
            main_phase_ctx(),
            arcane_offer,
            &good_sel,
        )
        .expect("cast with tap splice");
        assert!(state.object(white_cre).unwrap().tapped);
        assert!(state.objects_in(SeatId(0), Zone::Hand).contains(&splice_ref.id));
        assert_eq!(
            outcome.paid_cost.unwrap().splice_paid()[0].cost_objects,
            vec![white_cre]
        );
    }

    #[test]
    fn blue_creature_return_splice_pays_the_owners_hand_and_replays_the_cast() {
        use crate::game::wire::{Action, ChoiceInput, ChoiceValue, Selection};
        use crate::game::{Command, Game, Viewer};
        use std::sync::Arc;

        let host_id = "00000000-0000-0000-0000-000000000741";
        let splice_id = "00000000-0000-0000-0000-000000000742";
        let blue_id = "00000000-0000-0000-0000-000000000743";
        let red_id = "00000000-0000-0000-0000-000000000744";
        let a = SeatId(0);
        let b = SeatId(1);
        let spec = SpliceCostSpec {
            quality: SpliceQuality::Arcane, mana: None, tap: None,
            zone_change: Some(SpliceZoneChangeSpec {
                choice_field:"return_cards".into(), count:1,
                operation:SpliceZoneChangeOp::ReturnOneToOwnerHand,
                predicate: crate::game::artifacts::ObjectPredicate {
                    zones:vec![Zone::Battlefield], types_all:vec![CardType::Creature],
                    colors_all:vec![ManaColor::Blue], controller:crate::game::artifacts::ControllerRelation::ContextController,
                    ..Default::default()
                },
            }),
        };
        let zero = ManaCost { generic:0,colored:[0;6] };
        let host = instant_def(host_id,"Arcane Host",vec!["arcane".into()],vec![],zero,
            vec![],vec![Operation::Draw { amount:1 }],None);
        let veil = instant_def(splice_id,"Return Splice",vec!["arcane".into()],vec![ManaColor::Blue],zero,
            vec![TargetRequirement::Creature],vec![
                Operation::ModifyTarget { target:0, condition:None, modifier:crate::game::layers::Modifier {
                    keywords:vec![crate::game::artifacts::Keyword::Shroud], ..Default::default()
                }},
                Operation::GrantDeclarationRestriction { target:0,
                    restriction:crate::game::combat::declaration_rules::DeclarationRestriction::CantBeBlocked },
            ],Some(spec));
        let creature = |id: &str, name: &str, color: ManaColor| {
            let mut card=instant_def(id,name,vec![],vec![color],zero,vec![],vec![],None);
            card.card_types=vec![CardType::Creature]; card.power=Some(2); card.toughness=Some(2);
            card
        };
        let catalog=Arc::new(fixture_catalog_v6(vec![host,veil,creature(blue_id,"Blue Fixture",ManaColor::Blue),
            creature(red_id,"Red Fixture",ManaColor::Red)]).unwrap());
        let fixture=|definition:&str, owner, controller,zone| FixtureCard {definition:definition.into(),
            owner,controller,zone,tapped:false,commander:false};
        let mut game=Game::from_checked_fixture(catalog.clone(),Fixture {
            game_id:"blue-return-splice".into(),seed:22,first_player:a,config:GameConfig::default(),
            players:vec![FixturePlayer {label:"A".into(),life:20},FixturePlayer {label:"B".into(),life:20}],
            cards:vec![fixture(host_id,a,a,Zone::Hand),fixture(splice_id,a,a,Zone::Hand),fixture(red_id,a,a,Zone::Library),
                fixture(blue_id,b,a,Zone::Battlefield),fixture(red_id,a,a,Zone::Battlefield)],
        }).unwrap();
        let state=game.trusted_state();
        let host=state.objects_in(a,Zone::Hand).iter().filter_map(|id| state.card(*id))
            .find(|card| card.definition==host_id).unwrap().reference();
        let splice=state.objects_in(a,Zone::Hand).iter().filter_map(|id| state.card(*id))
            .find(|card| card.definition==splice_id).unwrap().reference();
        let blue=state.battlefield().find(|card| card.definition==blue_id).unwrap().reference();
        let red=state.battlefield().find(|card| card.definition==red_id).unwrap().reference();
        let decision=game.observe(Viewer::Seat(a)).unwrap().decision.unwrap();
        let offer=decision.offers.iter().find(|offer| matches!(offer.action,
            Action::Cast {source,..} if source==host)).unwrap();
        let cost=offer.choices.iter().find(|slot| slot.id == declaration::splice_cost_slot_name(splice)).unwrap();
        let selection=|payment| Selection { choices:vec![
            ChoiceInput {slot:declaration::SPLICE_SLOT.into(),values:vec![ChoiceValue::CostObject {object:splice}]},
            ChoiceInput {slot:cost.id.clone(),values:vec![ChoiceValue::CostObject {object:payment}]},
            ChoiceInput {slot:declaration::splice_target_slot_name(splice,0),values:vec![ChoiceValue::Target {target:Target::Object {object:red}}]},
        ]};
        let command=|payment| Command {pilot:a,expected_revision:decision.revision,decision_id:decision.id,
            offer_id:offer.id,selection:selection(payment)};
        let before=game.snapshot();
        assert!(game.submit(&command(red)).is_err());
        assert_eq!(game.snapshot(),before);
        game.submit(&command(blue)).unwrap();
        let pending=game.snapshot();
        let mut restored=Game::restore(catalog.clone(),pending.clone()).unwrap();
        assert_eq!(restored.snapshot(),pending);
        let blue_in_hand=game.trusted_state().card(blue.id).unwrap();
        assert_eq!((blue_in_hand.zone,blue_in_hand.owner),(Zone::Hand,b));
        assert!(game.trusted_state().object(splice).is_ok_and(|card| card.zone==Zone::Hand));
        for actor in [a,b] {
            let decision=game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
            let offer=decision.offers.iter().find(|offer| offer.action==Action::Pass).unwrap();
            let pass=Command {pilot:actor,expected_revision:decision.revision,decision_id:decision.id,
                offer_id:offer.id,selection:Selection::default()};
            assert_eq!(game.submit(&pass).unwrap().events,restored.submit(&pass).unwrap().events);
        }
        assert_eq!(game.snapshot(),restored.snapshot());
        let red_facts = crate::game::layers::current_characteristics(game.trusted_state(), &catalog, red)
            .unwrap().unwrap();
        assert!(red_facts.keywords.contains(&crate::game::artifacts::Keyword::Shroud));
    }

    #[test]
    fn splice_validation_allows_instant_or_sorcery_and_rejects_creature() {
        let spell_id = "00000000-0000-0000-0000-000000000721";
        let creature_id = "00000000-0000-0000-0000-000000000722";
        let splice_spec = SpliceCostSpec {
            quality: SpliceQuality::InstantOrSorcery,
            mana: Some(ManaCost {
                generic: 2,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            zone_change: None,
            tap: None,
        };
        let valid_sorcery = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: spell_id.into(),
            name: "Everdream Fixture".into(),
            card_types: vec![CardType::Sorcery],
            legendary: false,
            basic: false,
            token: false,
            snow: false,
            world: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![ManaColor::Blue],
            color_identity: vec![ManaColor::Blue],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![
                simple_ability(
                    &format!("{spell_id}:spell"),
                    AbilityKind::Spell,
                    Vec::new(),
                    vec![Operation::Draw { amount: 1 }],
                ),
                simple_ability(
                    &format!("{spell_id}:splice"),
                    AbilityKind::Splice {
                        spec: splice_spec.clone(),
                    },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
            source: card_prov(),
            saga_final_chapter: None,
        };
        assert!(fixture_catalog_v6(vec![valid_sorcery]).is_ok());

        let invalid_creature = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: creature_id.into(),
            name: "Invalid Splice Creature".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            snow: false,
            world: false,
            subtypes: Vec::new(),
            power: Some(1),
            toughness: Some(1),
            keywords: Vec::new(),
            colors: vec![ManaColor::Blue],
            color_identity: vec![ManaColor::Blue],
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![simple_ability(
                &format!("{creature_id}:splice"),
                AbilityKind::Splice { spec: splice_spec },
                Vec::new(),
                Vec::new(),
            )],
            source: card_prov(),
            saga_final_chapter: None,
        };
        assert!(fixture_catalog_v6(vec![invalid_creature]).is_err());
    }
}
