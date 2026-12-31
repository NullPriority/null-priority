//! Exact phasing plans. State commits the batch and Events publishes the result.

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};

use super::continuity::battlefield_control_continues;
use super::facts::battlefield_card;
use super::{CharacteristicRead, SourceContinuitySnapshot};
use crate::game::artifacts::{Catalog, Keyword};
use crate::game::rules_profile::{MarkerPresence, RulesEdition};
use crate::game::state::{AttachmentTarget, Card, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode};

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LayersRuleModes {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub phasing: Option<PhasingLifecycle>,
}

impl LayersRuleModes {
    pub const fn established() -> Self {
        Self { phasing: None }
    }

    pub const fn current() -> Self {
        Self {
            phasing: Some(PhasingLifecycle::PreparedPhaseIn),
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PhasingLifecycle {
    Original,
    TriggerObservers,
    PreparedPhaseIn,
}

impl PhasingLifecycle {
    pub fn from_marker(presence: MarkerPresence) -> Result<Option<Self>, Error> {
        match presence {
            MarkerPresence::Absent | MarkerPresence::Null => Ok(None),
            MarkerPresence::Version(1) => Ok(Some(Self::Original)),
            MarkerPresence::Version(2) => Ok(Some(Self::TriggerObservers)),
            MarkerPresence::Version(3) => Ok(Some(Self::PreparedPhaseIn)),
            MarkerPresence::Version(_) => Err(Error::new(ErrorCode::UnsupportedCapability, "unknown phasing lifecycle version")),
        }
    }

    pub fn observes_phasing(self) -> bool {
        !matches!(self, Self::Original)
    }

    pub fn prepares_phase_ins(self) -> bool {
        matches!(self, Self::PreparedPhaseIn)
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Serialize, Eq, PartialEq)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum PhaseReturn {
    Untap,
    FollowHost,
    UntilSourceLeaves { source: ObjectRef, tapped: bool },
    WhileSourceControlled {
        source: ObjectRef,
        controller: SeatId,
        continuity: SourceContinuitySnapshot,
    },
}

impl PhaseReturn {
    const fn returns_on_untap(self) -> bool {
        !matches!(self, Self::FollowHost | Self::UntilSourceLeaves { .. })
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Serialize, Eq, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct PhasingRecord {
    pub return_seat: SeatId,
    pub remembered_attachment: Option<AttachmentTarget>,
    pub return_rule: PhaseReturn,
    pub departed_ready: bool,
}

impl PhasingRecord {
    pub fn validate(self) -> Result<(), Error> {
        if (self.return_rule == PhaseReturn::FollowHost
            && !matches!(self.remembered_attachment, Some(AttachmentTarget::Object(_))))
            || (self.departed_ready && !self.return_rule.returns_on_untap())
        {
            return Err(invalid("phasing return record disagrees with its relation or lifetime"));
        }
        Ok(())
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PhaseStatusUpdate {
    pub object: ObjectRef,
    pub expected: Option<PhasingRecord>,
    pub after: Option<PhasingRecord>,
    pub tap_on_return: bool,
}

/// Active untap processing reads incoming and outgoing eligibility from one board.
pub fn plan_untap_phasing(
    state: &State,
    catalog: &Catalog,
    active: SeatId,
) -> Result<Vec<PhaseStatusUpdate>, Error> {
    if state.rules_profile().edition() == RulesEdition::Established {
        if state.battlefield().any(|card| card.phased_out || card.phasing_record.is_some()) {
            return Err(invalid("active phasing requires the admitted rules edition"));
        }
        return Ok(Vec::new());
    }
    if !state.player(active)?.in_game {
        return Err(invalid("phasing untap seat has left the game"));
    }
    let mut incoming = BTreeSet::new();
    let mut outgoing = Vec::new();
    let read = CharacteristicRead::new(state, catalog);
    for card in state.battlefield() {
        let reference = card.reference();
        if card.phased_out {
            let phase = phased_record(card)?;
            if (phase.return_seat == active || phase.departed_ready)
                && phase.return_rule.returns_on_untap()
                && !control_still_holds(state, phase.return_rule)?
            {
                incoming.insert(reference);
            }
        } else if card.controller == active && read.current(reference)?.is_some_and(|facts| facts.has_keyword(Keyword::Phasing)) {
            outgoing.push(reference);
        }
    }
    let mut updates = return_group(state, incoming, false)?;
    updates.extend(plan_phase_out(state, &outgoing, PhaseReturn::Untap)?);
    updates.sort_by_key(|change| change.object);
    Ok(updates)
}

/// Determine the exact directly targeted and indirectly attached set together.
pub fn plan_phase_out(
    state: &State,
    roots: &[ObjectRef],
    requested: PhaseReturn,
) -> Result<Vec<PhaseStatusUpdate>, Error> {
    if state.rules_profile().edition() == RulesEdition::Established {
        return Err(Error::new(ErrorCode::UnsupportedCapability, "phasing requires the admitted rules edition"));
    }
    let return_rule = match requested {
        PhaseReturn::FollowHost => return Err(invalid("an independent phase-out cannot request an indirect return")),
        PhaseReturn::UntilSourceLeaves { source, .. } if !in_battlefield(state, source) => return Ok(Vec::new()),
        PhaseReturn::WhileSourceControlled { .. } if !control_still_holds(state, requested)? => PhaseReturn::Untap,
        _ => requested,
    };
    let mut outgoing = BTreeMap::new();
    let mut waiting = roots.to_vec();
    while let Some(object) = waiting.pop() {
        if outgoing.contains_key(&object) {
            continue;
        }
        let Some(card) = battlefield_card(state, object)? else {
            continue;
        };
        outgoing.insert(object, card);
        for &child in &card.attachments {
            if state.object(child)?.attached_to != Some(AttachmentTarget::Object(object)) {
                return Err(invalid("phasing link is not reciprocal"));
            }
            waiting.push(child);
        }
    }
    Ok(outgoing
        .iter()
        .map(|(&object, card)| {
            let follows_host = matches!(
                card.attached_to,
                Some(AttachmentTarget::Object(host)) if outgoing.contains_key(&host)
            );
            PhaseStatusUpdate {
                object,
                expected: None,
                after: Some(PhasingRecord {
                    return_seat: card.controller,
                    remembered_attachment: card.attached_to,
                    return_rule: if follows_host {
                        PhaseReturn::FollowHost
                    } else {
                        return_rule
                    },
                    departed_ready: false,
                }),
                tap_on_return: false,
            }
        })
        .collect())
}

/// Independent instructions can end a departure hold without its linked tap.
pub fn plan_phase_in(state: &State, requested: &[ObjectRef]) -> Result<Vec<PhaseStatusUpdate>, Error> {
    let mut roots = BTreeSet::new();
    for &reference in requested {
        let Ok(card) = state.object(reference) else { continue };
        if card.zone != Zone::Battlefield || !card.phased_out {
            continue;
        }
        let record = phased_record(card)?;
        if record.return_rule != PhaseReturn::FollowHost
            && !control_still_holds(state, record.return_rule)?
        {
            roots.insert(reference);
        }
    }
    return_group(state, roots, false)
}

pub fn plan_departure_phase_in(state: &State, departures: &[ObjectRef]) -> Result<Vec<PhaseStatusUpdate>, Error> {
    let departed: BTreeSet<_> = departures.iter().copied().collect();
    let mut roots = BTreeSet::new();
    for card in state.battlefield().filter(|card| card.phased_out) {
        let record = phased_record(card)?;
        if matches!(record.return_rule, PhaseReturn::UntilSourceLeaves { source, .. }
            if departed.contains(&source) && !in_battlefield(state, source))
        {
            roots.insert(card.reference());
        }
    }
    return_group(state, roots, true)
}

/// The scheduler supplies departed seats actually crossed by a normal rotation.
pub fn plan_departed_phasing_ready(state: &State, seats: &[SeatId]) -> Result<Vec<PhaseStatusUpdate>, Error> {
    let mut departed = BTreeSet::new();
    for &seat in seats {
        if state.player(seat)?.in_game {
            return Err(invalid("a live seat cannot release departed phasing returns"));
        }
        departed.insert(seat);
    }
    let mut changes = Vec::new();
    for card in state.battlefield().filter(|card| card.phased_out) {
        let record = phased_record(card)?;
        if departed.contains(&record.return_seat) && !record.departed_ready
            && record.return_rule.returns_on_untap()
        {
            changes.push(PhaseStatusUpdate {
                object: card.reference(),
                expected: Some(record),
                after: Some(PhasingRecord { departed_ready: true, ..record }),
                tap_on_return: false,
            });
        }
    }
    changes.sort_by_key(|change| change.object);
    Ok(changes)
}

fn return_group(
    state: &State,
    roots: BTreeSet<ObjectRef>,
    linked: bool,
) -> Result<Vec<PhaseStatusUpdate>, Error> {
    if roots.is_empty() {
        return Ok(Vec::new());
    }
    let mut children: BTreeMap<ObjectRef, Vec<ObjectRef>> = BTreeMap::new();
    for card in state.battlefield().filter(|card| card.phased_out) {
        let record = phased_record(card)?;
        if record.return_rule == PhaseReturn::FollowHost
            && let Some(AttachmentTarget::Object(host)) = record.remembered_attachment
        {
            children.entry(host).or_default().push(card.reference());
        }
    }
    let mut group = roots.clone();
    let mut pending: Vec<_> = roots.iter().copied().collect();
    while let Some(parent) = pending.pop() {
        for &child in children.get(&parent).into_iter().flatten() {
            if group.insert(child) {
                pending.push(child);
            }
        }
    }
    group.into_iter().map(|object| {
        let record = state.object(object)?.phasing_record
            .ok_or_else(|| invalid("returning object lost its phase record"))?;
        Ok(PhaseStatusUpdate {
            object,
            expected: Some(record),
            after: None,
            tap_on_return: linked && roots.contains(&object)
                && matches!(record.return_rule, PhaseReturn::UntilSourceLeaves { tapped: true, .. }),
        })
    }).collect()
}

fn phased_record(card: &Card) -> Result<PhasingRecord, Error> {
    let record = card
        .phasing_record
        .ok_or_else(|| invalid("phased occurrence lacks its return record"))?;
    record.validate()?;
    Ok(record)
}

fn control_still_holds(state: &State, rule: PhaseReturn) -> Result<bool, Error> {
    let PhaseReturn::WhileSourceControlled { source, controller, continuity } = rule else {
        return Ok(false);
    };
    battlefield_control_continues(
        state,
        source,
        controller,
        continuity,
        "phase hold lacks the source continuity receipt",
    )
}

fn in_battlefield(state: &State, object: ObjectRef) -> bool {
    state.object(object).is_ok_and(|card| card.zone == Zone::Battlefield)
}

fn invalid(detail: &'static str) -> Error {
    Error::new(ErrorCode::InvalidState, detail)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor, ManaCost,
        fixture_ability, fixture_catalog_v6,
    };
    use crate::game::rules_profile::RulesProfile;
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    const CREATURE_ID: &str = "40000000-0000-0000-0000-000000000001";
    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);

    fn phasing_creature_catalog() -> Catalog {
        let pin = "3".repeat(64);
        fixture_catalog_v6(vec![CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: CREATURE_ID.into(),
            name: "Phase Fixture".into(),
            card_types: vec![CardType::Creature],
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: Vec::new(),
            power: Some(2),
            toughness: Some(2),
            keywords: vec![Keyword::Phasing],
            colors: vec![ManaColor::Blue],
            color_identity: vec![ManaColor::Blue],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{CREATURE_ID}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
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

    #[test]
    fn lifecycle_markers_and_record_validation_fail_closed() {
        assert_eq!(PhasingLifecycle::from_marker(MarkerPresence::Absent).unwrap(), None);
        assert_eq!(PhasingLifecycle::from_marker(MarkerPresence::Null).unwrap(), None);
        assert_eq!(
            PhasingLifecycle::from_marker(MarkerPresence::Version(1)).unwrap(),
            Some(PhasingLifecycle::Original)
        );
        assert_eq!(
            PhasingLifecycle::from_marker(MarkerPresence::Version(2)).unwrap(),
            Some(PhasingLifecycle::TriggerObservers)
        );
        assert_eq!(
            PhasingLifecycle::from_marker(MarkerPresence::Version(3)).unwrap(),
            Some(PhasingLifecycle::PreparedPhaseIn)
        );
        assert!(PhasingLifecycle::from_marker(MarkerPresence::Version(4)).is_err());

        let invalid_follow = PhasingRecord {
            return_seat: A,
            remembered_attachment: None,
            return_rule: PhaseReturn::FollowHost,
            departed_ready: false,
        };
        assert!(invalid_follow.validate().is_err());

        let source = ObjectRef {
            id: crate::game::state::ObjectId(1),
            incarnation: 1,
        };
        let invalid_departed = PhasingRecord {
            return_seat: A,
            remembered_attachment: None,
            return_rule: PhaseReturn::UntilSourceLeaves {
                source,
                tapped: true,
            },
            departed_ready: true,
        };
        assert!(invalid_departed.validate().is_err());
    }

    #[test]
    fn phase_out_and_departure_phase_in_round_trip_with_tap_on_return() {
        let catalog = phasing_creature_catalog();
        let make = |owner: SeatId| FixtureCard {
            definition: CREATURE_ID.into(),
            owner,
            controller: owner,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let config = GameConfig {
            rules_profile: RulesProfile::for_catalog_schema(6),
            ..GameConfig::default()
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "phasing-round-trip".into(),
                seed: 5,
                first_player: A,
                config,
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
                cards: vec![make(A), make(B)],
            },
        )
        .unwrap();
        let a_ref = state.card(state.objects_in(A, Zone::Battlefield)[0]).unwrap().reference();
        let b_ref = state.card(state.objects_in(B, Zone::Battlefield)[0]).unwrap().reference();

        let out_plan = plan_phase_out(
            &state,
            &[a_ref],
            PhaseReturn::UntilSourceLeaves {
                source: b_ref,
                tapped: true,
            },
        )
        .unwrap();
        assert_eq!(out_plan.len(), 1);
        assert_eq!(out_plan[0].object, a_ref);
        assert!(out_plan[0].after.is_some());
        state.apply_phase_status_updates(&out_plan).unwrap();
        assert!(state.object(a_ref).unwrap().phased_out);

        // Moving source off the battlefield enables departure phase-in with tap_on_return.
        assert!(plan_departure_phase_in(&state, &[b_ref]).unwrap().is_empty());
        state.move_object(b_ref, Zone::Exile, None).unwrap();
        let return_plan = plan_departure_phase_in(&state, &[b_ref]).unwrap();
        assert_eq!(return_plan.len(), 1);
        assert_eq!(return_plan[0].object, a_ref);
        assert!(return_plan[0].after.is_none());
        assert!(return_plan[0].tap_on_return);
        state.apply_phase_status_updates(&return_plan).unwrap();
        let returned = state.object(a_ref).unwrap();
        assert!(!returned.phased_out);
        assert!(returned.tapped);
    }
}
