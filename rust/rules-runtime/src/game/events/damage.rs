use super::{EventError, EventId, EventKind, emit, emit_caused, tail};
use crate::game::scheduler::apnap_order;
use crate::game::state::{CommanderDesignationId, ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet, VecDeque};

#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd, Serialize, Deserialize)]
#[serde(tag = "kind", content = "value", rename_all = "snake_case")]
pub enum DamageTarget {
    Player(SeatId),
    Object(ObjectRef),
}

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageKeywords {
    pub lifelink: bool,
    pub deathtouch: bool,
    pub infect: bool,
    pub wither: bool,
    pub commander: Option<CommanderDesignationId>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSource {
    pub object: Option<ObjectRef>,
    pub controller: SeatId,
    pub keywords: DamageKeywords,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageProposal {
    pub source: DamageSource,
    pub target: DamageTarget,
    pub amount: u32,
    pub combat: bool,
}

#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd, Serialize, Deserialize)]
#[serde(transparent)]
pub struct ModifierId(pub u64);

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", content = "value", rename_all = "snake_case")]
pub enum DamageScope {
    Any,
    ControlledBy(SeatId),
    Target(DamageTarget),
    Source(ObjectRef),
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum PreventionAmount {
    All,
    HalfRoundedUp,
    Shield { remaining: u32 },
    NextInstance { limit: Option<u32> },
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum PreventionAftermath {
    GainLife {
        seat: SeatId,
    },
    Reflect {
        source: DamageSource,
        target: DamageTarget,
    },
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum DamageModifierEffect {
    Multiply {
        factor: u32,
    },
    Prevent {
        amount: PreventionAmount,
        aftermath: Option<PreventionAftermath>,
    },
    Redirect {
        target: DamageTarget,
    },
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NewDamageModifier {
    pub scope: DamageScope,
    pub effect: DamageModifierEffect,
    pub label: String,
    pub expires_after_turn: Option<u64>,
}

impl NewDamageModifier {
    fn validate(&self) -> Result<(), EventError> {
        if self.label.trim().is_empty() {
            return Err(EventError::Invalid("damage modifier has no label"));
        }
        match self.effect {
            DamageModifierEffect::Multiply { factor: 0 } => {
                Err(EventError::Invalid("damage multiplier must be positive"))
            }
            DamageModifierEffect::Prevent {
                amount:
                    PreventionAmount::Shield { remaining: 0 }
                    | PreventionAmount::NextInstance { limit: Some(0) },
                ..
            } => Err(EventError::Invalid(
                "prevention must prevent a positive amount",
            )),
            DamageModifierEffect::Prevent {
                amount,
                aftermath: Some(PreventionAftermath::Reflect { .. }),
            } if !matches!(amount, PreventionAmount::NextInstance { .. }) => {
                Err(EventError::Unsupported("recurring damage reflection"))
            }
            DamageModifierEffect::Prevent {
                amount: PreventionAmount::Shield { .. },
                ..
            } if !matches!(self.scope, DamageScope::Target(_)) => Err(EventError::Unsupported(
                "finite prevention allocation across recipients",
            )),
            _ => Ok(()),
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageModifier {
    pub id: ModifierId,
    pub spec: NewDamageModifier,
}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct ModifierState {
    last_modifier: u64,
    last_committed: u64,
    active: Vec<DamageModifier>,
}

impl ModifierState {
    pub(super) fn validate(&self) -> Result<(), EventError> {
        let mut previous = ModifierId(0);
        for modifier in &self.active {
            modifier.spec.validate()?;
            if modifier.id <= previous || modifier.id.0 > self.last_modifier {
                return Err(EventError::Invalid("invalid damage modifier receipt"));
            }
            previous = modifier.id;
        }
        Ok(())
    }
}

pub fn register_damage_modifier(
    state: &mut State,
    spec: NewDamageModifier,
) -> Result<ModifierId, EventError> {
    spec.validate()?;
    let modifiers = &mut state.events.damage;
    let id = ModifierId(
        modifiers
            .last_modifier
            .checked_add(1)
            .ok_or(EventError::Invalid("damage modifier ID exhausted"))?,
    );
    modifiers.last_modifier = id.0;
    modifiers.active.push(DamageModifier { id, spec });
    Ok(id)
}

pub fn expire_damage_modifiers(state: &mut State, completed_turn: u64) {
    state.events.damage.active.retain(|modifier| {
        modifier
            .spec
            .expires_after_turn
            .is_none_or(|turn| turn > completed_turn)
    });
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementSelection {
    /// A batch-local proposal ID. The published journal gets its own event ID.
    pub event: EventId,
    pub modifier: ModifierId,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementOption {
    pub label: String,
    pub selection: ReplacementSelection,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementChoice {
    pub actor: SeatId,
    pub alternatives: Vec<ReplacementOption>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageContinuation {
    proposals: Vec<DamageProposal>,
    basis: DamageBasis,
    selections: Vec<ReplacementSelection>,
    choice: ReplacementChoice,
}

impl DamageContinuation {
    pub fn choice(&self) -> &ReplacementChoice {
        &self.choice
    }

    pub fn proposals(&self) -> &[DamageProposal] {
        &self.proposals
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DamageDraft {
    proposals: Vec<DamageProposal>,
    basis: DamageBasis,
    results: Vec<DamageRow>,
    modifiers: Vec<DamageModifier>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum DamageProgress {
    Complete(DamageDraft),
    Awaiting(DamageContinuation),
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct ObjectFacts {
    object: ObjectRef,
    controller: SeatId,
    marked_damage: u32,
    deathtouch_damage: bool,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct DamageBasis {
    apnap: Vec<SeatId>,
    life: Vec<(SeatId, i32)>,
    objects: Vec<ObjectFacts>,
    modifiers: ModifierState,
}

impl DamageBasis {
    fn capture(state: &State, proposals: &[DamageProposal]) -> Result<Self, EventError> {
        let apnap = apnap_order(state);
        let life = apnap
            .iter()
            .map(|seat| Ok((*seat, state.player(*seat)?.life)))
            .collect::<Result<Vec<_>, EventError>>()?;
        let modifiers = state.events.damage.clone();
        modifiers.validate()?;
        let mut references = BTreeSet::new();
        for target in proposals.iter().map(|proposal| proposal.target).chain(
            modifiers
                .active
                .iter()
                .filter_map(|modifier| match modifier.spec.effect {
                    DamageModifierEffect::Redirect { target }
                    | DamageModifierEffect::Prevent {
                        aftermath: Some(PreventionAftermath::Reflect { target, .. }),
                        ..
                    } => Some(target),
                    _ => None,
                }),
        ) {
            if let DamageTarget::Object(object) = target {
                references.insert(object);
            }
        }
        let objects = references
            .into_iter()
            .filter_map(|object| {
                state.object(object).ok().and_then(|card| {
                    (card.zone == Zone::Battlefield && !card.phased_out).then_some(ObjectFacts {
                        object,
                        controller: card.controller,
                        marked_damage: card.marked_damage,
                        deathtouch_damage: card.deathtouch_damage,
                    })
                })
            })
            .collect();
        let basis = Self {
            apnap,
            life,
            objects,
            modifiers,
        };
        for proposal in proposals {
            basis.validate_proposal(proposal)?;
        }
        Ok(basis)
    }

    fn chooser(&self, target: DamageTarget) -> Result<SeatId, EventError> {
        match target {
            DamageTarget::Player(seat) if self.apnap.contains(&seat) => Ok(seat),
            DamageTarget::Object(object) => self
                .objects
                .iter()
                .find(|facts| facts.object == object && self.apnap.contains(&facts.controller))
                .map(|facts| facts.controller)
                .ok_or(EventError::Invalid(
                    "damage target is not a current battlefield object",
                )),
            DamageTarget::Player(_) => Err(EventError::Invalid("damage recipient has departed")),
        }
    }

    fn validate_proposal(&self, proposal: &DamageProposal) -> Result<(), EventError> {
        if proposal.source.keywords.infect || proposal.source.keywords.wither {
            return Err(EventError::Unsupported(
                "infect and wither damage result counters",
            ));
        }
        if !self.apnap.contains(&proposal.source.controller) {
            return Err(EventError::Invalid("damage source controller has departed"));
        }
        self.chooser(proposal.target)?;
        Ok(())
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct Application {
    modifier: ModifierId,
    previous_target: DamageTarget,
    new_target: DamageTarget,
    previous_amount: u32,
    new_amount: u32,
    prevented: u32,
    aftermath: Option<PreventionAftermath>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
struct DamageRow {
    id: EventId,
    // A reflected proposal points to the exact prior prevention application.
    parent: Option<(EventId, ModifierId)>,
    proposal: DamageProposal,
    current: DamageTarget,
    amount: u32,
    applied: Vec<Application>,
}

impl DamageRow {
    fn new(id: EventId, parent: Option<(EventId, ModifierId)>, proposal: DamageProposal) -> Self {
        Self {
            id,
            parent,
            proposal,
            current: proposal.target,
            amount: proposal.amount,
            applied: Vec::new(),
        }
    }
}

fn applicable(
    basis: &DamageBasis,
    row: &DamageRow,
    modifier: &DamageModifier,
    actor: SeatId,
) -> bool {
    if row.amount == 0
        || row
            .applied
            .iter()
            .any(|application| application.modifier == modifier.id)
    {
        return false;
    }
    let in_scope = match modifier.spec.scope {
        DamageScope::Any => true,
        DamageScope::ControlledBy(controller) => actor == controller,
        DamageScope::Target(target) => row.current == target,
        DamageScope::Source(object) => row.proposal.source.object == Some(object),
    };
    in_scope
        && match modifier.spec.effect {
            DamageModifierEffect::Redirect { target } => {
                target != row.current && basis.chooser(target).is_ok()
            }
            _ => true,
        }
}

fn shared_next_instance(modifier: &DamageModifier) -> bool {
    matches!(
        modifier.spec.effect,
        DamageModifierEffect::Prevent {
            amount: PreventionAmount::NextInstance { .. },
            ..
        }
    )
}

fn choice(
    basis: &DamageBasis,
    rows: &[DamageRow],
    modifiers: &[DamageModifier],
) -> Result<Option<ReplacementChoice>, EventError> {
    let mut candidates = Vec::new();
    for row in rows {
        let actor = basis.chooser(row.current)?;
        let rank =
            basis
                .apnap
                .iter()
                .position(|seat| *seat == actor)
                .ok_or(EventError::Invalid(
                    "affected player is missing from APNAP order",
                ))?;
        let options = modifiers
            .iter()
            .filter(|modifier| applicable(basis, row, modifier, actor))
            .collect::<Vec<_>>();
        if !options.is_empty() {
            candidates.push((rank, row, options));
        }
    }
    let Some((rank, first, first_modifiers)) = candidates
        .iter()
        .min_by_key(|(rank, row, _)| (*rank, row.id))
    else {
        return Ok(None);
    };
    let colliding = |modifier: &DamageModifier| {
        candidates
            .iter()
            .filter(|(seat, _, options)| {
                seat == rank && options.iter().any(|option| option.id == modifier.id)
            })
            .count()
            > 1
    };
    for modifier in first_modifiers {
        if matches!(modifier.spec.effect, DamageModifierEffect::Prevent {
            amount: PreventionAmount::Shield { remaining }, ..
        } if colliding(modifier) && {
            let requested: u64 = candidates.iter().filter(|(candidate_rank, _, options)| {
                candidate_rank == rank && options.iter().any(|option| option.id == modifier.id)
            }).map(|(_, row, _)| u64::from(row.amount)).sum();
            requested > u64::from(remaining)
        }) {
            return Err(EventError::Unsupported(
                "split allocation of a finite prevention shield",
            ));
        }
    }
    let shared: BTreeSet<_> = first_modifiers
        .iter()
        .filter(|modifier| shared_next_instance(modifier) && colliding(modifier))
        .map(|modifier| modifier.id)
        .collect();
    let event_order = !shared.is_empty();
    let mut alternatives = Vec::new();
    for (other_rank, row, options) in &candidates {
        if row.id != first.id
            && (*other_rank != *rank || !options.iter().any(|option| shared.contains(&option.id)))
        {
            continue;
        }
        for modifier in options {
            let selection = ReplacementSelection {
                event: row.id,
                modifier: modifier.id,
            };
            let label = if event_order {
                format!("{} (damage event {})", modifier.spec.label, row.id.0)
            } else {
                modifier.spec.label.clone()
            };
            alternatives.push(ReplacementOption { label, selection });
        }
    }
    Ok(Some(ReplacementChoice {
        actor: basis.apnap[*rank],
        alternatives,
    }))
}

fn apply_selection(
    rows: &mut [DamageRow],
    modifiers: &mut Vec<DamageModifier>,
    selection: ReplacementSelection,
) -> Result<(), EventError> {
    let row = rows
        .iter_mut()
        .find(|row| row.id == selection.event)
        .ok_or(EventError::Invalid("selected damage event is missing"))?;
    let index = modifiers
        .iter()
        .position(|modifier| modifier.id == selection.modifier)
        .ok_or(EventError::Invalid("selected damage modifier is missing"))?;
    let effect = &mut modifiers[index].spec.effect;
    let mut application = Application {
        modifier: selection.modifier,
        previous_target: row.current,
        new_target: row.current,
        previous_amount: row.amount,
        new_amount: row.amount,
        prevented: 0,
        aftermath: None,
    };
    let spent = match effect {
        DamageModifierEffect::Multiply { factor } => {
            application.new_amount = row
                .amount
                .checked_mul(*factor)
                .ok_or(EventError::Invalid("replacement damage amount overflow"))?;
            false
        }
        DamageModifierEffect::Redirect { target } => {
            application.new_target = *target;
            false
        }
        DamageModifierEffect::Prevent { amount, aftermath } => {
            let prevented = match amount {
                PreventionAmount::All => row.amount,
                PreventionAmount::HalfRoundedUp => row.amount.div_ceil(2),
                PreventionAmount::Shield { remaining } => row.amount.min(*remaining),
                PreventionAmount::NextInstance { limit } => {
                    row.amount.min(limit.unwrap_or(row.amount))
                }
            };
            application.new_amount -= prevented;
            application.prevented = prevented;
            application.aftermath = *aftermath;
            match amount {
                PreventionAmount::Shield { remaining } => {
                    *remaining -= prevented;
                    *remaining == 0
                }
                PreventionAmount::NextInstance { .. } => true,
                _ => false,
            }
        }
    };
    row.current = application.new_target;
    row.amount = application.new_amount;
    row.applied.push(application);
    if spent {
        modifiers.remove(index);
    }
    Ok(())
}

fn reflected_proposals(rows: &[DamageRow]) -> Vec<((EventId, ModifierId), DamageProposal)> {
    let mut reflected = Vec::new();
    for row in rows {
        for application in &row.applied {
            if let Some(PreventionAftermath::Reflect { source, target }) = application.aftermath {
                reflected.push((
                    (row.id, application.modifier),
                    DamageProposal {
                        source,
                        target,
                        amount: application.prevented,
                        combat: false,
                    },
                ));
            }
        }
    }
    reflected
}

fn run(
    proposals: Vec<DamageProposal>,
    basis: DamageBasis,
    selections: &[ReplacementSelection],
) -> Result<DamageProgress, EventError> {
    let mut modifiers = basis.modifiers.active.clone();
    let mut results = proposals
        .iter()
        .copied()
        .zip(1..)
        .map(|(proposal, id)| DamageRow::new(EventId(id), None, proposal))
        .collect::<Vec<_>>();
    let mut chosen = selections.iter().copied();
    let mut start = 0;
    let mut reflections = VecDeque::new();
    loop {
        while let Some(choice) = choice(&basis, &results[start..], &modifiers)? {
            let selection = if choice.alternatives.len() == 1 {
                choice.alternatives[0].selection
            } else if let Some(selected) = chosen.next() {
                if !choice
                    .alternatives
                    .iter()
                    .any(|option| option.selection == selected)
                {
                    return Err(EventError::Invalid(
                        "replacement is absent from the current offer",
                    ));
                }
                selected
            } else {
                return Ok(DamageProgress::Awaiting(DamageContinuation {
                    proposals,
                    basis,
                    selections: selections.to_vec(),
                    choice,
                }));
            };
            apply_selection(&mut results[start..], &mut modifiers, selection)?;
        }
        reflections.extend(reflected_proposals(&results[start..]));
        let next = std::iter::from_fn(|| reflections.pop_front())
            .find(|(_, proposal)| basis.chooser(proposal.target).is_ok());
        let Some((parent, proposal)) = next else {
            break;
        };
        basis.validate_proposal(&proposal)?;
        start = results.len();
        let id = EventId(
            u64::try_from(start + 1).map_err(|_| EventError::Invalid("too many damage events"))?,
        );
        results.push(DamageRow::new(id, Some(parent), proposal));
    }
    if chosen.next().is_some() {
        return Err(EventError::Invalid(
            "damage has unused replacement selections",
        ));
    }
    Ok(DamageProgress::Complete(DamageDraft {
        proposals,
        basis,
        results,
        modifiers,
    }))
}

/// Build an immutable proposal draft without spending modifiers or mutating recipients.
pub fn prepare_damage(
    state: &State,
    proposals: Vec<DamageProposal>,
) -> Result<DamageProgress, EventError> {
    let basis = DamageBasis::capture(state, &proposals)?;
    run(proposals, basis, &[])
}

/// Re-derive the paused choice from typed state and its accepted choice prefix.
pub fn validate_damage_continuation(
    state: &State,
    suspended: &DamageContinuation,
) -> Result<(), EventError> {
    let basis = DamageBasis::capture(state, &suspended.proposals)?;
    if basis != suspended.basis {
        return Err(EventError::Invalid(
            "damage subjects or modifiers changed during the decision",
        ));
    }
    let expected = run(suspended.proposals.clone(), basis, &suspended.selections)?;
    if !matches!(expected, DamageProgress::Awaiting(continuation) if continuation == *suspended) {
        return Err(EventError::Invalid(
            "damage continuation does not reproduce its offer",
        ));
    }
    Ok(())
}

pub fn resume_damage(
    state: &State,
    mut suspended: DamageContinuation,
    selection: ReplacementSelection,
) -> Result<DamageProgress, EventError> {
    validate_damage_continuation(state, &suspended)?;
    if !suspended
        .choice
        .alternatives
        .iter()
        .any(|option| option.selection == selection)
    {
        return Err(EventError::Invalid("replacement selection was not offered"));
    }
    suspended.selections.push(selection);
    run(suspended.proposals, suspended.basis, &suspended.selections)
}

#[derive(Default)]
struct CommitPlan {
    life: BTreeMap<SeatId, i64>,
    marks: BTreeMap<ObjectRef, (u32, bool)>,
    commander: BTreeMap<(SeatId, CommanderDesignationId), u32>,
}

impl CommitPlan {
    fn build(state: &State, draft: &DamageDraft) -> Result<Self, EventError> {
        let mut plan = Self::default();
        for result in &draft.results {
            let amount = result.amount;
            let source = result.proposal.source;
            if amount > 0 {
                match result.current {
                    DamageTarget::Player(seat) => {
                        *plan.life.entry(seat).or_default() -= i64::from(amount);
                        if let Some(commander) =
                            source.keywords.commander.filter(|_| result.proposal.combat)
                        {
                            let total = plan.commander.entry((seat, commander)).or_default();
                            *total = total
                                .checked_add(amount)
                                .ok_or(EventError::Invalid("commander damage overflow"))?;
                        }
                    }
                    DamageTarget::Object(object) => {
                        let (marked, deathtouch) = plan.marks.entry(object).or_default();
                        *marked = marked
                            .checked_add(amount)
                            .ok_or(EventError::Invalid("marked damage overflow"))?;
                        *deathtouch |= source.keywords.deathtouch;
                    }
                }
                if source.keywords.lifelink {
                    *plan.life.entry(source.controller).or_default() += i64::from(amount);
                }
            }
            for application in &result.applied {
                if let Some(PreventionAftermath::GainLife { seat }) = application.aftermath {
                    if state.player(seat)?.in_game {
                        *plan.life.entry(seat).or_default() += i64::from(application.prevented);
                    }
                }
            }
        }
        for (&seat, &delta) in &plan.life {
            i32::try_from(delta).map_err(|_| EventError::Invalid("damage life change overflow"))?;
            i32::try_from(i64::from(state.player(seat)?.life) + delta)
                .map_err(|_| EventError::Invalid("damage life result overflow"))?;
        }
        for (&object, &(amount, _)) in &plan.marks {
            state
                .object(object)?
                .marked_damage
                .checked_add(amount)
                .ok_or(EventError::Invalid("marked damage overflow"))?;
        }
        for (&(seat, commander), &amount) in &plan.commander {
            state
                .player(seat)?
                .commander_damage
                .get(&commander)
                .copied()
                .unwrap_or_default()
                .checked_add(amount)
                .ok_or(EventError::Invalid("commander damage overflow"))?;
        }
        Ok(plan)
    }

    fn apply(self, state: &mut State) -> Result<(), EventError> {
        for (seat, delta) in self.life {
            if delta != 0 {
                state.add_life(
                    seat,
                    i32::try_from(delta)
                        .map_err(|_| EventError::Invalid("damage life change overflow"))?,
                )?;
            }
        }
        for (object, (amount, deathtouch)) in self.marks {
            state.mark_damage(object, amount, deathtouch)?;
        }
        for ((seat, commander), amount) in self.commander {
            state.commander_damage(seat, commander, amount)?;
        }
        Ok(())
    }
}

/// Commit validated damage, one-use modifiers and causal events together.
pub fn commit_damage(state: &mut State, draft: DamageDraft) -> Result<(), EventError> {
    if DamageBasis::capture(state, &draft.proposals)? != draft.basis {
        return Err(EventError::Invalid("damage draft is stale"));
    }
    let plan = CommitPlan::build(state, &draft)?;
    let row_count = draft
        .results
        .iter()
        .try_fold(0_u64, |count, row| {
            let applied = u64::try_from(row.applied.len()).ok()?;
            count.checked_add(applied)?.checked_add(1)
        })
        .ok_or(EventError::Invalid("damage journal exceeds event ID space"))?;
    tail(state)
        .0
        .checked_add(row_count)
        .ok_or(EventError::Invalid("event ID exhausted"))?;
    let committed = state
        .events
        .damage
        .last_committed
        .checked_add(1)
        .ok_or(EventError::Invalid("damage transaction IDs exhausted"))?;
    plan.apply(state)?;
    state.events.damage.active = draft.modifiers;
    state.events.damage.last_committed = committed;
    let mut causes = BTreeMap::new();
    for row in draft.results {
        let kind = EventKind::Damage {
            source: row.proposal.source,
            target: row.current,
            attempted: row.proposal.amount,
            dealt: row.amount,
            combat: row.proposal.combat,
        };
        let root = if let Some(parent) = row.parent {
            let cause = causes.get(&parent).copied().ok_or(EventError::Invalid(
                "reflected damage lost its prevention receipt",
            ))?;
            emit_caused(state, cause, kind)?
        } else {
            emit(state, kind)?
        };
        for application in row.applied {
            if application.prevented > 0 {
                let receipt = emit_caused(
                    state,
                    root,
                    EventKind::DamagePrevented {
                        modifier: application.modifier,
                        target: application.previous_target,
                        amount: application.prevented,
                    },
                )?;
                causes.insert((row.id, application.modifier), receipt);
            } else {
                emit_caused(
                    state,
                    root,
                    EventKind::DamageReplaced {
                        modifier: application.modifier,
                        target: application.new_target,
                        previous_amount: application.previous_amount,
                        resulting_amount: application.new_amount,
                    },
                )?;
            }
        }
    }
    Ok(())
}
