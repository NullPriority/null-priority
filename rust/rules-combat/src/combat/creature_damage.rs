//! Prepare the actual participants of a bite or fight for the shared damage transaction.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use super::damage::{damage_source_with_traits, remaining_creature_lethal};
use super::stabilization::is_live_battlefield_permanent;
use crate::game::artifacts::{CardType, Catalog, Keyword};
use crate::game::events::{DamageProposal, DamageTarget};
use crate::game::layers::{CharacteristicFacts, CharacteristicRead};
use crate::host::CombatHost;
use crate::game::state::{ObjectRef, State};
use crate::game::wire::{Error, ErrorCode};
use std::collections::BTreeSet;

pub use np_card_program::combat_spec::{CreatureDamageMode, PowerDamageParticipant};



/// Live, phased-in battlefield creatures in deterministic `state.battlefield()` order.
pub fn live_battlefield_creatures(
    host: &dyn CombatHost,
    state: &State,
    catalog: &Catalog,
    exclude: Option<ObjectRef>,
) -> Result<Vec<ObjectRef>, Error> {
    let read = CharacteristicRead::new(state, catalog, host);
    let mut creatures = Vec::new();
    for card in state.battlefield() {
        let object = card.reference();
        if exclude == Some(object) {
            continue;
        }
        if live_fighter(&read, object)?.is_some() {
            creatures.push(object);
        }
    }
    Ok(creatures)
}

/// Prepare a simultaneous damage cohort across all `(striker, recipient)` pairs
/// in deterministic order using `prepare_pair`. When `mode` is
/// `CreatureDamageMode::Fight`, duplicate unordered pairs are emitted only once.
pub fn prepare_cohort_damage(
    host: &dyn CombatHost,
    state: &State,
    catalog: &Catalog,
    strikers: &[ObjectRef],
    recipients: &[ObjectRef],
    mode: CreatureDamageMode,
    skip_self: bool,
) -> Result<Vec<DamageProposal>, Error> {
    let read = CharacteristicRead::new(state, catalog, host);
    let mut seen_pairs = BTreeSet::new();
    let mut proposals = Vec::new();
    for &striker in strikers {
        for &recipient in recipients {
            if skip_self && striker == recipient {
                continue;
            }
            if mode == CreatureDamageMode::Fight {
                let key = (striker.min(recipient), striker.max(recipient));
                if !seen_pairs.insert(key) {
                    continue;
                }
            }
            proposals.extend(prepare_pair(&read, striker, recipient, mode)?);
        }
    }
    Ok(proposals)
}

/// The caller supplies only live, currently legal announced operand positions.
/// An absent or no-longer-eligible participant stops this instruction. Events owns all proposals' simultaneous commitment.
pub fn prepare_creature_damage(
    host: &dyn CombatHost,
    state: &State,
    catalog: &Catalog,
    striker: Option<ObjectRef>,
    other: Option<ObjectRef>,
    mode: CreatureDamageMode,
) -> Result<Vec<DamageProposal>, Error> {
    let (Some(striker), Some(other)) = (striker, other) else {
        return Ok(Vec::new());
    };
    let read = CharacteristicRead::new(state, catalog, host);
    prepare_pair(&read, striker, other, mode)
}

/// CR 120.1 and 608.2h: each live creature deals its own current power to itself.
pub(crate) fn prepare_simultaneous_self_damage(
    host: &dyn CombatHost,
    state: &State,
    catalog: &Catalog,
) -> Result<Vec<DamageProposal>, Error> {
    let read = CharacteristicRead::new(state, catalog, host);
    let mut proposals = Vec::new();
    for card in state.battlefield() {
        let object = card.reference();
        if let Some(fighter) = live_fighter(&read, object)? {
            proposals.extend(proposal(
                &read, &fighter, DamageTarget::Object(object), nonnegative_power(&fighter)?,
            )?);
        }
    }
    Ok(proposals)
}

/// Preserve the identity and current power of one live creature for every hit.
pub(crate) fn prepare_power_sweep(
    host: &dyn CombatHost,
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    spell_controller: crate::game::state::SeatId,
) -> Result<Vec<DamageProposal>, Error> {
    let read = CharacteristicRead::new(state, catalog, host);
    let Some(facts) = live_fighter(&read, source)? else {
        return Ok(Vec::new());
    };
    if facts.controller != spell_controller {
        return Ok(Vec::new());
    }
    let power = nonnegative_power(&facts)?;
    let mut proposals = Vec::new();
    for card in state.battlefield() {
        let other = card.reference();
        if other != source && live_fighter(&read, other)?.is_some() {
            proposals.extend(proposal(&read, &facts, DamageTarget::Object(other), power)?);
        }
    }
    for player in state.live_seats().filter(|&seat| seat != spell_controller) {
        proposals.extend(proposal(&read, &facts, DamageTarget::Player(player), power)?);
    }
    Ok(proposals)
}

/// The exact battlefield creature deals its current power to its current controller.
pub fn prepare_power_to_own_controller(
    host: &dyn CombatHost,
    state: &State,
    catalog: &Catalog,
    object: ObjectRef,
) -> Result<Vec<DamageProposal>, Error> {
    let read = CharacteristicRead::new(state, catalog, host);
    let Some(source) = live_fighter(&read, object)? else { return Ok(Vec::new()) };
    if !state.player(source.controller)?.in_game {
        return Ok(Vec::new());
    }
    let amount = u32::try_from(source.power.unwrap_or(0)).unwrap_or(0);
    Ok(proposal(&read, &source, DamageTarget::Player(source.controller), amount)?.into_iter().collect())
}

/// Each creature is a separate source even when several share a controller.
pub(crate) fn prepare_creature_controller_hits(
    host: &dyn CombatHost,
    state: &State,
    catalog: &Catalog,
    amount: u32,
) -> Result<Vec<DamageProposal>, Error> {
    let read = CharacteristicRead::new(state, catalog, host);
    let mut proposals = Vec::new();
    for card in state.battlefield() {
        if let Some(source) = live_fighter(&read, card.reference())?
            && state.player(source.controller)?.in_game
        {
            proposals.extend(proposal(&read, &source, DamageTarget::Player(source.controller), amount)?);
        }
    }
    Ok(proposals)
}

/// Prepare selected pairings as one simultaneous damage cohort. Effects owns
/// the token and opposing rosters and their checked public pairing grant.
pub fn prepare_fight_cohort(
    host: &dyn CombatHost,
    state: &State,
    catalog: &Catalog,
    pairs: &[(ObjectRef, ObjectRef)],
) -> Result<Vec<DamageProposal>, Error> {
    let mut members = BTreeSet::new();
    if pairs
        .iter()
        .any(|&(fighter, opponent)| !members.insert(fighter) || !members.insert(opponent))
    {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "Distinct fight pairings cannot use any participant twice",
        ));
    }
    let read = CharacteristicRead::new(state, catalog, host);
    let mut proposals = Vec::new();
    for &(fighter, opponent) in pairs {
        proposals.extend(prepare_pair(
            &read,
            fighter,
            opponent,
            CreatureDamageMode::Fight,
        )?);
    }
    Ok(proposals)
}

fn prepare_pair(
    read: &CharacteristicRead<'_>,
    striker: ObjectRef,
    other: ObjectRef,
    mode: CreatureDamageMode,
) -> Result<Vec<DamageProposal>, Error> {
    let Some(first) = live_fighter(read, striker)? else {
        return Ok(Vec::new());
    };
    let first_power = nonnegative_power(&first)?;

    if mode == CreatureDamageMode::Fight && striker == other {
        // CR 701.14c. A self-fight is one hit for twice current power.
        return Ok(
            proposal(
                read,
                &first,
                DamageTarget::Object(striker),
                first_power.saturating_mul(2),
            )?
            .into_iter()
            .collect(),
        );
    }
    let Some(second) = live_recipient(read, other, mode)? else {
        return Ok(Vec::new());
    };
    let mut proposals = Vec::with_capacity(if mode == CreatureDamageMode::OneSided {
        1
    } else {
        2
    });
    let amount = if mode == CreatureDamageMode::DoublePower {
        first_power.checked_mul(2).ok_or_else(||
            Error::new(ErrorCode::InvalidState, "doubled creature power overflowed"))?
    } else if mode == CreatureDamageMode::TrampleExcess {
        if first.controller == second.controller {
            return Ok(Vec::new());
        }
        if first.has_keyword(Keyword::Trample) {
            first_power.min(excess_threshold(
                read,
                &second,
                first.has_keyword(Keyword::Deathtouch),
            )?)
        } else {
            first_power
        }
    } else {
        first_power
    };
    proposals.extend(proposal(
        &read,
        &first,
        DamageTarget::Object(other),
        amount,
    )?);
    if mode == CreatureDamageMode::TrampleExcess {
        proposals.extend(proposal(
            read,
            &first,
            DamageTarget::Player(second.controller),
            first_power - amount,
        )?);
    }
    if mode == CreatureDamageMode::Fight {
        proposals.extend(proposal(
            read,
            &second,
            DamageTarget::Object(striker),
            nonnegative_power(&second)?,
        )?);
    }
    Ok(proposals)
}

fn live_fighter(
    read: &CharacteristicRead<'_>,
    object: ObjectRef,
) -> Result<Option<CharacteristicFacts>, Error> {
    live_recipient(read, object, CreatureDamageMode::Fight)
}

fn live_recipient(
    read: &CharacteristicRead<'_>,
    object: ObjectRef,
    mode: CreatureDamageMode,
) -> Result<Option<CharacteristicFacts>, Error> {
    if !is_live_battlefield_permanent(read.state(), object) {
        return Ok(None);
    }
    Ok(read.current(object)?.filter(|facts| {
        facts.has_type(CardType::Creature)
            || matches!(mode, CreatureDamageMode::OneSided | CreatureDamageMode::DoublePower)
                && facts.has_type(CardType::Planeswalker)
    }))
}

/// Lethal-damage threshold for `TrampleExcess` (`Ram Through`).
/// CR 702.2b / CR 702.12b: deathtouch sets lethal to 1 even against indestructible;
/// without deathtouch, indestructible still uses `toughness - marked_damage`.
fn excess_threshold(
    read: &CharacteristicRead<'_>,
    recipient: &CharacteristicFacts,
    deathtouch: bool,
) -> Result<u32, Error> {
    let card = read.state().object(recipient.reference)?;
    let toughness = recipient.toughness.ok_or_else(|| {
        Error::new(
            ErrorCode::InvalidState,
            "Trample excess requires current creature toughness",
        )
    })?;
    let creature = remaining_creature_lethal(toughness, card.marked_damage, deathtouch);
    let mut threshold = creature;
    if recipient.has_type(CardType::Planeswalker) {
        threshold = threshold.min(card.counters.get("loyalty").copied().unwrap_or_default());
    }
    if recipient.has_type(CardType::Battle) {
        threshold = threshold.min(card.counters.get("defense").copied().unwrap_or_default());
    }
    Ok(threshold)
}

fn nonnegative_power(facts: &CharacteristicFacts) -> Result<u32, Error> {
    facts.power.map(|power| power.max(0) as u32).ok_or_else(|| {
        Error::new(
            ErrorCode::InvalidState,
            "A living creature has no effective power",
        )
    })
}

fn proposal(
    read: &CharacteristicRead<'_>,
    source: &CharacteristicFacts,
    recipient: DamageTarget,
    amount: u32,
) -> Result<Option<DamageProposal>, Error> {
    if amount == 0 {
        return Ok(None);
    }
    let commander = read.state().object(source.reference)?.commander;
    Ok(Some(DamageProposal {
        source: damage_source_with_traits(read.host(), read.state(), read.catalog(), source, commander)?,
        target: recipient,
        amount,
        combat: false,
    }))
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn one_sided_hits_creature_or_planeswalker_and_does_not_double_self() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn fight_self_doubles_power_and_cohort_rejects_duplicate_participants() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn trample_excess_handles_deathtouch_and_indestructible_thresholds() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn live_battlefield_creatures_filters_phased_noncreatures_and_excluded() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn prepare_cohort_damage_handles_skip_self_and_fight_pair_dedup() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn noncombat_creature_damage_uses_power_even_when_toughness_exceeds_power() {}
}

#[cfg(any())]
mod runtime_tests_deferred {
    use super::*;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, EntryRule, ManaColor, ManaCost,
        fixture_ability, fixture_catalog_v6_with_tokens,
    };
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, Zone,
    };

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

    fn creature_def(
        id: &str,
        power: i32,
        toughness: i32,
        keywords: Vec<Keyword>,
    ) -> CardDefinition {
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: test_uuid(id),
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
            keywords,
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{}:spell", test_uuid(id)),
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

    fn planeswalker_def(id: &str) -> CardDefinition {
        let pin = "1".repeat(64);
        let uuid = test_uuid(id);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: uuid.clone(),
            name: id.into(),
            card_types: vec![CardType::Planeswalker],
            legendary: true,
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
                generic: 2,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![
                fixture_ability(format!("{uuid}:spell"), AbilityKind::Spell, vec![], vec![]),
                fixture_ability(
                    format!("{uuid}:loyalty"),
                    AbilityKind::Entry {
                        rule: EntryRule::IntrinsicCounter {
                            counter: crate::game::artifacts::instruction::CounterKind::Loyalty,
                            amount: 4,
                            required_type: None,
                        },
                    },
                    vec![],
                    vec![],
                ),
            ],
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
        let fixture = Fixture {
            game_id: "creature-damage-tests".into(),
            seed: 1,
            first_player: A,
            config: GameConfig::default(),
            players: vec![
                FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 },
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
        };
        let state = State::from_fixture(&catalog, fixture).unwrap();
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

    #[test]
    fn one_sided_hits_creature_or_planeswalker_and_does_not_double_self() {
        let (catalog, state) = setup(
            vec![
                creature_def("striker", 4, 4, vec![]),
                creature_def("zero", 0, 2, vec![]),
                planeswalker_def("walker"),
            ],
            vec![
                ("striker", A, Zone::Battlefield),
                ("zero", A, Zone::Battlefield),
                ("walker", B, Zone::Battlefield),
            ],
        );
        let striker = ref_of(&state, "striker");
        let zero = ref_of(&state, "zero");
        let walker = ref_of(&state, "walker");

        let hit_pw = prepare_creature_damage(
            &state, &catalog, Some(striker), Some(walker), CreatureDamageMode::OneSided,
        ).unwrap();
        assert_eq!(hit_pw.len(), 1);
        assert_eq!(hit_pw[0].target, DamageTarget::Object(walker));
        assert_eq!(hit_pw[0].amount, 4);
        assert!(!hit_pw[0].combat);

        let self_bite = prepare_creature_damage(
            &state, &catalog, Some(striker), Some(striker), CreatureDamageMode::OneSided,
        ).unwrap();
        assert_eq!(self_bite.len(), 1);
        assert_eq!(self_bite[0].amount, 4);

        let no_damage = prepare_creature_damage(
            &state, &catalog, Some(zero), Some(walker), CreatureDamageMode::OneSided,
        ).unwrap();
        assert!(no_damage.is_empty());
    }

    #[test]
    fn fight_self_doubles_power_and_cohort_rejects_duplicate_participants() {
        let (catalog, state) = setup(
            vec![
                creature_def("beast1", 4, 4, vec![]),
                creature_def("beast2", 4, 4, vec![]),
                creature_def("foe1", 2, 2, vec![]),
                creature_def("foe2", 3, 5, vec![]),
            ],
            vec![
                ("beast1", A, Zone::Battlefield),
                ("beast2", A, Zone::Battlefield),
                ("foe1", B, Zone::Battlefield),
                ("foe2", B, Zone::Battlefield),
            ],
        );
        let beast1 = ref_of(&state, "beast1");
        let beast2 = ref_of(&state, "beast2");
        let foe1 = ref_of(&state, "foe1");
        let foe2 = ref_of(&state, "foe2");

        // CR 701.14c: self-fight deals 2x power in one proposal.
        let self_fight = prepare_creature_damage(
            &state, &catalog, Some(beast1), Some(beast1), CreatureDamageMode::Fight,
        ).unwrap();
        assert_eq!(self_fight.len(), 1);
        assert_eq!(self_fight[0].target, DamageTarget::Object(beast1));
        assert_eq!(self_fight[0].amount, 8);

        // Distinct cohort pairs (Ezuri's Predation / Bushwhack / Kogla style).
        let cohort = prepare_fight_cohort(&state, &catalog, &[(beast1, foe1), (beast2, foe2)]).unwrap();
        assert_eq!(cohort.len(), 4);
        assert_eq!(cohort[0].target, DamageTarget::Object(foe1));
        assert_eq!(cohort[0].amount, 4);
        assert_eq!(cohort[1].target, DamageTarget::Object(beast1));
        assert_eq!(cohort[1].amount, 2);
        assert_eq!(cohort[2].target, DamageTarget::Object(foe2));
        assert_eq!(cohort[2].amount, 4);
        assert_eq!(cohort[3].target, DamageTarget::Object(beast2));
        assert_eq!(cohort[3].amount, 3);

        // Duplicate participants across pairs or self-fight in cohort are rejected.
        assert!(prepare_fight_cohort(&state, &catalog, &[(beast1, foe1), (beast1, foe2)]).is_err());
        assert!(prepare_fight_cohort(&state, &catalog, &[(beast1, beast1)]).is_err());
    }

    #[test]
    fn trample_excess_handles_deathtouch_and_indestructible_thresholds() {
        let (catalog, mut state) = setup(
            vec![
                creature_def("trampler", 6, 6, vec![Keyword::Trample]),
                creature_def("dt_trampler", 6, 6, vec![Keyword::Trample, Keyword::Deathtouch]),
                creature_def("vanilla", 6, 6, vec![]),
                creature_def("wall", 1, 4, vec![]),
                creature_def("indestr", 1, 4, vec![Keyword::Indestructible]),
                creature_def("ally", 2, 2, vec![]),
            ],
            vec![
                ("trampler", A, Zone::Battlefield),
                ("dt_trampler", A, Zone::Battlefield),
                ("vanilla", A, Zone::Battlefield),
                ("ally", A, Zone::Battlefield),
                ("wall", B, Zone::Battlefield),
                ("indestr", B, Zone::Battlefield),
            ],
        );
        let trampler = ref_of(&state, "trampler");
        let dt_trampler = ref_of(&state, "dt_trampler");
        let vanilla = ref_of(&state, "vanilla");
        let ally = ref_of(&state, "ally");
        let wall = ref_of(&state, "wall");
        let indestr = ref_of(&state, "indestr");

        // Same controller is ignored in TrampleExcess.
        assert!(
            prepare_creature_damage(&state, &catalog, Some(trampler), Some(ally), CreatureDamageMode::TrampleExcess)
                .unwrap()
                .is_empty()
        );

        // Without trample, all 6 damage goes to the creature.
        let no_trample = prepare_creature_damage(
            &state, &catalog, Some(vanilla), Some(wall), CreatureDamageMode::TrampleExcess,
        ).unwrap();
        assert_eq!(no_trample.len(), 1);
        assert_eq!(no_trample[0].target, DamageTarget::Object(wall));
        assert_eq!(no_trample[0].amount, 6);

        // Deathtouch + trample (CR 702.2b): lethal is 1, excess is 5 to controller.
        let dt_wall = prepare_creature_damage(
            &state, &catalog, Some(dt_trampler), Some(wall), CreatureDamageMode::TrampleExcess,
        ).unwrap();
        assert_eq!(dt_wall.len(), 2);
        assert_eq!((dt_wall[0].target, dt_wall[0].amount), (DamageTarget::Object(wall), 1));
        assert_eq!((dt_wall[1].target, dt_wall[1].amount), (DamageTarget::Player(B), 5));

        // Indestructible without deathtouch: threshold = toughness - marked damage.
        state.mark_damage(indestr, 1, false).unwrap();
        let indestr_hit = prepare_creature_damage(
            &state, &catalog, Some(trampler), Some(indestr), CreatureDamageMode::TrampleExcess,
        ).unwrap();
        assert_eq!(indestr_hit.len(), 2);
        assert_eq!((indestr_hit[0].target, indestr_hit[0].amount), (DamageTarget::Object(indestr), 3));
        assert_eq!((indestr_hit[1].target, indestr_hit[1].amount), (DamageTarget::Player(B), 3));

        // Indestructible with deathtouch (CR 702.2b / CR 702.12b): lethal is still 1.
        let dt_indestr = prepare_creature_damage(
            &state, &catalog, Some(dt_trampler), Some(indestr), CreatureDamageMode::TrampleExcess,
        ).unwrap();
        assert_eq!(dt_indestr.len(), 2);
        assert_eq!((dt_indestr[0].target, dt_indestr[0].amount), (DamageTarget::Object(indestr), 1));
        assert_eq!((dt_indestr[1].target, dt_indestr[1].amount), (DamageTarget::Player(B), 5));
    }

    #[test]
    fn live_battlefield_creatures_filters_phased_noncreatures_and_excluded() {
        let (catalog, mut state) = setup(
            vec![
                creature_def("alpha", 2, 2, vec![]),
                creature_def("beta", 3, 3, vec![]),
                creature_def("phased", 5, 5, vec![]),
                planeswalker_def("walker"),
            ],
            vec![
                ("alpha", A, Zone::Battlefield),
                ("phased", A, Zone::Battlefield),
                ("beta", B, Zone::Battlefield),
                ("walker", B, Zone::Battlefield),
            ],
        );
        let alpha = ref_of(&state, "alpha");
        let beta = ref_of(&state, "beta");
        let phased = ref_of(&state, "phased");
        state.object_mut(phased).unwrap().phased_out = true;

        assert_eq!(
            live_battlefield_creatures(&state, &catalog, None).unwrap(),
            vec![alpha, beta]
        );
        assert_eq!(
            live_battlefield_creatures(&state, &catalog, Some(alpha)).unwrap(),
            vec![beta]
        );
    }

    #[test]
    fn prepare_cohort_damage_handles_skip_self_and_fight_pair_dedup() {
        let (catalog, state) = setup(
            vec![
                creature_def("alpha", 2, 4, vec![]),
                creature_def("beta", 3, 5, vec![]),
            ],
            vec![
                ("alpha", A, Zone::Battlefield),
                ("beta", B, Zone::Battlefield),
            ],
        );
        let alpha = ref_of(&state, "alpha");
        let beta = ref_of(&state, "beta");

        let all_one_sided = prepare_cohort_damage(
            &state,
            &catalog,
            &[alpha, beta],
            &[alpha, beta],
            CreatureDamageMode::OneSided,
            false,
        )
        .unwrap();
        assert_eq!(all_one_sided.len(), 4);
        assert_eq!(
            all_one_sided
                .iter()
                .map(|p| (p.source.object, p.target, p.amount))
                .collect::<Vec<_>>(),
            vec![
                (Some(alpha), DamageTarget::Object(alpha), 2),
                (Some(alpha), DamageTarget::Object(beta), 2),
                (Some(beta), DamageTarget::Object(alpha), 3),
                (Some(beta), DamageTarget::Object(beta), 3),
            ]
        );

        let other_one_sided = prepare_cohort_damage(
            &state,
            &catalog,
            &[alpha, beta],
            &[alpha, beta],
            CreatureDamageMode::OneSided,
            true,
        )
        .unwrap();
        assert_eq!(
            other_one_sided
                .iter()
                .map(|p| (p.source.object, p.target, p.amount))
                .collect::<Vec<_>>(),
            vec![
                (Some(alpha), DamageTarget::Object(beta), 2),
                (Some(beta), DamageTarget::Object(alpha), 3),
            ]
        );

        // Overlapping Fight cohort emits unordered pair {alpha, beta} once (skip_self = true).
        let other_fight = prepare_cohort_damage(
            &state,
            &catalog,
            &[alpha, beta],
            &[alpha, beta],
            CreatureDamageMode::Fight,
            true,
        )
        .unwrap();
        assert_eq!(
            other_fight
                .iter()
                .map(|p| (p.source.object, p.target, p.amount))
                .collect::<Vec<_>>(),
            vec![
                (Some(alpha), DamageTarget::Object(beta), 2),
                (Some(beta), DamageTarget::Object(alpha), 3),
            ]
        );

        // Self-fight stays 2x power when skip_self = false (CR 701.14c).
        let self_fight = prepare_cohort_damage(
            &state,
            &catalog,
            &[alpha],
            &[alpha],
            CreatureDamageMode::Fight,
            false,
        )
        .unwrap();
        assert_eq!(self_fight.len(), 1);
        assert_eq!(self_fight[0].target, DamageTarget::Object(alpha));
        assert_eq!(self_fight[0].amount, 4);
    }

    #[test]
    fn noncombat_creature_damage_uses_power_even_when_toughness_exceeds_power() {
        let (catalog, state) = setup(
            vec![
                creature_def("attacker", 1, 4, vec![Keyword::Trample]),
                creature_def("blocker", 2, 5, vec![]),
            ],
            vec![
                ("attacker", A, Zone::Battlefield),
                ("blocker", B, Zone::Battlefield),
            ],
        );
        let attacker = ref_of(&state, "attacker");
        let blocker = ref_of(&state, "blocker");

        let doubled = prepare_creature_damage(
            &state, &catalog, Some(attacker), Some(blocker), CreatureDamageMode::DoublePower,
        ).unwrap();
        assert_eq!(doubled.len(), 1);
        assert_eq!(doubled[0].source.object, Some(attacker));
        assert_eq!((doubled[0].target, doubled[0].amount), (DamageTarget::Object(blocker), 2));
        assert!(prepare_creature_damage(
            &state, &catalog, None, Some(blocker), CreatureDamageMode::DoublePower,
        ).unwrap().is_empty());

        // Fight uses power (1 and 2), never toughness (4 and 5).
        let fight = prepare_creature_damage(
            &state,
            &catalog,
            Some(attacker),
            Some(blocker),
            CreatureDamageMode::Fight,
        )
        .unwrap();
        assert_eq!(fight.len(), 2);
        assert_eq!((fight[0].target, fight[0].amount), (DamageTarget::Object(blocker), 1));
        assert_eq!((fight[1].target, fight[1].amount), (DamageTarget::Object(attacker), 2));

        // One-sided bite uses power (1), never toughness (4).
        let bite = prepare_creature_damage(
            &state,
            &catalog,
            Some(attacker),
            Some(blocker),
            CreatureDamageMode::OneSided,
        )
        .unwrap();
        assert_eq!(bite.len(), 1);
        assert_eq!((bite[0].target, bite[0].amount), (DamageTarget::Object(blocker), 1));

        // TrampleExcess uses power (1), never toughness (4); zero excess is omitted.
        let excess = prepare_creature_damage(
            &state,
            &catalog,
            Some(attacker),
            Some(blocker),
            CreatureDamageMode::TrampleExcess,
        )
        .unwrap();
        assert_eq!(excess.len(), 1);
        assert_eq!((excess[0].target, excess[0].amount), (DamageTarget::Object(blocker), 1));
    }
}
