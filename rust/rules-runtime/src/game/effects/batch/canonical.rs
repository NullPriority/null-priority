//! Bind Catalog-normalized operands through the single recipient/event path.

use super::{
    Binding, GroupedDamageKind, checked_damage_total, destruction_event_proposals,
    prepare_grouped_two_role_damage, uniform_damage_proposals,
};
use crate::game::artifacts::Catalog;
use crate::game::artifacts::effect_operands::{
    CanonicalEffect, DamageAuthority, LifeOperand, Magnitude,
};
use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use crate::game::artifacts::recipient::CompanionGain;
use crate::game::combat::creature_damage::{
    CreatureDamageMode, PowerDamageParticipant, live_battlefield_creatures, prepare_cohort_damage,
    prepare_creature_damage,
};
use crate::game::effects::{amounts, bindings, effect_error, invalid_state};
use crate::game::events::{self, DamageProposal, DamageTarget, EventId, LifeGainPlan};
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, SeatId, State};
use crate::game::wire::{Error, Target};
use std::collections::BTreeSet;

/// Proposals and receipts remain event-owner values. The canonical effect
/// dispatcher handles Play, Resume and restoration through its existing
/// prepare/choice/commit edges.
pub(crate) enum PreparedCanonicalEffect {
    Damage(Vec<DamageProposal>),
    Life(events::LifeBatch),
    Draw { seat: SeatId, amount: u32 },
    DrawMany { plan: Vec<(SeatId, u32)> },
    Destruction(Vec<events::DestructionProposal>),
}

fn gain_cause(binding: &Binding<'_>, amount: &Magnitude) -> Result<Option<EventId>, Error> {
    match amount {
        Magnitude::Expression(AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat {
            slot,
            ..
        })) => Ok(Some(
            bindings::prior_zone_target(binding.state, binding.entry, usize::from(*slot))?.event,
        )),
        _ => Ok(None),
    }
}

fn companion_gain(binding: &Binding<'_>, companion: &CompanionGain) -> Result<LifeGainPlan, Error> {
    match companion {
        CompanionGain::None => Ok(LifeGainPlan::None),
        CompanionGain::Simultaneous { amount, recipient } => {
            let amount = amounts::magnitude(binding.state, binding.catalog, binding.entry, amount)?;
            Ok(binding
                .controller(recipient)?
                .map_or(LifeGainPlan::None, |seat| LifeGainPlan::Fixed {
                    seat,
                    amount,
                }))
        }
        CompanionGain::CommittedLoss { recipient } => Ok(binding
            .controller(recipient)?
            .map_or(LifeGainPlan::None, |seat| LifeGainPlan::ActualLossSum {
                seat,
            })),
    }
}

fn legal_damage_target(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    slot: usize,
) -> Result<Option<DamageTarget>, Error> {
    let ability = crate::game::effects::resolution_ability(catalog, entry)?
        .ok_or_else(|| invalid_state("creature damage has no declared target domains"))?;
    let requirement = crate::game::effects::target_bindings(catalog, Some(ability), entry)?
        .get(slot)
        .copied()
        .ok_or_else(|| invalid_state("creature damage has no declared target slot"))?;
    let Some(target) = bindings::current_bound_target(state, entry, slot)? else {
        return Ok(None);
    };
    let legal = crate::game::actions::target_is_legal(
        state,
        catalog,
        bindings::target_context(entry),
        requirement,
        &target,
    )?;
    if !legal {
        return Ok(None);
    }
    match target {
        Target::Object { object } => Ok(Some(DamageTarget::Object(object))),
        Target::Player { seat } => Ok(Some(DamageTarget::Player(seat))),
        Target::Stack { .. } => Err(invalid_state(
            "creature damage recipient cannot be a stack entry",
        )),
    }
}

fn is_cohort(participant: PowerDamageParticipant) -> bool {
    matches!(
        participant,
        PowerDamageParticipant::EachCreature | PowerDamageParticipant::EachOtherCreature
    )
}

fn resolve_single_object(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    participant: PowerDamageParticipant,
) -> Result<Option<ObjectRef>, Error> {
    match participant {
        PowerDamageParticipant::Target(slot) => {
            bindings::legal_target_object(state, catalog, entry, usize::from(slot))
        }
        PowerDamageParticipant::Source => Ok(bindings::live_battlefield_source(state, entry)),
        PowerDamageParticipant::EachCreature | PowerDamageParticipant::EachOtherCreature => {
            Ok(None)
        }
    }
}

fn resolve_single_target(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    participant: PowerDamageParticipant,
) -> Result<Option<DamageTarget>, Error> {
    match participant {
        PowerDamageParticipant::Target(slot) => {
            legal_damage_target(state, catalog, entry, usize::from(slot))
        }
        PowerDamageParticipant::Source => {
            Ok(bindings::live_battlefield_source(state, entry).map(DamageTarget::Object))
        }
        PowerDamageParticipant::EachCreature | PowerDamageParticipant::EachOtherCreature => {
            Ok(None)
        }
    }
}

fn prepare_power_damage(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    source: PowerDamageParticipant,
    recipient: PowerDamageParticipant,
    mode: CreatureDamageMode,
) -> Result<Vec<DamageProposal>, Error> {
    let proposals = match mode {
        CreatureDamageMode::OneSided => {
            if !is_cohort(source) && !is_cohort(recipient) {
                let striker = resolve_single_object(state, catalog, entry, source)?;
                let other = resolve_single_target(state, catalog, entry, recipient)?;
                prepare_grouped_two_role_damage(
                    state,
                    catalog,
                    None,
                    striker.map(DamageTarget::Object),
                    other,
                    GroupedDamageKind::Bite,
                )?
            } else {
                let single_source = if is_cohort(source) {
                    None
                } else {
                    match resolve_single_object(state, catalog, entry, source)? {
                        Some(object) => Some(object),
                        None => return Ok(Vec::new()),
                    }
                };
                let single_recipient = if is_cohort(recipient) {
                    None
                } else {
                    match resolve_single_target(state, catalog, entry, recipient)? {
                        Some(target) => Some(target),
                        None => return Ok(Vec::new()),
                    }
                };
                let single_recipient_object = single_recipient.and_then(|target| match target {
                    DamageTarget::Object(object) => Some(object),
                    DamageTarget::Player(_) => None,
                });
                let strikers = match source {
                    PowerDamageParticipant::EachCreature => {
                        live_battlefield_creatures(state, catalog, None)?
                    }
                    PowerDamageParticipant::EachOtherCreature => live_battlefield_creatures(
                        state,
                        catalog,
                        single_recipient_object.or(entry.object.source),
                    )?,
                    _ => single_source.into_iter().collect(),
                };
                let recipients: Vec<DamageTarget> = match recipient {
                    PowerDamageParticipant::EachCreature => {
                        live_battlefield_creatures(state, catalog, None)?
                            .into_iter()
                            .map(DamageTarget::Object)
                            .collect()
                    }
                    PowerDamageParticipant::EachOtherCreature => live_battlefield_creatures(
                        state,
                        catalog,
                        single_source.or(entry.object.source),
                    )?
                    .into_iter()
                    .map(DamageTarget::Object)
                    .collect(),
                    _ => single_recipient.into_iter().collect(),
                };
                let skip_self = source == PowerDamageParticipant::EachOtherCreature
                    || recipient == PowerDamageParticipant::EachOtherCreature;
                let mut proposals = Vec::new();
                for striker in strikers {
                    for &target in &recipients {
                        if skip_self && DamageTarget::Object(striker) == target {
                            continue;
                        }
                        proposals.extend(prepare_grouped_two_role_damage(
                            state,
                            catalog,
                            None,
                            Some(DamageTarget::Object(striker)),
                            Some(target),
                            GroupedDamageKind::Bite,
                        )?);
                    }
                }
                proposals
            }
        }
        CreatureDamageMode::Fight | CreatureDamageMode::TrampleExcess => {
            if !is_cohort(source) && !is_cohort(recipient) {
                let striker = resolve_single_object(state, catalog, entry, source)?;
                let other = resolve_single_object(state, catalog, entry, recipient)?;
                prepare_creature_damage(state, catalog, striker, other, mode)?
            } else {
                let single_source = if is_cohort(source) {
                    None
                } else {
                    match resolve_single_object(state, catalog, entry, source)? {
                        Some(object) => Some(object),
                        None => return Ok(Vec::new()),
                    }
                };
                let single_recipient = if is_cohort(recipient) {
                    None
                } else {
                    match resolve_single_object(state, catalog, entry, recipient)? {
                        Some(object) => Some(object),
                        None => return Ok(Vec::new()),
                    }
                };
                let strikers = match source {
                    PowerDamageParticipant::EachCreature => {
                        live_battlefield_creatures(state, catalog, None)?
                    }
                    PowerDamageParticipant::EachOtherCreature => live_battlefield_creatures(
                        state,
                        catalog,
                        single_recipient.or(entry.object.source),
                    )?,
                    _ => single_source.into_iter().collect(),
                };
                let recipients: Vec<ObjectRef> = match recipient {
                    PowerDamageParticipant::EachCreature => {
                        live_battlefield_creatures(state, catalog, None)?
                    }
                    PowerDamageParticipant::EachOtherCreature => live_battlefield_creatures(
                        state,
                        catalog,
                        single_source.or(entry.object.source),
                    )?,
                    _ => single_recipient.into_iter().collect(),
                };
                let skip_self = source == PowerDamageParticipant::EachOtherCreature
                    || recipient == PowerDamageParticipant::EachOtherCreature;
                prepare_cohort_damage(state, catalog, &strikers, &recipients, mode, skip_self)?
            }
        }
    };
    checked_damage_total(&proposals)?;
    Ok(proposals)
}

pub(crate) fn prepare(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    effect: &CanonicalEffect,
    cause: Option<EventId>,
) -> Result<Option<PreparedCanonicalEffect>, Error> {
    let binding = Binding::new(state, catalog, entry);
    Ok(match effect {
        CanonicalEffect::AllocatedDamage(operand) => Some(PreparedCanonicalEffect::Damage(
            super::allocated::prepare(state, catalog, entry, operand)?,
        )),
        CanonicalEffect::Damage(operand) => {
            match operand.source {
                DamageAuthority::TargetedSource => {
                    bindings::validate_targeted_damage_source(entry)?
                }
                DamageAuthority::TappedSourceController => {
                    bindings::validate_tapped_controller_source(entry)?
                }
                DamageAuthority::DeclaredAttack | DamageAuthority::FixedSetSource => {}
            }
            let amount = binding.magnitude(&operand.amount)?;
            if amount == 0 {
                return Ok(Some(PreparedCanonicalEffect::Damage(Vec::new())));
            }
            let targets = binding.bind_damage_targets(&operand.recipients)?;
            if targets.is_empty() {
                return Ok(Some(PreparedCanonicalEffect::Damage(Vec::new())));
            }
            let mut seen = BTreeSet::new();
            if targets.iter().any(|target| !seen.insert(*target)) {
                return Err(invalid_state(
                    "canonical damage batch contains duplicate recipients",
                ));
            }
            let target_count = u32::try_from(targets.len())
                .map_err(|_| invalid_state("canonical damage batch exceeds target limit"))?;
            amount
                .checked_mul(target_count)
                .ok_or_else(|| invalid_state("canonical damage batch total overflowed"))?;
            let source = binding.source()?;
            Some(PreparedCanonicalEffect::Damage(uniform_damage_proposals(
                source, targets, amount,
            )))
        }
        CanonicalEffect::CreaturePowerDamage {
            source,
            recipient,
            mode,
        } => {
            let proposals = prepare_power_damage(state, catalog, entry, *source, *recipient, *mode)?;
            Some(PreparedCanonicalEffect::Damage(proposals))
        }
        CanonicalEffect::Draw { amount, recipient } => {
            if recipient.is_multi_player() {
                let seats =
                    binding.bind_players(recipient, "normalized draw requires an affected player")?;
                let plan = crate::game::effects::draws::apnap_plan(state, &seats, *amount)?;
                Some(PreparedCanonicalEffect::DrawMany { plan })
            } else {
                binding
                    .controller(recipient)?
                    .map(|seat| PreparedCanonicalEffect::Draw {
                        seat,
                        amount: *amount,
                    })
            }
        }
        CanonicalEffect::Life(LifeOperand::Gain { amount, recipient }) => {
            let gain = if recipient.is_multi_player() {
                let seats = binding.bind_players(
                    recipient,
                    "normalized life gain requires an affected player",
                )?;
                if seats.is_empty() {
                    LifeGainPlan::None
                } else {
                    let amount = binding.magnitude(amount)?;
                    LifeGainPlan::FixedMany { seats, amount }
                }
            } else {
                binding
                    .controller(recipient)?
                    .map_or(Ok(LifeGainPlan::None), |seat| {
                        binding
                            .magnitude(amount)
                            .map(|amount| LifeGainPlan::Fixed { seat, amount })
                    })?
            };
            // Preserve old scalar gain attribution, including historical
            // records without an occurrence cause or physical source seal.
            let source = bindings::source_facts(state, catalog, entry)?;
            let cause = gain_cause(&binding, amount)?;
            Some(PreparedCanonicalEffect::Life(events::LifeBatch {
                source,
                losses: Vec::new(),
                gain,
                cause,
            }))
        }
        CanonicalEffect::Life(LifeOperand::ScopedLoss {
            amount,
            recipients,
            gain: companion,
        }) => {
            let seats = binding
                .bind_players(recipients, "normalized life loss requires an affected player")?;
            let losses = if let crate::game::artifacts::effect_operands::Magnitude::Expression(expr) =
                amount
                && amounts::contains_fraction_of_subject(expr)
            {
                let mut losses = Vec::with_capacity(seats.len());
                for seat in seats {
                    let life = state.player(seat).map_err(invalid_state)?.life;
                    let loss =
                        amounts::magnitude_with_subject(state, catalog, entry, expr, life)?;
                    if loss > 0 {
                        losses.push((seat, loss));
                    }
                }
                losses
            } else {
                let amount = binding.magnitude(amount)?;
                seats.into_iter().map(|seat| (seat, amount)).collect()
            };
            let gain = companion_gain(&binding, companion)?;
            Some(PreparedCanonicalEffect::Life(events::LifeBatch {
                source: Some(binding.source()?),
                losses,
                gain,
                cause,
            }))
        }
        CanonicalEffect::Destruction(operand) => Some(PreparedCanonicalEffect::Destruction(
            destruction_event_proposals(state, catalog, entry, operand, cause)?,
        )),
        CanonicalEffect::Other => None,
    })
}

/// Atomically prepare and commit a multi-recipient damage batch with full
/// event journaling and overflow validation. Returns `Some(continuation)` when
/// a replacement decision suspends the batch without partial state mutation.
#[allow(dead_code)]
pub(crate) fn commit_damage_batch(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    proposals: Vec<DamageProposal>,
    cause: Option<EventId>,
) -> Result<Option<events::DamageContinuation>, Error> {
    if proposals.is_empty() {
        return Ok(None);
    }
    if proposals.iter().any(|proposal| proposal.amount == 0) {
        return Err(invalid_state(
            "canonical damage batch cannot contain zero-amount proposals",
        ));
    }
    checked_damage_total(&proposals)?;
    match events::prepare_damage_with_catalog(state, catalog, proposals)
        .map_err(|error| effect_error(entry, error))?
    {
        events::DamageProgress::Complete(draft) => {
            events::commit_damage_with_catalog_cause(state, catalog, draft, cause)
                .map_err(|error| effect_error(entry, error))?;
            Ok(None)
        }
        events::DamageProgress::Awaiting(continuation) => Ok(Some(continuation)),
    }
}

/// Atomically prepare and commit a multi-object counter batch via the event
/// owner, validating every permanent, cause, and overflow/underflow before
/// mutating state and journaling every `CounterPlaced`/`CounterRemoved` event.
#[allow(dead_code)]
pub(crate) fn commit_counter_batch(
    state: &mut State,
    entry: &StackEntry,
    legs: Vec<events::ResolvedCounterLeg>,
) -> Result<Vec<events::CounterReceipt>, Error> {
    if legs.is_empty() {
        return Ok(Vec::new());
    }
    let prepared =
        events::prepare_resolved_counters_with_actor(state, legs, Some(entry.object.controller))
            .map_err(|error| effect_error(entry, error))?;
    events::commit_counters(state, prepared).map_err(|error| effect_error(entry, error))
}

/// Atomically prepare and commit a multi-object zone-change batch with full
/// departure/arrival journaling. Rejects duplicate subjects and returns
/// `Err(continuation)` inside `Ok` when a replacement/commander decision must
/// suspend the batch without partial mutation.
#[allow(dead_code)]
pub(crate) fn commit_zone_batch(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    proposals: Vec<events::ZoneProposal>,
) -> Result<Result<Vec<events::ZoneArrival>, events::ZoneContinuation>, Error> {
    if proposals.is_empty() {
        return Ok(Ok(Vec::new()));
    }
    let mut seen = BTreeSet::new();
    for proposal in &proposals {
        if !seen.insert(proposal.object) {
            return Err(invalid_state(
                "canonical zone batch contains duplicate object",
            ));
        }
    }
    match events::prepare_zone_change(state, catalog, proposals)
        .map_err(|error| effect_error(entry, error))?
    {
        events::ZoneProgress::Complete(draft) => {
            let arrivals = events::commit_zone_change(state, catalog, draft)
                .map_err(|error| effect_error(entry, error))?;
            Ok(Ok(arrivals))
        }
        events::ZoneProgress::Awaiting(continuation) => Ok(Err(continuation)),
    }
}

/// Atomically prepare and commit a multi-object destruction batch (plus any
/// unconditional companion zone moves) with full event journaling. Rejects
/// duplicate subjects across proposals and companions.
#[allow(dead_code)]
pub(crate) fn commit_destruction_batch(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    proposals: Vec<events::DestructionProposal>,
    companions: Vec<events::ZoneProposal>,
) -> Result<Option<events::DestructionOutcome>, Error> {
    if proposals.is_empty() && companions.is_empty() {
        return Ok(None);
    }
    let mut seen_subjects = BTreeSet::new();
    for proposal in &proposals {
        if !seen_subjects.insert(proposal.subject) {
            return Err(invalid_state(
                "canonical destruction batch contains duplicate subject",
            ));
        }
    }
    let mut seen_companions = BTreeSet::new();
    for companion in &companions {
        if !seen_companions.insert(companion.object) {
            return Err(invalid_state(
                "canonical destruction companion batch contains duplicate object",
            ));
        }
    }
    let draft = events::prepare_destructions(state, catalog, proposals, companions)
        .map_err(|error| effect_error(entry, error))?;
    let outcome = events::commit_destructions(state, catalog, draft)
        .map_err(|error| effect_error(entry, error))?;
    Ok(Some(outcome))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::action_targets::TargetRequirement;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor, ManaCost, Operation,
        fixture_ability, fixture_catalog_v6_with_tokens,
    };
    use crate::game::events::{DamageKeywords, DamageSource};
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, StackId, Zone,
    };
    use crate::game::wire::ErrorCode;

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);

    fn test_uuid(id: &str) -> String {
        let mut hex = String::with_capacity(32);
        for byte in id.bytes().chain(std::iter::repeat(0u8)).take(16) {
            use std::fmt::Write;
            let _ = write!(hex, "{byte:02x}");
        }
        format!(
            "{}-{}-{}-{}-{}",
            &hex[0..8],
            &hex[8..12],
            &hex[12..16],
            &hex[16..20],
            &hex[20..32]
        )
    }

    fn creature_def(id: &str, power: i32, toughness: i32) -> CardDefinition {
        let pin = "1".repeat(64);
        let uuid = test_uuid(id);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: uuid.clone(),
            name: id.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec![],
            power: Some(power),
            toughness: Some(toughness),
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{uuid}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![],
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn spell_def(
        id: &str,
        targets: Vec<TargetRequirement>,
        instructions: Vec<Operation>,
    ) -> CardDefinition {
        let pin = "1".repeat(64);
        let uuid = test_uuid(id);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: uuid.clone(),
            name: id.into(),
            card_types: vec![CardType::Sorcery],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{uuid}:spell"),
                AbilityKind::Spell,
                targets,
                instructions,
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn setup(defs: Vec<CardDefinition>, cards: Vec<(&str, SeatId, Zone)>) -> (Catalog, State) {
        let catalog = fixture_catalog_v6_with_tokens(defs, vec![]).unwrap();
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "canonical-power-damage-tests".into(),
                seed: 2,
                first_player: A,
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
                cards: cards
                    .into_iter()
                    .map(|(definition, owner, zone)| FixtureCard {
                        definition: test_uuid(definition),
                        owner,
                        controller: owner,
                        zone,
                        tapped: false,
                        commander: false,
                    })
                    .collect(),
            },
        )
        .unwrap();
        (catalog, state)
    }

    fn ref_of(state: &State, def: &str) -> ObjectRef {
        let uuid = test_uuid(def);
        state
            .battlefield()
            .find(|card| card.definition == uuid)
            .unwrap()
            .reference()
    }

    fn make_entry(card_id: &str, source: ObjectRef, targets: Vec<Target>) -> StackEntry {
        let uuid = test_uuid(card_id);
        StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: A,
                kind: StackKind::Spell,
                source: Some(source),
                program: ProgramRef {
                    card: uuid.clone(),
                    ability: Some(format!("{uuid}:spell")),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    fn damage_proposals(result: Option<PreparedCanonicalEffect>) -> Vec<DamageProposal> {
        match result {
            Some(PreparedCanonicalEffect::Damage(proposals)) => proposals,
            _ => panic!("expected prepared damage proposals"),
        }
    }

    #[test]
    fn power_damage_resolves_target_source_and_cohort_participants() {
        let (catalog, state) = setup(
            vec![
                creature_def("alpha", 4, 4),
                creature_def("beta", 2, 3),
                creature_def("gamma", 3, 5),
                spell_def(
                    "fight_spell",
                    vec![TargetRequirement::Creature, TargetRequirement::Creature],
                    vec![Operation::CreaturePowerDamage {
                        source: 0,
                        recipient: 1,
                        mode: CreatureDamageMode::Fight,
                    }],
                ),
                spell_def(
                    "bite_creature",
                    vec![TargetRequirement::Creature],
                    vec![Operation::CreaturePowerDamage {
                        source: 0,
                        recipient: 0,
                        mode: CreatureDamageMode::OneSided,
                    }],
                ),
                spell_def(
                    "ping_player",
                    vec![TargetRequirement::Player],
                    vec![Operation::Damage {
                        amount: 1,
                        target: 0,
                    }],
                ),
            ],
            vec![
                ("alpha", A, Zone::Battlefield),
                ("beta", B, Zone::Battlefield),
                ("gamma", B, Zone::Battlefield),
            ],
        );
        let alpha = ref_of(&state, "alpha");
        let beta = ref_of(&state, "beta");
        let gamma = ref_of(&state, "gamma");

        // Legacy Target(0) -> Target(1) Fight.
        let fight_entry = make_entry(
            "fight_spell",
            alpha,
            vec![
                Target::Object { object: alpha },
                Target::Object { object: beta },
            ],
        );
        let fight_props = damage_proposals(
            prepare(
                &state,
                &catalog,
                &fight_entry,
                &CanonicalEffect::CreaturePowerDamage {
                    source: PowerDamageParticipant::Target(0),
                    recipient: PowerDamageParticipant::Target(1),
                    mode: CreatureDamageMode::Fight,
                },
                None,
            )
            .unwrap(),
        );
        assert_eq!(
            fight_props
                .iter()
                .map(|p| (p.source.object, p.target, p.amount))
                .collect::<Vec<_>>(),
            vec![
                (Some(alpha), DamageTarget::Object(beta), 4),
                (Some(beta), DamageTarget::Object(alpha), 2),
            ]
        );

        // Source -> EachOtherCreature OneSided.
        let source_entry = make_entry("alpha", alpha, vec![]);
        let source_sweep = damage_proposals(
            prepare(
                &state,
                &catalog,
                &source_entry,
                &CanonicalEffect::CreaturePowerDamage {
                    source: PowerDamageParticipant::Source,
                    recipient: PowerDamageParticipant::EachOtherCreature,
                    mode: CreatureDamageMode::OneSided,
                },
                None,
            )
            .unwrap(),
        );
        assert_eq!(
            source_sweep
                .iter()
                .map(|p| (p.source.object, p.target, p.amount))
                .collect::<Vec<_>>(),
            vec![
                (Some(alpha), DamageTarget::Object(beta), 4),
                (Some(alpha), DamageTarget::Object(gamma), 4),
            ]
        );

        // EachOtherCreature -> Target(creature) excludes target creature.
        let bite_entry = make_entry(
            "bite_creature",
            alpha,
            vec![Target::Object { object: beta }],
        );
        let pile_on = damage_proposals(
            prepare(
                &state,
                &catalog,
                &bite_entry,
                &CanonicalEffect::CreaturePowerDamage {
                    source: PowerDamageParticipant::EachOtherCreature,
                    recipient: PowerDamageParticipant::Target(0),
                    mode: CreatureDamageMode::OneSided,
                },
                None,
            )
            .unwrap(),
        );
        assert_eq!(
            pile_on
                .iter()
                .map(|p| (p.source.object, p.target, p.amount))
                .collect::<Vec<_>>(),
            vec![
                (Some(alpha), DamageTarget::Object(beta), 4),
                (Some(gamma), DamageTarget::Object(beta), 3),
            ]
        );

        // EachOtherCreature -> Target(player) excludes entry.object.source.
        let player_entry = make_entry("ping_player", alpha, vec![Target::Player { seat: B }]);
        let player_sweep = damage_proposals(
            prepare(
                &state,
                &catalog,
                &player_entry,
                &CanonicalEffect::CreaturePowerDamage {
                    source: PowerDamageParticipant::EachOtherCreature,
                    recipient: PowerDamageParticipant::Target(0),
                    mode: CreatureDamageMode::OneSided,
                },
                None,
            )
            .unwrap(),
        );
        assert_eq!(
            player_sweep
                .iter()
                .map(|p| (p.source.object, p.target, p.amount))
                .collect::<Vec<_>>(),
            vec![
                (Some(beta), DamageTarget::Player(B), 2),
                (Some(gamma), DamageTarget::Player(B), 3),
            ]
        );

        // EachCreature -> EachCreature OneSided hits self for 1x power.
        let board_sweep = damage_proposals(
            prepare(
                &state,
                &catalog,
                &source_entry,
                &CanonicalEffect::CreaturePowerDamage {
                    source: PowerDamageParticipant::EachCreature,
                    recipient: PowerDamageParticipant::EachCreature,
                    mode: CreatureDamageMode::OneSided,
                },
                None,
            )
            .unwrap(),
        );
        assert_eq!(board_sweep.len(), 9);
        assert_eq!(checked_damage_total(&board_sweep).unwrap(), 27);
    }

    #[test]
    fn power_damage_checked_total_rejects_overflow() {
        let source = DamageSource {
            object: None,
            controller: A,
            keywords: DamageKeywords::default(),
            colors: Default::default(),
            protection_creature: None,
        };
        let proposals = vec![
            DamageProposal {
                source,
                target: DamageTarget::Player(B),
                amount: u32::MAX,
                combat: false,
            },
            DamageProposal {
                source,
                target: DamageTarget::Player(A),
                amount: 1,
                combat: false,
            },
        ];
        assert_eq!(
            checked_damage_total(&proposals).unwrap_err().code,
            ErrorCode::InvalidState
        );
    }

    #[test]
    fn scoped_life_loss_fraction_of_subject_evaluates_per_seat() {
        use crate::game::artifacts::RecipientRef;
        use crate::game::artifacts::quantity::RoundingMode;
        let defs = vec![spell_def(
            "half-life",
            vec![],
            vec![Operation::GainLife { amount: 1 }],
        )];
        let catalog = fixture_catalog_v6_with_tokens(defs, vec![]).unwrap();
        let make_state = |life_a: i32, life_b: i32| {
            let mut state = State::from_fixture(
                &catalog,
                Fixture {
                    game_id: "half-life-test".into(),
                    seed: 3,
                    first_player: A,
                    config: GameConfig::default(),
                    players: vec![
                        FixturePlayer {
                            label: "A".into(),
                            life: life_a,
                        },
                        FixturePlayer {
                            label: "B".into(),
                            life: life_b,
                        },
                    ],
                    cards: vec![FixtureCard {
                        definition: test_uuid("half-life"),
                        owner: A,
                        controller: A,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    }],
                },
            )
            .unwrap();
            let hand_ref = state.card(state.objects_in(A, Zone::Hand)[0]).unwrap().reference();
            let source_ref = state.move_object(hand_ref, Zone::Stack, Some(A)).unwrap();
            (state, source_ref)
        };
        let (state, source_ref) = make_state(39, 40);
        let entry = make_entry("half-life", source_ref, vec![]);

        let up_effect = CanonicalEffect::Life(LifeOperand::ScopedLoss {
            amount: crate::game::artifacts::effect_operands::Magnitude::Expression(
                AmountExpr::FractionOfSubject {
                    divisor: 2,
                    rounding: RoundingMode::Up,
                },
            ),
            recipients: RecipientRef::AllPlayers,
            gain: CompanionGain::None,
        });
        match prepare(&state, &catalog, &entry, &up_effect, None).unwrap() {
            Some(PreparedCanonicalEffect::Life(batch)) => {
                assert_eq!(batch.losses, vec![(A, 20), (B, 20)]);
            }
            _ => panic!("expected LifeBatch"),
        }

        let down_effect = CanonicalEffect::Life(LifeOperand::ScopedLoss {
            amount: crate::game::artifacts::effect_operands::Magnitude::Expression(
                AmountExpr::FractionOfSubject {
                    divisor: 2,
                    rounding: RoundingMode::Down,
                },
            ),
            recipients: RecipientRef::AllPlayers,
            gain: CompanionGain::None,
        });
        match prepare(&state, &catalog, &entry, &down_effect, None).unwrap() {
            Some(PreparedCanonicalEffect::Life(batch)) => {
                assert_eq!(batch.losses, vec![(A, 19), (B, 20)]);
            }
            _ => panic!("expected LifeBatch"),
        }

        let (low_state, low_source) = make_state(1, 0);
        let low_entry = make_entry("half-life", low_source, vec![]);
        match prepare(&low_state, &catalog, &low_entry, &up_effect, None).unwrap() {
            Some(PreparedCanonicalEffect::Life(batch)) => {
                assert_eq!(batch.losses, vec![(A, 1)]);
            }
            _ => panic!("expected LifeBatch"),
        }
        match prepare(&low_state, &catalog, &low_entry, &down_effect, None).unwrap() {
            Some(PreparedCanonicalEffect::Life(batch)) => {
                assert!(batch.losses.is_empty());
            }
            _ => panic!("expected LifeBatch"),
        }
    }
}
