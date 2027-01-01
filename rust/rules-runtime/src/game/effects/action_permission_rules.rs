//! Closed runtime evaluation helpers for Wave 6C static `action.permission` rules.
//!
//! Covers the 5 closed battlefield static permission families that wire directly
//! into existing activation and land-entry hooks without altering unrelated rules:
//! - `permission.action.forest-play-from-own-graveyard.v1` (*Titania, Nature's Force*)
//! - `permission.action.activate-controlled-creature-as-haste.v1` (*Shang-Chi, Master of Kung Fu*, *Thousand-Year Elixir*)
//! - `permission.action.controlled-planeswalker-loyalty-twice.v1` (*Oath of Teferi*)
//! - `permission.action.self-loyalty-instant.v1` (*Teferi, Master of Time*)
//! - `permission.action.library-top-action.v2` with `qualifier: "opponent_more_lands"` and
//!   unqualified land-only queries (*Verge Rangers*)

use serde::{Deserialize, Serialize};

use crate::game::artifacts::{AbilityKind, CardType, Catalog};
use crate::game::layers::{CharacteristicRead, active_source_abilities};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::Error;

pub const HANDLER_FOREST_PLAY_OWN_GRAVEYARD: &str =
    "permission.action.forest-play-from-own-graveyard.v1";
pub const HANDLER_ACTIVATE_CONTROLLED_CREATURE_AS_HASTE: &str =
    "permission.action.activate-controlled-creature-as-haste.v1";
pub const HANDLER_CONTROLLED_PLANESWALKER_LOYALTY_TWICE: &str =
    "permission.action.controlled-planeswalker-loyalty-twice.v1";
pub const HANDLER_SELF_LOYALTY_INSTANT: &str = "permission.action.self-loyalty-instant.v1";
pub const HANDLER_LIBRARY_TOP_ACTION_V2: &str = "permission.action.library-top-action.v2";

/// Closed typed representation of the Wave 6C static `action.permission` rules.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum ActionPermissionRule {
    /// `permission.action.forest-play-from-own-graveyard.v1`
    /// Controller may play Forest land cards from their own graveyard.
    ForestPlayOwnGraveyard,
    /// `permission.action.activate-controlled-creature-as-haste.v1`
    /// Controller may activate abilities of creatures they control as though those
    /// creatures had haste (does not affect combat attack legality).
    ActivateControlledCreatureAsHaste,
    /// `permission.action.controlled-planeswalker-loyalty-twice.v1`
    /// Controller may activate loyalty abilities of planeswalkers they control
    /// up to twice each turn instead of once (CR 606.3 override).
    ActivateControlledLoyaltyTwice,
    /// `permission.action.self-loyalty-instant.v1`
    /// Controller may activate this permanent's loyalty abilities on any player's
    /// turn any time they could cast an instant (still subject to turn limit).
    ActivateSourceLoyaltyAtInstant,
    /// `permission.action.library-top-action.v2` (`qualifier: "opponent_more_lands"`,
    /// unqualified land-only queries)
    /// As long as an opponent controls more lands than the controller, controller
    /// may play lands from the top of their library.
    LibraryTopLandPlayOpponentMoreLands,
}

impl ActionPermissionRule {
    pub const fn requires_v6(self) -> bool {
        true
    }

    pub fn validate(self) -> Result<(), Error> {
        // Every variant is a closed, parameter-free schema-v6 rule.
        Ok(())
    }
}

fn is_active_battlefield_object(state: &State, card_ref: ObjectRef) -> bool {
    let Ok(card) = state.object(card_ref) else {
        return false;
    };
    card.zone == Zone::Battlefield
        && !card.phased_out
        && !card.face_down
        && state.synthetic_token_form(card_ref).is_none()
}

fn controller_has_battlefield_rule(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    expected: ActionPermissionRule,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 {
        return Ok(false);
    }
    if !state.player(actor).is_ok_and(|player| player.in_game) {
        return Ok(false);
    }
    let frame = CharacteristicRead::new(state, catalog);
    for card in state.battlefield() {
        if card.controller != actor {
            continue;
        }
        let card_ref = card.reference();
        if !is_active_battlefield_object(state, card_ref) {
            continue;
        }
        let Some(active) = active_source_abilities(&frame, card_ref)? else {
            continue;
        };
        if active.programs.iter().any(|program| {
            matches!(
                program.kind,
                AbilityKind::ActionPermissionRule { rule } if rule == expected
            )
        }) {
            return Ok(true);
        }
    }
    Ok(false)
}

/// Returns `true` iff `candidate` is a live Forest land card in `actor`'s own
/// graveyard and `actor` controls an active battlefield
/// [`ActionPermissionRule::ForestPlayOwnGraveyard`] source.
pub fn can_play_forest_from_own_graveyard(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    candidate: ObjectRef,
) -> Result<bool, Error> {
    if !controller_has_battlefield_rule(
        state,
        catalog,
        actor,
        ActionPermissionRule::ForestPlayOwnGraveyard,
    )? {
        return Ok(false);
    }
    let Ok(card) = state.object(candidate) else {
        return Ok(false);
    };
    if card.zone != Zone::Graveyard
        || card.owner != actor
        || card.physical.is_none()
        || card.face_down
        || card.phased_out
    {
        return Ok(false);
    }
    let Some(definition) = catalog.card(&card.definition) else {
        return Ok(false);
    };
    Ok(definition.has_type(CardType::Land)
        && definition
            .subtypes
            .iter()
            .any(|subtype| subtype.eq_ignore_ascii_case("Forest")))
}

/// Returns `true` iff `actor` controls an active battlefield
/// [`ActionPermissionRule::ActivateControlledCreatureAsHaste`] source.
pub fn can_activate_controlled_creature_as_haste(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<bool, Error> {
    controller_has_battlefield_rule(
        state,
        catalog,
        actor,
        ActionPermissionRule::ActivateControlledCreatureAsHaste,
    )
}

/// Returns the per-turn loyalty activation cap for planeswalkers controlled by
/// `actor`: `2` while `actor` controls an active battlefield
/// [`ActionPermissionRule::ActivateControlledLoyaltyTwice`] source, otherwise `1`.
pub fn controlled_planeswalker_loyalty_cap(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<u32, Error> {
    if controller_has_battlefield_rule(
        state,
        catalog,
        actor,
        ActionPermissionRule::ActivateControlledLoyaltyTwice,
    )? {
        Ok(2)
    } else {
        Ok(1)
    }
}

/// Returns `true` iff `source` is an active battlefield permanent with
/// [`ActionPermissionRule::ActivateSourceLoyaltyAtInstant`].
pub fn source_has_self_loyalty_instant(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 || !is_active_battlefield_object(state, source) {
        return Ok(false);
    }
    let Ok(card) = state.object(source) else {
        return Ok(false);
    };
    if !state
        .player(card.controller)
        .is_ok_and(|player| player.in_game)
    {
        return Ok(false);
    }
    let frame = CharacteristicRead::new(state, catalog);
    let Some(active) = active_source_abilities(&frame, source)? else {
        return Ok(false);
    };
    Ok(active.programs.iter().any(|program| {
        matches!(
            program.kind,
            AbilityKind::ActionPermissionRule {
                rule: ActionPermissionRule::ActivateSourceLoyaltyAtInstant
            }
        )
    }))
}

/// Returns `true` iff at least one live opponent controls strictly more phased-in
/// lands on the battlefield than `actor` (layer-aware via [`CharacteristicRead`]).
pub fn opponent_controls_more_lands(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<bool, Error> {
    if !state.player(actor).is_ok_and(|player| player.in_game) {
        return Ok(false);
    }
    let frame = CharacteristicRead::new(state, catalog);
    let mut actor_lands: u64 = 0;
    let mut opponent_lands = std::collections::BTreeMap::<SeatId, u64>::new();
    for card in state.battlefield() {
        if card.phased_out {
            continue;
        }
        if !state
            .player(card.controller)
            .is_ok_and(|player| player.in_game)
        {
            continue;
        }
        let Some(facts) = frame.current(card.reference())? else {
            continue;
        };
        if !facts.has_type(CardType::Land) {
            continue;
        }
        if card.controller == actor {
            actor_lands = actor_lands.saturating_add(1);
        } else {
            let count = opponent_lands.entry(card.controller).or_insert(0);
            *count = count.saturating_add(1);
        }
    }
    Ok(opponent_lands.values().any(|&count| count > actor_lands))
}

/// Returns `true` iff `actor` controls an active battlefield
/// [`ActionPermissionRule::LibraryTopLandPlayOpponentMoreLands`] source AND at
/// least one live opponent currently controls strictly more lands than `actor`.
pub fn has_battlefield_opponent_more_lands_top_library_land_permission(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<bool, Error> {
    if !controller_has_battlefield_rule(
        state,
        catalog,
        actor,
        ActionPermissionRule::LibraryTopLandPlayOpponentMoreLands,
    )? {
        return Ok(false);
    }
    opponent_controls_more_lands(state, catalog, actor)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, CardDefinition, CardProvenance, ManaCost, fixture_ability,
        fixture_catalog_v6,
    };
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    const FOREST: &str = "6c000000-0000-0000-0000-000000000001";
    const ISLAND: &str = "6c000000-0000-0000-0000-000000000002";
    const FOREST_ENABLER: &str = "6c000000-0000-0000-0000-000000000003";
    const HASTE_ENABLER: &str = "6c000000-0000-0000-0000-000000000004";
    const LOYALTY_TWICE: &str = "6c000000-0000-0000-0000-000000000005";
    const SELF_LOYALTY_INSTANT: &str = "6c000000-0000-0000-0000-000000000006";
    const VERGE_ENABLER: &str = "6c000000-0000-0000-0000-000000000007";

    fn card_def(
        id: &str,
        name: &str,
        types: Vec<CardType>,
        subtypes: Vec<&str>,
        abilities: Vec<AbilityDefinition>,
    ) -> CardDefinition {
        let pin = "2".repeat(64);
        let mana_cost = (!types.contains(&CardType::Land)).then_some(ManaCost {
            generic: 1,
            colored: [0; 6],
        });
        let is_creature = types.contains(&CardType::Creature);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: types,
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: subtypes.into_iter().map(str::to_owned).collect(),
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost,
            aura_enchant: None,
            abilities,
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn rule_card(id: &str, name: &str, card_type: CardType, rule: ActionPermissionRule) -> CardDefinition {
        card_def(
            id,
            name,
            vec![card_type],
            Vec::new(),
            vec![
                fixture_ability(format!("{id}:spell"), AbilityKind::Spell, Vec::new(), Vec::new()),
                fixture_ability(
                    format!("{id}:rule"),
                    AbilityKind::ActionPermissionRule { rule },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
        )
    }

    fn make_card(def: &str, owner: SeatId, zone: Zone) -> FixtureCard {
        FixtureCard {
            definition: def.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        }
    }

    fn basic_land_mana_ability(id: &str, bundle: [u32; 6]) -> AbilityDefinition {
        use crate::game::artifacts::{
            ActivationAccess, ActivationCost, ActivationRequirements, ActivationResult,
            ActivationSpec, ActivationTiming, ManaCost, ManaOutput,
        };
        fixture_ability(
            format!("{id}:mana"),
            AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 0,
                            colored: [0; 6],
                        },
                        tap_source: true,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Mana(ManaOutput::FixedBundle(bundle)),
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            },
            Vec::new(),
            Vec::new(),
        )
    }

    fn test_catalog() -> Catalog {
        fixture_catalog_v6(vec![
            card_def(
                FOREST,
                "Forest",
                vec![CardType::Land],
                vec!["Forest"],
                vec![basic_land_mana_ability(FOREST, [0, 0, 0, 0, 1, 0])],
            ),
            card_def(
                ISLAND,
                "Island",
                vec![CardType::Land],
                vec!["Island"],
                vec![basic_land_mana_ability(ISLAND, [0, 1, 0, 0, 0, 0])],
            ),
            rule_card(
                FOREST_ENABLER,
                "Forest Graveyard Enabler",
                CardType::Creature,
                ActionPermissionRule::ForestPlayOwnGraveyard,
            ),
            rule_card(
                HASTE_ENABLER,
                "Activate As Haste Enabler",
                CardType::Artifact,
                ActionPermissionRule::ActivateControlledCreatureAsHaste,
            ),
            rule_card(
                LOYALTY_TWICE,
                "Loyalty Twice Enabler",
                CardType::Enchantment,
                ActionPermissionRule::ActivateControlledLoyaltyTwice,
            ),
            rule_card(
                SELF_LOYALTY_INSTANT,
                "Self Loyalty Instant PW",
                CardType::Planeswalker,
                ActionPermissionRule::ActivateSourceLoyaltyAtInstant,
            ),
            rule_card(
                VERGE_ENABLER,
                "Opponent More Lands Enabler",
                CardType::Creature,
                ActionPermissionRule::LibraryTopLandPlayOpponentMoreLands,
            ),
        ])
        .unwrap()
    }

    #[test]
    fn action_permission_rule_serde_roundtrip() {
        for rule in [
            ActionPermissionRule::ForestPlayOwnGraveyard,
            ActionPermissionRule::ActivateControlledCreatureAsHaste,
            ActionPermissionRule::ActivateControlledLoyaltyTwice,
            ActionPermissionRule::ActivateSourceLoyaltyAtInstant,
            ActionPermissionRule::LibraryTopLandPlayOpponentMoreLands,
        ] {
            let json = serde_json::to_string(&rule).unwrap();
            let decoded: ActionPermissionRule = serde_json::from_str(&json).unwrap();
            assert_eq!(decoded, rule);
            assert!(decoded.validate().is_ok());
            assert!(decoded.requires_v6());
        }
    }

    #[test]
    fn forest_play_from_own_graveyard_allows_only_own_forests() {
        let catalog = test_catalog();
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w6c-forest-gy".into(),
                seed: 1,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "A".into(), life: 40 },
                    FixturePlayer { label: "B".into(), life: 40 },
                ],
                cards: vec![
                    make_card(FOREST_ENABLER, SeatId(0), Zone::Battlefield),
                    make_card(FOREST, SeatId(0), Zone::Graveyard),
                    make_card(ISLAND, SeatId(0), Zone::Graveyard),
                    make_card(FOREST, SeatId(1), Zone::Graveyard),
                ],
            },
        )
        .unwrap();
        let p0_gy = state.objects_in(SeatId(0), Zone::Graveyard);
        let p0_forest = state.card(p0_gy[0]).unwrap().reference();
        let p0_island = state.card(p0_gy[1]).unwrap().reference();
        let p1_forest = state
            .card(state.objects_in(SeatId(1), Zone::Graveyard)[0])
            .unwrap()
            .reference();

        assert!(can_play_forest_from_own_graveyard(&state, &catalog, SeatId(0), p0_forest).unwrap());
        assert!(!can_play_forest_from_own_graveyard(&state, &catalog, SeatId(0), p0_island).unwrap());
        assert!(!can_play_forest_from_own_graveyard(&state, &catalog, SeatId(0), p1_forest).unwrap());
        assert!(!can_play_forest_from_own_graveyard(&state, &catalog, SeatId(1), p1_forest).unwrap());
    }

    #[test]
    fn haste_loyalty_cap_and_self_loyalty_instant_respect_controller_and_phasing() {
        let catalog = test_catalog();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w6c-activation-perms".into(),
                seed: 2,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "A".into(), life: 40 },
                    FixturePlayer { label: "B".into(), life: 40 },
                ],
                cards: vec![
                    make_card(HASTE_ENABLER, SeatId(0), Zone::Battlefield),
                    make_card(LOYALTY_TWICE, SeatId(0), Zone::Battlefield),
                    make_card(SELF_LOYALTY_INSTANT, SeatId(0), Zone::Battlefield),
                    make_card(FOREST, SeatId(0), Zone::Battlefield),
                ],
            },
        )
        .unwrap();
        let bf = state.objects_in(SeatId(0), Zone::Battlefield).to_vec();
        let haste_ref = state.card(bf[0]).unwrap().reference();
        let loyalty_ref = state.card(bf[1]).unwrap().reference();
        let pw_ref = state.card(bf[2]).unwrap().reference();
        let other_ref = state.card(bf[3]).unwrap().reference();

        assert!(can_activate_controlled_creature_as_haste(&state, &catalog, SeatId(0)).unwrap());
        assert!(!can_activate_controlled_creature_as_haste(&state, &catalog, SeatId(1)).unwrap());
        assert_eq!(controlled_planeswalker_loyalty_cap(&state, &catalog, SeatId(0)).unwrap(), 2);
        assert_eq!(controlled_planeswalker_loyalty_cap(&state, &catalog, SeatId(1)).unwrap(), 1);
        assert!(source_has_self_loyalty_instant(&state, &catalog, pw_ref).unwrap());
        assert!(!source_has_self_loyalty_instant(&state, &catalog, other_ref).unwrap());

        state.object_mut(haste_ref).unwrap().phased_out = true;
        state.object_mut(loyalty_ref).unwrap().phased_out = true;
        state.object_mut(pw_ref).unwrap().phased_out = true;
        assert!(!can_activate_controlled_creature_as_haste(&state, &catalog, SeatId(0)).unwrap());
        assert_eq!(controlled_planeswalker_loyalty_cap(&state, &catalog, SeatId(0)).unwrap(), 1);
        assert!(!source_has_self_loyalty_instant(&state, &catalog, pw_ref).unwrap());
    }

    #[test]
    fn opponent_more_lands_top_library_land_permission_checks_counts() {
        let catalog = test_catalog();
        let state_equal = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w6c-verge-equal".into(),
                seed: 3,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "A".into(), life: 40 },
                    FixturePlayer { label: "B".into(), life: 40 },
                ],
                cards: vec![
                    make_card(VERGE_ENABLER, SeatId(0), Zone::Battlefield),
                    make_card(FOREST, SeatId(0), Zone::Battlefield),
                    make_card(ISLAND, SeatId(1), Zone::Battlefield),
                ],
            },
        )
        .unwrap();
        assert!(
            !has_battlefield_opponent_more_lands_top_library_land_permission(
                &state_equal,
                &catalog,
                SeatId(0),
            )
            .unwrap()
        );

        let state_behind = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w6c-verge-behind".into(),
                seed: 4,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "A".into(), life: 40 },
                    FixturePlayer { label: "B".into(), life: 40 },
                ],
                cards: vec![
                    make_card(VERGE_ENABLER, SeatId(0), Zone::Battlefield),
                    make_card(FOREST, SeatId(0), Zone::Battlefield),
                    make_card(ISLAND, SeatId(1), Zone::Battlefield),
                    make_card(ISLAND, SeatId(1), Zone::Battlefield),
                ],
            },
        )
        .unwrap();
        assert!(
            has_battlefield_opponent_more_lands_top_library_land_permission(
                &state_behind,
                &catalog,
                SeatId(0),
            )
            .unwrap()
        );
        assert!(
            !has_battlefield_opponent_more_lands_top_library_land_permission(
                &state_behind,
                &catalog,
                SeatId(1),
            )
            .unwrap()
        );
    }
}
