//! Verified projection inputs from a committed ordinary native pass.

use std::io;

use serde_json::{Map, Value, json};

use _quorune_rules_native::game::{
    artifacts::{Catalog, ManaColor, Operation},
    effects::resolution_target_count,
    events::{DamageSource, DamageTarget, EventKind},
    scheduler::{self, ProgramRef, SchedulerEvent, StackKind, Step, TurnState},
    state::{ObjectRef, SeatId, StackId, State, Zone},
    wire::{Target, Transition},
};

use super::{
    cast::cast_types, malformed, mana_symbol, provenance::ResolvedProgram, raw_member, unsupported,
};
use crate::{CheckpointDraft, VerifiedCheckpoint};

pub(super) struct PassAnchor {
    turn: TurnState,
    stack: Vec<StackId>,
    top: Option<ResolvingSpell>,
}

struct ResolvingSpell {
    stack: StackId,
    object: ObjectRef,
    controller: SeatId,
    target: SeatId,
    previous_life: i32,
    program: ProgramRef,
    candidate_count: usize,
}

pub(super) enum PassOutcome {
    Handoff,
    Resolved(ResolvedSpell),
    EnteredCombat,
}

pub(super) struct ResolvedSpell {
    pub stack: StackId,
    pub spell: ObjectRef,
    pub arrival: ObjectRef,
    pub controller: SeatId,
    pub target: SeatId,
    pub amount: u32,
    pub damage_source: DamageSource,
    pub program: ProgramRef,
    pub candidate_count: usize,
}

impl PassAnchor {
    pub(super) fn capture(state: &State, catalog: &Catalog) -> io::Result<Self> {
        let stack = scheduler::stack(state);
        let top = match stack.last() {
            Some(item) => match (
                item.object.kind,
                item.object.source,
                item.object.targets.as_slice(),
            ) {
                (StackKind::Spell, Some(object), [Target::Player { seat: target }]) => {
                    Some(ResolvingSpell {
                        stack: item.id,
                        object,
                        controller: item.object.controller,
                        target: *target,
                        previous_life: state.player(*target).map_err(io::Error::other)?.life,
                        program: item.object.program.clone(),
                        candidate_count: resolution_target_count(state, catalog, item, 0)
                            .map_err(io::Error::other)?,
                    })
                }
                _ => None,
            },
            None => None,
        };
        Ok(Self {
            turn: scheduler::turn(state).clone(),
            stack: stack.iter().map(|entry| entry.id).collect(),
            top,
        })
    }

    pub(super) fn classify(
        self,
        actor: SeatId,
        state: &State,
        transition: &Transition,
    ) -> io::Result<PassOutcome> {
        let [first, work @ ..] = transition.events.as_slice() else {
            return Err(malformed("native pass occurrence is absent"));
        };
        if !matches!(first.kind, EventKind::Scheduler(SchedulerEvent::PriorityPassed { seat, .. }) if seat == actor)
        {
            return Err(malformed("native pass occurrence differs from its actor"));
        }
        let current = scheduler::turn(state);
        let stack = scheduler::stack(state);
        let stable_turn = current.number == self.turn.number && current.active == self.turn.active;
        let stable_stack = |expected: &[StackId]| {
            stack
                .iter()
                .map(|entry| entry.id)
                .eq(expected.iter().copied())
        };
        if work.is_empty()
            && stable_turn
            && current.step == self.turn.step
            && stable_stack(&self.stack)
        {
            return Ok(PassOutcome::Handoff);
        }
        if let [entered] = work {
            if stable_turn
                && self.stack.is_empty()
                && stack.is_empty()
                && self.turn.step == Step::PrecombatMain
                && current.step == Step::BeginningCombat
                && matches!(entered.kind, EventKind::Scheduler(SchedulerEvent::StepBegan { active, step: Step::BeginningCombat }) if active == current.active)
            {
                return Ok(PassOutcome::EnteredCombat);
            }
        }
        let Some(top) = self.top else {
            return Err(unsupported("historical pass advanced an unconverted step"));
        };
        let [damage, loss, movement, resolved] = work else {
            return Err(unsupported(
                "historical pass performed additional unconverted resolution work",
            ));
        };
        let EventKind::Damage {
            source,
            target: DamageTarget::Player(target),
            attempted,
            dealt,
            combat: false,
            affected: Some(affected),
            equipment,
            assigned_target: None,
            combat_source: None,
        } = &damage.kind
        else {
            return Err(unsupported(
                "historical spell did not commit ordinary player damage",
            ));
        };
        let EventKind::ZoneChanged {
            from: Some(departing),
            origin: Zone::Stack,
            to: Some(arrival),
            destination: Zone::Graveyard,
            ..
        } = &movement.kind
        else {
            return Err(unsupported(
                "historical spell did not commit its expected graveyard arrival",
            ));
        };
        let bound = state.object(*arrival).map_err(io::Error::other)?;
        let current_life = state.player(top.target).map_err(io::Error::other)?.life;
        if !stable_turn
            || current.step != self.turn.step
            || !stable_stack(&self.stack[..self.stack.len() - 1])
            || !matches!(source, DamageSource { object: Some(object), controller, .. } if *object == top.object && *controller == top.controller)
            || *target != top.target
            || *affected != top.target
            || !equipment.is_empty()
            || attempted != dealt
            || *dealt == 0
            || top
                .previous_life
                .checked_sub(i32::try_from(*dealt).map_err(io::Error::other)?)
                != Some(current_life)
            || !matches!(&loss.kind, EventKind::LifeLost { seat, amount, source: actual } if *seat == top.target && amount == dealt && actual == source)
            || loss.cause != Some(damage.id)
            || *departing != top.object
            || arrival.id != departing.id
            || departing.incarnation.checked_add(1) != Some(arrival.incarnation)
            || bound.zone != Zone::Graveyard
            || bound.owner != top.controller
            || !matches!(resolved.kind, EventKind::Scheduler(SchedulerEvent::StackResolved { stack }) if stack == top.stack)
        {
            return Err(malformed(
                "committed ordinary damage, departure or resolved stack identity differs",
            ));
        }
        Ok(PassOutcome::Resolved(ResolvedSpell {
            stack: top.stack,
            spell: top.object,
            arrival: *arrival,
            controller: top.controller,
            target: top.target,
            amount: *dealt,
            damage_source: *source,
            program: top.program,
            candidate_count: top.candidate_count,
        }))
    }
}

pub(super) struct ResolutionProjection {
    cards: Map<String, Value>,
    history: Value,
    ledger: Value,
    pub stack: Vec<Value>,
    pub events: [Value; 2],
    pub timestamp: u64,
    pub program: ResolvedProgram,
}

impl ResolutionProjection {
    pub(super) fn apply(&self, draft: &mut CheckpointDraft<'_>) -> io::Result<()> {
        draft.set("cards", &self.cards)?;
        draft.set("stack", &self.stack)?;
        draft.set("timestamp_sequence", &self.timestamp)?;
        draft.set("turn_history", &self.history)?;
        draft.set("spell_resolution_name_ledger", &self.ledger)
    }
}

pub(super) fn encode_resolution(
    verified: &VerifiedCheckpoint,
    state: &State,
    catalog: &Catalog,
    actual: &ResolvedSpell,
    prior_stack: &[Value],
    players: &mut Map<String, Value>,
    revision: u64,
    event_sequence: u64,
) -> io::Result<ResolutionProjection> {
    let card = state.object(actual.arrival).map_err(io::Error::other)?;
    let legacy = card
        .legacy_identity()
        .ok_or_else(|| malformed("resolved physical source identity"))?;
    let definition = catalog
        .card(&card.definition)
        .ok_or_else(|| malformed("resolved card definition"))?;
    let program = definition
        .spell_ability()
        .ok_or_else(|| malformed("resolved card operation"))?;
    let [Operation::Damage { amount, target: 0 }] = program.instructions.as_slice() else {
        return Err(unsupported(
            "legacy resolution is limited to the checked ordinary damage effect",
        ));
    };
    if *amount != actual.amount
        || actual.program.card != definition.id
        || actual.program.ability.as_ref() != Some(&program.id)
        || definition.legendary
        || !definition.keywords.is_empty()
        || actual.damage_source.keywords != Default::default()
    {
        return Err(unsupported(
            "legacy resolution has unconverted source or damage characteristics",
        ));
    }
    let types = cast_types(&definition.card_types)?;
    let actor = &state
        .player(actual.controller)
        .map_err(io::Error::other)?
        .label;
    let target_player = state.player(actual.target).map_err(io::Error::other)?;
    let target = &target_player.label;
    let active = &state
        .player(state.active_player())
        .map_err(io::Error::other)?
        .label;
    let mut stack = prior_stack.to_vec();
    let stack_ref = format!("S{}", actual.stack.0);
    let popped = stack
        .pop()
        .ok_or_else(|| malformed("legacy committed stack removal"))?;
    if popped["ref"] != stack_ref
        || popped["card_object_id"] != legacy.object_id
        || popped["controller"] != *actor
    {
        return Err(malformed(
            "legacy resolution no longer binds its pre-action top",
        ));
    }
    let previous_logical = format!("{}@{}", legacy.object_id, actual.spell.incarnation);
    let arrival_logical = format!("{}@{}", legacy.object_id, actual.arrival.incarnation);
    let mut cards: Map<String, Value> = raw_member(verified, "cards")?;
    let row = cards
        .get_mut(&legacy.object_id)
        .ok_or_else(|| malformed("resolved legacy card row"))?;
    if row["zone"] != "stack"
        || row["zone_change_counter"].as_u64() != Some(u64::from(actual.spell.incarnation))
    {
        return Err(malformed(
            "legacy resolution card is no longer in the verified stack occurrence",
        ));
    }
    let audience = state
        .players()
        .iter()
        .map(|player| player.label.as_str())
        .collect::<Vec<_>>();
    row["known_to"] = json!(audience);
    row["revealed_to"] = json!(audience);
    row["zone"] = json!("graveyard");
    row["zone_change_counter"] = json!(actual.arrival.incarnation);
    row["zone_timestamp"] = json!(card.timestamp);
    players
        .get_mut(target)
        .ok_or_else(|| malformed("resolved damage affected no verified seat"))?["life"] =
        json!(target_player.life);
    let owner = players
        .get_mut(actor)
        .ok_or_else(|| malformed("resolved spell owner missing"))?;
    let diagnostic = owner["stats"]["decision_optimization"]
        .as_object_mut()
        .ok_or_else(|| malformed("resolved target diagnostics"))?;
    let before = diagnostic
        .get("target_candidates_generated")
        .and_then(Value::as_u64)
        .unwrap_or(0);
    let work = u64::try_from(actual.candidate_count).map_err(io::Error::other)?;
    diagnostic.insert(
        "target_candidates_generated".into(),
        json!(
            before
                .checked_add(work)
                .ok_or_else(|| malformed("resolved target work exhausted"))?
        ),
    );
    owner["zones"]["graveyard"]
        .as_array_mut()
        .ok_or_else(|| malformed("resolved spell graveyard membership"))?
        .push(json!(legacy.object_id));

    let mut history: Value = raw_member(verified, "turn_history")?;
    history["events"].as_array_mut().ok_or_else(|| malformed("resolved turn history"))?.extend([
        json!({"actor":null,"amount":actual.amount,"kind":"player_lost_life","object_incarnation":null,
            "target":target,"target_kind":"player","target_object_incarnation":null,"types":[]}),
        json!({"actor":actor,"amount":actual.amount,"kind":"player_damaged","object_incarnation":previous_logical,
            "target":target,"target_kind":"player","target_object_incarnation":null,"types":types}),
        json!({"actor":actor,"amount":0,"kind":"card_arrived_graveyard","object_incarnation":arrival_logical,
            "origin":"stack","target":null,"target_kind":null,"target_object_incarnation":null,"types":types}),
    ]);
    let mut ledger: Value = raw_member(verified, "spell_resolution_name_ledger")?;
    let names = ledger["history"]["names_by_controller"]
        .as_object_mut()
        .ok_or_else(|| malformed("resolved spell name history"))?;
    let names = names
        .entry(actor.clone())
        .or_insert_with(|| json!([]))
        .as_array_mut()
        .ok_or_else(|| malformed("resolved spell names for controller"))?;
    if !names
        .iter()
        .any(|name| name.as_str() == Some(definition.name.as_str()))
    {
        names.push(json!(definition.name));
        names.sort_by(|left, right| left.as_str().cmp(&right.as_str()));
    }
    let phase: String = raw_member(verified, "phase")?;
    let step: String = raw_member(verified, "step")?;
    let mut visibility = audience;
    visibility.extend(["arbiter", "analyst", "spectator"]);
    let colors = ManaColor::ALL
        .into_iter()
        .filter(|color| actual.damage_source.colors.contains(*color))
        .map(mana_symbol)
        .collect::<Vec<_>>();
    let damage_event = [
        ("amount", json!(actual.amount)),
        ("applied_effects", json!([])),
        ("assigned_amount", json!(actual.amount)),
        ("card", json!(legacy.public_ref)),
        ("combat", json!(false)),
        ("damage_step", Value::Null),
        ("first_strike_step", json!(false)),
        ("player", json!(target)),
        ("prevented_amount", json!(0)),
        ("source", json!(legacy.public_ref)),
        ("source_colors", json!(colors)),
        ("source_commander_designation_id", Value::Null),
        ("source_controller", json!(actor)),
        (
            "source_identity_key",
            json!(format!("{previous_logical}|stack")),
        ),
        ("source_is_commander", json!(false)),
        ("source_keywords", json!([])),
        ("source_logical_object_id", json!(previous_logical)),
        ("source_object_id", json!(legacy.object_id)),
        ("source_oracle_id", json!(definition.id)),
        ("source_owner", json!(actor)),
        ("source_subtypes", json!(definition.subtypes)),
        ("source_supertypes", json!([])),
        ("source_toxic_value", json!(0)),
        ("source_types", json!(types)),
        ("source_zone", json!("stack")),
        ("target", json!(target)),
        ("target_controller", json!(target)),
        ("target_kind", json!("player")),
        ("target_logical_object_id", Value::Null),
        ("target_object_id", Value::Null),
        ("target_subtypes", json!([])),
        ("target_types", json!([])),
        ("unpreventable", json!(false)),
    ]
    .into_iter()
    .map(|(name, value)| (name.to_owned(), value))
    .collect::<Map<_, _>>();
    let details = json!({"amount":actual.amount,"applied_effects":[],"assigned_amount":actual.amount,
        "prevented_amount":0,"reason":definition.name,"source":legacy.public_ref,"target":target,
        "damage_event":damage_event});
    let damage = json!({
        "id":event_sequence.checked_sub(1).ok_or_else(|| malformed("resolved event sequence"))?,
        "revision":revision,"turn":state.turn_sequence(),"phase":phase,"step":step,"active_player":active,
        "actor":actor,"changed_objects":[],"changed_players":[target],"code":"effect.damage","importance":2,
        "visibility":visibility,"details":details,
    });
    let resolve = json!({
        "id":event_sequence,"revision":revision,"turn":state.turn_sequence(),"phase":phase,"step":step,"active_player":active,
        "actor":actor,"changed_objects":[],"changed_players":[actor],"code":"stack.resolve","importance":2,
        "visibility":visibility,"summary":format!("Resolved {stack_ref} {}.", definition.name),
        "details":{"destination":"graveyard","effects":[{"amount":actual.amount,"op":"damage","source":"$source","target":"$target.0"}],"note":"","stack":stack_ref}
    });
    Ok(ResolutionProjection {
        cards,
        history,
        ledger,
        stack,
        events: [damage, resolve],
        timestamp: card.timestamp,
        program: ResolvedProgram {
            card: definition.id.clone(),
            ability: program.id.clone(),
            amount: actual.amount,
        },
    })
}

pub(super) struct CombatProjection {
    combat: Value,
    history: Value,
    pub sequence: u64,
}

impl CombatProjection {
    pub(super) fn apply(&self, draft: &mut CheckpointDraft<'_>) -> io::Result<()> {
        draft.set("combat", &self.combat)?;
        draft.set("turn_history", &self.history)
    }
}

pub(super) fn encode_combat_entry(
    verified: &VerifiedCheckpoint,
    state: &State,
) -> io::Result<CombatProjection> {
    let old_players: Value = raw_member(verified, "players")?;
    for player in state.players() {
        if player.mana != [0; 6]
            || old_players[&player.label]["mana_pool"]
                .as_object()
                .is_none_or(|pool| pool.values().any(|amount| amount.as_u64() != Some(0)))
        {
            return Err(unsupported(
                "legacy combat entry with an unconverted mana expiry",
            ));
        }
    }
    let refs: std::collections::BTreeMap<String, u64> = raw_member(verified, "ref_counters")?;
    let sequence = refs
        .get("CD")
        .copied()
        .unwrap_or_default()
        .checked_add(1)
        .ok_or_else(|| malformed("combat sequence exhausted"))?;
    let mut combat: Value = raw_member(verified, "combat")?;
    let defenders = scheduler::apnap_order(state)
        .into_iter()
        .filter(|seat| *seat != state.active_player())
        .map(|seat| {
            state
                .player(seat)
                .map(|player| player.label.as_str())
                .map_err(io::Error::other)
        })
        .collect::<io::Result<Vec<_>>>()?;
    combat["damage_sequence_id"] = json!(format!("CD{sequence}"));
    combat["defending_players"] = json!(defenders);
    let mut history: Value = raw_member(verified, "turn_history")?;
    if history["first_combat_progress"] != "pending" || history["combat_phases_begun"] != 0 {
        return Err(unsupported(
            "legacy combat entry beyond the first ordinary combat phase",
        ));
    }
    history["first_combat_progress"] = json!("beginning_combat");
    history["combat_phases_begun"] = json!(1);
    Ok(CombatProjection {
        combat,
        history,
        sequence,
    })
}
