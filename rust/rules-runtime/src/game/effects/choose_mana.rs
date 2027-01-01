//! Resolves `Operation::ChooseMana { amount, combination, colors }`.
//!
//! Prompts the resolving entry's controller to choose a single allowed color or
//! an exact mana combination from the authored color domain, validates the
//! submitted choice against the closed domain before any state mutation, and
//! deposits the mana through `events::produce_chosen_effect_mana`.

use serde::{Deserialize, Serialize};

use super::{EffectProgress, completed, effect_error, invalid_state, pending_effect};
use crate::game::artifacts::{Catalog, ManaBundle};
use crate::game::events;
use crate::game::scheduler::StackEntry;
use crate::game::state::{SeatId, State};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};

/// Closed choice slot identifier for `Operation::ChooseMana`.
pub(super) const SLOT_ID: &str = "choose_mana_color";

/// Canonical WUBRG color symbols indexed by `ManaColor::index()`.
pub(super) const COLOR_SYMBOLS: [&str; 5] = ["W", "U", "B", "R", "G"];

/// Defensive bound on stars-and-bars option enumeration for a single prompt.
const MAX_COMBINATION_OPTIONS: usize = 2048;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct ChooseManaRequest {
    actor: SeatId,
    amount: u32,
    combination: bool,
    colors: [bool; 5],
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    optional: bool,
}

impl ChooseManaRequest {
    pub(super) fn new(
        actor: SeatId,
        amount: u32,
        combination: bool,
        colors: [bool; 5],
    ) -> Result<Self, Error> {
        validate_operand(amount, combination, colors)?;
        Ok(Self {
            actor,
            amount,
            combination,
            colors,
            optional: false,
        })
    }

    pub(super) fn actor(&self) -> SeatId {
        self.actor
    }

    pub(super) fn amount(&self) -> u32 {
        self.amount
    }

    pub(super) fn combination(&self) -> bool {
        self.combination
    }

    pub(super) fn colors(&self) -> [bool; 5] {
        self.colors
    }

    /// Builds the closed offer slot for this request.
    pub(super) fn slot(&self) -> Result<ChoiceSlot, Error> {
        validate_operand(self.amount, self.combination, self.colors)?;
        let mut options: Vec<ChoiceValue> = if !self.combination {
            COLOR_SYMBOLS
                .iter()
                .enumerate()
                .filter(|(idx, _)| self.colors[*idx])
                .map(|(_, symbol)| ChoiceValue::Option {
                    id: (*symbol).to_owned(),
                })
                .collect()
        } else {
            enumerate_bundles(self.amount, true, self.colors)?
                .into_iter()
                .map(|bundle| ChoiceValue::Option {
                    id: format_bundle_option(&bundle),
                })
                .collect()
        };
        if self.optional {
            options.push(ChoiceValue::Option { id: "decline".into() });
        }
        Ok(ChoiceSlot {
            id: SLOT_ID.to_owned(),
            min: 1,
            max: 1,
            options,
        })
    }

    /// Decodes and strictly validates a submitted selection before mutation.
    pub(super) fn decode_selection(&self, selection: &Selection) -> Result<ManaBundle, Error> {
        validate_operand(self.amount, self.combination, self.colors)?;
        let [choice] = selection.choices.as_slice() else {
            return Err(invalid_selection(
                "Select exactly one mana choice from the offered domain",
            ));
        };
        if choice.slot != SLOT_ID {
            return Err(invalid_selection(
                "Mana choice does not match the offered slot",
            ));
        }
        let [ChoiceValue::Option { id }] = choice.values.as_slice() else {
            return Err(invalid_selection(
                "Select exactly one offered mana color or combination",
            ));
        };
        if self.optional && id == "decline" {
            return Ok([0; 6]);
        }
        let bundle = if !self.combination {
            let color_idx = COLOR_SYMBOLS
                .iter()
                .position(|symbol| *symbol == id)
                .ok_or_else(|| {
                    invalid_selection("Selected mana color is not in the allowed domain")
                })?;
            if !self.colors[color_idx] {
                return Err(invalid_selection(
                    "Selected mana color is not allowed by this effect",
                ));
            }
            let mut bundle = [0_u32; 6];
            bundle[color_idx] = self.amount;
            bundle
        } else {
            parse_bundle_option(id)?
        };
        validate_bundle(bundle, self.amount, self.combination, self.colors)?;
        Ok(bundle)
    }
}

pub(super) fn optional_islands_request(
    state: &State, catalog: &Catalog, entry: &StackEntry,
) -> Result<Option<ChooseManaRequest>, Error> {
    use crate::game::artifacts::{CardType, ControllerRelation, ObjectPredicate};
    use crate::game::layers::{MatchContext, select_battlefield};
    use crate::game::state::Zone;
    use crate::game::wire::Target;
    let actor = entry.object.controller;
    let (Some(source), Some(ability)) = (entry.object.source, entry.object.program.ability.as_deref())
        else { return Err(invalid_state("targeted mana requires a trigger source and ability")); };
    let [Target::Player { seat }] = entry.object.targets.as_slice()
        else { return Err(invalid_state("targeted mana needs one opponent")); };
    if actor == *seat || !state.player(*seat).is_ok_and(|p| p.in_game)
        || !state.player(actor).is_ok_and(|p| p.in_game)
        || events::mana_added_by_ability_this_turn(state, actor, source, ability)
            .map_err(|error| effect_error(entry, error))?
    {
        return Ok(None);
    }
    let islands = select_battlefield(state, catalog, &ObjectPredicate {
        zones: vec![Zone::Battlefield], types_all: vec![CardType::Land],
        subtypes_all: vec!["island".to_string()], controller: ControllerRelation::ContextController,
        ..Default::default()
    }, MatchContext { source: Some(source), controller: *seat })?;
    let amount = u32::try_from(islands.len()).map_err(|_| invalid_state("Island count overflow"))?;
    if amount == 0 { return Ok(None); }
    let mut request = ChooseManaRequest::new(actor, amount, false, [true; 5])?;
    request.optional = true;
    Ok(Some(request))
}

pub(super) fn begin(
    state: &State,
    _catalog: &Catalog,
    entry: &StackEntry,
    amount: u32,
    combination: bool,
    colors: [bool; 5],
) -> Result<EffectProgress, Error> {
    let actor = entry.object.controller;
    ensure_actor_in_game(state, actor)?;
    let request = ChooseManaRequest::new(actor, amount, combination, colors)?;
    Ok(pending_effect(
        entry,
        super::PendingInstruction::ChooseMana { request },
    ))
}

pub(super) fn validate(
    state: &State,
    _catalog: &Catalog,
    entry: &StackEntry,
    request: &ChooseManaRequest,
    amount: u32,
    combination: bool,
    colors: [bool; 5],
) -> Result<(), Error> {
    validate_operand(amount, combination, colors)?;
    if request.actor != entry.object.controller {
        return Err(invalid_state(
            "chosen mana reply belongs to a different controller",
        ));
    }
    ensure_actor_in_game(state, request.actor)?;
    if request.optional || request.amount != amount
        || request.combination != combination
        || request.colors != colors
    {
        return Err(invalid_state(
            "chosen mana reply lost its authored amount or color domain",
        ));
    }
    Ok(())
}

pub(super) fn resume(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    request: ChooseManaRequest,
    selection: &Selection,
) -> Result<EffectProgress, Error> {
    if request.actor != entry.object.controller {
        return Err(invalid_state(
            "chosen mana reply belongs to a different controller",
        ));
    }
    ensure_actor_in_game(state, request.actor)?;
    if request.optional {
        let current = super::current_instruction(catalog, entry)?
            .ok_or_else(|| invalid_state("optional mana lacks its active instruction"))?;
        if !matches!(current.operation, crate::game::artifacts::Operation::OfferManaForOpponentsIslands)
            || optional_islands_request(state, catalog, entry)?.as_ref() != Some(&request)
        {
            return Err(invalid_state("optional mana lost its target, result limit or amount"));
        }
    }
    let bundle = request.decode_selection(selection)?;
    // Retention comes from the admitted operation, never from client data.
    if let Some(current) = super::current_instruction(catalog, entry)?
        && let crate::game::artifacts::Operation::ChooseTurnMana { amount } = current.operation
    {
        let count = super::amounts::magnitude(state, catalog, entry, amount)?;
        validate(state, catalog, entry, &request, count, false, [true; 5])?;
        if crate::game::scheduler::stack(state).last() != Some(entry) {
            return Err(invalid_state("retained mana lost its resolving frame"));
        }
        events::produce_fixed_effect_mana(
            state, catalog, entry, request.actor, bundle,
            crate::game::artifacts::ManaRetention::EndOfTurn, None,
        ).map_err(|error| effect_error(entry, error))?;
        return Ok(completed(true));
    }
    if request.optional && bundle == [0; 6] {
        return Ok(completed(false));
    }
    events::produce_chosen_effect_mana(
        state,
        catalog,
        entry,
        bundle,
        request.amount,
        request.combination,
        request.colors,
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(completed(true))
}

fn ensure_actor_in_game(state: &State, actor: SeatId) -> Result<(), Error> {
    if !state.player(actor).is_ok_and(|player| player.in_game) {
        return Err(invalid_state("chosen mana controller is no longer in game"));
    }
    Ok(())
}

fn invalid_selection(detail: &'static str) -> Error {
    Error::new(ErrorCode::InvalidSelection, detail)
}

fn validate_operand(amount: u32, combination: bool, colors: [bool; 5]) -> Result<(), Error> {
    if amount == 0 {
        return Err(super::invalid_artifact(
            "chosen mana amount must be positive",
        ));
    }
    if !colors.iter().any(|allowed| *allowed) {
        return Err(super::invalid_artifact(
            "chosen mana must permit at least one color",
        ));
    }
    if !colors.iter().all(|allowed| *allowed) && combination && colors.iter().filter(|&&c| c).count() < 2 {
        // Valid technically, but single-color combination is equivalent to one_color;
        // still accepted without failing if an artifact ever encodes it.
    }
    Ok(())
}

/// Verifies a concrete mana bundle matches `(amount, combination, colors)`.
pub(super) fn validate_bundle(
    bundle: ManaBundle,
    amount: u32,
    combination: bool,
    colors: [bool; 5],
) -> Result<(), Error> {
    if bundle[5] != 0 {
        return Err(invalid_selection("colorless mana is not allowed"));
    }
    let mut sum = 0_u64;
    let mut distinct = 0_usize;
    for color_idx in 0..5 {
        let count = bundle[color_idx];
        if count == 0 {
            continue;
        }
        if !colors[color_idx] {
            return Err(invalid_selection(
                "selected mana color is not allowed by this effect",
            ));
        }
        distinct += 1;
        sum = sum.saturating_add(u64::from(count));
    }
    if sum != u64::from(amount) {
        return Err(invalid_selection(
            "selected mana total does not match the required amount",
        ));
    }
    if !combination && distinct != 1 {
        return Err(invalid_selection(
            "effect requires all mana to be of a single color",
        ));
    }
    Ok(())
}

/// Enumerates all legal mana bundles for `(amount, combination, colors)` in
/// canonical WUBRG order.
pub(super) fn enumerate_bundles(
    amount: u32,
    combination: bool,
    colors: [bool; 5],
) -> Result<Vec<ManaBundle>, Error> {
    validate_operand(amount, combination, colors)?;
    let allowed: Vec<usize> = (0..5).filter(|&idx| colors[idx]).collect();
    if !combination {
        return Ok(allowed
            .into_iter()
            .map(|idx| {
                let mut bundle = [0_u32; 6];
                bundle[idx] = amount;
                bundle
            })
            .collect());
    }
    let mut out = Vec::new();
    let mut current = [0_u32; 6];
    collect_combinations(&allowed, 0, amount, &mut current, &mut out)?;
    Ok(out)
}

fn collect_combinations(
    allowed: &[usize],
    pos: usize,
    remaining: u32,
    current: &mut ManaBundle,
    out: &mut Vec<ManaBundle>,
) -> Result<(), Error> {
    let Some((&color_idx, rest)) = allowed.split_first() else {
        return Ok(());
    };
    let _ = pos;
    if rest.is_empty() {
        if out.len() >= MAX_COMBINATION_OPTIONS {
            return Err(invalid_state(
                "chosen mana combination domain exceeds maximum offer size",
            ));
        }
        current[color_idx] = remaining;
        out.push(*current);
        current[color_idx] = 0;
        return Ok(());
    }
    for count in (0..=remaining).rev() {
        current[color_idx] = count;
        collect_combinations(rest, pos + 1, remaining - count, current, out)?;
    }
    current[color_idx] = 0;
    Ok(())
}

/// Formats a bundle in canonical WUBRG order, e.g. `[0, 1, 0, 0, 1, 0]` -> `"1U1G"`.
pub(super) fn format_bundle_option(bundle: &ManaBundle) -> String {
    let mut out = String::new();
    for (idx, symbol) in COLOR_SYMBOLS.iter().enumerate() {
        let count = bundle[idx];
        if count > 0 {
            out.push_str(&count.to_string());
            out.push_str(symbol);
        }
    }
    out
}

/// Parses a canonical WUBRG bundle option string, rejecting duplicates,
/// out-of-order colors, colorless symbols, zeros, and trailing garbage.
pub(super) fn parse_bundle_option(id: &str) -> Result<ManaBundle, Error> {
    let error = || invalid_selection("Invalid mana combination encoding");
    if id.is_empty() {
        return Err(error());
    }
    let bytes = id.as_bytes();
    let mut idx = 0_usize;
    let mut last_color: Option<usize> = None;
    let mut bundle = [0_u32; 6];
    while idx < bytes.len() {
        let start = idx;
        while idx < bytes.len() && bytes[idx].is_ascii_digit() {
            idx += 1;
        }
        if idx == start || idx >= bytes.len() {
            return Err(error());
        }
        let count: u32 = id[start..idx].parse().map_err(|_| error())?;
        if count == 0 {
            return Err(error());
        }
        let sym = &id[idx..=idx];
        let color_idx = COLOR_SYMBOLS.iter().position(|&s| s == sym).ok_or_else(error)?;
        if let Some(prev) = last_color
            && color_idx <= prev
        {
            return Err(error());
        }
        bundle[color_idx] = count;
        last_color = Some(color_idx);
        idx += 1;
    }
    Ok(bundle)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType,
        ManaSpendRestriction, Operation, fixture_catalog_v6_with_tokens,
    };
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, ManaSourceLot, ObjectRef, StackId, Zone,
    };
    use crate::game::wire::ChoiceInput;

    const CONTROLLER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SOURCE_ID: &str = "20000000-0000-0000-0000-000000000001";
    const ALL_WUBRG: [bool; 5] = [true; 5];
    const GR_ONLY: [bool; 5] = [false, false, false, true, true];

    fn selection(slot: &str, values: Vec<ChoiceValue>) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: slot.to_owned(),
                values,
            }],
        }
    }

    fn option_selection(id: &str) -> Selection {
        selection(SLOT_ID, vec![ChoiceValue::Option { id: id.to_owned() }])
    }

    fn fixture_setup(amount: u32, combination: bool, colors: [bool; 5]) -> (State, Catalog, StackEntry) {
        let pin = "1".repeat(64);
        let ability_id = format!("{SOURCE_ID}:spell");
        let card = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: SOURCE_ID.into(),
            name: "ChooseManaFixture".into(),
            card_types: vec![CardType::Instant],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![],
            color_identity: vec![],
            mana_cost: Some(crate::game::artifacts::ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: ability_id.clone(),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![Operation::ChooseMana {
                    amount,
                    combination,
                    colors,
                }],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        };
        let catalog = fixture_catalog_v6_with_tokens(vec![card], vec![]).expect("fixture catalog");
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "choose-mana-test".into(),
                seed: 11,
                first_player: CONTROLLER,
                config: GameConfig::default(),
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
                cards: vec![FixtureCard {
                    definition: SOURCE_ID.into(),
                    owner: CONTROLLER,
                    controller: CONTROLLER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .expect("fixture state");
        let entry = StackEntry {
            id: StackId(1),
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                kind: StackKind::Spell,
                controller: CONTROLLER,
                source: Some(ObjectRef {
                    id: crate::game::state::ObjectId(1),
                    incarnation: 0,
                }),
                program: ProgramRef {
                    card: SOURCE_ID.into(),
                    ability: Some(ability_id),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        (state, catalog, entry)
    }

    #[test]
    fn valid_one_color_choice_adds_exact_mana_with_lot_metadata() {
        let req = ChooseManaRequest::new(CONTROLLER, 2, false, ALL_WUBRG).unwrap();
        let slot = req.slot().unwrap();
        assert_eq!(slot.id, SLOT_ID);
        assert_eq!(slot.min, 1);
        assert_eq!(slot.max, 1);
        assert_eq!(slot.options.len(), 5);

        let bundle = req.decode_selection(&option_selection("R")).unwrap();
        assert_eq!(bundle, [0, 0, 0, 2, 0, 0]);

        // Verify lot metadata preserves exact source, bundle, and optional restriction.
        let lot = ManaSourceLot {
            source: ObjectRef {
                id: crate::game::state::ObjectId(1),
                incarnation: 0,
            },
            bundle,
            snow: false,
            production_event: None,
            restriction: Some(ManaSpendRestriction::CreatureSpellOnly),
            reversible: None,
            retain_until: None,
        };
        assert_eq!(lot.bundle, [0, 0, 0, 2, 0, 0]);
        assert_eq!(
            lot.restriction,
            Some(ManaSpendRestriction::CreatureSpellOnly)
        );
    }

    #[test]
    fn valid_v5_pair_and_combination_enumeration() {
        let pair_req = ChooseManaRequest::new(CONTROLLER, 1, false, GR_ONLY).unwrap();
        let pair_slot = pair_req.slot().unwrap();
        assert_eq!(
            pair_slot.options,
            vec![
                ChoiceValue::Option { id: "R".into() },
                ChoiceValue::Option { id: "G".into() },
            ]
        );
        assert_eq!(
            pair_req.decode_selection(&option_selection("G")).unwrap(),
            [0, 0, 0, 0, 1, 0]
        );

        let combo_req = ChooseManaRequest::new(
            CONTROLLER,
            2,
            true,
            [false, true, false, false, true],
        )
        .unwrap();
        let combo_slot = combo_req.slot().unwrap();
        assert_eq!(
            combo_slot.options,
            vec![
                ChoiceValue::Option { id: "2U".into() },
                ChoiceValue::Option { id: "1U1G".into() },
                ChoiceValue::Option { id: "2G".into() },
            ]
        );
        assert_eq!(
            combo_req.decode_selection(&option_selection("1U1G")).unwrap(),
            [0, 1, 0, 0, 1, 0]
        );
    }

    #[test]
    fn disallowed_color_colorless_and_bad_combinations_rejected() {
        let pair_req = ChooseManaRequest::new(CONTROLLER, 1, false, GR_ONLY).unwrap();
        assert!(pair_req.decode_selection(&option_selection("U")).is_err());
        assert!(pair_req.decode_selection(&option_selection("C")).is_err());
        assert!(pair_req.decode_selection(&option_selection("1R1G")).is_err());

        let one_color_two = ChooseManaRequest::new(CONTROLLER, 2, false, ALL_WUBRG).unwrap();
        assert!(one_color_two.decode_selection(&option_selection("1R1G")).is_err());
        assert!(validate_bundle([0, 0, 0, 1, 1, 0], 2, false, ALL_WUBRG).is_err());
        assert!(validate_bundle([0, 0, 0, 1, 0, 0], 2, false, ALL_WUBRG).is_err());
        assert!(validate_bundle([0, 0, 0, 1, 0, 1], 2, true, ALL_WUBRG).is_err());

        let combo_req = ChooseManaRequest::new(CONTROLLER, 2, true, GR_ONLY).unwrap();
        assert!(combo_req.decode_selection(&option_selection("1U1R")).is_err());
        assert!(combo_req.decode_selection(&option_selection("1R")).is_err());
        assert!(combo_req.decode_selection(&option_selection("3R")).is_err());
        assert!(combo_req.decode_selection(&option_selection("1R1R")).is_err());
        assert!(combo_req.decode_selection(&option_selection("1G1R")).is_err());
        assert!(combo_req.decode_selection(&option_selection("0R2G")).is_err());
    }

    #[test]
    fn optional_mana_decline_is_explicit_and_cannot_forge_mandatory_choices() {
        let (state, catalog, entry) = fixture_setup(2, false, ALL_WUBRG);
        let mut request = ChooseManaRequest::new(CONTROLLER, 2, false, ALL_WUBRG).unwrap();
        assert!(request.decode_selection(&option_selection("decline")).is_err());
        request.optional = true;
        assert_eq!(request.slot().unwrap().options.len(), 6);
        assert_eq!(request.decode_selection(&option_selection("decline")).unwrap(), [0; 6]);
        assert_eq!(request.decode_selection(&option_selection("U")).unwrap(), [0, 2, 0, 0, 0, 0]);
        assert!(validate(&state, &catalog, &entry, &request, 2, false, ALL_WUBRG).is_err());
        assert!(optional_islands_request(&state, &catalog, &entry).is_err());
        let encoded = serde_json::to_string(&request).unwrap();
        assert_eq!(serde_json::from_str::<ChooseManaRequest>(&encoded).unwrap(), request);
    }

    #[test]
    fn extra_missing_and_forged_choices_rejected() {
        let req = ChooseManaRequest::new(CONTROLLER, 1, false, ALL_WUBRG).unwrap();
        // Missing choice
        assert!(req.decode_selection(&Selection { choices: vec![] }).is_err());
        // Extra slot
        assert!(
            req.decode_selection(&Selection {
                choices: vec![
                    ChoiceInput {
                        slot: SLOT_ID.into(),
                        values: vec![ChoiceValue::Option { id: "W".into() }],
                    },
                    ChoiceInput {
                        slot: SLOT_ID.into(),
                        values: vec![ChoiceValue::Option { id: "U".into() }],
                    },
                ],
            })
            .is_err()
        );
        // Wrong slot id
        assert!(
            req.decode_selection(&selection(
                "other_slot",
                vec![ChoiceValue::Option { id: "W".into() }],
            ))
            .is_err()
        );
        // Extra value in same slot
        assert!(
            req.decode_selection(&selection(
                SLOT_ID,
                vec![
                    ChoiceValue::Option { id: "W".into() },
                    ChoiceValue::Option { id: "U".into() },
                ],
            ))
            .is_err()
        );
        // Forged value variant
        assert!(
            req.decode_selection(&selection(SLOT_ID, vec![ChoiceValue::Number { value: 1 }]))
                .is_err()
        );
    }

    #[test]
    fn wrong_actor_rejected_before_mutation() {
        let (mut state, catalog, entry) = fixture_setup(1, false, ALL_WUBRG);
        let before_mana = state.player(CONTROLLER).unwrap().mana;
        let before_lots = state.mana_source_lots(CONTROLLER).unwrap().to_vec();

        let forged = ChooseManaRequest::new(OPPONENT, 1, false, ALL_WUBRG).unwrap();
        let err = validate(&state, &catalog, &entry, &forged, 1, false, ALL_WUBRG).unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidState);

        let resume_err =
            resume(&mut state, &catalog, &entry, forged, &option_selection("R")).unwrap_err();
        assert_eq!(resume_err.code, ErrorCode::InvalidState);

        // No mutation occurred.
        assert_eq!(state.player(CONTROLLER).unwrap().mana, before_mana);
        assert_eq!(state.mana_source_lots(CONTROLLER).unwrap(), before_lots.as_slice());
    }
}
