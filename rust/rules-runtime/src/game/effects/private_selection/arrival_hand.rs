//! Resolve only the confirmed private hand entry and its committed arrival.

use super::{
    CardType, Catalog, Error, LibraryCardFilter, SeatId, StackEntry, State, Zone, effect_error,
    invalid_state,
};
use crate::game::events;

pub(super) fn land_count_bounded_permanent_filter(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
) -> Result<LibraryCardFilter, Error> {
    let maximum = controlled_land_count(state, catalog, controller)?;
    Ok(LibraryCardFilter {
        types_any: vec![
            CardType::Artifact,
            CardType::Battle,
            CardType::Creature,
            CardType::Enchantment,
            CardType::Land,
            CardType::Planeswalker,
        ],
        mana_value: Some(
            crate::game::artifacts::object_predicate::ManaValueFilter::AtMost(maximum),
        ),
        ..Default::default()
    })
}

pub(super) fn controlled_land_count(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
) -> Result<u32, Error> {
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    let mut maximum = 0u32;
    for card in state.battlefield().filter(|card| !card.phased_out) {
        if read
            .current(card.reference())?
            .is_some_and(|facts| facts.controller == controller && facts.has_type(CardType::Land))
        {
            maximum = maximum
                .checked_add(1)
                .ok_or_else(|| invalid_state("land count overflow"))?;
        }
    }
    Ok(maximum)
}

pub(super) fn apply_put_land_life(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    subtype: &str,
    amount: u32,
    arrivals: &[events::ZoneArrival],
) -> Result<(), Error> {
    if let [arrival] = arrivals
        && arrival.departure.origin == Zone::Hand
        && arrival.destination == Zone::Battlefield
        && crate::game::layers::current_characteristics(state, catalog, arrival.object)?
            .is_some_and(|facts| {
                facts
                    .subtypes
                    .iter()
                    .any(|item| item.eq_ignore_ascii_case(subtype))
            })
    {
        let source = crate::game::effects::bindings::source_facts(state, catalog, entry)?;
        events::apply_life_batch(
            state,
            catalog,
            events::LifeBatch {
                losses: Vec::new(),
                gain: events::LifeGainPlan::Fixed {
                    seat: actor,
                    amount,
                },
                source,
                cause: Some(arrival.event),
            },
        )
        .map_err(|error| effect_error(entry, error))?;
    }
    Ok(())
}

pub(super) const ATTACK_AIM:&str="hand_attack_aim";

pub(super) fn candidates(state:&State,catalog:&Catalog,actor:SeatId)
    -> Result<Vec<crate::game::combat::AttackRecipient>,Error>
{
    if state.active_player()!=actor || crate::game::combat::beginning_combat_receipt(state).is_none() {
        return Ok(Vec::new());
    }
    crate::game::combat::attacking_entry_candidates(state,catalog,actor)
        .map_err(|error|InvalidInput::error(error.to_string()))
}

struct InvalidInput;
impl InvalidInput {
    fn error(message:impl Into<String>)->Error {Error::new(crate::game::wire::ErrorCode::InvalidSelection,message)}
}

pub(super) fn aim_target(aim:crate::game::combat::AttackRecipient)->crate::game::wire::Target {
    use crate::game::wire::Target;
    match aim {
        crate::game::combat::AttackRecipient::Player(seat)=>Target::Player {seat},
        crate::game::combat::AttackRecipient::Object(object)=>Target::Object {object:object.permanent.object},
    }
}

pub(super) fn capture_aim(state:&mut State,catalog:&Catalog,entry:&StackEntry,
    selected:&[crate::game::state::ObjectRef],input:Option<&crate::game::wire::ChoiceInput>) -> Result<(),Error>
{
    use crate::game::{scheduler::SchedulerEvent,wire::ChoiceValue};
    let actor=entry.object.controller;
    if selected.is_empty() {
        if input.is_some_and(|choice|!choice.values.is_empty()) {return Err(InvalidInput::error("cannot aim an unchosen creature"));}
        return Ok(());
    }
    let [object]=selected else { return Err(InvalidInput::error("choose one creature")); };
    let aims=candidates(state,catalog,actor)?;
    let values=input.map_or(&[][..],|choice|choice.values.as_slice());
    let chosen=match (aims.as_slice(),values) {
        ([],[])=>return Ok(()),
        ([only],[])=>*only,
        (_, [ChoiceValue::Target {target}])=>aims.into_iter().find(|aim|aim_target(*aim)==*target)
            .ok_or_else(||InvalidInput::error("choose a legal attack recipient"))?,
        _=>return Err(InvalidInput::error("choose one attack recipient for the entering creature")),
    };
    let combat=crate::game::combat::beginning_combat_receipt(state)
        .ok_or_else(||invalid_state("entering creature lost its combat occurrence"))?;
    let parent=crate::game::effects::cause(entry).ok_or_else(||invalid_state("attacking hand entry lacks a resolving cause"))?;
    events::emit_caused(state,parent,events::EventKind::Scheduler(
        SchedulerEvent::EnteringAttackChosen {actor,stack:entry.id,object:*object,combat,aim:chosen},
    )).map_err(|error|effect_error(entry,error))?;
    Ok(())
}

pub(super) fn checked_aim(state:&State,catalog:&Catalog,entry:&StackEntry,previous:crate::game::state::ObjectRef)
    -> Result<Option<events::AttackingHandEntry>,Error>
{
    use crate::game::scheduler::SchedulerEvent;
    let actor=entry.object.controller;
    let legal=candidates(state,catalog,actor)?;
    let cause=crate::game::effects::cause(entry);
    let mut receipts=events::journal(state).iter().filter_map(|row| match row.kind {
        events::EventKind::Scheduler(SchedulerEvent::EnteringAttackChosen {actor:chooser, stack,object,combat,aim})
            if chooser==actor && stack==entry.id && object==previous && row.cause==cause =>
            Some(events::AttackingHandEntry {previous,actor,combat,aim,receipt:row.id}),
        _=>None,
    });
    let found=receipts.next();
    if receipts.next().is_some() || match found {
        Some(row)=>!legal.contains(&row.aim) || crate::game::combat::beginning_combat_receipt(state)!=Some(row.combat),
        None=>!legal.is_empty(),
    } {return Err(invalid_state("private attacking entry changed its chosen combat recipient"));}
    Ok(found)
}

pub(super) fn eligible_attackers(state:&State,catalog:&Catalog,actor:SeatId,
    cards:impl IntoIterator<Item=crate::game::state::ObjectRef>,
    filter:&crate::game::artifacts::private_selection::HandAttackerFilter,
)->Result<Vec<crate::game::state::ObjectRef>,Error> {
    use crate::game::artifacts::private_selection::HandAttackerFilter;
    let read=crate::game::layers::CharacteristicRead::new(state,catalog);
    let ceiling=if *filter==HandAttackerFilter::AttackingCreatureCount {
        let mut count=0u32;
        for assignment in state.combat().attacks() {
            if read.current(assignment.attacker)?.is_some_and(|facts|facts.controller==actor && facts.has_type(CardType::Creature)) {
                count=count.checked_add(1).ok_or_else(||invalid_state("attacking creature count overflow"))?;
            }
        }
        Some(count)
    } else {None};
    let mut eligible=Vec::new();
    for reference in cards {
        let Some(facts)=read.current(reference)? else {continue;};
        if !facts.has_type(CardType::Creature) {continue;}
        let matches=match filter {
            HandAttackerFilter::Subtype {subtype}=>facts.all_creature_types
                || facts.subtypes.iter().any(|found|found.eq_ignore_ascii_case(subtype)),
            HandAttackerFilter::AttackingCreatureCount=>facts.mana_value.zip(ceiling).is_some_and(|(value,limit)|value<=limit),
        };
        if matches {eligible.push(reference);}
    }
    Ok(eligible)
}
