use super::{CounterAmountUpdate, EventError, EventId, EventKind, emit, emit_caused, tail};
use super::{life, modifiers, occurrences, replacement_order};
use crate::game::artifacts::protection::ProtectionQuality;
use crate::game::artifacts::{
    CardId, CardType, Catalog, CounterKind, DamagePreventionScope, Keyword, ManaColor,
    PreventionScopeContext, ResolvedScopeRefs, ScopeTargetKind,
};
use crate::game::combat::protection::{ProtectionSource, protected_from};
use crate::game::layers::{CharacteristicFacts, current_characteristics};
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

/// The assigned recipient and the final committed result can differ through
/// several ordered redirects. The journal remains the sole replacement record.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DamageOutcome {
    pub assigned: DamageTarget,
    pub recipient: DamageTarget,
    pub attempted: u32,
    pub dealt: u32,
    pub prevented: u64,
    pub replacements: Vec<EventId>,
}

pub fn damage_outcome(state: &State, event: EventId) -> Option<DamageOutcome> {
    let row = super::event_at(state, event)?;
    let EventKind::Damage { target, attempted, dealt, assigned_target: Some(assigned), .. } = row.kind else {
        return None;
    };
    let mut recipient = assigned;
    let mut amount = attempted;
    let mut prevented = 0_u64;
    let mut replacements = Vec::new();
    if attempted == 0 || !damage_recipient_exists(state, assigned) {
        return None;
    }
    for child in super::events_after(state, event)
        .iter()
        .take_while(|row| !matches!(row.kind, EventKind::Damage { .. }))
        .filter(|child| child.cause == Some(event))
    {
        match child.kind {
            EventKind::DamageReplaced { target, previous_amount, resulting_amount, .. } => {
                if previous_amount != amount || !damage_recipient_exists(state, target) {
                    return None;
                }
                recipient = target;
                amount = resulting_amount;
                replacements.push(child.id);
            }
            EventKind::DamagePrevented { target, amount: removed, .. } => {
                if target != recipient || removed == 0 {
                    return None;
                }
                amount = amount.checked_sub(removed)?;
                prevented = prevented.checked_add(u64::from(removed))?;
                replacements.push(child.id);
            }
            _ => {}
        }
    }
    (recipient == target && amount == dealt).then_some(DamageOutcome {
        assigned, recipient, attempted, dealt, prevented, replacements,
    })
}

fn damage_recipient_exists(state: &State, recipient: DamageTarget) -> bool {
    match recipient {
        DamageTarget::Player(seat) => state.player(seat).is_ok(),
        DamageTarget::Object(object) => state.recognized_incarnation(object),
    }
}

pub(super) fn validate_damage_outcomes(state: &State) -> Result<(), EventError> {
    let mut accounted = BTreeSet::new();
    for row in super::journal(state) {
        if matches!(row.kind, EventKind::Damage { .. }) {
            let outcome = damage_outcome(state, row.id)
                .ok_or(EventError::Invalid("damage outcome differs from its actual ordered replacements"))?;
            accounted.extend(outcome.replacements);
        } else if matches!(row.kind, EventKind::DamageReplaced { .. } | EventKind::DamagePrevented { .. })
            && !accounted.remove(&row.id)
        {
            return Err(EventError::Invalid("damage replacement lacks its exact root outcome"));
        }
    }
    Ok(())
}

/// Effective actual attacker facts frozen before the simultaneous result applies.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CombatDamageSourceFacts {
    pub creature: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub trample: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub goaded: bool,
    pub subtypes: Vec<String>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub all_creature_types: bool,
}

/// Full V6 protection facts captured for a damage source so extended
/// protection qualities can be evaluated alongside the V4/V5
/// `protection_creature` fallback.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageProtectionFacts {
    pub card_types: Vec<CardType>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mana_value: Option<u32>,
    #[serde(default, skip_serializing_if = "SourceColors::is_empty")]
    pub colors: SourceColors,
}

impl DamageProtectionFacts {
    pub fn from_facts(facts: &CharacteristicFacts) -> Self {
        Self {
            card_types: facts.types.clone(),
            mana_value: facts.mana_value,
            colors: SourceColors::from_colors(&facts.colors),
        }
    }

    pub fn to_protection_source(&self) -> ProtectionSource {
        ProtectionSource::from_object(&self.card_types, self.colors, self.mana_value)
    }
}

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageKeywords {
    pub lifelink: bool,
    pub deathtouch: bool,
    pub infect: bool,
    pub wither: bool,
    #[serde(default, skip_serializing_if = "is_zero")]
    pub toxic: u32,
    pub commander: Option<CommanderDesignationId>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub prevention_prohibited: bool,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSource {
    pub object: Option<ObjectRef>,
    pub controller: SeatId,
    pub keywords: DamageKeywords,
    #[serde(default, skip_serializing_if = "SourceColors::is_empty")]
    pub colors: SourceColors,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub protection_creature: Option<bool>,
}

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(transparent)]
pub struct SourceColors(u8);

impl SourceColors {
    pub fn from_colors(colors: &[ManaColor]) -> Self {
        let mut bits = 0;
        for color in colors
            .iter()
            .filter(|&&color| color != ManaColor::Colorless)
        {
            bits |= 1 << color.index();
        }
        Self(bits)
    }

    pub fn contains(self, color: ManaColor) -> bool {
        color != ManaColor::Colorless && self.0 & (1 << color.index()) != 0
    }

    pub(super) fn unpack(self) -> ([ManaColor; 5], usize) {
        let mut colors = [ManaColor::Colorless; 5];
        let mut len = 0;
        for color in ManaColor::ALL[..5].iter().copied() {
            if self.contains(color) {
                colors[len] = color;
                len += 1;
            }
        }
        (colors, len)
    }

    fn is_empty(&self) -> bool {
        self.0 == 0
    }
}

impl DamageSource {
    pub fn from_facts(
        facts: &CharacteristicFacts,
        commander: Option<CommanderDesignationId>,
    ) -> Self {
        Self {
            object: Some(facts.reference),
            controller: facts.controller,
            colors: SourceColors::from_colors(&facts.colors),
            protection_creature: None,
            keywords: DamageKeywords {
                lifelink: facts.keywords.contains(&Keyword::Lifelink),
                deathtouch: facts.keywords.contains(&Keyword::Deathtouch),
                infect: facts.keywords.contains(&Keyword::Infect),
                wither: facts.keywords.contains(&Keyword::Wither),
                toxic: facts.toxic_value,
                commander,
                ..DamageKeywords::default()
            },
        }
    }

    pub fn from_facts_for_catalog(
        facts: &CharacteristicFacts,
        commander: Option<CommanderDesignationId>,
        catalog: &Catalog,
    ) -> Self {
        let mut source = Self::from_facts(facts, commander);
        if catalog.schema_version() >= 4 {
            source.protection_creature = Some(facts.has_type(CardType::Creature));
        }
        source
    }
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
    ControllerAndCreatures(SeatId),
    Target(DamageTarget),
    Source(ObjectRef),
    Protection(ObjectRef),
    ProtectionFromOpponents(SeatId),
    ControllerSourcesToOpponents {
        controller: SeatId,
        color: ManaColor,
    },
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum PreventionAmount {
    All,
    HalfRoundedUp,
    Fixed { amount: u32 },
    AllBut { remaining: u32 },
    AllIfAtMost { max_amount: u32 },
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
    MillRecipient {
        factor: u32,
    },
    MillOpponents {
        controller: SeatId,
        factor: u32,
    },
    PutCountersOnRecipient {
        counter: CounterKind,
        per_damage: u32,
    },
    CreateTokens {
        controller: SeatId,
        per_damage: u32,
    },
    ReflectToSourceController {
        source: DamageSource,
    },
    ReflectToSourceCreatureOrController {
        source: DamageSource,
        per_damage: u32,
    },
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum DamageModifierEffect {
    Add {
        amount: u32,
    },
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
    RedirectRemaining {
        target: DamageTarget,
        remaining: u32,
    },
    ReplaceWithCountersAndMill {
        source_object: ObjectRef,
        counter: CounterKind,
        counter_per_damage: u32,
        mill_factor: u32,
    },
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DynamicShieldFilter {
    pub controller: SeatId,
    pub scope: DamagePreventionScope,
    #[serde(default)]
    pub resolved_refs: ResolvedScopeRefs,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct NewDamageModifier {
    pub scope: DamageScope,
    pub effect: DamageModifierEffect,
    pub label: String,
    pub expires_after_turn: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub combat: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub application_group: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source: Option<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub scope_filter: Option<DynamicShieldFilter>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub aftermath_token: Option<CardId>,
}

impl NewDamageModifier {
    fn validate(&self) -> Result<(), EventError> {
        if let Some(filter) = &self.scope_filter {
            filter
                .scope
                .validate()
                .map_err(|_| EventError::Invalid("damage modifier scope filter is invalid"))?;
        }
        if matches!(self.scope, DamageScope::Protection(_) | DamageScope::ProtectionFromOpponents(_)) {
            return Err(EventError::Invalid(
                "protection derives from current damage recipients",
            ));
        }
        if self.label.trim().is_empty() {
            return Err(EventError::Invalid("damage modifier has no label"));
        }
        if self
            .application_group
            .as_deref()
            .is_some_and(|group| group.trim().is_empty())
        {
            return Err(EventError::Invalid(
                "damage modifier application group is empty",
            ));
        }
        match self.effect {
            DamageModifierEffect::Add { amount: 0 } => {
                Err(EventError::Invalid("damage addition must be positive"))
            }
            DamageModifierEffect::Multiply { factor: 0 } => {
                Err(EventError::Invalid("damage multiplier must be positive"))
            }
            DamageModifierEffect::RedirectRemaining { remaining: 0, .. } => {
                Err(EventError::Invalid("redirection remaining amount must be positive"))
            }
            DamageModifierEffect::Prevent {
                amount:
                    PreventionAmount::Fixed { amount: 0 }
                    | PreventionAmount::AllBut { remaining: 0 }
                    | PreventionAmount::AllIfAtMost { max_amount: 0 }
                    | PreventionAmount::Shield { remaining: 0 }
                    | PreventionAmount::NextInstance { limit: Some(0) },
                ..
            } => Err(EventError::Invalid(
                "prevention must prevent a positive amount",
            )),
            DamageModifierEffect::Prevent {
                aftermath:
                    Some(
                        PreventionAftermath::MillRecipient { factor: 0 }
                        | PreventionAftermath::MillOpponents { factor: 0, .. }
                        | PreventionAftermath::PutCountersOnRecipient { per_damage: 0, .. }
                        | PreventionAftermath::CreateTokens { per_damage: 0, .. }
                        | PreventionAftermath::ReflectToSourceCreatureOrController {
                            per_damage: 0,
                            ..
                        },
                    ),
                ..
            } => Err(EventError::Invalid(
                "prevention aftermath factor must be positive",
            )),
            DamageModifierEffect::Prevent {
                aftermath: Some(PreventionAftermath::CreateTokens { .. }),
                ..
            } if self.aftermath_token.as_deref().is_none_or(|id| id.trim().is_empty()) => {
                Err(EventError::Invalid(
                    "prevention token aftermath requires a non-empty aftermath_token",
                ))
            }
            _ if self.aftermath_token.is_some()
                && !matches!(
                    self.effect,
                    DamageModifierEffect::Prevent {
                        aftermath: Some(PreventionAftermath::CreateTokens { .. }),
                        ..
                    }
                ) =>
            {
                Err(EventError::Invalid(
                    "aftermath_token is only valid with create_tokens prevention aftermath",
                ))
            }
            DamageModifierEffect::ReplaceWithCountersAndMill {
                counter_per_damage: 0,
                ..
            }
            | DamageModifierEffect::ReplaceWithCountersAndMill { mill_factor: 0, .. } => Err(
                EventError::Invalid("replacement counters-and-mill factors must be positive"),
            ),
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
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) prevention_prohibited_turn: Option<u64>,
    active: Vec<DamageModifier>,
}

impl ModifierState {
    pub(super) fn validate(&self) -> Result<(), EventError> {
        if self.last_modifier >= modifiers::CATALOG_MODIFIER_ID {
            return Err(EventError::Invalid(
                "dynamic modifier ID overlaps static replacements",
            ));
        }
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
            .filter(|&next| next < modifiers::CATALOG_MODIFIER_ID)
            .ok_or(EventError::Invalid("damage modifier ID exhausted"))?,
    );
    modifiers.last_modifier = id.0;
    modifiers.active.push(DamageModifier { id, spec });
    Ok(id)
}

/// CR 615.12. This changes every damage event until cleanup without consuming
/// shields or modifying the source's permanently recorded damage keywords.
pub(crate) fn prohibit_prevention_this_turn(state: &mut State) {
    state.events.damage.prevention_prohibited_turn = Some(state.turn_sequence());
}

pub fn expire_damage_modifiers(state: &mut State, completed_turn: u64) {
    if completed_turn >= crate::game::scheduler::turn(state).number {
        state.events.damage.prevention_prohibited_turn = None;
    }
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

impl DamageDraft {
    /// Sum only original rows of this instruction from its authenticated source.
    /// Separate damage created by a replacement is not "damage dealt this way".
    pub(crate) fn original_dealt_by(&self, source: Option<ObjectRef>) -> Result<u32, EventError> {
        self.results.iter().filter(|row| row.parent.is_none() && row.proposal.source.object == source)
            .try_fold(0u32, |total, row| total.checked_add(row.amount)
                .ok_or(EventError::Invalid("original dealt damage exceeds u32")))
    }
    pub(crate) fn original_positive_damage(
        &self, source: Option<ObjectRef>,
    ) -> impl Iterator<Item = (DamageTarget, u32, bool)> + '_ {
        self.results.iter()
            .filter(move |row| row.parent.is_none() && row.amount > 0 && row.proposal.source.object == source)
            .map(|row| (row.current, row.amount, row.proposal.source.keywords.deathtouch))
    }

    pub(crate) fn originally_proposed_objects(&self) -> Vec<ObjectRef> {
        self.proposals.iter().filter_map(|proposal| match proposal.target {
            DamageTarget::Object(object) => Some(object),
            DamageTarget::Player(_) => None,
        }).collect::<BTreeSet<_>>().into_iter().collect()
    }

    pub(crate) fn original_damaged_creatures(&self) -> Vec<ObjectRef> {
        self.results.iter().filter_map(|row| {
            let DamageTarget::Object(object) = row.current else { return None };
            (row.parent.is_none() && row.amount > 0
                && self.basis.objects.iter().any(|facts| facts.object == object && facts.is_creature))
                .then_some(object)
        }).collect::<BTreeSet<_>>().into_iter().collect()
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum DamageProgress {
    Complete(DamageDraft),
    Awaiting(DamageContinuation),
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct ObjectFacts {
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    snow: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    attacking: bool,
    object: ObjectRef,
    controller: SeatId,
    marked_damage: u32,
    deathtouch_damage: bool,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    protection: Vec<ProtectionQuality>,
    #[serde(default, skip_serializing_if = "is_zero")]
    shield_counters: u32,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    is_creature: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    is_planeswalker: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    is_battle: bool,
    #[serde(default, skip_serializing_if = "is_zero")]
    loyalty_counters: u32,
    #[serde(default, skip_serializing_if = "is_zero")]
    defense_counters: u32,
    #[serde(default, skip_serializing_if = "is_zero")]
    minus_one_counters: u32,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    card_types: Vec<CardType>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    subtypes: Vec<String>,
}

fn is_zero(count: &u32) -> bool {
    *count == 0
}

const fn card_type_token(card_type: CardType) -> &'static str {
    match card_type {
        CardType::Land => "land",
        CardType::Creature => "creature",
        CardType::Artifact => "artifact",
        CardType::Enchantment => "enchantment",
        CardType::Instant => "instant",
        CardType::Sorcery => "sorcery",
        CardType::Planeswalker => "planeswalker",
        CardType::Battle => "battle",
        CardType::Kindred => "kindred",
        CardType::Dungeon => "dungeon",
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct ScopeObjectFacts {
    reference: ObjectRef,
    controller: SeatId,
    types: Vec<CardType>,
    subtypes: Vec<String>,
    colors: Vec<ManaColor>,
    power: Option<i32>,
}

/// CR 615/616 static prevention-and-counter-removal tracking for one damage batch.
/// Each applied prevention effect removes at most 1 counter of `counter_name`
/// from `subject` across a simultaneous damage cohort.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterRemovalSpec {
    pub subject: ObjectRef,
    pub counter_name: String,
    #[serde(default)]
    pub require_counter: bool,
    pub remaining: u32,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct DamageBasis {
    apnap: Vec<SeatId>,
    life: Vec<(SeatId, i32)>,
    objects: Vec<ObjectFacts>,
    modifiers: ModifierState,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    catalog_modifiers: Vec<modifiers::CatalogModifier>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    combat_sources: Vec<(ObjectRef, CombatDamageSourceFacts)>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    source_creatures: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    protection_sources: Vec<(ObjectRef, DamageProtectionFacts)>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    protected_players: Vec<SeatId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    prevention_prohibitions:
        Vec<(SeatId, crate::game::artifacts::damage_rules::PreventionProhibition)>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    scoped_prevention_prohibitions: Vec<modifiers::ScopedPreventionRule>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    scope_objects: Vec<ScopeObjectFacts>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    counter_removal_specs: Vec<(ModifierId, CounterRemovalSpec)>,
}

impl DamageBasis {
    fn capture(
        state: &State,
        catalog: &Catalog,
        proposals: &[DamageProposal],
    ) -> Result<Self, EventError> {
        let apnap = apnap_order(state);
        let life = apnap
            .iter()
            .map(|seat| Ok((*seat, state.player(*seat)?.life)))
            .collect::<Result<Vec<_>, EventError>>()?;
        if state.events.damage.prevention_prohibited_turn.is_some_and(|turn| turn != state.turn_sequence()) {
            return Err(EventError::Invalid("stale turn damage prevention prohibition"));
        }
        let modifiers = state.events.damage.clone();
        modifiers.validate()?;
        // Keep the caller's original sequence on the continuation. Only
        // actually assigned damage has a source/recipient replacement basis.
        let nonzero;
        let proposals = if proposals.iter().any(|proposal| proposal.amount == 0) {
            nonzero = proposals
                .iter()
                .copied()
                .filter(|proposal| proposal.amount > 0)
                .collect::<Vec<_>>();
            nonzero.as_slice()
        } else {
            proposals
        };
        if proposals.is_empty() {
            return Ok(Self {
                apnap,
                life,
                objects: Vec::new(),
                modifiers,
                catalog_modifiers: Vec::new(),
                combat_sources: Vec::new(),
                source_creatures: Vec::new(),
                protected_players: Vec::new(),
                protection_sources: Vec::new(),
                prevention_prohibitions: Vec::new(),
                scoped_prevention_prohibitions: Vec::new(),
                scope_objects: Vec::new(),
                counter_removal_specs: Vec::new(),
            });
        }
        let has_reflect_to_source = modifiers.active.iter().any(|modifier| {
            matches!(
                modifier.spec.effect,
                DamageModifierEffect::Prevent {
                    aftermath: Some(PreventionAftermath::ReflectToSourceCreatureOrController { .. }),
                    ..
                }
            )
        });
        let mut references = BTreeSet::new();
        for target in proposals.iter().map(|proposal| proposal.target).chain(
            modifiers
                .active
                .iter()
                .filter_map(|modifier| match modifier.spec.effect {
                    DamageModifierEffect::Redirect { target }
                    | DamageModifierEffect::RedirectRemaining { target, .. }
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
        if has_reflect_to_source {
            for proposal in proposals {
                if let Some(object) = proposal.source.object {
                    references.insert(object);
                }
            }
        }
        let mut objects = Vec::new();
        for object in &references {
            if let Some(facts) = Self::capture_object_facts(state, catalog, *object)? {
                objects.push(facts);
            }
        }
        let (catalog_modifiers, counter_removal_specs) =
            modifiers::gather_with_counter_removals(state, catalog, proposals, &modifiers.active)?;
        let mut redirect_targets = BTreeSet::new();
        for provider in &catalog_modifiers {
            if let DamageModifierEffect::Redirect {
                target: DamageTarget::Object(object),
            }
            | DamageModifierEffect::RedirectRemaining {
                target: DamageTarget::Object(object),
                ..
            } = provider.modifier.spec.effect
                && references.insert(object)
            {
                redirect_targets.insert(object);
            }
        }
        for object in redirect_targets {
            if let Some(facts) = Self::capture_object_facts(state, catalog, object)? {
                objects.push(facts);
            }
        }
        // Freeze current attacker incarnations for both initial and redirected
        // recipients. Re-capture on resume detects removal from combat.
        if catalog_modifiers.iter().any(|modifier| {
            modifier.linked.is_some_and(|scope| scope.requires_attacking_recipient())
        }) {
            let attackers: BTreeSet<_> = crate::game::combat::current_attackers(state).collect();
            for facts in &mut objects {
                facts.attacking = attackers.contains(&facts.object);
            }
        }
        // Preserve existing continuation payloads when snow is irrelevant.
        if !catalog_modifiers.iter().any(|modifier| {
            modifier.linked == Some(crate::game::artifacts::damage_rules::LinkedPrevention::BySelfToSnowCreature)
        }) {
            for facts in &mut objects {
                facts.snow = false;
            }
        }
        let prevention_prohibitions = modifiers::gather_prevention_prohibitions(state, catalog)?;
        let scoped_prevention_prohibitions = modifiers::gather_scoped_prevention_prohibitions(
            state,
            catalog,
            proposals,
            &modifiers.active,
        )?;
        let combat_sources = if super::has_event_time(state) {
            let sources: BTreeSet<_> = proposals.iter().filter(|row| row.combat)
                .filter_map(|row| row.source.object).collect();
            let read = crate::game::layers::CharacteristicRead::new(state, catalog);
            // Keep legacy event bytes unchanged for catalogs without this observer.
            let observe_goad = !sources.is_empty() && catalog.schema_version() >= 6
                && catalog.cards().any(|card| card.abilities.iter().any(|ability| {
                    matches!(&ability.kind, crate::game::artifacts::AbilityKind::Triggered { event }
                        if event.subscriptions().iter().any(|sub|
                            matches!(sub.timing, super::Timing::GoadedCombatDamageToOpponent)))
                }));
            let observe_trample = !sources.is_empty() && catalog.schema_version() >= 6
                && catalog.cards().any(|card| card.all_face_abilities().any(|ability|
                    matches!(&ability.kind, crate::game::artifacts::AbilityKind::Triggered { event }
                        if super::combat_observers::is_trample_damage_cohort(event))));
            sources.into_iter().map(|object| {
                let facts = read.current(object).map_err(EventError::Dependency)
                    ?.ok_or(EventError::Invalid("combat damage has no current exact source"))?;
                let creature = facts.has_type(CardType::Creature);
                let all_creature_types = facts.all_creature_types;
                let goaded = observe_goad && creature
                    && state.is_goaded_including_attached(catalog, object).map_err(EventError::Dependency)?;
                Ok((object, CombatDamageSourceFacts {
                    creature, goaded, subtypes: facts.subtypes, all_creature_types,
                    trample: observe_trample && creature && facts.keywords.contains(&Keyword::Trample),
                }))
            }).collect::<Result<Vec<_>, EventError>>()?
        } else {
            Vec::new()
        };
        let source_creatures = if has_reflect_to_source
            || !prevention_prohibitions.is_empty()
            || scoped_prevention_prohibitions.iter().any(|rule| {
                rule.scope == crate::game::artifacts::PreventionProhibitionScope::ControllerCreatures
            })
        {
            let candidates: BTreeSet<_> = proposals
                .iter()
                .filter(|proposal| proposal.source.protection_creature.is_none())
                .filter_map(|proposal| proposal.source.object)
                .collect();
            let mut creatures = Vec::new();
            for object in candidates {
                let Ok(card) = state.object(object) else {
                    continue;
                };
                if card.zone != Zone::Battlefield || card.phased_out {
                    continue;
                }
                let is_creature = if catalog.schema_version() >= 4 {
                    current_characteristics(state, catalog, object)
                        .map_err(EventError::Dependency)?
                        .is_some_and(|facts| facts.has_type(CardType::Creature))
                } else {
                    catalog
                        .card(&card.definition)
                        .is_some_and(|def| def.has_type(CardType::Creature))
                };
                if is_creature {
                    creatures.push(object);
                }
            }
            creatures
        } else {
            Vec::new()
        };
        let protection_sources = if catalog.schema_version() >= 6
            && objects.iter().any(|facts| !facts.protection.is_empty())
        {
            let candidates: BTreeSet<_> = proposals
                .iter()
                .filter_map(|proposal| proposal.source.object)
                .collect();
            let mut captured = Vec::new();
            for object in candidates {
                let Ok(card) = state.object(object) else {
                    continue;
                };
                if card.zone != Zone::Battlefield || card.phased_out {
                    continue;
                }
                if let Some(facts) =
                    current_characteristics(state, catalog, object)
                        .map_err(EventError::Dependency)?
                {
                    captured.push((object, DamageProtectionFacts::from_facts(&facts)));
                }
            }
            captured
        } else {
            Vec::new()
        };
        let scope_objects = if modifiers
            .active
            .iter()
            .any(|modifier| modifier.spec.scope_filter.is_some())
        {
            let mut scope_refs = BTreeSet::new();
            for proposal in proposals {
                if let Some(source) = proposal.source.object {
                    scope_refs.insert(source);
                }
                if let DamageTarget::Object(target) = proposal.target {
                    scope_refs.insert(target);
                }
            }
            for modifier in &modifiers.active {
                match modifier.spec.effect {
                    DamageModifierEffect::Redirect { target }
                    | DamageModifierEffect::RedirectRemaining { target, .. } => {
                        if let DamageTarget::Object(object) = target {
                            scope_refs.insert(object);
                        }
                    }
                    DamageModifierEffect::Prevent {
                        aftermath: Some(PreventionAftermath::Reflect { source, target }),
                        ..
                    } => {
                        if let Some(object) = source.object {
                            scope_refs.insert(object);
                        }
                        if let DamageTarget::Object(object) = target {
                            scope_refs.insert(object);
                        }
                    }
                    DamageModifierEffect::Prevent {
                        aftermath:
                            Some(PreventionAftermath::ReflectToSourceCreatureOrController {
                                source,
                                ..
                            }),
                        ..
                    } => {
                        if let Some(object) = source.object {
                            scope_refs.insert(object);
                        }
                    }
                    _ => {}
                }
            }
            let read = crate::game::layers::CharacteristicRead::new(state, catalog);
            let mut captured = Vec::new();
            for object in scope_refs {
                if let Some(facts) = read.current(object).map_err(EventError::Dependency)? {
                    captured.push(ScopeObjectFacts {
                        reference: facts.reference,
                        controller: facts.controller,
                        types: facts.types,
                        subtypes: facts
                            .subtypes
                            .into_iter()
                            .map(|subtype| subtype.to_ascii_lowercase())
                            .collect(),
                        colors: facts.colors,
                        power: facts.power,
                    });
                }
            }
            captured
        } else {
            Vec::new()
        };
        let mut protected_players = Vec::new();
        if catalog.schema_version() == 6 {
            let read = crate::game::layers::CharacteristicRead::new(state, catalog);
            for &player in &apnap {
                if crate::game::layers::player_has_protection_from_opponents(&read, player)
                    .map_err(EventError::Dependency)?
                {
                    protected_players.push(player);
                }
            }
        }
        let basis = Self {
            apnap,
            life,
            objects,
            modifiers,
            catalog_modifiers,
            combat_sources,
            source_creatures,
            protection_sources,
            protected_players,
            prevention_prohibitions,
            scoped_prevention_prohibitions,
            scope_objects,
            counter_removal_specs,
        };
        for proposal in proposals {
            basis.validate_proposal(proposal)?;
        }
        Ok(basis)
    }

    fn capture_object_facts(
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<ObjectFacts>, EventError> {
        let Ok(card) = state.object(object) else {
            return Ok(None);
        };
        if card.zone != Zone::Battlefield || card.phased_out {
            return Ok(None);
        }
        let live_facts = if catalog.schema_version() >= 4 {
            current_characteristics(state, catalog, object)
                .map_err(EventError::Dependency)?
        } else {
            None
        };
        let card_types = if let Some(facts) = &live_facts {
            facts.types.clone()
        } else {
            catalog
                .card(&card.definition)
                .map_or_else(Vec::new, |def| def.card_types.clone())
        };
        let (is_creature, is_planeswalker, is_battle) = (
            card_types.contains(&CardType::Creature),
            card_types.contains(&CardType::Planeswalker),
            card_types.contains(&CardType::Battle),
        );
        let subtypes = if let Some(facts) = &live_facts {
            facts
                .subtypes
                .iter()
                .map(|subtype| subtype.to_ascii_lowercase())
                .collect()
        } else {
            catalog
                .card(&card.definition)
                .map_or_else(Vec::new, |def| {
                    def.subtypes
                        .iter()
                        .map(|subtype| subtype.to_ascii_lowercase())
                        .collect()
                })
        };
        let snow = live_facts.as_ref().is_some_and(|facts| facts.snow);
        let protection = live_facts.map_or_else(Vec::new, |facts| facts.protection);
        let loyalty_counters = if is_planeswalker {
            card.counters
                .get(CounterKind::Loyalty.name())
                .copied()
                .unwrap_or_default()
        } else {
            0
        };
        let defense_counters = if is_battle {
            card.counters
                .get(CounterKind::Defense.name())
                .copied()
                .unwrap_or_default()
        } else {
            0
        };
        let minus_one_counters = if is_creature {
            card.counters
                .get(CounterKind::MinusOneMinusOne.name())
                .copied()
                .unwrap_or_default()
        } else {
            0
        };
        Ok(Some(ObjectFacts {
            attacking: false,
            snow,
            object,
            controller: card.controller,
            marked_damage: card.marked_damage,
            deathtouch_damage: card.deathtouch_damage,
            protection,
            shield_counters: if state.rules_profile().edition()
                == crate::game::rules_profile::RulesEdition::StateAuthority
            {
                card.counters
                    .get(CounterKind::Shield.name())
                    .copied()
                    .unwrap_or_default()
            } else {
                0
            },
            is_creature,
            is_planeswalker,
            is_battle,
            loyalty_counters,
            defense_counters,
            minus_one_counters,
            card_types,
            subtypes,
        }))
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
        if !self.apnap.contains(&proposal.source.controller) {
            return Err(EventError::Invalid("damage source controller has departed"));
        }
        self.chooser(proposal.target)?;
        Ok(())
    }

    fn collect_modifiers(&self) -> Vec<DamageModifier> {
        let mut active = self.modifiers.active.clone();
        active.extend(
            self.catalog_modifiers
                .iter()
                .map(|provider| provider.modifier.clone()),
        );
        active.extend(
            self.objects
                .iter()
                .filter(|recipient| !recipient.protection.is_empty())
                .enumerate()
                .map(|(ordinal, recipient)| DamageModifier {
                    id: ModifierId(modifiers::PROTECTION_MODIFIER_ID + ordinal as u64),
                    spec: NewDamageModifier {
                        scope: DamageScope::Protection(recipient.object),
                        effect: DamageModifierEffect::Prevent {
                            amount: PreventionAmount::All,
                            aftermath: None,
                        },
                        label: "Protection".into(),
                        expires_after_turn: None,
                        combat: None,
                        application_group: None,
                        source: None,
                        scope_filter: None,
                        aftermath_token: None,
                    },
                }),
        );
        active.extend(self.protected_players.iter().enumerate().map(|(index, &player)| DamageModifier {
            id: ModifierId(modifiers::PROTECTION_MODIFIER_ID + self.objects.len() as u64 + index as u64),
            spec: NewDamageModifier {
                scope: DamageScope::ProtectionFromOpponents(player),
                effect: DamageModifierEffect::Prevent { amount: PreventionAmount::All, aftermath: None },
                label: "Protection from opponents".into(),
                expires_after_turn: None, combat: None, application_group: None, source: None,
                scope_filter: None, aftermath_token: None,
            },
        }));
        active.extend(self.objects.iter().enumerate().filter(|(_, recipient)| recipient.shield_counters > 0)
            .map(|(index, recipient)| DamageModifier {
                id: CounterShieldBatch::modifier(index),
                spec: NewDamageModifier {
                    scope: DamageScope::Target(DamageTarget::Object(recipient.object)),
                    effect: DamageModifierEffect::Prevent { amount: PreventionAmount::All, aftermath: None },
                    label: "Remove a shield counter".into(),
                    expires_after_turn: None,
                    combat: None,
                    application_group: None,
                    source: None,
                    scope_filter: None,
                    aftermath_token: None,
                },
            }));
        active
    }
}

/// One actual shield rule applies across a simultaneous cohort. Each nested
/// reflection starts a new cohort with the earlier counter removals applied.
struct CounterShieldBatch {
    remaining: BTreeMap<ModifierId, u32>,
}

impl CounterShieldBatch {
    fn modifier(index: usize) -> ModifierId {
        ModifierId(modifiers::SHIELD_COUNTER_MODIFIER_ID + index as u64)
    }

    fn from_basis(basis: &DamageBasis) -> Self {
        Self {
            remaining: basis.objects.iter().enumerate()
                .filter(|(_, recipient)| recipient.shield_counters > 0)
                .map(|(index, recipient)| (Self::modifier(index), recipient.shield_counters))
                .collect(),
        }
    }

    fn charge(&mut self, rows: &mut [DamageRow], modifiers: &mut Vec<DamageModifier>) -> Result<(), EventError> {
        let mut charged = BTreeSet::new();
        let mut spent = BTreeSet::new();
        for application in rows.iter_mut().flat_map(|row| &mut row.applied) {
            let Some(remaining) = self.remaining.get_mut(&application.modifier) else { continue };
            // CR 122.1c / CR 615.12: only spend a shield counter when it
            // actually prevented damage.
            if application.prevented == 0 {
                continue;
            }
            if charged.insert(application.modifier) {
                *remaining = remaining.checked_sub(1)
                    .ok_or(EventError::Invalid("shield counter already used in an earlier damage batch"))?;
                application.spends_shield_counter = true;
                if *remaining == 0 {
                    spent.insert(application.modifier);
                }
            }
        }
        modifiers.retain(|modifier| !spent.contains(&modifier.id));
        Ok(())
    }
}

/// CR 615/616 batching for `DamageRule::PreventAndRemoveCounter`: removes at
/// most 1 counter per applied prevention effect across a simultaneous cohort.
struct CounterRemovalBatch {
    specs: BTreeMap<ModifierId, CounterRemovalSpec>,
}

impl CounterRemovalBatch {
    fn from_basis(basis: &DamageBasis) -> Self {
        Self {
            specs: basis.counter_removal_specs.iter().cloned().collect(),
        }
    }

    fn charge(
        &mut self,
        rows: &mut [DamageRow],
        modifiers: &mut Vec<DamageModifier>,
    ) -> Result<(), EventError> {
        let mut charged = BTreeSet::new();
        let mut spent = BTreeSet::new();
        for application in rows.iter_mut().flat_map(|row| &mut row.applied) {
            let Some(spec) = self.specs.get_mut(&application.modifier) else {
                continue;
            };
            // CR 615.12: only remove a counter when the prevention effect
            // actually prevented damage.
            if application.prevented == 0 {
                continue;
            }
            if charged.insert(application.modifier) {
                if spec.remaining > 0 {
                    spec.remaining -= 1;
                    application.removes_named_counter = true;
                }
                if spec.require_counter && spec.remaining == 0 {
                    spent.insert(application.modifier);
                }
            }
        }
        modifiers.retain(|modifier| !spent.contains(&modifier.id));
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
    spends_shield_counter: bool,
    removes_named_counter: bool,
}

#[derive(Clone, Debug, Eq, PartialEq)]
struct DamageRow {
    id: EventId,
    // A reflected proposal points to the exact prior prevention application.
    parent: Option<(EventId, ModifierId)>,
    proposal: DamageProposal,
    // Preserves the pre-prohibition flag so CatalogModifier::qualified_sources
    // (captured from raw proposals) still matches after seal_damage_row sets
    // prevention_prohibited = true on proposal.source.
    original_prevention_prohibited: bool,
    current: DamageTarget,
    amount: u32,
    applied: Vec<Application>,
}

impl DamageRow {
    fn new(
        id: EventId,
        parent: Option<(EventId, ModifierId)>,
        proposal: DamageProposal,
        original_prevention_prohibited: bool,
    ) -> Self {
        Self {
            id,
            parent,
            proposal,
            original_prevention_prohibited,
            current: proposal.target,
            amount: proposal.amount,
            applied: Vec::new(),
        }
    }

    fn source_for_matching(&self) -> DamageSource {
        let mut source = self.proposal.source;
        source.keywords.prevention_prohibited = self.original_prevention_prohibited;
        source
    }
}

fn applied_application_group<'a>(
    basis: &'a DamageBasis,
    modifier_id: ModifierId,
) -> Option<&'a str> {
    if let Some(offset) = modifier_id
        .0
        .checked_sub(modifiers::CATALOG_MODIFIER_ID)
        .filter(|_| modifier_id.0 < modifiers::PROTECTION_MODIFIER_ID)
        .and_then(|offset| usize::try_from(offset).ok())
    {
        return basis
            .catalog_modifiers
            .get(offset)
            .and_then(|other| other.application_group.as_deref());
    }
    basis
        .modifiers
        .active
        .iter()
        .find(|other| other.id == modifier_id)
        .and_then(|other| other.spec.application_group.as_deref())
}

fn applicable(
    basis: &DamageBasis,
    row: &DamageRow,
    modifier: &DamageModifier,
    actor: SeatId,
) -> Result<bool, EventError> {
    if row.amount == 0
        || row
            .applied
            .iter()
            .any(|application| application.modifier == modifier.id)
    {
        return Ok(false);
    }
    if basis
        .counter_removal_specs
        .iter()
        .find(|(id, _)| *id == modifier.id)
        .is_some_and(|(_, spec)| spec.require_counter && spec.remaining == 0)
    {
        return Ok(false);
    }
    if let Some(offset) = modifier
        .id
        .0
        .checked_sub(modifiers::CATALOG_MODIFIER_ID)
        .filter(|_| modifier.id.0 < modifiers::PROTECTION_MODIFIER_ID)
        .and_then(|offset| usize::try_from(offset).ok())
    {
        let Some(provider) = basis.catalog_modifiers.get(offset) else {
            return Ok(false);
        };
        if let Some(group) = provider.application_group.as_deref()
            && row
                .applied
                .iter()
                .any(|application| applied_application_group(basis, application.modifier) == Some(group))
        {
            return Ok(false);
        }
        let (target_object, target_controller, target_is_player, target_types, target_is_snow, target_is_attacking, target_subtypes) =
            match row.current {
                DamageTarget::Player(seat) => (None, seat, true, &[][..], false, false, &[][..]),
                DamageTarget::Object(object) => {
                    let recipient = basis
                        .objects
                        .iter()
                        .find(|facts| facts.object == object)
                        .ok_or(EventError::Invalid("damage recipient is missing"))?;
                    (
                        Some(object),
                        recipient.controller,
                        false,
                        recipient.card_types.as_slice(),
                        recipient.snow,
                        recipient.attacking,
                        recipient.subtypes.as_slice(),
                    )
                }
            };
        return Ok(provider.matches_with_subtypes(
            row.source_for_matching(),
            row.proposal.combat,
            target_object,
            target_controller,
            target_is_player,
            target_types,
            target_is_snow,
            target_is_attacking,
            target_subtypes,
        ) && effect_applicable(basis, row, modifier));
    }
    if modifier
        .spec
        .combat
        .is_some_and(|required| required != row.proposal.combat)
    {
        return Ok(false);
    }
    if modifier
        .spec
        .source
        .is_some_and(|required| row.proposal.source.object != Some(required))
    {
        return Ok(false);
    }
    if let Some(group) = modifier.spec.application_group.as_deref()
        && row
            .applied
            .iter()
            .any(|application| applied_application_group(basis, application.modifier) == Some(group))
    {
        return Ok(false);
    }
    let in_scope = match modifier.spec.scope {
        DamageScope::Any => true,
        DamageScope::ControlledBy(controller) => actor == controller,
        DamageScope::ControllerAndCreatures(controller) => match row.current {
            DamageTarget::Player(seat) => seat == controller,
            DamageTarget::Object(object) => basis.objects.iter().any(|facts| {
                facts.object == object && facts.controller == controller && facts.is_creature
            }),
        },
        DamageScope::Target(target) => row.current == target,
        DamageScope::Source(object) => row.proposal.source.object == Some(object),
        DamageScope::ProtectionFromOpponents(player) => row.current == DamageTarget::Player(player)
            && row.proposal.source.controller != player,
        DamageScope::Protection(object) => {
            if row.current != DamageTarget::Object(object) {
                return Ok(false);
            }
            let recipient = basis
                .objects
                .iter()
                .find(|facts| facts.object == object)
                .ok_or(EventError::Invalid("protection recipient is missing"))?;
            let source = row.proposal.source;
            let protection_source = source
                .object
                .and_then(|src| {
                    basis
                        .protection_sources
                        .iter()
                        .find(|(candidate, _)| *candidate == src)
                        .map(|(_, facts)| facts.to_protection_source())
                })
                .or_else(|| {
                    source
                        .protection_creature
                        .map(|creature| ProtectionSource::new(creature, source.colors))
                });
            if let Some(facts) = protection_source {
                protected_from(&recipient.protection, Some(facts.with_controller(source.controller)))
                    .map_err(EventError::Dependency)?
            } else if recipient.protection.contains(&ProtectionQuality::FromPlayer(source.controller)) {
                true
            } else if recipient.protection.iter().any(|quality| matches!(quality, ProtectionQuality::FromPlayer(_))) {
                let other = recipient.protection.iter()
                    .filter(|quality| !matches!(quality, ProtectionQuality::FromPlayer(_)))
                    .cloned().collect::<Vec<_>>();
                protected_from(&other, None).map_err(EventError::Dependency)?
            } else {
                protected_from(&recipient.protection, None).map_err(EventError::Dependency)?
            }
        }
        DamageScope::ControllerSourcesToOpponents { controller, .. } => {
            actor != controller
                && modifier
                    .id
                    .0
                    .checked_sub(modifiers::CATALOG_MODIFIER_ID)
                    .and_then(|offset| usize::try_from(offset).ok())
                    .and_then(|offset| basis.catalog_modifiers.get(offset))
                    .is_some_and(|provider| {
                        provider
                            .qualified_sources
                            .contains(&row.source_for_matching())
                    })
        }
    };
    if !in_scope {
        return Ok(false);
    }
    if let Some(ref filter) = modifier.spec.scope_filter {
        let source_facts = match row.proposal.source.object {
            Some(object) => basis
                .scope_objects
                .iter()
                .find(|facts| facts.reference == object),
            None => None,
        };
        let (unpacked_source_colors, unpacked_source_colors_len) =
            row.proposal.source.colors.unpack();
        let source_colors = if let Some(facts) = source_facts {
            facts.colors.as_slice()
        } else {
            &unpacked_source_colors[..unpacked_source_colors_len]
        };
        let mut source_characteristics_owned: Vec<String> = Vec::new();
        if let Some(facts) = source_facts {
            source_characteristics_owned.extend(
                facts
                    .types
                    .iter()
                    .copied()
                    .map(|t| card_type_token(t).to_owned()),
            );
            source_characteristics_owned.extend(facts.subtypes.iter().cloned());
        } else if row.proposal.source.protection_creature == Some(true) {
            source_characteristics_owned.push("creature".to_owned());
        }
        let source_characteristics: Vec<&str> = source_characteristics_owned
            .iter()
            .map(String::as_str)
            .collect();
        let (target_kind, target_object, target_controller, target_facts) = match row.current {
            DamageTarget::Player(seat) => (ScopeTargetKind::Player, None, seat, None),
            DamageTarget::Object(object) => {
                let recipient = basis
                    .objects
                    .iter()
                    .find(|facts| facts.object == object)
                    .ok_or(EventError::Invalid("damage recipient is missing"))?;
                let scope_target = basis
                    .scope_objects
                    .iter()
                    .find(|facts| facts.reference == object);
                (
                    ScopeTargetKind::Permanent,
                    Some(object),
                    scope_target.map_or(recipient.controller, |facts| facts.controller),
                    scope_target,
                )
            }
        };
        let mut target_characteristics_owned: Vec<String> = Vec::new();
        if let DamageTarget::Object(object) = row.current {
            if let Some(facts) = target_facts {
                target_characteristics_owned.extend(
                    facts
                        .types
                        .iter()
                        .copied()
                        .map(|t| card_type_token(t).to_owned()),
                );
                target_characteristics_owned.extend(facts.subtypes.iter().cloned());
            } else if let Some(recipient) = basis.objects.iter().find(|facts| facts.object == object)
            {
                target_characteristics_owned.extend(
                    recipient
                        .card_types
                        .iter()
                        .copied()
                        .map(|t| card_type_token(t).to_owned()),
                );
            }
        }
        let target_characteristics: Vec<&str> = target_characteristics_owned
            .iter()
            .map(String::as_str)
            .collect();
        let target_colors = if let Some(facts) = target_facts {
            facts.colors.as_slice()
        } else {
            &[]
        };
        let ctx = PreventionScopeContext {
            scope_controller: filter.controller,
            resolved_refs: filter.resolved_refs,
            source_object: row.proposal.source.object,
            source_controller: source_facts
                .map_or(row.proposal.source.controller, |facts| facts.controller),
            source_characteristics: &source_characteristics,
            source_colors,
            source_power: source_facts.and_then(|facts| facts.power),
            target_kind,
            target_object,
            target_controller,
            target_characteristics: &target_characteristics,
            target_colors,
        };
        if !filter.scope.matches(&ctx) {
            return Ok(false);
        }
    }
    Ok(effect_applicable(basis, row, modifier))
}

fn effect_applicable(basis: &DamageBasis, row: &DamageRow, modifier: &DamageModifier) -> bool {
    match modifier.spec.effect {
        DamageModifierEffect::Redirect { target }
        | DamageModifierEffect::RedirectRemaining { target, .. } => {
            target != row.current && basis.chooser(target).is_ok()
        }
        DamageModifierEffect::Prevent {
            amount: PreventionAmount::AllBut { remaining },
            ..
        } => row.amount > remaining,
        DamageModifierEffect::Prevent {
            amount: PreventionAmount::AllIfAtMost { max_amount },
            ..
        } => row.amount <= max_amount,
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
    let mut applicable_rows = Vec::new();
    for row in rows {
        let actor = basis.chooser(row.current)?;
        for modifier in modifiers {
            if !applicable(basis, row, modifier, actor)? {
                continue;
            }
            let rule = replacement_order::RuleOccurrence::Modifier { id: modifier.id };
            candidates.push(replacement_order::Candidate {
                application: replacement_order::Application {
                    event: replacement_order::EventPath {
                        root: row.id,
                        members: Vec::new(),
                    },
                    rule: rule.clone(),
                },
                affected: actor,
                class: replacement_order::ReplacementClass::Other,
                optional: false,
                shared_use: (shared_next_instance(modifier)
                    && !row.proposal.source.keywords.prevention_prohibited)
                    .then_some(rule),
            });
            applicable_rows.push((actor, row, modifier));
        }
    }
    if candidates.is_empty() {
        return Ok(None);
    }
    let Some(offer) = replacement_order::next_offer(candidates, &basis.apnap, &BTreeSet::new())?
    else {
        return Ok(None);
    };
    let first = offer.choices[0].application.event.root;
    for (_, _, modifier) in applicable_rows
        .iter()
        .filter(|(actor, row, _)| *actor == offer.actor && row.id == first)
    {
        let DamageModifierEffect::Prevent {
            amount: PreventionAmount::Shield { remaining },
            ..
        } = modifier.spec.effect
        else {
            continue;
        };
        let mut requests = applicable_rows
            .iter()
            .filter(|(actor, row, option)| {
                *actor == offer.actor
                    && option.id == modifier.id
                    && !row.proposal.source.keywords.prevention_prohibited
            })
            .map(|(_, row, _)| u64::from(row.amount));
        if let (Some(first), Some(second)) = (requests.next(), requests.next()) {
            if first + second + requests.sum::<u64>() > u64::from(remaining) {
                return Err(EventError::Unsupported(
                    "split allocation of a finite prevention shield",
                ));
            }
        }
    }
    let event_order = offer
        .choices
        .iter()
        .any(|choice| choice.application.event.root != first);
    let alternatives = offer
        .choices
        .iter()
        .map(|selected| {
            let replacement_order::RuleOccurrence::Modifier { id } = selected.application.rule
            else {
                return Err(EventError::Invalid(
                    "damage offer has an unknown rule occurrence",
                ));
            };
            let event = selected.application.event.root;
            let modifier = modifiers
                .iter()
                .find(|modifier| modifier.id == id)
                .ok_or(EventError::Invalid("damage offer has no matching modifier"))?;
            let label = if event_order {
                format!("{} (damage event {})", modifier.spec.label, event.0)
            } else {
                modifier.spec.label.clone()
            };
            Ok(ReplacementOption {
                label,
                selection: ReplacementSelection {
                    event,
                    modifier: id,
                },
            })
        })
        .collect::<Result<Vec<_>, EventError>>()?;
    Ok(Some(ReplacementChoice {
        actor: offer.actor,
        alternatives,
    }))
}

fn apply_selection(
    results: &mut Vec<DamageRow>,
    start: usize,
    last_id: &mut u64,
    modifiers: &mut Vec<DamageModifier>,
    selection: ReplacementSelection,
) -> Result<(), EventError> {
    let row_index = results[start..]
        .iter()
        .position(|row| row.id == selection.event)
        .map(|offset| start + offset)
        .ok_or(EventError::Invalid("selected damage event is missing"))?;
    let row = &mut results[row_index];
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
        spends_shield_counter: false,
        removes_named_counter: false,
    };
    let spent = match effect {
        DamageModifierEffect::Add { amount } => {
            application.new_amount = row
                .amount
                .checked_add(*amount)
                .ok_or(EventError::Invalid("replacement damage amount overflow"))?;
            false
        }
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
        DamageModifierEffect::RedirectRemaining { target, remaining } => {
            let redirected = row.amount.min(*remaining);
            *remaining -= redirected;
            let spent = *remaining == 0;
            if redirected < row.amount {
                let original_amount = row.amount;
                let original_target = row.current;
                let parent_id = row.id;
                let remainder = original_amount - redirected;
                let mut split_applied = row.applied.clone();
                split_applied.push(Application {
                    modifier: selection.modifier,
                    previous_target: original_target,
                    new_target: *target,
                    previous_amount: redirected,
                    new_amount: redirected,
                    prevented: 0,
                    aftermath: None,
                    spends_shield_counter: false,
                    removes_named_counter: false,
                });
                let split_row = DamageRow {
                    id: EventId({
                        *last_id = last_id
                            .checked_add(1)
                            .ok_or(EventError::Invalid("too many damage events"))?;
                        *last_id
                    }),
                    parent: Some((parent_id, selection.modifier)),
                    proposal: DamageProposal {
                        amount: redirected,
                        ..row.proposal
                    },
                    original_prevention_prohibited: row.original_prevention_prohibited,
                    current: *target,
                    amount: redirected,
                    applied: split_applied,
                };
                row.amount = remainder;
                row.applied.push(Application {
                    modifier: selection.modifier,
                    previous_target: original_target,
                    new_target: original_target,
                    previous_amount: original_amount,
                    new_amount: remainder,
                    prevented: 0,
                    aftermath: None,
                    spends_shield_counter: false,
                    removes_named_counter: false,
                });
                results.push(split_row);
                if spent {
                    modifiers.remove(index);
                }
                return Ok(());
            }
            application.new_target = *target;
            spent
        }
        DamageModifierEffect::ReplaceWithCountersAndMill { .. } => {
            application.new_amount = 0;
            false
        }
        // CR 615.12 still applies applicable prevention once. An actual
        // shield and its prevented-amount-dependent followups remain unused.
        DamageModifierEffect::Prevent { .. }
            if row.proposal.source.keywords.prevention_prohibited =>
        {
            false
        }
        DamageModifierEffect::Prevent { amount, aftermath } => {
            let prevented = match amount {
                PreventionAmount::All => row.amount,
                PreventionAmount::HalfRoundedUp => row.amount.div_ceil(2),
                PreventionAmount::Fixed { amount } => row.amount.min(*amount),
                PreventionAmount::AllBut { remaining } => row.amount.saturating_sub(*remaining),
                PreventionAmount::AllIfAtMost { max_amount } => {
                    if row.amount <= *max_amount {
                        row.amount
                    } else {
                        0
                    }
                }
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

#[cfg(test)]
mod protection_tests {
    use super::*;
    use crate::game::state::ObjectId;

    #[test]
    fn redirected_damage_checks_protection_and_retains_unused_shields() {
        let source = SeatId(0);
        let original = SeatId(1);
        let new_chooser = SeatId(2);
        let protected = ObjectRef {
            id: ObjectId(7),
            incarnation: 2,
        };
        let target = DamageTarget::Object(protected);
        let modifier = |id, scope, effect, label: &str| DamageModifier {
            id: ModifierId(id),
            spec: NewDamageModifier {
                scope,
                effect,
                label: label.into(),
                expires_after_turn: None,
                combat: None,
                application_group: None,
                source: None,
                scope_filter: None,
                aftermath_token: None,
            },
        };
        let shield = modifier(
            2,
            DamageScope::Target(target),
            DamageModifierEffect::Prevent {
                amount: PreventionAmount::NextInstance { limit: Some(2) },
                aftermath: Some(PreventionAftermath::GainLife { seat: new_chooser }),
            },
            "Shield",
        );
        let basis = DamageBasis {
            apnap: vec![source, original, new_chooser],
            life: vec![],
            objects: vec![ObjectFacts {
                attacking: false,
                snow: false,
                object: protected,
                controller: new_chooser,
                marked_damage: 0,
                deathtouch_damage: false,
                protection: vec![ProtectionQuality::Creature],
                shield_counters: 0,
                is_creature: true,
                is_planeswalker: false,
                is_battle: false,
                loyalty_counters: 0,
                defense_counters: 0,
                minus_one_counters: 0,
                card_types: vec![CardType::Creature],
                subtypes: vec![],
            }],
            modifiers: ModifierState {
                active: vec![
                    modifier(
                        1,
                        DamageScope::Target(DamageTarget::Player(original)),
                        DamageModifierEffect::Redirect { target },
                        "Redirect",
                    ),
                    shield.clone(),
                ],
                last_modifier: 2,
                ..Default::default()
            },
            catalog_modifiers: vec![],
            combat_sources: Vec::new(),
            source_creatures: Vec::new(),
            protected_players: Vec::new(),
            protection_sources: Vec::new(),
            prevention_prohibitions: Vec::new(),
            scoped_prevention_prohibitions: Vec::new(),
            scope_objects: Vec::new(),
            counter_removal_specs: Vec::new(),
        };
        for prevention_prohibited in [false, true] {
            let proposal = DamageProposal {
                source: DamageSource {
                    object: None,
                    controller: source,
                    keywords: DamageKeywords {
                        prevention_prohibited,
                        ..Default::default()
                    },
                    colors: SourceColors::default(),
                    protection_creature: Some(true),
                },
                target: DamageTarget::Player(original),
                amount: 4,
                combat: false,
            };
            let DamageProgress::Awaiting(waiting) =
                run(vec![proposal], basis.clone(), &[]).unwrap()
            else {
                panic!("the rewritten recipient must choose between its applicable rules");
            };
            assert_eq!(waiting.choice.actor, new_chooser);
            let protection = waiting
                .choice
                .alternatives
                .iter()
                .find(|option| option.label == "Protection")
                .unwrap();
            let DamageProgress::Complete(draft) =
                run(vec![proposal], basis.clone(), &[protection.selection]).unwrap()
            else {
                panic!("choosing protection settles the other mandatory applications");
            };
            let [row] = draft.results.as_slice() else {
                panic!("one damage row");
            };
            assert_eq!(row.current, target);
            assert_eq!(row.amount, if prevention_prohibited { 4 } else { 0 });
            assert_eq!(
                row.applied.iter().map(|how| how.prevented).sum::<u32>(),
                if prevention_prohibited { 0 } else { 4 }
            );
            assert_eq!(
                row.applied.iter().any(|how| how.modifier == shield.id),
                prevention_prohibited
            );
            assert!(row.applied.iter().all(|how| how.aftermath.is_none()));
            assert!(draft.modifiers.contains(&shield));
        }
    }

    #[test]
    fn battlefield_prevention_prohibition_wires_into_damage_keywords() {
        use crate::game::artifacts::damage_rules::PreventionProhibition;
        use crate::game::artifacts::{ControllerRelation, ObjectPredicate};

        let alice = SeatId(0);
        let bob = SeatId(1);
        let rule = PreventionProhibition {
            source: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            combat_only: true,
        };
        let basis = DamageBasis {
            apnap: vec![alice, bob],
            life: vec![],
            objects: vec![],
            modifiers: ModifierState::default(),
            catalog_modifiers: vec![],
            combat_sources: vec![],
            source_creatures: vec![],
            protected_players: Vec::new(),
            protection_sources: vec![],
            prevention_prohibitions: vec![(alice, rule)],
            scoped_prevention_prohibitions: vec![],
            scope_objects: vec![],
            counter_removal_specs: vec![],
        };
        let make_proposal = |controller, creature, combat| DamageProposal {
            source: DamageSource {
                object: None,
                controller,
                keywords: DamageKeywords::default(),
                colors: SourceColors::default(),
                protection_creature: Some(creature),
            },
            target: DamageTarget::Player(bob),
            amount: 4,
            combat,
        };
        // Questing Beast case: Alice's creature combat damage prohibits prevention.
        let hit = seal_damage_row(EventId(1), None, make_proposal(alice, true, true), &basis);
        assert!(hit.proposal.source.keywords.prevention_prohibited);
        // Non-combat, foreign controller, and non-creature damage remain preventable.
        assert!(
            !seal_damage_row(EventId(2), None, make_proposal(alice, true, false), &basis)
                .proposal
                .source
                .keywords
                .prevention_prohibited
        );
        assert!(
            !seal_damage_row(EventId(3), None, make_proposal(bob, true, true), &basis)
                .proposal
                .source
                .keywords
                .prevention_prohibited
        );
        assert!(
            !seal_damage_row(EventId(4), None, make_proposal(alice, false, true), &basis)
                .proposal
                .source
                .keywords
                .prevention_prohibited
        );
    }

    #[test]
    fn shield_counter_is_only_spent_when_damage_is_prevented() {
        let alice = SeatId(0);
        let bob = SeatId(1);
        let permanent = ObjectRef {
            id: ObjectId(9),
            incarnation: 1,
        };
        let basis = DamageBasis {
            apnap: vec![alice, bob],
            life: vec![],
            objects: vec![ObjectFacts {
                attacking: false,
                snow: false,
                object: permanent,
                controller: bob,
                marked_damage: 0,
                deathtouch_damage: false,
                protection: vec![],
                shield_counters: 1,
                is_creature: true,
                is_planeswalker: false,
                is_battle: false,
                loyalty_counters: 0,
                defense_counters: 0,
                minus_one_counters: 0,
                card_types: vec![CardType::Creature],
                subtypes: vec![],
            }],
            modifiers: ModifierState::default(),
            catalog_modifiers: vec![],
            combat_sources: vec![],
            source_creatures: vec![],
            protected_players: Vec::new(),
            protection_sources: vec![],
            prevention_prohibitions: vec![],
            scoped_prevention_prohibitions: vec![],
            scope_objects: vec![],
            counter_removal_specs: vec![],
        };
        let make = |prevention_prohibited| DamageProposal {
            source: DamageSource {
                object: None,
                controller: alice,
                keywords: DamageKeywords {
                    prevention_prohibited,
                    ..Default::default()
                },
                colors: SourceColors::default(),
                protection_creature: Some(true),
            },
            target: DamageTarget::Object(permanent),
            amount: 3,
            combat: false,
        };

        let DamageProgress::Complete(unpreventable) =
            run(vec![make(true)], basis.clone(), &[]).unwrap()
        else {
            panic!("single shield counter applies deterministically");
        };
        let [row] = unpreventable.results.as_slice() else {
            panic!("one damage row");
        };
        assert_eq!(row.amount, 3);
        assert!(row.applied.iter().all(|app| !app.spends_shield_counter));

        let DamageProgress::Complete(prevented) = run(vec![make(false)], basis, &[]).unwrap()
        else {
            panic!("single shield counter applies deterministically");
        };
        let [row] = prevented.results.as_slice() else {
            panic!("one damage row");
        };
        assert_eq!(row.amount, 0);
        assert_eq!(
            row.applied
                .iter()
                .filter(|app| app.spends_shield_counter)
                .count(),
            1
        );
    }

    #[test]
    fn multiply_and_add_stack_in_affected_players_chosen_order() {
        let [alice, bob] = [SeatId(0), SeatId(1)];
        let basis = DamageBasis {
            apnap: vec![alice, bob],
            life: vec![],
            objects: vec![],
            modifiers: ModifierState {
                active: vec![
                    DamageModifier {
                        id: ModifierId(1),
                        spec: NewDamageModifier {
                            scope: DamageScope::Any,
                            effect: DamageModifierEffect::Add { amount: 2 },
                            label: "Add 2".into(),
                            expires_after_turn: None,
                            combat: None,
                            application_group: None,
                            source: None,
                            scope_filter: None,
                            aftermath_token: None,
                        },
                    },
                    DamageModifier {
                        id: ModifierId(2),
                        spec: NewDamageModifier {
                            scope: DamageScope::Any,
                            effect: DamageModifierEffect::Multiply { factor: 3 },
                            label: "Triple".into(),
                            expires_after_turn: None,
                            combat: None,
                            application_group: None,
                            source: None,
                            scope_filter: None,
                            aftermath_token: None,
                        },
                    },
                ],
                last_modifier: 2,
                ..Default::default()
            },
            catalog_modifiers: vec![],
            combat_sources: vec![],
            source_creatures: vec![],
            protected_players: Vec::new(),
            protection_sources: vec![],
            prevention_prohibitions: vec![],
            scoped_prevention_prohibitions: vec![],
            scope_objects: vec![],
            counter_removal_specs: vec![],
        };
        let proposal = DamageProposal {
            source: DamageSource {
                object: None,
                controller: alice,
                keywords: DamageKeywords::default(),
                colors: SourceColors::default(),
                protection_creature: None,
            },
            target: DamageTarget::Player(bob),
            amount: 4,
            combat: false,
        };
        let DamageProgress::Awaiting(wait) = run(vec![proposal], basis.clone(), &[]).unwrap()
        else {
            panic!("bob chooses between add 2 and triple");
        };
        assert_eq!(wait.choice.actor, bob);

        // Add then multiply: (4 + 2) * 3 = 18.
        let add_first = wait
            .choice
            .alternatives
            .iter()
            .find(|opt| opt.label == "Add 2")
            .unwrap()
            .selection;
        let DamageProgress::Complete(draft_add) =
            run(vec![proposal], basis.clone(), &[add_first]).unwrap()
        else {
            panic!("second modifier is forced");
        };
        assert_eq!(draft_add.results[0].amount, 18);

        // Multiply then add: (4 * 3) + 2 = 14.
        let mul_first = wait
            .choice
            .alternatives
            .iter()
            .find(|opt| opt.label == "Triple")
            .unwrap()
            .selection;
        let DamageProgress::Complete(draft_mul) =
            run(vec![proposal], basis, &[mul_first]).unwrap()
        else {
            panic!("second modifier is forced");
        };
        assert_eq!(draft_mul.results[0].amount, 14);
    }

    #[test]
    fn half_rounded_up_prevention_and_lifelink_gain_batching() {
        let [alice, bob] = [SeatId(0), SeatId(1)];
        let source_obj = ObjectRef {
            id: ObjectId(4),
            incarnation: 1,
        };
        let basis = DamageBasis {
            apnap: vec![alice, bob],
            life: vec![],
            objects: vec![],
            modifiers: ModifierState {
                active: vec![DamageModifier {
                    id: ModifierId(1),
                    spec: NewDamageModifier {
                        scope: DamageScope::Target(DamageTarget::Player(bob)),
                        effect: DamageModifierEffect::Prevent {
                            amount: PreventionAmount::HalfRoundedUp,
                            aftermath: None,
                        },
                        label: "Half".into(),
                        expires_after_turn: None,
                        combat: None,
                        application_group: None,
                        source: None,
                        scope_filter: None,
                        aftermath_token: None,
                    },
                }],
                last_modifier: 1,
                ..Default::default()
            },
            catalog_modifiers: vec![],
            combat_sources: vec![],
            source_creatures: vec![],
            protected_players: Vec::new(),
            protection_sources: vec![],
            prevention_prohibitions: vec![],
            scoped_prevention_prohibitions: vec![],
            scope_objects: vec![],
            counter_removal_specs: vec![],
        };
        let source = DamageSource {
            object: Some(source_obj),
            controller: alice,
            keywords: DamageKeywords {
                lifelink: true,
                ..Default::default()
            },
            colors: SourceColors::default(),
            protection_creature: Some(true),
        };
        let proposals = vec![
            DamageProposal {
                source,
                target: DamageTarget::Player(bob),
                amount: 5,
                combat: true,
            },
            DamageProposal {
                source,
                target: DamageTarget::Player(alice),
                amount: 3,
                combat: true,
            },
        ];
        let DamageProgress::Complete(draft) = run(proposals, basis, &[]).unwrap() else {
            panic!("single prevention applies deterministically");
        };
        // 5 with half rounded up prevented (3 prevented) -> 2 dealt; 3 dealt to alice.
        assert_eq!(draft.results[0].amount, 2);
        assert_eq!(draft.results[0].applied[0].prevented, 3);
        assert_eq!(draft.results[1].amount, 3);
        let gains = lifelink_gains(&draft.results).unwrap();
        assert_eq!(gains.len(), 1);
        assert_eq!(gains[0].amount, 5);
    }

    #[test]
    fn fixed_prevention_applies_independently_and_respects_prohibition() {
        let [alice, bob] = [SeatId(0), SeatId(1)];
        let basis = DamageBasis {
            apnap: vec![alice, bob],
            life: vec![],
            objects: vec![],
            modifiers: ModifierState {
                active: vec![DamageModifier {
                    id: ModifierId(1),
                    spec: NewDamageModifier {
                        scope: DamageScope::Any,
                        effect: DamageModifierEffect::Prevent {
                            amount: PreventionAmount::Fixed { amount: 2 },
                            aftermath: None,
                        },
                        label: "Prevent 2".into(),
                        expires_after_turn: None,
                        combat: None,
                        application_group: None,
                        source: None,
                        scope_filter: None,
                        aftermath_token: None,
                    },
                }],
                last_modifier: 1,
                ..Default::default()
            },
            catalog_modifiers: vec![],
            combat_sources: vec![],
            source_creatures: vec![],
            protected_players: Vec::new(),
            protection_sources: vec![],
            prevention_prohibitions: vec![],
            scoped_prevention_prohibitions: vec![],
            scope_objects: vec![],
            counter_removal_specs: vec![],
        };
        let make = |amount, prevention_prohibited| DamageProposal {
            source: DamageSource {
                object: None,
                controller: alice,
                keywords: DamageKeywords {
                    prevention_prohibited,
                    ..Default::default()
                },
                colors: SourceColors::default(),
                protection_creature: None,
            },
            target: DamageTarget::Player(bob),
            amount,
            combat: false,
        };
        let DamageProgress::Complete(draft) =
            run(vec![make(3, false), make(1, false)], basis.clone(), &[]).unwrap()
        else {
            panic!("fixed static prevention applies to each event independently");
        };
        assert_eq!(draft.results[0].amount, 1);
        assert_eq!(draft.results[0].applied[0].prevented, 2);
        assert_eq!(draft.results[1].amount, 0);
        assert_eq!(draft.results[1].applied[0].prevented, 1);
        assert_eq!(draft.modifiers.len(), 1);

        let DamageProgress::Complete(prohibited) = run(vec![make(3, true)], basis, &[]).unwrap()
        else {
            panic!("prohibited fixed prevention resolves deterministically");
        };
        assert_eq!(prohibited.results[0].amount, 3);
        assert_eq!(prohibited.results[0].applied[0].prevented, 0);
    }

    #[test]
    fn damage_source_from_facts_wires_infect_and_wither() {
        let obj = ObjectRef {
            id: ObjectId(3),
            incarnation: 1,
        };
        let facts = CharacteristicFacts {
            reference: obj,
            zone: Zone::Battlefield,
            controller: SeatId(0),
            name: "Phyrexian Test".into(),
            types: vec![CardType::Creature],
            subtypes: vec![],
            all_creature_types: false,
            basic: false,
            legendary: false,
            snow: false,
            world: false,
            colors: vec![ManaColor::Black],
            mana_value: Some(2),
            power: Some(2),
            toughness: Some(2),
            keywords: vec![
                Keyword::Infect,
                Keyword::Wither,
                Keyword::Lifelink,
                Keyword::Deathtouch,
            ],
            protection: vec![],
            hexproof_from: vec![],
            hexproof_from_qualities: vec![],
            toxic_value: 0,
            declaration_rules: vec![],
            band_qualities: vec![],
        };
        let source = DamageSource::from_facts(&facts, None);
        assert!(source.keywords.infect);
        assert!(source.keywords.wither);
        assert!(source.keywords.lifelink);
        assert!(source.keywords.deathtouch);
        assert_eq!(source.keywords.toxic, 0);
    }

    #[test]
    fn catalog_modifier_application_group_applies_once_under_prohibition() {
        use crate::game::artifacts::damage_rules::DamageRecipientPredicate;
        use crate::game::artifacts::PreventionProhibitionScope;

        let [alice, bob] = [SeatId(0), SeatId(1)];
        let provider = ObjectRef {
            id: ObjectId(12),
            incarnation: 1,
        };
        let source = DamageSource {
            object: Some(provider),
            controller: alice,
            keywords: DamageKeywords::default(),
            colors: SourceColors::default(),
            protection_creature: Some(true),
        };
        let make_cat = |offset: u64| modifiers::CatalogModifier {
            provider,
            ability: format!("fog:{offset}"),
            controller: bob,
            modifier: DamageModifier {
                id: ModifierId(modifiers::CATALOG_MODIFIER_ID + offset),
                spec: NewDamageModifier {
                    scope: DamageScope::Any,
                    effect: DamageModifierEffect::Prevent {
                        amount: PreventionAmount::All,
                        aftermath: None,
                    },
                    label: format!("Fog {offset}"),
                    expires_after_turn: None,
                    combat: None,
                    application_group: None,
                    source: None,
                    scope_filter: None,
                    aftermath_token: None,
                },
            },
            qualified_sources: vec![source],
            recipient: DamageRecipientPredicate::Any,
            attached_object: None,
            chosen_player: None,
            recipient_subtype: None,
            recipient_exclude_self: false,
            include_controller: false,
            linked: None,
            qualified_recipients: None,
            combat: Some(true),
            application_group: Some("fog-static".into()),
        };
        let basis = DamageBasis {
            apnap: vec![alice, bob],
            life: vec![],
            objects: vec![],
            modifiers: ModifierState::default(),
            catalog_modifiers: vec![make_cat(0), make_cat(1)],
            combat_sources: vec![],
            source_creatures: vec![],
            protected_players: Vec::new(),
            protection_sources: vec![],
            prevention_prohibitions: vec![],
            scoped_prevention_prohibitions: vec![modifiers::ScopedPreventionRule {
                controller: alice,
                provider,
                scope: PreventionProhibitionScope::AllCombat,
                combat_only: true,
                qualified_sources: vec![],
            }],
            scope_objects: vec![],
            counter_removal_specs: vec![],
        };
        let proposal = DamageProposal {
            source,
            target: DamageTarget::Player(bob),
            amount: 4,
            combat: true,
        };
        let DamageProgress::Awaiting(wait) = run(vec![proposal], basis.clone(), &[]).unwrap()
        else {
            panic!("bob chooses which member of the application group applies");
        };
        let chosen = wait.choice.alternatives[0].selection;
        let DamageProgress::Complete(draft) = run(vec![proposal], basis, &[chosen]).unwrap()
        else {
            panic!("second member of the same application group must not apply");
        };
        assert_eq!(draft.results[0].amount, 4);
        assert_eq!(draft.results[0].applied.len(), 1);
        assert_eq!(draft.results[0].applied[0].prevented, 0);
    }

    #[test]
    fn fixed_prevention_zero_is_rejected() {
        let invalid = NewDamageModifier {
            scope: DamageScope::Any,
            effect: DamageModifierEffect::Prevent {
                amount: PreventionAmount::Fixed { amount: 0 },
                aftermath: None,
            },
            label: "Invalid zero".into(),
            expires_after_turn: None,
            combat: None,
            application_group: None,
            source: None,
            scope_filter: None,
            aftermath_token: None,
        };
        assert!(invalid.validate().is_err());
    }

    #[test]
    fn v6_protection_facts_override_fallback_and_respect_prohibition() {
        use crate::game::artifacts::object_predicate::ManaValueFilter;

        let [alice, bob] = [SeatId(0), SeatId(1)];
        let source_obj = ObjectRef {
            id: ObjectId(20),
            incarnation: 1,
        };
        let protected = ObjectRef {
            id: ObjectId(21),
            incarnation: 1,
        };
        let basis = DamageBasis {
            apnap: vec![alice, bob],
            life: vec![],
            objects: vec![ObjectFacts {
                attacking: false,
                snow: false,
                object: protected,
                controller: bob,
                marked_damage: 0,
                deathtouch_damage: false,
                protection: vec![ProtectionQuality::ManaValue(ManaValueFilter::Equal(3))],
                shield_counters: 0,
                is_creature: true,
                is_planeswalker: false,
                is_battle: false,
                loyalty_counters: 0,
                defense_counters: 0,
                minus_one_counters: 0,
                card_types: vec![CardType::Creature],
                subtypes: vec![],
            }],
            modifiers: ModifierState::default(),
            catalog_modifiers: vec![],
            combat_sources: vec![],
            source_creatures: vec![],
            protected_players: Vec::new(),
            protection_sources: vec![(
                source_obj,
                DamageProtectionFacts {
                    card_types: vec![CardType::Instant],
                    mana_value: Some(3),
                    colors: SourceColors::from_colors(&[ManaColor::Red]),
                },
            )],
            prevention_prohibitions: vec![],
            scoped_prevention_prohibitions: vec![],
            scope_objects: vec![],
            counter_removal_specs: vec![],
        };
        let make = |prevention_prohibited| DamageProposal {
            source: DamageSource {
                object: Some(source_obj),
                controller: alice,
                keywords: DamageKeywords {
                    prevention_prohibited,
                    ..Default::default()
                },
                colors: SourceColors::from_colors(&[ManaColor::Red]),
                protection_creature: None,
            },
            target: DamageTarget::Object(protected),
            amount: 3,
            combat: false,
        };

        let DamageProgress::Complete(prevented) = run(vec![make(false)], basis.clone(), &[]).unwrap()
        else {
            panic!("single protection rule resolves deterministically");
        };
        assert_eq!(prevented.results[0].amount, 0);
        assert_eq!(prevented.results[0].applied[0].prevented, 3);

        let DamageProgress::Complete(prohibited) = run(vec![make(true)], basis, &[]).unwrap()
        else {
            panic!("CR 615.12 prohibited protection resolves deterministically");
        };
        assert_eq!(prohibited.results[0].amount, 3);
        assert_eq!(prohibited.results[0].applied[0].prevented, 0);
    }

    #[test]
    fn dynamic_modifier_honors_combat_source_and_application_group() {
        let [alice, bob] = [SeatId(0), SeatId(1)];
        let src_a = ObjectRef {
            id: ObjectId(30),
            incarnation: 1,
        };
        let src_b = ObjectRef {
            id: ObjectId(31),
            incarnation: 1,
        };
        let basis = DamageBasis {
            apnap: vec![alice, bob],
            life: vec![],
            objects: vec![],
            modifiers: ModifierState {
                active: vec![
                    DamageModifier {
                        id: ModifierId(1),
                        spec: NewDamageModifier {
                            scope: DamageScope::Any,
                            effect: DamageModifierEffect::Add { amount: 2 },
                            label: "Combat src_a group".into(),
                            expires_after_turn: None,
                            combat: Some(true),
                            application_group: Some("dyn-group".into()),
                            source: Some(src_a),
                            scope_filter: None,
                            aftermath_token: None,
                        },
                    },
                    DamageModifier {
                        id: ModifierId(2),
                        spec: NewDamageModifier {
                            scope: DamageScope::Any,
                            effect: DamageModifierEffect::Add { amount: 5 },
                            label: "Duplicate group".into(),
                            expires_after_turn: None,
                            combat: Some(true),
                            application_group: Some("dyn-group".into()),
                            source: Some(src_a),
                            scope_filter: None,
                            aftermath_token: None,
                        },
                    },
                ],
                last_modifier: 2,
                ..Default::default()
            },
            catalog_modifiers: vec![],
            combat_sources: vec![],
            source_creatures: vec![],
            protected_players: Vec::new(),
            protection_sources: vec![],
            prevention_prohibitions: vec![],
            scoped_prevention_prohibitions: vec![],
            scope_objects: vec![],
            counter_removal_specs: vec![],
        };
        let make = |object, combat| DamageProposal {
            source: DamageSource {
                object: Some(object),
                controller: alice,
                keywords: DamageKeywords::default(),
                colors: SourceColors::default(),
                protection_creature: None,
            },
            target: DamageTarget::Player(bob),
            amount: 1,
            combat,
        };

        // Non-combat or different source must not match.
        let DamageProgress::Complete(noncombat) =
            run(vec![make(src_a, false)], basis.clone(), &[]).unwrap()
        else {
            panic!("noncombat damage skips combat-only modifier");
        };
        assert_eq!(noncombat.results[0].amount, 1);

        let DamageProgress::Complete(other_src) =
            run(vec![make(src_b, true)], basis.clone(), &[]).unwrap()
        else {
            panic!("other source skips source-scoped modifier");
        };
        assert_eq!(other_src.results[0].amount, 1);

        // Matching combat damage from src_a applies only one member of dyn-group.
        let DamageProgress::Awaiting(wait) =
            run(vec![make(src_a, true)], basis.clone(), &[]).unwrap()
        else {
            panic!("bob chooses between members of the application group");
        };
        let first = wait
            .choice
            .alternatives
            .iter()
            .find(|opt| opt.label == "Combat src_a group")
            .unwrap()
            .selection;
        let DamageProgress::Complete(draft) =
            run(vec![make(src_a, true)], basis, &[first]).unwrap()
        else {
            panic!("second member of the same application group must not apply");
        };
        assert_eq!(draft.results[0].amount, 3);
        assert_eq!(draft.results[0].applied.len(), 1);
    }

    #[test]
    fn combat_only_prevention_ignores_noncombat_damage() {
        let [alice, bob] = [SeatId(0), SeatId(1)];
        let basis = DamageBasis {
            apnap: vec![alice, bob],
            life: vec![],
            objects: vec![],
            modifiers: ModifierState {
                active: vec![DamageModifier {
                    id: ModifierId(1),
                    spec: NewDamageModifier {
                        scope: DamageScope::Any,
                        effect: DamageModifierEffect::Prevent {
                            amount: PreventionAmount::All,
                            aftermath: None,
                        },
                        label: "Fog".into(),
                        expires_after_turn: Some(1),
                        combat: Some(true),
                        application_group: None,
                        source: None,
                        scope_filter: None,
                        aftermath_token: None,
                    },
                }],
                last_modifier: 1,
                ..Default::default()
            },
            catalog_modifiers: vec![],
            combat_sources: vec![],
            source_creatures: vec![],
            protected_players: Vec::new(),
            protection_sources: vec![],
            prevention_prohibitions: vec![],
            scoped_prevention_prohibitions: vec![],
            scope_objects: vec![],
            counter_removal_specs: vec![],
        };
        let make = |combat| DamageProposal {
            source: DamageSource {
                object: None,
                controller: alice,
                keywords: DamageKeywords::default(),
                colors: SourceColors::default(),
                protection_creature: None,
            },
            target: DamageTarget::Player(bob),
            amount: 5,
            combat,
        };

        let DamageProgress::Complete(combat_draft) =
            run(vec![make(true)], basis.clone(), &[]).unwrap()
        else {
            panic!("single combat-only shield resolves deterministically");
        };
        assert_eq!(combat_draft.results[0].amount, 0);
        assert_eq!(combat_draft.results[0].applied[0].prevented, 5);

        let DamageProgress::Complete(noncombat_draft) =
            run(vec![make(false)], basis, &[]).unwrap()
        else {
            panic!("noncombat damage skips combat-only shield");
        };
        assert_eq!(noncombat_draft.results[0].amount, 5);
        assert!(noncombat_draft.results[0].applied.is_empty());
    }

    #[test]
    fn prevention_application_group_dedups_even_after_first_shield_is_spent() {
        let [alice, bob] = [SeatId(0), SeatId(1)];
        let first_shield = DamageModifier {
            id: ModifierId(1),
            spec: NewDamageModifier {
                scope: DamageScope::Any,
                effect: DamageModifierEffect::Prevent {
                    amount: PreventionAmount::NextInstance { limit: Some(2) },
                    aftermath: None,
                },
                label: "Group shield A".into(),
                expires_after_turn: Some(1),
                combat: Some(true),
                application_group: Some("stack:1".into()),
                source: None,
                scope_filter: None,
                aftermath_token: None,
            },
        };
        let second_shield = DamageModifier {
            id: ModifierId(2),
            spec: NewDamageModifier {
                scope: DamageScope::Any,
                effect: DamageModifierEffect::Prevent {
                    amount: PreventionAmount::NextInstance { limit: Some(2) },
                    aftermath: None,
                },
                label: "Group shield B".into(),
                expires_after_turn: Some(1),
                combat: Some(true),
                application_group: Some("stack:1".into()),
                source: None,
                scope_filter: None,
                aftermath_token: None,
            },
        };
        let basis = DamageBasis {
            apnap: vec![alice, bob],
            life: vec![],
            objects: vec![],
            modifiers: ModifierState {
                active: vec![first_shield.clone(), second_shield.clone()],
                last_modifier: 2,
                ..Default::default()
            },
            catalog_modifiers: vec![],
            combat_sources: vec![],
            source_creatures: vec![],
            protected_players: Vec::new(),
            protection_sources: vec![],
            prevention_prohibitions: vec![],
            scoped_prevention_prohibitions: vec![],
            scope_objects: vec![],
            counter_removal_specs: vec![],
        };
        let proposal = DamageProposal {
            source: DamageSource {
                object: None,
                controller: alice,
                keywords: DamageKeywords::default(),
                colors: SourceColors::default(),
                protection_creature: None,
            },
            target: DamageTarget::Player(bob),
            amount: 5,
            combat: true,
        };

        let DamageProgress::Awaiting(wait) = run(vec![proposal], basis.clone(), &[]).unwrap()
        else {
            panic!("bob chooses which paired shield applies first");
        };
        let pick_a = wait
            .choice
            .alternatives
            .iter()
            .find(|opt| opt.label == "Group shield A")
            .unwrap()
            .selection;
        let DamageProgress::Complete(draft) = run(vec![proposal], basis, &[pick_a]).unwrap() else {
            panic!("spent shield in same application_group must still block paired shield");
        };
        assert_eq!(draft.results[0].amount, 3);
        assert_eq!(draft.results[0].applied.len(), 1);
        assert_eq!(draft.results[0].applied[0].prevented, 2);
        assert_eq!(draft.modifiers, vec![second_shield]);

        let mut empty_group = first_shield.spec;
        empty_group.application_group = Some("   ".into());
        assert!(empty_group.validate().is_err());
    }

    #[test]
    fn legacy_new_damage_modifier_defaults_optional_fields_to_none() {
        let legacy = serde_json::json!({
            "scope": { "kind": "any" },
            "effect": { "kind": "prevent", "amount": { "kind": "all" }, "aftermath": null },
            "label": "Legacy shield",
            "expires_after_turn": 1
        });
        let spec: NewDamageModifier = serde_json::from_value(legacy).unwrap();
        assert_eq!(spec.combat, None);
        assert_eq!(spec.application_group, None);
        assert_eq!(spec.source, None);
        assert!(spec.validate().is_ok());

        let roundtrip = serde_json::to_value(&spec).unwrap();
        let object = roundtrip.as_object().unwrap();
        assert!(!object.contains_key("combat"));
        assert!(!object.contains_key("application_group"));
        assert!(!object.contains_key("source"));

        let [alice, bob] = [SeatId(0), SeatId(1)];
        let basis = DamageBasis {
            apnap: vec![alice, bob],
            life: vec![],
            objects: vec![],
            modifiers: ModifierState {
                active: vec![
                    DamageModifier {
                        id: ModifierId(1),
                        spec,
                    },
                    DamageModifier {
                        id: ModifierId(2),
                        spec: NewDamageModifier {
                            scope: DamageScope::Any,
                            effect: DamageModifierEffect::Add { amount: 2 },
                            label: "Legacy add".into(),
                            expires_after_turn: None,
                            combat: None,
                            application_group: None,
                            source: None,
                            scope_filter: None,
                            aftermath_token: None,
                        },
                    },
                ],
                last_modifier: 2,
                ..Default::default()
            },
            catalog_modifiers: vec![],
            combat_sources: vec![],
            source_creatures: vec![],
            protected_players: Vec::new(),
            protection_sources: vec![],
            prevention_prohibitions: vec![],
            scoped_prevention_prohibitions: vec![],
            scope_objects: vec![],
            counter_removal_specs: vec![],
        };
        let make = |combat| DamageProposal {
            source: DamageSource {
                object: None,
                controller: alice,
                keywords: DamageKeywords::default(),
                colors: SourceColors::default(),
                protection_creature: None,
            },
            target: DamageTarget::Player(bob),
            amount: 4,
            combat,
        };

        for combat in [true, false] {
            let DamageProgress::Awaiting(wait) =
                run(vec![make(combat)], basis.clone(), &[]).unwrap()
            else {
                panic!("none-group modifiers must both apply to combat={combat}");
            };
            let pick_add = wait
                .choice
                .alternatives
                .iter()
                .find(|opt| opt.label == "Legacy add")
                .unwrap()
                .selection;
            let DamageProgress::Complete(draft) =
                run(vec![make(combat)], basis.clone(), &[pick_add]).unwrap()
            else {
                panic!("second modifier with application_group=None must still apply");
            };
            assert_eq!(draft.results[0].applied.len(), 2);
            assert_eq!(draft.results[0].amount, 0);
        }
    }

    #[test]
    fn counter_removal_batch_removes_one_counter_per_applied_prevention_effect() {
        let p0 = SeatId(0);
        let p1 = SeatId(1);
        let phantom = ObjectRef {
            id: ObjectId(42),
            incarnation: 1,
        };
        let mod_id = ModifierId(77);
        let make_modifier = || DamageModifier {
            id: mod_id,
            spec: NewDamageModifier {
                scope: DamageScope::Target(DamageTarget::Object(phantom)),
                effect: DamageModifierEffect::Prevent {
                    amount: PreventionAmount::All,
                    aftermath: None,
                },
                label: "Phantom prevent and remove +1/+1 counter".into(),
                expires_after_turn: None,
                combat: None,
                application_group: None,
                source: None,
                scope_filter: None,
                aftermath_token: None,
            },
        };
        let make_row = |id, prevented, prohibited| DamageRow {
            id: EventId(id),
            parent: None,
            proposal: DamageProposal {
                source: DamageSource {
                    object: None,
                    controller: p1,
                    keywords: DamageKeywords {
                        prevention_prohibited: prohibited,
                        ..DamageKeywords::default()
                    },
                    colors: SourceColors::default(),
                    protection_creature: None,
                },
                target: DamageTarget::Object(phantom),
                amount: 0,
                combat: true,
            },
            original_prevention_prohibited: prohibited,
            current: DamageTarget::Object(phantom),
            amount: 0,
            applied: vec![Application {
                modifier: mod_id,
                previous_target: DamageTarget::Object(phantom),
                new_target: DamageTarget::Object(phantom),
                previous_amount: 3,
                new_amount: 3 - prevented,
                prevented,
                aftermath: None,
                spends_shield_counter: false,
                removes_named_counter: false,
            }],
        };

        let basis = DamageBasis {
            apnap: vec![p0, p1],
            life: vec![(p0, 20), (p1, 20)],
            objects: vec![],
            modifiers: ModifierState::default(),
            catalog_modifiers: vec![],
            combat_sources: vec![],
            source_creatures: vec![],
            protected_players: Vec::new(),
            protection_sources: vec![],
            prevention_prohibitions: vec![],
            scoped_prevention_prohibitions: vec![],
            scope_objects: vec![],
            counter_removal_specs: vec![(
                mod_id,
                CounterRemovalSpec {
                    subject: phantom,
                    counter_name: "+1/+1".into(),
                    require_counter: true,
                    remaining: 2,
                },
            )],
        };

        let mut batch = CounterRemovalBatch::from_basis(&basis);
        let mut active = vec![make_modifier()];

        // Prohibited cohort (prevented == 0): must NOT remove a counter.
        let mut prohibited_rows = vec![make_row(1, 0, true)];
        batch.charge(&mut prohibited_rows, &mut active).unwrap();
        assert!(!prohibited_rows[0].applied[0].removes_named_counter);
        assert_eq!(batch.specs[&mod_id].remaining, 2);
        assert_eq!(active.len(), 1);

        // First simultaneous cohort with two damage rows: only ONE counter removed.
        let mut cohort_1 = vec![make_row(2, 3, false), make_row(3, 3, false)];
        batch.charge(&mut cohort_1, &mut active).unwrap();
        let charged_count = cohort_1
            .iter()
            .flat_map(|r| &r.applied)
            .filter(|a| a.removes_named_counter)
            .count();
        assert_eq!(charged_count, 1);
        assert_eq!(batch.specs[&mod_id].remaining, 1);
        assert_eq!(active.len(), 1);

        // Second cohort removes the last counter and exhausts the modifier.
        let mut cohort_2 = vec![make_row(4, 3, false)];
        batch.charge(&mut cohort_2, &mut active).unwrap();
        assert!(cohort_2[0].applied[0].removes_named_counter);
        assert_eq!(batch.specs[&mod_id].remaining, 0);
        assert!(active.is_empty());
    }

    #[test]
    fn damage_capture_wires_prevent_and_remove_counter_and_redirect_to_source() {
        use crate::game::artifacts::damage_rules::DamageRecipientPredicate;
        use crate::game::artifacts::{
            AbilityDefinition, AbilityKind, CardDefinition, DamageRule,
            ObjectPredicate, fixture_ability, fixture_card_provenance, fixture_catalog_v6,
        };
        use crate::game::combat::AttackAssignment;
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        let make_creature = |id: &str, name: &str, mut extra_abilities: Vec<AbilityDefinition>| {
            let mut abilities = vec![fixture_ability(
                format!("{id}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )];
            abilities.append(&mut extra_abilities);
            CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                id: id.into(),
                name: name.into(),
                card_types: vec![CardType::Creature],
                legendary: false,
                basic: false,
                snow: false,
                world: false,
                token: false,
                subtypes: Vec::new(),
                power: Some(2),
                toughness: Some(2),
                keywords: Vec::new(),
                colors: Vec::new(),
                color_identity: Vec::new(),
                mana_cost: Some(crate::game::artifacts::ManaCost {
                    generic: 2,
                    colored: [0; 6],
                }),
                aura_enchant: None,
                abilities,
                source: fixture_card_provenance(),
                saga_final_chapter: None,
            }
        };

        let [alice, bob] = [SeatId(0), SeatId(1)];
        let phantom_id = "00000000-0000-0000-0000-000000000301";
        let redirector_id = "00000000-0000-0000-0000-000000000302";
        let attacker_id = "00000000-0000-0000-0000-000000000303";

        let phantom_def = make_creature(
            phantom_id,
            "Phantom E2E",
            vec![fixture_ability(
                format!("{phantom_id}:static"),
                AbilityKind::DamageRule {
                    rule: DamageRule::PreventAndRemoveCounter {
                        source: ObjectPredicate::default(),
                        recipient: DamageRecipientPredicate::SelfSource,
                        combat: None,
                        counter_name: "+1/+1".into(),
                        amount: None,
                        require_counter: true,
                    },
                },
                Vec::new(),
                Vec::new(),
            )],
        );
        let redirector_def = make_creature(
            redirector_id,
            "Redirector E2E",
            vec![fixture_ability(
                format!("{redirector_id}:static"),
                AbilityKind::DamageRule {
                    rule: DamageRule::RedirectToSource {
                        source: ObjectPredicate {
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                        recipient: DamageRecipientPredicate::Controller,
                        combat: Some(true),
                        redirector_untapped: true,
                        source_unblocked: true,
                    },
                },
                Vec::new(),
                Vec::new(),
            )],
        );
        let attacker_def = make_creature(attacker_id, "Attacker E2E", Vec::new());
        let catalog = fixture_catalog_v6(vec![phantom_def, redirector_def, attacker_def]).unwrap();

        let make_card = |def_id: &str, seat: SeatId| FixtureCard {
            definition: def_id.into(),
            owner: seat,
            controller: seat,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "damage-mod-hook-e2e".into(),
                seed: 1,
                first_player: alice,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "Alice".into(),
                        life: 20,
                    },
                    FixturePlayer {
                        label: "Bob".into(),
                        life: 20,
                    },
                ],
                cards: vec![
                    make_card(phantom_id, alice),
                    make_card(redirector_id, alice),
                    make_card(attacker_id, bob),
                ],
            },
        )
        .unwrap();

        let phantom = state
            .battlefield()
            .find(|card| card.definition == phantom_id)
            .unwrap()
            .reference();
        let redirector = state
            .battlefield()
            .find(|card| card.definition == redirector_id)
            .unwrap()
            .reference();
        let attacker = state
            .battlefield()
            .find(|card| card.definition == attacker_id)
            .unwrap()
            .reference();
        let src = DamageSource {
            object: Some(attacker),
            controller: bob,
            keywords: DamageKeywords::default(),
            colors: SourceColors::default(),
            protection_creature: Some(true),
        };

        // 1. PreventAndRemoveCounter end-to-end through prepare_damage_with_catalog.
        state
            .object_mut(phantom)
            .unwrap()
            .counters
            .insert("+1/+1".into(), 2);
        let phantom_progress = prepare_damage_with_catalog(
            &state,
            &catalog,
            vec![DamageProposal {
                source: src,
                target: DamageTarget::Object(phantom),
                amount: 4,
                combat: true,
            }],
        )
        .unwrap();
        let DamageProgress::Complete(phantom_draft) = phantom_progress else {
            panic!("expected single PreventAndRemoveCounter modifier to complete");
        };
        assert_eq!(phantom_draft.basis.counter_removal_specs.len(), 1);
        assert_eq!(phantom_draft.basis.counter_removal_specs[0].1.subject, phantom);
        assert_eq!(phantom_draft.basis.counter_removal_specs[0].1.remaining, 2);
        assert_eq!(phantom_draft.results[0].amount, 0);
        assert!(
            phantom_draft.results[0]
                .applied
                .iter()
                .any(|app| app.prevented == 4 && app.removes_named_counter)
        );

        // 2. RedirectToSource to an untargeted provider captures its ObjectFacts and redirects.
        let assignment = AttackAssignment {
            attacker,
            defender: alice,
            permanent: None,
        };
        state.combat = serde_json::from_value(serde_json::json!({
            "attacking_player": bob,
            "declaration": null,
            "attackers_declared": true,
            "had_attackers": true,
            "blockers_declared": [alice],
            "attacks": [{ "assignment": assignment, "was_blocked": false }],
            "blocks": [],
            "ordinary_second_damage": [],
            "damage": null,
        }))
        .unwrap();
        let redirect_progress = prepare_damage_with_catalog(
            &state,
            &catalog,
            vec![DamageProposal {
                source: src,
                target: DamageTarget::Player(alice),
                amount: 3,
                combat: true,
            }],
        )
        .unwrap();
        let DamageProgress::Complete(redirect_draft) = redirect_progress else {
            panic!("expected single RedirectToSource modifier to complete");
        };
        assert!(
            redirect_draft
                .basis
                .objects
                .iter()
                .any(|facts| facts.object == redirector && facts.controller == alice)
        );
        assert_eq!(redirect_draft.results[0].current, DamageTarget::Object(redirector));
        assert_eq!(redirect_draft.results[0].amount, 3);
    }

    #[test]
    fn commit_damage_records_positive_object_damage_pairs() {
        use crate::game::artifacts::{
            AbilityKind, CardDefinition, fixture_ability, fixture_card_provenance,
            fixture_catalog_v6,
        };
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        let make_creature = |id: &str, name: &str| CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: Some(2),
            toughness: Some(3),
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(crate::game::artifacts::ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{id}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
            source: fixture_card_provenance(),
            saga_final_chapter: None,
        };

        let [alice, bob] = [SeatId(0), SeatId(1)];
        let source_id = "00000000-0000-0000-0000-000000000401";
        let target_id = "00000000-0000-0000-0000-000000000402";
        let catalog = fixture_catalog_v6(vec![
            make_creature(source_id, "Vampire"),
            make_creature(target_id, "Victim"),
        ])
        .unwrap();
        let make_card = |def_id: &str, seat: SeatId| FixtureCard {
            definition: def_id.into(),
            owner: seat,
            controller: seat,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "damage-pairs-commit".into(),
                seed: 1,
                first_player: alice,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "Alice".into(),
                        life: 20,
                    },
                    FixturePlayer {
                        label: "Bob".into(),
                        life: 20,
                    },
                ],
                cards: vec![make_card(source_id, alice), make_card(target_id, bob)],
            },
        )
        .unwrap();

        let source_ref = state
            .battlefield()
            .find(|card| card.definition == source_id)
            .unwrap()
            .reference();
        let target_ref = state
            .battlefield()
            .find(|card| card.definition == target_id)
            .unwrap()
            .reference();
        let object_source = DamageSource {
            object: Some(source_ref),
            controller: alice,
            keywords: DamageKeywords::default(),
            colors: SourceColors::default(),
            protection_creature: Some(true),
        };
        let anonymous_source = DamageSource {
            object: None,
            controller: alice,
            keywords: DamageKeywords::default(),
            colors: SourceColors::default(),
            protection_creature: None,
        };

        // Zero damage, anonymous source damage, and player damage are not recorded.
        let ignored = prepare_damage_with_catalog(
            &state,
            &catalog,
            vec![
                DamageProposal {
                    source: object_source,
                    target: DamageTarget::Object(target_ref),
                    amount: 0,
                    combat: false,
                },
                DamageProposal {
                    source: anonymous_source,
                    target: DamageTarget::Object(target_ref),
                    amount: 1,
                    combat: false,
                },
                DamageProposal {
                    source: object_source,
                    target: DamageTarget::Player(bob),
                    amount: 1,
                    combat: false,
                },
            ],
        )
        .unwrap();
        let DamageProgress::Complete(ignored_draft) = ignored else {
            panic!("expected ignored damage batch to complete");
        };
        commit_damage_with_catalog(&mut state, &catalog, ignored_draft).unwrap();
        assert!(state.damage_pairs_this_turn.is_empty());

        // Positive damage from an object source to a permanent records the exact pair.
        let hit = prepare_damage_with_catalog(
            &state,
            &catalog,
            vec![DamageProposal {
                source: object_source,
                target: DamageTarget::Object(target_ref),
                amount: 1,
                combat: false,
            }],
        )
        .unwrap();
        let DamageProgress::Complete(hit_draft) = hit else {
            panic!("expected object damage batch to complete");
        };
        commit_damage_with_catalog(&mut state, &catalog, hit_draft).unwrap();
        assert_eq!(state.damage_pairs_this_turn, vec![(source_ref, target_ref)]);
    }
}

fn damage_source_is_creature(proposal: &DamageProposal, basis: &DamageBasis) -> bool {
    proposal.source.protection_creature.unwrap_or_else(|| {
        proposal.source.object.is_some_and(|object| {
            basis.source_creatures.contains(&object)
                || basis
                    .combat_sources
                    .iter()
                    .any(|(source, facts)| *source == object && facts.creature)
                || basis
                    .protection_sources
                    .iter()
                    .any(|(source, facts)| {
                        *source == object && facts.card_types.contains(&CardType::Creature)
                    })
        })
    })
}

fn reflected_proposals(
    rows: &[DamageRow],
    basis: &DamageBasis,
) -> Vec<((EventId, ModifierId), DamageProposal)> {
    let mut reflected = Vec::new();
    for row in rows {
        for application in &row.applied {
            if application.prevented == 0 {
                continue;
            }
            match application.aftermath {
                Some(PreventionAftermath::Reflect { source, target }) => {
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
                Some(PreventionAftermath::ReflectToSourceController { source }) => {
                    reflected.push(((row.id, application.modifier), DamageProposal {
                        source, target: DamageTarget::Player(row.proposal.source.controller),
                        amount: application.prevented, combat: false,
                    }));
                }
                Some(PreventionAftermath::ReflectToSourceCreatureOrController {
                    source,
                    per_damage,
                }) => {
                    if let Some(amount) = application.prevented.checked_mul(per_damage)
                        && amount > 0
                    {
                        let target = if let Some(object) = row.proposal.source.object
                            && damage_source_is_creature(&row.proposal, basis)
                        {
                            DamageTarget::Object(object)
                        } else {
                            DamageTarget::Player(row.proposal.source.controller)
                        };
                        reflected.push((
                            (row.id, application.modifier),
                            DamageProposal {
                                source,
                                target,
                                amount,
                                combat: false,
                            },
                        ));
                    }
                }
                _ => {}
            }
        }
    }
    reflected
}

fn seal_damage_row(
    id: EventId,
    parent: Option<(EventId, ModifierId)>,
    mut proposal: DamageProposal,
    basis: &DamageBasis,
) -> DamageRow {
    let original_prevention_prohibited = proposal.source.keywords.prevention_prohibited;
    if basis.modifiers.prevention_prohibited_turn.is_some() {
        proposal.source.keywords.prevention_prohibited = true;
    }
    if !basis.prevention_prohibitions.is_empty()
        || !basis.scoped_prevention_prohibitions.is_empty()
    {
        let source_is_creature = damage_source_is_creature(&proposal, basis);
        modifiers::apply_prevention_prohibitions(
            &mut proposal,
            source_is_creature,
            &basis.prevention_prohibitions,
        );
        modifiers::apply_scoped_prevention_prohibitions(
            &mut proposal,
            source_is_creature,
            &basis.scoped_prevention_prohibitions,
        );
    }
    DamageRow::new(id, parent, proposal, original_prevention_prohibited)
}

fn run(
    proposals: Vec<DamageProposal>,
    basis: DamageBasis,
    selections: &[ReplacementSelection],
) -> Result<DamageProgress, EventError> {
    let mut modifiers = basis.collect_modifiers();
    let mut shields = CounterShieldBatch::from_basis(&basis);
    let mut counter_removals = CounterRemovalBatch::from_basis(&basis);
    let mut results = proposals
        .iter()
        .copied()
        .zip(1..)
        .filter(|(proposal, _)| proposal.amount > 0)
        .map(|(proposal, id)| seal_damage_row(EventId(id), None, proposal, &basis))
        .collect::<Vec<_>>();
    let mut chosen = selections.iter().copied();
    let mut start = 0;
    let mut reflections = VecDeque::new();
    // A reflected child must not reuse an original ordinal after an initial
    // zero slot has been removed from the actual event projection.
    let mut last_id = u64::try_from(proposals.len())
        .map_err(|_| EventError::Invalid("too many damage proposals"))?;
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
            apply_selection(&mut results, start, &mut last_id, &mut modifiers, selection)?;
        }
        shields.charge(&mut results[start..], &mut modifiers)?;
        counter_removals.charge(&mut results[start..], &mut modifiers)?;
        reflections.extend(reflected_proposals(&results[start..], &basis));
        let next = std::iter::from_fn(|| reflections.pop_front())
            .find(|(_, proposal)| basis.chooser(proposal.target).is_ok());
        let Some((parent, proposal)) = next else {
            break;
        };
        basis.validate_proposal(&proposal)?;
        start = results.len();
        last_id = last_id
            .checked_add(1)
            .ok_or(EventError::Invalid("too many damage events"))?;
        results.push(seal_damage_row(EventId(last_id), Some(parent), proposal, &basis));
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
        modifiers: modifiers
            .into_iter()
            .filter(|modifier| modifier.id.0 < modifiers::CATALOG_MODIFIER_ID)
            .collect(),
    }))
}

/// Prepare a catalog-bound damage draft before any effects or results commit.
pub fn prepare_damage_with_catalog(
    state: &State,
    catalog: &Catalog,
    proposals: Vec<DamageProposal>,
) -> Result<DamageProgress, EventError> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("events.damage_prepare");
    let basis = DamageBasis::capture(state, catalog, &proposals)?;
    run(proposals, basis, &[])
}

pub fn validate_damage_continuation_with_catalog(
    state: &State,
    catalog: &Catalog,
    suspended: &DamageContinuation,
) -> Result<(), EventError> {
    let basis = DamageBasis::capture(state, catalog, &suspended.proposals)?;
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

pub fn resume_damage_with_catalog(
    state: &State,
    catalog: &Catalog,
    mut suspended: DamageContinuation,
    selection: ReplacementSelection,
) -> Result<DamageProgress, EventError> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("events.damage_resume");
    validate_damage_continuation_with_catalog(state, catalog, &suspended)?;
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

struct DamageCounterEvent {
    counter: CounterKind,
    amount: u32,
    placed: bool,
}

#[derive(Default)]
struct CommitPlan {
    life: BTreeMap<SeatId, i64>,
    damage_life_loss: BTreeMap<EventId, u32>,
    life_gain_blocked: BTreeSet<SeatId>,
    poison: BTreeMap<SeatId, u32>,
    marks: BTreeMap<ObjectRef, (u32, bool)>,
    counter_updates: Vec<CounterAmountUpdate>,
    counter_events: BTreeMap<EventId, Vec<DamageCounterEvent>>,
    commander: BTreeMap<(SeatId, CommanderDesignationId), u32>,
}

#[allow(clippy::too_many_arguments)]
fn stage_damage_counter(
    state: &State,
    running: &mut BTreeMap<(ObjectRef, &'static str), u32>,
    updates: &mut Vec<CounterAmountUpdate>,
    events: &mut BTreeMap<EventId, Vec<DamageCounterEvent>>,
    object: ObjectRef,
    counter: CounterKind,
    row_id: EventId,
    amount: u32,
    placed: bool,
) -> Result<(), EventError> {
    let name = counter.name();
    let before = match running.entry((object, name)) {
        std::collections::btree_map::Entry::Occupied(entry) => *entry.get(),
        std::collections::btree_map::Entry::Vacant(entry) => {
            let current = state
                .object(object)?
                .counters
                .get(name)
                .copied()
                .unwrap_or_default();
            *entry.insert(current)
        }
    };
    let after = if placed {
        before
            .checked_add(amount)
            .ok_or(EventError::Invalid("damage counter placement overflow"))?
    } else {
        before.saturating_sub(amount)
    };
    if after == before {
        return Ok(());
    }
    running.insert((object, name), after);
    let actual = if placed {
        after - before
    } else {
        before - after
    };
    updates.push(CounterAmountUpdate {
        object,
        counter,
        before,
        after,
    });
    events.entry(row_id).or_default().push(DamageCounterEvent {
        counter,
        amount: actual,
        placed,
    });
    Ok(())
}

impl CommitPlan {
    fn build(state: &State, catalog: &Catalog, draft: &DamageDraft) -> Result<Self, EventError> {
        let mut plan = Self::default();
        let mut running_counters = BTreeMap::new();
        for result in &draft.results {
            let amount = result.amount;
            let source = result.proposal.source;
            if amount > 0 {
                match result.current {
                    DamageTarget::Player(seat) => {
                        if source.keywords.infect {
                            let total = plan.poison.entry(seat).or_default();
                            *total = total
                                .checked_add(amount)
                                .ok_or(EventError::Invalid("poison counter overflow"))?;
                        } else if !super::life_replacement::is_life_total_locked(state, catalog, seat)? {
                            *plan.life.entry(seat).or_default() -= i64::from(amount);
                            plan.damage_life_loss.insert(result.id, amount);
                        }
                        if result.proposal.combat && source.keywords.toxic > 0 {
                            let total = plan.poison.entry(seat).or_default();
                            *total = total
                                .checked_add(source.keywords.toxic)
                                .ok_or(EventError::Invalid("poison counter overflow"))?;
                        }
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
                        let facts = draft
                            .basis
                            .objects
                            .iter()
                            .find(|facts| facts.object == object)
                            .ok_or(EventError::Invalid(
                                "damage target is not a current battlefield object",
                            ))?;
                        // CR 120.3c: damage dealt to a planeswalker removes loyalty counters.
                        if facts.is_planeswalker {
                            stage_damage_counter(
                                state,
                                &mut running_counters,
                                &mut plan.counter_updates,
                                &mut plan.counter_events,
                                object,
                                CounterKind::Loyalty,
                                result.id,
                                amount,
                                false,
                            )?;
                        }
                        // CR 120.3h: damage dealt to a battle removes defense counters.
                        if facts.is_battle {
                            stage_damage_counter(
                                state,
                                &mut running_counters,
                                &mut plan.counter_updates,
                                &mut plan.counter_events,
                                object,
                                CounterKind::Defense,
                                result.id,
                                amount,
                                false,
                            )?;
                        }
                        // CR 120.3d / 120.3e: creatures receive -1/-1 counters from
                        // infect/wither sources, otherwise marked damage (plus deathtouch).
                        if facts.is_creature || (!facts.is_planeswalker && !facts.is_battle) {
                            if source.keywords.infect || source.keywords.wither {
                                stage_damage_counter(
                                    state,
                                    &mut running_counters,
                                    &mut plan.counter_updates,
                                    &mut plan.counter_events,
                                    object,
                                    CounterKind::MinusOneMinusOne,
                                    result.id,
                                    amount,
                                    true,
                                )?;
                            } else {
                                let (marked, deathtouch) = plan.marks.entry(object).or_default();
                                *marked = marked
                                    .checked_add(amount)
                                    .ok_or(EventError::Invalid("marked damage overflow"))?;
                                *deathtouch |= source.keywords.deathtouch;
                            }
                        }
                    }
                }
                if source.keywords.lifelink {
                    if super::life_replacement::is_life_gain_prohibited(
                        state,
                        catalog,
                        source.controller,
                    )? {
                        plan.life_gain_blocked.insert(source.controller);
                    } else {
                        *plan.life.entry(source.controller).or_default() += i64::from(amount);
                    }
                }
            }
            for application in &result.applied {
                if let Some(PreventionAftermath::GainLife { seat }) = application.aftermath {
                    if state.player(seat)?.in_game {
                        if super::life_replacement::is_life_gain_prohibited(
                            state, catalog, seat,
                        )? {
                            plan.life_gain_blocked.insert(seat);
                        } else {
                            *plan.life.entry(seat).or_default() +=
                                i64::from(application.prevented);
                        }
                    }
                }
            }
        }
        plan.cap_controller_damage_life_loss(state, catalog, &draft.results)?;
        for (&seat, &delta) in &plan.life {
            i32::try_from(delta).map_err(|_| EventError::Invalid("damage life change overflow"))?;
            i32::try_from(i64::from(state.player(seat)?.life) + delta)
                .map_err(|_| EventError::Invalid("damage life result overflow"))?;
        }
        for (&seat, &amount) in &plan.poison {
            state
                .player(seat)?
                .poison
                .checked_add(amount)
                .ok_or(EventError::Invalid("poison counter overflow"))?;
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

    fn cap_controller_damage_life_loss(
        &mut self,
        state: &State,
        catalog: &Catalog,
        rows: &[DamageRow],
    ) -> Result<(), EventError> {
        for (&seat, delta) in &mut self.life {
            let before = i64::from(state.player(seat)?.life);
            let mut excess = 1 - (before + *delta);
            if before < 1 || excess <= 0
                || !super::life_replacement::has_controller_damage_life_floor(state, catalog, seat)?
            {
                continue;
            }
            // Keep the earlier life-loss results in the committed damage order.
            // The post-damage total includes immediate lifelink and prevention gains.
            for row in rows.iter().rev().filter(|row| row.current == DamageTarget::Player(seat)) {
                if let Some(loss) = self.damage_life_loss.get_mut(&row.id) {
                    let removed = i64::from(*loss).min(excess);
                    *loss -= removed as u32;
                    *delta += removed;
                    excess -= removed;
                    if excess == 0 { break; }
                }
            }
        }
        Ok(())
    }

    fn apply(
        self,
        state: &mut State,
    ) -> Result<BTreeMap<EventId, Vec<DamageCounterEvent>>, EventError> {
        for (seat, delta) in self.life {
            if delta != 0 {
                state.add_life(
                    seat,
                    i32::try_from(delta)
                        .map_err(|_| EventError::Invalid("damage life change overflow"))?,
                )?;
            }
        }
        for (seat, amount) in self.poison {
            if amount > 0 {
                state.add_player_counters(
                    seat,
                    &crate::game::state::PlayerCounterName::poison(),
                    amount,
                )?;
            }
        }
        if !self.counter_updates.is_empty() {
            state.commit_ordered_counter_amounts(&self.counter_updates)?;
        }
        for (object, (amount, deathtouch)) in self.marks {
            state.mark_damage(object, amount, deathtouch)?;
        }
        for ((seat, commander), amount) in self.commander {
            state.commander_damage(seat, commander, amount)?;
        }
        Ok(self.counter_events)
    }
}

#[derive(Clone, Copy)]
struct LifelinkGain {
    source: DamageSource,
    amount: u32,
    first: EventId,
    primary_batch: bool,
}

// One source in one simultaneous event yields one gain. The individual
// affected recipients and other sources do not erase that positive result.
fn lifelink_gains(rows: &[DamageRow]) -> Result<Vec<LifelinkGain>, EventError> {
    let mut gains: Vec<LifelinkGain> = Vec::new();
    for row in rows {
        let source = row.proposal.source;
        if row.amount == 0 || !source.keywords.lifelink {
            continue;
        }
        if let Some(gain) = gains.iter_mut().find(|gain| {
            gain.primary_batch
                && row.parent.is_none()
                && source.object.is_some()
                && gain.source == source
        }) {
            gain.amount = gain
                .amount
                .checked_add(row.amount)
                .ok_or(EventError::Invalid("lifelink gain overflow"))?;
        } else {
            gains.push(LifelinkGain {
                source,
                amount: row.amount,
                first: row.id,
                primary_batch: row.parent.is_none(),
            });
        }
    }
    Ok(gains)
}

fn shield_counter_transitions(
    state: &State,
    rows: &[DamageRow],
) -> Result<Vec<CounterAmountUpdate>, EventError> {
    let mut subjects = Vec::new();
    for application in rows
        .iter()
        .flat_map(|row| &row.applied)
        .filter(|row| row.spends_shield_counter)
    {
        let DamageTarget::Object(object) = application.previous_target else {
            return Err(EventError::Invalid(
                "shield counter prevention lacks its permanent",
            ));
        };
        subjects.push(object);
    }
    super::counters::ordered_removal_updates(state, CounterKind::Shield, subjects)
}

/// Commit validated, catalog-bound damage and publish actual results.
pub fn commit_damage_with_catalog(
    state: &mut State,
    catalog: &Catalog,
    draft: DamageDraft,
) -> Result<(), EventError> {
    commit_damage_with_catalog_cause(state, catalog, draft, None)
}

/// Commit damage from a proven announcement or triggered-ability occurrence.
pub fn commit_damage_with_catalog_cause(
    state: &mut State,
    catalog: &Catalog,
    draft: DamageDraft,
    cause: Option<EventId>,
) -> Result<(), EventError> {
    commit_damage_transaction(state, catalog, draft, cause, false).map(drop)
}

pub fn commit_combat_damage(
    state: &mut State,
    catalog: &Catalog,
    draft: DamageDraft,
) -> Result<Vec<EventId>, EventError> {
    if draft.proposals.iter().any(|proposal| !proposal.combat) {
        return Err(EventError::Invalid(
            "combat damage contains a noncombat assignment",
        ));
    }
    commit_damage_transaction(state, catalog, draft, None, true)
}

fn commit_damage_transaction(
    state: &mut State,
    catalog: &Catalog,
    draft: DamageDraft,
    cause: Option<EventId>,
    capture_combat: bool,
) -> Result<Vec<EventId>, EventError> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("events.damage_commit");
    if DamageBasis::capture(state, catalog, &draft.proposals)? != draft.basis {
        return Err(EventError::Invalid("damage draft is stale"));
    }
    if let Some(event) = cause {
        replacement_order::require_nonzero_event(event, "damage occurrence cause is absent")?;
        if event > tail(state) {
            return Err(EventError::Invalid("damage occurrence cause is absent"));
        }
    }
    if draft.results.is_empty() {
        return Ok(Vec::new());
    }
    let shields = shield_counter_transitions(state, &draft.results)?;
    let mut plan = CommitPlan::build(state, catalog, &draft)?;
    let gains = lifelink_gains(&draft.results)?;
    let row_count = draft
        .results
        .iter()
        .try_fold(0_u64, |count, row| {
            let applied = u64::try_from(row.applied.len()).ok()?;
            // Reserve room for damage, life/lifelink, and loyalty/defense/-1/-1 counter receipts.
            count.checked_add(applied.checked_mul(2)?)?.checked_add(6)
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
    state.commit_ordered_counter_amounts(&shields)?;
    let mut named_counter_removals: BTreeMap<(EventId, ModifierId), (ObjectRef, String, u32)> =
        BTreeMap::new();
    for row in &draft.results {
        for application in row
            .applied
            .iter()
            .filter(|app| app.removes_named_counter)
        {
            if let Some((_, spec)) = draft
                .basis
                .counter_removal_specs
                .iter()
                .find(|(id, _)| *id == application.modifier)
            {
                let removed =
                    state.remove_counters_of_name(spec.subject, &spec.counter_name, 1)?;
                if removed > 0 {
                    named_counter_removals.insert(
                        (row.id, application.modifier),
                        (spec.subject, spec.counter_name.clone(), removed),
                    );
                }
            }
        }
    }
    let damage_life_loss = std::mem::take(&mut plan.damage_life_loss);
    let life_gain_blocked = std::mem::take(&mut plan.life_gain_blocked);
    let mut counter_events = plan.apply(state)?;
    state.events.damage.active = draft.modifiers;
    state.events.damage.last_committed = committed;
    let mut causes = BTreeMap::new();
    let mut damage_events = BTreeMap::new();
    let mut combat_hits = Vec::new();
    let mut pending_aftermaths: Vec<PendingDamageAftermath> = Vec::new();
    let modifier_effects: BTreeMap<ModifierId, DamageModifierEffect> = draft
        .basis
        .catalog_modifiers
        .iter()
        .map(|entry| (entry.modifier.id, entry.modifier.spec.effect))
        .chain(
            draft
                .basis
                .modifiers
                .active
                .iter()
                .map(|entry| (entry.id, entry.spec.effect)),
        )
        .collect();
    let modifier_aftermath_tokens: BTreeMap<ModifierId, CardId> = draft
        .basis
        .modifiers
        .active
        .iter()
        .filter_map(|entry| {
            entry
                .spec
                .aftermath_token
                .as_ref()
                .map(|token| (entry.id, token.clone()))
        })
        .collect();
    for row in draft.results {
        let equipment = if row.amount > 0
            && row.proposal.combat
            && matches!(row.current, DamageTarget::Player(_))
        {
            if let Some(wearer) = row.proposal.source.object {
                occurrences::attached_equipment_observers(state, catalog, wearer)?
            } else {
                Vec::new()
            }
        } else {
            Vec::new()
        };
        let combat_source = if capture_combat && super::has_event_time(state) && row.proposal.combat {
            let object = row.proposal.source.object.ok_or(EventError::Invalid("combat damage lacks its actual source"))?;
            Some(draft.basis.combat_sources.iter().find(|(source, _)| *source == object)
                .map(|(_, facts)| facts.clone())
                .ok_or(EventError::Invalid("combat damage lacks its checked source characteristics"))?)
        } else {
            None
        };
        let kind = EventKind::Damage {
            source: row.proposal.source,
            target: row.current,
            attempted: row.proposal.amount,
            dealt: row.amount,
            combat: row.proposal.combat,
            assigned_target: super::has_event_time(state).then_some(row.proposal.target),
            combat_source,
            affected: Some(draft.basis.chooser(row.current)?),
            equipment,
        };
        let root = if let Some(parent) = row.parent {
            let cause = causes
                .get(&parent)
                .or_else(|| damage_events.get(&parent.0))
                .copied()
                .ok_or(EventError::Invalid(
                    "reflected damage lost its prevention receipt",
                ))?;
            emit_caused(state, cause, kind)?
        } else if let Some(cause) = cause {
            emit_caused(state, cause, kind)?
        } else {
            emit(state, kind)?
        };
        if catalog.schema_version() >= 6 && row.amount > 0 && row.proposal.combat
            && matches!(row.current, DamageTarget::Player(_))
            && row.proposal.source.protection_creature == Some(true)
            && let Some(creature) = row.proposal.source.object
        {
            let mut providers = Vec::new();
            for &provider in &state.object(creature)?.attachments {
                let card = state.object(provider)?;
                let observes = !card.face_down && catalog.card(&card.definition).is_some_and(|definition| {
                    definition.abilities.iter().any(|ability| matches!(&ability.kind,
                        crate::game::artifacts::AbilityKind::Triggered {
                            event: crate::game::artifacts::TriggerEvent::DamageDealtFiltered { filter, .. }
                        } if *filter == crate::game::artifacts::DamageDealtFilter::attached_creature_hits_opponent()))
                });
                if observes && crate::game::attachments::current_object_attachment(state, provider)
                    .map_err(EventError::Dependency)?.is_some_and(|link| link.recipient == creature)
                {
                    providers.push(provider);
                }
            }
            if !providers.is_empty() {
                providers.sort_unstable();
                emit_caused(state, root, EventKind::EventObjectAttachmentObservers { creature, providers })?;
            }
        }
        damage_events.insert(row.id, root);
        if row.amount > 0 {
            if catalog.schema_version() >= 6
                && let DamageTarget::Object(creature) = row.current
                && draft.basis.objects.iter().any(|facts| facts.object == creature && facts.is_creature)
            {
                let mut providers = Vec::new();
                for &provider in &state.object(creature)?.attachments {
                    let card = state.object(provider)?;
                    let observes = !card.face_down && catalog.card(&card.definition).is_some_and(|definition| {
                        definition.abilities.iter().any(|ability| {
                            matches!(&ability.kind, crate::game::artifacts::AbilityKind::Triggered {
                                event: crate::game::artifacts::TriggerEvent::DamageDealtFiltered { filter, .. }
                            } if filter.recipient.includes_attached_creature())
                        })
                    });
                    if observes
                        && crate::game::attachments::current_object_attachment(state, provider)
                            .map_err(EventError::Dependency)?
                            .is_some_and(|link| link.recipient == creature)
                    {
                        providers.push(provider);
                    }
                }
                if !providers.is_empty() {
                    emit_caused(state, root, EventKind::DamageRecipientAttachments { creature, providers })?;
                }
            }
            if catalog.schema_version() >= 6 && !state.soulbond_pairs().is_empty()
                && let DamageTarget::Object(recipient) = row.current
                && let Some(partner) = crate::game::layers::live_soulbond_partner(
                    &crate::game::layers::CharacteristicRead::new(state, catalog), recipient,
                ).map_err(EventError::Dependency)?
                && catalog.cards().any(|card| card.all_face_abilities().any(|ability| matches!(&ability.kind,
                    crate::game::artifacts::AbilityKind::Triggered {
                        event: crate::game::artifacts::TriggerEvent::DamageDealtFiltered { filter, .. }
                    } if filter.recipient == crate::game::artifacts::DamageRecipientFilter::SourceOrSoulbondPartner)))
            {
                emit_caused(state, root, EventKind::DamageRecipientSoulbond { recipient, partner })?;
            }
            if let (Some(source), DamageTarget::Object(target)) =
                (row.proposal.source.object, row.current)
            {
                state.record_damage_pair(source, target);
            }
            if capture_combat && row.proposal.combat {
                combat_hits.push(root);
            }
            occurrences::discover_dealt(state, catalog, root, row.current, row.proposal.combat)?;
            match row.current {
                DamageTarget::Player(seat) => {
                    if let Some(&amount) = damage_life_loss.get(&row.id).filter(|&&n| n > 0) {
                        life::publish_loss(
                            state,
                            catalog,
                            seat,
                            amount,
                            row.proposal.source,
                            root,
                        )?;
                    }
                }
                DamageTarget::Object(subject) => {
                    if let Some(changes) = counter_events.remove(&row.id) {
                        for change in changes {
                            let event_kind = if change.placed {
                                EventKind::CounterPlaced {
                                    subject,
                                    counter: change.counter.name().into(),
                                    amount: change.amount,
                                    actor: Some(row.proposal.source.controller),
                                    was_creature: draft.basis.objects.iter()
                                        .find(|facts| facts.object == subject).map(|facts| facts.is_creature),
                                    recipient_controller: draft.basis.objects.iter()
                                        .find(|facts| facts.object == subject).map(|facts| facts.controller),
                                }
                            } else {
                                EventKind::CounterRemoved {
                                    subject,
                                    counter: change.counter.name().into(),
                                    amount: change.amount,
                                    payment: None, actor: None,
                                }
                            };
                            emit_caused(state, root, event_kind)?;
                        }
                    }
                }
            }
        }
        for application in row.applied {
            let receipt = if application.prevented > 0 {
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
                match application.aftermath {
                    Some(PreventionAftermath::GainLife { seat }) => {
                        if state.player(seat)?.in_game && !life_gain_blocked.contains(&seat) {
                            life::publish_gain(
                                state,
                                catalog,
                                seat,
                                application.prevented,
                                None,
                                Some(receipt),
                            )?;
                        }
                    }
                    Some(PreventionAftermath::MillRecipient { factor }) => {
                        if let DamageTarget::Player(seat) = application.previous_target
                            && state.player(seat)?.in_game
                        {
                            let count = usize::try_from(
                                application
                                    .prevented
                                    .checked_mul(factor)
                                    .ok_or(EventError::Invalid("prevention mill count overflow"))?,
                            )
                            .map_err(|_| EventError::Invalid("prevention mill count overflow"))?;
                            pending_aftermaths.push(PendingDamageAftermath::MillRecipient {
                                seat,
                                count,
                                cause: receipt,
                            });
                        }
                    }
                    Some(PreventionAftermath::MillOpponents { controller, factor }) => {
                        let count = usize::try_from(
                            application
                                .prevented
                                .checked_mul(factor)
                                .ok_or(EventError::Invalid("prevention mill count overflow"))?,
                        )
                        .map_err(|_| EventError::Invalid("prevention mill count overflow"))?;
                        pending_aftermaths.push(PendingDamageAftermath::MillOpponents {
                            controller,
                            count,
                            cause: receipt,
                        });
                    }
                    Some(PreventionAftermath::PutCountersOnRecipient {
                        counter,
                        per_damage,
                    }) => {
                        if let DamageTarget::Object(subject) = application.previous_target {
                            let amount = application.prevented.checked_mul(per_damage).ok_or(
                                EventError::Invalid("prevention counter placement overflow"),
                            )?;
                            pending_aftermaths.push(PendingDamageAftermath::PutCounters {
                                subject,
                                counter,
                                amount,
                                cause: receipt,
                            });
                        }
                    }
                    Some(PreventionAftermath::CreateTokens {
                        controller,
                        per_damage,
                    }) => {
                        if state.player(controller)?.in_game {
                            let count = usize::try_from(
                                application
                                    .prevented
                                    .checked_mul(per_damage)
                                    .ok_or(EventError::Invalid("prevention token count overflow"))?,
                            )
                            .map_err(|_| EventError::Invalid("prevention token count overflow"))?;
                            let token = modifier_aftermath_tokens
                                .get(&application.modifier)
                                .cloned()
                                .ok_or(EventError::Invalid(
                                    "prevention token aftermath missing token definition",
                                ))?;
                            pending_aftermaths.push(PendingDamageAftermath::CreateTokens {
                                controller,
                                token,
                                count,
                                cause: receipt,
                            });
                        }
                    }
                    _ => {}
                }
                receipt
            } else {
                let receipt = emit_caused(
                    state,
                    root,
                    EventKind::DamageReplaced {
                        modifier: application.modifier,
                        target: application.new_target,
                        previous_amount: application.previous_amount,
                        resulting_amount: application.new_amount,
                    },
                )?;
                if let Some(DamageModifierEffect::ReplaceWithCountersAndMill {
                    source_object,
                    counter,
                    counter_per_damage,
                    mill_factor,
                }) = modifier_effects.get(&application.modifier).copied()
                    && application.previous_amount > application.new_amount
                {
                    let replaced = application.previous_amount - application.new_amount;
                    let counter_amount = replaced.checked_mul(counter_per_damage).ok_or(
                        EventError::Invalid("replacement counter placement overflow"),
                    )?;
                    pending_aftermaths.push(PendingDamageAftermath::PutCounters {
                        subject: source_object,
                        counter,
                        amount: counter_amount,
                        cause: receipt,
                    });
                    if let DamageTarget::Player(seat) = application.previous_target
                        && state.player(seat)?.in_game
                    {
                        let count = usize::try_from(
                            replaced
                                .checked_mul(mill_factor)
                                .ok_or(EventError::Invalid("replacement mill count overflow"))?,
                        )
                        .map_err(|_| EventError::Invalid("replacement mill count overflow"))?;
                        pending_aftermaths.push(PendingDamageAftermath::MillRecipient {
                            seat,
                            count,
                            cause: receipt,
                        });
                    }
                }
                receipt
            };
            if application.spends_shield_counter {
                let DamageTarget::Object(subject) = application.previous_target else {
                    return Err(EventError::Invalid("shield counter prevention lacks its permanent"));
                };
                emit_caused(state, receipt, EventKind::CounterRemoved {
                    subject, counter: CounterKind::Shield.name().into(), amount: 1, payment: None, actor: None,
                })?;
            }
            if let Some((subject, counter, amount)) =
                named_counter_removals.remove(&(row.id, application.modifier))
            {
                emit_caused(
                    state,
                    receipt,
                    EventKind::CounterRemoved {
                        subject,
                        counter,
                        amount,
                        payment: None, actor: None,
                    },
                )?;
            }
        }
    }
    for gain in gains {
        if life_gain_blocked.contains(&gain.source.controller) {
            continue;
        }
        let cause = damage_events
            .get(&gain.first)
            .copied()
            .ok_or(EventError::Invalid(
                "lifelink has no positive damage receipt",
            ))?;
        life::publish_gain(
            state,
            catalog,
            gain.source.controller,
            gain.amount,
            Some(gain.source),
            Some(cause),
        )?;
    }
    execute_pending_aftermaths(state, catalog, pending_aftermaths)?;
    Ok(combat_hits)
}

enum PendingDamageAftermath {
    MillRecipient {
        seat: SeatId,
        count: usize,
        cause: EventId,
    },
    MillOpponents {
        controller: SeatId,
        count: usize,
        cause: EventId,
    },
    PutCounters {
        subject: ObjectRef,
        counter: CounterKind,
        amount: u32,
        cause: EventId,
    },
    CreateTokens {
        controller: SeatId,
        token: CardId,
        count: usize,
        cause: EventId,
    },
}

fn mill_with_cause(
    state: &mut State,
    catalog: &Catalog,
    owner: SeatId,
    count: usize,
    cause: EventId,
) -> Result<(), EventError> {
    if count == 0 {
        return Ok(());
    }
    let cards = state.scry_candidates(owner, count)?;
    if cards.is_empty() {
        return Ok(());
    }
    let proposals = cards
        .into_iter()
        .map(|object| super::zone::ZoneProposal::for_object(state, object, Zone::Graveyard, None))
        .collect::<Result<Vec<_>, _>>()?;
    let super::zone::ZoneProgress::Complete(draft) = super::zone::prepare_zone_with_options(
        state,
        catalog,
        proposals,
        super::zone::ZoneOptions {
            cause: Some(cause),
            ..super::zone::ZoneOptions::default()
        },
    )?
    else {
        return Err(EventError::Unsupported(
            "milled card zone replacement choice during damage replacement",
        ));
    };
    super::zone::commit_zone_change_with_demands(state, catalog, draft, BTreeMap::new())?;
    Ok(())
}

fn execute_pending_aftermaths(
    state: &mut State,
    catalog: &Catalog,
    pending: Vec<PendingDamageAftermath>,
) -> Result<(), EventError> {
    for action in pending {
        match action {
            PendingDamageAftermath::MillRecipient { seat, count, cause } => {
                if state.player(seat)?.in_game {
                    mill_with_cause(state, catalog, seat, count, cause)?;
                }
            }
            PendingDamageAftermath::MillOpponents {
                controller,
                count,
                cause,
            } => {
                for seat in apnap_order(state) {
                    if seat != controller && state.player(seat)?.in_game {
                        mill_with_cause(state, catalog, seat, count, cause)?;
                    }
                }
            }
            PendingDamageAftermath::PutCounters {
                subject,
                counter,
                amount,
                cause,
            } => {
                if amount > 0
                    && state
                        .object(subject)
                        .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
                {
                    state.add_counters(subject, counter.name(), amount)?;
                    emit_caused(
                        state,
                        cause,
                        EventKind::CounterPlaced {
                            subject,
                            counter: counter.name().into(),
                            amount,
                            actor: None,
                            was_creature: None,
                            recipient_controller: None,
                        },
                    )?;
                }
            }
            PendingDamageAftermath::CreateTokens {
                controller,
                token,
                count,
                cause: _,
            } => {
                if count > 0 && state.player(controller)?.in_game {
                    if catalog.token(&token).is_none() {
                        return Err(EventError::Invalid(
                            "prevention token aftermath references unknown token",
                        ));
                    }
                    let mut created = Vec::with_capacity(count);
                    for _ in 0..count {
                        created.push(state.create_token(token.clone(), controller)?);
                    }
                    if catalog.schema_version() >= 5 {
                        super::zone::publish_created_token_entries(
                            state, catalog, controller, &created,
                        )?;
                    } else {
                        super::zone::publish_token_entries(state, catalog, &created)?;
                    }
                }
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod aftermath_tests {
    use super::*;

    #[test]
    fn create_tokens_aftermath_requires_matching_aftermath_token() {
        let missing = NewDamageModifier {
            scope: DamageScope::Target(DamageTarget::Player(SeatId(0))),
            effect: DamageModifierEffect::Prevent {
                amount: PreventionAmount::All,
                aftermath: Some(PreventionAftermath::CreateTokens {
                    controller: SeatId(0),
                    per_damage: 1,
                }),
            },
            label: "Inkshield".into(),
            expires_after_turn: Some(1),
            combat: Some(true),
            application_group: None,
            source: None,
            scope_filter: None,
            aftermath_token: None,
        };
        assert!(missing.validate().is_err());

        let zero_factor = NewDamageModifier {
            aftermath_token: Some("tok:inkling".into()),
            effect: DamageModifierEffect::Prevent {
                amount: PreventionAmount::All,
                aftermath: Some(PreventionAftermath::CreateTokens {
                    controller: SeatId(0),
                    per_damage: 0,
                }),
            },
            ..missing.clone()
        };
        assert!(zero_factor.validate().is_err());

        let stray_token = NewDamageModifier {
            effect: DamageModifierEffect::Prevent {
                amount: PreventionAmount::All,
                aftermath: None,
            },
            aftermath_token: Some("tok:inkling".into()),
            ..missing.clone()
        };
        assert!(stray_token.validate().is_err());

        let valid = NewDamageModifier {
            aftermath_token: Some("tok:inkling".into()),
            ..missing
        };
        assert!(valid.validate().is_ok());
    }

    #[test]
    fn reflect_to_source_creature_or_controller_allows_prevent_all() {
        let source = DamageSource {
            object: None,
            controller: SeatId(0),
            keywords: DamageKeywords::default(),
            colors: SourceColors::default(),
            protection_creature: Some(false),
        };
        let valid = NewDamageModifier {
            scope: DamageScope::Any,
            effect: DamageModifierEffect::Prevent {
                amount: PreventionAmount::All,
                aftermath: Some(PreventionAftermath::ReflectToSourceCreatureOrController {
                    source,
                    per_damage: 1,
                }),
            },
            label: "Comeuppance".into(),
            expires_after_turn: Some(1),
            combat: None,
            application_group: Some("$stack:1".into()),
            source: None,
            scope_filter: None,
            aftermath_token: None,
        };
        assert!(valid.validate().is_ok());

        let zero_factor = NewDamageModifier {
            effect: DamageModifierEffect::Prevent {
                amount: PreventionAmount::All,
                aftermath: Some(PreventionAftermath::ReflectToSourceCreatureOrController {
                    source,
                    per_damage: 0,
                }),
            },
            ..valid
        };
        assert!(zero_factor.validate().is_err());
    }
}
