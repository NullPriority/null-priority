//! CR 701.17 committed sacrifice choosing and count-bound follow-up execution
//! for `Operation::CommittedSacrifice`.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::committed_sacrifice::{SacrificeSeatChoice, SacrificeChoice, SacrificeMove, FollowupChoiceKind, FollowupChoice, FollowupMove, FollowupDrawMove, FollowupDamageMove, CommittedSacrificePending};

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};


use crate::compat::{cause, completed, effect_error, invalid_state, pending_effect, EffectProgress};
use crate::host::{DamageProgress, DepartureDemand, DrawMode, DrawProgress, DrawResult, EffectsZonesHost, ManaRecipient, ZoneProgress};
use crate::zone_results;
use np_card_program::artifacts::instruction::ManaRetention;
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::private_selection::{
    CommittedSacrificeSpec, SacrificeDomain, SacrificeFollowup,
};
use np_card_program::artifacts::quantity::AmountExpr;
use np_rules_state_data::artifacts::Catalog;
use np_card_program::artifacts::{CardType, Operation, RecipientRef};
use np_rules_state_data::events::damage::{DamageContinuation, DamageProposal, DamageTarget};
use np_rules_state_data::events::zone::{ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProposal};
use np_rules_state_data::events::EventKind;
use np_rules_state_data::layers::{self, CharacteristicFacts};
use np_rules_state_data::scheduler::{NativeDecisionReceipt, StackEntry};
use crate::compat::decode_selection_cards;
use np_rules_state_data::state::{ObjectRef, SeatId, StackId, State, Zone};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};


pub enum SacrificeStep {
    Complete(bool),
    Pending(CommittedSacrificePending),
}

fn ordered_seats(
    host: &dyn EffectsZonesHost,state: &State, entry: &StackEntry, players: RecipientRef) -> Result<Vec<SeatId>, Error> {
    let apnap = host.apnap_order(state);
    match players {
        RecipientRef::Controller => {
            let controller = entry.object.controller;
            if state.player(controller).map_err(invalid_state)?.in_game {
                Ok(vec![controller])
            } else {
                Ok(Vec::new())
            }
        }
        RecipientRef::AllPlayers => Ok(apnap),
        RecipientRef::Opponents => Ok(apnap.into_iter().filter(|seat| *seat != entry.object.controller).collect()),
        _ => Err(invalid_state(
            "committed sacrifice requires `$controller` or `all` players",
        )),
    }
}

fn matches_sacrifice_domain(
    domain: SacrificeDomain,
    entry: &StackEntry,
    reference: ObjectRef,
    is_token: bool,
    facts: &CharacteristicFacts,
) -> bool {
    match domain {
        SacrificeDomain::Permanents => true,
        SacrificeDomain::OtherPermanents => entry.object.source != Some(reference),
        SacrificeDomain::OtherCreatures => {
            entry.object.source.is_some_and(|source| source != reference) && facts.has_type(CardType::Creature)
        }
        SacrificeDomain::ArtifactCreatureLand => {
            facts.has_type(CardType::Artifact)
                || facts.has_type(CardType::Creature)
                || facts.has_type(CardType::Land)
        }
        SacrificeDomain::ArtifactEnchantmentToken => {
            facts.has_type(CardType::Artifact)
                || facts.has_type(CardType::Enchantment)
                || is_token
        }
        SacrificeDomain::Lands => facts.has_type(CardType::Land),
        SacrificeDomain::Mountains => {
            facts.has_type(CardType::Land)
                && facts
                    .subtypes
                    .iter()
                    .any(|s| s.eq_ignore_ascii_case("mountain"))
        }
        SacrificeDomain::Creatures => facts.has_type(CardType::Creature),
        SacrificeDomain::CreatureOrPlaneswalker => {
            facts.has_type(CardType::Creature) || facts.has_type(CardType::Planeswalker)
        }
    }
}

fn is_permanent_card(facts: &CharacteristicFacts) -> bool {
    facts.types.iter().any(|t| {
        matches!(
            t,
            CardType::Artifact
                | CardType::Battle
                | CardType::Creature
                | CardType::Enchantment
                | CardType::Land
                | CardType::Planeswalker
        )
    })
}

fn eligible_for_sacrifice(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    domain: SacrificeDomain,
    seat: SeatId,
) -> Result<Vec<ObjectRef>, Error> {
    let mut eligible = Vec::new();
    for card in state.battlefield() {
        if card.zone != Zone::Battlefield || card.phased_out {
            continue;
        }
        let reference = card.reference();
        let Some(facts) = host.current_characteristics(state, catalog, reference)? else {
            continue;
        };
        if facts.controller == seat && matches_sacrifice_domain(domain, entry, reference, card.kind.is_token(), &facts) {
            eligible.push(reference);
        }
    }
    Ok(eligible)
}

fn sacrifice_bounds(spec: &CommittedSacrificeSpec, eligible_len: usize) -> (usize, usize) {
    if matches!(spec.followup, SacrificeFollowup::PowerLifeDraw { optional: true }) {
        (0, eligible_len.min(1))
    } else if spec.any_number {
        (0, eligible_len)
    } else {
        let mandatory = eligible_len.min(1);
        (mandatory, mandatory)
    }
}

fn eligible_followup_cards(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    kind: FollowupChoiceKind,
    sacrificed_count: u32,
    excluded_graveyard: &[ObjectRef],
) -> Result<Vec<ObjectRef>, Error> {
    let mut eligible = Vec::new();
    match kind {
        FollowupChoiceKind::SearchLandsTapped => {
            for &id in state.objects_in(actor, Zone::Library) {
                let card = state.card(id).ok_or_else(|| {
                    invalid_state("committed sacrifice library index names an unknown object")
                })?;
                if card.zone != Zone::Library {
                    continue;
                }
                let reference = card.reference();
                let Some(facts) = host.current_characteristics(state, catalog, reference)? else {
                    continue;
                };
                if facts.has_type(CardType::Land) {
                    eligible.push(reference);
                }
            }
        }
        FollowupChoiceKind::SearchCreatureByManaValue => {
            for zone in [Zone::Library, Zone::Graveyard] {
                for &id in state.objects_in(actor, zone) {
                    let card = state.card(id).ok_or_else(|| {
                        invalid_state("committed sacrifice search index names an unknown object")
                    })?;
                    if card.zone != zone || (zone == Zone::Graveyard && card.kind.is_token()) {
                        continue;
                    }
                    let reference = card.reference();
                    let Some(facts) = host.current_characteristics(state, catalog, reference)?
                    else {
                        continue;
                    };
                    if !facts.has_type(CardType::Creature) {
                        continue;
                    }
                    let Some(mv) = host.layers_mana_value_of(state, catalog, reference)?
                    else {
                        continue;
                    };
                    if mv <= sacrificed_count {
                        eligible.push(reference);
                    }
                }
            }
        }
        FollowupChoiceKind::ReturnCreatures { .. } => {
            for &id in state.objects_in(actor, Zone::Graveyard) {
                let card = state.card(id).ok_or_else(|| {
                    invalid_state("committed sacrifice graveyard index names an unknown object")
                })?;
                if card.zone != Zone::Graveyard || card.kind.is_token() {
                    continue;
                }
                let reference = card.reference();
                let Some(facts) = host.current_characteristics(state, catalog, reference)? else {
                    continue;
                };
                if facts.has_type(CardType::Creature) {
                    eligible.push(reference);
                }
            }
        }
        FollowupChoiceKind::ReturnOtherPermanent { .. } => {
            for &id in state.objects_in(actor, Zone::Graveyard) {
                let card = state.card(id).ok_or_else(|| {
                    invalid_state("committed sacrifice graveyard index names an unknown object")
                })?;
                if card.zone != Zone::Graveyard || card.kind.is_token() {
                    continue;
                }
                let reference = card.reference();
                if excluded_graveyard.contains(&reference) {
                    continue;
                }
                let Some(facts) = host.current_characteristics(state, catalog, reference)? else {
                    continue;
                };
                if is_permanent_card(&facts) {
                    eligible.push(reference);
                }
            }
        }
        FollowupChoiceKind::PutHandCards { .. } => {
            for &id in state.objects_in(actor, Zone::Hand) {
                let card = state.card(id).ok_or_else(|| {
                    invalid_state("committed sacrifice hand index names an unknown object")
                })?;
                if card.zone != Zone::Hand {
                    continue;
                }
                let reference = card.reference();
                let Some(facts) = host.current_characteristics(state, catalog, reference)? else {
                    continue;
                };
                if facts.has_type(CardType::Creature) || facts.has_type(CardType::Land) {
                    eligible.push(reference);
                }
            }
        }
    }
    Ok(eligible)
}

fn followup_bounds(
    kind: FollowupChoiceKind,
    sacrificed_count: u32,
    eligible_len: usize,
) -> (usize, usize) {
    let count = sacrificed_count as usize;
    match kind {
        FollowupChoiceKind::SearchLandsTapped => (0, eligible_len.min(count)),
        FollowupChoiceKind::SearchCreatureByManaValue => (0, eligible_len.min(1)),
        FollowupChoiceKind::ReturnCreatures { exact_count } => {
            let max = eligible_len.min(count);
            let min = if exact_count { max } else { 0 };
            (min, max)
        }
        FollowupChoiceKind::ReturnOtherPermanent { .. } => (0, eligible_len.min(1)),
        FollowupChoiceKind::PutHandCards { maximum } => {
            (0, eligible_len.min(usize::from(maximum)))
        }
    }
}

fn validate_one_of_each_hand_selection(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    selected: &[ObjectRef],
) -> Result<(), Error> {
    if selected.len() <= 1 {
        return Ok(());
    }
    if selected.len() > 2 {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "hand entry selection allows at most one creature and one land",
        ));
    }
    let a = host.current_characteristics(state, catalog, selected[0])?
        .ok_or_else(|| invalid_state("selected hand card lacks current facts"))?;
    let b = host.current_characteristics(state, catalog, selected[1])?
        .ok_or_else(|| invalid_state("selected hand card lacks current facts"))?;
    let valid = (a.has_type(CardType::Creature) && b.has_type(CardType::Land))
        || (a.has_type(CardType::Land) && b.has_type(CardType::Creature));
    if !valid {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "hand entry selection must be at most one creature card and/or one land card",
        ));
    }
    Ok(())
}

fn slot_for_objects(offered: Vec<ObjectRef>, min: usize, max: usize) -> Result<ChoiceSlot, Error> {
    let min = u16::try_from(min)
        .map_err(|_| invalid_state("committed sacrifice choice minimum exceeds wire bound"))?;
    let max = u16::try_from(max)
        .map_err(|_| invalid_state("committed sacrifice choice maximum exceeds wire bound"))?;
    Ok(ChoiceSlot {
        id: crate::compat::SELECTION_CARDS.into(),
        min,
        max,
        options: offered
            .into_iter()
            .map(|object| ChoiceValue::Target {
                target: Target::Object { object },
            })
            .collect(),
    })
}

fn run_draws(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
    actor: SeatId,
    total: u32,
    mut drawn_so_far: u32,
    power_source: Option<ObjectRef>,
    then_put_hand_max: Option<u16>,
    mut resumed: Option<DrawProgress>,
) -> Result<SacrificeStep, Error> {
    while drawn_so_far < total {
        let progress = match resumed.take() {
            Some(progress) => progress,
            None => host.prepare_draw_one(state, catalog, actor, crate::compat::cause(entry))
                .map_err(|error| effect_error(entry, error))?,
        };
        let draft = match progress {
            DrawProgress::Prohibited => break,
            DrawProgress::Empty => None,
            DrawProgress::Zone(ZoneProgress::Complete(draft)) => Some(draft),
            DrawProgress::Zone(ZoneProgress::Awaiting(continuation)) => {
                return Ok(SacrificeStep::Pending(
                    CommittedSacrificePending::AwaitingDrawMove(FollowupDrawMove {
                        stack: entry.id,
                        path,
                        actor,
                        total,
                        drawn_so_far,
                        power_source,
                        then_put_hand_max,
                        continuation,
                    }),
                ));
            }
        };
        match host.commit_draw_one(state, catalog, actor, DrawMode::DuringPlay, draft)
            .map_err(|error| effect_error(entry, error))?
        {
            DrawResult::Prohibited | DrawResult::Empty => break,
            DrawResult::Drawn { .. } | DrawResult::Replaced { .. } | DrawResult::ExiledForTurn => {
                drawn_so_far += 1;
            }
        }
    }
    if let Some(maximum) = then_put_hand_max {
        return start_followup_choice(host, state,
            catalog,
            entry,
            path,
            actor,
            FollowupChoiceKind::PutHandCards { maximum },
            1,
            Vec::new(),
            true,
        );
    }
    Ok(SacrificeStep::Complete(drawn_so_far > 0 || total == 0))
}

fn start_followup_choice(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
    actor: SeatId,
    kind: FollowupChoiceKind,
    sacrificed_count: u32,
    excluded_graveyard: Vec<ObjectRef>,
    applied_before: bool,
) -> Result<SacrificeStep, Error> {
    let eligible =
        eligible_followup_cards(host, state, catalog, actor, kind, sacrificed_count, &excluded_graveyard)?;
    let (_, max) = followup_bounds(kind, sacrificed_count, eligible.len());
    if max == 0 {
        if matches!(
            kind,
            FollowupChoiceKind::SearchLandsTapped | FollowupChoiceKind::SearchCreatureByManaValue
        ) {
            host.shuffle_library_for_effect(state, actor, crate::compat::cause(entry))
                .map_err(|error| effect_error(entry, error))?;
            return Ok(SacrificeStep::Complete(true));
        }
        return Ok(SacrificeStep::Complete(applied_before));
    }
    Ok(SacrificeStep::Pending(
        CommittedSacrificePending::AwaitingFollowup(FollowupChoice {
            stack: entry.id,
            path,
            actor,
            kind,
            sacrificed_count,
            excluded_graveyard,
        }),
    ))
}

fn sacrificed_power(
    host: &dyn EffectsZonesHost,state: &State, entry: &StackEntry, object: ObjectRef) -> Result<u32, Error> {
    let receipt = host.departure(state, object)
        .ok_or_else(|| invalid_state("power result lacks its committed departure"))?;
    let facts = receipt.effective()
        .ok_or_else(|| invalid_state("power result lacks prior characteristics"))?;
    if receipt.before.origin != Zone::Battlefield || facts.controller != entry.object.controller
        || !facts.has_type(CardType::Creature) || entry.object.source == Some(object)
        || !matches!(host.event_at(state, receipt.event), Some(row)
            if row.cause == crate::compat::cause(entry)
                && matches!(&row.kind, EventKind::ZoneChanged { details: Some(details), .. } if details.sacrificed))
    {
        return Err(invalid_state("power result requires another creature sacrificed by this effect"));
    }
    let power = facts.power.ok_or_else(|| invalid_state("sacrificed creature lacks power"))?;
    Ok(power.max(0) as u32)
}

fn dispatch_followup(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
    spec: &CommittedSacrificeSpec,
    controller_sacrificed: u32,
    controller_arrivals: Vec<ObjectRef>,
    any_sacrificed: bool,
) -> Result<SacrificeStep, Error> {
    let controller = entry.object.controller;
    match spec.followup {
        SacrificeFollowup::PowerLifeDraw { .. } | SacrificeFollowup::TokenPerSacrifice { .. } => {
            if any_sacrificed {
                return Err(invalid_state("sacrifice result lost its committed objects"));
            }
            Ok(SacrificeStep::Complete(false))
        }
        SacrificeFollowup::Draw { per_sacrifice } => {
            let total = controller_sacrificed
                .checked_mul(u32::from(per_sacrifice))
                .ok_or_else(|| invalid_state("committed sacrifice draw count overflow"))?;
            if total == 0 {
                return Ok(SacrificeStep::Complete(any_sacrificed));
            }
            run_draws(host, state, catalog, entry, path, controller, total, 0, None, None, None)
        }
        SacrificeFollowup::GainLife { per_sacrifice } => {
            let amount = controller_sacrificed
                .checked_mul(u32::from(per_sacrifice))
                .ok_or_else(|| invalid_state("committed sacrifice life count overflow"))?;
            if amount == 0 {
                return Ok(SacrificeStep::Complete(any_sacrificed));
            }
            let source = host.bindings_source_facts(state, catalog, entry)?;
            host.apply_life_gain(state, catalog, controller, amount, source)
                .map_err(|error| effect_error(entry, error))?;
            Ok(SacrificeStep::Complete(true))
        }
        SacrificeFollowup::AddMana {
            color,
            per_sacrifice,
        } => {
            let amount = controller_sacrificed
                .checked_mul(u32::from(per_sacrifice))
                .ok_or_else(|| invalid_state("committed sacrifice mana count overflow"))?;
            if amount == 0 {
                return Ok(SacrificeStep::Complete(any_sacrificed));
            }
            let fixed = i32::try_from(amount)
                .map_err(|_| invalid_state("committed sacrifice mana count exceeds i32"))?;
            let outcome = host.mana_op_execute_for_recipient(
                state,
                catalog,
                entry,
                color,
                &AmountExpr::Fixed(fixed),
                ManaRetention::EndOfStep,
                None,
                ManaRecipient::Controller,
            )?;
            Ok(SacrificeStep::Complete(outcome.is_some() || any_sacrificed))
        }
        SacrificeFollowup::DealDamage {
            target,
            per_sacrifice,
        } => {
            let amount = controller_sacrificed
                .checked_mul(u32::from(per_sacrifice))
                .ok_or_else(|| invalid_state("committed sacrifice damage amount overflow"))?;
            if amount == 0 {
                return Ok(SacrificeStep::Complete(any_sacrificed));
            }
            let wire_target = *entry
                .object
                .targets
                .get(usize::from(target))
                .ok_or_else(|| invalid_state("committed sacrifice damage lacks its target"))?;
            let dmg_target = crate::compat::damage_target_from_wire(
                wire_target,
                "committed sacrifice damage cannot target a stack object",
            )?;
            host.batch_validate_damageable_target(state, catalog, dmg_target)?;
            let source = host.batch_damage_source_or(state, catalog, entry)?;
            let proposal = DamageProposal {
                source,
                target: dmg_target,
                amount,
                combat: false,
            };
            match host.prepare_damage_with_catalog(state, catalog, vec![proposal])
                .map_err(|error| effect_error(entry, error))?
            {
                DamageProgress::Complete(draft) => {
                    host.commit_damage_with_catalog_cause(
                        state,
                        catalog,
                        draft,
                        crate::compat::cause(entry),
                    )
                    .map_err(|error| effect_error(entry, error))?;
                    Ok(SacrificeStep::Complete(true))
                }
                DamageProgress::Awaiting(continuation) => Ok(SacrificeStep::Pending(
                    CommittedSacrificePending::AwaitingDamageMove(FollowupDamageMove {
                        stack: entry.id,
                        path,
                        continuation,
                    }),
                )),
            }
        }
        SacrificeFollowup::SearchLandsToBattlefieldTapped => start_followup_choice(host, state,
            catalog,
            entry,
            path,
            controller,
            FollowupChoiceKind::SearchLandsTapped,
            controller_sacrificed,
            Vec::new(),
            any_sacrificed,
        ),
        SacrificeFollowup::SearchCreatureByManaValue => start_followup_choice(host, state,
            catalog,
            entry,
            path,
            controller,
            FollowupChoiceKind::SearchCreatureByManaValue,
            controller_sacrificed,
            Vec::new(),
            any_sacrificed,
        ),
        SacrificeFollowup::ReturnCreaturesFromGraveyard { exact_count } => {
            if controller_sacrificed == 0 {
                return Ok(SacrificeStep::Complete(any_sacrificed));
            }
            start_followup_choice(host, state,
                catalog,
                entry,
                path,
                controller,
                FollowupChoiceKind::ReturnCreatures { exact_count },
                controller_sacrificed,
                Vec::new(),
                any_sacrificed,
            )
        }
        SacrificeFollowup::ReturnOtherPermanentFromGraveyard { to_hand } => {
            if controller_sacrificed == 0 {
                return Ok(SacrificeStep::Complete(any_sacrificed));
            }
            start_followup_choice(host, state,
                catalog,
                entry,
                path,
                controller,
                FollowupChoiceKind::ReturnOtherPermanent { to_hand },
                controller_sacrificed,
                controller_arrivals,
                any_sacrificed,
            )
        }
        SacrificeFollowup::DrawThenPutHandCards { maximum } => {
            if controller_sacrificed != 1 {
                return Ok(SacrificeStep::Complete(any_sacrificed));
            }
            run_draws(host, state,
                catalog,
                entry,
                path,
                controller,
                1,
                0,
                None,
                Some(maximum),
                None,
            )
        }
    }
}

/// Start executing `Operation::CommittedSacrifice`.
pub fn begin(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
) -> Result<SacrificeStep, Error> {
    if !entry.targets_checked {
        return Err(invalid_state(
            "committed sacrifice has not passed resolution preflight",
        ));
    }
    let Operation::CommittedSacrifice { spec } = host.path_operation_at(catalog, entry, &path)? else {
        return Err(invalid_state(
            "committed sacrifice has no authored operand",
        ));
    };
    spec.validate()?;
    let order = ordered_seats(host, state, entry, spec.players.clone())?;
    let mut cursor = 0;
    let mut chosen = Vec::new();
    while let Some(&seat) = order.get(cursor) {
        if !eligible_for_sacrifice(host, state, catalog, entry, spec.domain, seat)?.is_empty() {
            break;
        }
        chosen.push(SacrificeSeatChoice {
            seat,
            selected: Vec::new(),
        });
        cursor += 1;
    }
    let Some(&active) = order.get(cursor) else {
        return dispatch_followup(host, state, catalog, entry, path, spec, 0, Vec::new(), false);
    };
    Ok(SacrificeStep::Pending(
        CommittedSacrificePending::AwaitingSacrifice(SacrificeChoice {
            stack: entry.id,
            path,
            spec: spec.clone(),
            order,
            cursor,
            active,
            chosen,
        }),
    ))
}

pub trait SacrificeChoiceExt: Sized {
    fn validate_common(
        &self, host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn validate(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn build_commit_batch(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<
        (
            Vec<ZoneProposal>,
            Vec<SeatId>,
            ZoneOptions,
            BTreeMap<ObjectRef, DepartureDemand>,
        ),
        Error,
    >;
    fn finish_commit(
        self, host: &dyn EffectsZonesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        resumed: Option<ZoneProgress>,
    ) -> Result<SacrificeStep, Error>;
}

impl SacrificeChoiceExt for SacrificeChoice {
    fn validate_common(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if !entry.targets_checked || entry.id != self.stack {
            return Err(invalid_state(
                "committed sacrifice no longer matches its active stack entry",
            ));
        }
        let Operation::CommittedSacrifice { spec } = host.path_operation_at(catalog, entry, &self.path)?
        else {
            return Err(invalid_state(
                "committed sacrifice no longer matches its authored operand",
            ));
        };
        if spec != &self.spec {
            return Err(invalid_state(
                "committed sacrifice changed its authored operand",
            ));
        }
        self.spec.validate()?;
        if ordered_seats(host, state, entry, self.spec.players.clone())? != self.order {
            return Err(invalid_state(
                "committed sacrifice seat order differs from live APNAP order",
            ));
        }
        if self.cursor > self.order.len() || self.chosen.len() > self.order.len() {
            return Err(invalid_state(
                "committed sacrifice cursor exceeds its seat list",
            ));
        }
        for (index, record) in self.chosen.iter().enumerate() {
            if record.seat != self.order[index] {
                return Err(invalid_state(
                    "committed sacrifice recorded a choice out of APNAP order",
                ));
            }
            let eligible =
                eligible_for_sacrifice(host, state, catalog, entry, self.spec.domain, record.seat)?;
            let (min, max) = sacrifice_bounds(&self.spec, eligible.len());
            if !(min..=max).contains(&record.selected.len()) {
                return Err(invalid_state(
                    "committed sacrifice recorded an out-of-bounds choice count",
                ));
            }
            let mut seen = BTreeSet::new();
            for &object in &record.selected {
                if !eligible.contains(&object) || !seen.insert(object) {
                    return Err(invalid_state(
                        "committed sacrifice recorded a duplicate or ineligible permanent",
                    ));
                }
            }
        }
        Ok(())
    }
    fn validate(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        self.validate_common(host, state, catalog, entry)?;
        let expected_active = self.order.get(self.cursor).copied().ok_or_else(|| {
            invalid_state("committed sacrifice cursor is past the ordered seat list")
        })?;
        if self.active != expected_active || self.chosen.len() != self.cursor {
            return Err(invalid_state(
                "committed sacrifice active seat does not match its pending cursor",
            ));
        }
        Ok(())
    }
    fn build_commit_batch(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<
        (
            Vec<ZoneProposal>,
            Vec<SeatId>,
            ZoneOptions,
            BTreeMap<ObjectRef, DepartureDemand>,
        ),
        Error,
    > {
        let mut proposals = Vec::new();
        let mut owners = Vec::new();
        let mut demands = BTreeMap::new();
        for record in &self.chosen {
            for &object in &record.selected {
                let proposal = ZoneProposal::for_object(state, object, Zone::Graveyard, None)
                    .map_err(|error| effect_error(entry, error))?;
                proposals.push(proposal);
                owners.push(record.seat);
                demands.insert(object, DepartureDemand {
                    effective: matches!(self.spec.followup, SacrificeFollowup::PowerLifeDraw { .. }),
                    ..DepartureDemand::default()
                });
            }
        }
        let options = ZoneOptions {
            cause: crate::compat::cause(entry),
            ..ZoneOptions::default()
        };
        Ok((proposals, owners, options, demands))
    }
    fn finish_commit(
        self,
        host: &dyn EffectsZonesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        resumed: Option<ZoneProgress>,
    ) -> Result<SacrificeStep, Error> {
        let (proposals, proposal_owners, options, demands) = self.build_commit_batch(state, entry)?;
        if proposals.is_empty() {
            return dispatch_followup(host, state,
                catalog,
                entry,
                self.path,
                &self.spec,
                0,
                Vec::new(),
                false,
            );
        }
        let progress = match resumed {
            Some(progress) => progress,
            None => host.prepare_zone_with_options(state, catalog, proposals, options)
                .map_err(|error| effect_error(entry, error))?,
        };
        let draft = match progress {
            ZoneProgress::Complete(draft) => draft,
            ZoneProgress::Awaiting(continuation) => {
                return Ok(SacrificeStep::Pending(
                    CommittedSacrificePending::AwaitingSacrificeMove(SacrificeMove {
                        request: self,
                        continuation,
                    }),
                ));
            }
        };
        let arrivals = host.commit_effect_sacrifices(state, catalog, draft, demands)
            .map_err(|error| effect_error(entry, error))?;
        let controller = entry.object.controller;
        match &self.spec.followup {
            SacrificeFollowup::PowerLifeDraw { .. } => {
                let [arrival] = arrivals.as_slice() else {
                    return Err(invalid_state("power result requires one committed sacrifice"));
                };
                let amount = sacrificed_power(host, state, entry, arrival.previous)?;
                if amount == 0 {
                    return Ok(SacrificeStep::Complete(true));
                }
                let source = host.bindings_source_facts(state, catalog, entry)?;
                host.apply_life_gain(state, catalog, controller, amount, source)
                    .map_err(|error| effect_error(entry, error))?;
                return run_draws(host, state, catalog, entry, self.path, controller, amount, 0,
                    Some(arrival.previous), None, None);
            }
            SacrificeFollowup::TokenPerSacrifice { token } => {
                let count = u32::try_from(arrivals.len()).map_err(|_| invalid_state("sacrifice count exceeds u32"))?;
                host.create_token_for(state, catalog, entry, token, count, None, false, false, None)?;
                return Ok(SacrificeStep::Complete(count > 0));
            }
            _ => {}
        }
        let mut controller_arrivals = Vec::new();
        for arrival in &arrivals {
            if let Some(pos) = proposal_owners
                .iter()
                .zip(proposals_from_arrivals_hint(&self.chosen))
                .position(|(_, prev)| prev == arrival.previous)
                && proposal_owners[pos] == controller
            {
                controller_arrivals.push(arrival.object);
            }
        }
        let controller_sacrificed = u32::try_from(controller_arrivals.len())
            .map_err(|_| invalid_state("committed sacrifice count overflow"))?;
        let any_sacrificed = !arrivals.is_empty();
        dispatch_followup(host, state,
            catalog,
            entry,
            self.path,
            &self.spec,
            controller_sacrificed,
            controller_arrivals,
            any_sacrificed,
        )
    }
}

fn proposals_from_arrivals_hint(chosen: &[SacrificeSeatChoice]) -> Vec<ObjectRef> {
    chosen
        .iter()
        .flat_map(|record| record.selected.iter().copied())
        .collect()
}

fn finish_followup_move(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    shuffle_after: bool,
    path: InstructionPath,
    proposals: Vec<ZoneProposal>,
    options: ZoneOptions,
    resumed: Option<ZoneProgress>,
) -> Result<SacrificeStep, Error> {
    if proposals.is_empty() {
        if shuffle_after {
            host.shuffle_library_for_effect(state, actor, crate::compat::cause(entry))
                .map_err(|error| effect_error(entry, error))?;
        }
        return Ok(SacrificeStep::Complete(true));
    }
    let progress = match resumed {
        Some(progress) => progress,
        None => host.prepare_zone_with_options(state, catalog, proposals.clone(), options.clone())
            .map_err(|error| effect_error(entry, error))?,
    };
    let draft = match progress {
        ZoneProgress::Complete(draft) => draft,
        ZoneProgress::Awaiting(continuation) => {
            return Ok(SacrificeStep::Pending(
                CommittedSacrificePending::AwaitingFollowupMove(FollowupMove {
                    stack: entry.id,
                    path,
                    actor,
                    shuffle_after,
                    proposals,
                    options,
                    continuation,
                }),
            ));
        }
    };
    host.commit_zone_change_with_demands(state, catalog, draft, BTreeMap::new())
        .map_err(|error| effect_error(entry, error))?;
    if shuffle_after {
        host.shuffle_library_for_effect(state, actor, crate::compat::cause(entry))
            .map_err(|error| effect_error(entry, error))?;
    }
    Ok(SacrificeStep::Complete(true))
}

pub trait CommittedSacrificePendingExt: Sized {
    fn path(&self) -> &InstructionPath;
    fn actor(&self) -> SeatId;
    fn held_zone_choice(&self) -> Option<&ZoneChoice>;
    fn slot(
        &self, host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error>;
    fn validate(
        &self, host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn resume(
        self,
        host: &dyn EffectsZonesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: NativeDecisionReceipt,
    ) -> Result<SacrificeStep, Error>;
    fn resume_unchecked(
        self, host: &dyn EffectsZonesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
    ) -> Result<SacrificeStep, Error>;
}

impl CommittedSacrificePendingExt for CommittedSacrificePending {
    fn path(&self) -> &InstructionPath {
        match self {
            Self::AwaitingSacrifice(r) => &r.path,
            Self::AwaitingSacrificeMove(r) => &r.request.path,
            Self::AwaitingFollowup(r) => &r.path,
            Self::AwaitingFollowupMove(r) => &r.path,
            Self::AwaitingDrawMove(r) => &r.path,
            Self::AwaitingDamageMove(r) => &r.path,
        }
    }
    fn actor(&self) -> SeatId {
        match self {
            Self::AwaitingSacrifice(r) => r.active,
            Self::AwaitingSacrificeMove(r) => r.continuation.choice().actor,
            Self::AwaitingFollowup(r) => r.actor,
            Self::AwaitingFollowupMove(r) => r.continuation.choice().actor,
            Self::AwaitingDrawMove(r) => r.continuation.choice().actor,
            Self::AwaitingDamageMove(r) => r.continuation.choice().actor,
        }
    }
    fn held_zone_choice(&self) -> Option<&ZoneChoice> {
        match self {
            Self::AwaitingSacrificeMove(r) => Some(r.continuation.choice()),
            Self::AwaitingFollowupMove(r) => Some(r.continuation.choice()),
            Self::AwaitingDrawMove(r) => Some(r.continuation.choice()),
            _ => None,
        }
    }
    fn slot(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        match self {
            Self::AwaitingSacrifice(r) => {
                r.validate(host, state, catalog, entry)?;
                let offered =
                    eligible_for_sacrifice(host, state, catalog, entry, r.spec.domain, r.active)?;
                let (min, max) = sacrifice_bounds(&r.spec, offered.len());
                slot_for_objects(offered, min, max)
            }
            Self::AwaitingSacrificeMove(r) => host.zone_choice_slot(r.continuation.choice()),
            Self::AwaitingFollowup(r) => {
                self.validate(host, state, catalog, entry)?;
                let offered = eligible_followup_cards(host, state,
                    catalog,
                    r.actor,
                    r.kind,
                    r.sacrificed_count,
                    &r.excluded_graveyard,
                )?;
                let (min, max) = followup_bounds(r.kind, r.sacrificed_count, offered.len());
                slot_for_objects(offered, min, max)
            }
            Self::AwaitingFollowupMove(r) => host.zone_choice_slot(r.continuation.choice()),
            Self::AwaitingDrawMove(r) => host.zone_choice_slot(r.continuation.choice()),
            Self::AwaitingDamageMove(r) => Ok(host.damage_replacement_slot(
                r.continuation.choice(),
            )),
        }
    }
    fn validate(
        &self,
        host: &dyn EffectsZonesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        match self {
            Self::AwaitingSacrifice(r) => r.validate(host, state, catalog, entry),
            Self::AwaitingSacrificeMove(r) => {
                r.request.validate_common(host, state, catalog, entry)?;
                if r.request.cursor != r.request.order.len()
                    || r.request.chosen.len() != r.request.order.len()
                {
                    return Err(invalid_state(
                        "held committed sacrifice move has not collected every seat choice",
                    ));
                }
                let (proposals, _, options, _) = r.request.build_commit_batch(state, entry)?;
                if proposals != r.continuation.proposals()
                    || &options != r.continuation.options()
                {
                    return Err(invalid_state(
                        "held committed sacrifice move changed its checked proposals",
                    ));
                }
                host.validate_zone_continuation(state, catalog, &r.continuation)
                    .map_err(|error| effect_error(entry, error))
            }
            Self::AwaitingFollowup(r) => {
                if !entry.targets_checked || entry.id != r.stack {
                    return Err(invalid_state(
                        "committed sacrifice follow-up no longer matches its active stack entry",
                    ));
                }
                let Operation::CommittedSacrifice { .. } =
                    host.path_operation_at(catalog, entry, &r.path)?
                else {
                    return Err(invalid_state(
                        "committed sacrifice follow-up lost its authored operand",
                    ));
                };
                if r.actor != entry.object.controller {
                    return Err(invalid_state(
                        "committed sacrifice follow-up actor does not match controller",
                    ));
                }
                Ok(())
            }
            Self::AwaitingFollowupMove(r) => {
                if entry.id != r.stack {
                    return Err(invalid_state(
                        "committed sacrifice follow-up move lost its stack entry",
                    ));
                }
                if r.proposals.as_slice() != r.continuation.proposals()
                    || &r.options != r.continuation.options()
                {
                    return Err(invalid_state(
                        "committed sacrifice follow-up move changed its checked proposals",
                    ));
                }
                host.validate_zone_continuation(state, catalog, &r.continuation)
                    .map_err(|error| effect_error(entry, error))
            }
            Self::AwaitingDrawMove(r) => {
                if entry.id != r.stack {
                    return Err(invalid_state(
                        "committed sacrifice draw move lost its stack entry",
                    ));
                }
                let Operation::CommittedSacrifice { spec } = host.path_operation_at(catalog, entry, &r.path)? else {
                    return Err(invalid_state("sacrifice draw lost its authored instruction"));
                };
                if r.actor != entry.object.controller || r.drawn_so_far >= r.total {
                    return Err(invalid_state("sacrifice draw actor or cursor changed"));
                }
                match (&spec.followup, r.power_source) {
                    (SacrificeFollowup::PowerLifeDraw { .. }, Some(object))
                        if r.then_put_hand_max.is_none() && r.total == sacrificed_power(host, state, entry, object)? => {}
                    (SacrificeFollowup::Draw { .. } | SacrificeFollowup::DrawThenPutHandCards { .. }, None) => {}
                    _ => return Err(invalid_state("sacrifice draw has a mismatched committed result")),
                }
                host.validate_draw_continuation(
                    state,
                    catalog,
                    r.actor,
                    crate::compat::cause(entry),
                    &r.continuation,
                )
                .map_err(|error| effect_error(entry, error))
            }
            Self::AwaitingDamageMove(r) => {
                if entry.id != r.stack {
                    return Err(invalid_state(
                        "committed sacrifice damage move lost its stack entry",
                    ));
                }
                host.validate_damage_continuation_with_catalog(state, catalog, &r.continuation)
                    .map_err(|error| effect_error(entry, error))
            }
        }
    }
    fn resume(
        self,
        host: &dyn EffectsZonesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: NativeDecisionReceipt,
    ) -> Result<SacrificeStep, Error> {
        if grant.actor() != self.actor() {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "committed sacrifice decision belongs to another pilot",
            ));
        }
        self.resume_unchecked(host, state, catalog, entry, selection)
    }
    fn resume_unchecked(
        self,
        host: &dyn EffectsZonesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
    ) -> Result<SacrificeStep, Error> {
        match self {
            Self::AwaitingSacrifice(mut r) => {
                r.validate(host, state, catalog, entry)?;
                let offered =
                    eligible_for_sacrifice(host, state, catalog, entry, r.spec.domain, r.active)?;
                let (min, max) = sacrifice_bounds(&r.spec, offered.len());
                let selected = decode_selection_cards(selection, &offered, min, max)?;
                r.chosen.push(SacrificeSeatChoice {
                    seat: r.active,
                    selected,
                });
                r.cursor += 1;
                while let Some(&next_seat) = r.order.get(r.cursor) {
                    if !eligible_for_sacrifice(host, state, catalog, entry, r.spec.domain, next_seat)?
                        .is_empty()
                    {
                        r.active = next_seat;
                        return Ok(SacrificeStep::Pending(Self::AwaitingSacrifice(r)));
                    }
                    r.chosen.push(SacrificeSeatChoice {
                        seat: next_seat,
                        selected: Vec::new(),
                    });
                    r.cursor += 1;
                }
                r.finish_commit(host, state, catalog, entry, None)
            }
            Self::AwaitingSacrificeMove(r) => {
                let answer = host.decode_zone_choice(r.continuation.choice(), selection)?;
                let progress = host.resume_zone_change(state, catalog, r.continuation, answer)
                    .map_err(|error| effect_error(entry, error))?;
                r.request.finish_commit(host, state, catalog, entry, Some(progress))
            }
            Self::AwaitingFollowup(r) => {
                if !entry.targets_checked || entry.id != r.stack {
                    return Err(invalid_state(
                        "committed sacrifice follow-up no longer matches its active stack entry",
                    ));
                }
                let offered = eligible_followup_cards(host, state,
                    catalog,
                    r.actor,
                    r.kind,
                    r.sacrificed_count,
                    &r.excluded_graveyard,
                )?;
                let (min, max) = followup_bounds(r.kind, r.sacrificed_count, offered.len());
                let selected = decode_selection_cards(selection, &offered, min, max)?;
                if matches!(r.kind, FollowupChoiceKind::PutHandCards { .. }) {
                    validate_one_of_each_hand_selection(host, state, catalog, &selected)?;
                }
                let (destination, controller, tapped, shuffle_after) = match r.kind {
                    FollowupChoiceKind::SearchLandsTapped => {
                        (Zone::Battlefield, Some(r.actor), true, true)
                    }
                    FollowupChoiceKind::SearchCreatureByManaValue => {
                        (Zone::Battlefield, Some(r.actor), false, true)
                    }
                    FollowupChoiceKind::ReturnCreatures { .. } => {
                        (Zone::Battlefield, Some(r.actor), false, false)
                    }
                    FollowupChoiceKind::ReturnOtherPermanent { to_hand } => {
                        if to_hand {
                            (Zone::Hand, None, false, false)
                        } else {
                            (Zone::Battlefield, Some(r.actor), false, false)
                        }
                    }
                    FollowupChoiceKind::PutHandCards { .. } => {
                        (Zone::Battlefield, Some(r.actor), false, false)
                    }
                };
                let mut proposals = Vec::with_capacity(selected.len());
                for &object in &selected {
                    let proposal = ZoneProposal::for_object(state, object, destination, controller)
                        .map_err(|error| effect_error(entry, error))?;
                    proposals.push(proposal);
                }
                let options = ZoneOptions {
                    enters_tapped: if tapped { selected } else { Vec::new() },
                    cause: crate::compat::cause(entry),
                    ..ZoneOptions::default()
                };
                finish_followup_move(host, state,
                    catalog,
                    entry,
                    r.actor,
                    shuffle_after,
                    r.path,
                    proposals,
                    options,
                    None,
                )
            }
            Self::AwaitingFollowupMove(r) => {
                let answer = host.decode_zone_choice(r.continuation.choice(), selection)?;
                let progress = host.resume_zone_change(state, catalog, r.continuation, answer)
                    .map_err(|error| effect_error(entry, error))?;
                finish_followup_move(host, state,
                    catalog,
                    entry,
                    r.actor,
                    r.shuffle_after,
                    r.path,
                    r.proposals,
                    r.options,
                    Some(progress),
                )
            }
            Self::AwaitingDrawMove(r) => {
                let answer = host.decode_zone_choice(r.continuation.choice(), selection)?;
                let progress = host.resume_zone_change(state, catalog, r.continuation, answer)
                    .map_err(|error| effect_error(entry, error))?;
                run_draws(host, state,
                    catalog,
                    entry,
                    r.path,
                    r.actor,
                    r.total,
                    r.drawn_so_far,
                    r.power_source,
                    r.then_put_hand_max,
                    Some(DrawProgress::Zone(progress)),
                )
            }
            Self::AwaitingDamageMove(r) => {
                let selected =
                    host.decode_damage_replacement(r.continuation.choice(), selection)?;
                match host.resume_damage_with_catalog(state, catalog, r.continuation, selected)
                    .map_err(|error| effect_error(entry, error))?
                {
                    DamageProgress::Complete(draft) => {
                        host.commit_damage_with_catalog_cause(
                            state,
                            catalog,
                            draft,
                            crate::compat::cause(entry),
                        )
                        .map_err(|error| effect_error(entry, error))?;
                        Ok(SacrificeStep::Complete(true))
                    }
                    DamageProgress::Awaiting(continuation) => {
                        Ok(SacrificeStep::Pending(Self::AwaitingDamageMove(
                            FollowupDamageMove {
                                stack: entry.id,
                                path: r.path,
                                continuation,
                            },
                        )))
                    }
                }
            }
        }
    }
}


#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn other_creature_result_reads_departure_power_and_honors_decline() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn committed_token_requires_one_creature_from_each_opponent() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn pitiless_carnage_sacrifices_two_and_draws_two() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn god_eternal_bontu_excludes_self_and_allows_zero_sacrifice() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn renounce_gains_two_life_per_sacrificed_permanent() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn mana_seism_adds_colorless_per_land_sacrificed() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn landslide_deals_damage_equal_to_mountains_sacrificed() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn scapeshift_puts_chosen_lands_tapped_and_shuffles_even_on_zero() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn deadly_brew_excludes_controller_sacrificed_card_as_another() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn yunas_decision_rejects_two_creatures_and_accepts_creature_plus_land() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn hunger_tide_rises_filters_creature_mana_value_by_sacrifice_count() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn lich_knights_conquest_returns_nontoken_creature_and_excludes_tokens() {}
}
