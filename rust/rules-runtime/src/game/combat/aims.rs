//! Declared attack aims and their independent current recipients.

use super::{Attack, AttackAssignment, CombatError, CombatEvent, invalid_state};
use crate::game::events::{self, EventId, EventKind};
use crate::game::scheduler::{Step, turn};
use crate::game::artifacts::{CardType, Catalog};
use crate::game::events::DamageTarget;
use crate::game::layers::CharacteristicRead;
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::Target;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttackedPermanentKind {
    Planeswalker,
    Battle,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AttackedPermanent {
    pub object: ObjectRef,
    pub kind: AttackedPermanentKind,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AttackedObject {
    pub permanent: AttackedPermanent,
    pub defending_player: SeatId,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", content = "value")]
pub enum AttackRecipient {
    Player(SeatId),
    Object(AttackedObject),
}

impl AttackRecipient {
    pub fn defending_player(self) -> SeatId {
        match self {
            Self::Player(seat) => seat,
            Self::Object(object) => object.defending_player,
        }
    }

    pub(crate) fn target(self) -> Target {
        match self {
            Self::Player(seat) => Target::Player { seat },
            Self::Object(object) => Target::Object {
                object: object.permanent.object,
            },
        }
    }

    /// Convert the typed aim after the caller has revalidated its current exact recipient.
    pub fn damage_target(self) -> DamageTarget {
        match self {
            Self::Player(seat) => DamageTarget::Player(seat),
            Self::Object(object) => DamageTarget::Object(object.permanent.object),
        }
    }
}

impl AttackAssignment {
    pub fn recipient(self) -> AttackRecipient {
        self.permanent
            .map_or(AttackRecipient::Player(self.defender), |permanent| {
                AttackRecipient::Object(AttackedObject {
                    permanent,
                    defending_player: self.defender,
                })
            })
    }

    pub(super) fn for_recipient(attacker: ObjectRef, recipient: AttackRecipient) -> Self {
        Self {
            attacker,
            defender: recipient.defending_player(),
            permanent: match recipient {
                AttackRecipient::Player(_) => None,
                AttackRecipient::Object(object) => Some(object.permanent),
            },
        }
    }
}

pub(super) fn candidates(
    read: &CharacteristicRead<'_>,
    actor: SeatId,
) -> Result<Vec<AttackRecipient>, CombatError> {
    let state = read.state();
    let mut aims: Vec<_> = state
        .live_seats()
        .filter(|seat| *seat != actor)
        .map(AttackRecipient::Player)
        .collect();
    for card in state.battlefield().filter(|card| !card.phased_out) {
        if card.controller == actor && card.battle_protector.is_none() {
            continue;
        }
        let Some(facts) = read.current(card.reference())? else {
            continue;
        };
        for (kind, seat) in [
            (
                AttackedPermanentKind::Planeswalker,
                facts
                    .has_type(CardType::Planeswalker)
                    .then_some(card.controller),
            ),
            (
                AttackedPermanentKind::Battle,
                card.battle_protector
                    .filter(|_| facts.has_type(CardType::Battle)),
            ),
        ] {
            if let Some(defending_player) = seat.filter(|seat| {
                *seat != actor && state.player(*seat).is_ok_and(|player| player.in_game)
            }) {
                if aims.last().is_some_and(|aim| {
                    matches!(aim, AttackRecipient::Object(prior) if prior.permanent.object == card.reference())
                }) {
                    return Err(CombatError::new(
                        crate::game::wire::ErrorCode::UnsupportedCapability,
                        "One attack object has two eligible roles requiring separate typed choices",
                    ));
                }
                aims.push(AttackRecipient::Object(AttackedObject {
                    permanent: AttackedPermanent {
                        object: card.reference(),
                        kind,
                    },
                    defending_player,
                }));
            }
        }
    }
    Ok(aims)
}

pub(super) fn object_aim_is_current(
    state: &State,
    catalog: &Catalog,
    aim: AttackedObject,
) -> Result<bool, CombatError> {
    if !state
        .player(aim.defending_player)
        .is_ok_and(|player| player.in_game)
    {
        return Ok(false);
    }
    let Ok(card) = state.object(aim.permanent.object) else {
        return Ok(false);
    };
    if card.zone != Zone::Battlefield || card.phased_out {
        return Ok(false);
    }
    let required = match aim.permanent.kind {
        AttackedPermanentKind::Planeswalker if card.controller == aim.defending_player => {
            CardType::Planeswalker
        }
        AttackedPermanentKind::Battle if card.battle_protector == Some(aim.defending_player) => {
            CardType::Battle
        }
        _ => return Ok(false),
    };
    Ok(
        crate::game::layers::current_characteristics(state, catalog, aim.permanent.object)?
            .is_some_and(|facts| facts.has_type(required)),
    )
}

/// Read by Actions before paying a return-cost, then bound to that exact
/// committed departure. The live object's subsequent zone is independent.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PaidUnblockedDeparture {
    pub attacker: ObjectRef,
    pub combat: EventId,
    pub aim: AttackRecipient,
    pub cause: EventId,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum EntryAim {
    Chosen(AttackRecipient),
    FromPaidAttacker(PaidUnblockedDeparture),
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct EnteringAttack {
    pub controller: SeatId,
    pub arrival: ObjectRef,
    pub arrival_event: EventId,
    pub combat: EventId,
    pub aim: EntryAim,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CheckedEnteringAttack {
    pub assignment: AttackAssignment,
    pub arrival_event: EventId,
    pub recipient_removed: bool,
}

/// The caller supplies a binding checked against the in-flight instruction and
/// actual committed cause/cost descriptor. This function owns combat membership.
pub fn prepare_attacking_entry(
    state: &State,
    catalog: &Catalog,
    input: EnteringAttack,
) -> Result<Option<CheckedEnteringAttack>, CombatError> {
    if state.combat.beginning != Some(input.combat)
        || state.combat.attacking_player != Some(input.controller)
        || !matches!(
            turn(state).step,
            Step::BeginningCombat
                | Step::DeclareAttackers
                | Step::DeclareBlockers
                | Step::CombatDamage
                | Step::EndCombat
        )
    {
        return Err(invalid_state(
            "Entering attack no longer belongs to the actual combat",
        ));
    }
    let arrived = state.object(input.arrival)?;
    if arrived.zone != Zone::Battlefield
        || arrived.controller != input.controller
        || arrived.phased_out
        || !arrived.tapped
    {
        return Ok(None);
    }
    if !matches!(
        events::event_at(state, input.arrival_event).map(|event| &event.kind),
        Some(EventKind::ZoneChanged { origin, to: Some(object), destination: Zone::Battlefield, .. })
            if *origin != Zone::Battlefield && *object == input.arrival
    ) || input.arrival_event <= input.combat
        || state.combat.is_attacking(input.arrival)
    {
        return Err(invalid_state(
            "Entering attack does not bind a distinct committed battlefield arrival",
        ));
    }
    if crate::game::layers::effective_creature(state, catalog, input.arrival)?.is_none() {
        return Ok(None);
    }
    let aim = match input.aim {
        EntryAim::Chosen(aim) => aim,
        EntryAim::FromPaidAttacker(departure) => {
            if departure.combat != input.combat || departure.cause >= input.arrival_event {
                return Err(invalid_state(
                    "Entering attacker retained a different paid combat",
                ));
            }
            // The exact paid cost has already validated the unblocked
            // original plus its owner-hand movement. No current re-nomination.
            departure.aim
        }
    };
    if aim.defending_player() == input.controller {
        return Err(invalid_state(
            "Entering attack cannot aim at its own defending side",
        ));
    }
    let live = match aim {
        AttackRecipient::Player(seat) => state.player(seat).is_ok_and(|player| player.in_game),
        AttackRecipient::Object(object) => {
            object_aim_is_current(state, catalog, object)?
        }
    };
    if !live && matches!(input.aim, EntryAim::Chosen(_)) {
        return Err(invalid_state(
            "A new attacking entry must choose a legal current aim",
        ));
    }
    Ok(Some(CheckedEnteringAttack {
        assignment: AttackAssignment::for_recipient(input.arrival, aim),
        arrival_event: input.arrival_event,
        recipient_removed: !live,
    }))
}

/// Consume an actual checked battlefield arrival into the one combat graph.
/// Entering as an attacker does not create a Declare Attackers occurrence.
pub fn commit_attacking_entry(
    state: &mut State,
    catalog: &Catalog,
    input: EnteringAttack,
) -> Result<Option<EventId>, CombatError> {
    let Some(checked) = prepare_attacking_entry(state, catalog, input)? else {
        return Ok(None);
    };
    let publication = state.rules_profile().combat_modes().attacking_entry;
    let receipt = events::emit_caused(
        state,
        checked.arrival_event,
        EventKind::Combat(CombatEvent::EnteredAttacking {
            assignment: checked.assignment,
            arrival: checked.arrival_event,
            publication,
        }),
    )?;
    if matches!(input.aim, EntryAim::FromPaidAttacker(_))
        && state.rules_profile().combat_modes().ninjutsu_bands == super::rule_modes::NinjutsuBandRetention::Clear
        && !state.combat.attack_bands.is_empty()
    {
        events::emit_caused(
            state,
            receipt,
            EventKind::Combat(CombatEvent::AttackBandsCleared { entry: receipt }),
        )?;
        state.combat.attack_bands.clear();
    }
    state.combat.attacks.push(Attack {
        assignment: checked.assignment,
        was_blocked: false,
        recipient_removed: checked.recipient_removed,
        entry_receipt: Some(receipt),
    });
    state.combat.attacks.sort_by_key(|row| row.assignment.attacker);
    state.combat.had_attackers = true;
    Ok(Some(receipt))
}
