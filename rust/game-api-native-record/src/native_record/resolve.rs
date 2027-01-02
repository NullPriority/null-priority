//! Verified projection inputs from a committed ordinary native pass.

#[allow(unused_imports)] use _np_rules_native::game::events::SourceColorsExt;
#[allow(unused_imports)] use _np_rules_native::game::state::{CardExt, CardLegacyExt, StateExt, StateManaExt, GameConfigExt, StateGoadExt, StateLinksExt, StatePureExt, StateGoadPureExt, StateLinksPureExt, StateManaPureExt };
use std::io;

use serde_json::{Map, Value, json};

use _np_rules_native::game::{
    artifacts::{CardType, Catalog, ManaColor, Operation, TargetRequirement},
    effects::resolution_target_count,
    events::{DamageSource, DamageTarget, EventKind},
    scheduler::{self, ProgramRef, SchedulerEvent, StackKind, Step, TurnState},
    state::{ObjectRef, SeatId, StackId, State, Zone},
    wire::{Target, Transition},
};

use super::{
    bump_stat_counter, cast::cast_types, malformed, mana_symbol, provenance::ResolvedProgram,
    raw_member, read_player_row_mut, require_live_seat_label, require_not_eliminated_label,
    unsupported, verify_card_row_occurrence, verify_ordinary_card_invariants,
};
use crate::{
    CheckpointDraft, VerifiedCheckpoint,
    native_record_state::{
        EVENT_OBSERVERS, bump_u64, logical_object_id, phase_step, player_label, player_labels,
        require_empty_mana_pool,
    },
};

/// Identify unsupported resolution side-effect events explicitly (e.g. Ward /
/// optional mana payment, face-down Manifest, activation life payment,
/// allocated/redirected damage) so the ordinary fixed-damage writer never
/// collapses them into a generic error.
pub(super) fn unsupported_resolution_event_reason(kind: &EventKind) -> Option<&'static str> {
    match kind {
        EventKind::ResolutionManaPaid { .. } => {
            Some("resolution with Ward or optional mana payment")
        }
        EventKind::ObjectManifested { .. } => {
            Some("resolution manifesting a face-down permanent")
        }
        EventKind::ActivationLifePaid { .. } => {
            Some("resolution with activation life payment")
        }
        EventKind::EffectDiscarded { .. } => {
            Some("resolution discarding cards (requires discard_actor/madness redirect handling)")
        }
        EventKind::FaceUpExiled { .. } => {
            Some("resolution exiling cards with cast/play permission (Madness/Warp/Plot/Foretell/Suspend/Rebound)")
        }
        EventKind::CounterPlaced { counter, .. } if counter == "lore" => {
            Some("resolution placing Saga lore counters (chapter progression)")
        }
        EventKind::AttackerBecameBlocked { .. } => Some("effect making a creature blocked"),
        EventKind::CreatureKept { .. } => Some("APNAP keep by total creature power"),
        EventKind::PermanentGoaded { .. } => Some("resolution goading a permanent"),
        EventKind::Mutated { .. } => Some("resolution mutating a permanent"),
        EventKind::ClassLevelChanged { .. } => Some("resolution advancing a Class permanent's level"),
        EventKind::PermanentPhased { .. } => Some("resolution phasing a permanent"),
        EventKind::ControlChanged { .. } => Some("resolution changing permanent control"),
        EventKind::SoulbondPaired { .. } => Some("resolution pairing soulbond creatures"),
        EventKind::TokensCreated { .. } => Some("resolution creating tokens or copied tokens"),
        EventKind::Damage {
            assigned_target: Some(_),
            ..
        } => Some("resolution with allocated or redirected damage"),
        _ => None,
    }
}

/// Returns true when a target requirement spans dual-role permanent/player
/// targets (`PermanentOrPlayer`, `OpponentPlayer`, `ObjectAlternatives`).
pub(super) fn is_dual_role_requirement(requirement: &TargetRequirement) -> bool {
    matches!(
        requirement,
        TargetRequirement::PermanentOrPlayer
            | TargetRequirement::OpponentPlayer
            | TargetRequirement::ObjectAlternatives { .. }
    )
}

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
        if let Some(reason) = work
            .iter()
            .find_map(|event| unsupported_resolution_event_reason(&event.kind))
        {
            return Err(unsupported(reason));
        }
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
    verify_ordinary_card_invariants(state, actual.arrival, "resolved legacy source")?;
    let card = state.object(actual.arrival).map_err(io::Error::other)?;
    let legacy = card
        .legacy_identity()
        .ok_or_else(|| malformed("resolved physical source identity"))?;
    let definition = catalog
        .card(&card.definition)
        .ok_or_else(|| malformed("resolved card definition"))?;
    if definition.has_type(CardType::Kindred) {
        return Err(unsupported(
            "legacy resolution does not admit CardType::Kindred",
        ));
    }
    if definition.world {
        return Err(unsupported(
            "legacy resolution does not admit World supertype",
        ));
    }
    if definition.snow {
        return Err(unsupported(
            "legacy resolution does not admit Snow supertype",
        ));
    }
    if card.commander.is_some() {
        return Err(unsupported(
            "legacy resolution does not admit commander spell source",
        ));
    }
    if definition.subtypes.iter().any(|subtype| subtype == "Saga") {
        return Err(unsupported(
            "legacy resolution does not admit Saga chapter spells",
        ));
    }
    let program = definition
        .spell_ability()
        .ok_or_else(|| malformed("resolved card operation"))?;
    if program.mode_count.is_some_and(|count| count > 1) || program.modes.len() > 1 {
        return Err(unsupported("legacy resolution does not admit modal mode_count > 1"));
    }
    if program.targets.iter().any(is_dual_role_requirement) {
        return Err(unsupported(
            "legacy resolution does not admit dual-role Planeswalker/Battle/alternative targets",
        ));
    }
    let [Operation::Damage { amount, target: 0 }] = program.instructions.as_slice() else {
        return Err(unsupported(
            "legacy resolution is limited to the checked ordinary damage effect",
        ));
    };
    if *amount != actual.amount
        || actual.program.card != definition.id
        || actual.program.ability.as_ref() != Some(&program.id)
        || definition.legendary
        || actual.damage_source.keywords != Default::default()
    {
        return Err(unsupported(
            "legacy resolution has unconverted source or damage characteristics",
        ));
    }
    if let Some(keyword) = definition.keywords.first() {
        return Err(unsupported(&format!(
            "legacy resolution does not admit keyword {}",
            keyword.label()
        )));
    }
    let types = cast_types(&definition.card_types)?;
    let actor = require_live_seat_label(state, actual.controller, "resolved controller eliminated")?;
    let target = require_live_seat_label(state, actual.target, "resolved target eliminated")?;
    require_not_eliminated_label(verified, actor, "resolved controller in eliminated_players")?;
    require_not_eliminated_label(verified, target, "resolved target in eliminated_players")?;
    let target_player = state.player(actual.target).map_err(io::Error::other)?;
    let active = player_label(state, state.active_player())?;
    let mut stack = prior_stack.to_vec();
    let stack_ref = format!("S{}", actual.stack.0);
    let popped = stack
        .pop()
        .ok_or_else(|| malformed("legacy committed stack removal"))?;
    if popped["ref"] != stack_ref
        || popped["card_object_id"] != legacy.object_id
        || popped["controller"] != actor
    {
        return Err(malformed(
            "legacy resolution no longer binds its pre-action top",
        ));
    }
    let previous_logical = logical_object_id(&legacy.object_id, actual.spell.incarnation);
    let arrival_logical = logical_object_id(&legacy.object_id, actual.arrival.incarnation);
    let mut cards: Map<String, Value> = raw_member(verified, "cards")?;
    let row = cards
        .get_mut(&legacy.object_id)
        .ok_or_else(|| malformed("resolved legacy card row"))?;
    verify_card_row_occurrence(
        row,
        "stack",
        actual.spell.incarnation,
        None,
        "legacy resolution card is no longer in the verified stack occurrence",
    )?;
    let audience = player_labels(state);
    row["known_to"] = json!(audience);
    row["revealed_to"] = json!(audience);
    row["zone"] = json!("graveyard");
    row["zone_change_counter"] = json!(actual.arrival.incarnation);
    row["zone_timestamp"] = json!(card.timestamp);
    read_player_row_mut(players, target, "resolved damage affected no verified seat")?["life"] =
        json!(target_player.life);
    let owner = read_player_row_mut(players, actor, "resolved spell owner missing")?;
    let diagnostic = owner["stats"]["decision_optimization"]
        .as_object_mut()
        .ok_or_else(|| malformed("resolved target diagnostics"))?;
    let work = u64::try_from(actual.candidate_count).map_err(io::Error::other)?;
    bump_stat_counter(
        diagnostic,
        "target_candidates_generated",
        work,
        "resolved target work exhausted",
    )?;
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
        .entry(actor.to_owned())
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
    let (phase, step) = phase_step(verified)?;
    let mut visibility = audience;
    visibility.extend(EVENT_OBSERVERS);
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
    let old_players: Map<String, Value> = raw_member(verified, "players")?;
    for player in state.players() {
        let row = old_players
            .get(&player.label)
            .ok_or_else(|| malformed("combat entry player"))?;
        if player.mana != [0; 6]
            || require_empty_mana_pool(&row["mana_pool"], "combat entry mana pool").is_err()
        {
            return Err(unsupported(
                "legacy combat entry with an unconverted mana expiry",
            ));
        }
    }
    let refs: std::collections::BTreeMap<String, u64> = raw_member(verified, "ref_counters")?;
    let sequence = bump_u64(
        refs.get("CD").copied().unwrap_or_default(),
        1,
        "combat sequence exhausted",
    )?;
    let mut combat: Value = raw_member(verified, "combat")?;
    let defenders = scheduler::apnap_order(state)
        .into_iter()
        .filter(|seat| *seat != state.active_player())
        .map(|seat| player_label(state, seat))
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

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::state::ObjectId;

    #[test]
    fn resolution_event_guards_distinguish_ward_manifest_and_discard() {
        let ward = EventKind::ResolutionManaPaid {
            stack: StackId(1),
            payer: SeatId(0),
            spent: [0, 0, 0, 0, 0, 2],
            target_spell: None,
        };
        assert!(unsupported_resolution_event_reason(&ward)
            .unwrap()
            .contains("Ward"));

        let manifested = EventKind::ObjectManifested {
            object: ObjectRef {
                id: ObjectId(3),
                incarnation: 1,
            },
            controller: SeatId(0),
        };
        assert!(unsupported_resolution_event_reason(&manifested)
            .unwrap()
            .contains("face-down"));

        let life = EventKind::ActivationLifePaid {
            seat: SeatId(0),
            source: ObjectRef {
                id: ObjectId(4),
                incarnation: 1,
            },
            ability: "card:act".into(),
            amount: 2,
        };
        assert!(unsupported_resolution_event_reason(&life)
            .unwrap()
            .contains("life payment"));

        let redirected = EventKind::Damage {
            source: DamageSource {
                object: Some(ObjectRef {
                    id: ObjectId(5),
                    incarnation: 1,
                }),
                controller: SeatId(0),
                keywords: Default::default(),
                colors: Default::default(),
                protection_creature: None,
            },
            target: DamageTarget::Player(SeatId(1)),
            attempted: 3,
            dealt: 3,
            combat: false,
            assigned_target: Some(DamageTarget::Player(SeatId(0))),
            combat_source: None,
            affected: Some(SeatId(1)),
            equipment: Vec::new(),
        };
        assert!(unsupported_resolution_event_reason(&redirected)
            .unwrap()
            .contains("allocated"));

        let discard = EventKind::EffectDiscarded {
            actor: SeatId(1),
            owner: SeatId(0),
            members: Vec::new(),
        };
        assert!(unsupported_resolution_event_reason(&discard)
            .unwrap()
            .contains("discard_actor"));

        let lore = EventKind::CounterPlaced {
            subject: ObjectRef {
                id: ObjectId(6),
                incarnation: 1,
            },
            counter: "lore".into(),
            amount: 1,
            actor: None,
            was_creature: None,
            recipient_controller: None,
        };
        assert!(unsupported_resolution_event_reason(&lore)
            .unwrap()
            .contains("Saga"));

        let exile_perm = EventKind::FaceUpExiled {
            actor: SeatId(0),
            price: _np_rules_native::game::state::PermittedPlayPrice::Printed,
            issued_own_turn: 1,
            duration: _np_rules_native::game::state::PlayPermissionDuration::WhileForetold,
            issued_turn: Some(1),
            contents: Vec::new(),
        };
        assert!(unsupported_resolution_event_reason(&exile_perm)
            .unwrap()
            .contains("Foretell"));

        let goad = EventKind::PermanentGoaded {
            permanent: ObjectRef {
                id: ObjectId(7),
                incarnation: 1,
            },
            goader: SeatId(0),
            expiry: _np_rules_native::game::state::GoadExpiry::NextTurn { turns_begun: 1 },
        };
        assert!(unsupported_resolution_event_reason(&goad)
            .unwrap()
            .contains("goading"));
    }

    #[test]
    fn dual_role_target_requirement_classifier_matches_planeswalker_and_battle() {
        assert!(is_dual_role_requirement(&TargetRequirement::PermanentOrPlayer));
        assert!(is_dual_role_requirement(&TargetRequirement::OpponentPlayer));
        assert!(is_dual_role_requirement(&TargetRequirement::ObjectAlternatives {
            predicates: Vec::new(),
        }));
        assert!(!is_dual_role_requirement(&TargetRequirement::AnyTarget));
        assert!(!is_dual_role_requirement(&TargetRequirement::Player));
    }
}
