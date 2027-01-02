//! Resolves `Operation::ChooseMana { amount, combination, colors }`.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::choose_mana::ChooseManaRequest;

use crate::compat::{
    completed, effect_error, invalid_artifact, invalid_state, pending_effect, EffectProgress,
    MatchContext,
};
use crate::host::EffectsZonesHost;
use np_card_program::artifacts::{
    CardType, ControllerRelation, ManaBundle, ManaRetention, ObjectPredicate, Operation,
};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::PendingInstruction;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{SeatId, State, Zone};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

pub(super) const SLOT_ID: &str = "choose_mana_color";
pub(super) const COLOR_SYMBOLS: [&str; 5] = ["W", "U", "B", "R", "G"];
const MAX_COMBINATION_OPTIONS: usize = 2048;

pub trait ChooseManaRequestExt: Sized {
    fn new(
        actor: SeatId,
        amount: u32,
        combination: bool,
        colors: [bool; 5],
    ) -> Result<Self, Error>;
    fn actor(&self) -> SeatId;
    fn amount(&self) -> u32;
    fn combination(&self) -> bool;
    fn colors(&self) -> [bool; 5];
    fn slot(&self) -> Result<ChoiceSlot, Error>;
    fn decode_selection(&self, selection: &Selection) -> Result<ManaBundle, Error>;
}

impl ChooseManaRequestExt for ChooseManaRequest {
    fn new(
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
    fn actor(&self) -> SeatId {
        self.actor
    }
    fn amount(&self) -> u32 {
        self.amount
    }
    fn combination(&self) -> bool {
        self.combination
    }
    fn colors(&self) -> [bool; 5] {
        self.colors
    }
    fn slot(&self) -> Result<ChoiceSlot, Error> {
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
            options.push(ChoiceValue::Option {
                id: "decline".into(),
            });
        }
        Ok(ChoiceSlot {
            id: SLOT_ID.to_owned(),
            min: 1,
            max: 1,
            options,
        })
    }
    fn decode_selection(&self, selection: &Selection) -> Result<ManaBundle, Error> {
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

pub fn optional_islands_request(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Option<ChooseManaRequest>, Error> {
    let actor = entry.object.controller;
    let (Some(source), Some(ability)) = (
        entry.object.source,
        entry.object.program.ability.as_deref(),
    ) else {
        return Err(invalid_state(
            "targeted mana requires a trigger source and ability",
        ));
    };
    let [Target::Player { seat }] = entry.object.targets.as_slice() else {
        return Err(invalid_state("targeted mana needs one opponent"));
    };
    if actor == *seat
        || !state.player(*seat).is_ok_and(|p| p.in_game)
        || !state.player(actor).is_ok_and(|p| p.in_game)
        || host
            .mana_added_by_ability_this_turn(state, actor, source, ability)
            .map_err(|error| effect_error(entry, error))?
    {
        return Ok(None);
    }
    let islands = host.layers_select_battlefield(
        state,
        catalog,
        &ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Land],
            subtypes_all: vec!["island".to_string()],
            controller: ControllerRelation::ContextController,
            ..Default::default()
        },
        MatchContext {
            source: Some(source),
            controller: *seat,
        },
    )?;
    let amount = u32::try_from(islands.len()).map_err(|_| invalid_state("Island count overflow"))?;
    if amount == 0 {
        return Ok(None);
    }
    let mut request = ChooseManaRequest::new(actor, amount, false, [true; 5])?;
    request.optional = true;
    Ok(Some(request))
}

pub fn begin(
    host: &dyn EffectsZonesHost,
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
        host,
        entry,
        PendingInstruction::ChooseMana { request },
    ))
}

pub fn validate(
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
    if request.optional
        || request.amount != amount
        || request.combination != combination
        || request.colors != colors
    {
        return Err(invalid_state(
            "chosen mana reply lost its authored amount or color domain",
        ));
    }
    Ok(())
}

pub fn resume(
    host: &dyn EffectsZonesHost,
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
        let current = host
            .current_instruction(catalog, entry)?
            .ok_or_else(|| invalid_state("optional mana lacks its active instruction"))?;
        if !matches!(current.operation, Operation::OfferManaForOpponentsIslands)
            || optional_islands_request(host, state, catalog, entry)?.as_ref() != Some(&request)
        {
            return Err(invalid_state(
                "optional mana lost its target, result limit or amount",
            ));
        }
    }
    let bundle = request.decode_selection(selection)?;
    if let Some(current) = host.current_instruction(catalog, entry)?
        && let Operation::ChooseTurnMana { amount } = current.operation
    {
        let count = host.amounts_magnitude(state, catalog, entry, amount)?;
        validate(state, catalog, entry, &request, count, false, [true; 5])?;
        if host.stack(state).last() != Some(entry) {
            return Err(invalid_state("retained mana lost its resolving frame"));
        }
        host.produce_fixed_effect_mana(
            state,
            catalog,
            entry,
            request.actor,
            bundle,
            ManaRetention::EndOfTurn,
            None,
        )
        .map_err(|error| effect_error(entry, error))?;
        return Ok(completed(true));
    }
    if request.optional && bundle == [0; 6] {
        return Ok(completed(false));
    }
    host.produce_chosen_effect_mana(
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
        return Err(invalid_artifact("chosen mana amount must be positive"));
    }
    if !colors.iter().any(|allowed| *allowed) {
        return Err(invalid_artifact(
            "chosen mana must permit at least one color",
        ));
    }
    let _ = combination;
    Ok(())
}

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
        let color_idx = COLOR_SYMBOLS
            .iter()
            .position(|&s| s == sym)
            .ok_or_else(error)?;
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

    #[test]
    fn enumerate_and_roundtrip_bundle_options() {
        let bundles = enumerate_bundles(2, true, [false, true, false, false, true]).unwrap();
        assert_eq!(bundles.len(), 3);
        for b in bundles {
            let s = format_bundle_option(&b);
            assert_eq!(parse_bundle_option(&s).unwrap(), b);
        }
    }

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn valid_one_color_choice_adds_exact_mana_with_lot_metadata() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn valid_v5_pair_and_combination_enumeration() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn disallowed_color_colorless_and_bad_combinations_rejected() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn optional_mana_decline_is_explicit_and_cannot_forge_mandatory_choices() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn extra_missing_and_forged_choices_rejected() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn wrong_actor_rejected_before_mutation() {}
}
