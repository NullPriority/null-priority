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
    let mut object_aims = Vec::new();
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
                // AttackRecipient already distinguishes Planeswalker and Battle
                // roles via AttackedPermanentKind, so emit both separate typed
                // choices deterministically (Planeswalker before Battle).
                object_aims.push(AttackedObject {
                    permanent: AttackedPermanent {
                        object: card.reference(),
                        kind,
                    },
                    defending_player,
                });
            }
        }
    }
    object_aims.sort_by_key(|aim| (aim.permanent.object, aim.permanent.kind));
    aims.extend(object_aims.into_iter().map(AttackRecipient::Object));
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::entry::IntrinsicCounterType;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, CounterKind, EntryRule, ManaColor, ManaCost,
        fixture_ability, fixture_catalog_v6_with_tokens,
    };
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);
    const C: SeatId = SeatId(2);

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

    fn permanent_def(id: &str, card_types: Vec<CardType>) -> CardDefinition {
        let pin = "1".repeat(64);
        let uuid = test_uuid(id);
        let mut abilities = vec![fixture_ability(
            format!("{uuid}:spell"),
            AbilityKind::Spell,
            vec![],
            vec![],
        )];
        if card_types.contains(&CardType::Battle) {
            abilities.push(fixture_ability(
                format!("{uuid}:entry:defense"),
                AbilityKind::Entry {
                    rule: EntryRule::IntrinsicCounter {
                        counter: CounterKind::Defense,
                        amount: 3,
                        required_type: Some(IntrinsicCounterType::Battle),
                    },
                },
                vec![],
                vec![],
            ));
        } else if card_types.contains(&CardType::Planeswalker) {
            abilities.push(fixture_ability(
                format!("{uuid}:entry:loyalty"),
                AbilityKind::Entry {
                    rule: EntryRule::IntrinsicCounter {
                        counter: CounterKind::Loyalty,
                        amount: 3,
                        required_type: Some(IntrinsicCounterType::Planeswalker),
                    },
                },
                vec![],
                vec![],
            ));
        }
        CardDefinition {
            id: uuid.clone(),
            name: id.into(),
            card_types,
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities,
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
        }
    }

    #[test]
    fn battle_protector_aims_and_revalidation_enforce_cr310() {
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                permanent_def("siege_b", vec![CardType::Battle]),
                permanent_def("siege_a", vec![CardType::Battle]),
                permanent_def("unprotected", vec![CardType::Battle]),
                permanent_def("dual", vec![CardType::Planeswalker, CardType::Battle]),
            ],
            vec![],
        )
        .unwrap();
        let fixture = Fixture {
            game_id: "battle-aims-tests".into(),
            seed: 1,
            first_player: A,
            config: GameConfig::default(),
            players: vec![
                FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 },
                FixturePlayer { label: "C".into(), life: 40 },
            ],
            cards: vec![
                FixtureCard {
                    definition: test_uuid("siege_b"),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("siege_a"),
                    owner: B,
                    controller: B,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("unprotected"),
                    owner: B,
                    controller: B,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("dual"),
                    owner: B,
                    controller: B,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        };
        let mut state = State::from_fixture(&catalog, fixture).unwrap();
        let find = |state: &State, def: &str| {
            let uuid = test_uuid(def);
            state
                .battlefield()
                .find(|card| card.definition == uuid)
                .unwrap()
                .reference()
        };
        let siege_b = find(&state, "siege_b");
        let siege_a = find(&state, "siege_a");
        let dual = find(&state, "dual");
        state.object_mut(siege_b).unwrap().battle_protector = Some(B);
        state.object_mut(siege_a).unwrap().battle_protector = Some(A);
        state.object_mut(dual).unwrap().battle_protector = Some(C);

        let aims = candidates(&CharacteristicRead::new(&state, &catalog), A).unwrap();
        let expected_siege = AttackedObject {
            permanent: AttackedPermanent {
                object: siege_b,
                kind: AttackedPermanentKind::Battle,
            },
            defending_player: B,
        };
        let expected_dual_pw = AttackedObject {
            permanent: AttackedPermanent {
                object: dual,
                kind: AttackedPermanentKind::Planeswalker,
            },
            defending_player: B,
        };
        let expected_dual_battle = AttackedObject {
            permanent: AttackedPermanent {
                object: dual,
                kind: AttackedPermanentKind::Battle,
            },
            defending_player: C,
        };
        assert_eq!(
            aims,
            vec![
                AttackRecipient::Player(B),
                AttackRecipient::Player(C),
                AttackRecipient::Object(expected_siege),
                AttackRecipient::Object(expected_dual_pw),
                AttackRecipient::Object(expected_dual_battle),
            ]
        );
        assert!(object_aim_is_current(&state, &catalog, expected_siege).unwrap());
        // Protector change invalidates the previous Battle aim.
        state.object_mut(siege_b).unwrap().battle_protector = Some(C);
        assert!(!object_aim_is_current(&state, &catalog, expected_siege).unwrap());
    }
}
