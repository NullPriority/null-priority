//! CR 701.17 committed sacrifice choosing and count-bound follow-up execution
//! for `Operation::CommittedSacrifice`.

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};

use super::mana_op::{self, ManaRecipient};
use super::{batch, effect_error, invalid_state, path};
use crate::game::artifacts::instruction::ManaRetention;
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::private_selection::{
    CommittedSacrificeSpec, SacrificeDomain, SacrificeFollowup,
};
use crate::game::artifacts::quantity::AmountExpr;
use crate::game::artifacts::{CardType, Catalog, Operation, RecipientRef};
use crate::game::events::{
    self, DamageContinuation, DamageProgress, DamageProposal, DepartureDemand, DrawMode,
    DrawProgress, DrawResult, EventKind, ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProgress,
    ZoneProposal,
};
use crate::game::layers::{self, CharacteristicFacts};
use crate::game::scheduler::{self, NativeDecisionReceipt, StackEntry, replies};
use crate::game::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SacrificeSeatChoice {
    pub seat: SeatId,
    pub selected: Vec<ObjectRef>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SacrificeChoice {
    stack: StackId,
    path: InstructionPath,
    spec: CommittedSacrificeSpec,
    order: Vec<SeatId>,
    cursor: usize,
    active: SeatId,
    chosen: Vec<SacrificeSeatChoice>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct SacrificeMove {
    request: SacrificeChoice,
    continuation: ZoneContinuation,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum FollowupChoiceKind {
    SearchLandsTapped,
    SearchCreatureByManaValue,
    ReturnCreatures { exact_count: bool },
    ReturnOtherPermanent { to_hand: bool },
    PutHandCards { maximum: u16 },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct FollowupChoice {
    stack: StackId,
    path: InstructionPath,
    actor: SeatId,
    kind: FollowupChoiceKind,
    sacrificed_count: u32,
    excluded_graveyard: Vec<ObjectRef>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct FollowupMove {
    stack: StackId,
    path: InstructionPath,
    actor: SeatId,
    shuffle_after: bool,
    proposals: Vec<ZoneProposal>,
    options: ZoneOptions,
    continuation: ZoneContinuation,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct FollowupDrawMove {
    stack: StackId,
    path: InstructionPath,
    actor: SeatId,
    total: u32,
    drawn_so_far: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    power_source: Option<ObjectRef>,
    then_put_hand_max: Option<u16>,
    continuation: ZoneContinuation,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct FollowupDamageMove {
    stack: StackId,
    path: InstructionPath,
    continuation: DamageContinuation,
}

/// All suspendable phases of `Operation::CommittedSacrifice`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "phase", rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum CommittedSacrificePending {
    AwaitingSacrifice(SacrificeChoice),
    AwaitingSacrificeMove(SacrificeMove),
    AwaitingFollowup(FollowupChoice),
    AwaitingFollowupMove(FollowupMove),
    AwaitingDrawMove(FollowupDrawMove),
    AwaitingDamageMove(FollowupDamageMove),
}

pub(crate) enum SacrificeStep {
    Complete(bool),
    Pending(CommittedSacrificePending),
}

fn ordered_seats(state: &State, entry: &StackEntry, players: RecipientRef) -> Result<Vec<SeatId>, Error> {
    let apnap = scheduler::apnap_order(state);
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
        let Some(facts) = layers::current_characteristics(state, catalog, reference)? else {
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
                let Some(facts) = layers::current_characteristics(state, catalog, reference)? else {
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
                    let Some(facts) = layers::current_characteristics(state, catalog, reference)?
                    else {
                        continue;
                    };
                    if !facts.has_type(CardType::Creature) {
                        continue;
                    }
                    let Some(mv) = layers::predicates::mana_value_of(state, catalog, reference)?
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
                let Some(facts) = layers::current_characteristics(state, catalog, reference)? else {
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
                let Some(facts) = layers::current_characteristics(state, catalog, reference)? else {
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
                let Some(facts) = layers::current_characteristics(state, catalog, reference)? else {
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
    let a = layers::current_characteristics(state, catalog, selected[0])?
        .ok_or_else(|| invalid_state("selected hand card lacks current facts"))?;
    let b = layers::current_characteristics(state, catalog, selected[1])?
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
        id: replies::SELECTION_CARDS.into(),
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
            None => events::prepare_draw_one(state, catalog, actor, super::cause(entry))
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
        match events::commit_draw_one(state, catalog, actor, DrawMode::DuringPlay, draft)
            .map_err(|error| effect_error(entry, error))?
        {
            DrawResult::Prohibited | DrawResult::Empty => break,
            DrawResult::Drawn { .. } | DrawResult::Replaced { .. } | DrawResult::ExiledForTurn => {
                drawn_so_far += 1;
            }
        }
    }
    if let Some(maximum) = then_put_hand_max {
        return start_followup_choice(
            state,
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
        eligible_followup_cards(state, catalog, actor, kind, sacrificed_count, &excluded_graveyard)?;
    let (_, max) = followup_bounds(kind, sacrificed_count, eligible.len());
    if max == 0 {
        if matches!(
            kind,
            FollowupChoiceKind::SearchLandsTapped | FollowupChoiceKind::SearchCreatureByManaValue
        ) {
            events::shuffle_library_for_effect(state, actor, super::cause(entry))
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

fn sacrificed_power(state: &State, entry: &StackEntry, object: ObjectRef) -> Result<u32, Error> {
    let receipt = events::departure(state, object)
        .ok_or_else(|| invalid_state("power result lacks its committed departure"))?;
    let facts = receipt.effective()
        .ok_or_else(|| invalid_state("power result lacks prior characteristics"))?;
    if receipt.before.origin != Zone::Battlefield || facts.controller != entry.object.controller
        || !facts.has_type(CardType::Creature) || entry.object.source == Some(object)
        || !matches!(events::event_at(state, receipt.event), Some(row)
            if row.cause == super::cause(entry)
                && matches!(&row.kind, EventKind::ZoneChanged { details: Some(details), .. } if details.sacrificed))
    {
        return Err(invalid_state("power result requires another creature sacrificed by this effect"));
    }
    let power = facts.power.ok_or_else(|| invalid_state("sacrificed creature lacks power"))?;
    Ok(power.max(0) as u32)
}

fn dispatch_followup(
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
            run_draws(state, catalog, entry, path, controller, total, 0, None, None, None)
        }
        SacrificeFollowup::GainLife { per_sacrifice } => {
            let amount = controller_sacrificed
                .checked_mul(u32::from(per_sacrifice))
                .ok_or_else(|| invalid_state("committed sacrifice life count overflow"))?;
            if amount == 0 {
                return Ok(SacrificeStep::Complete(any_sacrificed));
            }
            let source = super::bindings::source_facts(state, catalog, entry)?;
            events::apply_life_gain(state, catalog, controller, amount, source)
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
            let outcome = mana_op::execute_for_recipient(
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
            let dmg_target = batch::damage_target_from_wire(
                wire_target,
                "committed sacrifice damage cannot target a stack object",
            )?;
            batch::validate_damageable_target(state, catalog, dmg_target)?;
            let source = batch::damage_source_or(state, catalog, entry, || {
                invalid_state("committed sacrifice damage lacks source facts")
            })?;
            let proposal = DamageProposal {
                source,
                target: dmg_target,
                amount,
                combat: false,
            };
            match events::prepare_damage_with_catalog(state, catalog, vec![proposal])
                .map_err(|error| effect_error(entry, error))?
            {
                DamageProgress::Complete(draft) => {
                    events::commit_damage_with_catalog_cause(
                        state,
                        catalog,
                        draft,
                        super::cause(entry),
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
        SacrificeFollowup::SearchLandsToBattlefieldTapped => start_followup_choice(
            state,
            catalog,
            entry,
            path,
            controller,
            FollowupChoiceKind::SearchLandsTapped,
            controller_sacrificed,
            Vec::new(),
            any_sacrificed,
        ),
        SacrificeFollowup::SearchCreatureByManaValue => start_followup_choice(
            state,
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
            start_followup_choice(
                state,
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
            start_followup_choice(
                state,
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
            run_draws(
                state,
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
pub(crate) fn begin(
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
    let Operation::CommittedSacrifice { spec } = path::operation_at(catalog, entry, &path)? else {
        return Err(invalid_state(
            "committed sacrifice has no authored operand",
        ));
    };
    spec.validate()?;
    let order = ordered_seats(state, entry, spec.players.clone())?;
    let mut cursor = 0;
    let mut chosen = Vec::new();
    while let Some(&seat) = order.get(cursor) {
        if !eligible_for_sacrifice(state, catalog, entry, spec.domain, seat)?.is_empty() {
            break;
        }
        chosen.push(SacrificeSeatChoice {
            seat,
            selected: Vec::new(),
        });
        cursor += 1;
    }
    let Some(&active) = order.get(cursor) else {
        return dispatch_followup(state, catalog, entry, path, spec, 0, Vec::new(), false);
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

impl SacrificeChoice {
    fn validate_common(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if !entry.targets_checked || entry.id != self.stack {
            return Err(invalid_state(
                "committed sacrifice no longer matches its active stack entry",
            ));
        }
        let Operation::CommittedSacrifice { spec } = path::operation_at(catalog, entry, &self.path)?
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
        if ordered_seats(state, entry, self.spec.players.clone())? != self.order {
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
                eligible_for_sacrifice(state, catalog, entry, self.spec.domain, record.seat)?;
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
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        self.validate_common(state, catalog, entry)?;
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
            cause: super::cause(entry),
            ..ZoneOptions::default()
        };
        Ok((proposals, owners, options, demands))
    }

    fn finish_commit(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        resumed: Option<ZoneProgress>,
    ) -> Result<SacrificeStep, Error> {
        let (proposals, proposal_owners, options, demands) = self.build_commit_batch(state, entry)?;
        if proposals.is_empty() {
            return dispatch_followup(
                state,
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
            None => events::prepare_zone_with_options(state, catalog, proposals, options)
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
        let arrivals = events::commit_effect_sacrifices(state, catalog, draft, demands)
            .map_err(|error| effect_error(entry, error))?;
        let controller = entry.object.controller;
        match &self.spec.followup {
            SacrificeFollowup::PowerLifeDraw { .. } => {
                let [arrival] = arrivals.as_slice() else {
                    return Err(invalid_state("power result requires one committed sacrifice"));
                };
                let amount = sacrificed_power(state, entry, arrival.previous)?;
                if amount == 0 {
                    return Ok(SacrificeStep::Complete(true));
                }
                let source = super::bindings::source_facts(state, catalog, entry)?;
                events::apply_life_gain(state, catalog, controller, amount, source)
                    .map_err(|error| effect_error(entry, error))?;
                return run_draws(state, catalog, entry, self.path, controller, amount, 0,
                    Some(arrival.previous), None, None);
            }
            SacrificeFollowup::TokenPerSacrifice { token } => {
                let count = u32::try_from(arrivals.len()).map_err(|_| invalid_state("sacrifice count exceeds u32"))?;
                super::create_token_for(state, catalog, entry, token, count, None, false, false, None)?;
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
        dispatch_followup(
            state,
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
            events::shuffle_library_for_effect(state, actor, super::cause(entry))
                .map_err(|error| effect_error(entry, error))?;
        }
        return Ok(SacrificeStep::Complete(true));
    }
    let progress = match resumed {
        Some(progress) => progress,
        None => events::prepare_zone_with_options(state, catalog, proposals.clone(), options.clone())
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
    events::commit_zone_change_with_demands(state, catalog, draft, BTreeMap::new())
        .map_err(|error| effect_error(entry, error))?;
    if shuffle_after {
        events::shuffle_library_for_effect(state, actor, super::cause(entry))
            .map_err(|error| effect_error(entry, error))?;
    }
    Ok(SacrificeStep::Complete(true))
}

impl CommittedSacrificePending {
    pub(crate) fn path(&self) -> &InstructionPath {
        match self {
            Self::AwaitingSacrifice(r) => &r.path,
            Self::AwaitingSacrificeMove(r) => &r.request.path,
            Self::AwaitingFollowup(r) => &r.path,
            Self::AwaitingFollowupMove(r) => &r.path,
            Self::AwaitingDrawMove(r) => &r.path,
            Self::AwaitingDamageMove(r) => &r.path,
        }
    }

    pub(crate) fn actor(&self) -> SeatId {
        match self {
            Self::AwaitingSacrifice(r) => r.active,
            Self::AwaitingSacrificeMove(r) => r.continuation.choice().actor,
            Self::AwaitingFollowup(r) => r.actor,
            Self::AwaitingFollowupMove(r) => r.continuation.choice().actor,
            Self::AwaitingDrawMove(r) => r.continuation.choice().actor,
            Self::AwaitingDamageMove(r) => r.continuation.choice().actor,
        }
    }

    pub(crate) fn held_zone_choice(&self) -> Option<&ZoneChoice> {
        match self {
            Self::AwaitingSacrificeMove(r) => Some(r.continuation.choice()),
            Self::AwaitingFollowupMove(r) => Some(r.continuation.choice()),
            Self::AwaitingDrawMove(r) => Some(r.continuation.choice()),
            _ => None,
        }
    }

    pub(crate) fn slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        match self {
            Self::AwaitingSacrifice(r) => {
                r.validate(state, catalog, entry)?;
                let offered =
                    eligible_for_sacrifice(state, catalog, entry, r.spec.domain, r.active)?;
                let (min, max) = sacrifice_bounds(&r.spec, offered.len());
                slot_for_objects(offered, min, max)
            }
            Self::AwaitingSacrificeMove(r) => scheduler::zone_choice_slot(r.continuation.choice()),
            Self::AwaitingFollowup(r) => {
                self.validate(state, catalog, entry)?;
                let offered = eligible_followup_cards(
                    state,
                    catalog,
                    r.actor,
                    r.kind,
                    r.sacrificed_count,
                    &r.excluded_graveyard,
                )?;
                let (min, max) = followup_bounds(r.kind, r.sacrificed_count, offered.len());
                slot_for_objects(offered, min, max)
            }
            Self::AwaitingFollowupMove(r) => scheduler::zone_choice_slot(r.continuation.choice()),
            Self::AwaitingDrawMove(r) => scheduler::zone_choice_slot(r.continuation.choice()),
            Self::AwaitingDamageMove(r) => Ok(scheduler::damage_replacement_slot(
                r.continuation.choice(),
            )),
        }
    }

    pub(crate) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        match self {
            Self::AwaitingSacrifice(r) => r.validate(state, catalog, entry),
            Self::AwaitingSacrificeMove(r) => {
                r.request.validate_common(state, catalog, entry)?;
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
                events::validate_zone_continuation(state, catalog, &r.continuation)
                    .map_err(|error| effect_error(entry, error))
            }
            Self::AwaitingFollowup(r) => {
                if !entry.targets_checked || entry.id != r.stack {
                    return Err(invalid_state(
                        "committed sacrifice follow-up no longer matches its active stack entry",
                    ));
                }
                let Operation::CommittedSacrifice { .. } =
                    path::operation_at(catalog, entry, &r.path)?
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
                events::validate_zone_continuation(state, catalog, &r.continuation)
                    .map_err(|error| effect_error(entry, error))
            }
            Self::AwaitingDrawMove(r) => {
                if entry.id != r.stack {
                    return Err(invalid_state(
                        "committed sacrifice draw move lost its stack entry",
                    ));
                }
                let Operation::CommittedSacrifice { spec } = path::operation_at(catalog, entry, &r.path)? else {
                    return Err(invalid_state("sacrifice draw lost its authored instruction"));
                };
                if r.actor != entry.object.controller || r.drawn_so_far >= r.total {
                    return Err(invalid_state("sacrifice draw actor or cursor changed"));
                }
                match (&spec.followup, r.power_source) {
                    (SacrificeFollowup::PowerLifeDraw { .. }, Some(object))
                        if r.then_put_hand_max.is_none() && r.total == sacrificed_power(state, entry, object)? => {}
                    (SacrificeFollowup::Draw { .. } | SacrificeFollowup::DrawThenPutHandCards { .. }, None) => {}
                    _ => return Err(invalid_state("sacrifice draw has a mismatched committed result")),
                }
                events::validate_draw_continuation(
                    state,
                    catalog,
                    r.actor,
                    super::cause(entry),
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
                events::validate_damage_continuation_with_catalog(state, catalog, &r.continuation)
                    .map_err(|error| effect_error(entry, error))
            }
        }
    }

    pub(crate) fn resume(
        self,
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
        self.resume_unchecked(state, catalog, entry, selection)
    }

    fn resume_unchecked(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
    ) -> Result<SacrificeStep, Error> {
        match self {
            Self::AwaitingSacrifice(mut r) => {
                r.validate(state, catalog, entry)?;
                let offered =
                    eligible_for_sacrifice(state, catalog, entry, r.spec.domain, r.active)?;
                let (min, max) = sacrifice_bounds(&r.spec, offered.len());
                let selected = replies::decode_selection_cards(selection, &offered, min, max)?;
                r.chosen.push(SacrificeSeatChoice {
                    seat: r.active,
                    selected,
                });
                r.cursor += 1;
                while let Some(&next_seat) = r.order.get(r.cursor) {
                    if !eligible_for_sacrifice(state, catalog, entry, r.spec.domain, next_seat)?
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
                r.finish_commit(state, catalog, entry, None)
            }
            Self::AwaitingSacrificeMove(r) => {
                let answer = scheduler::decode_zone_choice(r.continuation.choice(), selection)?;
                let progress = events::resume_zone_change(state, catalog, r.continuation, answer)
                    .map_err(|error| effect_error(entry, error))?;
                r.request.finish_commit(state, catalog, entry, Some(progress))
            }
            Self::AwaitingFollowup(r) => {
                if !entry.targets_checked || entry.id != r.stack {
                    return Err(invalid_state(
                        "committed sacrifice follow-up no longer matches its active stack entry",
                    ));
                }
                let offered = eligible_followup_cards(
                    state,
                    catalog,
                    r.actor,
                    r.kind,
                    r.sacrificed_count,
                    &r.excluded_graveyard,
                )?;
                let (min, max) = followup_bounds(r.kind, r.sacrificed_count, offered.len());
                let selected = replies::decode_selection_cards(selection, &offered, min, max)?;
                if matches!(r.kind, FollowupChoiceKind::PutHandCards { .. }) {
                    validate_one_of_each_hand_selection(state, catalog, &selected)?;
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
                    cause: super::cause(entry),
                    ..ZoneOptions::default()
                };
                finish_followup_move(
                    state,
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
                let answer = scheduler::decode_zone_choice(r.continuation.choice(), selection)?;
                let progress = events::resume_zone_change(state, catalog, r.continuation, answer)
                    .map_err(|error| effect_error(entry, error))?;
                finish_followup_move(
                    state,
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
                let answer = scheduler::decode_zone_choice(r.continuation.choice(), selection)?;
                let progress = events::resume_zone_change(state, catalog, r.continuation, answer)
                    .map_err(|error| effect_error(entry, error))?;
                run_draws(
                    state,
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
                    scheduler::decode_damage_replacement(r.continuation.choice(), selection)?;
                match events::resume_damage_with_catalog(state, catalog, r.continuation, selected)
                    .map_err(|error| effect_error(entry, error))?
                {
                    DamageProgress::Complete(draft) => {
                        events::commit_damage_with_catalog_cause(
                            state,
                            catalog,
                            draft,
                            super::cause(entry),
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
    use super::*;
    use crate::game::artifacts::action_targets::TargetRequirement;
    use crate::game::artifacts::instruction_path::InstructionPath;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationResult,
        ActivationSpec, ActivationTiming, CardDefinition, CardProvenance, ManaColor, ManaCost,
        TokenDefinition, TriggerEvent, fixture_catalog_v6, fixture_catalog_v6_with_tokens,
    };
    use crate::game::effects::validate_ability_operations;
    use crate::game::events::TriggerContext;
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
    use crate::game::wire::ChoiceInput;

    fn prov() -> CardProvenance {
        let pin = "1".repeat(64);
        CardProvenance {
            oracle_source_hash: pin.clone(),
            rulings_source_hash: pin.clone(),
            card_program_fingerprint: pin,
            commander_legal: true,
        }
    }

    fn card_def(
        id: &str,
        name: &str,
        types: Vec<CardType>,
        subtypes: Vec<&str>,
        token: bool,
        generic_cost: u8,
        mut abilities: Vec<AbilityDefinition>,
    ) -> CardDefinition {
        assert!(!token, "tokens must use TokenDefinition and fixture_catalog_v6_with_tokens");
        let is_creature = types.contains(&CardType::Creature);
        let is_land = types.contains(&CardType::Land);
        let is_spell = types.contains(&CardType::Instant) || types.contains(&CardType::Sorcery);
        if is_land {
            if abilities.is_empty() {
                let mana_color = if subtypes.iter().any(|s| s.eq_ignore_ascii_case("mountain")) {
                    ManaColor::Red
                } else if subtypes.iter().any(|s| s.eq_ignore_ascii_case("forest")) {
                    ManaColor::Green
                } else if subtypes.iter().any(|s| s.eq_ignore_ascii_case("plains")) {
                    ManaColor::White
                } else {
                    ManaColor::Colorless
                };
                abilities.push(AbilityDefinition {
                    id: format!("{id}:mana"),
                    kind: AbilityKind::Activated {
                        activation: ActivationSpec::from_v1(mana_color),
                    },
                    targets: vec![],
                    instructions: vec![],
                    costs: None,
                    modes: vec![],
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: vec![],
                });
            }
        } else if !abilities.iter().any(|ability| ability.kind == AbilityKind::Spell) {
            abilities.insert(
                0,
                AbilityDefinition {
                    id: format!("{id}:spell"),
                    kind: AbilityKind::Spell,
                    targets: vec![],
                    instructions: if is_spell {
                        vec![Operation::GainLife { amount: 1 }]
                    } else {
                        vec![]
                    },
                    costs: None,
                    modes: vec![],
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: vec![],
                },
            );
        }
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types: types,
            legendary: false,
            basic: false,
            token: false,
            subtypes: subtypes.into_iter().map(str::to_string).collect(),
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: vec![],
            color_identity: vec![],
            mana_cost: if generic_cost == 0 && !is_creature {
                None
            } else {
                Some(ManaCost {
                    generic: generic_cost.into(),
                    colored: [0; 6],
                })
            },
            aura_enchant: None,
            saga_final_chapter: None,
            abilities,
            source: prov(),
        }
    }

    fn triggered_ability(
        id: &str,
        event: TriggerEvent,
        targets: Vec<TargetRequirement>,
        spec: CommittedSacrificeSpec,
    ) -> AbilityDefinition {
        AbilityDefinition {
            id: id.into(),
            kind: AbilityKind::Triggered { event },
            targets,
            instructions: vec![Operation::CommittedSacrifice { spec }],
            costs: None,
            modes: vec![],
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: vec![],
        }
    }

    fn food_token_def(
        token_id: &str,
        parent_card: &str,
        parent_ability: &str,
    ) -> TokenDefinition {
        TokenDefinition {
            id: token_id.into(),
            parent_card: parent_card.into(),
            parent_ability: parent_ability.into(),
            instruction_path: None,
            definition_sha256: String::new(),
            name: "Food".into(),
            card_types: vec![CardType::Artifact],
            legendary: false,
            subtypes: vec!["food".into()],
            colors: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            abilities: vec![AbilityDefinition {
                id: format!("{token_id}:activated:0"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 2,
                                colored: [0; 6],
                            },
                            tap_source: true,
                            untap_source: false,
                            sacrifice_source: true,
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
                targets: vec![],
                instructions: vec![Operation::GainLife { amount: 3 }],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }],
        }
    }

    fn spell_ability(id: &str, targets: Vec<TargetRequirement>, spec: CommittedSacrificeSpec) -> AbilityDefinition {
        AbilityDefinition {
            id: id.into(),
            kind: AbilityKind::Spell,
            targets,
            instructions: vec![Operation::CommittedSacrifice { spec }],
            costs: None,
            modes: vec![],
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: vec![],
        }
    }

    fn make_entry(
        card_id: &str,
        ability_id: &str,
        controller: SeatId,
        source: Option<ObjectRef>,
        targets: Vec<Target>,
    ) -> StackEntry {
        StackEntry {
            id: StackId(1),
            trigger_context: TriggerContext::None,
            trigger_source_damage: None,
            trigger_occurrence: None,
            public_announcement: None,
            paid_cost: None,
            action_announcement: None,
            note: None,
            previous_effect_result: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            ward_payment: None,
            counter_target_snapshot: None,
            is_copy: false,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            object: StackObject {
                controller,
                kind: StackKind::Spell,
                source,
                program: ProgramRef {
                    card: card_id.into(),
                    ability: Some(ability_id.into()),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
        }
    }

    fn pick(refs: &[ObjectRef]) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: replies::SELECTION_CARDS.into(),
                values: refs
                    .iter()
                    .copied()
                    .map(|object| ChoiceValue::Target {
                        target: Target::Object { object },
                    })
                    .collect(),
            }],
        }
    }

    fn reply(
        pending: CommittedSacrificePending,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        actor: SeatId,
        refs: &[ObjectRef],
    ) -> Result<SacrificeStep, Error> {
        assert_eq!(pending.actor(), actor);
        pending.resume_unchecked(state, catalog, entry, &pick(refs))
    }

    fn stack_source(state: &State, owner: SeatId) -> ObjectRef {
        state
            .cards()
            .find(|card| card.zone == Zone::Stack && card.owner == owner)
            .unwrap()
            .reference()
    }

    fn base_state(catalog: &Catalog, cards: Vec<FixtureCard>) -> State {
        let mut hand_counts: BTreeMap<SeatId, usize> = BTreeMap::new();
        let mut stack_positions = Vec::new();
        let cards = cards
            .into_iter()
            .map(|mut card| {
                if card.zone == Zone::Stack {
                    let pos = *hand_counts.entry(card.owner).or_default();
                    stack_positions.push((card.owner, pos));
                    card.zone = Zone::Hand;
                }
                if card.zone == Zone::Hand {
                    *hand_counts.entry(card.owner).or_default() += 1;
                }
                card
            })
            .collect();
        let mut state = State::from_fixture(
            catalog,
            Fixture {
                game_id: "committed-sacrifice-test".into(),
                seed: 7,
                first_player: SeatId(0),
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
                cards,
            },
        )
        .unwrap();
        for (owner, pos) in stack_positions.into_iter().rev() {
            let id = state.objects_in(owner, Zone::Hand)[pos];
            let reference = state.card(id).unwrap().reference();
            state
                .move_object(reference, Zone::Stack, Some(owner))
                .unwrap();
        }
        state
    }

    #[test]
    fn other_creature_result_reads_departure_power_and_honors_decline() {
        let id = "81000000-0000-0000-0000-000000000091";
        let ability_id = format!("{id}:etb");
        let a = SeatId(0);
        for optional in [false, true] {
            let spec = CommittedSacrificeSpec {
                players: RecipientRef::Controller, domain: SacrificeDomain::OtherCreatures, any_number: false,
                followup: SacrificeFollowup::PowerLifeDraw { optional },
            };
            let ability = triggered_ability(&ability_id, TriggerEvent::SelfEnteredBattlefield, vec![], spec);
            let catalog = fixture_catalog_v6(vec![
                card_def(id, "Creature fixture", vec![CardType::Creature], vec![], false, 2, vec![ability])
            ]).unwrap();
            let card = |zone| FixtureCard {
                definition: id.into(), owner: a, controller: a, zone, tapped: false, commander: false,
            };
            let mut state = base_state(&catalog, vec![
                card(Zone::Battlefield), card(Zone::Battlefield), card(Zone::Library), card(Zone::Library),
            ]);
            let source = state.card(state.objects_in(a, Zone::Battlefield)[0]).unwrap().reference();
            let other = state.card(state.objects_in(a, Zone::Battlefield)[1]).unwrap().reference();
            let mut entry = make_entry(id, &ability_id, a, Some(source), vec![]);
            entry.object.kind = StackKind::TriggeredAbility;
            let SacrificeStep::Pending(request) =
                begin(&mut state, &catalog, &entry, InstructionPath::flat(0).unwrap()).unwrap()
            else { panic!("expected sacrifice offer") };
            let slot = request.slot(&state, &catalog, &entry).unwrap();
            assert_eq!((slot.min, slot.max, slot.options.len()), (if optional { 0 } else { 1 }, 1, 1));
            assert!(reply(request.clone(), &mut state, &catalog, &entry, a, &[source]).is_err());
            if optional {
                let mut declined = state.clone();
                assert!(matches!(reply(request.clone(), &mut declined, &catalog, &entry, a, &[]),
                    Ok(SacrificeStep::Complete(false))));
                assert_eq!(declined, state);
            } else {
                assert!(reply(request.clone(), &mut state, &catalog, &entry, a, &[]).is_err());
            }
            let before = state.player(a).unwrap().life;
            assert!(matches!(reply(request, &mut state, &catalog, &entry, a, &[other]),
                Ok(SacrificeStep::Complete(true))));
            assert_eq!(state.player(a).unwrap().life, before + 2);
            assert_eq!(state.objects_in(a, Zone::Hand).len(), 2);
            assert!(state.object(source).is_ok());
        }
    }

    #[test]
    fn committed_token_requires_one_creature_from_each_opponent() {
        let mut spec = CommittedSacrificeSpec {
            players: RecipientRef::Opponents, domain: SacrificeDomain::Creatures, any_number: false,
            followup: SacrificeFollowup::TokenPerSacrifice { token: "fixture-token".into() },
        };
        spec.validate().unwrap();
        let op = Operation::CommittedSacrifice { spec: spec.clone() };
        assert_eq!(op.token_definition().map(String::as_str), Some("fixture-token"));
        spec.players = RecipientRef::AllPlayers;
        assert!(spec.validate().is_err());
        spec.players = RecipientRef::Opponents;
        spec.domain = SacrificeDomain::Permanents;
        assert!(spec.validate().is_err());
    }

    #[test]
    fn pitiless_carnage_sacrifices_two_and_draws_two() {
        let spell_id = "81000000-0000-0000-0000-000000000001";
        let perm_id = "81000000-0000-0000-0000-000000000002";
        let lib_id = "81000000-0000-0000-0000-000000000003";
        let spec = CommittedSacrificeSpec {
            players: RecipientRef::Controller,
            domain: SacrificeDomain::Permanents,
            any_number: true,
            followup: SacrificeFollowup::Draw { per_sacrifice: 1 },
        };
        let ability = spell_ability(&format!("{spell_id}:spell"), vec![], spec);
        let catalog = fixture_catalog_v6(vec![
            card_def(spell_id, "Pitiless Carnage", vec![CardType::Sorcery], vec![], false, 4, vec![ability.clone()]),
            card_def(perm_id, "Bear", vec![CardType::Creature], vec!["Bear"], false, 2, vec![]),
            card_def(lib_id, "Draw Card", vec![CardType::Sorcery], vec![], false, 1, vec![]),
        ])
        .unwrap();
        validate_ability_operations(&catalog, &ability).unwrap();

        let a = SeatId(0);
        let mut state = base_state(
            &catalog,
            vec![
                FixtureCard { definition: spell_id.into(), owner: a, controller: a, zone: Zone::Stack, tapped: false, commander: false },
                FixtureCard { definition: perm_id.into(), owner: a, controller: a, zone: Zone::Battlefield, tapped: false, commander: false },
                FixtureCard { definition: perm_id.into(), owner: a, controller: a, zone: Zone::Battlefield, tapped: false, commander: false },
                FixtureCard { definition: lib_id.into(), owner: a, controller: a, zone: Zone::Library, tapped: false, commander: false },
                FixtureCard { definition: lib_id.into(), owner: a, controller: a, zone: Zone::Library, tapped: false, commander: false },
                FixtureCard { definition: lib_id.into(), owner: a, controller: a, zone: Zone::Library, tapped: false, commander: false },
            ],
        );
        let source = stack_source(&state, a);
        let entry = make_entry(spell_id, &format!("{spell_id}:spell"), a, Some(source), vec![]);
        let bf: Vec<ObjectRef> = state
            .objects_in(a, Zone::Battlefield)
            .iter()
            .map(|&id| state.card(id).unwrap().reference())
            .collect();
        let SacrificeStep::Pending(pending) =
            begin(&mut state, &catalog, &entry, InstructionPath::flat(0).unwrap()).unwrap()
        else {
            panic!("expected sacrifice choice");
        };
        let slot = pending.slot(&state, &catalog, &entry).unwrap();
        assert_eq!((slot.min, slot.max), (0, 2));
        let SacrificeStep::Complete(applied) =
            reply(pending, &mut state, &catalog, &entry, a, &bf).unwrap()
        else {
            panic!("expected immediate draw completion");
        };
        assert!(applied);
        assert_eq!(state.objects_in(a, Zone::Battlefield).len(), 0);
        assert_eq!(state.objects_in(a, Zone::Graveyard).len(), 2);
        assert_eq!(state.objects_in(a, Zone::Hand).len(), 2);
        assert_eq!(state.objects_in(a, Zone::Library).len(), 1);
    }

    #[test]
    fn god_eternal_bontu_excludes_self_and_allows_zero_sacrifice() {
        let bontu_id = "81000000-0000-0000-0000-000000000011";
        let other_id = "81000000-0000-0000-0000-000000000012";
        let spec = CommittedSacrificeSpec {
            players: RecipientRef::Controller,
            domain: SacrificeDomain::OtherPermanents,
            any_number: true,
            followup: SacrificeFollowup::Draw { per_sacrifice: 1 },
        };
        let ability = triggered_ability(
            &format!("{bontu_id}:etb"),
            TriggerEvent::SelfEnteredBattlefield,
            vec![],
            spec,
        );
        let catalog = fixture_catalog_v6(vec![
            card_def(bontu_id, "God-Eternal Bontu", vec![CardType::Creature], vec!["Zombie"], false, 5, vec![ability]),
            card_def(other_id, "Other", vec![CardType::Artifact], vec![], false, 1, vec![]),
        ])
        .unwrap();
        let a = SeatId(0);
        let mut state = base_state(
            &catalog,
            vec![
                FixtureCard { definition: bontu_id.into(), owner: a, controller: a, zone: Zone::Battlefield, tapped: false, commander: false },
                FixtureCard { definition: other_id.into(), owner: a, controller: a, zone: Zone::Battlefield, tapped: false, commander: false },
            ],
        );
        let bontu_ref = state.card(state.objects_in(a, Zone::Battlefield)[0]).unwrap().reference();
        let other_ref = state.card(state.objects_in(a, Zone::Battlefield)[1]).unwrap().reference();
        let mut entry = make_entry(bontu_id, &format!("{bontu_id}:etb"), a, Some(bontu_ref), vec![]);
        entry.object.kind = StackKind::TriggeredAbility;
        let SacrificeStep::Pending(pending) =
            begin(&mut state, &catalog, &entry, InstructionPath::flat(0).unwrap()).unwrap()
        else {
            panic!("expected sacrifice choice");
        };
        let slot = pending.slot(&state, &catalog, &entry).unwrap();
        assert_eq!((slot.min, slot.max), (0, 1));
        assert_eq!(slot.options.len(), 1);
        assert!(matches!(slot.options[0], ChoiceValue::Target { target: Target::Object { object } } if object == other_ref));
        let SacrificeStep::Complete(applied) =
            reply(pending, &mut state, &catalog, &entry, a, &[]).unwrap()
        else {
            panic!("expected completion after 0 sacrifices");
        };
        assert!(!applied);
        assert_eq!(state.objects_in(a, Zone::Battlefield).len(), 2);
    }

    #[test]
    fn renounce_gains_two_life_per_sacrificed_permanent() {
        let spell_id = "81000000-0000-0000-0000-000000000021";
        let perm_id = "81000000-0000-0000-0000-000000000022";
        let spec = CommittedSacrificeSpec {
            players: RecipientRef::Controller,
            domain: SacrificeDomain::Permanents,
            any_number: true,
            followup: SacrificeFollowup::GainLife { per_sacrifice: 2 },
        };
        let ability = spell_ability(&format!("{spell_id}:spell"), vec![], spec);
        let catalog = fixture_catalog_v6(vec![
            card_def(spell_id, "Renounce", vec![CardType::Instant], vec![], false, 2, vec![ability]),
            card_def(perm_id, "Relic", vec![CardType::Artifact], vec![], false, 1, vec![]),
        ])
        .unwrap();
        let a = SeatId(0);
        let mut state = base_state(
            &catalog,
            vec![
                FixtureCard { definition: spell_id.into(), owner: a, controller: a, zone: Zone::Stack, tapped: false, commander: false },
                FixtureCard { definition: perm_id.into(), owner: a, controller: a, zone: Zone::Battlefield, tapped: false, commander: false },
                FixtureCard { definition: perm_id.into(), owner: a, controller: a, zone: Zone::Battlefield, tapped: false, commander: false },
            ],
        );
        let source = stack_source(&state, a);
        let bf: Vec<ObjectRef> = state.objects_in(a, Zone::Battlefield).iter().map(|&id| state.card(id).unwrap().reference()).collect();
        let entry = make_entry(spell_id, &format!("{spell_id}:spell"), a, Some(source), vec![]);
        let SacrificeStep::Pending(pending) = begin(&mut state, &catalog, &entry, InstructionPath::flat(0).unwrap()).unwrap() else { panic!() };
        let SacrificeStep::Complete(true) = reply(pending, &mut state, &catalog, &entry, a, &bf).unwrap() else { panic!() };
        assert_eq!(state.player(a).unwrap().life, 44);
    }

    #[test]
    fn mana_seism_adds_colorless_per_land_sacrificed() {
        let spell_id = "81000000-0000-0000-0000-000000000031";
        let land_id = "81000000-0000-0000-0000-000000000032";
        let spec = CommittedSacrificeSpec {
            players: RecipientRef::Controller,
            domain: SacrificeDomain::Lands,
            any_number: true,
            followup: SacrificeFollowup::AddMana {
                color: ManaColor::Colorless,
                per_sacrifice: 1,
            },
        };
        let ability = spell_ability(&format!("{spell_id}:spell"), vec![], spec);
        let catalog = fixture_catalog_v6(vec![
            card_def(spell_id, "Mana Seism", vec![CardType::Sorcery], vec![], false, 2, vec![ability]),
            card_def(land_id, "Mountain", vec![CardType::Land], vec!["Mountain"], false, 0, vec![]),
        ])
        .unwrap();
        let a = SeatId(0);
        let mut state = base_state(
            &catalog,
            vec![
                FixtureCard { definition: spell_id.into(), owner: a, controller: a, zone: Zone::Stack, tapped: false, commander: false },
                FixtureCard { definition: land_id.into(), owner: a, controller: a, zone: Zone::Battlefield, tapped: false, commander: false },
                FixtureCard { definition: land_id.into(), owner: a, controller: a, zone: Zone::Battlefield, tapped: false, commander: false },
            ],
        );
        let source = stack_source(&state, a);
        let bf: Vec<ObjectRef> = state.objects_in(a, Zone::Battlefield).iter().map(|&id| state.card(id).unwrap().reference()).collect();
        let entry = make_entry(spell_id, &format!("{spell_id}:spell"), a, Some(source), vec![]);
        let SacrificeStep::Pending(pending) = begin(&mut state, &catalog, &entry, InstructionPath::flat(0).unwrap()).unwrap() else { panic!() };
        let SacrificeStep::Complete(true) = reply(pending, &mut state, &catalog, &entry, a, &bf).unwrap() else { panic!() };
        assert_eq!(state.player(a).unwrap().mana[ManaColor::Colorless.index()], 2);
    }

    #[test]
    fn landslide_deals_damage_equal_to_mountains_sacrificed() {
        let spell_id = "81000000-0000-0000-0000-000000000041";
        let mtn_id = "81000000-0000-0000-0000-000000000042";
        let forest_id = "81000000-0000-0000-0000-000000000043";
        let spec = CommittedSacrificeSpec {
            players: RecipientRef::Controller,
            domain: SacrificeDomain::Mountains,
            any_number: true,
            followup: SacrificeFollowup::DealDamage {
                target: 0,
                per_sacrifice: 1,
            },
        };
        let ability = spell_ability(
            &format!("{spell_id}:spell"),
            vec![TargetRequirement::PlayerOrPlaneswalker],
            spec,
        );
        let catalog = fixture_catalog_v6(vec![
            card_def(spell_id, "Landslide", vec![CardType::Sorcery], vec![], false, 1, vec![ability.clone()]),
            card_def(mtn_id, "Mountain", vec![CardType::Land], vec!["Mountain"], false, 0, vec![]),
            card_def(forest_id, "Forest", vec![CardType::Land], vec!["Forest"], false, 0, vec![]),
        ])
        .unwrap();
        validate_ability_operations(&catalog, &ability).unwrap();
        let (a, b) = (SeatId(0), SeatId(1));
        let mut state = base_state(
            &catalog,
            vec![
                FixtureCard { definition: spell_id.into(), owner: a, controller: a, zone: Zone::Stack, tapped: false, commander: false },
                FixtureCard { definition: mtn_id.into(), owner: a, controller: a, zone: Zone::Battlefield, tapped: false, commander: false },
                FixtureCard { definition: forest_id.into(), owner: a, controller: a, zone: Zone::Battlefield, tapped: false, commander: false },
            ],
        );
        let source = stack_source(&state, a);
        let mtn = state.card(state.objects_in(a, Zone::Battlefield)[0]).unwrap().reference();
        let entry = make_entry(
            spell_id,
            &format!("{spell_id}:spell"),
            a,
            Some(source),
            vec![Target::Player { seat: b }],
        );
        let SacrificeStep::Pending(pending) = begin(&mut state, &catalog, &entry, InstructionPath::flat(0).unwrap()).unwrap() else { panic!() };
        let slot = pending.slot(&state, &catalog, &entry).unwrap();
        assert_eq!(slot.options.len(), 1);
        let SacrificeStep::Complete(true) = reply(pending, &mut state, &catalog, &entry, a, &[mtn]).unwrap() else { panic!() };
        assert_eq!(state.player(b).unwrap().life, 39);
    }

    #[test]
    fn scapeshift_puts_chosen_lands_tapped_and_shuffles_even_on_zero() {
        let spell_id = "81000000-0000-0000-0000-000000000051";
        let land_id = "81000000-0000-0000-0000-000000000052";
        let spec = CommittedSacrificeSpec {
            players: RecipientRef::Controller,
            domain: SacrificeDomain::Lands,
            any_number: true,
            followup: SacrificeFollowup::SearchLandsToBattlefieldTapped,
        };
        let ability = spell_ability(&format!("{spell_id}:spell"), vec![], spec);
        let catalog = fixture_catalog_v6(vec![
            card_def(spell_id, "Scapeshift", vec![CardType::Sorcery], vec![], false, 4, vec![ability]),
            card_def(land_id, "Forest", vec![CardType::Land], vec!["Forest"], false, 0, vec![]),
        ])
        .unwrap();
        let a = SeatId(0);
        let mut state = base_state(
            &catalog,
            vec![
                FixtureCard { definition: spell_id.into(), owner: a, controller: a, zone: Zone::Stack, tapped: false, commander: false },
                FixtureCard { definition: land_id.into(), owner: a, controller: a, zone: Zone::Battlefield, tapped: false, commander: false },
                FixtureCard { definition: land_id.into(), owner: a, controller: a, zone: Zone::Library, tapped: false, commander: false },
            ],
        );
        let source = stack_source(&state, a);
        let bf_land = state.card(state.objects_in(a, Zone::Battlefield)[0]).unwrap().reference();
        let lib_land = state.card(state.objects_in(a, Zone::Library)[0]).unwrap().reference();
        let entry = make_entry(spell_id, &format!("{spell_id}:spell"), a, Some(source), vec![]);
        let SacrificeStep::Pending(pending) = begin(&mut state, &catalog, &entry, InstructionPath::flat(0).unwrap()).unwrap() else { panic!() };
        let SacrificeStep::Pending(followup) = reply(pending, &mut state, &catalog, &entry, a, &[bf_land]).unwrap() else { panic!() };
        let SacrificeStep::Complete(true) = reply(followup, &mut state, &catalog, &entry, a, &[lib_land]).unwrap() else { panic!() };
        let entered_id = state.objects_in(a, Zone::Battlefield)[0];
        assert!(state.card(entered_id).unwrap().tapped);
        assert!(events::events_after(&state, events::EventId(0)).iter().any(|e| matches!(e.kind, EventKind::LibraryShuffled { .. })));
    }

    #[test]
    fn deadly_brew_excludes_controller_sacrificed_card_as_another() {
        let spell_id = "81000000-0000-0000-0000-000000000061";
        let creature_id = "81000000-0000-0000-0000-000000000062";
        let spec = CommittedSacrificeSpec {
            players: RecipientRef::AllPlayers,
            domain: SacrificeDomain::CreatureOrPlaneswalker,
            any_number: false,
            followup: SacrificeFollowup::ReturnOtherPermanentFromGraveyard { to_hand: true },
        };
        let ability = spell_ability(&format!("{spell_id}:spell"), vec![], spec);
        let catalog = fixture_catalog_v6(vec![
            card_def(spell_id, "Deadly Brew", vec![CardType::Sorcery], vec![], false, 2, vec![ability]),
            card_def(creature_id, "Bear", vec![CardType::Creature], vec!["Bear"], false, 2, vec![]),
        ])
        .unwrap();
        let (a, b) = (SeatId(0), SeatId(1));
        let mut state = base_state(
            &catalog,
            vec![
                FixtureCard { definition: spell_id.into(), owner: a, controller: a, zone: Zone::Stack, tapped: false, commander: false },
                FixtureCard { definition: creature_id.into(), owner: a, controller: a, zone: Zone::Battlefield, tapped: false, commander: false },
                FixtureCard { definition: creature_id.into(), owner: a, controller: a, zone: Zone::Graveyard, tapped: false, commander: false },
                FixtureCard { definition: creature_id.into(), owner: b, controller: b, zone: Zone::Battlefield, tapped: false, commander: false },
            ],
        );
        let source = stack_source(&state, a);
        let a_bf = state.card(state.objects_in(a, Zone::Battlefield)[0]).unwrap().reference();
        let a_gy = state.card(state.objects_in(a, Zone::Graveyard)[0]).unwrap().reference();
        let b_bf = state.card(state.objects_in(b, Zone::Battlefield)[0]).unwrap().reference();
        let entry = make_entry(spell_id, &format!("{spell_id}:spell"), a, Some(source), vec![]);
        let SacrificeStep::Pending(p1) = begin(&mut state, &catalog, &entry, InstructionPath::flat(0).unwrap()).unwrap() else { panic!() };
        let SacrificeStep::Pending(p2) = reply(p1, &mut state, &catalog, &entry, a, &[a_bf]).unwrap() else { panic!() };
        let SacrificeStep::Pending(followup) = reply(p2, &mut state, &catalog, &entry, b, &[b_bf]).unwrap() else { panic!() };
        let slot = followup.slot(&state, &catalog, &entry).unwrap();
        assert_eq!(slot.options.len(), 1);
        assert!(matches!(slot.options[0], ChoiceValue::Target { target: Target::Object { object } } if object == a_gy));
        let SacrificeStep::Complete(true) = reply(followup, &mut state, &catalog, &entry, a, &[a_gy]).unwrap() else { panic!() };
        assert_eq!(state.objects_in(a, Zone::Hand).len(), 1);
        assert_eq!(state.objects_in(a, Zone::Graveyard).len(), 1);
    }

    #[test]
    fn yunas_decision_rejects_two_creatures_and_accepts_creature_plus_land() {
        let spell_id = "81000000-0000-0000-0000-000000000071";
        let creature_id = "81000000-0000-0000-0000-000000000072";
        let land_id = "81000000-0000-0000-0000-000000000073";
        let spec = CommittedSacrificeSpec {
            players: RecipientRef::Controller,
            domain: SacrificeDomain::Creatures,
            any_number: false,
            followup: SacrificeFollowup::DrawThenPutHandCards { maximum: 2 },
        };
        let ability = spell_ability(&format!("{spell_id}:spell"), vec![], spec);
        let catalog = fixture_catalog_v6(vec![
            card_def(spell_id, "Yuna's Decision", vec![CardType::Sorcery], vec![], false, 4, vec![ability]),
            card_def(creature_id, "Elf", vec![CardType::Creature], vec!["Elf"], false, 1, vec![]),
            card_def(land_id, "Plains", vec![CardType::Land], vec!["Plains"], false, 0, vec![]),
        ])
        .unwrap();
        let a = SeatId(0);
        let mut state = base_state(
            &catalog,
            vec![
                FixtureCard { definition: spell_id.into(), owner: a, controller: a, zone: Zone::Stack, tapped: false, commander: false },
                FixtureCard { definition: creature_id.into(), owner: a, controller: a, zone: Zone::Battlefield, tapped: false, commander: false },
                FixtureCard { definition: creature_id.into(), owner: a, controller: a, zone: Zone::Hand, tapped: false, commander: false },
                FixtureCard { definition: creature_id.into(), owner: a, controller: a, zone: Zone::Hand, tapped: false, commander: false },
                FixtureCard { definition: land_id.into(), owner: a, controller: a, zone: Zone::Hand, tapped: false, commander: false },
            ],
        );
        let source = stack_source(&state, a);
        let bf_creature = state.card(state.objects_in(a, Zone::Battlefield)[0]).unwrap().reference();
        let hand: Vec<ObjectRef> = state.objects_in(a, Zone::Hand).iter().map(|&id| state.card(id).unwrap().reference()).collect();
        let entry = make_entry(spell_id, &format!("{spell_id}:spell"), a, Some(source), vec![]);
        let SacrificeStep::Pending(p1) = begin(&mut state, &catalog, &entry, InstructionPath::flat(0).unwrap()).unwrap() else { panic!() };
        let SacrificeStep::Pending(p2) = reply(p1, &mut state, &catalog, &entry, a, &[bf_creature]).unwrap() else { panic!() };
        assert!(reply(p2.clone(), &mut state, &catalog, &entry, a, &[hand[0], hand[1]]).is_err());
        let SacrificeStep::Complete(true) = reply(p2, &mut state, &catalog, &entry, a, &[hand[0], hand[2]]).unwrap() else { panic!() };
        assert_eq!(state.objects_in(a, Zone::Battlefield).len(), 2);
    }

    #[test]
    fn hunger_tide_rises_filters_creature_mana_value_by_sacrifice_count() {
        let spell_id = "81000000-0000-0000-0000-000000000081";
        let small_id = "81000000-0000-0000-0000-000000000082";
        let big_id = "81000000-0000-0000-0000-000000000083";
        let spec = CommittedSacrificeSpec {
            players: RecipientRef::Controller,
            domain: SacrificeDomain::Creatures,
            any_number: true,
            followup: SacrificeFollowup::SearchCreatureByManaValue,
        };
        let ability = triggered_ability(
            &format!("{spell_id}:ch4"),
            TriggerEvent::SagaChapter { chapter: 4 },
            vec![],
            spec,
        );
        let catalog = fixture_catalog_v6(vec![
            card_def(spell_id, "The Hunger Tide Rises", vec![CardType::Enchantment], vec!["Saga"], false, 3, vec![ability]),
            card_def(small_id, "Insect", vec![CardType::Creature], vec!["Insect"], false, 1, vec![]),
            card_def(big_id, "Wurm", vec![CardType::Creature], vec!["Wurm"], false, 5, vec![]),
        ])
        .unwrap();
        let a = SeatId(0);
        let mut state = base_state(
            &catalog,
            vec![
                FixtureCard { definition: spell_id.into(), owner: a, controller: a, zone: Zone::Battlefield, tapped: false, commander: false },
                FixtureCard { definition: small_id.into(), owner: a, controller: a, zone: Zone::Battlefield, tapped: false, commander: false },
                FixtureCard { definition: small_id.into(), owner: a, controller: a, zone: Zone::Library, tapped: false, commander: false },
                FixtureCard { definition: big_id.into(), owner: a, controller: a, zone: Zone::Library, tapped: false, commander: false },
            ],
        );
        let source = state.card(state.objects_in(a, Zone::Battlefield)[0]).unwrap().reference();
        let sac_ref = state.card(state.objects_in(a, Zone::Battlefield)[1]).unwrap().reference();
        let small_lib = state.card(state.objects_in(a, Zone::Library)[0]).unwrap().reference();
        let mut entry = make_entry(spell_id, &format!("{spell_id}:ch4"), a, Some(source), vec![]);
        entry.object.kind = StackKind::TriggeredAbility;
        let SacrificeStep::Pending(p1) = begin(&mut state, &catalog, &entry, InstructionPath::flat(0).unwrap()).unwrap() else { panic!() };
        let SacrificeStep::Pending(followup) = reply(p1, &mut state, &catalog, &entry, a, &[sac_ref]).unwrap() else { panic!() };
        let slot = followup.slot(&state, &catalog, &entry).unwrap();
        assert_eq!(slot.options.len(), 2);
        assert!(slot.options.iter().any(|opt| matches!(opt, ChoiceValue::Target { target: Target::Object { object } } if *object == small_lib)));
        let SacrificeStep::Complete(true) = reply(followup, &mut state, &catalog, &entry, a, &[small_lib]).unwrap() else { panic!() };
        assert_eq!(state.objects_in(a, Zone::Library).len(), 1);
    }

    #[test]
    fn lich_knights_conquest_returns_nontoken_creature_and_excludes_tokens() {
        let spell_id = "81000000-0000-0000-0000-000000000091";
        let spawner_id = "81000000-0000-0000-0000-000000000094";
        let spawner_ability = format!("{spawner_id}:spell");
        let tok_id = format!("token:{spawner_ability}:0");
        let card_id = "81000000-0000-0000-0000-000000000093";
        let spec = CommittedSacrificeSpec {
            players: RecipientRef::Controller,
            domain: SacrificeDomain::ArtifactEnchantmentToken,
            any_number: true,
            followup: SacrificeFollowup::ReturnCreaturesFromGraveyard { exact_count: true },
        };
        let ability = spell_ability(&format!("{spell_id}:spell"), vec![], spec);
        let spawner = AbilityDefinition {
            id: spawner_ability.clone(),
            kind: AbilityKind::Spell,
            targets: vec![],
            instructions: vec![Operation::CreateToken {
                token: tok_id.clone(),
                count: 1,
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
            }],
            costs: None,
            modes: vec![],
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: vec![],
        };
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                card_def(spell_id, "Lich-Knights' Conquest", vec![CardType::Sorcery], vec![], false, 5, vec![ability]),
                card_def(spawner_id, "Make Food", vec![CardType::Sorcery], vec![], false, 1, vec![spawner]),
                card_def(card_id, "Knight", vec![CardType::Creature], vec!["Knight"], false, 3, vec![]),
            ],
            vec![food_token_def(&tok_id, spawner_id, &spawner_ability)],
        )
        .unwrap();
        let a = SeatId(0);
        let mut state = base_state(
            &catalog,
            vec![
                FixtureCard { definition: spell_id.into(), owner: a, controller: a, zone: Zone::Stack, tapped: false, commander: false },
                FixtureCard { definition: card_id.into(), owner: a, controller: a, zone: Zone::Graveyard, tapped: false, commander: false },
            ],
        );
        let source = stack_source(&state, a);
        let food_bf = state.create_token(tok_id.clone().into(), a).unwrap();
        let food_gy = state.create_token(tok_id.into(), a).unwrap();
        state.move_object(food_gy, Zone::Graveyard, Some(a)).unwrap();
        let knight_gy = state.card(state.objects_in(a, Zone::Graveyard)[0]).unwrap().reference();
        let entry = make_entry(spell_id, &format!("{spell_id}:spell"), a, Some(source), vec![]);
        let SacrificeStep::Pending(p1) = begin(&mut state, &catalog, &entry, InstructionPath::flat(0).unwrap()).unwrap() else { panic!() };
        let SacrificeStep::Pending(followup) = reply(p1, &mut state, &catalog, &entry, a, &[food_bf]).unwrap() else { panic!() };
        let slot = followup.slot(&state, &catalog, &entry).unwrap();
        assert_eq!((slot.min, slot.max), (1, 1));
        assert!(matches!(slot.options[0], ChoiceValue::Target { target: Target::Object { object } } if object == knight_gy));
        let SacrificeStep::Complete(true) = reply(followup, &mut state, &catalog, &entry, a, &[knight_gy]).unwrap() else { panic!() };
        assert_eq!(state.objects_in(a, Zone::Battlefield).len(), 1);
    }
}
