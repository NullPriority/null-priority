//! Derive the active player's cleanup hand limit from live rule sources.

use super::facts::{CharacteristicRead, active_source_abilities};
use crate::game::artifacts::{AbilityKind, Catalog};
use crate::game::state::{SeatId, State};
use crate::game::wire::Error;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum HandLimit {
    Limited(usize),
    Unlimited,
}

impl HandLimit {
    /// CR 402.2: "no maximum hand size" overrides any fixed maximum hand size.
    pub(crate) const fn with_fixed(self, value: usize) -> Self {
        match self {
            Self::Unlimited => Self::Unlimited,
            Self::Limited(_) => Self::Limited(value),
        }
    }

    /// Apply a signed hand-size modifier, clamping limited results at a floor of 0.
    /// `Unlimited` remains `Unlimited` (CR 402.2).
    pub(crate) fn with_delta(self, delta: i64) -> Self {
        match self {
            Self::Unlimited => Self::Unlimited,
            Self::Limited(current) => {
                let base = i64::try_from(current).unwrap_or(i64::MAX);
                let adjusted = base.saturating_add(delta).max(0);
                Self::Limited(usize::try_from(adjusted).unwrap_or(usize::MAX))
            }
        }
    }

    /// Enforce a minimum hand-size floor (e.g. "maximum hand size is at least N").
    pub(crate) const fn with_floor(self, min: usize) -> Self {
        match self {
            Self::Unlimited => Self::Unlimited,
            Self::Limited(current) => Self::Limited(if current < min { min } else { current }),
        }
    }
}

fn apply_hand_limit_modifiers(
    mut limit: HandLimit,
    fixed_override: Option<usize>,
    deltas: &[i64],
    floors: &[usize],
) -> HandLimit {
    if limit == HandLimit::Unlimited {
        return HandLimit::Unlimited;
    }
    if let Some(fixed) = fixed_override {
        limit = limit.with_fixed(fixed);
    }
    // Sum signed deltas before clamping to 0 so modifier order never changes the result.
    if !deltas.is_empty() {
        let total_delta = deltas.iter().copied().fold(0i64, i64::saturating_add);
        limit = limit.with_delta(total_delta);
    }
    for &floor in floors {
        limit = limit.with_floor(floor);
    }
    limit
}

pub(crate) fn hand_limit(
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
) -> Result<HandLimit, Error> {
    let baseline = state.player(seat)?.max_hand_size;
    let read = CharacteristicRead::new(state, catalog);
    let mut rules = Vec::new();
    for card in state.battlefield() {
        let Some(active) = active_source_abilities(&read, card.reference())? else { continue };
        for ability in active.programs {
            let applies = match &ability.kind {
                AbilityKind::UnlimitedHandSize | AbilityKind::FixedHandSize { .. } => card.controller == seat,
                AbilityKind::UnlimitedHandSizeAllPlayers => true,
                AbilityKind::HandSizeAdjustment { player_scope, .. } =>
                    player_scope.matches_seat(card.controller, seat),
                AbilityKind::LinkedOpponentHandSize { .. } => state.chosen_opponent(card.reference()) == Some(seat),
                _ => false,
            };
            if applies && read.ability_available(card.reference(), &ability.id)? {
                rules.push((card.timestamp, &ability.kind));
            }
        }
    }
    // CR 613.11: a later setting supersedes an earlier unlimited rule or
    // adjustment. A delta never turns an unlimited result into a finite one.
    rules.sort_by_key(|(timestamp, _)| *timestamp);
    let lasting = crate::game::events::journal(state).iter().rev().find_map(|event| match event.kind {
        crate::game::events::EventKind::UnlimitedHandSizeGranted {player,timestamp} if player==seat => Some(timestamp),
        _ => None,
    });
    let mut value = lasting.is_none().then(||i64::try_from(baseline).unwrap_or(i64::MAX));
    for (timestamp, rule) in rules {
        if lasting.is_some_and(|grant|timestamp<=grant) {continue;}
        match rule {
            AbilityKind::UnlimitedHandSize | AbilityKind::UnlimitedHandSizeAllPlayers => value = None,
            AbilityKind::LinkedOpponentHandSize { amount } => value = Some(i64::from(*amount)),
            AbilityKind::FixedHandSize { maximum } => value = Some(i64::from(*maximum)),
            AbilityKind::HandSizeAdjustment { delta, .. } => {
                value = value.map(|n| n.saturating_add(*delta));
            }
            _ => unreachable!(),
        }
    }
    Ok(value.map_or(HandLimit::Unlimited, |v|
        HandLimit::Limited(usize::try_from(v.max(0)).unwrap_or(usize::MAX))))
}

/// Evaluate cleanup hand limit applying optional fixed overrides, additive deltas,
/// and minimum floors while preserving CR 402.2 `Unlimited` precedence.
#[allow(dead_code)]
pub(crate) fn hand_limit_with_modifiers(
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
    fixed_override: Option<usize>,
    deltas: &[i64],
    floors: &[usize],
) -> Result<HandLimit, Error> {
    let limit = hand_limit(state, catalog, seat)?;
    Ok(apply_hand_limit_modifiers(
        limit,
        fixed_override,
        deltas,
        floors,
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::continuous::{
        AttachedFormChange, QualifiedContinuousModifier, RecipientBinding,
    };
    use crate::game::artifacts::{
        AbilityDefinition, ActivationAccess, ActivationCost, ActivationResult, ActivationSpec,
        ActivationTiming, CardDefinition, CardProvenance, CardType, ContinuousModifier,
        ControllerRelation, ManaColor, ManaCost, ObjectPredicate, Operation, TargetRequirement,
        fixture_catalog_v6,
    };
    use crate::game::layers::Modifier;
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, Zone};

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);
    const ADVISOR: &str = "40000000-0000-0000-0000-000000000001";
    const LOCUST_MISER: &str = "40000000-0000-0000-0000-000000000002";
    const THOUGHT_EATER: &str = "40000000-0000-0000-0000-000000000003";
    const THOUGHT_DEVOURER: &str = "40000000-0000-0000-0000-000000000004";
    const THOUGHT_NIBBLER: &str = "40000000-0000-0000-0000-000000000005";
    const JIN_GITAXIAS: &str = "40000000-0000-0000-0000-000000000006";
    const TOWER: &str = "40000000-0000-0000-0000-000000000007";
    const HUMBLE_EQUIP: &str = "40000000-0000-0000-0000-000000000008";

    fn hand_size_kind(delta: i64, player_scope: &str) -> AbilityKind {
        serde_json::from_value(serde_json::json!({
            "kind": "hand_size_adjustment",
            "delta": delta,
            "player_scope": player_scope,
        }))
        .expect("deserialize HandSizeAdjustment")
    }

    fn base_card(
        id: &str,
        name: &str,
        card_type: CardType,
        color: ManaColor,
        generic: u16,
        colored: u16,
    ) -> CardDefinition {
        let mut cost = [0; 6];
        cost[color.index()] = colored;
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![card_type],
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: Vec::new(),
            power: (card_type == CardType::Creature).then_some(1),
            toughness: (card_type == CardType::Creature).then_some(1),
            keywords: Vec::new(),
            colors: if card_type == CardType::Land || color == ManaColor::Colorless {
                Vec::new()
            } else {
                vec![color]
            },
            color_identity: if color == ManaColor::Colorless {
                Vec::new()
            } else {
                vec![color]
            },
            mana_cost: (card_type != CardType::Land).then_some(ManaCost {
                generic,
                colored: cost,
            }),
            aura_enchant: None,
            abilities: if card_type == CardType::Land {
                Vec::new()
            } else {
                vec![AbilityDefinition {
                    id: format!("{id}:fixture:spell"),
                    kind: AbilityKind::Spell,
                    targets: Vec::new(),
                    instructions: Vec::new(),
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                }]
            },
            source: CardProvenance {
                oracle_source_hash: "a".repeat(64),
                rulings_source_hash: "b".repeat(64),
                card_program_fingerprint: "c".repeat(64),
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn adjustment_creature(
        id: &str,
        name: &str,
        color: ManaColor,
        delta: i64,
        player_scope: &str,
    ) -> CardDefinition {
        let mut def = base_card(id, name, CardType::Creature, color, 1, 1);
        def.abilities.push(AbilityDefinition {
            id: format!("{id}:fixture:hand_size"),
            kind: hand_size_kind(delta, player_scope),
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        def
    }

    fn reliquary_tower() -> CardDefinition {
        let mut tower = base_card(
            TOWER,
            "Reliquary Tower",
            CardType::Land,
            ManaColor::Colorless,
            0,
            0,
        );
        tower.abilities = vec![
            AbilityDefinition {
                id: format!("{TOWER}:fixture:mana"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec::from_v1(ManaColor::Colorless),
                },
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
            AbilityDefinition {
                id: format!("{TOWER}:fixture:unlimited"),
                kind: AbilityKind::UnlimitedHandSize,
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
        ];
        tower
    }

    fn remove_abilities_equipment() -> CardDefinition {
        let mut equip = base_card(
            HUMBLE_EQUIP,
            "Humble Equipment",
            CardType::Artifact,
            ManaColor::Colorless,
            2,
            0,
        );
        equip.subtypes = vec!["equipment".into()];
        equip.abilities.extend([
            AbilityDefinition {
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                id: format!("{HUMBLE_EQUIP}:fixture:loss"),
                kind: AbilityKind::QualifiedContinuous {
                    modifier: QualifiedContinuousModifier {
                        control_change: None,
                        base: ContinuousModifier {
                            recipients: RecipientBinding::AttachedObject {
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    types_all: vec![CardType::Creature],
                                    ..ObjectPredicate::default()
                                },
                            },
                            modifier: Modifier {
                                granted_abilities: Vec::new(),
                                power: 0,
                                toughness: 0,
                                keywords: Vec::new(),
                                remove_keywords: Vec::new(),
                                protection: Vec::new(),
                            },
                        },
                        condition: None,
                        quantity: None,
                        exclude_recipient_from_quantity: false,
                        recipient_quantity: None,
                        protection: Vec::new(),
                        declaration_rules: Vec::new(),
                        form: None,
                        form_changes: vec![AttachedFormChange::RemoveAllAbilities],
                        hexproof_from: Vec::new(),
                        hexproof_from_qualities: Vec::new(),
                        granted_abilities: Vec::new(),
                        all_creature_types: false,
                        leveler_bands: None,
                        station_symbols: None,
                    },
                },
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                target_groups: Vec::new(),
            },
            AbilityDefinition {
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                id: format!("{HUMBLE_EQUIP}:fixture:equip"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Sorcery,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 1,
                                colored: [0; 6],
                            },
                            tap_source: false,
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
                        result: ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: Default::default(),
                    },
                },
                targets: vec![TargetRequirement::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                }],
                instructions: vec![Operation::AttachSource { target: 0 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                target_groups: Vec::new(),
            },
        ]);
        equip
    }

    fn fixture_with(cards: Vec<(&str, SeatId)>) -> Fixture {
        Fixture {
            game_id: "hand-limit-tests".into(),
            seed: 11,
            first_player: A,
            config: GameConfig::default(),
            players: ["A", "B"]
                .into_iter()
                .map(|label| FixturePlayer {
                    label: label.into(),
                    life: 40,
                })
                .collect(),
            cards: cards
                .into_iter()
                .map(|(definition, controller)| FixtureCard {
                    definition: definition.into(),
                    owner: controller,
                    controller,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                })
                .collect(),
        }
    }

    fn permanent_ref(state: &State, definition: &str) -> ObjectRef {
        state
            .battlefield()
            .find(|card| card.definition == definition)
            .unwrap()
            .reference()
    }

    fn test_catalog() -> Catalog {
        fixture_catalog_v6(vec![
            adjustment_creature(ADVISOR, "Trusted Advisor", ManaColor::Blue, 2, "controller"),
            adjustment_creature(LOCUST_MISER, "Locust Miser", ManaColor::Black, -2, "opponents"),
            adjustment_creature(
                THOUGHT_EATER,
                "Thought Eater",
                ManaColor::Blue,
                -3,
                "controller",
            ),
            adjustment_creature(
                THOUGHT_DEVOURER,
                "Thought Devourer",
                ManaColor::Blue,
                -4,
                "controller",
            ),
            adjustment_creature(
                THOUGHT_NIBBLER,
                "Thought Nibbler",
                ManaColor::Blue,
                -2,
                "controller",
            ),
            adjustment_creature(
                JIN_GITAXIAS,
                "Jin-Gitaxias, Core Augur",
                ManaColor::Blue,
                -7,
                "opponents",
            ),
            reliquary_tower(),
            remove_abilities_equipment(),
        ])
        .unwrap()
    }

    #[test]
    fn hand_limit_modifiers_floor_at_zero_and_preserve_unlimited() {
        assert_eq!(HandLimit::Limited(7).with_delta(-10), HandLimit::Limited(0));
        assert_eq!(HandLimit::Limited(7).with_delta(2), HandLimit::Limited(9));
        assert_eq!(
            HandLimit::Limited(7)
                .with_fixed(5)
                .with_delta(-3)
                .with_floor(4),
            HandLimit::Limited(4)
        );
        assert_eq!(
            HandLimit::Unlimited
                .with_fixed(0)
                .with_delta(-7)
                .with_floor(10),
            HandLimit::Unlimited
        );
    }

    #[test]
    fn live_hand_setting_resets_earlier_limits_then_allows_later_changes() {
        let mut fixed = adjustment_creature(ADVISOR, "Setting", ManaColor::Blue, 2, "controller");
        fixed.abilities.last_mut().unwrap().kind = AbilityKind::FixedHandSize { maximum: 2 };
        let catalog = fixture_catalog_v6(vec![fixed, reliquary_tower(),
            adjustment_creature(THOUGHT_EATER, "Adjustment", ManaColor::Blue, 2, "controller")]).unwrap();
        let mut state = State::from_fixture(&catalog,
            fixture_with(vec![(TOWER, A), (ADVISOR, A), (THOUGHT_EATER, A)])).unwrap();
        let tower = permanent_ref(&state, TOWER);
        let setting = permanent_ref(&state, ADVISOR);
        let adjustment = permanent_ref(&state, THOUGHT_EATER);
        state.object_mut(tower).unwrap().timestamp = 1;
        state.object_mut(setting).unwrap().timestamp = 2;
        state.object_mut(adjustment).unwrap().timestamp = 3;
        assert_eq!(hand_limit(&state, &catalog, A).unwrap(), HandLimit::Limited(4));
        state.object_mut(tower).unwrap().timestamp = 4;
        assert_eq!(hand_limit(&state, &catalog, A).unwrap(), HandLimit::Unlimited);
        state.object_mut(tower).unwrap().phased_out = true;
        state.object_mut(setting).unwrap().timestamp = 5;
        assert_eq!(hand_limit(&state, &catalog, A).unwrap(), HandLimit::Limited(2));
        assert_eq!(hand_limit(&state, &catalog, B).unwrap(), HandLimit::Limited(7));
    }

    #[test]
    fn printed_hand_limit_eight_and_ten_apply_to_the_live_controller() {
        for maximum in [8, 10] {
            let mut source = adjustment_creature(ADVISOR, "Setting", ManaColor::Blue, 2, "controller");
            source.abilities.last_mut().unwrap().kind = AbilityKind::FixedHandSize { maximum };
            let catalog = fixture_catalog_v6(vec![source]).unwrap();
            let mut state = State::from_fixture(&catalog, fixture_with(vec![(ADVISOR, A)])).unwrap();
            assert_eq!(hand_limit(&state, &catalog, A).unwrap(), HandLimit::Limited(usize::from(maximum)));
            assert_eq!(hand_limit(&state, &catalog, B).unwrap(), HandLimit::Limited(7));
            let setting = permanent_ref(&state, ADVISOR);
            state.object_mut(setting).unwrap().phased_out = true;
            assert_eq!(hand_limit(&state, &catalog, A).unwrap(), HandLimit::Limited(7));
        }
    }

    #[test]
    fn all_player_unlimited_hand_size_applies_until_the_source_leaves() {
        let mut source = reliquary_tower();
        source.abilities.last_mut().unwrap().kind = AbilityKind::UnlimitedHandSizeAllPlayers;
        let catalog = fixture_catalog_v6(vec![source]).unwrap();
        let mut state = State::from_fixture(&catalog, fixture_with(vec![(TOWER, A)])).unwrap();
        for seat in [A, B] {
            assert_eq!(hand_limit(&state, &catalog, seat).unwrap(), HandLimit::Unlimited);
        }
        let reference = permanent_ref(&state, TOWER);
        state.move_object(reference, Zone::Graveyard, None).unwrap();
        for seat in [A, B] {
            assert_eq!(hand_limit(&state, &catalog, seat).unwrap(), HandLimit::Limited(7));
        }
    }

    #[test]
    fn linked_hand_size_uses_the_chosen_seat_until_source_departure() {
        use crate::game::artifacts::{EntryRule, fixture_ability};
        let mut source = base_card(ADVISOR, "Hand limit", CardType::Artifact, ManaColor::Colorless, 3, 0);
        source.abilities.push(fixture_ability(
            format!("{ADVISOR}:setting"), AbilityKind::LinkedOpponentHandSize { amount: 4 },
            vec![], vec![],
        ));
        assert!(fixture_catalog_v6(vec![source.clone()]).is_err());
        source.abilities.push(fixture_ability(format!("{ADVISOR}:entry"),
            AbilityKind::Entry { rule: EntryRule::ChooseOpponent {
                changes_entry_controller: false, counter_per_controlled_creature: None,
            }}, vec![], vec![]));
        let catalog = fixture_catalog_v6(vec![source]).unwrap();
        let mut fixture = fixture_with(vec![(ADVISOR, A)]);
        fixture.cards[0].zone = Zone::Hand;
        let mut state = State::from_fixture(&catalog, fixture).unwrap();
        let hand = state.cards().next().unwrap().reference();
        let source = state.move_object(hand, Zone::Battlefield, Some(A)).unwrap();
        assert!(state.install_entry_opponent(source, A).is_err());
        state.install_entry_opponent(source, B).unwrap();
        assert_eq!(hand_limit(&state,&catalog,A).unwrap(), HandLimit::Limited(state.player(A).unwrap().max_hand_size));
        assert_eq!(hand_limit(&state,&catalog,B).unwrap(), HandLimit::Limited(4));
        state.change_control(source, B).unwrap();
        assert_eq!(hand_limit(&state,&catalog,B).unwrap(), HandLimit::Limited(4));
        state.move_object(source, Zone::Graveyard, None).unwrap();
        assert_eq!(hand_limit(&state,&catalog,B).unwrap(), HandLimit::Limited(state.player(B).unwrap().max_hand_size));
    }

    #[test]
    fn controller_plus_two_and_opponent_minus_two_apply_per_scope() {
        let catalog = test_catalog();
        let state = State::from_fixture(
            &catalog,
            fixture_with(vec![(ADVISOR, A), (LOCUST_MISER, A)]),
        )
        .unwrap();
        let base_a = state.player(A).unwrap().max_hand_size;
        let base_b = state.player(B).unwrap().max_hand_size;
        assert_eq!(
            hand_limit(&state, &catalog, A).unwrap(),
            HandLimit::Limited(base_a + 2)
        );
        assert_eq!(
            hand_limit(&state, &catalog, B).unwrap(),
            HandLimit::Limited(base_b.saturating_sub(2))
        );
    }

    #[test]
    fn stacking_plus_two_and_minus_three_combines_additively_and_floors_at_zero() {
        let catalog = test_catalog();
        let stacked = State::from_fixture(
            &catalog,
            fixture_with(vec![(ADVISOR, A), (THOUGHT_EATER, A)]),
        )
        .unwrap();
        let base_a = stacked.player(A).unwrap().max_hand_size;
        assert_eq!(
            hand_limit(&stacked, &catalog, A).unwrap(),
            HandLimit::Limited(base_a.saturating_sub(1))
        );

        let floored = State::from_fixture(
            &catalog,
            fixture_with(vec![
                (THOUGHT_DEVOURER, A),
                (THOUGHT_EATER, A),
                (THOUGHT_NIBBLER, A),
            ]),
        )
        .unwrap();
        assert_eq!(
            hand_limit(&floored, &catalog, A).unwrap(),
            HandLimit::Limited(0)
        );

        // Summing before clamping keeps stacking commutative (-7 + 2 == base - 5).
        let commutative = State::from_fixture(
            &catalog,
            fixture_with(vec![(JIN_GITAXIAS, A), (ADVISOR, B)]),
        )
        .unwrap();
        let base_b = commutative.player(B).unwrap().max_hand_size;
        assert_eq!(
            hand_limit(&commutative, &catalog, B).unwrap(),
            HandLimit::Limited(base_b.saturating_sub(5))
        );
    }

    #[test]
    fn cr402_2_unlimited_hand_size_beats_jin_gitaxias_minus_seven() {
        let catalog = test_catalog();
        // Put Jin-Gitaxias before Reliquary Tower to confirm order-independent CR 402.2 precedence.
        let mut state = State::from_fixture(
            &catalog,
            fixture_with(vec![(JIN_GITAXIAS, A), (TOWER, B)]),
        )
        .unwrap();
        let tower_ref = permanent_ref(&state, TOWER);
        assert_eq!(
            hand_limit(&state, &catalog, B).unwrap(),
            HandLimit::Unlimited
        );

        // Removing Reliquary Tower immediately exposes Jin-Gitaxias's -7 penalty.
        state.move_object(tower_ref, Zone::Graveyard, None).unwrap();
        let base_b = state.player(B).unwrap().max_hand_size;
        assert_eq!(
            hand_limit(&state, &catalog, B).unwrap(),
            HandLimit::Limited(base_b.saturating_sub(7))
        );
    }

    #[test]
    fn ability_loss_and_phasing_remove_hand_size_adjustment() {
        let catalog = test_catalog();
        let mut state = State::from_fixture(
            &catalog,
            fixture_with(vec![(ADVISOR, A), (HUMBLE_EQUIP, A)]),
        )
        .unwrap();
        let base_a = state.player(A).unwrap().max_hand_size;
        let advisor_ref = permanent_ref(&state, ADVISOR);
        let equip_ref = permanent_ref(&state, HUMBLE_EQUIP);

        assert_eq!(
            hand_limit(&state, &catalog, A).unwrap(),
            HandLimit::Limited(base_a + 2)
        );

        // Attaching RemoveAllAbilities suppresses Trusted Advisor's +2 adjustment.
        state.attach_to_object(equip_ref, advisor_ref).unwrap();
        assert_eq!(
            hand_limit(&state, &catalog, A).unwrap(),
            HandLimit::Limited(base_a)
        );

        // Phasing out the equipment restores the adjustment; phasing out the advisor suppresses it.
        state.object_mut(equip_ref).unwrap().phased_out = true;
        assert_eq!(
            hand_limit(&state, &catalog, A).unwrap(),
            HandLimit::Limited(base_a + 2)
        );
        state.object_mut(advisor_ref).unwrap().phased_out = true;
        assert_eq!(
            hand_limit(&state, &catalog, A).unwrap(),
            HandLimit::Limited(base_a)
        );
    }

    #[test]
    fn validation_rejects_zero_out_of_bounds_and_non_permanent_adjustments() {
        let zero = adjustment_creature(ADVISOR, "Zero Delta", ManaColor::Blue, 0, "controller");
        let zero_err = fixture_catalog_v6(vec![zero]).unwrap_err().to_string();
        assert!(zero_err.contains("hand-size adjustment delta"), "{zero_err}");

        let too_large =
            adjustment_creature(ADVISOR, "Huge Delta", ManaColor::Blue, 101, "controller");
        let bounds_err = fixture_catalog_v6(vec![too_large]).unwrap_err().to_string();
        assert!(
            bounds_err.contains("hand-size adjustment delta"),
            "{bounds_err}"
        );

        let mut instant = base_card(
            ADVISOR,
            "Bad Instant",
            CardType::Instant,
            ManaColor::Blue,
            0,
            1,
        );
        instant.abilities[0].instructions = vec![Operation::Draw { amount: 1 }];
        instant.abilities.push(AbilityDefinition {
            id: format!("{ADVISOR}:fixture:hand_size"),
            kind: hand_size_kind(-2, "opponents"),
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        let instant_err = fixture_catalog_v6(vec![instant]).unwrap_err().to_string();
        assert!(
            instant_err.contains("unsupported static ability form"),
            "{instant_err}"
        );
    }
}
