//! Current, exact-incarnation soulbond membership.

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use super::continuity::card_control_continues;
use super::facts::battlefield_card;
use super::forms::early_facts;
use super::{CharacteristicRead, SourceContinuitySnapshot};
use crate::game::artifacts::CardType;
use crate::game::state::{Card, ObjectRef, SeatId};
use crate::game::wire::{Error, ErrorCode};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SoulbondMember {
    pub object: ObjectRef,
    pub history: SourceContinuitySnapshot,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SoulbondPair {
    pub id: u64,
    pub controller: SeatId,
    pub first: SoulbondMember,
    pub second: SoulbondMember,
}

impl SoulbondPair {
    pub fn partner(self, object: ObjectRef) -> Option<ObjectRef> {
        if object == self.first.object {
            Some(self.second.object)
        } else if object == self.second.object {
            Some(self.first.object)
        } else {
            None
        }
    }

    pub fn members(self) -> [SoulbondMember; 2] {
        [self.first, self.second]
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PreparedSoulbond {
    pub controller: SeatId,
    pub first: SoulbondMember,
    pub second: SoulbondMember,
}

/// Offer current, exact, non-targeted pair candidates for CR 702.95a.
pub(crate) fn soulbond_candidates(
    read: &CharacteristicRead<'_>,
    source: ObjectRef,
    controller: SeatId,
    entered: Option<ObjectRef>,
) -> Result<Vec<ObjectRef>, Error> {
    if !read.state().player(controller)?.in_game
        || unpaired_member(read, source, controller)?.is_none()
    {
        return Ok(Vec::new());
    }
    if let Some(candidate) = entered {
        if candidate.id != source.id && unpaired_member(read, candidate, controller)?.is_some() {
            return Ok(vec![candidate]);
        }
        return Ok(Vec::new());
    }

    let mut candidates = Vec::new();
    for card in read.state().battlefield() {
        let candidate = card.reference();
        if candidate.id != source.id
            && card.controller == controller
            && unpaired_member(read, candidate, controller)?.is_some()
        {
            candidates.push(candidate);
        }
    }
    candidates.sort();
    Ok(candidates)
}

/// Check the exact objects of an authenticated soulbond choice at commit.
pub(crate) fn prepare_soulbond(
    read: &CharacteristicRead<'_>,
    first: ObjectRef,
    second: ObjectRef,
    controller: SeatId,
) -> Result<PreparedSoulbond, Error> {
    if first.id == second.id || !read.state().player(controller)?.in_game {
        return Err(illegal("soulbond needs an active controller and two distinct creatures"));
    }
    let first = unpaired_member(read, first, controller)?
        .ok_or_else(|| illegal("soulbond source is no longer eligible"))?;
    let second = unpaired_member(read, second, controller)?
        .ok_or_else(|| illegal("soulbond creature is no longer eligible"))?;
    Ok(PreparedSoulbond { controller, first, second })
}

pub(crate) fn live_soulbond_partner(
    read: &CharacteristicRead<'_>,
    object: ObjectRef,
) -> Result<Option<ObjectRef>, Error> {
    for &pair in read.state().soulbond_pairs() {
        let Some(partner) = pair.partner(object) else {
            continue;
        };
        return Ok(pair_is_current(read, pair)?.then_some(partner));
    }
    Ok(None)
}

pub(crate) fn expired_soulbond_pairs(read: &CharacteristicRead<'_>) -> Result<Vec<SoulbondPair>, Error> {
    let mut expired = Vec::new();
    for &pair in read.state().soulbond_pairs() {
        if !pair_is_current(read, pair)? {
            expired.push(pair);
        }
    }
    Ok(expired)
}

pub(crate) fn validate_soulbond_book(read: &CharacteristicRead<'_>) -> Result<(), Error> {
    let mut ids = BTreeSet::new();
    let mut objects = BTreeSet::new();
    for &pair in read.state().soulbond_pairs() {
        if pair.id == 0
            || !ids.insert(pair.id)
            || pair.members().iter().any(|member| !objects.insert(member.object.id))
            || !pair_is_current(read, pair)?
        {
            return Err(Error::new(ErrorCode::InvalidState, "invalid retained soulbond pair"));
        }
    }
    Ok(())
}

fn pair_is_current(read: &CharacteristicRead<'_>, pair: SoulbondPair) -> Result<bool, Error> {
    if !read.state().player(pair.controller)?.in_game {
        return Ok(false);
    }
    for saved in pair.members() {
        let Some(current) = eligible_card(read, saved.object, pair.controller)? else {
            return Ok(false);
        };
        if !card_control_continues(
            current,
            saved.history,
            "retained soulbond member lacks continuity",
        )? {
            return Ok(false);
        }
    }
    Ok(true)
}

fn unpaired_member(
    read: &CharacteristicRead<'_>,
    object: ObjectRef,
    controller: SeatId,
) -> Result<Option<SoulbondMember>, Error> {
    let Some(card) = eligible_card(read, object, controller)? else {
        return Ok(None);
    };
    if live_soulbond_partner(read, object)?.is_some() {
        return Ok(None);
    }
    // Commit starts continuity for a previously untracked eligible occurrence.
    let history = card.source_continuity.unwrap_or_default().snapshot();
    Ok(Some(SoulbondMember { object, history }))
}

fn eligible_card<'a>(
    read: &CharacteristicRead<'a>,
    object: ObjectRef,
    controller: SeatId,
) -> Result<Option<&'a Card>, Error> {
    let Some(card) = battlefield_card(read.state(), object)? else {
        return Ok(None);
    };
    // Creature type is already decided by the canonical early frame. Completing
    // characteristics here would recursively evaluate the pair's own grant.
    if card.controller != controller
        || !early_facts(read.state(), read.catalog(), card)?.has_type(CardType::Creature)
    {
        return Ok(None);
    }
    Ok(Some(card))
}

fn illegal(detail: &'static str) -> Error {
    Error::new(ErrorCode::IllegalAction, detail)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, Catalog, ManaColor, ManaCost, fixture_ability,
        fixture_catalog_v6,
    };
    use crate::game::rules_profile::RulesProfile;
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, State, Zone};

    const CREATURE_ID: &str = "50000000-0000-0000-0000-000000000001";
    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);

    fn soulbond_catalog() -> Catalog {
        let pin = "4".repeat(64);
        fixture_catalog_v6(vec![CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: CREATURE_ID.into(),
            name: "Soulbond Fixture".into(),
            card_types: vec![CardType::Creature],
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: Vec::new(),
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [1, 0, 0, 0, 0, 0],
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
    fn soulbond_candidates_pairing_and_expiry_enforce_exact_incarnations() {
        let catalog = soulbond_catalog();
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
                game_id: "soulbond-test".into(),
                seed: 9,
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
                cards: vec![make(A), make(A), make(A), make(B)],
            },
        )
        .unwrap();
        let a_ids = state.objects_in(A, Zone::Battlefield);
        let first = state.card(a_ids[0]).unwrap().reference();
        let second = state.card(a_ids[1]).unwrap().reference();
        let third = state.card(a_ids[2]).unwrap().reference();
        let opponent = state.card(state.objects_in(B, Zone::Battlefield)[0]).unwrap().reference();

        let prepared = {
            let read = CharacteristicRead::new(&state, &catalog);
            assert_eq!(
                soulbond_candidates(&read, first, A, None).unwrap(),
                vec![second, third]
            );
            assert!(soulbond_candidates(&read, first, A, Some(opponent)).unwrap().is_empty());
            assert!(prepare_soulbond(&read, first, first, A).is_err());
            assert!(prepare_soulbond(&read, first, opponent, A).is_err());
            prepare_soulbond(&read, first, second, A).unwrap()
        };
        let pair = state.commit_soulbond(&catalog, prepared).unwrap();
        assert_eq!(pair.partner(first), Some(second));
        assert_eq!(pair.partner(second), Some(first));
        assert_eq!(pair.partner(third), None);

        {
            let read = CharacteristicRead::new(&state, &catalog);
            assert_eq!(live_soulbond_partner(&read, first).unwrap(), Some(second));
            // Paired creature is excluded from new candidate offers.
            assert_eq!(
                soulbond_candidates(&read, third, A, None).unwrap(),
                Vec::<ObjectRef>::new()
            );
            assert!(validate_soulbond_book(&read).is_ok());
        }

        // Moving one paired creature off the battlefield forgets the pair cleanly,
        // freeing the surviving creature to pair again.
        state.move_object(second, Zone::Graveyard, None).unwrap();
        assert!(state.soulbond_pairs().is_empty());
        let read = CharacteristicRead::new(&state, &catalog);
        assert_eq!(live_soulbond_partner(&read, first).unwrap(), None);
        assert_eq!(soulbond_candidates(&read, third, A, None).unwrap(), vec![first]);
    }
}
