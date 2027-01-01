//! W8_HOOKLIST:
//! - `src/game/effects.rs` (this crate uses `effects.rs` + `effects/`, not `effects/mod.rs`):
//!   - Add `pub mod w8_attached_ops;` alongside the other `pub mod w9_*;` declarations.
//!   - In `resolve_next_instruction`, dispatch attached-permanent operations to:
//!     - `attached_permanent::tap_attached(state, catalog, entry, source, required_types, required_color)`
//!     - `attached_permanent::untap_attached(state, catalog, entry, source, required_types, required_color)`
//!     - `attached_permanent::add_counters_attached(state, catalog, entry, source, required_types, required_color, counter, amount)`
//!     - `attached_permanent::modify_attached_eot(state, catalog, entry, source, required_types, required_color, modifier)`
//!     - `attached_permanent::regenerate_attached(state, catalog, entry, source, required_types, required_color)`
//!     wrapping the boolean / non-empty-receipt result via `completed(changed)`.
//! - `src/game/events.rs` & `src/game/events/destruction_regeneration.rs` (future hook for untargeted attached regeneration):
//!   - Add `EventKind::RegenerationAttachedShieldCreated { subject, creator, stack, expires_in_turn }`
//!     and `pub fn grant_attached_regeneration_shield(state, catalog, entry, host)` so untargeted
//!     "Regenerate enchanted/equipped permanent" abilities can create journal-validated regeneration
//!     shields without requiring an announced `Target::Object { object: host }` slot.
//!
//! CR-faithful runtime executor helpers for operations that act on a source
//! permanent's live attached object (`source.attached_to` -> `AttachmentTarget::Object(host)`).
//!
//! Reuses existing read-only/public APIs:
//! - `State::object` for live permanent and attachment-edge resolution
//! - `layers::current_characteristics` for live layered type and color checks
//! - `events::commit_ordinary_taps` for atomic tap/untap commits, stun-counter
//!   replacement (CR 122.1d), `TapChanged` receipts, and observer publishing
//! - `events::prepare_resolved_counters` / `events::commit_counters_with_catalog`
//!   for validated counter placement receipts and trigger discovery
//! - `layers::add_until_end_of_turn` for continuous EOT modifiers (CR 611.2c, CR 613)
//! - `events::grant_regeneration_shield` when the host matches an announced target slot

#![allow(dead_code)]

use super::{cause, effect_error, invalid_artifact};
use crate::game::artifacts::{CardType, Catalog, CounterKind, ManaColor};
use crate::game::events::{
    self, CommittedTapCause, CounterDirection, CounterReceipt, ResolvedCounterLeg,
};
use crate::game::layers::{self, Modifier};
use crate::game::scheduler::StackEntry;
use crate::game::state::{AttachmentTarget, ObjectRef, State, Zone};
use crate::game::wire::{Error, ErrorCode, Target};

/// Resolve the live battlefield permanent currently attached to by `source`.
///
/// Fizzles cleanly to `Ok(None)` if:
/// - `source` is stale, unknown, phased out, or no longer on the battlefield
/// - `source.attached_to` is `None` or points to a player (`AttachmentTarget::Player`)
/// - the attached host object is stale, unknown, phased out, or off the battlefield
/// - live layered characteristics for the host are unavailable
/// - the host no longer has all `required_types`
/// - `required_color` is `Some(color)` and the host no longer matches `color`
///   (`ManaColor::Colorless` matches when `facts.colors.is_empty()`; chromatic
///   colors match when `facts.colors.contains(&color)`)
pub fn resolve_attached_permanent(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    required_types: &[CardType],
    required_color: Option<ManaColor>,
) -> Result<Option<ObjectRef>, Error> {
    let Ok(source_card) = state.object(source) else {
        return Ok(None);
    };
    if source_card.zone != Zone::Battlefield || source_card.phased_out {
        return Ok(None);
    }
    let Some(AttachmentTarget::Object(host)) = source_card.attached_to else {
        return Ok(None);
    };
    let Ok(host_card) = state.object(host) else {
        return Ok(None);
    };
    if host_card.zone != Zone::Battlefield || host_card.phased_out {
        return Ok(None);
    }
    let Some(facts) = layers::current_characteristics(state, catalog, host)? else {
        return Ok(None);
    };
    if facts.zone != Zone::Battlefield {
        return Ok(None);
    }
    if !required_types
        .iter()
        .all(|card_type| facts.has_type(*card_type))
    {
        return Ok(None);
    }
    if let Some(color) = required_color {
        let color_matches = if color == ManaColor::Colorless {
            facts.colors.is_empty()
        } else {
            facts.colors.contains(&color)
        };
        if !color_matches {
            return Ok(None);
        }
    }
    Ok(Some(host))
}

fn set_attached_tap_state(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    source: ObjectRef,
    required_types: &[CardType],
    required_color: Option<ManaColor>,
    tapped: bool,
) -> Result<bool, Error> {
    let Some(host) =
        resolve_attached_permanent(state, catalog, source, required_types, required_color)?
    else {
        return Ok(false);
    };
    let card = state
        .object(host)
        .map_err(|error| effect_error(entry, error))?;
    if card.face_down || card.tapped == tapped {
        return Ok(false);
    }
    let emitted = events::commit_ordinary_taps(
        state,
        catalog,
        &[host],
        tapped,
        CommittedTapCause::Effect,
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(!emitted.is_empty())
}

/// Tap the live permanent attached to by `source` through
/// `events::commit_ordinary_taps`. Returns `Ok(false)` on fizzle or no-op.
pub fn tap_attached(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    source: ObjectRef,
    required_types: &[CardType],
    required_color: Option<ManaColor>,
) -> Result<bool, Error> {
    set_attached_tap_state(
        state,
        catalog,
        entry,
        source,
        required_types,
        required_color,
        true,
    )
}

/// Untap the live permanent attached to by `source` through
/// `events::commit_ordinary_taps` (preserving CR 122.1d stun-counter
/// replacement). Returns `Ok(false)` on fizzle or no-op.
pub fn untap_attached(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    source: ObjectRef,
    required_types: &[CardType],
    required_color: Option<ManaColor>,
) -> Result<bool, Error> {
    set_attached_tap_state(
        state,
        catalog,
        entry,
        source,
        required_types,
        required_color,
        false,
    )
}

/// Place `amount` counters of `counter` on the live permanent attached to by
/// `source`, committing through `events::prepare_resolved_counters` and
/// `events::commit_counters_with_catalog`.
///
/// Under CR 614.6 / CR 122.6, `amount == 0` is a no-op returning `Ok(vec![])`.
pub fn add_counters_attached(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    source: ObjectRef,
    required_types: &[CardType],
    required_color: Option<ManaColor>,
    counter: CounterKind,
    amount: u32,
) -> Result<Vec<CounterReceipt>, Error> {
    if amount == 0 {
        return Ok(Vec::new());
    }
    let Some(host) =
        resolve_attached_permanent(state, catalog, source, required_types, required_color)?
    else {
        return Ok(Vec::new());
    };
    let prepared = events::prepare_resolved_counters_with_actor(
        state,
        vec![ResolvedCounterLeg {
            object: host,
            counter,
            direction: CounterDirection::Place,
            amount,
            cause: cause(entry),
        }],
        Some(entry.object.controller),
    )
    .map_err(|error| effect_error(entry, error))?;
    events::commit_counters_with_catalog(state, catalog, prepared)
        .map_err(|error| effect_error(entry, error))
}

/// Register a continuous until-end-of-turn modifier on the live permanent
/// attached to by `source` through `layers::add_until_end_of_turn`.
///
/// Validates `modifier` upfront even when resolution fizzles. If `modifier`
/// changes power or toughness and the live host is no longer a creature,
/// fizzles cleanly to `Ok(false)`.
pub fn modify_attached_eot(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    source: ObjectRef,
    required_types: &[CardType],
    required_color: Option<ManaColor>,
    modifier: &Modifier,
) -> Result<bool, Error> {
    if !modifier.is_valid() {
        return Err(effect_error(
            entry,
            invalid_artifact("invalid attached-permanent modifier"),
        ));
    }
    let Some(host) =
        resolve_attached_permanent(state, catalog, source, required_types, required_color)?
    else {
        return Ok(false);
    };
    if modifier.power != 0 || modifier.toughness != 0 {
        let Some(facts) = layers::current_characteristics(state, catalog, host)
            .map_err(|error| effect_error(entry, error))?
        else {
            return Ok(false);
        };
        if !facts.has_type(CardType::Creature) {
            return Ok(false);
        }
    }
    layers::add_until_end_of_turn(state, catalog, host, modifier.clone())
        .map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

/// Grant a regeneration shield to the live permanent attached to by `source`.
///
/// Fizzles cleanly to `Ok(false)` when `source` is detached, off the
/// battlefield, or the host no longer satisfies `required_types` /
/// `required_color`.
///
/// When `entry.object.targets` carries an announced `Target::Object { object }`
/// slot matching the resolved host, delegates directly to
/// `events::grant_regeneration_shield` so journal validation passes unmodified.
/// Untargeted attached regeneration requires the new receipt variant noted in
/// `W8_HOOKLIST` and fails closed with `ErrorCode::UnsupportedCapability` rather
/// than forging a shield receipt.
pub fn regenerate_attached(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    source: ObjectRef,
    required_types: &[CardType],
    required_color: Option<ManaColor>,
) -> Result<bool, Error> {
    let Some(host) =
        resolve_attached_permanent(state, catalog, source, required_types, required_color)?
    else {
        return Ok(false);
    };
    let Some(slot) = entry
        .object
        .targets
        .iter()
        .position(|target| *target == Target::Object { object: host })
    else {
        return Err(effect_error(
            entry,
            Error::new(
                ErrorCode::UnsupportedCapability,
                "untargeted attached regeneration requires events::grant_attached_regeneration_shield",
            ),
        ));
    };
    events::grant_regeneration_shield(state, catalog, entry, slot)
        .map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationCost, ActivationResult, ActivationSpec,
        ActivationTiming, AuraEnchant, CardDefinition, CardProvenance, Keyword, ManaCost,
        ManaOutput, ObjectPredicate, Operation, TargetRequirement, fixture_catalog_v6_with_tokens,
    };
    use crate::game::events::{EventId, EventKind};
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, StackId};
    use ring::digest::{SHA256, digest};

    const ACTOR: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const CREATURE_ID: &str = "36000000-0000-0000-0000-000000000001";
    const LAND_ID: &str = "36000000-0000-0000-0000-000000000002";
    const AURA_ID: &str = "36000000-0000-0000-0000-000000000003";
    const REGEN_ABILITY_ID: &str = "36000000-0000-0000-0000-000000000003:regen";

    fn card_def(id: &str, name: &str, card_type: CardType) -> CardDefinition {
        let is_creature = card_type == CardType::Creature;
        let is_land = card_type == CardType::Land;
        let is_aura = id == AURA_ID;
        let pin = "3".repeat(64);
        let aura_enchant = is_aura.then(|| AuraEnchant {
            ability: format!("{AURA_ID}:static:front:n1"),
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                exclude_source: true,
                ..ObjectPredicate::default()
            }),
            player: None,
        });
        let abilities = if is_aura {
            let spell_target = aura_enchant
                .as_ref()
                .expect("aura enchant declaration")
                .target_requirement();
            vec![
                AbilityDefinition {
                    id: format!("{id}:spell"),
                    kind: AbilityKind::Spell,
                    targets: vec![spell_target],
                    instructions: vec![],
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
                AbilityDefinition {
                    id: REGEN_ABILITY_ID.into(),
                    kind: AbilityKind::Activated {
                        activation: ActivationSpec {
                            access: Default::default(),
                            spend_restriction: None,
                            requirements: Default::default(),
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
                            result: ActivationResult::Stack,
                        },
                    },
                    targets: vec![TargetRequirement::Creature],
                    instructions: vec![Operation::Regenerate { target: 0 }],
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
            ]
        } else if is_land {
            vec![AbilityDefinition {
                id: format!("{id}:mana"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: Default::default(),
                        spend_restriction: None,
                        requirements: Default::default(),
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
                        result: ActivationResult::Mana(ManaOutput::FixedBundle([
                            0, 0, 0, 0, 0, 1,
                        ])),
                    },
                },
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }]
        } else {
            vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }]
        };
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types: vec![card_type],
            legendary: false,
            basic: is_land,
            token: false,
            subtypes: if is_aura {
                vec!["aura".into()]
            } else {
                vec![]
            },
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: if is_creature {
                vec![ManaColor::Green]
            } else {
                vec![]
            },
            color_identity: if is_creature {
                vec![ManaColor::Green]
            } else {
                vec![]
            },
            mana_cost: if is_creature {
                Some(ManaCost {
                    generic: 1,
                    colored: [0, 0, 0, 0, 1, 0],
                })
            } else if is_aura {
                Some(ManaCost {
                    generic: 1,
                    colored: [0; 6],
                })
            } else {
                None
            },
            aura_enchant,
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

    fn setup() -> (Catalog, State, ObjectRef, ObjectRef) {
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                card_def(CREATURE_ID, "Attached Host Bear", CardType::Creature),
                card_def(LAND_ID, "Attached Host Land", CardType::Land),
                card_def(AURA_ID, "Attached Test Aura", CardType::Enchantment),
            ],
            vec![],
        )
        .unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-w8-attached-ops".into(),
                seed: 36,
                first_player: ACTOR,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: CREATURE_ID.into(),
                        owner: ACTOR,
                        controller: ACTOR,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: AURA_ID.into(),
                        owner: ACTOR,
                        controller: ACTOR,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let refs = state
            .objects_in(ACTOR, Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect::<Vec<_>>();
        let (host, aura) = (refs[0], refs[1]);
        state.attach_to_object(aura, host).unwrap();
        (catalog, state, aura, host)
    }

    fn make_entry(
        source: ObjectRef,
        ability: Option<&str>,
        targets: Vec<Target>,
        action_announcement: Option<EventId>,
    ) -> StackEntry {
        StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement,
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
                controller: ACTOR,
                kind: StackKind::ActivatedAbility,
                source: Some(source),
                program: ProgramRef {
                    card: AURA_ID.into(),
                    ability: ability.map(str::to_owned),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    fn snapshot_sha256(state: &State, catalog: &Catalog) -> Vec<u8> {
        let bytes = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        digest(&SHA256, &bytes).as_ref().to_vec()
    }

    #[test]
    fn attached_ops_apply_tap_counters_eot_modify_untap_and_regenerate() {
        let (catalog, mut state, aura, host) = setup();
        let entry = make_entry(aura, None, vec![], None);

        assert_eq!(
            resolve_attached_permanent(
                &state,
                &catalog,
                aura,
                &[CardType::Creature],
                Some(ManaColor::Green),
            )
            .unwrap(),
            Some(host)
        );

        assert!(
            tap_attached(&mut state, &catalog, &entry, aura, &[CardType::Creature], None).unwrap()
        );
        assert!(state.object(host).unwrap().tapped);
        assert!(
            !tap_attached(&mut state, &catalog, &entry, aura, &[CardType::Creature], None).unwrap()
        );

        let receipts = add_counters_attached(
            &mut state,
            &catalog,
            &entry,
            aura,
            &[CardType::Creature],
            Some(ManaColor::Green),
            CounterKind::PlusOnePlusOne,
            2,
        )
        .unwrap();
        assert_eq!(receipts.len(), 1);
        assert_eq!(state.object(host).unwrap().counters.get("+1/+1"), Some(&2));
        assert!(
            add_counters_attached(
                &mut state,
                &catalog,
                &entry,
                aura,
                &[CardType::Creature],
                None,
                CounterKind::PlusOnePlusOne,
                0,
            )
            .unwrap()
            .is_empty()
        );

        let modifier = Modifier {
            granted_abilities: Vec::new(),
            power: 3,
            toughness: 1,
            keywords: vec![Keyword::Flying],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        };
        assert!(
            modify_attached_eot(
                &mut state,
                &catalog,
                &entry,
                aura,
                &[CardType::Creature],
                Some(ManaColor::Green),
                &modifier,
            )
            .unwrap()
        );
        let facts = layers::current_characteristics(&state, &catalog, host)
            .unwrap()
            .unwrap();
        assert_eq!(facts.power, Some(7));
        assert_eq!(facts.toughness, Some(5));
        assert!(facts.has_keyword(Keyword::Flying));

        assert!(
            untap_attached(&mut state, &catalog, &entry, aura, &[CardType::Creature], None)
                .unwrap()
        );
        assert!(!state.object(host).unwrap().tapped);

        let targets = vec![Target::Object { object: host }];
        let activation = events::emit(
            &mut state,
            EventKind::AbilityActivated {
                seat: ACTOR,
                source: aura,
                ability: REGEN_ABILITY_ID.into(),
                targets: targets.clone(),
                spent: [0; 6],
                spent_sources: Vec::new(),
            },
        )
        .unwrap();
        let regen_entry = make_entry(aura, Some(REGEN_ABILITY_ID), targets, Some(activation));
        state.scheduler.stack.push(regen_entry.clone());
        assert!(
            regenerate_attached(
                &mut state,
                &catalog,
                &regen_entry,
                aura,
                &[CardType::Creature],
                Some(ManaColor::Green),
            )
            .unwrap()
        );
        assert!(events::events_after(&state, EventId(0)).iter().any(|event| {
            matches!(
                event.kind,
                EventKind::RegenerationShieldCreated {
                    subject,
                    creator,
                    stack,
                    slot: 0,
                    ..
                } if subject == host && creator == ACTOR && stack == StackId(1)
            )
        }));
    }

    #[test]
    fn detached_and_off_battlefield_source_fizzle_cleanly() {
        let (catalog, mut state, aura, host) = setup();
        let entry = make_entry(aura, None, vec![], None);
        let modifier = Modifier {
            granted_abilities: Vec::new(),
            power: 1,
            toughness: 1,
            keywords: vec![],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        };

        state.detach(aura).unwrap();
        assert_eq!(
            resolve_attached_permanent(&state, &catalog, aura, &[CardType::Creature], None)
                .unwrap(),
            None
        );
        assert!(
            !tap_attached(&mut state, &catalog, &entry, aura, &[CardType::Creature], None).unwrap()
        );
        assert!(
            !untap_attached(&mut state, &catalog, &entry, aura, &[CardType::Creature], None)
                .unwrap()
        );
        assert!(
            add_counters_attached(
                &mut state,
                &catalog,
                &entry,
                aura,
                &[CardType::Creature],
                None,
                CounterKind::PlusOnePlusOne,
                1,
            )
            .unwrap()
            .is_empty()
        );
        assert!(
            !modify_attached_eot(
                &mut state,
                &catalog,
                &entry,
                aura,
                &[CardType::Creature],
                None,
                &modifier,
            )
            .unwrap()
        );
        assert!(
            !regenerate_attached(&mut state, &catalog, &entry, aura, &[CardType::Creature], None)
                .unwrap()
        );
        assert!(!state.object(host).unwrap().tapped);

        // Source leaving battlefield also fizzles even if attached_to were stale.
        state.attach_to_object(aura, host).unwrap();
        state.object_mut(aura).unwrap().zone = Zone::Graveyard;
        assert_eq!(
            resolve_attached_permanent(&state, &catalog, aura, &[], None).unwrap(),
            None
        );
    }

    #[test]
    fn host_type_and_color_mismatch_fizzle_and_untargeted_regen_fails_closed() {
        let (catalog, mut state, aura, host) = setup();
        let entry = make_entry(aura, None, vec![], None);

        // Color mismatch fizzles against a green host.
        assert_eq!(
            resolve_attached_permanent(
                &state,
                &catalog,
                aura,
                &[CardType::Creature],
                Some(ManaColor::Red),
            )
            .unwrap(),
            None
        );
        assert_eq!(
            resolve_attached_permanent(
                &state,
                &catalog,
                aura,
                &[CardType::Creature],
                Some(ManaColor::Colorless),
            )
            .unwrap(),
            None
        );

        // Untargeted attached regeneration fails closed instead of forging a shield.
        let err = regenerate_attached(
            &mut state,
            &catalog,
            &entry,
            aura,
            &[CardType::Creature],
            Some(ManaColor::Green),
        )
        .unwrap_err();
        assert_eq!(err.code, ErrorCode::UnsupportedCapability);

        // Host changes from green creature to colorless land.
        state.object_mut(host).unwrap().definition = LAND_ID.into();
        assert_eq!(
            resolve_attached_permanent(&state, &catalog, aura, &[CardType::Creature], None)
                .unwrap(),
            None
        );
        assert!(
            !tap_attached(&mut state, &catalog, &entry, aura, &[CardType::Creature], None).unwrap()
        );
        assert!(
            !modify_attached_eot(
                &mut state,
                &catalog,
                &entry,
                aura,
                &[],
                None,
                &Modifier {
                    granted_abilities: Vec::new(),
                    power: 2,
                    toughness: 2,
                    keywords: vec![],
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
            )
            .unwrap()
        );
        assert_eq!(
            resolve_attached_permanent(
                &state,
                &catalog,
                aura,
                &[CardType::Land],
                Some(ManaColor::Colorless),
            )
            .unwrap(),
            Some(host)
        );
        assert!(
            !events::events_after(&state, EventId(0))
                .iter()
                .any(|event| matches!(event.kind, EventKind::TapChanged { .. }))
        );
    }

    #[test]
    fn replay_and_snapshot_hash_are_deterministic() {
        let run = || {
            let (catalog, mut state, aura, _host) = setup();
            let entry = make_entry(aura, None, vec![], None);
            assert!(
                tap_attached(&mut state, &catalog, &entry, aura, &[CardType::Creature], None)
                    .unwrap()
            );
            assert_eq!(
                add_counters_attached(
                    &mut state,
                    &catalog,
                    &entry,
                    aura,
                    &[CardType::Creature],
                    Some(ManaColor::Green),
                    CounterKind::PlusOnePlusOne,
                    1,
                )
                .unwrap()
                .len(),
                1
            );
            assert!(
                modify_attached_eot(
                    &mut state,
                    &catalog,
                    &entry,
                    aura,
                    &[CardType::Creature],
                    None,
                    &Modifier {
                        granted_abilities: Vec::new(),
                        power: 2,
                        toughness: 0,
                        keywords: vec![Keyword::Flying],
                        remove_keywords: Vec::new(),
                        protection: Vec::new(),
                    },
                )
                .unwrap()
            );
            assert!(
                untap_attached(&mut state, &catalog, &entry, aura, &[CardType::Creature], None)
                    .unwrap()
            );
            let hash = snapshot_sha256(&state, &catalog);
            let snap = state.snapshot(catalog.fingerprint());
            (snap, hash)
        };

        let (snap_a, hash_a) = run();
        let (snap_b, hash_b) = run();
        assert_eq!(snap_a, snap_b);
        assert_eq!(hash_a, hash_b);
        let _ = OPPONENT;
    }
}
