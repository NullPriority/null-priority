//! W8_HOOKLIST:
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    `pub mod w8_trig_attacks;`
//! 2. `rust/rules-runtime/src/game/lowering/triggers.rs` inside `lower_v6_event_subscription`
//!    (or right before returning `Ok(None)` in `lower_v6_attack_subscription` for `schema_version >= 6`):
//!    ```rust,ignore
//!    if let Some(lowered) = crate::lowering::triggers::combat::attack::lower_w8_attack_trigger(schema_version, ability)? {
//!        return lowered.into_native_ability_kind().map(Some);
//!    }
//!    ```
//!    (Use `crate::lowering::triggers::combat::attack::lower_w8_attack_trigger_or_error(schema_version, ability)`
//!    directly when callers want lossless `AbilityKind::Triggered` for already-supported
//!    `AttackSubject` variants and fail-closed `LoweringError::native` diagnostics for missing
//!    `AttackSubject` variants — zero dropped clauses.)
//!
//! Wave 8 Batch 2C additive lowering submodule covering the 188 commander-legal
//! `creature.attacks` triggers profiled in W8-4 (verified directly against
//! `np_project_v6_wave7_final/results.jsonl` + `corpus_with_program_jsonl`):
//! 1. `qualified_attack_match_count` (**43** findings / **41** unique cards; **35+** core
//!    declaration/player shapes: *Hired Claw*, *Anim Pakal, Thousandth Moon*,
//!    *Mavren Fein, Dusk Apostle*, *Love on the Battlefield*, *Rigo, Streetwise Mentor*,
//!    *Akki Battle Squad*, *Akiri, Fearless Voyager*, *Metropolis Angel*,
//!    *Persistent Marshstalker*, *Frontier Warmonger*, *Sidar Jabari of Zhalfir*)
//! 2. `attacker_saddled` (**18** cards: *Gloryheath Lynx*, *Dracosaur Auxiliary*,
//!    *Drover Grizzly*, *Venomsac Lagac*, *Congregation Gryff*)
//! 3. `defending_player` `eq`/`ne` `$source.controller` + `attacked_recipient_kind`
//!    (**13** core + **6** extended = **19** findings: *Search the Premises*,
//!    *Blood Reckoning*, *Briar Patch*, *Calculating Lich*, *War-Trained Slasher*,
//!    *Skyboon Evangelist*, *MacCready, Lamplight Mayor*, *Kazuul, Tyrant of the Cliffs*)
//! 4. `attacker_count >= N` (**17** findings: **9** controlled *Military Intelligence*,
//!    *Armasaur Guide*; **2** graveyard *Phoenix Chick*, *Warcry Phoenix*; **4** self
//!    *Frontline Medic*; **1** *Karlach, Fury of Avernus*; **1** *Firemane Commando*)
//! 5. `declared_attacker_total_power >= N` (**8** cards: *Minion of the Mighty*,
//!    *Werewolf Pack Leader*, *Hobgoblin Captain*, *Battle Cry Goblin*)
//! 6. `SourceAttackingAlone` (**7**: *Nefarox, Overlord of Grixis*, *Rogue Kavu*),
//!    `ControlledAlone` (**7**: *Black Panther, Claws of Bast*, *Angelic Exaltation*),
//!    `QualifiedControlledAlone` (**6**: *Selfless Samurai*, *Asari Captain*), and
//!    `AttachedAttackingAlone` (**2**: *Sigil of Valor*, *Reaper's Talisman*)
//! 7. `SourceAttackingOpponentWithMostLife` (**5**: *Veteran Soldier*,
//!    *Sword Coast Sailor*, *Guild Artisan*, *Agent of the Shadow Thieves*,
//!    *Hardy Outlander*), `SourceAttackingMostLife` w/ optional
//!    `first_source_declared_attack_this_turn` (**1**: *Scourge of the Throne*), and
//!    `SourceOrAttachedCreature` (**4**: *Tanuki Transplanter*, *Heliod's Emissary*,
//!    *Chainflail Centipede*, *Spiteful Returned*)
//!
//! Strictness & safety guarantees:
//! - Gated strictly on `schema_version >= 6`.
//! - Never conflates JSON booleans (`true`/`false`) with integers (`1`/`0`).
//! - Rejects unknown keys on `attack_batch`, `state_predicate`, and conjunct envelopes.
//! - Never drops extra clauses: unported conjuncts produce fail-closed diagnostics.
//! - Reuses `events::*`, `artifacts::*`, `lowering::context::*`,
//!   `lowering::predicates::lower_object_predicate_ext`, and
//!   `lowering::quantities::lower_public_query` read-only without editing any existing file.
//! - Note on `attacked_player_life_is_maximum` vs `AttackSubject::SourceAttackingMostLife`:
//!   `events::combat_observers::defending_player_has_most_life` computes max life across
//!   ALL `state.live_seats()` (including the controller), whereas Background cards
//!   (*Veteran Soldier*, *Sword Coast Sailor*, *Guild Artisan*) trigger when no *opponent*
//!   has more life than the attacked player. Therefore `attacked_player_life_is_maximum`
//!   emits `AttackTriggerSpec::SourceAttackingOpponentWithMostLife` + fail-closed
//!   diagnostic rather than silently mis-lowering to `SourceAttackingMostLife`.
//! - Source or attached creature uses one per-attacker subscription with
//!   reciprocal attachment evidence captured in the attack declaration.

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};
use serde_json::{Value, json};

use crate::lowering::context::{
    LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_i32, exact_json_eq,
    exact_str, exact_u32, has_exact_keys,
};
use crate::lowering::input::AbilityIR;
use crate::lowering::predicates::lower_object_predicate_ext;
use crate::lowering::quantities::lower_public_query;
use _np_rules_native::game::artifacts::object_predicate::{
    ControllerRelation, ObjectPredicate, ObjectStatePredicate, PowerBound,
};
use _np_rules_native::game::artifacts::quantity::QueryQuantity;
use _np_rules_native::game::artifacts::trigger::TriggerEvent;
use _np_rules_native::game::artifacts::{AbilityKind, CardType};
use _np_rules_native::game::events::{
    AttackSubject, Cardinality, InterveningCondition, SourceRoster, Subscription, Timing, UsageLimit,
};
use _np_rules_native::game::state::Zone;

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

const ATTACK_BATCH_REQUIRED_KEYS: &[&str] =
    &["exclude_source", "grouping", "query", "schema_version"];
const ATTACK_BATCH_ALLOWED_KEYS: &[&str] = &[
    "exactly",
    "exclude_source",
    "grouping",
    "minimum",
    "query",
    "schema_version",
];

const PUBLIC_STATE_CONDITION_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "kind",
    "predicate",
    "quantity",
    "schema_version",
];

const ATTACKER_CHAR_FIELDS: &[&str] = &[
    "attacker_characteristics_version",
    "attacker_characteristics_types",
    "attacker_characteristics_subtypes",
    "attacker_characteristics_power",
    "attacker_characteristics_total_counters",
];

const STATE_PREDICATE_MODIFIED_KEYS: &[&str] = &["modified", "monstrous"];

// ---------------------------------------------------------------------------
// Typed Wave 8 attack trigger specifications
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum AttackBatchGrouping {
    Declaration,
    Player,
    PlayerOrPlaneswalker,
    OpponentOrTheirPlaneswalker,
}

impl AttackBatchGrouping {
    fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "declaration" => Ok(Self::Declaration),
            "player" => Ok(Self::Player),
            "player_or_planeswalker" => Ok(Self::PlayerOrPlaneswalker),
            "opponent_or_their_planeswalker" => Ok(Self::OpponentOrTheirPlaneswalker),
            other => Err(LoweringError::native(format!(
                "unsupported qualified_attack_match_count grouping `{other}`"
            ))),
        }
    }

    pub(crate) const fn matches_recipient(self, kind: AttackedRecipientKind, is_opponent: bool) -> bool {
        match self {
            Self::Declaration => true,
            Self::Player => matches!(kind, AttackedRecipientKind::Player),
            Self::PlayerOrPlaneswalker => {
                matches!(
                    kind,
                    AttackedRecipientKind::Player
                        | AttackedRecipientKind::Planeswalker
                        | AttackedRecipientKind::PlayerOrPlaneswalker
                )
            }
            Self::OpponentOrTheirPlaneswalker => {
                is_opponent
                    && matches!(
                        kind,
                        AttackedRecipientKind::Player
                            | AttackedRecipientKind::Planeswalker
                            | AttackedRecipientKind::PlayerOrPlaneswalker
                    )
            }
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum AttackBatchComparison {
    AtLeast(u32),
    Exactly(u32),
}

impl AttackBatchComparison {
    pub(crate) const fn matches(self, count: u32) -> bool {
        match self {
            Self::AtLeast(min) => count >= min,
            Self::Exactly(target) => count == target,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum AttackControllerScope {
    Any,
    SourceController,
    Opponent,
}

impl AttackControllerScope {
    pub(crate) const fn matches(self, is_source_controller: bool) -> bool {
        match self {
            Self::Any => true,
            Self::SourceController => is_source_controller,
            Self::Opponent => !is_source_controller,
        }
    }
}

/// Optional extra `fixed_public_state_condition` preserved verbatim alongside a
/// `qualified_attack_match_count` trigger (e.g. *Persistent Marshstalker*,
/// *Sidar Jabari of Zhalfir*).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub(crate) enum ExtraAttackIntervening {
    QueryCountAtLeast {
        quantity: QueryQuantity,
        minimum: i32,
    },
    SourceMatchesZones {
        zones: Vec<Zone>,
    },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct QualifiedAttackBatchSpec {
    pub(crate) schema_version: u8,
    pub(crate) grouping: AttackBatchGrouping,
    pub(crate) comparison: AttackBatchComparison,
    pub(crate) exclude_source: bool,
    pub(crate) controller_scope: AttackControllerScope,
    pub(crate) source_roster: SourceRoster,
    pub(crate) predicate: ObjectPredicate,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) extra_intervening: Option<ExtraAttackIntervening>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) limit: Option<UsageLimit>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum DefendingPlayerRelation {
    Any,
    SourceController,
    NotSourceController,
}

impl DefendingPlayerRelation {
    pub(crate) const fn matches(self, defending_is_source_controller: bool) -> bool {
        match self {
            Self::Any => true,
            Self::SourceController => defending_is_source_controller,
            Self::NotSourceController => !defending_is_source_controller,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum AttackedRecipientKind {
    Any,
    Player,
    Planeswalker,
    Battle,
    PlayerOrPlaneswalker,
    PlayerOrPlaneswalkerOrBattle,
}

impl AttackedRecipientKind {
    pub(crate) const fn matches(self, actual: Self) -> bool {
        match self {
            Self::Any => true,
            Self::Player => matches!(actual, Self::Player),
            Self::Planeswalker => matches!(actual, Self::Planeswalker),
            Self::Battle => matches!(actual, Self::Battle),
            Self::PlayerOrPlaneswalker => {
                matches!(actual, Self::Player | Self::Planeswalker)
            }
            Self::PlayerOrPlaneswalkerOrBattle => {
                matches!(actual, Self::Player | Self::Planeswalker | Self::Battle)
            }
        }
    }
}

/// Strictly parsed `attacker_characteristics_*` (`version == 1`) filter.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct AttackerCharacteristicsFilter {
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) types_any: Vec<CardType>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) subtypes_any: Vec<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) min_power: Option<i32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) min_total_counters: Option<u32>,
}

impl AttackerCharacteristicsFilter {
    pub(crate) fn is_empty(&self) -> bool {
        self.types_any.is_empty()
            && self.subtypes_any.is_empty()
            && self.min_power.is_none()
            && self.min_total_counters.is_none()
    }

    pub(crate) fn matches(&self, facts: &AttackerFacts<'_>) -> bool {
        if !self.types_any.is_empty() && !self.types_any.iter().any(|ty| facts.types.contains(ty)) {
            return false;
        }
        if !self.subtypes_any.is_empty()
            && !self
                .subtypes_any
                .iter()
                .any(|sub| facts.subtypes.iter().any(|actual| actual == sub))
        {
            return false;
        }
        if let Some(min_power) = self.min_power
            && facts.power < min_power
        {
            return false;
        }
        if let Some(min_counters) = self.min_total_counters
            && facts.total_counters < min_counters
        {
            return false;
        }
        true
    }
}

/// Closed Wave 8 attack trigger specifications for all 7 families.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub(crate) enum AttackTriggerSpec {
    /// Family 1: `qualified_attack_match_count` (*Hired Claw*, *Anim Pakal*, *Mavren Fein*, etc.).
    QualifiedAttackBatch(QualifiedAttackBatchSpec),
    /// Family 2: `card == $source.ref` AND `attacker_saddled == true` (*Gloryheath Lynx*).
    SourceAttackingSaddled,
    /// Family 3: `defending_player` eq/ne `$source.controller` + `attacked_recipient_kind`
    /// (and/or `card == $source.ref` attacking a battle), with optional attacker characteristics.
    DefendingRecipient {
        source_only: bool,
        controller_scope: AttackControllerScope,
        defending_player: DefendingPlayerRelation,
        recipient: AttackedRecipientKind,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        attacker_filter: Option<AttackerCharacteristicsFilter>,
    },
    /// Family 4a (lossless existing `AttackSubject::SelfWithMinAttackers`):
    /// `card == $source.ref` AND `attacker_count >= N`.
    SelfWithMinAttackers { minimum: u32 },
    /// Family 4b: `controller == $source.controller` AND `attacker_count >= N`
    /// (supports battlefield & graveyard rosters plus optional `first_combat_phase_this_turn`).
    ControlledWithMinAttackers {
        minimum: u32,
        source_roster: SourceRoster,
        #[serde(default)]
        first_combat_phase_this_turn: bool,
    },
    /// Family 4c: `controller != $source.controller` AND `attacker_count >= N` (*Firemane Commando*).
    OpponentWithMinAttackers { minimum: u32 },
    /// Family 5: `card == $source.ref` AND `declared_attacker_total_power >= N` (Pack tactics).
    SourceWithMinTotalPower { minimum: u32 },
    /// Family 6a: `card == $source.ref` AND `attacking_alone` (*Nefarox*, *Rogue Kavu*).
    SourceAttackingAlone,
    /// Family 6b (lossless existing `AttackSubject::ControlledAlone`):
    /// `controller == $source.controller` AND `attacking_alone`.
    ControlledAlone,
    /// Family 6c: `controller == $source.controller` AND `attacking_alone` AND
    /// `attacker_characteristics_*` (*Selfless Samurai*, *Asari Captain*).
    QualifiedControlledAlone {
        filter: AttackerCharacteristicsFilter,
    },
    /// Family 6d: `source_attachment_target_ref == $context.card` AND `attacking_alone`
    /// (*Sigil of Valor*, *Reaper's Talisman*).
    AttachedAttackingAlone,
    /// Family 7a: `card == $source.ref` AND `attacked_player_life_is_maximum`
    /// (*Veteran Soldier*, *Sword Coast Sailor*, *Guild Artisan*).
    SourceAttackingOpponentWithMostLife,
    /// Family 7b: `card == $source.ref` AND `source_currently_attacks_player_with_most_life`
    /// (lossless existing `AttackSubject::SourceAttackingMostLife` when
    /// `first_declared_attack_this_turn == false`; *Scourge of the Throne* when `true`).
    SourceAttackingMostLife {
        #[serde(default)]
        first_declared_attack_this_turn: bool,
    },
    /// Family 7c: `any([card == $source.ref, source_attachment_target_ref == $context.card])`
    /// (*Tanuki Transplanter*, *Heliod's Emissary*).
    SourceOrAttachedCreature,
    /// Wave 4F simple lossless subject: `card == $source.ref`
    /// (*Mobile Garrison*, *Untethered Express*).
    Source,
    /// Wave 4F simple lossless subject: `source_attachment_target_ref == $context.card`
    /// (*Ultima Weapon*, *Fractal Harness*).
    AttachedCreature,
    /// Wave 4F simple lossless subject: `controller == $source.controller`
    /// (*Labyrinth Adversary* / *Leader's Talent* with `one_or_more = true`;
    /// *Fervent Charge* / *Gleam of Battle* with `one_or_more = false`).
    Controlled {
        #[serde(default)]
        one_or_more: bool,
    },
}

impl AttackTriggerSpec {
    /// Returns `true` when this spec maps losslessly to a validated native
    /// `events::Subscription` with zero dropped clauses or filters.
    pub(crate) fn is_lossless_native(&self) -> bool {
        matches!(self.to_subscription(), Ok(Some(_)))
    }

    /// Map this parsed specification to a validated native `events::Subscription`
    /// when every constraint is losslessly representable, or `Ok(None)` to stay
    /// fail-closed when any field/guard cannot be represented.
    pub(crate) fn to_subscription(&self) -> LoweringResult<Option<Subscription>> {
        let subscription = match self {
            Self::QualifiedAttackBatch(batch)
                if batch.grouping == AttackBatchGrouping::Declaration
                    && (matches!(batch.comparison, AttackBatchComparison::AtLeast(3..))
                        || batch.extra_intervening.is_some()) =>
            {
                let AttackBatchComparison::AtLeast(minimum) = batch.comparison else {
                    return Ok(None);
                };
                let source_zone = match batch.source_roster {
                    SourceRoster::Battlefield => Zone::Battlefield,
                    SourceRoster::Command => Zone::Command,
                    _ => return Ok(None),
                };
                let intervening = match &batch.extra_intervening {
                    None if source_zone == Zone::Battlefield => None,
                    Some(ExtraAttackIntervening::SourceMatchesZones { zones })
                        if zones.as_slice() == [source_zone] =>
                    {
                        Some(InterveningCondition::SourceInZone { zone: source_zone })
                    }
                    _ => return Ok(None),
                };
                if batch.schema_version != 1 || batch.limit.is_some() || batch.exclude_source
                    || batch.controller_scope != AttackControllerScope::SourceController
                {
                    return Ok(None);
                }
                let subscription = Subscription {
                    source: batch.source_roster,
                    timing: Timing::Attack {
                        subject: AttackSubject::QualifiedDeclaration {
                            predicate: batch.predicate.clone(), minimum,
                        },
                    },
                    cardinality: Cardinality::OneOrMore, limit: None, intervening,
                };
                if subscription.validate().is_err() {
                    return Ok(None);
                }
                subscription
            }
            Self::QualifiedAttackBatch(batch)
                if batch.grouping == AttackBatchGrouping::PlayerOrPlaneswalker =>
            {
                if batch.schema_version != 1 || batch.limit.is_some() || batch.exclude_source
                    || batch.source_roster != SourceRoster::Battlefield
                    || batch.comparison != AttackBatchComparison::AtLeast(1)
                    || batch.controller_scope != AttackControllerScope::SourceController
                    || batch.extra_intervening.is_some()
                {
                    return Ok(None);
                }
                let subscription = Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::QualifiedPlayerOrPlaneswalker {
                            predicate: batch.predicate.clone(),
                        },
                    },
                    cardinality: Cardinality::EachMember, limit: None, intervening: None,
                };
                if subscription.validate().is_err() {
                    return Ok(None);
                }
                subscription
            }
            Self::QualifiedAttackBatch(batch)
                if batch.grouping == AttackBatchGrouping::OpponentOrTheirPlaneswalker =>
            {
                let creature = ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                };
                if batch.schema_version != 1 || batch.limit.is_some() || batch.exclude_source
                    || batch.source_roster != SourceRoster::Battlefield
                    || batch.comparison != AttackBatchComparison::AtLeast(1)
                    || batch.controller_scope != AttackControllerScope::Any
                    || batch.extra_intervening.is_some() || batch.predicate != creature
                {
                    return Ok(None);
                }
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack { subject: AttackSubject::OpponentAttackRecipientGroup },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }
            }
            Self::QualifiedAttackBatch(batch) if batch.comparison == AttackBatchComparison::AtLeast(2) => {
                use _np_rules_native::game::events::{PlayerAttackedAttacker, PlayerAttackedDefender};
                if batch.schema_version != 1 || batch.source_roster != SourceRoster::Battlefield
                    || batch.extra_intervening.is_some() || batch.exclude_source || batch.limit.is_some()
                    || batch.controller_scope != AttackControllerScope::SourceController
                {
                    return Ok(None);
                }
                let creature = ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                };
                let subject = match batch.grouping {
                    AttackBatchGrouping::Player if batch.predicate == creature => AttackSubject::PlayerAttacked {
                        attacker: PlayerAttackedAttacker::Controller,
                        defender: PlayerAttackedDefender::AnyPlayer,
                        min_attackers: 2, per_player: true,
                    },
                    AttackBatchGrouping::Declaration if batch.predicate == (ObjectPredicate {
                        keywords_all: vec![_np_rules_native::game::artifacts::Keyword::Flying],
                        ..creature.clone()
                    }) => AttackSubject::TwoFlyingAttackers,
                    AttackBatchGrouping::Declaration if batch.predicate == (ObjectPredicate {
                        legendary: Some(true), ..creature.clone()
                    }) => AttackSubject::TwoLegendaryAttackers,
                    _ => return Ok(None),
                };
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack { subject },
                    cardinality: Cardinality::EachMember, limit: None, intervening: None,
                }
            }
            Self::QualifiedAttackBatch(batch) => {
                if batch.source_roster != SourceRoster::Battlefield
                    || batch.extra_intervening.is_some()
                    || !matches!(batch.grouping, AttackBatchGrouping::Declaration | AttackBatchGrouping::Player)
                    || (batch.grouping == AttackBatchGrouping::Player
                        && (batch.schema_version != 1
                            || batch.controller_scope != AttackControllerScope::SourceController
                            || batch.exclude_source
                            || batch.limit.is_some()))
                    || batch.comparison != AttackBatchComparison::AtLeast(1)
                {
                    return Ok(None);
                }
                let controller_only = match batch.controller_scope {
                    AttackControllerScope::SourceController => {
                        if batch.predicate.controller == ControllerRelation::Opponent {
                            return Ok(None);
                        }
                        true
                    }
                    AttackControllerScope::Any => false,
                    AttackControllerScope::Opponent => return Ok(None),
                };
                let mut predicate = batch.predicate.clone();
                if batch.exclude_source {
                    if predicate.is_source {
                        return Ok(None);
                    }
                    predicate.exclude_source = true;
                }
                if predicate.zones != [Zone::Battlefield] {
                    return Ok(None);
                }
                predicate
                    .validate()
                    .map_err(|err| LoweringError::native(err.to_string()))?;
                let (subject, cardinality) = if batch.grouping == AttackBatchGrouping::Player {
                    (AttackSubject::QualifiedPlayerBatch { predicate }, Cardinality::EachMember)
                } else {
                    (AttackSubject::QualifiedBatch { predicate, controller_only }, Cardinality::OneOrMore)
                };
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack { subject },
                    cardinality,
                    limit: batch.limit,
                    intervening: None,
                }
            }
            Self::DefendingRecipient {
                source_only: true, controller_scope: AttackControllerScope::Any,
                defending_player: DefendingPlayerRelation::Any,
                recipient: AttackedRecipientKind::Battle, attacker_filter: None,
            } => Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack { subject: AttackSubject::SourceAttackingBattle },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            },
            Self::DefendingRecipient {
                source_only: false, controller_scope: AttackControllerScope::Any,
                defending_player, recipient: AttackedRecipientKind::Player, attacker_filter,
            } => {
                let opponent_only = match defending_player {
                    DefendingPlayerRelation::SourceController => false,
                    DefendingPlayerRelation::NotSourceController => true,
                    _ => return Ok(None),
                };
                let filter = attacker_filter.clone().unwrap_or_default();
                if !filter.subtypes_any.is_empty()
                    || !(filter.types_any.is_empty() || filter.types_any == [CardType::Creature])
                    || !matches!(filter.min_total_counters, None | Some(1))
                {
                    return Ok(None);
                }
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::DirectPlayerAttack {
                            opponent_only, minimum_power: filter.min_power,
                            has_counter: filter.min_total_counters.is_some(),
                        },
                    },
                    cardinality: Cardinality::EachMember, limit: None, intervening: None,
                }
            }
            Self::DefendingRecipient {
                source_only,
                controller_scope,
                defending_player,
                recipient,
                attacker_filter,
            } => {
                if *source_only || attacker_filter.is_some() {
                    return Ok(None);
                }
                let recipient_lossless = matches!(
                    recipient,
                    AttackedRecipientKind::Any
                        | AttackedRecipientKind::PlayerOrPlaneswalkerOrBattle
                );
                if !recipient_lossless {
                    return Ok(None);
                }
                let opponent_only = match (defending_player, controller_scope) {
                    (
                        DefendingPlayerRelation::SourceController,
                        AttackControllerScope::Any | AttackControllerScope::Opponent,
                    ) => false,
                    (DefendingPlayerRelation::NotSourceController, AttackControllerScope::Any) => {
                        true
                    }
                    _ => return Ok(None),
                };
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::DefendingRecipient { opponent_only },
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }
            }
            Self::SelfWithMinAttackers { minimum } => {
                if *minimum == 0 {
                    return Ok(None);
                }
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::SelfWithMinAttackers { minimum: *minimum },
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }
            }
            Self::ControlledWithMinAttackers {
                minimum,
                source_roster,
                first_combat_phase_this_turn,
            } => {
                if *source_roster != SourceRoster::Battlefield
                    || *first_combat_phase_this_turn
                    || *minimum == 0
                {
                    return Ok(None);
                }
                let Ok(min_u8) = u8::try_from(*minimum) else {
                    return Ok(None);
                };
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::ControlledWithMinAttackers { minimum: min_u8 },
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }
            }
            Self::SourceWithMinTotalPower { minimum } => {
                if *minimum == 0 {
                    return Ok(None);
                }
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::SourceWithMinTotalPower { minimum: *minimum },
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }
            }
            Self::SourceAttackingAlone => Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::SourceAttackingAlone,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            },
            Self::ControlledAlone => Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::ControlledAlone,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            },
            Self::QualifiedControlledAlone { filter } => {
                let Some(predicate) = filter_to_object_predicate(filter)? else {
                    return Ok(None);
                };
                Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::QualifiedControlledAlone { predicate },
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }
            }
            Self::AttachedAttackingAlone => Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::AttachedAttackingAlone,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            },
            Self::SourceAttackingOpponentWithMostLife => Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::SourceAttackingOpponentWithMostLife,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            },
            Self::SourceAttackingMostLife {
                first_declared_attack_this_turn: false,
            } => Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::SourceAttackingMostLife,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            },
            Self::Source => Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::Source,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            },
            Self::AttachedCreature => Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::AttachedCreature,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            },
            Self::Controlled { one_or_more } => Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::Controlled,
                },
                cardinality: if *one_or_more {
                    Cardinality::OneOrMore
                } else {
                    Cardinality::EachMember
                },
                limit: None,
                intervening: None,
            },
            Self::SourceAttackingSaddled => Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::SourceSaddled,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            },
            Self::OpponentWithMinAttackers { .. }
            | Self::SourceAttackingMostLife {
                first_declared_attack_this_turn: true,
            } => return Ok(None),
            Self::SourceOrAttachedCreature => Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack { subject: AttackSubject::SourceOrAttachedCreature },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            },
        };
        subscription
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        Ok(Some(subscription))
    }
}

fn filter_to_object_predicate(
    filter: &AttackerCharacteristicsFilter,
) -> LoweringResult<Option<ObjectPredicate>> {
    if filter.is_empty() {
        return Ok(None);
    }
    let state_predicate = match filter.min_total_counters {
        None => None,
        Some(1) => Some(ObjectStatePredicate {
            has_any_counter: Some(true),
            ..ObjectStatePredicate::default()
        }),
        Some(_) => return Ok(None),
    };
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        types_any: filter.types_any.clone(),
        subtypes_any: filter.subtypes_any.clone(),
        power: filter.min_power.map(PowerBound::AtLeast),
        state_predicate,
        ..ObjectPredicate::default()
    };
    predicate
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(predicate))
}

fn finish_lowered(
    spec: AttackTriggerSpec,
    fallback_diagnostic: impl FnOnce() -> String,
) -> LoweringResult<LoweredAttackTrigger> {
    match spec.to_subscription()? {
        Some(subscription) => Ok(LoweredAttackTrigger {
            spec,
            native_subscription: Some(subscription),
            diagnostic: None,
        }),
        None => Ok(LoweredAttackTrigger {
            spec,
            native_subscription: None,
            diagnostic: Some(fallback_diagnostic()),
        }),
    }
}

/// Output of [`lower_w8_attack_trigger`].
///
/// Whenever an existing `events::Subscription` represents the trigger losslessly,
/// `native_subscription` is `Some(_)` and `diagnostic` is `None`.
/// Whenever a runtime `AttackSubject` variant or fact is missing, `native_subscription`
/// is `None` and `diagnostic` contains the exact fail-closed reason.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct LoweredAttackTrigger {
    pub(crate) spec: AttackTriggerSpec,
    pub(crate) native_subscription: Option<Subscription>,
    pub(crate) diagnostic: Option<String>,
}

impl LoweredAttackTrigger {
    pub(crate) fn is_lossless_native(&self) -> bool {
        self.native_subscription.is_some() && self.diagnostic.is_none()
    }

    pub(crate) fn into_native_ability_kind(self) -> LoweringResult<AbilityKind> {
        if let Some(diag) = self.diagnostic {
            return Err(LoweringError::native(diag));
        }
        let subscription = self.native_subscription.ok_or_else(|| {
            LoweringError::native(
                "w8 attack trigger spec has neither native subscription nor diagnostic",
            )
        })?;
        subscription
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        let event = if matches!(self.spec, AttackTriggerSpec::Source)
            && subscription.source == SourceRoster::Battlefield
            && subscription.limit.is_none()
            && subscription.intervening.is_none()
        {
            TriggerEvent::SelfAttacked
        } else {
            TriggerEvent::Subscription(subscription)
        };
        if !event.is_closed() {
            return Err(LoweringError::native(
                "w8 attack trigger subscription failed closed validation",
            ));
        }
        Ok(AbilityKind::Triggered { event })
    }
}

/// Read-only attacker facts for helper matchers (no state mutations).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct AttackerFacts<'a> {
    pub(crate) is_source: bool,
    pub(crate) is_attached_target: bool,
    pub(crate) is_source_controller: bool,
    pub(crate) saddled: bool,
    pub(crate) attacking_alone: bool,
    pub(crate) defending_is_source_controller: bool,
    pub(crate) defending_is_opponent: bool,
    pub(crate) recipient: AttackedRecipientKind,
    pub(crate) types: &'a [CardType],
    pub(crate) subtypes: &'a [&'a str],
    pub(crate) power: i32,
    pub(crate) total_counters: u32,
    pub(crate) attacking_player_with_most_life: bool,
    pub(crate) attacking_opponent_with_most_life: bool,
    pub(crate) first_source_declared_attack_this_turn: bool,
    pub(crate) first_combat_phase_this_turn: bool,
}

// ---------------------------------------------------------------------------
// Public API
// ---------------------------------------------------------------------------

/// Check whether `ability` is an eligible `creature.attacks` shell for Wave 8 v6 lowering.
pub(crate) fn is_attack_trigger_shell(schema_version: u16, ability: &AbilityIR) -> bool {
    if schema_version < 6 || ability.event != "creature.attacks" {
        return false;
    }
    if !matches!(ability.active_zone.as_str(), "battlefield" | "graveyard" | "command") {
        return false;
    }
    if !ability.handlers.is_empty()
        || non_null_opt(&ability.cost_schema).is_some()
        || ability.destination.is_some()
        || parse_attack_live_limit(non_null_opt(&ability.trigger_limit)).is_none()
    {
        return false;
    }
    let has_modal = ability.effects.is_empty()
        && non_null_opt(&ability.target_schema)
            .and_then(Value::as_object)
            .is_some_and(|map| map.contains_key("modes"));
    if ability.effects.is_empty() && !has_modal {
        return false;
    }
    true
}

/// Strictly lower a v6 `creature.attacks` trigger into a typed [`LoweredAttackTrigger`].
///
/// Returns `Ok(None)` when `schema_version < 6` or the ability does not belong to any
/// Wave 8 Batch 2C family. Returns `Err(_)` for malformed / strictly invalid envelopes
/// within a recognized family (e.g. boolean used as integer, unknown key, zero count,
/// contradictory constraints). Returns `Ok(Some(lowered))` with a fail-closed
/// `diagnostic` when the envelope is valid but lacks an `AttackSubject` variant in the
/// current runtime.
pub(crate) fn lower_w8_attack_trigger(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<LoweredAttackTrigger>> {
    if !is_attack_trigger_shell(schema_version, ability) {
        return Ok(None);
    }
    let Some(condition) = non_null_opt(&ability.event_condition) else {
        return Ok(None);
    };
    let roster = match ability.active_zone.as_str() {
        "battlefield" => SourceRoster::Battlefield,
        "graveyard" => SourceRoster::Graveyard,
        "command" => SourceRoster::Command,
        _ => return Ok(None),
    };

    // Check top-level `any` for `SourceOrAttachedCreature` (Family 7c).
    if roster != SourceRoster::Command
        && let Some(lowered) = try_lower_source_or_attached(roster, condition)?
    {
        if non_null_opt(&ability.trigger_limit).is_some()
            || ability.has_coverage(super::COVERAGE_BATCH)
            || ability.has_coverage(super::COVERAGE_INTERVENING)
            || !ability.modes.is_empty()
        {
            return Err(LoweringError::native("source-or-attached attack requires an unguarded per-member trigger"));
        }
        return Ok(Some(lowered));
    }

    // Flatten nested `all` conjuncts strictly; reject non-array or empty `all`.
    let clauses = flatten_all_strict(condition)?;
    if clauses.is_empty() {
        return Ok(None);
    }

    // Explicit fail-closed guard: never mis-classify `defending_player_land_advantage_v1`
    // (e.g. *Aerial Surveyor*) as a generic `defending_player` relation.
    if clauses.iter().any(|c| {
        c.get("field").and_then(Value::as_str) == Some("defending_player_land_advantage_v1")
    }) {
        return Err(LoweringError::native(
            "defending_player_land_advantage_v1 requires a dedicated land-advantage attack fact",
        ));
    }

    let Some(live_limit) = parse_attack_live_limit(non_null_opt(&ability.trigger_limit)) else {
        return Ok(None);
    };

    // Family 1: `qualified_attack_match_count`
    if let Some(lowered) =
        try_lower_qualified_attack_batch(schema_version, roster, live_limit, &clauses)?
    {
        if matches!(lowered.native_subscription.as_ref().map(|sub| &sub.timing),
            Some(Timing::Attack { subject: AttackSubject::OpponentAttackRecipientGroup }))
        {
            if !ability.has_coverage(super::COVERAGE_BATCH) || !ability.modes.is_empty()
                || ability.target_schema.is_some()
                || !ability.has_capability("trigger.event.qualified_attack_batch")
                || !ability.has_capability("resolution.event_object.attack_characteristics")
                || !matches!(ability.effects.as_slice(), [effect] if effect == &json!({
                    "op": "apply_source_characteristics_until_end_of_turn",
                    "declared_attack_stats": 2, "minimum": 1, "keyword": "Menace"
                }))
            {
                return Err(LoweringError::native("opponent attack group requires its exact cohort result"));
            }
        } else if let AttackTriggerSpec::QualifiedAttackBatch(batch) = &lowered.spec
            && matches!(lowered.native_subscription.as_ref().map(|sub| &sub.timing),
                Some(Timing::Attack { subject: AttackSubject::QualifiedDeclaration { .. } }))
        {
            if !ability.has_coverage(super::COVERAGE_BATCH) || !ability.modes.is_empty() {
                return Err(LoweringError::native("counted attack requires an explicit declaration batch"));
            }
            if batch.extra_intervening.is_some()
                && (!ability.has_capability("trigger.event.eminence_source_present")
                    || !ability.has_coverage("command-or-battlefield-intervening-trigger")
                    || !ability.has_coverage(super::COVERAGE_INTERVENING)
                    || !ability.has_coverage(super::COVERAGE_PUBLIC_STATE_INTERVENING)
                    || ability.target_schema.is_some())
            {
                return Err(LoweringError::native("attack source-zone guard requires the exact Eminence envelope"));
            }
            if ability.effects.iter().any(depends_on_attack_representative)
                || ability.target_schema.as_ref().is_some_and(depends_on_attack_representative)
            {
                return Err(LoweringError::native("counted declaration cannot bind a representative as an effect operand"));
            }
        } else if matches!(&lowered.spec, AttackTriggerSpec::QualifiedAttackBatch(batch)
            if batch.comparison == AttackBatchComparison::AtLeast(2))
        {
            fn depends_on_member(value: &Value) -> bool {
                match value {
                    Value::Object(map) => map.values().any(depends_on_member),
                    Value::Array(values) => values.iter().any(depends_on_member),
                    Value::String(text) => text.starts_with("$event.") || text.starts_with("$context."),
                    _ => false,
                }
            }
            if !ability.has_coverage(super::COVERAGE_BATCH)
                || !ability.modes.is_empty()
                || ability.target_schema.as_ref().is_some_and(depends_on_member)
                || !matches!(ability.effects.as_slice(), [effect] if matches!(
                    effect.get("op").and_then(Value::as_str),
                    Some("draw" | "place_counters_on_targets" | "grant_keyword_until_end_of_turn" | "fixed_library_selection")
                ) && !depends_on_member(effect))
            {
                return Err(LoweringError::native("attack pair must have one independent result"));
            }
        } else if matches!(&lowered.spec, AttackTriggerSpec::QualifiedAttackBatch(batch)
            if matches!(batch.grouping, AttackBatchGrouping::Player | AttackBatchGrouping::PlayerOrPlaneswalker))
        {
            // The representative attacker identifies the group for replay only.
            // No effect can choose it as a recipient, amount or object binding.
            let fixed_effect = match ability.effects.as_slice() {
                [effect] if effect == &serde_json::json!({
                    "op": "draw", "count": 1, "player": "$controller", "private": true
                }) => true,
                [Value::Object(map)] => {
                    map.len() == 5
                        && map.get("op").and_then(Value::as_str) == Some("create_token")
                        && map.get("controller").and_then(Value::as_str) == Some("$controller")
                        && map.get("quantity").and_then(Value::as_u64) == Some(1)
                        && map.get("name").is_some_and(Value::is_string)
                        && map.get("characteristics").is_some_and(Value::is_object)
                }
                _ => false,
            };
            if !ability.has_coverage(super::COVERAGE_BATCH)
                || !ability.modes.is_empty()
                || ability.target_schema.is_some()
                || !fixed_effect
                || (matches!(&lowered.spec, AttackTriggerSpec::QualifiedAttackBatch(batch)
                        if batch.grouping == AttackBatchGrouping::PlayerOrPlaneswalker)
                    && !matches!(ability.effects.as_slice(), [effect] if effect == &json!({
                        "op": "draw", "count": 1, "player": "$controller", "private": true
                    })))
            {
                return Err(LoweringError::native(
                    "player attack grouping requires an untargeted controller draw or token",
                ));
            }
        }
        return Ok(Some(lowered));
    }

    // A Command source is admitted only by a counted declaration with a zone guard.
    // Only the qualified declaration parser consumes the live limit field.
    if roster == SourceRoster::Command || live_limit.is_some() {
        return Ok(None);
    }

    // Family 2: `attacker_saddled`
    if let Some(lowered) = try_lower_attacker_saddled(roster, &clauses)? {
        return Ok(Some(lowered));
    }

    // Family 3: `defending_player` / `attacked_recipient_kind`
    if let Some(lowered) = try_lower_defending_recipient(roster, &clauses)? {
        if ability.has_coverage(super::COVERAGE_BATCH) {
            return Err(LoweringError::native("direct attack observer requires per-member coverage"));
        }
        return Ok(Some(lowered));
    }

    // Family 4: `attacker_count >= N`
    if let Some(lowered) = try_lower_attacker_count(roster, &clauses)? {
        return Ok(Some(lowered));
    }

    // Family 5: `declared_attacker_total_power >= N`
    if let Some(lowered) = try_lower_total_power(roster, &clauses)? {
        return Ok(Some(lowered));
    }

    // Family 6: `attacking_alone` (Source, Controlled, QualifiedControlled, Attached)
    if let Some(lowered) = try_lower_attacking_alone(roster, &clauses)? {
        return Ok(Some(lowered));
    }

    // Family 7a/7b: `attacked_player_life_is_maximum` / `source_currently_attacks_player_with_most_life`
    if let Some(lowered) = try_lower_most_life(roster, &clauses)? {
        return Ok(Some(lowered));
    }

    // Wave 4F: single-clause lossless subjects (`Source`, `AttachedCreature`, `Controlled`).
    if let Some(lowered) = try_lower_simple_attack_subject(roster, ability, &clauses)? {
        return Ok(Some(lowered));
    }

    Ok(None)
}

pub(super) fn has_guarded_qualified_batch(value: &Value) -> bool {
    fn has_field(value: &Value, field: &str) -> bool {
        value.get("field").and_then(Value::as_str) == Some(field)
            || value.get("all").and_then(Value::as_array)
                .is_some_and(|values| values.iter().any(|value| has_field(value, field)))
    }
    has_field(value, "qualified_attack_match_count")
        && has_field(value, "fixed_public_state_condition")
}

fn depends_on_attack_representative(value: &Value) -> bool {
    match value {
        Value::Object(map) => map.values().any(depends_on_attack_representative),
        Value::Array(values) => values.iter().any(depends_on_attack_representative),
        Value::String(text) => text.starts_with("$event.") || text.starts_with("$context."),
        _ => false,
    }
}

/// Convenience hook for `lowering/triggers.rs`: returns `Ok(Some(AbilityKind))` only
/// when the trigger lowers losslessly to an existing validated `Subscription`, and
/// `Err(LoweringError::native(diag))` when a valid W8 family lacks runtime support.
pub(crate) fn lower_w8_attack_trigger_or_error(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    match lower_w8_attack_trigger(schema_version, ability)? {
        None => Ok(None),
        Some(lowered) => lowered.into_native_ability_kind().map(Some),
    }
}

// ---------------------------------------------------------------------------
// Helper matchers (pure, read-only)
// ---------------------------------------------------------------------------

/// Evaluate whether an attacker declaration member satisfies a lowered spec's
/// per-member predicates (batch count / total power are evaluated separately across
/// the full declaration).
pub(crate) fn matches_w8_attack_member(
    spec: &AttackTriggerSpec,
    facts: &AttackerFacts<'_>,
    declaration_attacker_count: u32,
    declaration_total_power: i32,
) -> bool {
    match spec {
        AttackTriggerSpec::QualifiedAttackBatch(batch) => {
            batch.controller_scope.matches(facts.is_source_controller)
                && batch
                    .grouping
                    .matches_recipient(facts.recipient, facts.defending_is_opponent)
                && (!batch.exclude_source || !facts.is_source)
        }
        AttackTriggerSpec::SourceAttackingSaddled => facts.is_source && facts.saddled,
        AttackTriggerSpec::DefendingRecipient {
            source_only,
            controller_scope,
            defending_player,
            recipient,
            attacker_filter,
        } => {
            (!*source_only || facts.is_source)
                && controller_scope.matches(facts.is_source_controller)
                && defending_player.matches(facts.defending_is_source_controller)
                && recipient.matches(facts.recipient)
                && attacker_filter
                    .as_ref()
                    .is_none_or(|filter| filter.matches(facts))
        }
        AttackTriggerSpec::SelfWithMinAttackers { minimum } => {
            facts.is_source && declaration_attacker_count >= *minimum
        }
        AttackTriggerSpec::ControlledWithMinAttackers {
            minimum,
            first_combat_phase_this_turn,
            ..
        } => {
            facts.is_source_controller
                && declaration_attacker_count >= *minimum
                && (!*first_combat_phase_this_turn || facts.first_combat_phase_this_turn)
        }
        AttackTriggerSpec::OpponentWithMinAttackers { minimum } => {
            !facts.is_source_controller && declaration_attacker_count >= *minimum
        }
        AttackTriggerSpec::SourceWithMinTotalPower { minimum } => {
            facts.is_source && declaration_total_power >= *minimum as i32
        }
        AttackTriggerSpec::SourceAttackingAlone => facts.is_source && facts.attacking_alone,
        AttackTriggerSpec::ControlledAlone => facts.is_source_controller && facts.attacking_alone,
        AttackTriggerSpec::QualifiedControlledAlone { filter } => {
            facts.is_source_controller && facts.attacking_alone && filter.matches(facts)
        }
        AttackTriggerSpec::AttachedAttackingAlone => {
            facts.is_attached_target && facts.attacking_alone
        }
        AttackTriggerSpec::SourceAttackingOpponentWithMostLife => {
            facts.is_source && facts.attacking_opponent_with_most_life
        }
        AttackTriggerSpec::SourceAttackingMostLife {
            first_declared_attack_this_turn,
        } => {
            facts.is_source
                && facts.attacking_player_with_most_life
                && (!*first_declared_attack_this_turn
                    || facts.first_source_declared_attack_this_turn)
        }
        AttackTriggerSpec::SourceOrAttachedCreature => facts.is_source || facts.is_attached_target,
        AttackTriggerSpec::Source => facts.is_source,
        AttackTriggerSpec::AttachedCreature => facts.is_attached_target,
        AttackTriggerSpec::Controlled { .. } => facts.is_source_controller,
    }
}

/// Check a pre-counted qualified-attack batch total against `spec.comparison`.
pub(crate) const fn matches_qualified_attack_batch_count(
    spec: &QualifiedAttackBatchSpec,
    matched_count: u32,
) -> bool {
    spec.comparison.matches(matched_count)
}

// ---------------------------------------------------------------------------
// Family 1: qualified_attack_match_count
// ---------------------------------------------------------------------------

fn try_lower_qualified_attack_batch(
    schema_version: u16,
    source_roster: SourceRoster,
    limit: Option<UsageLimit>,
    clauses: &[&Value],
) -> LoweringResult<Option<LoweredAttackTrigger>> {
    let batch_indices: Vec<usize> = clauses
        .iter()
        .enumerate()
        .filter_map(|(i, c)| {
            (c.get("field").and_then(Value::as_str) == Some("qualified_attack_match_count"))
                .then_some(i)
        })
        .collect();
    if batch_indices.is_empty() {
        return Ok(None);
    }
    if batch_indices.len() != 1 {
        return Err(LoweringError::native(
            "multiple qualified_attack_match_count clauses are not supported",
        ));
    }
    let batch_clause = clauses[batch_indices[0]];
    let batch_obj = has_exact_keys(
        batch_clause,
        &["attack_batch", "field", "op", "value"],
        "qualified_attack_match_count clause",
    )?;
    let op = exact_str(&batch_obj["op"], "qualified_attack_match_count.op")?;
    let threshold = exact_u32(&batch_obj["value"], "qualified_attack_match_count.value")?;
    if threshold == 0 {
        return Err(LoweringError::native(
            "qualified_attack_match_count threshold must be positive",
        ));
    }

    let ab_obj = batch_obj["attack_batch"].as_object().ok_or_else(|| {
        LoweringError::native("qualified_attack_match_count.attack_batch must be an object")
    })?;
    for req in ATTACK_BATCH_REQUIRED_KEYS {
        if !ab_obj.contains_key(*req) {
            return Err(LoweringError::native(format!(
                "attack_batch missing required key `{req}`"
            )));
        }
    }
    for key in ab_obj.keys() {
        if !ATTACK_BATCH_ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "attack_batch has unexpected key `{key}`"
            )));
        }
    }

    let batch_sv = exact_u32(&ab_obj["schema_version"], "attack_batch.schema_version")?;
    if !matches!(batch_sv, 1 | 2) {
        return Err(LoweringError::native(format!(
            "attack_batch.schema_version must be 1 or 2 (got {batch_sv})"
        )));
    }
    let grouping =
        AttackBatchGrouping::parse(exact_str(&ab_obj["grouping"], "attack_batch.grouping")?)?;
    let exclude_source = exact_bool(&ab_obj["exclude_source"], "attack_batch.exclude_source")?;

    let comparison = match op {
        "gte" => {
            if ab_obj.contains_key("exactly") {
                return Err(LoweringError::native(
                    "attack_batch with op=gte must not contain `exactly`",
                ));
            }
            let min_val = ab_obj.get("minimum").ok_or_else(|| {
                LoweringError::native("attack_batch with op=gte requires `minimum`")
            })?;
            let min = exact_u32(min_val, "attack_batch.minimum")?;
            if min == 0 || min != threshold {
                return Err(LoweringError::native(
                    "attack_batch.minimum must be positive and equal clause value",
                ));
            }
            AttackBatchComparison::AtLeast(min)
        }
        "eq" => {
            if batch_sv != 2 {
                return Err(LoweringError::native(
                    "attack_batch with op=eq requires attack_batch.schema_version == 2",
                ));
            }
            if ab_obj.contains_key("minimum") {
                return Err(LoweringError::native(
                    "attack_batch with op=eq must not contain `minimum`",
                ));
            }
            let exact_val = ab_obj.get("exactly").ok_or_else(|| {
                LoweringError::native("attack_batch with op=eq requires `exactly`")
            })?;
            let exactly = exact_u32(exact_val, "attack_batch.exactly")?;
            if exactly == 0 || exactly != threshold {
                return Err(LoweringError::native(
                    "attack_batch.exactly must be positive and equal clause value",
                ));
            }
            AttackBatchComparison::Exactly(exactly)
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported qualified_attack_match_count op `{other}`"
            )));
        }
    };

    let predicate = lower_attack_batch_query(&ab_obj["query"], schema_version)?;

    let mut controller_scope = AttackControllerScope::Any;
    let mut extra_intervening: Option<ExtraAttackIntervening> = None;
    for (i, clause) in clauses.iter().enumerate() {
        if i == batch_indices[0] {
            continue;
        }
        if is_controller_eq_source(clause) {
            if controller_scope != AttackControllerScope::Any {
                return Err(LoweringError::native(
                    "duplicate controller clause on qualified_attack_match_count",
                ));
            }
            controller_scope = AttackControllerScope::SourceController;
        } else if is_controller_ne_source(clause) {
            if controller_scope != AttackControllerScope::Any {
                return Err(LoweringError::native(
                    "duplicate controller clause on qualified_attack_match_count",
                ));
            }
            controller_scope = AttackControllerScope::Opponent;
        } else if clause.get("field").and_then(Value::as_str)
            == Some("fixed_public_state_condition")
        {
            if extra_intervening.is_some() {
                return Err(LoweringError::native(
                    "multiple fixed_public_state_condition clauses on qualified_attack_match_count",
                ));
            }
            extra_intervening = Some(parse_extra_public_state_condition(clause, schema_version)?);
        } else {
            return Err(LoweringError::native(format!(
                "unsupported extra clause on qualified_attack_match_count: {clause}"
            )));
        }
    }

    let spec = QualifiedAttackBatchSpec {
        schema_version: batch_sv as u8,
        grouping,
        comparison,
        exclude_source,
        controller_scope,
        source_roster,
        predicate,
        extra_intervening,
        limit,
    };

    let grouping = spec.grouping;
    let comparison = spec.comparison;
    let controller_scope = spec.controller_scope;
    let predicate_controller = spec.predicate.controller;
    let predicate_is_source = spec.predicate.is_source;
    let exclude_source = spec.exclude_source;
    let has_extra_intervening = spec.extra_intervening.is_some();
    Ok(Some(finish_lowered(
        AttackTriggerSpec::QualifiedAttackBatch(spec),
        || {
            let mut reasons = Vec::new();
            if grouping != AttackBatchGrouping::Declaration {
                reasons.push(format!("grouping {grouping:?}"));
            }
            if comparison != AttackBatchComparison::AtLeast(1) {
                reasons.push(format!("comparison {comparison:?}"));
            }
            if controller_scope == AttackControllerScope::Opponent {
                reasons.push("controller_scope Opponent".to_string());
            }
            if controller_scope == AttackControllerScope::SourceController
                && predicate_controller == ControllerRelation::Opponent
            {
                reasons.push(
                    "contradictory controller_scope SourceController and predicate controller Opponent"
                        .to_string(),
                );
            }
            if exclude_source && predicate_is_source {
                reasons.push("contradictory exclude_source and predicate.is_source".to_string());
            }
            if source_roster == SourceRoster::Graveyard {
                reasons.push("graveyard SourceRoster on Timing::Attack".to_string());
            }
            if has_extra_intervening {
                reasons.push("preserved extra_intervening evaluation".to_string());
            }
            format!(
                "qualified_attack_match_count ({grouping:?}, {comparison:?}) is not losslessly representable on AttackSubject::QualifiedBatch ({})",
                reasons.join(", ")
            )
        },
    )?))
}

/// Lower `attack_batch.query` via `lower_object_predicate_ext`, preserving
/// `state_predicate.modified` / `state_predicate.monstrous` booleans (which
/// exist on `ObjectStatePredicate` even though `predicates.rs` rejects non-null values).
fn lower_attack_batch_query(raw: &Value, schema_version: u16) -> LoweringResult<ObjectPredicate> {
    let obj = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("attack_batch.query must be an object"))?;

    let mut saved_modified: Option<bool> = None;
    let mut saved_monstrous: Option<bool> = None;
    let mut patched: Option<Value> = None;

    if let Some(sp_val) = obj.get("state_predicate")
        && !sp_val.is_null()
    {
        let sp_obj = sp_val
            .as_object()
            .ok_or_else(|| LoweringError::native("query.state_predicate must be an object"))?;
        let mut needs_patch = false;
        for key in STATE_PREDICATE_MODIFIED_KEYS {
            if let Some(v) = sp_obj.get(*key)
                && !v.is_null()
            {
                let b = exact_bool(v, &format!("query.state_predicate.{key}"))?;
                if *key == "modified" {
                    saved_modified = Some(b);
                } else {
                    saved_monstrous = Some(b);
                }
                needs_patch = true;
            }
        }
        if needs_patch {
            let mut cloned_query = obj.clone();
            let mut cloned_sp = sp_obj.clone();
            for key in STATE_PREDICATE_MODIFIED_KEYS {
                cloned_sp.remove(*key);
            }
            let sp_has_other_constraint = cloned_sp.iter().any(|(k, v)| match v {
                Value::Null => false,
                Value::Bool(false) if k == "entered_this_turn" => false,
                _ => true,
            });
            if sp_has_other_constraint {
                cloned_query.insert("state_predicate".to_string(), Value::Object(cloned_sp));
            } else {
                cloned_query.remove("state_predicate");
            }
            patched = Some(Value::Object(cloned_query));
        }
    }

    let query_ref = patched.as_ref().unwrap_or(raw);
    let mut predicate = lower_object_predicate_ext(
        query_ref,
        Some(&[Zone::Battlefield]),
        Some(ControllerRelation::Any),
        Some(false),
        schema_version,
        true,
        true,
        false,
    )?;

    if saved_modified.is_some() || saved_monstrous.is_some() {
        let mut state = predicate.state_predicate.unwrap_or(ObjectStatePredicate {
            equipped: None,
            enchanted: None,
            other_aura: false,
            goaded: None,
            entered_this_turn: None,
            modified: None,
            monstrous: None,
            face_down: None,
            suspended: None,
            has_any_counter: None,
            counter_absence: None,
            counter_minimum: None,
        });
        if let Some(m) = saved_modified {
            state.modified = Some(m);
        }
        if let Some(m) = saved_monstrous {
            state.monstrous = Some(m);
        }
        predicate.state_predicate = Some(state);
    }

    predicate
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    if predicate.zones != [Zone::Battlefield] {
        return Err(LoweringError::native(
            "qualified_attack_match_count query must be scoped to battlefield",
        ));
    }
    Ok(predicate)
}

fn parse_extra_public_state_condition(
    clause: &Value,
    schema_version: u16,
) -> LoweringResult<ExtraAttackIntervening> {
    let outer = has_exact_keys(
        clause,
        &["condition", "field", "op", "value"],
        "fixed_public_state_condition clause",
    )?;
    if exact_str(&outer["op"], "fixed_public_state_condition.op")? != "truthy"
        || !exact_bool(&outer["value"], "fixed_public_state_condition.value")?
    {
        return Err(LoweringError::native(
            "fixed_public_state_condition requires op=truthy and value=true",
        ));
    }
    let inner = has_exact_keys(
        &outer["condition"],
        PUBLIC_STATE_CONDITION_KEYS,
        "fixed_public_state_condition.condition",
    )?;
    let cond_sv = exact_u32(
        &inner["schema_version"],
        "fixed_public_state_condition.schema_version",
    )?;
    if cond_sv != 2 {
        return Err(LoweringError::native(format!(
            "fixed_public_state_condition.schema_version must be 2 (got {cond_sv})"
        )));
    }
    let kind = exact_str(&inner["kind"], "fixed_public_state_condition.kind")?;
    match kind {
        "query_count_at_least" => {
            if !inner["predicate"].is_null() || !inner["counter_name"].is_null() {
                return Err(LoweringError::native(
                    "query_count_at_least requires null predicate and counter_name",
                ));
            }
            let minimum = exact_i32(&inner["amount"], "query_count_at_least.amount")?;
            if minimum <= 0 {
                return Err(LoweringError::native(
                    "query_count_at_least.amount must be positive",
                ));
            }
            let quantity = lower_public_query(&inner["quantity"], schema_version)?;
            Ok(ExtraAttackIntervening::QueryCountAtLeast { quantity, minimum })
        }
        "source_matches_query" => {
            if !inner["amount"].is_null()
                || !inner["counter_name"].is_null()
                || !inner["quantity"].is_null()
            {
                return Err(LoweringError::native(
                    "source_matches_query requires null amount, counter_name, and quantity",
                ));
            }
            let pred = inner["predicate"].as_object().ok_or_else(|| {
                LoweringError::native("source_matches_query.predicate must be an object")
            })?;
            // Reject any non-default filter key other than `zones` so nothing is dropped.
            for (k, v) in pred {
                if k == "zones" {
                    continue;
                }
                let is_default = match v {
                    Value::Null => true,
                    Value::Bool(false) => true,
                    Value::Array(a) => a.is_empty(),
                    _ => false,
                };
                let recognized_default = match k.as_str() {
                    "include_phased_out" => v == &Value::Bool(false),
                    "colors_all" | "colors_any" | "excluded_types" | "keywords_all"
                    | "subtypes_all" | "supertypes_all" | "types_all" | "types_any" =>
                        v.as_array().is_some_and(Vec::is_empty),
                    "controller" | "exclude_ref" | "known_to_actor" | "owner"
                    | "tapped" | "token" => v.is_null(),
                    _ => false,
                };
                if !is_default || !recognized_default {
                    return Err(LoweringError::native(format!(
                        "source_matches_query.predicate has unsupported constraint `{k}`"
                    )));
                }
            }
            let raw_zones = pred.get("zones").and_then(Value::as_array).ok_or_else(|| {
                LoweringError::native("source_matches_query.predicate.zones must be an array")
            })?;
            if raw_zones.is_empty() {
                return Err(LoweringError::native(
                    "source_matches_query.predicate.zones must be non-empty",
                ));
            }
            let mut zones = Vec::with_capacity(raw_zones.len());
            for z in raw_zones {
                let z_name = exact_str(z, "source_matches_query.predicate.zones[]")?;
                let parsed = match z_name {
                    "battlefield" => Zone::Battlefield,
                    "command" => Zone::Command,
                    "graveyard" => Zone::Graveyard,
                    "hand" => Zone::Hand,
                    "exile" => Zone::Exile,
                    "library" => Zone::Library,
                    "stack" => Zone::Stack,
                    other => {
                        return Err(LoweringError::native(format!(
                            "unsupported source_matches_query zone `{other}`"
                        )));
                    }
                };
                zones.push(parsed);
            }
            Ok(ExtraAttackIntervening::SourceMatchesZones { zones })
        }
        other => Err(LoweringError::native(format!(
            "unsupported extra fixed_public_state_condition kind `{other}`"
        ))),
    }
}

// ---------------------------------------------------------------------------
// Family 2: attacker_saddled
// ---------------------------------------------------------------------------

fn try_lower_attacker_saddled(
    source_roster: SourceRoster,
    clauses: &[&Value],
) -> LoweringResult<Option<LoweredAttackTrigger>> {
    let saddled_hits = clauses
        .iter()
        .filter(|c| c.get("field").and_then(Value::as_str) == Some("attacker_saddled"))
        .count();
    if saddled_hits == 0 {
        return Ok(None);
    }
    if source_roster != SourceRoster::Battlefield {
        return Err(LoweringError::native(
            "attacker_saddled trigger requires active_zone == battlefield",
        ));
    }
    if saddled_hits != 1 || clauses.len() != 2 {
        return Err(LoweringError::native(
            "attacker_saddled trigger requires exact [card == $source.ref, attacker_saddled eq true]",
        ));
    }
    let has_src = clauses.iter().any(|c| is_source_eq_ref(c));
    let saddled_clause = clauses
        .iter()
        .find(|c| c.get("field").and_then(Value::as_str) == Some("attacker_saddled"))
        .expect("checked count == 1");
    let map = has_exact_keys(
        saddled_clause,
        &["field", "op", "value"],
        "attacker_saddled clause",
    )?;
    if exact_str(&map["op"], "attacker_saddled.op")? != "eq"
        || !exact_bool(&map["value"], "attacker_saddled.value")?
        || !has_src
    {
        return Err(LoweringError::native(
            "attacker_saddled trigger requires exact [card == $source.ref, attacker_saddled eq true]",
        ));
    }
    finish_lowered(AttackTriggerSpec::SourceAttackingSaddled, || {
        "attacker_saddled requires AttackSubject::SourceSaddled and a saddled fact on attack declarations".to_string()
    })
    .map(Some)
}

// ---------------------------------------------------------------------------
// Family 3: defending_player + attacked_recipient_kind
// ---------------------------------------------------------------------------

fn try_lower_defending_recipient(
    source_roster: SourceRoster,
    clauses: &[&Value],
) -> LoweringResult<Option<LoweredAttackTrigger>> {
    let has_defending = clauses
        .iter()
        .any(|c| c.get("field").and_then(Value::as_str) == Some("defending_player"));
    let has_recipient = clauses
        .iter()
        .any(|c| c.get("field").and_then(Value::as_str) == Some("attacked_recipient_kind"));
    if !has_defending && !has_recipient {
        return Ok(None);
    }
    if source_roster != SourceRoster::Battlefield {
        return Err(LoweringError::native(
            "defending_player/attacked_recipient_kind trigger requires active_zone == battlefield",
        ));
    }

    let mut source_only = false;
    let mut controller_scope = AttackControllerScope::Any;
    let mut defending_player = DefendingPlayerRelation::Any;
    let mut saw_defending = false;
    let mut recipient = AttackedRecipientKind::Any;
    let mut saw_recipient = false;
    let mut char_clauses: Vec<&Value> = Vec::new();

    for clause in clauses {
        let field = clause
            .get("field")
            .and_then(Value::as_str)
            .ok_or_else(|| LoweringError::native("attack trigger clause missing string field"))?;
        match field {
            "card" if is_source_eq_ref(clause) => {
                if source_only {
                    return Err(LoweringError::native(
                        "duplicate card == $source.ref clause",
                    ));
                }
                source_only = true;
            }
            "controller" if is_controller_eq_source(clause) => {
                if controller_scope != AttackControllerScope::Any {
                    return Err(LoweringError::native("duplicate controller clause"));
                }
                controller_scope = AttackControllerScope::SourceController;
            }
            "controller" if is_controller_ne_source(clause) => {
                if controller_scope != AttackControllerScope::Any {
                    return Err(LoweringError::native("duplicate controller clause"));
                }
                controller_scope = AttackControllerScope::Opponent;
            }
            "defending_player" => {
                if saw_defending {
                    return Err(LoweringError::native("duplicate defending_player clause"));
                }
                saw_defending = true;
                defending_player = parse_defending_player(clause)?;
            }
            "attacked_recipient_kind" => {
                if saw_recipient {
                    return Err(LoweringError::native(
                        "duplicate attacked_recipient_kind clause",
                    ));
                }
                saw_recipient = true;
                recipient = parse_attacked_recipient_kind(clause)?;
            }
            f if ATTACKER_CHAR_FIELDS.contains(&f) => char_clauses.push(*clause),
            other => {
                return Err(LoweringError::native(format!(
                    "unsupported clause `{other}` on defending_player/attacked_recipient_kind trigger"
                )));
            }
        }
    }

    if source_only && controller_scope != AttackControllerScope::Any {
        return Err(LoweringError::native(
            "conflicting card == $source.ref and controller clauses",
        ));
    }
    let attacker_filter = if source_only && recipient == AttackedRecipientKind::Battle
        && matches!(char_clauses.as_slice(), [node] if **node == json!({
            "field": "attacker_characteristics_version", "op": "eq", "value": 1
        }))
    {
        None
    } else {
        parse_attacker_characteristics(&char_clauses)?
    };

    let has_attacker_filter = attacker_filter.is_some();
    Ok(Some(finish_lowered(
        AttackTriggerSpec::DefendingRecipient {
            source_only,
            controller_scope,
            defending_player,
            recipient,
            attacker_filter,
        },
        || {
            let mut reasons = Vec::new();
            if source_only {
                reasons.push("source_only".to_string());
            }
            if has_attacker_filter {
                reasons.push("attacker_characteristics_* filter".to_string());
            }
            if !matches!(
                recipient,
                AttackedRecipientKind::Any | AttackedRecipientKind::PlayerOrPlaneswalkerOrBattle
            ) {
                reasons.push(format!("attacked_recipient_kind ({recipient:?})"));
            }
            if defending_player == DefendingPlayerRelation::Any {
                reasons.push("defending_player Any".to_string());
            } else if !matches!(
                (defending_player, controller_scope),
                (
                    DefendingPlayerRelation::SourceController,
                    AttackControllerScope::Any | AttackControllerScope::Opponent
                ) | (
                    DefendingPlayerRelation::NotSourceController,
                    AttackControllerScope::Any
                )
            ) {
                reasons.push(format!(
                    "controller_scope {controller_scope:?} with defending_player {defending_player:?}"
                ));
            }
            format!(
                "defending_player/attacked_recipient_kind is not losslessly representable on AttackSubject::DefendingRecipient ({})",
                reasons.join(", ")
            )
        },
    )?))
}

fn parse_defending_player(clause: &Value) -> LoweringResult<DefendingPlayerRelation> {
    let map = has_exact_keys(clause, &["field", "op", "value"], "defending_player clause")?;
    let op = exact_str(&map["op"], "defending_player.op")?;
    let val = exact_str(&map["value"], "defending_player.value")?;
    if val != "$source.controller" {
        return Err(LoweringError::native(format!(
            "unsupported defending_player target `{val}` (expected `$source.controller`)"
        )));
    }
    match op {
        "eq" => Ok(DefendingPlayerRelation::SourceController),
        "ne" => Ok(DefendingPlayerRelation::NotSourceController),
        other => Err(LoweringError::native(format!(
            "unsupported defending_player op `{other}`"
        ))),
    }
}

fn parse_attacked_recipient_kind(clause: &Value) -> LoweringResult<AttackedRecipientKind> {
    let map = has_exact_keys(
        clause,
        &["field", "op", "value"],
        "attacked_recipient_kind clause",
    )?;
    let op = exact_str(&map["op"], "attacked_recipient_kind.op")?;
    match op {
        "eq" => match exact_str(&map["value"], "attacked_recipient_kind.value")? {
            "player" => Ok(AttackedRecipientKind::Player),
            "planeswalker" => Ok(AttackedRecipientKind::Planeswalker),
            "battle" => Ok(AttackedRecipientKind::Battle),
            other => Err(LoweringError::native(format!(
                "unsupported attacked_recipient_kind `{other}`"
            ))),
        },
        "in" => {
            let items = map["value"].as_array().ok_or_else(|| {
                LoweringError::native("attacked_recipient_kind with op=in requires an array")
            })?;
            let mut kinds = BTreeSet::new();
            for item in items {
                kinds.insert(exact_str(item, "attacked_recipient_kind.value[]")?);
            }
            match kinds.into_iter().collect::<Vec<_>>().as_slice() {
                ["planeswalker", "player"] => Ok(AttackedRecipientKind::PlayerOrPlaneswalker),
                ["battle", "planeswalker", "player"] => {
                    Ok(AttackedRecipientKind::PlayerOrPlaneswalkerOrBattle)
                }
                ["player"] => Ok(AttackedRecipientKind::Player),
                ["planeswalker"] => Ok(AttackedRecipientKind::Planeswalker),
                ["battle"] => Ok(AttackedRecipientKind::Battle),
                _ => Err(LoweringError::native(
                    "unsupported attacked_recipient_kind `in` set",
                )),
            }
        }
        other => Err(LoweringError::native(format!(
            "unsupported attacked_recipient_kind op `{other}`"
        ))),
    }
}

// ---------------------------------------------------------------------------
// Family 4: attacker_count >= N
// ---------------------------------------------------------------------------

fn try_lower_attacker_count(
    source_roster: SourceRoster,
    clauses: &[&Value],
) -> LoweringResult<Option<LoweredAttackTrigger>> {
    let count_indices: Vec<usize> = clauses
        .iter()
        .enumerate()
        .filter_map(|(i, c)| {
            (c.get("field").and_then(Value::as_str) == Some("attacker_count")).then_some(i)
        })
        .collect();
    if count_indices.is_empty() {
        return Ok(None);
    }
    if count_indices.len() != 1 {
        return Err(LoweringError::native("duplicate attacker_count clause"));
    }
    let count_map = has_exact_keys(
        clauses[count_indices[0]],
        &["field", "op", "value"],
        "attacker_count clause",
    )?;
    if exact_str(&count_map["op"], "attacker_count.op")? != "gte" {
        return Err(LoweringError::native("attacker_count requires op=gte"));
    }
    let minimum = exact_u32(&count_map["value"], "attacker_count.value")?;
    if minimum == 0 {
        return Err(LoweringError::native(
            "attacker_count minimum must be positive",
        ));
    }

    let mut has_src = false;
    let mut controller_scope = AttackControllerScope::Any;
    let mut first_combat_phase = false;
    for (i, clause) in clauses.iter().enumerate() {
        if i == count_indices[0] {
            continue;
        }
        if is_source_eq_ref(clause) {
            if has_src {
                return Err(LoweringError::native(
                    "duplicate card == $source.ref clause",
                ));
            }
            has_src = true;
        } else if is_controller_eq_source(clause) {
            if controller_scope != AttackControllerScope::Any {
                return Err(LoweringError::native("duplicate controller clause"));
            }
            controller_scope = AttackControllerScope::SourceController;
        } else if is_controller_ne_source(clause) {
            if controller_scope != AttackControllerScope::Any {
                return Err(LoweringError::native("duplicate controller clause"));
            }
            controller_scope = AttackControllerScope::Opponent;
        } else if is_truthy_true(clause, "first_combat_phase_this_turn") {
            if first_combat_phase {
                return Err(LoweringError::native(
                    "duplicate first_combat_phase_this_turn clause",
                ));
            }
            first_combat_phase = true;
        } else {
            return Err(LoweringError::native(format!(
                "unsupported extra clause on attacker_count trigger: {clause}"
            )));
        }
    }

    if has_src && controller_scope == AttackControllerScope::Any && !first_combat_phase {
        if source_roster != SourceRoster::Battlefield {
            return Err(LoweringError::native(
                "self attacker_count trigger requires active_zone == battlefield",
            ));
        }
        return Ok(Some(finish_lowered(
            AttackTriggerSpec::SelfWithMinAttackers { minimum },
            || "SelfWithMinAttackers failed native subscription mapping".to_string(),
        )?));
    }

    match (has_src, controller_scope) {
        (false, AttackControllerScope::SourceController) => {
            Ok(Some(finish_lowered(
                AttackTriggerSpec::ControlledWithMinAttackers {
                    minimum,
                    source_roster,
                    first_combat_phase_this_turn: first_combat_phase,
                },
                || {
                    let mut reasons = Vec::new();
                    if source_roster == SourceRoster::Graveyard {
                        reasons.push("graveyard SourceRoster on Timing::Attack".to_string());
                    }
                    if first_combat_phase {
                        reasons.push("first_combat_phase_this_turn guard".to_string());
                    }
                    if u8::try_from(minimum).is_err() {
                        reasons.push(format!("minimum {minimum} exceeds u8 range"));
                    }
                    format!(
                        "controlled attacker_count >= {minimum} is not losslessly representable on AttackSubject::ControlledWithMinAttackers ({})",
                        reasons.join(", ")
                    )
                },
            )?))
        }
        (false, AttackControllerScope::Opponent) if !first_combat_phase => {
            if source_roster != SourceRoster::Battlefield {
                return Err(LoweringError::native(
                    "opponent attacker_count trigger requires active_zone == battlefield",
                ));
            }
            Ok(Some(LoweredAttackTrigger {
                spec: AttackTriggerSpec::OpponentWithMinAttackers { minimum },
                native_subscription: None,
                diagnostic: Some(format!(
                    "opponent attacker_count >= {minimum} requires AttackSubject::OpponentWithMinAttackers"
                )),
            }))
        }
        _ => Err(LoweringError::native(
            "unsupported attacker_count subject/guard combination",
        )),
    }
}

// ---------------------------------------------------------------------------
// Family 5: declared_attacker_total_power >= N
// ---------------------------------------------------------------------------

fn try_lower_total_power(
    source_roster: SourceRoster,
    clauses: &[&Value],
) -> LoweringResult<Option<LoweredAttackTrigger>> {
    let power_hits = clauses
        .iter()
        .filter(|c| c.get("field").and_then(Value::as_str) == Some("declared_attacker_total_power"))
        .count();
    if power_hits == 0 {
        return Ok(None);
    }
    if source_roster != SourceRoster::Battlefield {
        return Err(LoweringError::native(
            "declared_attacker_total_power trigger requires active_zone == battlefield",
        ));
    }
    if power_hits != 1 || clauses.len() != 2 || !clauses.iter().any(|c| is_source_eq_ref(c)) {
        return Err(LoweringError::native(
            "declared_attacker_total_power requires exact [card == $source.ref, declared_attacker_total_power >= N]",
        ));
    }
    let power_clause = clauses
        .iter()
        .find(|c| c.get("field").and_then(Value::as_str) == Some("declared_attacker_total_power"))
        .expect("checked count == 1");
    let map = has_exact_keys(
        power_clause,
        &["field", "op", "value"],
        "declared_attacker_total_power clause",
    )?;
    if exact_str(&map["op"], "declared_attacker_total_power.op")? != "gte" {
        return Err(LoweringError::native(
            "declared_attacker_total_power requires op=gte",
        ));
    }
    let minimum = exact_u32(&map["value"], "declared_attacker_total_power.value")?;
    if minimum == 0 {
        return Err(LoweringError::native(
            "declared_attacker_total_power minimum must be positive",
        ));
    }
    Ok(Some(finish_lowered(
        AttackTriggerSpec::SourceWithMinTotalPower { minimum },
        || format!("declared_attacker_total_power >= {minimum} failed native subscription mapping"),
    )?))
}

// ---------------------------------------------------------------------------
// Family 6: attacking_alone
// ---------------------------------------------------------------------------

fn try_lower_attacking_alone(
    source_roster: SourceRoster,
    clauses: &[&Value],
) -> LoweringResult<Option<LoweredAttackTrigger>> {
    let alone_hits = clauses
        .iter()
        .filter(|c| c.get("field").and_then(Value::as_str) == Some("attacking_alone"))
        .count();
    if alone_hits == 0 {
        return Ok(None);
    }
    if source_roster != SourceRoster::Battlefield {
        return Err(LoweringError::native(
            "attacking_alone trigger requires active_zone == battlefield",
        ));
    }
    if alone_hits != 1 {
        return Err(LoweringError::native("duplicate attacking_alone clause"));
    }
    let alone_clause = clauses
        .iter()
        .find(|c| c.get("field").and_then(Value::as_str) == Some("attacking_alone"))
        .expect("checked count == 1");
    if !is_truthy_true(alone_clause, "attacking_alone") {
        return Err(LoweringError::native(
            "attacking_alone requires op=truthy and strict bool value=true",
        ));
    }

    let mut has_src = false;
    let mut has_ctrl = false;
    let mut has_attached = false;
    let mut char_clauses: Vec<&Value> = Vec::new();
    for clause in clauses {
        if std::ptr::eq(*clause, *alone_clause) {
            continue;
        }
        if is_source_eq_ref(clause) {
            if has_src {
                return Err(LoweringError::native(
                    "duplicate card == $source.ref clause",
                ));
            }
            has_src = true;
        } else if is_controller_eq_source(clause) {
            if has_ctrl {
                return Err(LoweringError::native(
                    "duplicate controller == $source.controller clause",
                ));
            }
            has_ctrl = true;
        } else if is_attached_target_clause(clause) {
            if has_attached {
                return Err(LoweringError::native(
                    "duplicate source_attachment_target_ref clause",
                ));
            }
            has_attached = true;
        } else if clause
            .get("field")
            .and_then(Value::as_str)
            .is_some_and(|f| ATTACKER_CHAR_FIELDS.contains(&f))
        {
            char_clauses.push(*clause);
        } else {
            return Err(LoweringError::native(format!(
                "unsupported extra clause on attacking_alone trigger: {clause}"
            )));
        }
    }

    let filter = parse_attacker_characteristics(&char_clauses)?;
    match (has_src, has_ctrl, has_attached, filter) {
        (true, false, false, None) => Ok(Some(finish_lowered(
            AttackTriggerSpec::SourceAttackingAlone,
            || "SourceAttackingAlone failed native subscription mapping".to_string(),
        )?)),
        (false, true, false, None) => Ok(Some(finish_lowered(
            AttackTriggerSpec::ControlledAlone,
            || "ControlledAlone failed native subscription mapping".to_string(),
        )?)),
        (false, true, false, Some(filter)) => {
            let min_total_counters = filter.min_total_counters;
            Ok(Some(finish_lowered(
                AttackTriggerSpec::QualifiedControlledAlone { filter },
                || {
                    if let Some(n) = min_total_counters.filter(|&n| n > 1) {
                        format!(
                            "QualifiedControlledAlone with min_total_counters >= {n} is not losslessly representable on ObjectPredicate"
                        )
                    } else {
                        "QualifiedControlledAlone failed native subscription mapping".to_string()
                    }
                },
            )?))
        }
        (false, false, true, None) => Ok(Some(finish_lowered(
            AttackTriggerSpec::AttachedAttackingAlone,
            || "AttachedAttackingAlone failed native subscription mapping".to_string(),
        )?)),
        _ => Err(LoweringError::native(
            "unsupported attacking_alone subject/characteristics combination",
        )),
    }
}

// ---------------------------------------------------------------------------
// Family 7: SourceAttackingOpponentWithMostLife / SourceAttackingMostLife /
//           SourceOrAttachedCreature
// ---------------------------------------------------------------------------

fn try_lower_most_life(
    source_roster: SourceRoster,
    clauses: &[&Value],
) -> LoweringResult<Option<LoweredAttackTrigger>> {
    let has_opp_max = clauses
        .iter()
        .any(|c| c.get("field").and_then(Value::as_str) == Some("attacked_player_life_is_maximum"));
    let has_any_max = clauses.iter().any(|c| {
        c.get("field").and_then(Value::as_str)
            == Some("source_currently_attacks_player_with_most_life")
    });
    if !has_opp_max && !has_any_max {
        return Ok(None);
    }
    if source_roster != SourceRoster::Battlefield {
        return Err(LoweringError::native(
            "most-life attack trigger requires active_zone == battlefield",
        ));
    }
    if has_opp_max && has_any_max {
        return Err(LoweringError::native(
            "conflicting attacked_player_life_is_maximum and source_currently_attacks_player_with_most_life",
        ));
    }

    let mut has_src = false;
    let mut first_attack = false;
    let mut saw_flag = false;
    for clause in clauses {
        if is_source_eq_ref(clause) {
            if has_src {
                return Err(LoweringError::native(
                    "duplicate card == $source.ref clause",
                ));
            }
            has_src = true;
        } else if clause.get("field").and_then(Value::as_str)
            == Some("first_source_declared_attack_this_turn")
        {
            let map = has_exact_keys(
                clause,
                &["field", "op", "value"],
                "first_source_declared_attack_this_turn clause",
            )?;
            if exact_str(&map["op"], "first_source_declared_attack_this_turn.op")? != "eq"
                || !exact_bool(
                    &map["value"],
                    "first_source_declared_attack_this_turn.value",
                )?
            {
                return Err(LoweringError::native(
                    "first_source_declared_attack_this_turn requires op=eq and value=true",
                ));
            }
            first_attack = true;
        } else if has_opp_max && is_truthy_true(clause, "attacked_player_life_is_maximum") {
            if saw_flag {
                return Err(LoweringError::native(
                    "duplicate attacked_player_life_is_maximum clause",
                ));
            }
            saw_flag = true;
        } else if has_any_max
            && is_truthy_true(clause, "source_currently_attacks_player_with_most_life")
        {
            if saw_flag {
                return Err(LoweringError::native(
                    "duplicate source_currently_attacks_player_with_most_life clause",
                ));
            }
            saw_flag = true;
        } else {
            return Err(LoweringError::native(format!(
                "unsupported clause on most-life attack trigger: {clause}"
            )));
        }
    }

    if !has_src || !saw_flag {
        return Err(LoweringError::native(
            "most-life attack trigger requires card == $source.ref and truthy true life check",
        ));
    }

    if has_opp_max {
        if first_attack {
            return Err(LoweringError::native(
                "attacked_player_life_is_maximum does not combine with first_source_declared_attack_this_turn",
            ));
        }
        return Ok(Some(finish_lowered(
            AttackTriggerSpec::SourceAttackingOpponentWithMostLife,
            || "SourceAttackingOpponentWithMostLife failed native subscription mapping".to_string(),
        )?));
    }

    if first_attack {
        return Ok(Some(LoweredAttackTrigger {
            spec: AttackTriggerSpec::SourceAttackingMostLife {
                first_declared_attack_this_turn: true,
            },
            native_subscription: None,
            diagnostic: Some(
                "Scourge-style most-life trigger with first_source_declared_attack_this_turn requires first-attack-per-turn guard on AttackSubject::SourceAttackingMostLife"
                    .to_string(),
            ),
        }));
    }

    Ok(Some(finish_lowered(
        AttackTriggerSpec::SourceAttackingMostLife {
            first_declared_attack_this_turn: false,
        },
        || "SourceAttackingMostLife failed native subscription mapping".to_string(),
    )?))
}

fn try_lower_source_or_attached(
    source_roster: SourceRoster,
    condition: &Value,
) -> LoweringResult<Option<LoweredAttackTrigger>> {
    let Some(map) = condition.as_object() else {
        return Ok(None);
    };
    if map.len() != 1 {
        return Ok(None);
    }
    let Some(raw_branches) = map.get("any") else {
        return Ok(None);
    };
    let branches = raw_branches
        .as_array()
        .ok_or_else(|| LoweringError::native("`any` attack condition must be an array"))?;
    if branches.len() != 2 {
        return Ok(None);
    }
    let matches_pair = (is_source_eq_ref(&branches[0]) && is_attached_target_clause(&branches[1]))
        || (is_attached_target_clause(&branches[0]) && is_source_eq_ref(&branches[1]));
    if !matches_pair {
        return Ok(None);
    }
    if source_roster != SourceRoster::Battlefield {
        return Err(LoweringError::native(
            "SourceOrAttachedCreature trigger requires active_zone == battlefield",
        ));
    }
    finish_lowered(AttackTriggerSpec::SourceOrAttachedCreature, || {
        "source-or-attached attack subscription is unavailable".to_owned()
    }).map(Some)
}

// ---------------------------------------------------------------------------
// Wave 4F: single-clause lossless subjects (Source, AttachedCreature, Controlled)
// ---------------------------------------------------------------------------

fn try_lower_simple_attack_subject(
    source_roster: SourceRoster,
    ability: &AbilityIR,
    clauses: &[&Value],
) -> LoweringResult<Option<LoweredAttackTrigger>> {
    if clauses.len() != 1 {
        return Ok(None);
    }
    let clause = clauses[0];
    let one_or_more = ability.has_coverage("one_or_more_event_batch");

    let spec = if is_source_eq_ref(clause) {
        if source_roster != SourceRoster::Battlefield {
            return Err(LoweringError::native(
                "AttackSubject::Source trigger requires active_zone == battlefield",
            ));
        }
        if one_or_more {
            return Err(LoweringError::native(
                "AttackSubject::Source does not support one_or_more_event_batch cardinality",
            ));
        }
        AttackTriggerSpec::Source
    } else if is_attached_target_clause(clause) {
        if source_roster != SourceRoster::Battlefield {
            return Err(LoweringError::native(
                "AttackSubject::AttachedCreature trigger requires active_zone == battlefield",
            ));
        }
        if one_or_more {
            return Err(LoweringError::native(
                "AttackSubject::AttachedCreature does not support one_or_more_event_batch cardinality",
            ));
        }
        AttackTriggerSpec::AttachedCreature
    } else if is_controller_eq_source(clause) {
        if source_roster != SourceRoster::Battlefield {
            return Err(LoweringError::native(
                "AttackSubject::Controlled trigger requires active_zone == battlefield",
            ));
        }
        AttackTriggerSpec::Controlled { one_or_more }
    } else {
        return Ok(None);
    };

    Ok(Some(finish_lowered(spec, || {
        "simple attack subject failed native subscription mapping".to_string()
    })?))
}

// ---------------------------------------------------------------------------
// Shared strict JSON helpers
// ---------------------------------------------------------------------------

fn non_null_opt(value: &Option<Value>) -> Option<&Value> {
    value.as_ref().filter(|v| !v.is_null())
}

fn parse_attack_live_limit(raw: Option<&Value>) -> Option<Option<UsageLimit>> {
    let Some(raw) = raw else {
        return Some(None);
    };
    if exact_json_eq(raw, &json!({ "kind": "once_per_turn", "schema_version": 1 })) {
        Some(Some(UsageLimit::OncePerTurnLiveIncarnation))
    } else {
        None
    }
}

fn flatten_all_strict<'a>(node: &'a Value) -> LoweringResult<Vec<&'a Value>> {
    let mut out = Vec::new();
    flatten_all_inner(node, &mut out, 0)?;
    Ok(out)
}

fn flatten_all_inner<'a>(
    node: &'a Value,
    out: &mut Vec<&'a Value>,
    depth: u8,
) -> LoweringResult<()> {
    if depth > 8 {
        return Err(LoweringError::native(
            "attack trigger condition nesting exceeds limit (8)",
        ));
    }
    let map = node
        .as_object()
        .ok_or_else(|| LoweringError::native("attack trigger condition must be an object"))?;
    if let Some(children) = map.get("all") {
        if map.len() != 1 {
            return Err(LoweringError::native(
                "attack trigger `all` node must not contain sibling keys",
            ));
        }
        let items = children
            .as_array()
            .ok_or_else(|| LoweringError::native("attack trigger `all` must be an array"))?;
        if items.is_empty() {
            return Err(LoweringError::native(
                "attack trigger `all` must be non-empty",
            ));
        }
        for item in items {
            flatten_all_inner(item, out, depth + 1)?;
        }
    } else {
        out.push(node);
    }
    Ok(())
}

fn is_source_eq_ref(node: &Value) -> bool {
    exact_json_eq(
        node,
        &json!({ "field": "card", "op": "eq", "value": "$source.ref" }),
    )
}

fn is_controller_eq_source(node: &Value) -> bool {
    exact_json_eq(
        node,
        &json!({ "field": "controller", "op": "eq", "value": "$source.controller" }),
    )
}

fn is_controller_ne_source(node: &Value) -> bool {
    exact_json_eq(
        node,
        &json!({ "field": "controller", "op": "ne", "value": "$source.controller" }),
    )
}

fn is_attached_target_clause(node: &Value) -> bool {
    exact_json_eq(
        node,
        &json!({ "field": "source_attachment_target_ref", "op": "eq", "value": "$context.card" }),
    )
}

fn is_truthy_true(node: &Value, field: &str) -> bool {
    let Some(map) = node.as_object() else {
        return false;
    };
    map.len() == 3
        && map.get("field").and_then(Value::as_str) == Some(field)
        && map.get("op").and_then(Value::as_str) == Some("truthy")
        && map.get("value").and_then(Value::as_bool) == Some(true)
}

fn parse_attacker_characteristics(
    clauses: &[&Value],
) -> LoweringResult<Option<AttackerCharacteristicsFilter>> {
    if clauses.is_empty() {
        return Ok(None);
    }
    let mut saw_version = false;
    let mut filter = AttackerCharacteristicsFilter::default();

    for clause in clauses {
        let map = has_exact_keys(
            clause,
            &["field", "op", "value"],
            "attacker_characteristics clause",
        )?;
        let field = exact_str(&map["field"], "attacker_characteristics.field")?;
        let op = exact_str(&map["op"], "attacker_characteristics.op")?;
        match field {
            "attacker_characteristics_version" => {
                if saw_version {
                    return Err(LoweringError::native(
                        "duplicate attacker_characteristics_version clause",
                    ));
                }
                if op != "eq" || exact_u32(&map["value"], "attacker_characteristics_version")? != 1
                {
                    return Err(LoweringError::native(
                        "attacker_characteristics_version must equal 1",
                    ));
                }
                saw_version = true;
            }
            "attacker_characteristics_types" => {
                if op != "contains_any" {
                    return Err(LoweringError::native(
                        "attacker_characteristics_types requires op=contains_any",
                    ));
                }
                let arr = map["value"].as_array().ok_or_else(|| {
                    LoweringError::native("attacker_characteristics_types must be an array")
                })?;
                if arr.is_empty() {
                    return Err(LoweringError::native(
                        "attacker_characteristics_types must be non-empty",
                    ));
                }
                for item in arr {
                    let name = exact_str(item, "attacker_characteristics_types[]")?;
                    let ty = card_type_from_name(name).ok_or_else(|| {
                        LoweringError::native(format!(
                            "unsupported attacker_characteristics card type `{name}`"
                        ))
                    })?;
                    if !filter.types_any.contains(&ty) {
                        filter.types_any.push(ty);
                    }
                }
            }
            "attacker_characteristics_subtypes" => {
                if op != "contains_any" {
                    return Err(LoweringError::native(
                        "attacker_characteristics_subtypes requires op=contains_any",
                    ));
                }
                let arr = map["value"].as_array().ok_or_else(|| {
                    LoweringError::native("attacker_characteristics_subtypes must be an array")
                })?;
                if arr.is_empty() {
                    return Err(LoweringError::native(
                        "attacker_characteristics_subtypes must be non-empty",
                    ));
                }
                for item in arr {
                    let sub = exact_str(item, "attacker_characteristics_subtypes[]")?
                        .trim()
                        .to_ascii_lowercase();
                    if sub.is_empty() {
                        return Err(LoweringError::native(
                            "attacker_characteristics_subtypes entries must be non-empty",
                        ));
                    }
                    if !filter.subtypes_any.contains(&sub) {
                        filter.subtypes_any.push(sub);
                    }
                }
                filter.subtypes_any.sort();
            }
            "attacker_characteristics_power" => {
                if op != "gte" {
                    return Err(LoweringError::native(
                        "attacker_characteristics_power requires op=gte",
                    ));
                }
                if filter.min_power.is_some() {
                    return Err(LoweringError::native(
                        "duplicate attacker_characteristics_power clause",
                    ));
                }
                filter.min_power = Some(exact_i32(
                    &map["value"],
                    "attacker_characteristics_power.value",
                )?);
            }
            "attacker_characteristics_total_counters" => {
                if op != "gte" {
                    return Err(LoweringError::native(
                        "attacker_characteristics_total_counters requires op=gte",
                    ));
                }
                if filter.min_total_counters.is_some() {
                    return Err(LoweringError::native(
                        "duplicate attacker_characteristics_total_counters clause",
                    ));
                }
                let min_c = exact_u32(
                    &map["value"],
                    "attacker_characteristics_total_counters.value",
                )?;
                if min_c == 0 {
                    return Err(LoweringError::native(
                        "attacker_characteristics_total_counters must be positive",
                    ));
                }
                filter.min_total_counters = Some(min_c);
            }
            other => {
                return Err(LoweringError::native(format!(
                    "unsupported attacker_characteristics field `{other}`"
                )));
            }
        }
    }

    if !saw_version {
        return Err(LoweringError::native(
            "attacker_characteristics_* clauses require attacker_characteristics_version == 1",
        ));
    }
    if filter.is_empty() {
        return Err(LoweringError::native(
            "attacker_characteristics_version == 1 requires at least one filter clause",
        ));
    }
    Ok(Some(filter))
}

// ---------------------------------------------------------------------------
// Focused unit tests
// ---------------------------------------------------------------------------

// This intervening-if reads effective power at discovery and at resolution.
// The static-condition parser deliberately cannot read completed statistics.
pub(super) fn source_attack_power_guard(
    schema_version: u16,
    ability: &crate::lowering::input::AbilityIR,
    clauses: &[&serde_json::Value],
    guard: &serde_json::Value,
) -> Option<_np_rules_native::game::events::InterveningCondition> {
    use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
    use _np_rules_native::game::artifacts::quantity::{
        ConditionSubject, EffectiveStat, PublicCondition, QueryDomain, QueryQuantity, QueryReduction,
    };
    use _np_rules_native::game::artifacts::CardType;
    use _np_rules_native::game::events::InterveningCondition;
    use _np_rules_native::game::state::Zone;
    use serde_json::json;

    let self_attack = super::super::common::source_object_clause();
    if schema_version < 6 || clauses.len() != 2
        || !clauses.iter().any(|clause| **clause == self_attack)
        || ability.has_coverage(super::super::COVERAGE_BATCH)
        || !ability.has_coverage(super::super::COVERAGE_INTERVENING)
        || !ability.has_coverage(super::super::COVERAGE_PUBLIC_STATE_INTERVENING)
        || !ability.has_capability("trigger.condition.fixed_public_state")
        || !ability.has_capability("trigger.event.normalized_self_attack")
    {
        return None;
    }

    let minimum = i32::try_from(guard["condition"]["predicate"]["numeric_characteristic"]["value"].as_i64()?)
        .ok().filter(|minimum| *minimum > 0)?;
    let expected = json!({
        "field":"fixed_public_state_condition","op":"truthy","value":true,
        "condition":{
            "amount":null,"counter_name":null,"kind":"source_matches_query",
            "predicate":{
                "colorless":null,"colors_all":[],"colors_any":[],"commander":null,
                "controller":null,"exclude_ref":null,"excluded_controllers":[],
                "excluded_subtypes":[],"excluded_types":[],"include_phased_out":false,
                "keywords_all":[],"keywords_none":[],"known_to_actor":null,
                "minimum_color_count":null,"numeric_characteristic":{
                    "characteristic":"power","comparison":"at_least","value":minimum
                },"owner":null,"state_predicate":null,"subtypes_all":[],"subtypes_any":[],
                "supertypes_all":[],"tapped":null,"token":null,
                "types_all":["creature"],"types_any":[],"zones":["battlefield"]
            },"quantity":null,"schema_version":2
        }
    });
    if *guard != expected {
        return None;
    }
    Some(InterveningCondition::Public {
        condition: PublicCondition::All {
            conditions: vec![
                PublicCondition::ObjectMatches {
                    subject: ConditionSubject::Source,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                },
                PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::SourceStat { characteristic: EffectiveStat::Power },
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum,
                },
            ],
        },
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn attack_ability(zone: &str, condition: Value) -> AbilityIR {
        AbilityIR {
            event: "creature.attacks".to_string(),
            active_zone: zone.to_string(),
            effects: vec![json!({ "op": "draw_cards", "count": 1 })],
            event_condition: Some(condition),
            coverage: vec![],
            ..AbilityIR::default()
        }
    }

    fn base_facts<'a>() -> AttackerFacts<'a> {
        AttackerFacts {
            is_source: false,
            is_attached_target: false,
            is_source_controller: true,
            saddled: false,
            attacking_alone: false,
            defending_is_source_controller: false,
            defending_is_opponent: true,
            recipient: AttackedRecipientKind::Player,
            types: &[CardType::Creature],
            subtypes: &[],
            power: 2,
            total_counters: 0,
            attacking_player_with_most_life: false,
            attacking_opponent_with_most_life: false,
            first_source_declared_attack_this_turn: false,
            first_combat_phase_this_turn: false,
        }
    }

    #[test]
    fn gates_strictly_on_schema_v6() {
        let ab = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "card", "op": "eq", "value": "$source.ref" },
                    { "field": "attacker_saddled", "op": "eq", "value": true }
                ]
            }),
        );
        assert!(lower_w8_attack_trigger(5, &ab).unwrap().is_none());
        assert!(lower_w8_attack_trigger(6, &ab).unwrap().is_some());
    }



    #[test]
    fn opponent_attack_group_lowers_only_the_exact_cohort_result() {
        let mut ability = attack_ability("battlefield", json!({
            "field": "qualified_attack_match_count", "op": "gte", "value": 1,
            "attack_batch": {
                "grouping": "opponent_or_their_planeswalker", "schema_version": 1,
                "minimum": 1, "exclude_source": false,
                "query": {"zones": ["battlefield"], "types_all": ["creature"]}
            }
        }));
        ability.effects = vec![json!({
            "op": "apply_source_characteristics_until_end_of_turn",
            "declared_attack_stats": 2, "minimum": 1, "keyword": "Menace"
        })];
        ability.coverage = vec![super::super::COVERAGE_BATCH.into()];
        ability.capability_dependencies = vec![
            "trigger.event.qualified_attack_batch".into(),
            "resolution.event_object.attack_characteristics".into(),
        ];
        assert!(matches!(lower_w8_attack_trigger_or_error(6, &ability).unwrap(),
            Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) })
                if sub.cardinality == Cardinality::EachMember && matches!(sub.timing,
                    Timing::Attack { subject: AttackSubject::OpponentAttackRecipientGroup }
                )));
        let mut changed = ability.clone();
        changed.effects[0]["minimum"] = json!(2);
        assert!(lower_w8_attack_trigger_or_error(6, &changed).is_err());
        ability.event_condition.as_mut().unwrap()["attack_batch"]["exclude_source"] = json!(true);
        assert!(lower_w8_attack_trigger_or_error(6, &ability).is_err());
    }

    #[test]
    fn counted_declaration_lowering_requires_exact_threshold_and_sealed_filter() {
        let mut ability = attack_ability("battlefield", json!({"all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "qualified_attack_match_count", "op": "gte", "value": 5,
             "attack_batch": {"schema_version": 1, "grouping": "declaration",
                "minimum": 5, "exclude_source": false,
                "query": {"zones": ["battlefield"], "types_all": ["creature"], "subtypes_all": ["soldier"]}}}
        ]}));
        ability.coverage = vec![super::super::COVERAGE_BATCH.into()];
        ability.effects = vec![json!({"op": "draw", "player": "$controller", "count": 1, "private": true})];
        let lowered = lower_w8_attack_trigger(6, &ability).unwrap().unwrap();
        let sub = lowered.native_subscription.unwrap();
        assert!(matches!(sub.timing, Timing::Attack {
            subject: AttackSubject::QualifiedDeclaration { predicate, minimum: 5 },
        } if predicate.subtypes_all == ["soldier"]));
        assert_eq!(sub.cardinality, Cardinality::OneOrMore);

        let mut malformed = ability.clone();
        malformed.event_condition.as_mut().unwrap()["all"][1]["attack_batch"]["minimum"] = json!(4);
        assert!(lower_w8_attack_trigger_or_error(6, &malformed).is_err());
        let mut mutable_filter = ability.clone();
        mutable_filter.event_condition.as_mut().unwrap()["all"][1]["attack_batch"]["query"]["token"] = json!(true);
        assert!(lower_w8_attack_trigger_or_error(6, &mutable_filter).is_err());
        ability.effects[0]["player"] = json!("$context.defending_player");
        assert!(lower_w8_attack_trigger_or_error(6, &ability).is_err());
    }

    #[test]
    fn command_attack_lowering_requires_exact_source_zone_guard() {
        let mut ability = attack_ability("command", json!({"all": [
            {"all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "qualified_attack_match_count", "op": "gte", "value": 1,
                 "attack_batch": {"schema_version": 1, "grouping": "declaration",
                    "minimum": 1, "exclude_source": false,
                    "query": {"zones": ["battlefield"], "types_all": ["creature"], "subtypes_all": ["knight"]}}}
            ]},
            {"field": "fixed_public_state_condition", "op": "truthy", "value": true,
             "condition": {"schema_version": 2, "kind": "source_matches_query",
                 "amount": null, "counter_name": null, "quantity": null,
                 "predicate": {"zones": ["command"]}}}
        ]}));
        ability.coverage = vec![
            super::super::COVERAGE_BATCH.into(),
            super::super::COVERAGE_INTERVENING.into(),
            super::super::COVERAGE_PUBLIC_STATE_INTERVENING.into(),
            "command-or-battlefield-intervening-trigger".into(),
        ];
        ability.capability_dependencies = vec!["trigger.event.eminence_source_present".into()];
        let Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }) =
            lower_w8_attack_trigger_or_error(6, &ability).unwrap()
        else {
            panic!("expected the command-zone attack subscription");
        };
        assert_eq!(sub.source, SourceRoster::Command);
        assert_eq!(sub.intervening, Some(InterveningCondition::SourceInZone { zone: Zone::Command }));
        let mut wrong_zone = ability.clone();
        wrong_zone.event_condition.as_mut().unwrap()["all"][1]["condition"]["predicate"]["zones"] =
            json!(["battlefield"]);
        assert!(lower_w8_attack_trigger_or_error(6, &wrong_zone).is_err());
        ability.event_condition.as_mut().unwrap()["all"][1]["condition"]["predicate"]["unknown_filter"] = Value::Null;
        assert!(lower_w8_attack_trigger_or_error(6, &ability).is_err());
    }

    #[test]
    fn family1_qualified_attack_batch_shapes_and_validation() {
        // Hired Claw
        let hired_claw = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "controller", "op": "eq", "value": "$source.controller" },
                    {
                        "field": "qualified_attack_match_count",
                        "op": "gte",
                        "value": 1,
                        "attack_batch": {
                            "schema_version": 1,
                            "grouping": "declaration",
                            "minimum": 1,
                            "exclude_source": false,
                            "query": {
                                "zones": ["battlefield"],
                                "types_all": ["creature"],
                                "subtypes_all": ["lizard"]
                            }
                        }
                    }
                ]
            }),
        );
        let lowered = lower_w8_attack_trigger(6, &hired_claw).unwrap().unwrap();
        assert!(lowered.is_lossless_native());
        assert!(lowered.spec.is_lossless_native());
        let sub = lowered.native_subscription.clone().unwrap();
        assert_eq!(sub.source, SourceRoster::Battlefield);
        assert_eq!(sub.cardinality, Cardinality::OneOrMore);
        match &sub.timing {
            Timing::Attack {
                subject:
                    AttackSubject::QualifiedBatch {
                        predicate,
                        controller_only,
                    },
            } => {
                assert!(*controller_only);
                assert_eq!(predicate.subtypes_all, vec!["lizard"]);
                assert!(!predicate.exclude_source);
            }
            other => panic!("expected QualifiedBatch subscription, got {other:?}"),
        }
        match &lowered.spec {
            AttackTriggerSpec::QualifiedAttackBatch(spec) => {
                assert_eq!(spec.grouping, AttackBatchGrouping::Declaration);
                assert_eq!(spec.comparison, AttackBatchComparison::AtLeast(1));
                assert_eq!(spec.predicate.subtypes_all, vec!["lizard"]);
                assert!(matches_qualified_attack_batch_count(spec, 1));
                assert!(!matches_qualified_attack_batch_count(spec, 0));
            }
            other => panic!("expected QualifiedAttackBatch, got {other:?}"),
        }
        assert!(lowered.into_native_ability_kind().is_ok());

        // exclude_source: true is preserved inside predicate.exclude_source
        let excl = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "controller", "op": "eq", "value": "$source.controller" },
                    {
                        "field": "qualified_attack_match_count",
                        "op": "gte",
                        "value": 1,
                        "attack_batch": {
                            "schema_version": 1,
                            "grouping": "declaration",
                            "minimum": 1,
                            "exclude_source": true,
                            "query": { "zones": ["battlefield"], "types_all": ["creature"] }
                        }
                    }
                ]
            }),
        );
        let lowered_excl = lower_w8_attack_trigger(6, &excl).unwrap().unwrap();
        assert!(lowered_excl.is_lossless_native());
        match lowered_excl.native_subscription.unwrap().timing {
            Timing::Attack {
                subject:
                    AttackSubject::QualifiedBatch {
                        predicate,
                        controller_only,
                    },
            } => {
                assert!(controller_only);
                assert!(predicate.exclude_source);
            }
            other => panic!("expected QualifiedBatch subscription, got {other:?}"),
        }

        // Love on the Battlefield (v2 exact == 2) -> fail-closed
        let love = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "controller", "op": "eq", "value": "$source.controller" },
                    {
                        "field": "qualified_attack_match_count",
                        "op": "eq",
                        "value": 2,
                        "attack_batch": {
                            "schema_version": 2,
                            "grouping": "declaration",
                            "exactly": 2,
                            "exclude_source": false,
                            "query": { "zones": ["battlefield"], "types_all": ["creature"] }
                        }
                    }
                ]
            }),
        );
        let lowered_love = lower_w8_attack_trigger(6, &love).unwrap().unwrap();
        assert!(!lowered_love.is_lossless_native());
        assert!(lowered_love.diagnostic.is_some());
        match &lowered_love.spec {
            AttackTriggerSpec::QualifiedAttackBatch(spec) => {
                assert_eq!(spec.comparison, AttackBatchComparison::Exactly(2));
                assert!(matches_qualified_attack_batch_count(spec, 2));
                assert!(!matches_qualified_attack_batch_count(spec, 3));
            }
            other => panic!("expected QualifiedAttackBatch, got {other:?}"),
        }

        // A player grouping needs the explicit one-or-more batch marker.
        let mut player_group = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "controller", "op": "eq", "value": "$source.controller" },
                    {
                        "field": "qualified_attack_match_count",
                        "op": "gte",
                        "value": 1,
                        "attack_batch": {
                            "schema_version": 1,
                            "grouping": "player",
                            "minimum": 1,
                            "exclude_source": false,
                            "query": { "zones": ["battlefield"], "types_all": ["creature"] }
                        }
                    }
                ]
            }),
        );
        player_group.effects = vec![json!({
            "op": "draw", "count": 1, "player": "$controller", "private": true
        })];
        assert!(lower_w8_attack_trigger(6, &player_group).is_err());
        player_group.coverage.push(super::super::COVERAGE_BATCH.to_string());
        let mut bound = player_group.clone();
        bound.effects[0]["player"] = json!("$context.player");
        assert!(lower_w8_attack_trigger(6, &bound).is_err());
        let lowered_pg = lower_w8_attack_trigger(6, &player_group).unwrap().unwrap();
        assert!(lowered_pg.is_lossless_native());
        assert!(matches!(
            lowered_pg.native_subscription.unwrap(),
            Subscription {
                timing: Timing::Attack { subject: AttackSubject::QualifiedPlayerBatch { .. } },
                cardinality: Cardinality::EachMember,
                ..
            }
        ));

        // Akki Battle Squad (state_predicate.modified == true preserved)
        let akki = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "controller", "op": "eq", "value": "$source.controller" },
                    {
                        "field": "qualified_attack_match_count",
                        "op": "gte",
                        "value": 1,
                        "attack_batch": {
                            "schema_version": 1,
                            "grouping": "declaration",
                            "minimum": 1,
                            "exclude_source": false,
                            "query": {
                                "zones": ["battlefield"],
                                "types_all": ["creature"],
                                "state_predicate": {
                                    "entered_this_turn": false,
                                    "modified": true
                                }
                            }
                        }
                    }
                ]
            }),
        );
        let lowered_akki = lower_w8_attack_trigger(6, &akki).unwrap().unwrap();
        assert!(lowered_akki.is_lossless_native());
        match lowered_akki.spec {
            AttackTriggerSpec::QualifiedAttackBatch(spec) => {
                assert_eq!(spec.predicate.state_predicate.unwrap().modified, Some(true));
            }
            other => panic!("expected QualifiedAttackBatch, got {other:?}"),
        }

        // Akki Battle Squad with exact once_per_turn limit
        let mut akki_limited = akki.clone();
        akki_limited.trigger_limit = Some(json!({ "kind": "once_per_turn", "schema_version": 1 }));
        let lowered_akki_limited = lower_w8_attack_trigger(6, &akki_limited).unwrap().unwrap();
        assert!(lowered_akki_limited.is_lossless_native());
        let akki_sub = lowered_akki_limited.native_subscription.clone().unwrap();
        assert_eq!(akki_sub.cardinality, Cardinality::OneOrMore);
        assert_eq!(akki_sub.limit, Some(UsageLimit::OncePerTurnLiveIncarnation));
        assert!(lowered_akki_limited.into_native_ability_kind().is_ok());

        // Malformed trigger_limit fails closed
        let mut akki_bad_limit = akki.clone();
        akki_bad_limit.trigger_limit = Some(json!({ "kind": "once_per_turn" }));
        assert!(lower_w8_attack_trigger(6, &akki_bad_limit).unwrap().is_none());

        // Reject once_per_turn on non-QualifiedAttackBatch attack subjects
        let mut src_limited = attack_ability(
            "battlefield",
            json!({ "field": "card", "op": "eq", "value": "$source.ref" }),
        );
        src_limited.trigger_limit = Some(json!({ "kind": "once_per_turn", "schema_version": 1 }));
        assert!(lower_w8_attack_trigger(6, &src_limited).unwrap().is_none());

        // Reject bool-for-int on minimum
        let bad = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "controller", "op": "eq", "value": "$source.controller" },
                    {
                        "field": "qualified_attack_match_count",
                        "op": "gte",
                        "value": true,
                        "attack_batch": {
                            "schema_version": 1,
                            "grouping": "declaration",
                            "minimum": 1,
                            "exclude_source": false,
                            "query": { "zones": ["battlefield"], "types_all": ["creature"] }
                        }
                    }
                ]
            }),
        );
        assert!(lower_w8_attack_trigger(6, &bad).is_err());

        // Persistent Marshstalker (graveyard roster + query_count_at_least 7)
        let marsh = attack_ability(
            "graveyard",
            json!({
                "all": [
                    {
                        "all": [
                            { "field": "controller", "op": "eq", "value": "$source.controller" },
                            {
                                "field": "qualified_attack_match_count",
                                "op": "gte",
                                "value": 1,
                                "attack_batch": {
                                    "schema_version": 1,
                                    "grouping": "declaration",
                                    "minimum": 1,
                                    "exclude_source": false,
                                    "query": {
                                        "zones": ["battlefield"],
                                        "types_all": ["creature"],
                                        "subtypes_all": ["rat"]
                                    }
                                }
                            }
                        ]
                    },
                    {
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true,
                        "condition": {
                            "schema_version": 2,
                            "kind": "query_count_at_least",
                            "amount": 7,
                            "counter_name": null,
                            "predicate": null,
                            "quantity": {
                                "schema_version": 2,
                                "scope": "controller_zone",
                                "reduction": "object_count",
                                "multiplier": 1,
                                "offset": 0,
                                "counter_name": null,
                                "exclude_attached_object": false,
                                "exclude_source": false,
                                "mana_colors": [],
                                "query": {
                                    "zones": ["graveyard"],
                                    "token": false,
                                    "types_all": []
                                }
                            }
                        }
                    }
                ]
            }),
        );
        let lowered_marsh = lower_w8_attack_trigger(6, &marsh).unwrap().unwrap();
        assert!(!lowered_marsh.is_lossless_native());
        assert!(lowered_marsh.diagnostic.is_some());
        match lowered_marsh.spec {
            AttackTriggerSpec::QualifiedAttackBatch(spec) => {
                assert_eq!(spec.source_roster, SourceRoster::Graveyard);
                assert!(matches!(
                    spec.extra_intervening,
                    Some(ExtraAttackIntervening::QueryCountAtLeast { minimum: 7, .. })
                ));
            }
            other => panic!("expected QualifiedAttackBatch, got {other:?}"),
        }
    }

    #[test]
    fn family2_attacker_saddled_strict_bool() {
        let ab = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "card", "op": "eq", "value": "$source.ref" },
                    { "field": "attacker_saddled", "op": "eq", "value": true }
                ]
            }),
        );
        let lowered = lower_w8_attack_trigger(6, &ab).unwrap().unwrap();
        assert_eq!(lowered.spec, AttackTriggerSpec::SourceAttackingSaddled);
        assert!(lowered.diagnostic.is_none());
        assert_eq!(
            lowered.native_subscription,
            Some(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::SourceSaddled,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            })
        );
        let mut f = base_facts();
        f.is_source = true;
        f.saddled = true;
        assert!(matches_w8_attack_member(&lowered.spec, &f, 1, 2));
        f.saddled = false;
        assert!(!matches_w8_attack_member(&lowered.spec, &f, 1, 2));

        // Strict typing: reject `1` instead of `true`.
        let bad = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "card", "op": "eq", "value": "$source.ref" },
                    { "field": "attacker_saddled", "op": "eq", "value": 1 }
                ]
            }),
        );
        assert!(lower_w8_attack_trigger(6, &bad).is_err());
    }

    #[test]
    fn battle_and_qualified_pair_attacks_require_complete_snapshots() {
        let mut attack = attack_ability("battlefield", json!({"all":[
            {"field":"attacker_characteristics_version","op":"eq","value":1},
            {"field":"card","op":"eq","value":"$source.ref"},
            {"field":"attacked_recipient_kind","op":"eq","value":"battle"}
        ]}));
        assert!(matches!(lower_w8_attack_trigger(6, &attack).unwrap().unwrap().native_subscription,
            Some(Subscription { timing: Timing::Attack { subject: AttackSubject::SourceAttackingBattle }, .. })));
        attack.event_condition.as_mut().unwrap()["all"][0]["value"] = json!(2);
        assert!(lower_w8_attack_trigger(6, &attack).is_err());
        let mut pair = attack_ability("battlefield", json!({"all":[
            {"field":"controller","op":"eq","value":"$source.controller"},
            {"field":"qualified_attack_match_count","op":"gte","value":2,
                "attack_batch":{"schema_version":1,"exclude_source":false,"grouping":"declaration","minimum":2,
                    "query":{"types_all":["creature"],"zones":["battlefield"],"keywords_all":["flying"]}}}
        ]}));
        pair.effects = vec![json!({"op":"draw","count":1,"player":"$controller","private":true})];
        pair.coverage.push(super::super::COVERAGE_BATCH.into());
        assert!(matches!(lower_w8_attack_trigger(6, &pair).unwrap().unwrap().native_subscription,
            Some(Subscription { timing: Timing::Attack { subject: AttackSubject::TwoFlyingAttackers }, .. })));
        pair.effects[0]["player"] = json!("$context.player");
        assert!(lower_w8_attack_trigger(6, &pair).is_err());
    }

    #[test]
    fn family3_defending_player_and_recipient_kind() {
        // Search the Premises
        let ab = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "defending_player", "op": "eq", "value": "$source.controller" },
                    { "field": "attacked_recipient_kind", "op": "in", "value": ["player", "planeswalker"] }
                ]
            }),
        );
        let lowered = lower_w8_attack_trigger(6, &ab).unwrap().unwrap();
        assert!(!lowered.is_lossless_native());
        assert!(lowered.diagnostic.is_some());
        assert_eq!(
            lowered.spec,
            AttackTriggerSpec::DefendingRecipient {
                source_only: false,
                controller_scope: AttackControllerScope::Any,
                defending_player: DefendingPlayerRelation::SourceController,
                recipient: AttackedRecipientKind::PlayerOrPlaneswalker,
                attacker_filter: None,
            }
        );

        // Lossless DefendingRecipient (all recipient kinds, no attacker filter)
        let all_rec = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "defending_player", "op": "eq", "value": "$source.controller" },
                    { "field": "attacked_recipient_kind", "op": "in", "value": ["player", "planeswalker", "battle"] }
                ]
            }),
        );
        let lowered_all = lower_w8_attack_trigger(6, &all_rec).unwrap().unwrap();
        assert!(lowered_all.is_lossless_native());
        assert_eq!(
            lowered_all.native_subscription.unwrap().timing,
            Timing::Attack {
                subject: AttackSubject::DefendingRecipient {
                    opponent_only: false,
                },
            }
        );

        // Opponent defending recipient (ne $source.controller, no recipient restriction)
        let opp_rec = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "defending_player", "op": "ne", "value": "$source.controller" }
                ]
            }),
        );
        let lowered_opp = lower_w8_attack_trigger(6, &opp_rec).unwrap().unwrap();
        assert!(lowered_opp.is_lossless_native());
        assert_eq!(
            lowered_opp.native_subscription.unwrap().timing,
            Timing::Attack {
                subject: AttackSubject::DefendingRecipient {
                    opponent_only: true,
                },
            }
        );

        // Preserve the minimum power of the declared attacker.
        let mac = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "attacker_characteristics_version", "op": "eq", "value": 1 },
                    { "field": "defending_player", "op": "eq", "value": "$source.controller" },
                    { "field": "attacked_recipient_kind", "op": "eq", "value": "player" },
                    { "field": "attacker_characteristics_types", "op": "contains_any", "value": ["creature"] },
                    { "field": "attacker_characteristics_power", "op": "gte", "value": 4 }
                ]
            }),
        );
        let lowered_mac = lower_w8_attack_trigger(6, &mac).unwrap().unwrap();
        assert!(lowered_mac.is_lossless_native());
        assert!(matches!(&lowered_mac.native_subscription.as_ref().unwrap().timing,
            Timing::Attack { subject: AttackSubject::DirectPlayerAttack {
                opponent_only: false, minimum_power: Some(4), has_counter: false,
            }}));
        let mut f = base_facts();
        f.defending_is_source_controller = true;
        f.power = 4;
        assert!(matches_w8_attack_member(&lowered_mac.spec, &f, 1, 4));
        f.power = 3;
        assert!(!matches_w8_attack_member(&lowered_mac.spec, &f, 1, 3));

        // Aerial Surveyor must fail closed explicitly
        let aerial = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "card", "op": "eq", "value": "$source.ref" },
                    { "field": "defending_player_land_advantage_v1", "op": "eq", "value": "land_count" }
                ]
            }),
        );
        assert!(lower_w8_attack_trigger(6, &aerial).is_err());
    }

    #[test]
    fn family4_and_family5_counts_and_total_power() {
        // SelfWithMinAttackers -> lossless native subscription
        let medic = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "card", "op": "eq", "value": "$source.ref" },
                    { "field": "attacker_count", "op": "gte", "value": 3 }
                ]
            }),
        );
        let lowered_medic = lower_w8_attack_trigger(6, &medic).unwrap().unwrap();
        assert!(lowered_medic.is_lossless_native());
        assert!(lowered_medic.into_native_ability_kind().is_ok());

        // Military Intelligence -> controlled >= 2 (lossless native)
        let mil = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "controller", "op": "eq", "value": "$source.controller" },
                    { "field": "attacker_count", "op": "gte", "value": 2 }
                ]
            }),
        );
        let lowered_mil = lower_w8_attack_trigger(6, &mil).unwrap().unwrap();
        assert!(lowered_mil.is_lossless_native());
        assert_eq!(
            lowered_mil.native_subscription.as_ref().unwrap().timing,
            Timing::Attack {
                subject: AttackSubject::ControlledWithMinAttackers { minimum: 2 },
            }
        );
        assert_eq!(
            lowered_mil.spec,
            AttackTriggerSpec::ControlledWithMinAttackers {
                minimum: 2,
                source_roster: SourceRoster::Battlefield,
                first_combat_phase_this_turn: false,
            }
        );

        // Graveyard roster and first_combat_phase_this_turn stay fail-closed
        let gy_mil = attack_ability(
            "graveyard",
            json!({
                "all": [
                    { "field": "controller", "op": "eq", "value": "$source.controller" },
                    { "field": "attacker_count", "op": "gte", "value": 3 }
                ]
            }),
        );
        let lowered_gy = lower_w8_attack_trigger(6, &gy_mil).unwrap().unwrap();
        assert!(!lowered_gy.is_lossless_native());
        assert!(lowered_gy.diagnostic.is_some());

        let karlach = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "controller", "op": "eq", "value": "$source.controller" },
                    { "field": "attacker_count", "op": "gte", "value": 1 },
                    { "field": "first_combat_phase_this_turn", "op": "truthy", "value": true }
                ]
            }),
        );
        let lowered_k = lower_w8_attack_trigger(6, &karlach).unwrap().unwrap();
        assert!(!lowered_k.is_lossless_native());
        assert!(lowered_k.diagnostic.is_some());

        let overflow = AttackTriggerSpec::ControlledWithMinAttackers {
            minimum: 256,
            source_roster: SourceRoster::Battlefield,
            first_combat_phase_this_turn: false,
        };
        assert!(!overflow.is_lossless_native());

        // Minion of the Mighty (pack tactics >= 6 -> lossless native)
        let minion = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "card", "op": "eq", "value": "$source.ref" },
                    { "field": "declared_attacker_total_power", "op": "gte", "value": 6 }
                ]
            }),
        );
        let lowered_minion = lower_w8_attack_trigger(6, &minion).unwrap().unwrap();
        assert!(lowered_minion.is_lossless_native());
        assert_eq!(
            lowered_minion.native_subscription.as_ref().unwrap().timing,
            Timing::Attack {
                subject: AttackSubject::SourceWithMinTotalPower { minimum: 6 },
            }
        );
        assert_eq!(
            lowered_minion.spec,
            AttackTriggerSpec::SourceWithMinTotalPower { minimum: 6 }
        );
        let mut f = base_facts();
        f.is_source = true;
        assert!(matches_w8_attack_member(&lowered_minion.spec, &f, 2, 6));
        assert!(!matches_w8_attack_member(&lowered_minion.spec, &f, 2, 5));
    }

    #[test]
    fn family6_and_family7_alone_most_life_and_source_or_attached() {
        // Nefarox (SourceAttackingAlone -> lossless native)
        let nefarox = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "card", "op": "eq", "value": "$source.ref" },
                    { "field": "attacking_alone", "op": "truthy", "value": true }
                ]
            }),
        );
        let l_nef = lower_w8_attack_trigger(6, &nefarox).unwrap().unwrap();
        assert_eq!(l_nef.spec, AttackTriggerSpec::SourceAttackingAlone);
        assert!(l_nef.is_lossless_native());
        assert_eq!(
            l_nef.native_subscription.unwrap().timing,
            Timing::Attack {
                subject: AttackSubject::SourceAttackingAlone,
            }
        );

        // Black Panther (ControlledAlone -> lossless native)
        let bp = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "controller", "op": "eq", "value": "$source.controller" },
                    { "field": "attacking_alone", "op": "truthy", "value": true }
                ]
            }),
        );
        let l_bp = lower_w8_attack_trigger(6, &bp).unwrap().unwrap();
        assert!(l_bp.is_lossless_native());
        assert!(l_bp.into_native_ability_kind().is_ok());

        // Selfless Samurai (QualifiedControlledAlone -> lossless native)
        let sam = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "attacker_characteristics_version", "op": "eq", "value": 1 },
                    { "field": "controller", "op": "eq", "value": "$source.controller" },
                    { "field": "attacker_characteristics_types", "op": "contains_any", "value": ["creature"] },
                    { "field": "attacker_characteristics_subtypes", "op": "contains_any", "value": ["samurai", "warrior"] },
                    { "field": "attacking_alone", "op": "truthy", "value": true }
                ]
            }),
        );
        let l_sam = lower_w8_attack_trigger(6, &sam).unwrap().unwrap();
        assert!(l_sam.is_lossless_native());
        match &l_sam.native_subscription.as_ref().unwrap().timing {
            Timing::Attack {
                subject: AttackSubject::QualifiedControlledAlone { predicate },
            } => {
                assert_eq!(predicate.zones, vec![Zone::Battlefield]);
                assert_eq!(predicate.controller, ControllerRelation::ContextController);
                assert_eq!(predicate.types_any, vec![CardType::Creature]);
                assert_eq!(predicate.subtypes_any, vec!["samurai", "warrior"]);
            }
            other => panic!("expected QualifiedControlledAlone subscription, got {other:?}"),
        }
        let mut f = base_facts();
        f.attacking_alone = true;
        f.subtypes = &["samurai"];
        assert!(matches_w8_attack_member(&l_sam.spec, &f, 1, 2));
        f.subtypes = &["human"];
        assert!(!matches_w8_attack_member(&l_sam.spec, &f, 1, 2));

        // QualifiedControlledAlone counter minimum mapping (1 -> has_any_counter, >1 -> fail-closed)
        let q_one = AttackTriggerSpec::QualifiedControlledAlone {
            filter: AttackerCharacteristicsFilter {
                min_total_counters: Some(1),
                ..AttackerCharacteristicsFilter::default()
            },
        };
        assert!(q_one.is_lossless_native());
        let q_two = AttackTriggerSpec::QualifiedControlledAlone {
            filter: AttackerCharacteristicsFilter {
                min_total_counters: Some(2),
                ..AttackerCharacteristicsFilter::default()
            },
        };
        assert!(!q_two.is_lossless_native());

        // Sigil of Valor (AttachedAttackingAlone -> lossless native)
        let sigil = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "source_attachment_target_ref", "op": "eq", "value": "$context.card" },
                    { "field": "attacking_alone", "op": "truthy", "value": true }
                ]
            }),
        );
        let l_sigil = lower_w8_attack_trigger(6, &sigil).unwrap().unwrap();
        assert!(l_sigil.is_lossless_native());
        assert_eq!(
            l_sigil.native_subscription.unwrap().timing,
            Timing::Attack {
                subject: AttackSubject::AttachedAttackingAlone,
            }
        );

        // Veteran Soldier (opponents-only most life -> lossless native)
        let vet = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "card", "op": "eq", "value": "$source.ref" },
                    { "field": "attacked_player_life_is_maximum", "op": "truthy", "value": true }
                ]
            }),
        );
        let l_vet = lower_w8_attack_trigger(6, &vet).unwrap().unwrap();
        assert_eq!(
            l_vet.spec,
            AttackTriggerSpec::SourceAttackingOpponentWithMostLife
        );
        assert!(l_vet.is_lossless_native());
        assert_eq!(
            l_vet.native_subscription.unwrap().timing,
            Timing::Attack {
                subject: AttackSubject::SourceAttackingOpponentWithMostLife,
            }
        );

        // Scourge of the Throne (first_source_declared_attack_this_turn preserved)
        let scourge = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "card", "op": "eq", "value": "$source.ref" },
                    { "field": "first_source_declared_attack_this_turn", "op": "eq", "value": true },
                    { "field": "source_currently_attacks_player_with_most_life", "op": "truthy", "value": true }
                ]
            }),
        );
        let l_sc = lower_w8_attack_trigger(6, &scourge).unwrap().unwrap();
        assert_eq!(
            l_sc.spec,
            AttackTriggerSpec::SourceAttackingMostLife {
                first_declared_attack_this_turn: true,
            }
        );
        assert!(l_sc.diagnostic.is_some());

        // Tanuki Transplanter (SourceOrAttachedCreature)
        let tanuki = attack_ability(
            "battlefield",
            json!({
                "any": [
                    { "field": "card", "op": "eq", "value": "$source.ref" },
                    { "field": "source_attachment_target_ref", "op": "eq", "value": "$context.card" }
                ]
            }),
        );
        let l_tan = lower_w8_attack_trigger(6, &tanuki).unwrap().unwrap();
        assert_eq!(l_tan.spec, AttackTriggerSpec::SourceOrAttachedCreature);
        assert!(matches!(l_tan.native_subscription, Some(Subscription {
            timing: Timing::Attack { subject: AttackSubject::SourceOrAttachedCreature },
            cardinality: Cardinality::EachMember, ..
        })));
        let mut batched = tanuki.clone();
        batched.coverage.push(super::super::COVERAGE_BATCH.to_owned());
        assert!(lower_w8_attack_trigger(6, &batched).is_err());
        assert!(lower_w8_attack_trigger(5, &tanuki).unwrap().is_none());
    }

    #[test]
    fn wave4f_simple_lossless_subjects_and_fail_closed_gaps() {
        // Source (Mobile Garrison / Untethered Express)
        let src = attack_ability(
            "battlefield",
            json!({ "field": "card", "op": "eq", "value": "$source.ref" }),
        );
        assert!(lower_w8_attack_trigger(5, &src).unwrap().is_none());
        let l_src = lower_w8_attack_trigger(6, &src).unwrap().unwrap();
        assert_eq!(l_src.spec, AttackTriggerSpec::Source);
        assert!(l_src.is_lossless_native());
        let sub_src = l_src.native_subscription.clone().unwrap();
        assert_eq!(sub_src.cardinality, Cardinality::EachMember);
        assert_eq!(
            sub_src.timing,
            Timing::Attack {
                subject: AttackSubject::Source,
            }
        );
        let mut f = base_facts();
        f.is_source = true;
        assert!(matches_w8_attack_member(&l_src.spec, &f, 1, 2));
        f.is_source = false;
        assert!(!matches_w8_attack_member(&l_src.spec, &f, 1, 2));

        let mut src_oom = src.clone();
        src_oom.coverage.push("one_or_more_event_batch".to_string());
        assert!(lower_w8_attack_trigger(6, &src_oom).is_err());

        let src_gy = attack_ability(
            "graveyard",
            json!({ "field": "card", "op": "eq", "value": "$source.ref" }),
        );
        assert!(lower_w8_attack_trigger(6, &src_gy).is_err());

        // AttachedCreature (Ultima Weapon / Fractal Harness)
        let att = attack_ability(
            "battlefield",
            json!({ "field": "source_attachment_target_ref", "op": "eq", "value": "$context.card" }),
        );
        assert!(lower_w8_attack_trigger(5, &att).unwrap().is_none());
        let l_att = lower_w8_attack_trigger(6, &att).unwrap().unwrap();
        assert_eq!(l_att.spec, AttackTriggerSpec::AttachedCreature);
        assert!(l_att.is_lossless_native());
        let sub_att = l_att.native_subscription.clone().unwrap();
        assert_eq!(sub_att.cardinality, Cardinality::EachMember);
        assert_eq!(
            sub_att.timing,
            Timing::Attack {
                subject: AttackSubject::AttachedCreature,
            }
        );
        let mut f_att = base_facts();
        f_att.is_attached_target = true;
        assert!(matches_w8_attack_member(&l_att.spec, &f_att, 1, 2));
        f_att.is_attached_target = false;
        assert!(!matches_w8_attack_member(&l_att.spec, &f_att, 1, 2));

        let mut att_oom = att.clone();
        att_oom.coverage.push("one_or_more_event_batch".to_string());
        assert!(lower_w8_attack_trigger(6, &att_oom).is_err());

        // Controlled OneOrMore (Labyrinth Adversary / Leader's Talent)
        let mut ctrl_oom = attack_ability(
            "battlefield",
            json!({ "field": "controller", "op": "eq", "value": "$source.controller" }),
        );
        ctrl_oom
            .coverage
            .push("one_or_more_event_batch".to_string());
        let l_ctrl_oom = lower_w8_attack_trigger(6, &ctrl_oom).unwrap().unwrap();
        assert_eq!(l_ctrl_oom.spec, AttackTriggerSpec::Controlled { one_or_more: true });
        assert!(l_ctrl_oom.is_lossless_native());
        let sub_oom = l_ctrl_oom.native_subscription.clone().unwrap();
        assert_eq!(sub_oom.cardinality, Cardinality::OneOrMore);
        assert_eq!(
            sub_oom.timing,
            Timing::Attack {
                subject: AttackSubject::Controlled,
            }
        );
        assert!(l_ctrl_oom.into_native_ability_kind().is_ok());

        // Controlled EachMember (Fervent Charge / Gleam of Battle)
        let ctrl_each = attack_ability(
            "battlefield",
            json!({ "field": "controller", "op": "eq", "value": "$source.controller" }),
        );
        let l_ctrl_each = lower_w8_attack_trigger(6, &ctrl_each).unwrap().unwrap();
        assert_eq!(
            l_ctrl_each.spec,
            AttackTriggerSpec::Controlled { one_or_more: false }
        );
        assert!(l_ctrl_each.is_lossless_native());
        let sub_each = l_ctrl_each.native_subscription.clone().unwrap();
        assert_eq!(sub_each.cardinality, Cardinality::EachMember);
        assert_eq!(
            sub_each.timing,
            Timing::Attack {
                subject: AttackSubject::Controlled,
            }
        );
        let mut f_ctrl = base_facts();
        f_ctrl.is_source_controller = true;
        assert!(matches_w8_attack_member(&l_ctrl_each.spec, &f_ctrl, 1, 2));
        f_ctrl.is_source_controller = false;
        assert!(!matches_w8_attack_member(&l_ctrl_each.spec, &f_ctrl, 1, 2));

        let ctrl_gy = attack_ability(
            "graveyard",
            json!({ "field": "controller", "op": "eq", "value": "$source.controller" }),
        );
        assert!(lower_w8_attack_trigger(6, &ctrl_gy).is_err());

        // Missing-AST shapes remain cleanly fail-closed (Ok(None)).
        let qualified_ctrl = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "controller", "op": "eq", "value": "$source.controller" },
                    { "field": "attacker_characteristics_version", "op": "eq", "value": 1 },
                    { "field": "attacker_characteristics_types", "op": "contains_any", "value": ["creature"] },
                    { "field": "attacker_characteristics_subtypes", "op": "contains_any", "value": ["dragon"] }
                ]
            }),
        );
        assert!(lower_w8_attack_trigger(6, &qualified_ctrl).unwrap().is_none());

        let attached_first_combat = attack_ability(
            "battlefield",
            json!({
                "all": [
                    { "field": "source_attachment_target_ref", "op": "eq", "value": "$context.card" },
                    { "field": "first_combat_phase_this_turn", "op": "truthy", "value": true }
                ]
            }),
        );
        assert!(lower_w8_attack_trigger(6, &attached_first_combat).unwrap().is_none());

        let curse = attack_ability(
            "battlefield",
            json!({ "field": "source_attached_player", "op": "eq", "value": "$context.defender" }),
        );
        assert!(lower_w8_attack_trigger(6, &curse).unwrap().is_none());

        let null_cond = AbilityIR {
            event: "creature.attacks".to_string(),
            active_zone: "battlefield".to_string(),
            effects: vec![json!({ "op": "gain_life", "amount": 1 })],
            event_condition: None,
            ..AbilityIR::default()
        };
        assert!(lower_w8_attack_trigger(6, &null_cond).unwrap().is_none());
    }
}
