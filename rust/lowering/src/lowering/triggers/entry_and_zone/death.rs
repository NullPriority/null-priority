//! Standalone closed lowering helpers for W9 `#20` `creature.dies` and
//! `permanent.graveyard` observer triggers.
//!
//! Two layered APIs are exposed without editing any existing module:
//!
//! 1. **Existing `DiesObserverFilter` lowering** ([`lower_dies_observer`],
//!    [`lower_dies_observer_condition`]): lowers exact Wave 5/6 `creature.dies`
//!    K1/K3/K4/K5 envelopes directly into
//!    [`_np_rules_native::game::events::death_observers::DiesObserverFilter`].
//! 2. **Expanded Wave 6 `ZoneGraveyardObserverFilter` lowering**
//!    ([`lower_zone_graveyard_observer`], [`lower_zone_graveyard_observer_condition`]):
//!    losslessly lowers both `creature.dies` and `permanent.graveyard` envelopes
//!    (e.g. *Vastwood Zendikon*, *Vat of Rebirth*, *Starfield Mystic*,
//!    *Wicked Visitor*, *Viridian Harvest*, *Rising Populace*, *Cruel Celebrant*,
//!    *Scrap Trawler*, *Rundvelt Hordemaster*, *Rienne, Angel of Rebirth*,
//!    *Liesa, Forgotten Archangel*, *Colfenor, the Last Yew*,
//!    *Shirei, Shizo's Caretaker*, *Prowess of the Fair*, *Grakmaw, Skyclave Ravager*,
//!    *Nether Traitor*, *Luminous Broodmoth*, *Arnyn, Deathbloom Botanist*,
//!    *Caldaia Guardian*, *Nick Valentine, Private Eye*, *Azlask, the Swelling Scourge*,
//!    *The Swarmlord*, *Brazen Cannonade*, *Long Feng, Grand Secretariat*,
//!    *Jackdaw Savior*) with zero dropped clauses.
//!
//! ## Corpus Verification (`np_project_v6_wave6/results.jsonl` + `corpus_enriched_jsonl`)
//! Verified against Wave 6 `unsupported ability envelope` findings:
//! - **`creature.dies`**: **146 findings / 144 distinct cards**
//!   - `lower_dies_observer`: K1a (50), K1b (3), K3a (15: *Midnight Entourage* 8,
//!     *Vengeful Dead* 2, *Scion of Opulence* 2, *Totentanz*, *Minotaur, Roxxon CEO*,
//!     *Xathrid Necromancer*), K4 (14: *Skyclave Shadowcat* 6, *Blowfly Infestation* 3,
//!     *Rayblade Trooper* 2, *Promising Duskmage*, *Basri's Lieutenant*, *Slurrk*),
//!     K5a (7: *Grim Harvest*), K5b (3: *Field of Souls*), K5c (4: *Kheru Bloodsucker* 3,
//!     *Massacre Girl, Known Killer*), K5d (2: *Grim Feast*).
//!   - `lower_zone_graveyard_observer`: all of the above **plus** *Grakmaw*,
//!     *Nether Traitor*, *Dross Scorpion*, *Caldaia Guardian*, *Nick Valentine*,
//!     *Azlask*, *Luminous Broodmoth*, *Arnyn*, *The Swarmlord*, *Village Pillagers*,
//!     *Brazen Cannonade*, *Kardur*, *Garna, Bloodfist of Keld*,
//!     *Guardian of the Forgotten*, *Vogar*, *Jenova*, *Wilhelt, the Rotcleaver*
//!     (`death_keyword_absence` -> `excluded_keywords_any`).
//!     Total: **115 / 146** `creature.dies` findings cleanly lowered.
//! - **`permanent.graveyard`**: **71 findings / 71 distinct cards**
//!   - `lower_zone_graveyard_observer`: **64 / 71** findings cleanly covered
//!     (excluding 6 `haunted_permanent_departure` exile triggers and 1 `trigger_limit`
//!     *Teysa, Opulent Oligarch*; `bounty` counter *Chevill, Bane of Monsters* is supported).
//!
//! Explicitly out of scope (fails closed with `Err` for known external-state
//! predicates or `Ok(None)` for unsupported counter names / unknown fields):
//! - **K2** (`17+1` *Blood Cultist*, *Trophy Hunter*, *Hawkeye, Avenging Archer*):
//!   `source_dealt_damage_to_dead_incarnation_this_turn`
//! - `haunted_permanent_departure` (`6`, *Orzhov Euthanist*, *Orzhov Pontiff*)
//! - `event_subscriptions` (`2`, *Dreadhound*, *Millicent, Restless Revenant*)
//! - `fixed_public_state_condition` (`4`, *Bridge from Below* ×2, *Lurking Skirge*,
//!   *Mausoleum Harpy*; *Wilhelt*'s `death_keyword_absence` is lowered cleanly)
//! - `source_annotation.*` (`2`, *Species Specialist*, *Phenomenon Investigators*)
//! - `alone_combat_death_snapshot.*` (`1`, *Thijarian Witness*)
//! - `departure_counter_copy_has_counters` (`1`, *Buzzard-Wasp Colony*)
//! - Unmapped counter names outside `+1/+1`, `-1/-1`, `bounty`, `slime`
//!
//! ## Wiring Snippet (do NOT apply in standalone blitz)
//!
//! ### 1. `src/game/lowering/mod.rs`
//! ```rust,ignore
//! pub mod w9_dies_trigger;
//! ```
//!
//! ### 2. `src/game/lowering/triggers.rs` (near `lower_state_qualified_dies`, line ~1801)
//! ```rust,ignore
//! if let Some(lowered) = crate::lowering::triggers::entry_and_zone::death::lower_dies_observer(ability)? {
//!     // Emit extended Timing::Zone { transition: ZoneTiming::Dies, .. } carrying
//!     // `lowered.filter` (and register `lowered.source` on `Subscription`).
//! }
//! if let Some(lowered) = crate::lowering::triggers::entry_and_zone::death::lower_zone_graveyard_observer(ability)? {
//!     // Emit extended Timing::Zone { transition: ZoneTiming::Dies | ToGraveyard, .. }
//!     // carrying `lowered.filter` (preserving previous_controller, types_any/all,
//!     // stat bounds, color filters, keywords, permanent_state_*, etc.).
//! }
//! ```

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::{CardType, CounterKind};
use _np_rules_native::game::events::death_observers::{
    DiesControllerRelation, DiesObserverFilter, DiesOwnerRelation, DiesSubjectFilter,
    ToughnessBound,
};
use _np_rules_native::game::events::{InterveningCondition, SourceRoster};
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{LoweringError, LoweringResult, exact_keys as has_exact_keys};
use crate::lowering::input::AbilityIR;

const MAX_AST_DEPTH: u8 = 8;

/// Normalized trigger event for [`LoweredZoneGraveyardObserver`].
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum GraveyardTriggerEvent {
    CreatureDies,
    PermanentToGraveyard,
}

/// Source-relative relation for `owner` comparisons.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub(crate) enum ZoneOwnerRelation {
    #[default]
    Any,
    SourceOwner,
    NotSourceOwner,
    SourceController,
    NotSourceController,
}

/// Closed integer comparison bound (`gte`, `gt`, `lte`, `lt`).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum IntBound {
    AtLeast(i32),
    AtMost(i32),
}

/// Subject relationship for a `creature.dies` or `permanent.graveyard` observer.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub(crate) enum ZoneSubjectFilter {
    #[default]
    Any,
    /// `card != "$source.ref"`
    Another,
    /// `card_object_identity != "$source.logical_object_id"`
    AnotherIncarnation,
    /// `attachments contains_any ["$source.ref"]`
    AttachedToSource,
    /// `card == "$source.ref"` (with or without `card_object_identity == "$source.logical_object_id"`)
    SelfIncarnation { exact_logical_id: bool },
    /// `ANY(card == "$source.ref", ALL(card != "$source.ref", ...))` or
    /// `ANY(card_object_identity == "$source.logical_object_id", ALL(...))`
    SelfOrMatching {
        match_self_by_logical_id: bool,
        other_requires_card_ne: bool,
        other_requires_types_any: bool,
    },
    /// *Long Feng, Grand Secretariat*:
    /// `ANY(types contains_any ["land"], ALL(card != "$source.ref", types contains_any ["creature"]))`
    LandOrAnotherCreature,
}

/// Closed color filter for `colors` predicates.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum ColorFilter {
    /// `colors eq []` (*Azlask, the Swelling Scourge*)
    Colorless,
    /// `colors count_gte N` (*Rienne, Angel of Rebirth*)
    AtLeastCount(u32),
}

/// Closed counter filter for `counter_names` predicates.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum DiesCounterFilter {
    /// `counter_names contains_any ["+1/+1" | "-1/-1" | "bounty" | "slime"]`
    HasKind(CounterKind),
    /// `counter_names count_gte N` (*The Swarmlord*, *Village Pillagers*)
    CountAtLeast(u32),
}

/// Disjunctive stat bound (`ANY(power <= P, toughness <= T)`, e.g. *Arnyn*).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct PowerOrToughnessBound {
    pub(crate) power: IntBound,
    pub(crate) toughness: IntBound,
}

/// Lossless, closed filter covering Wave 6 `creature.dies` and
/// `permanent.graveyard` triggers with zero dropped clauses.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub(crate) struct ZoneGraveyardObserverFilter {
    pub(crate) subject: ZoneSubjectFilter,
    /// At least one of these types must match (`types contains_any [t1, t2]`).
    /// For `SelfOrMatching` where `types` appears only in the `other` branch
    /// (e.g. *Dross Scorpion*, *Scrap Trawler*, *Caldaia Guardian*), this stores
    /// the `other` branch's types.
    pub(crate) types_any: Vec<CardType>,
    /// All of these types must match (e.g. *Nick Valentine*: `artifact` AND `creature`).
    pub(crate) types_all: Vec<CardType>,
    /// Optional `types` requirement on the outer `ALL` wrapping a `SelfOrMatching`
    /// branch (e.g. *Jackdaw Savior*: `ALL(types: ["creature"], ANY(self, ...))`).
    pub(crate) outer_types_any: Vec<CardType>,
    pub(crate) subtypes_any: Vec<String>,
    pub(crate) controller: DiesControllerRelation,
    pub(crate) previous_controller: DiesControllerRelation,
    pub(crate) owner: ZoneOwnerRelation,
    /// Accepts `token eq false` or `token falsy true` (*Prowess of the Fair*).
    pub(crate) non_token_only: bool,
    pub(crate) power: Option<IntBound>,
    pub(crate) toughness: Option<IntBound>,
    pub(crate) power_or_toughness: Option<PowerOrToughnessBound>,
    pub(crate) mana_value: Option<IntBound>,
    pub(crate) color: Option<ColorFilter>,
    pub(crate) keywords_any: Vec<String>,
    pub(crate) excluded_keywords_any: Vec<String>,
    pub(crate) counter: Option<DiesCounterFilter>,
    /// Preserves `permanent_state_version == N` when present.
    pub(crate) permanent_state_version: Option<i64>,
    /// Preserves `permanent_state_attacking == true`.
    pub(crate) permanent_state_attacking: bool,
    /// Preserves `permanent_state_modified == true`.
    pub(crate) permanent_state_modified: bool,
    /// Preserves `source_controller_is_active_player == true`.
    pub(crate) source_controller_is_active_player: bool,
}

/// A lowered `creature.dies` or `permanent.graveyard` observer subscription.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct LoweredZoneGraveyardObserver {
    pub(crate) event: GraveyardTriggerEvent,
    pub(crate) source: SourceRoster,
    pub(crate) filter: ZoneGraveyardObserverFilter,
}

impl LoweredZoneGraveyardObserver {
    /// Convert back to the legacy [`LoweredDiesObserver`] when the event is
    /// `creature.dies` and every predicate fits losslessly in
    /// [`DiesObserverFilter`].
    pub(crate) fn to_dies_observer(&self) -> Option<LoweredDiesObserver> {
        if self.event != GraveyardTriggerEvent::CreatureDies {
            return None;
        }
        let subject = match self.filter.subject {
            ZoneSubjectFilter::Any => DiesSubjectFilter::Any,
            ZoneSubjectFilter::AttachedToSource => DiesSubjectFilter::AttachedToSource,
            ZoneSubjectFilter::SelfIncarnation { .. } => DiesSubjectFilter::SelfIncarnation,
            ZoneSubjectFilter::SelfOrMatching {
                match_self_by_logical_id: false,
                other_requires_card_ne: true,
                other_requires_types_any: false,
            } => DiesSubjectFilter::SelfOrMatching,
            _ => return None,
        };
        let owner = match self.filter.owner {
            ZoneOwnerRelation::Any => DiesOwnerRelation::Any,
            ZoneOwnerRelation::SourceOwner => DiesOwnerRelation::SourceOwner,
            ZoneOwnerRelation::SourceController => DiesOwnerRelation::SourceController,
            ZoneOwnerRelation::NotSourceController => DiesOwnerRelation::NotSourceController,
            ZoneOwnerRelation::NotSourceOwner => DiesOwnerRelation::NotSourceOwner,
        };
        let toughness = match self.filter.toughness {
            None => None,
            Some(IntBound::AtLeast(n)) => Some(ToughnessBound::AtLeast(n)),
            Some(IntBound::AtMost(n)) => Some(ToughnessBound::AtMost(n)),
        };
        let required_counter = match self.filter.counter {
            None => None,
            Some(DiesCounterFilter::HasKind(kind)) => Some(kind),
            Some(DiesCounterFilter::CountAtLeast(_)) => return None,
        };
        if self.filter.previous_controller != DiesControllerRelation::Any
            || !self.filter.types_all.is_empty()
            || !self.filter.outer_types_any.is_empty()
            || self.filter.power.is_some()
            || self.filter.power_or_toughness.is_some()
            || self.filter.mana_value.is_some()
            || self.filter.color.is_some()
            || self.filter.permanent_state_version.is_some()
            || self.filter.permanent_state_attacking
            || self.filter.permanent_state_modified
            || self.filter.source_controller_is_active_player
        {
            return None;
        }
        if self
            .filter
            .types_any
            .iter()
            .any(|ty| *ty != CardType::Creature)
        {
            return None;
        }
        Some(LoweredDiesObserver {
            source: self.source,
            filter: DiesObserverFilter {
                subject,
                require_creature: true,
                controller: self.filter.controller,
                owner,
                non_token_only: self.filter.non_token_only,
                types_any: Vec::new(),
                subtypes_any: self.filter.subtypes_any.clone(),
                toughness,
                required_counter,
                keywords_any: self.filter.keywords_any.clone(),
                excluded_keywords_any: self.filter.excluded_keywords_any.clone(),
                source_dealt_damage_this_turn: false,
                ..DiesObserverFilter::default()
            },
            intervening: None,
        })
    }
}

/// A lowered `#20 creature.dies` observer subscription descriptor ready to be
/// attached to `Timing::Zone { transition: ZoneTiming::Dies, .. }` once the
/// artifact schema carries `DiesObserverFilter`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct LoweredDiesObserver {
    pub(crate) source: SourceRoster,
    pub(crate) filter: DiesObserverFilter,
    pub(crate) intervening: Option<InterveningCondition>,
}

/// Lower a `creature.dies` [`AbilityIR`] into a closed [`LoweredDiesObserver`].
///
/// Returns:
/// - `Ok(None)` when the ability is not a `creature.dies` trigger, uses an
///   unsupported `active_zone`, has unsupported envelope fields, or uses a
///   condition outside the closed K1/K3/K4/K5 subset.
/// - `Err(_)` for explicit fail-closed diagnostics (e.g. K2 damage-ledger shape).
pub(crate) fn lower_dies_observer(ability: &AbilityIR) -> LoweringResult<Option<LoweredDiesObserver>> {
    if ability.event != "creature.dies" {
        return Ok(None);
    }
    let source = match ability.active_zone.as_str() {
        "battlefield" => SourceRoster::Battlefield,
        "graveyard" => SourceRoster::Graveyard,
        _ => return Ok(None),
    };
    if !has_supported_envelope(ability) {
        return Ok(None);
    }
    let Some(condition) = non_null_opt(&ability.event_condition) else {
        return Ok(None);
    };
    let Some(filter) = lower_dies_observer_condition(condition)? else {
        return Ok(None);
    };
    Ok(Some(LoweredDiesObserver {
        source,
        filter,
        intervening: None,
    }))
}

/// Lower a raw `event_condition` JSON value for `creature.dies` into a closed
/// [`DiesObserverFilter`].
pub(crate) fn lower_dies_observer_condition(
    condition: &Value,
) -> LoweringResult<Option<DiesObserverFilter>> {
    if let Some(err) = find_fail_closed_field(condition, MAX_AST_DEPTH, false) {
        return Err(err);
    }
    let mut clauses = Vec::new();
    if !flatten_all(condition, MAX_AST_DEPTH, &mut clauses) || clauses.is_empty() {
        return Ok(None);
    }

    let mut filter = DiesObserverFilter::default();
    let mut saw_card_eq_self = false;
    let mut saw_logical_id_eq_self = false;
    let mut saw_self_or_matching = false;
    let mut saw_attached = false;
    let mut saw_controller = false;
    let mut saw_owner = false;
    let mut saw_non_token = false;
    let mut saw_subtypes = false;
    let mut saw_keywords = false;
    let mut saw_toughness = false;
    let mut saw_counter = false;
    let mut saw_creature_type = false;
    let mut saw_source_dealt_damage = false;

    for clause in clauses {
        if let Some(map) = clause.as_object() {
            if map.len() == 1 && map.contains_key("any") {
                if saw_self_or_matching {
                    return Ok(None);
                }
                let Some(branch_filter) =
                    parse_legacy_self_or_matching_any(map.get("any").unwrap())
                else {
                    return Ok(None);
                };
                saw_self_or_matching = true;
                if !merge_legacy_self_or_matching(
                    &mut filter,
                    branch_filter,
                    &mut saw_controller,
                    &mut saw_non_token,
                    &mut saw_subtypes,
                    &mut saw_creature_type,
                ) {
                    return Ok(None);
                }
                continue;
            }
            if map.len() == 1 && map.contains_key("event_subscriptions") {
                return Ok(None);
            }
        }

        let Some((field, op, value)) = as_atom(clause) else {
            return Ok(None);
        };

        if let Some(err) = check_fail_closed_field(field) {
            return Err(err);
        }

        match (field, op) {
            ("attachments", "contains_any") => {
                if saw_attached || !is_single_string_array(value, "$source.ref") {
                    return Ok(None);
                }
                saw_attached = true;
            }
            ("card", "eq") => {
                if saw_card_eq_self || value.as_str() != Some("$source.ref") {
                    return Ok(None);
                }
                saw_card_eq_self = true;
            }
            ("card_object_identity", "eq") => {
                if saw_logical_id_eq_self || value.as_str() != Some("$source.logical_object_id") {
                    return Ok(None);
                }
                saw_logical_id_eq_self = true;
            }
            ("types", "contains_any") => {
                if !is_single_string_array(value, "creature") || saw_creature_type {
                    return Ok(None);
                }
                saw_creature_type = true;
            }
            ("subtypes", "contains_any") => {
                if saw_subtypes {
                    return Ok(None);
                }
                let Some(subtypes) = parse_nonempty_string_list(value) else {
                    return Ok(None);
                };
                saw_subtypes = true;
                filter.subtypes_any = subtypes;
            }
            ("keywords", "contains_any") => {
                if saw_keywords {
                    return Ok(None);
                }
                let Some(keywords) = parse_nonempty_string_list(value) else {
                    return Ok(None);
                };
                saw_keywords = true;
                filter.keywords_any = keywords;
            }
            ("controller", "eq") => {
                if saw_controller || value.as_str() != Some("$source.controller") {
                    return Ok(None);
                }
                saw_controller = true;
                filter.controller = DiesControllerRelation::SourceController;
            }
            ("controller", "ne") => {
                if saw_controller || value.as_str() != Some("$source.controller") {
                    return Ok(None);
                }
                saw_controller = true;
                filter.controller = DiesControllerRelation::NotSourceController;
            }
            ("owner", "eq") => {
                if saw_owner {
                    return Ok(None);
                }
                match value.as_str() {
                    Some("$source.owner") => filter.owner = DiesOwnerRelation::SourceOwner,
                    Some("$source.controller") => {
                        filter.owner = DiesOwnerRelation::SourceController
                    }
                    _ => return Ok(None),
                }
                saw_owner = true;
            }
            ("owner", "ne") => {
                if saw_owner {
                    return Ok(None);
                }
                match value.as_str() {
                    Some("$source.owner") => filter.owner = DiesOwnerRelation::NotSourceOwner,
                    Some("$source.controller") => {
                        filter.owner = DiesOwnerRelation::NotSourceController
                    }
                    _ => return Ok(None),
                }
                saw_owner = true;
            }
            ("token", "eq") => {
                if saw_non_token || value.as_bool() != Some(false) {
                    return Ok(None);
                }
                saw_non_token = true;
                filter.non_token_only = true;
            }
            ("toughness", op @ ("gte" | "gt" | "lte" | "lt")) => {
                if saw_toughness {
                    return Ok(None);
                }
                let Some(bound) = parse_toughness_bound(op, value) else {
                    return Ok(None);
                };
                saw_toughness = true;
                filter.toughness = Some(bound);
            }
            ("counter_names", "contains_any") => {
                if saw_counter {
                    return Ok(None);
                }
                let Some(kind) = parse_supported_counter(value) else {
                    return Ok(None);
                };
                saw_counter = true;
                filter.required_counter = Some(kind);
            }
            ("source_dealt_damage_to_dead_incarnation_this_turn", "eq") => {
                if saw_source_dealt_damage || value.as_bool() != Some(true) {
                    return Ok(None);
                }
                saw_source_dealt_damage = true;
                filter.source_dealt_damage_this_turn = true;
            }
            _ => return Ok(None),
        }
    }

    if saw_logical_id_eq_self && !saw_card_eq_self {
        return Ok(None);
    }

    let subject_modes = usize::from(saw_attached)
        + usize::from(saw_self_or_matching)
        + usize::from(saw_card_eq_self);
    if subject_modes > 1 {
        return Ok(None);
    }

    filter.subject = if saw_attached {
        DiesSubjectFilter::AttachedToSource
    } else if saw_self_or_matching {
        DiesSubjectFilter::SelfOrMatching
    } else if saw_card_eq_self {
        DiesSubjectFilter::SelfIncarnation
    } else {
        DiesSubjectFilter::Any
    };

    filter.require_creature = true;

    let has_narrowing = filter.subject != DiesSubjectFilter::Any
        || filter.controller != DiesControllerRelation::Any
        || filter.owner != DiesOwnerRelation::Any
        || filter.non_token_only
        || !filter.subtypes_any.is_empty()
        || !filter.keywords_any.is_empty()
        || filter.toughness.is_some()
        || filter.required_counter.is_some()
        || filter.source_dealt_damage_this_turn;
    if !has_narrowing {
        return Ok(None);
    }

    Ok(Some(filter))
}


/// Wave 7 extended `creature.dies` lowering into [`DiesObserverFilter`].
///
/// Covers 5 additional corpus shapes losslessly without changing legacy
/// [`lower_dies_observer`] behavior:
/// - **Arnyn, Deathbloom Botanist**: `any(power <= P, toughness <= T)`
/// - **Village Pillagers**: `counter_names count_gte N` (N >= 1)
/// - **Caldaia Guardian**: `SelfOrMatching` with `mana_value >= N`
/// - **Wilhelt, the Rotcleaver**: `card != $source.ref` + `previous_controller` +
///   `fixed_public_state_condition{kind: "death_keyword_absence"}`
/// - **Hawkeye, Avenging Archer**: `departing_creature_controller_is_source_opponent` +
///   `source_dealt_damage_to_dead_incarnation_this_turn`
pub(crate) fn is_flying_death_mana_return(ability: &AbilityIR) -> bool {
    ability.event == "permanent.graveyard" && ability.active_zone == "battlefield"
        && ability.event_condition.as_ref() == Some(&serde_json::json!({
            "all":[{"field":"types","op":"contains_any","value":["creature"]},
                {"any":[{"field":"card_object_identity","op":"eq","value":"$source.logical_object_id"},
                    {"all":[{"field":"controller","op":"eq","value":"$source.controller"},
                        {"field":"keywords","op":"contains_any","value":["flying"]}]}]}]
        }))
        && ability.target_schema.as_ref() == Some(&serde_json::json!({
            "categories":["card"],"count":1,"owner_relation":"you",
            "predicate":"mana_value_less_than_original_death","types_any":["creature"],"zones":["graveyard"]
        }))
        && ability.effects == [serde_json::json!({
            "op":"reanimate","card":"$target.0","controller":"$controller","tapped":false
        })]
        && ["target.card.mana_value_less_than_death_occurrence", "target.revalidate_resolution",
            "trigger.effect.fixed_event", "trigger.event.normalized_zone_change", "trigger.placement.apnap",
            "zone.change.destination_replacement", "zone.reanimate.fixed_target"]
            .into_iter().all(|capability| ability.has_capability(capability))
}

pub(crate) fn lower_dies_observer_extended(
    ability: &AbilityIR,
) -> LoweringResult<Option<LoweredDiesObserver>> {
    if ability.event != "creature.dies" {
        return Ok(None);
    }
    let source = match ability.active_zone.as_str() {
        "battlefield" => SourceRoster::Battlefield,
        "graveyard" => SourceRoster::Graveyard,
        _ => return Ok(None),
    };
    if !has_supported_envelope(ability) {
        return Ok(None);
    }
    let Some(condition) = non_null_opt(&ability.event_condition) else {
        return Ok(None);
    };
    let has_intervening_coverage = ability
        .coverage
        .iter()
        .any(|tag| tag == "intervening_condition");

    // Caldaia Guardian: `any(card == $source.ref, all(types, controller, card != self, mana_value gte N))`
    if let Some(map) = condition.as_object()
        && map.len() == 1
        && let Some(Value::Array(branches)) = map.get("any")
        && branches.len() == 2
    {
        let other = if is_card_eq_self(&branches[0]) {
            Some(&branches[1])
        } else if is_card_eq_self(&branches[1]) {
            Some(&branches[0])
        } else {
            None
        };
        if let Some(other_branch) = other {
            let mut other_clauses = Vec::new();
            if flatten_all(other_branch, MAX_AST_DEPTH, &mut other_clauses)
                && !other_clauses.is_empty()
            {
                let mut filter = DiesObserverFilter {
                    subject: DiesSubjectFilter::SelfOrMatching,
                    require_creature: true,
                    ..DiesObserverFilter::default()
                };
                let mut saw_ne = false;
                let mut saw_creature = false;
                let mut saw_ctrl = false;
                let mut saw_mv = false;
                let mut ok = true;
                for clause in other_clauses {
                    let Some((field, op, value)) = as_atom(clause) else {
                        ok = false;
                        break;
                    };
                    match (field, op) {
                        ("card", "ne") if !saw_ne && value.as_str() == Some("$source.ref") => {
                            saw_ne = true;
                        }
                        ("types", "contains_any")
                            if !saw_creature && is_single_string_array(value, "creature") =>
                        {
                            saw_creature = true;
                        }
                        ("controller", "eq")
                            if !saw_ctrl && value.as_str() == Some("$source.controller") =>
                        {
                            saw_ctrl = true;
                            filter.controller = DiesControllerRelation::SourceController;
                        }
                        ("controller", "ne")
                            if !saw_ctrl && value.as_str() == Some("$source.controller") =>
                        {
                            saw_ctrl = true;
                            filter.controller = DiesControllerRelation::NotSourceController;
                        }
                        ("mana_value", "gte") if !saw_mv => {
                            let Some(n) = value.as_u64().and_then(|v| u32::try_from(v).ok()) else {
                                ok = false;
                                break;
                            };
                            saw_mv = true;
                            filter.mana_value_min = Some(n);
                        }
                        ("mana_value", "gt") if !saw_mv => {
                            let Some(n) = value
                                .as_u64()
                                .and_then(|v| v.checked_add(1))
                                .and_then(|v| u32::try_from(v).ok())
                            else {
                                ok = false;
                                break;
                            };
                            saw_mv = true;
                            filter.mana_value_min = Some(n);
                        }
                        _ => {
                            ok = false;
                            break;
                        }
                    }
                }
                if source == SourceRoster::Battlefield && !has_intervening_coverage && ok && saw_ne && saw_mv {
                    return Ok(Some(LoweredDiesObserver {
                        source,
                        filter,
                        intervening: None,
                    }));
                }
            }
        }
        return Ok(None);
    }

    let mut clauses = Vec::new();
    if !flatten_all(condition, MAX_AST_DEPTH, &mut clauses) || clauses.is_empty() {
        return Ok(None);
    }

    let mut filter = DiesObserverFilter {
        require_creature: true,
        ..DiesObserverFilter::default()
    };
    let mut intervening: Option<InterveningCondition> = None;
    let mut saw_creature = false;
    let mut saw_ctrl = false;
    let mut saw_owner = false;
    let mut saw_non_token = false;
    let mut saw_ne_self = false;
    let mut saw_subtypes = false;
    let mut saw_excl_kw = false;
    let mut saw_pt = false;
    let mut saw_required_counter = false;
    let mut saw_counter_min = false;
    let mut saw_dmg_history = false;
    let mut saw_state_version = false;
    let mut saw_state_modified = false;
    let mut saw_chosen_type = false;
    let mut keyword_absence_subtype: Option<String> = None;

    for clause in clauses {
        if let Some(map) = clause.as_object() {
            // Arnyn: `any(power lte P, toughness lte T)`
            if map.len() == 1
                && let Some(Value::Array(children)) = map.get("any")
                && children.len() == 2
            {
                if saw_pt {
                    return Ok(None);
                }
                let Some(bound) = parse_power_or_toughness_any(&children[0], &children[1]) else {
                    return Ok(None);
                };
                match (bound.power, bound.toughness) {
                    (IntBound::AtMost(p), IntBound::AtMost(t)) => {
                        filter.power_or_toughness_at_most = Some((p, t));
                        saw_pt = true;
                        continue;
                    }
                    _ => return Ok(None),
                }
            }
            // Wilhelt: `death_keyword_absence`; Bridge from Below / Lurking Skirge: `source_matches_query`
            if map.get("field").and_then(Value::as_str) == Some("fixed_public_state_condition") {
                if let Some(parsed_intervening) = parse_source_matches_query(map, source) {
                    if intervening.is_some() {
                        return Ok(None);
                    }
                    intervening = Some(parsed_intervening);
                    continue;
                }
                if source != SourceRoster::Battlefield || saw_excl_kw || !is_death_keyword_absence_shape(map) {
                    return Ok(None);
                }
                let Some(cond) = map.get("condition").and_then(Value::as_object) else {
                    return Ok(None);
                };
                let Some(kw) = cond.get("keyword").and_then(parse_single_lowercase_token) else {
                    return Ok(None);
                };
                if let Some(st_val) = cond.get("subtype").filter(|v| !v.is_null()) {
                    let Some(st) = parse_single_lowercase_token(st_val) else {
                        return Ok(None);
                    };
                    keyword_absence_subtype = Some(st);
                }
                filter.excluded_keywords_any = vec![kw];
                saw_excl_kw = true;
                continue;
            }
        }

        let Some((field, op, value)) = as_atom(clause) else {
            return Ok(None);
        };
        match (field, op) {
            ("types", "contains_any") => {
                if saw_creature || !is_single_string_array(value, "creature") {
                    return Ok(None);
                }
                saw_creature = true;
            }
            ("controller" | "previous_controller", "eq") => {
                if saw_ctrl || value.as_str() != Some("$source.controller") {
                    return Ok(None);
                }
                saw_ctrl = true;
                filter.controller = DiesControllerRelation::SourceController;
            }
            ("controller" | "previous_controller", "ne") => {
                if saw_ctrl || value.as_str() != Some("$source.controller") {
                    return Ok(None);
                }
                saw_ctrl = true;
                filter.controller = DiesControllerRelation::NotSourceController;
            }
            ("departing_creature_controller_is_source_opponent", "eq") => {
                if saw_ctrl || value.as_bool() != Some(true) {
                    return Ok(None);
                }
                saw_ctrl = true;
                filter.controller = DiesControllerRelation::NotSourceController;
            }
            ("card", "ne") => {
                if saw_ne_self || value.as_str() != Some("$source.ref") {
                    return Ok(None);
                }
                saw_ne_self = true;
                filter.exclude_self = true;
            }
            ("subtypes", "contains_any") => {
                if saw_subtypes {
                    return Ok(None);
                }
                let Some(subtypes) = parse_nonempty_string_list(value) else {
                    return Ok(None);
                };
                saw_subtypes = true;
                filter.subtypes_any = subtypes;
            }
            ("counter_names", "count_gte") => {
                if saw_counter_min {
                    return Ok(None);
                }
                let Some(n) = value.as_u64().and_then(|v| u32::try_from(v).ok()) else {
                    return Ok(None);
                };
                if n == 0 {
                    return Ok(None);
                }
                saw_counter_min = true;
                filter.min_counter_kinds = Some(n);
            }
            ("owner", "eq") => {
                if saw_owner {
                    return Ok(None);
                }
                filter.owner = match value.as_str() {
                    Some("$source.owner") => DiesOwnerRelation::SourceOwner,
                    Some("$source.controller") => DiesOwnerRelation::SourceController,
                    _ => return Ok(None),
                };
                saw_owner = true;
            }
            ("owner", "ne") => {
                if saw_owner {
                    return Ok(None);
                }
                filter.owner = match value.as_str() {
                    Some("$source.owner") => DiesOwnerRelation::NotSourceOwner,
                    Some("$source.controller") => DiesOwnerRelation::NotSourceController,
                    _ => return Ok(None),
                };
                saw_owner = true;
            }
            ("token", "eq") => {
                if saw_non_token || value.as_bool() != Some(false) {
                    return Ok(None);
                }
                saw_non_token = true;
                filter.non_token_only = true;
            }
            ("counter_names", "contains_any") => {
                if saw_required_counter || saw_counter_min {
                    return Ok(None);
                }
                let Some(kind) = parse_supported_counter(value) else {
                    return Ok(None);
                };
                saw_required_counter = true;
                filter.required_counter = Some(kind);
            }
            ("departure_counter_copy_has_counters", "eq") => {
                if saw_counter_min || saw_required_counter || value.as_bool() != Some(true) {
                    return Ok(None);
                }
                saw_counter_min = true;
                filter.min_counter_kinds = Some(1);
            }
            ("permanent_state_version", "eq") => {
                if saw_state_version || value.as_u64() != Some(1) {
                    return Ok(None);
                }
                saw_state_version = true;
            }
            ("permanent_state_modified", "eq") => {
                if saw_state_modified || value.as_bool() != Some(true) {
                    return Ok(None);
                }
                saw_state_modified = true;
                filter.require_modified = true;
            }
            ("source_annotation.chosen_creature_type", "in") => {
                if saw_chosen_type || value.as_str() != Some("$context.subtypes") {
                    return Ok(None);
                }
                saw_chosen_type = true;
                filter.matches_source_chosen_creature_type = true;
            }
            ("source_dealt_damage_to_dead_incarnation_this_turn", "eq") => {
                if saw_dmg_history || value.as_bool() != Some(true) {
                    return Ok(None);
                }
                saw_dmg_history = true;
                filter.source_dealt_damage_this_turn = true;
            }
            _ => return Ok(None),
        }
    }

    if saw_state_modified && !saw_state_version {
        return Ok(None);
    }
    // A fact about the departed incarnation is fixed at the event. Its typed
    // filter already proves the guard. Only a live source query needs a
    // separate resolution-time condition. Do not let an unrelated coverage
    // tag authorize a missing live condition.
    let captured_guard = source == SourceRoster::Battlefield
        && intervening.is_none()
        && ((saw_dmg_history && ability.has_coverage("intervening_damage_to_departing_creature"))
            || (saw_excl_kw && ability.has_coverage("controlled_creature_death_keyword_absence_v1")));
    if has_intervening_coverage != (intervening.is_some() || captured_guard) {
        return Ok(None);
    }
    if source == SourceRoster::Graveyard
        && (intervening.is_none()
            || saw_ne_self
            || saw_ctrl
            || saw_state_version
            || saw_state_modified
            || saw_chosen_type
            || saw_pt
            || saw_required_counter
            || saw_counter_min
            || saw_excl_kw
            || saw_dmg_history)
    {
        return Ok(None);
    }

    if let Some(st) = keyword_absence_subtype
        && !filter.subtypes_any.iter().any(|s| s == &st)
    {
        return Ok(None);
    }

    let is_extended = saw_pt
        || saw_counter_min
        || saw_excl_kw
        || saw_dmg_history
        || saw_ne_self
        || saw_state_modified
        || saw_chosen_type
        || intervening.is_some();
    if !is_extended {
        return Ok(None);
    }
    if filter.validate().is_err() {
        return Ok(None);
    }
    Ok(Some(LoweredDiesObserver {
        source,
        filter,
        intervening,
    }))
}

/// Lower either a `creature.dies` or `permanent.graveyard` [`AbilityIR`] into a
/// lossless [`LoweredZoneGraveyardObserver`].
pub(crate) fn lower_zone_graveyard_observer(
    ability: &AbilityIR,
) -> LoweringResult<Option<LoweredZoneGraveyardObserver>> {
    let event = match ability.event.as_str() {
        "creature.dies" => GraveyardTriggerEvent::CreatureDies,
        "permanent.graveyard" => GraveyardTriggerEvent::PermanentToGraveyard,
        _ => return Ok(None),
    };
    let source = match ability.active_zone.as_str() {
        "battlefield" => SourceRoster::Battlefield,
        "graveyard" => SourceRoster::Graveyard,
        _ => return Ok(None),
    };
    if !has_supported_envelope(ability) {
        return Ok(None);
    }
    let Some(condition) = non_null_opt(&ability.event_condition) else {
        return Ok(None);
    };
    let Some(filter) = lower_zone_graveyard_observer_condition(event, condition)? else {
        return Ok(None);
    };
    Ok(Some(LoweredZoneGraveyardObserver {
        event,
        source,
        filter,
    }))
}

/// Lower a raw `event_condition` JSON value for `creature.dies` or
/// `permanent.graveyard` into a lossless [`ZoneGraveyardObserverFilter`].
pub(crate) fn lower_zone_graveyard_observer_condition(
    event: GraveyardTriggerEvent,
    condition: &Value,
) -> LoweringResult<Option<ZoneGraveyardObserverFilter>> {
    if let Some(err) = find_fail_closed_field(condition, MAX_AST_DEPTH, true) {
        return Err(err);
    }
    let mut clauses = Vec::new();
    if !flatten_all(condition, MAX_AST_DEPTH, &mut clauses) || clauses.is_empty() {
        return Ok(None);
    }

    let mut filter = ZoneGraveyardObserverFilter::default();
    let mut flags = ParseFlags::default();

    for clause in clauses {
        if let Some(map) = clause.as_object() {
            if map.len() == 1 {
                if let Some(any_val) = map.get("any") {
                    if !parse_any_clause(any_val, &mut filter, &mut flags)? {
                        return Ok(None);
                    }
                    continue;
                }
                if let Some(not_val) = map.get("not") {
                    if !parse_not_clause(not_val, &mut filter, &mut flags) {
                        return Ok(None);
                    }
                    continue;
                }
                if map.contains_key("event_subscriptions") {
                    return Err(LoweringError::native(
                        "zone graveyard trigger `event_subscriptions` requires composite event subscription lowering",
                    ));
                }
            } else if map.get("field").and_then(Value::as_str)
                == Some("fixed_public_state_condition")
            {
                if !try_apply_death_keyword_absence(map, &mut filter, &mut flags)? {
                    return Ok(None);
                }
                continue;
            }
        }

        let Some((field, op, value)) = as_atom(clause) else {
            return Ok(None);
        };

        if !apply_zone_atom(field, op, value, &mut filter, &mut flags, false)? {
            return Ok(None);
        }
    }

    // Validate subject consistency.
    if flags.saw_logical_id_eq_self && !flags.saw_card_eq_self {
        return Ok(None);
    }
    let subject_modes = usize::from(flags.saw_attached)
        + usize::from(flags.saw_self_or_matching)
        + usize::from(flags.saw_card_eq_self)
        + usize::from(flags.saw_card_ne_self)
        + usize::from(flags.saw_logical_id_ne_self)
        + usize::from(flags.saw_land_or_another_creature);
    if subject_modes > 1 {
        return Ok(None);
    }

    if !flags.saw_self_or_matching && !flags.saw_land_or_another_creature {
        filter.subject = if flags.saw_attached {
            ZoneSubjectFilter::AttachedToSource
        } else if flags.saw_card_eq_self {
            ZoneSubjectFilter::SelfIncarnation {
                exact_logical_id: flags.saw_logical_id_eq_self,
            }
        } else if flags.saw_card_ne_self {
            ZoneSubjectFilter::Another
        } else if flags.saw_logical_id_ne_self {
            ZoneSubjectFilter::AnotherIncarnation
        } else {
            ZoneSubjectFilter::Any
        };
    }

    if !flags.outer_types_any.is_empty() {
        filter.outer_types_any = flags.outer_types_any;
    }

    // `permanent_state_attacking` / `permanent_state_modified` require the version tag.
    if (filter.permanent_state_attacking || filter.permanent_state_modified)
        && filter.permanent_state_version.is_none()
    {
        return Ok(None);
    }

    let has_narrowing = filter.subject != ZoneSubjectFilter::Any
        || !filter.types_any.is_empty()
        || !filter.types_all.is_empty()
        || !filter.outer_types_any.is_empty()
        || !filter.subtypes_any.is_empty()
        || filter.controller != DiesControllerRelation::Any
        || filter.previous_controller != DiesControllerRelation::Any
        || filter.owner != ZoneOwnerRelation::Any
        || filter.non_token_only
        || filter.power.is_some()
        || filter.toughness.is_some()
        || filter.power_or_toughness.is_some()
        || filter.mana_value.is_some()
        || filter.color.is_some()
        || !filter.keywords_any.is_empty()
        || !filter.excluded_keywords_any.is_empty()
        || filter.counter.is_some()
        || filter.permanent_state_version.is_some()
        || filter.permanent_state_attacking
        || filter.permanent_state_modified
        || filter.source_controller_is_active_player;

    if !has_narrowing {
        return Ok(None);
    }

    // For `creature.dies`, preserve `creature` type semantics when no explicit
    // `types_any`/`types_all` were given; do not drop any explicit type filter.
    let _ = event;

    Ok(Some(filter))
}

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

#[derive(Default)]
struct ParseFlags {
    saw_attached: bool,
    saw_card_eq_self: bool,
    saw_card_ne_self: bool,
    saw_logical_id_eq_self: bool,
    saw_logical_id_ne_self: bool,
    saw_self_or_matching: bool,
    saw_land_or_another_creature: bool,
    saw_types_any: bool,
    saw_subtypes: bool,
    saw_controller: bool,
    saw_previous_controller: bool,
    saw_owner: bool,
    saw_non_token: bool,
    saw_power: bool,
    saw_toughness: bool,
    saw_power_or_toughness: bool,
    saw_mana_value: bool,
    saw_color: bool,
    saw_keywords: bool,
    saw_excluded_keywords: bool,
    saw_counter: bool,
    saw_state_version: bool,
    saw_state_attacking: bool,
    saw_state_modified: bool,
    saw_active_player: bool,
    outer_types_any: Vec<CardType>,
}

fn has_supported_envelope(ability: &AbilityIR) -> bool {
    ability.handlers.is_empty()
        && non_null_opt(&ability.cost_schema).is_none()
        && non_null_opt(&ability.trigger_limit).is_none()
        && ability.destination.is_none()
        && !ability.effects.is_empty()
}

fn check_fail_closed_field(field: &str) -> Option<LoweringError> {
    match field {
        "haunted_permanent_departure" => Some(LoweringError::native(
            "permanent.graveyard (`haunted_permanent_departure`) requires haunt link state tracking",
        )),
        "fixed_public_state_condition" => Some(LoweringError::native(
            "graveyard trigger `fixed_public_state_condition` requires public state query lowering",
        )),
        "departure_counter_copy_has_counters" => Some(LoweringError::native(
            "creature.dies `departure_counter_copy_has_counters` requires pre-departure counter copy receipt",
        )),
        f if f.starts_with("source_annotation.") => Some(LoweringError::native(format!(
            "graveyard trigger `{f}` requires source annotation tracking"
        ))),
        f if f.starts_with("alone_combat_death_snapshot.") => Some(LoweringError::native(format!(
            "creature.dies `{f}` requires alone-combat departure snapshot"
        ))),
        _ => None,
    }
}

/// Recursively scan a condition AST for fail-closed external-state fields so
/// they return explicit `Err(...)` even when wrapped in 4-key atoms (e.g.
/// `fixed_public_state_condition`), nested inside `any` (e.g.
/// `alone_combat_death_snapshot.*`), or preceded by an unsupported atom (e.g.
/// Hawkeye's `departing_creature_controller_is_source_opponent`).
fn find_fail_closed_field(
    node: &Value,
    depth: u8,
    allow_death_keyword_absence: bool,
) -> Option<LoweringError> {
    if depth == 0 {
        return None;
    }
    let map = node.as_object()?;
    if let Some(field) = map.get("field").and_then(Value::as_str) {
        if field == "fixed_public_state_condition"
            && allow_death_keyword_absence
            && is_death_keyword_absence_shape(map)
        {
            return None;
        }
        if let Some(err) = check_fail_closed_field(field) {
            return Some(err);
        }
    }
    for key in ["all", "any"] {
        if let Some(children) = map.get(key).and_then(Value::as_array) {
            for child in children {
                if let Some(err) =
                    find_fail_closed_field(child, depth - 1, allow_death_keyword_absence)
                {
                    return Some(err);
                }
            }
        }
    }
    if let Some(inner) = map.get("not") {
        return find_fail_closed_field(inner, depth - 1, allow_death_keyword_absence);
    }
    None
}

fn parse_source_matches_query(
    map: &Map<String, Value>,
    source: SourceRoster,
) -> Option<InterveningCondition> {
    if !has_exact_keys(map, &["condition", "field", "op", "value"]) {
        return None;
    }
    if map.get("field").and_then(Value::as_str) != Some("fixed_public_state_condition")
        || map.get("op").and_then(Value::as_str) != Some("truthy")
        || map.get("value").and_then(Value::as_bool) != Some(true)
    {
        return None;
    }
    let cond = map.get("condition").and_then(Value::as_object)?;
    if !has_exact_keys(
        cond,
        &[
            "amount",
            "counter_name",
            "kind",
            "predicate",
            "quantity",
            "schema_version",
        ],
    ) {
        return None;
    }
    if cond.get("kind").and_then(Value::as_str) != Some("source_matches_query")
        || cond.get("schema_version").and_then(Value::as_u64) != Some(2)
        || !cond.get("amount").is_some_and(Value::is_null)
        || !cond.get("counter_name").is_some_and(Value::is_null)
        || !cond.get("quantity").is_some_and(Value::is_null)
    {
        return None;
    }
    let pred = cond.get("predicate").and_then(Value::as_object)?;
    if !has_exact_keys(
        pred,
        &[
            "colors_all",
            "colors_any",
            "controller",
            "exclude_ref",
            "excluded_types",
            "include_phased_out",
            "keywords_all",
            "known_to_actor",
            "owner",
            "subtypes_all",
            "supertypes_all",
            "tapped",
            "token",
            "types_all",
            "types_any",
            "zones",
        ],
    ) {
        return None;
    }
    for empty_key in [
        "colors_all",
        "colors_any",
        "excluded_types",
        "keywords_all",
        "subtypes_all",
        "supertypes_all",
        "types_any",
    ] {
        if !pred.get(empty_key).and_then(Value::as_array)?.is_empty() {
            return None;
        }
    }
    for null_key in ["controller", "exclude_ref", "known_to_actor", "owner", "tapped", "token"] {
        if !pred.get(null_key).is_some_and(Value::is_null) {
            return None;
        }
    }
    if pred.get("include_phased_out").and_then(Value::as_bool) != Some(false) {
        return None;
    }
    let zones = pred.get("zones").and_then(Value::as_array)?;
    if zones.len() != 1 {
        return None;
    }
    let zone = match zones[0].as_str()? {
        "battlefield" => Zone::Battlefield,
        "graveyard" => Zone::Graveyard,
        _ => return None,
    };
    let expected_zone = match source {
        SourceRoster::Battlefield => Zone::Battlefield,
        SourceRoster::Graveyard => Zone::Graveyard,
        _ => return None,
    };
    if zone != expected_zone {
        return None;
    }
    let types_all_val = pred.get("types_all")?;
    let types_all_arr = types_all_val.as_array()?;
    if types_all_arr.is_empty() {
        Some(InterveningCondition::SourceInZone { zone })
    } else if zone == Zone::Battlefield {
        let types_all = parse_card_types(types_all_val)?;
        Some(InterveningCondition::SourceHasTypes { zone, types_all })
    } else {
        None
    }
}

fn is_death_keyword_absence_shape(map: &Map<String, Value>) -> bool {
    if !has_exact_keys(map, &["condition", "field", "op", "value"]) {
        return false;
    }
    if map.get("field").and_then(Value::as_str) != Some("fixed_public_state_condition")
        || map.get("op").and_then(Value::as_str) != Some("truthy")
        || map.get("value").and_then(Value::as_bool) != Some(true)
    {
        return false;
    }
    let Some(cond) = map.get("condition").and_then(Value::as_object) else {
        return false;
    };
    has_exact_keys(cond, &["keyword", "kind", "schema_version", "subtype"])
        && cond.get("kind").and_then(Value::as_str) == Some("death_keyword_absence")
        && cond.get("schema_version").and_then(Value::as_u64) == Some(1)
}

fn parse_single_lowercase_token(value: &Value) -> Option<String> {
    let raw = value.as_str()?;
    let trimmed = raw.trim();
    if trimmed.is_empty() || trimmed != raw || raw.chars().any(char::is_whitespace) {
        return None;
    }
    Some(trimmed.to_ascii_lowercase())
}

/// Lowers `fixed_public_state_condition` with `kind == "death_keyword_absence"`
/// (e.g. *Wilhelt, the Rotcleaver*) losslessly into `excluded_keywords_any`
/// (and verifies/records the optional `subtype`).
fn try_apply_death_keyword_absence(
    map: &Map<String, Value>,
    filter: &mut ZoneGraveyardObserverFilter,
    flags: &mut ParseFlags,
) -> LoweringResult<bool> {
    if !is_death_keyword_absence_shape(map) {
        return Err(LoweringError::native(
            "graveyard trigger `fixed_public_state_condition` requires public state query lowering",
        ));
    }
    let cond = map
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native(
                "graveyard trigger `fixed_public_state_condition` missing condition object",
            )
        })?;
    let Some(keyword) = cond.get("keyword").and_then(parse_single_lowercase_token) else {
        return Ok(false);
    };
    if flags.saw_excluded_keywords {
        return Ok(false);
    }
    if let Some(subtype_val) = cond.get("subtype").filter(|v| !v.is_null()) {
        let Some(subtype) = parse_single_lowercase_token(subtype_val) else {
            return Ok(false);
        };
        if flags.saw_subtypes {
            if filter.subtypes_any.len() != 1 || filter.subtypes_any[0] != subtype {
                return Ok(false);
            }
        } else {
            flags.saw_subtypes = true;
            filter.subtypes_any = vec![subtype];
        }
    }
    flags.saw_excluded_keywords = true;
    filter.excluded_keywords_any = vec![keyword];
    Ok(true)
}

fn apply_zone_atom(
    field: &str,
    op: &str,
    value: &Value,
    filter: &mut ZoneGraveyardObserverFilter,
    flags: &mut ParseFlags,
    in_other_branch: bool,
) -> LoweringResult<bool> {
    if let Some(err) = check_fail_closed_field(field) {
        return Err(err);
    }

    match (field, op) {
        ("attachments", "contains_any") => {
            if in_other_branch
                || flags.saw_attached
                || !is_single_string_array(value, "$source.ref")
            {
                return Ok(false);
            }
            flags.saw_attached = true;
        }
        ("card", "eq") => {
            if in_other_branch || flags.saw_card_eq_self || value.as_str() != Some("$source.ref") {
                return Ok(false);
            }
            flags.saw_card_eq_self = true;
        }
        ("card", "ne") => {
            if in_other_branch || flags.saw_card_ne_self || value.as_str() != Some("$source.ref") {
                return Ok(false);
            }
            flags.saw_card_ne_self = true;
        }
        ("card_object_identity", "eq") => {
            if in_other_branch
                || flags.saw_logical_id_eq_self
                || value.as_str() != Some("$source.logical_object_id")
            {
                return Ok(false);
            }
            flags.saw_logical_id_eq_self = true;
        }
        ("card_object_identity", "ne") => {
            if in_other_branch
                || flags.saw_logical_id_ne_self
                || value.as_str() != Some("$source.logical_object_id")
            {
                return Ok(false);
            }
            flags.saw_logical_id_ne_self = true;
        }
        ("types", "contains_any") => {
            let Some(types) = parse_card_types(value) else {
                return Ok(false);
            };
            if flags.saw_types_any {
                // Multiple single-type `contains_any` conjuncts mean ALL of those types
                // (e.g. Nick Valentine: `artifact` AND `creature`).
                if filter.types_any.len() != 1 || types.len() != 1 {
                    return Ok(false);
                }
                let prev = filter.types_any.remove(0);
                filter.types_all.push(prev);
                filter.types_all.push(types[0]);
            } else if !filter.types_all.is_empty() {
                if types.len() != 1 {
                    return Ok(false);
                }
                filter.types_all.push(types[0]);
            } else {
                flags.saw_types_any = true;
                filter.types_any = types;
            }
        }
        ("subtypes", "contains_any") => {
            if flags.saw_subtypes {
                return Ok(false);
            }
            let Some(subtypes) = parse_nonempty_string_list(value) else {
                return Ok(false);
            };
            flags.saw_subtypes = true;
            filter.subtypes_any = subtypes;
        }
        ("controller", "eq") => {
            if flags.saw_controller || value.as_str() != Some("$source.controller") {
                return Ok(false);
            }
            flags.saw_controller = true;
            filter.controller = DiesControllerRelation::SourceController;
        }
        ("controller", "ne") => {
            if flags.saw_controller || value.as_str() != Some("$source.controller") {
                return Ok(false);
            }
            flags.saw_controller = true;
            filter.controller = DiesControllerRelation::NotSourceController;
        }
        ("previous_controller", "eq") => {
            if flags.saw_previous_controller || value.as_str() != Some("$source.controller") {
                return Ok(false);
            }
            flags.saw_previous_controller = true;
            filter.previous_controller = DiesControllerRelation::SourceController;
        }
        ("previous_controller", "ne") => {
            if flags.saw_previous_controller || value.as_str() != Some("$source.controller") {
                return Ok(false);
            }
            flags.saw_previous_controller = true;
            filter.previous_controller = DiesControllerRelation::NotSourceController;
        }
        ("owner", "eq") => {
            if flags.saw_owner {
                return Ok(false);
            }
            match value.as_str() {
                Some("$source.owner") => filter.owner = ZoneOwnerRelation::SourceOwner,
                Some("$source.controller") => filter.owner = ZoneOwnerRelation::SourceController,
                _ => return Ok(false),
            }
            flags.saw_owner = true;
        }
        ("owner", "ne") => {
            if flags.saw_owner {
                return Ok(false);
            }
            match value.as_str() {
                Some("$source.owner") => filter.owner = ZoneOwnerRelation::NotSourceOwner,
                Some("$source.controller") => filter.owner = ZoneOwnerRelation::NotSourceController,
                _ => return Ok(false),
            }
            flags.saw_owner = true;
        }
        ("token", "eq") => {
            if flags.saw_non_token || value.as_bool() != Some(false) {
                return Ok(false);
            }
            flags.saw_non_token = true;
            filter.non_token_only = true;
        }
        ("token", "falsy") => {
            if flags.saw_non_token || value.as_bool() != Some(true) {
                return Ok(false);
            }
            flags.saw_non_token = true;
            filter.non_token_only = true;
        }
        ("power", op @ ("gte" | "gt" | "lte" | "lt")) => {
            if flags.saw_power {
                return Ok(false);
            }
            let Some(bound) = parse_int_bound(op, value) else {
                return Ok(false);
            };
            flags.saw_power = true;
            filter.power = Some(bound);
        }
        ("toughness", op @ ("gte" | "gt" | "lte" | "lt")) => {
            if flags.saw_toughness {
                return Ok(false);
            }
            let Some(bound) = parse_int_bound(op, value) else {
                return Ok(false);
            };
            flags.saw_toughness = true;
            filter.toughness = Some(bound);
        }
        ("mana_value", op @ ("gte" | "gt" | "lte" | "lt")) => {
            if flags.saw_mana_value {
                return Ok(false);
            }
            let Some(bound) = parse_int_bound(op, value) else {
                return Ok(false);
            };
            flags.saw_mana_value = true;
            filter.mana_value = Some(bound);
        }
        ("colors", "eq") => {
            if flags.saw_color {
                return Ok(false);
            }
            let Some(arr) = value.as_array() else {
                return Ok(false);
            };
            if !arr.is_empty() {
                return Ok(false);
            }
            flags.saw_color = true;
            filter.color = Some(ColorFilter::Colorless);
        }
        ("colors", "count_gte") => {
            if flags.saw_color {
                return Ok(false);
            }
            let Some(n) = parse_positive_u32(value) else {
                return Ok(false);
            };
            flags.saw_color = true;
            filter.color = Some(ColorFilter::AtLeastCount(n));
        }
        ("keywords", "contains_any") => {
            if flags.saw_keywords {
                return Ok(false);
            }
            let Some(kws) = parse_nonempty_string_list(value) else {
                return Ok(false);
            };
            flags.saw_keywords = true;
            filter.keywords_any = kws;
        }
        ("counter_names", "contains_any") => {
            if flags.saw_counter {
                return Ok(false);
            }
            let Some(kind) = parse_supported_counter(value) else {
                return Ok(false);
            };
            flags.saw_counter = true;
            filter.counter = Some(DiesCounterFilter::HasKind(kind));
        }
        ("counter_names", "count_gte") => {
            if flags.saw_counter {
                return Ok(false);
            }
            let Some(n) = parse_positive_u32(value) else {
                return Ok(false);
            };
            flags.saw_counter = true;
            filter.counter = Some(DiesCounterFilter::CountAtLeast(n));
        }
        ("permanent_state_version", "eq") => {
            if flags.saw_state_version {
                return Ok(false);
            }
            let Some(ver) = value.as_i64() else {
                return Ok(false);
            };
            if ver < 0 {
                return Ok(false);
            }
            flags.saw_state_version = true;
            filter.permanent_state_version = Some(ver);
        }
        ("permanent_state_attacking", "eq") => {
            if flags.saw_state_attacking || value.as_bool() != Some(true) {
                return Ok(false);
            }
            flags.saw_state_attacking = true;
            filter.permanent_state_attacking = true;
        }
        ("permanent_state_modified", "eq") => {
            if flags.saw_state_modified || value.as_bool() != Some(true) {
                return Ok(false);
            }
            flags.saw_state_modified = true;
            filter.permanent_state_modified = true;
        }
        ("source_controller_is_active_player", "eq") => {
            if flags.saw_active_player || value.as_bool() != Some(true) {
                return Ok(false);
            }
            flags.saw_active_player = true;
            filter.source_controller_is_active_player = true;
        }
        _ => return Ok(false),
    }

    Ok(true)
}

fn parse_not_clause(
    not_val: &Value,
    filter: &mut ZoneGraveyardObserverFilter,
    flags: &mut ParseFlags,
) -> bool {
    if flags.saw_excluded_keywords {
        return false;
    }
    let Some((field, op, value)) = as_atom(not_val) else {
        return false;
    };
    if field != "keywords" || op != "contains_any" {
        return false;
    }
    let Some(kws) = parse_nonempty_string_list(value) else {
        return false;
    };
    flags.saw_excluded_keywords = true;
    filter.excluded_keywords_any = kws;
    true
}

fn parse_any_clause(
    any_val: &Value,
    filter: &mut ZoneGraveyardObserverFilter,
    flags: &mut ParseFlags,
) -> LoweringResult<bool> {
    let Some(branches) = any_val.as_array() else {
        return Ok(false);
    };
    if branches.len() != 2 {
        return Ok(false);
    }

    // 1. Arnyn, Deathbloom Botanist: `ANY(power <= P, toughness <= T)`
    if let Some(bound) = parse_power_or_toughness_any(&branches[0], &branches[1]) {
        if flags.saw_power_or_toughness {
            return Ok(false);
        }
        flags.saw_power_or_toughness = true;
        filter.power_or_toughness = Some(bound);
        return Ok(true);
    }

    // 2. Long Feng, Grand Secretariat:
    //    `ANY(types: ["land"], ALL(card != "$source.ref", types: ["creature"]))`
    if is_land_or_another_creature(&branches[0], &branches[1]) {
        if flags.saw_land_or_another_creature || flags.saw_self_or_matching {
            return Ok(false);
        }
        flags.saw_land_or_another_creature = true;
        filter.subject = ZoneSubjectFilter::LandOrAnotherCreature;
        return Ok(true);
    }

    // 3. SelfOrMatching: `ANY(self_atom, other_branch)`
    if flags.saw_self_or_matching || flags.saw_land_or_another_creature {
        return Ok(false);
    }

    let (match_self_by_logical_id, other_branch) =
        if let Some(by_logical_id) = is_self_atom(&branches[0]) {
            (by_logical_id, &branches[1])
        } else if let Some(by_logical_id) = is_self_atom(&branches[1]) {
            (by_logical_id, &branches[0])
        } else {
            return Ok(false);
        };

    // Preserve any outer `types_any` (e.g. Jackdaw Savior) before parsing the other branch.
    if flags.saw_types_any && !filter.types_any.is_empty() && flags.outer_types_any.is_empty() {
        flags.outer_types_any = std::mem::take(&mut filter.types_any);
        flags.saw_types_any = false;
    }

    let mut other_clauses = Vec::new();
    if !flatten_all(other_branch, MAX_AST_DEPTH, &mut other_clauses) || other_clauses.is_empty() {
        return Ok(false);
    }

    let mut other_requires_card_ne = false;
    for clause in other_clauses {
        let Some((field, op, value)) = as_atom(clause) else {
            return Ok(false);
        };
        if field == "card" && op == "ne" {
            if other_requires_card_ne || value.as_str() != Some("$source.ref") {
                return Ok(false);
            }
            other_requires_card_ne = true;
            continue;
        }
        if !apply_zone_atom(field, op, value, filter, flags, true)? {
            return Ok(false);
        }
    }

    let other_requires_types_any = !filter.types_any.is_empty() || !filter.types_all.is_empty();
    flags.saw_self_or_matching = true;
    filter.subject = ZoneSubjectFilter::SelfOrMatching {
        match_self_by_logical_id,
        other_requires_card_ne,
        other_requires_types_any,
    };
    Ok(true)
}

fn parse_power_or_toughness_any(a: &Value, b: &Value) -> Option<PowerOrToughnessBound> {
    let (fa, oa, va) = as_atom(a)?;
    let (fb, ob, vb) = as_atom(b)?;
    match ((fa, oa), (fb, ob)) {
        (
            ("power", op_p @ ("gte" | "gt" | "lte" | "lt")),
            ("toughness", op_t @ ("gte" | "gt" | "lte" | "lt")),
        ) => Some(PowerOrToughnessBound {
            power: parse_int_bound(op_p, va)?,
            toughness: parse_int_bound(op_t, vb)?,
        }),
        (
            ("toughness", op_t @ ("gte" | "gt" | "lte" | "lt")),
            ("power", op_p @ ("gte" | "gt" | "lte" | "lt")),
        ) => Some(PowerOrToughnessBound {
            power: parse_int_bound(op_p, vb)?,
            toughness: parse_int_bound(op_t, va)?,
        }),
        _ => None,
    }
}

fn is_land_or_another_creature(a: &Value, b: &Value) -> bool {
    (is_types_single(a, "land") && is_another_creature_all(b))
        || (is_types_single(b, "land") && is_another_creature_all(a))
}

fn is_types_single(node: &Value, expected: &str) -> bool {
    matches!(as_atom(node), Some(("types", "contains_any", value)) if is_single_string_array(value, expected))
}

fn is_another_creature_all(node: &Value) -> bool {
    let mut clauses = Vec::new();
    if !flatten_all(node, MAX_AST_DEPTH, &mut clauses) || clauses.len() != 2 {
        return false;
    }
    let mut saw_creature = false;
    let mut saw_ne_self = false;
    for clause in clauses {
        match as_atom(clause) {
            Some(("types", "contains_any", v)) if is_single_string_array(v, "creature") => {
                saw_creature = true;
            }
            Some(("card", "ne", Value::String(s))) if s == "$source.ref" => {
                saw_ne_self = true;
            }
            _ => return false,
        }
    }
    saw_creature && saw_ne_self
}

/// Returns `Some(false)` for `card == "$source.ref"`, `Some(true)` for
/// `card_object_identity == "$source.logical_object_id"`.
fn is_self_atom(node: &Value) -> Option<bool> {
    match as_atom(node)? {
        ("card", "eq", Value::String(s)) if s == "$source.ref" => Some(false),
        ("card_object_identity", "eq", Value::String(s)) if s == "$source.logical_object_id" => {
            Some(true)
        }
        _ => None,
    }
}

struct SelfOrMatchingBranch {
    controller: DiesControllerRelation,
    non_token_only: bool,
    subtypes_any: Vec<String>,
    saw_creature_type: bool,
}

fn parse_legacy_self_or_matching_any(any_val: &Value) -> Option<SelfOrMatchingBranch> {
    let branches = any_val.as_array()?;
    if branches.len() != 2 {
        return None;
    }

    let other_branch = if is_card_eq_self(&branches[0]) {
        &branches[1]
    } else if is_card_eq_self(&branches[1]) {
        &branches[0]
    } else {
        return None;
    };

    let mut other_clauses = Vec::new();
    if !flatten_all(other_branch, MAX_AST_DEPTH, &mut other_clauses) || other_clauses.is_empty() {
        return None;
    }

    let mut saw_card_ne_self = false;
    let mut saw_controller = false;
    let mut saw_non_token = false;
    let mut saw_subtypes = false;
    let mut saw_creature_type = false;

    let mut controller = DiesControllerRelation::Any;
    let mut non_token_only = false;
    let mut subtypes_any = Vec::new();

    for clause in other_clauses {
        let (field, op, value) = as_atom(clause)?;
        match (field, op) {
            ("card", "ne") => {
                if saw_card_ne_self || value.as_str() != Some("$source.ref") {
                    return None;
                }
                saw_card_ne_self = true;
            }
            ("controller", "eq") => {
                if saw_controller || value.as_str() != Some("$source.controller") {
                    return None;
                }
                saw_controller = true;
                controller = DiesControllerRelation::SourceController;
            }
            ("controller", "ne") => {
                if saw_controller || value.as_str() != Some("$source.controller") {
                    return None;
                }
                saw_controller = true;
                controller = DiesControllerRelation::NotSourceController;
            }
            ("types", "contains_any") => {
                if saw_creature_type || !is_single_string_array(value, "creature") {
                    return None;
                }
                saw_creature_type = true;
            }
            ("subtypes", "contains_any") => {
                if saw_subtypes {
                    return None;
                }
                subtypes_any = parse_nonempty_string_list(value)?;
                saw_subtypes = true;
            }
            ("token", "eq") => {
                if saw_non_token || value.as_bool() != Some(false) {
                    return None;
                }
                saw_non_token = true;
                non_token_only = true;
            }
            _ => return None,
        }
    }

    if !saw_card_ne_self {
        return None;
    }

    Some(SelfOrMatchingBranch {
        controller,
        non_token_only,
        subtypes_any,
        saw_creature_type,
    })
}

fn merge_legacy_self_or_matching(
    filter: &mut DiesObserverFilter,
    branch: SelfOrMatchingBranch,
    saw_controller: &mut bool,
    saw_non_token: &mut bool,
    saw_subtypes: &mut bool,
    saw_creature_type: &mut bool,
) -> bool {
    if branch.controller != DiesControllerRelation::Any {
        if *saw_controller {
            return false;
        }
        *saw_controller = true;
        filter.controller = branch.controller;
    }
    if branch.non_token_only {
        if *saw_non_token {
            return false;
        }
        *saw_non_token = true;
        filter.non_token_only = true;
    }
    if !branch.subtypes_any.is_empty() {
        if *saw_subtypes {
            return false;
        }
        *saw_subtypes = true;
        filter.subtypes_any = branch.subtypes_any;
    }
    if branch.saw_creature_type {
        *saw_creature_type = true;
    }
    true
}

fn non_null_opt(value: &Option<Value>) -> Option<&Value> {
    value.as_ref().filter(|v| !v.is_null())
}

fn as_atom(node: &Value) -> Option<(&str, &str, &Value)> {
    let map = node.as_object()?;
    if !has_exact_keys(map, &["field", "op", "value"]) {
        return None;
    }
    let field = map.get("field")?.as_str()?;
    let op = map.get("op")?.as_str()?;
    let value = map.get("value")?;
    Some((field, op, value))
}

fn is_card_eq_self(node: &Value) -> bool {
    matches!(as_atom(node), Some(("card", "eq", Value::String(s))) if s == "$source.ref")
}

fn flatten_all<'a>(node: &'a Value, depth: u8, out: &mut Vec<&'a Value>) -> bool {
    let Some(map) = node.as_object() else {
        return false;
    };
    if map.len() == 1 {
        if let Some(all_val) = map.get("all") {
            if depth == 0 {
                return false;
            }
            let Some(children) = all_val.as_array() else {
                return false;
            };
            if children.is_empty() {
                return false;
            }
            for child in children {
                if !flatten_all(child, depth - 1, out) {
                    return false;
                }
            }
            return true;
        }
    }
    out.push(node);
    true
}

fn is_single_string_array(value: &Value, expected: &str) -> bool {
    let Some(items) = value.as_array() else {
        return false;
    };
    items.len() == 1 && items[0].as_str() == Some(expected)
}

fn parse_nonempty_string_list(value: &Value) -> Option<Vec<String>> {
    let items = value.as_array()?;
    if items.is_empty() {
        return None;
    }
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        let s = item.as_str()?;
        let trimmed = s.trim();
        if trimmed.is_empty() || trimmed != s {
            return None;
        }
        out.push(trimmed.to_ascii_lowercase());
    }
    Some(out)
}

fn parse_card_types(value: &Value) -> Option<Vec<CardType>> {
    let items = value.as_array()?;
    if items.is_empty() {
        return None;
    }
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        let ty = match item.as_str()? {
            "land" => CardType::Land,
            "creature" => CardType::Creature,
            "artifact" => CardType::Artifact,
            "enchantment" => CardType::Enchantment,
            "instant" => CardType::Instant,
            "sorcery" => CardType::Sorcery,
            "planeswalker" => CardType::Planeswalker,
            "battle" => CardType::Battle,
            "kindred" => CardType::Kindred,
            _ => return None,
        };
        out.push(ty);
    }
    Some(out)
}

fn parse_int_bound(op: &str, value: &Value) -> Option<IntBound> {
    let raw = value.as_i64()?;
    let n = i32::try_from(raw).ok()?;
    match op {
        "gte" => Some(IntBound::AtLeast(n)),
        "gt" => Some(IntBound::AtLeast(n.checked_add(1)?)),
        "lte" => Some(IntBound::AtMost(n)),
        "lt" => Some(IntBound::AtMost(n.checked_sub(1)?)),
        _ => None,
    }
}

fn parse_toughness_bound(op: &str, value: &Value) -> Option<ToughnessBound> {
    match parse_int_bound(op, value)? {
        IntBound::AtLeast(n) => Some(ToughnessBound::AtLeast(n)),
        IntBound::AtMost(n) => Some(ToughnessBound::AtMost(n)),
    }
}

fn parse_positive_u32(value: &Value) -> Option<u32> {
    let raw = value.as_u64()?;
    let n = u32::try_from(raw).ok()?;
    if n == 0 {
        return None;
    }
    Some(n)
}

fn parse_supported_counter(value: &Value) -> Option<CounterKind> {
    let items = value.as_array()?;
    if items.len() != 1 {
        return None;
    }
    match items[0].as_str()? {
        "+1/+1" => Some(CounterKind::PlusOnePlusOne),
        "-1/-1" => Some(CounterKind::MinusOneMinusOne),
        "bounty" => Some(CounterKind::Bounty),
        "slime" => Some(CounterKind::Slime),
        _ => None,
    }
}

// ---------------------------------------------------------------------------
// Unit tests (fixtures copied verbatim from Wave 6 corpus_enriched_jsonl)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn event_ability(event: &str, active_zone: &str, condition: Value) -> AbilityIR {
        AbilityIR {
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            effects: vec![json!({"op": "draw", "amount": 1})],
            event_condition: Some(condition),
            ..AbilityIR::default()
        }
    }

    fn dies_ability(active_zone: &str, condition: Value) -> AbilityIR {
        event_ability("creature.dies", active_zone, condition)
    }

    fn perm_gy_ability(active_zone: &str, condition: Value) -> AbilityIR {
        event_ability("permanent.graveyard", active_zone, condition)
    }

    #[test]
    fn k1a_demonic_vigor_attached_creature_dies() {
        let ability = dies_ability(
            "battlefield",
            json!({
                "field": "attachments",
                "op": "contains_any",
                "value": ["$source.ref"]
            }),
        );
        let lowered = lower_dies_observer(&ability)
            .expect("should not error")
            .expect("should lower K1a");
        assert_eq!(lowered.source, SourceRoster::Battlefield);
        assert_eq!(
            lowered.filter,
            DiesObserverFilter {
                subject: DiesSubjectFilter::AttachedToSource,
                ..DiesObserverFilter::default()
            }
        );
        assert_eq!(
            lower_zone_graveyard_observer(&ability)
                .unwrap()
                .unwrap()
                .to_dies_observer(),
            Some(lowered)
        );
    }

    #[test]
    fn k1b_slayers_plate_attached_subtype_dies() {
        let ability = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "attachments", "op": "contains_any", "value": ["$source.ref"]},
                    {"field": "subtypes", "op": "contains_any", "value": ["human"]}
                ]
            }),
        );
        let lowered = lower_dies_observer(&ability)
            .expect("should not error")
            .expect("should lower K1b");
        assert_eq!(
            lowered.filter,
            DiesObserverFilter {
                subject: DiesSubjectFilter::AttachedToSource,
                subtypes_any: vec!["human".to_string()],
                ..DiesObserverFilter::default()
            }
        );
    }

    #[test]
    fn k3a_midnight_entourage_vengeful_dead_and_nested_scion() {
        let midnight = dies_ability(
            "battlefield",
            json!({
                "any": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"all": [
                        {"field": "subtypes", "op": "contains_any", "value": ["aetherborn"]},
                        {"field": "controller", "op": "eq", "value": "$source.controller"},
                        {"field": "card", "op": "ne", "value": "$source.ref"}
                    ]}
                ]
            }),
        );
        let lowered = lower_dies_observer(&midnight).unwrap().unwrap();
        assert_eq!(
            lowered.filter,
            DiesObserverFilter {
                subject: DiesSubjectFilter::SelfOrMatching,
                controller: DiesControllerRelation::SourceController,
                subtypes_any: vec!["aetherborn".to_string()],
                ..DiesObserverFilter::default()
            }
        );

        let vengeful = dies_ability(
            "battlefield",
            json!({
                "any": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"all": [
                        {"field": "subtypes", "op": "contains_any", "value": ["zombie"]},
                        {"field": "card", "op": "ne", "value": "$source.ref"}
                    ]}
                ]
            }),
        );
        let lowered = lower_dies_observer(&vengeful).unwrap().unwrap();
        assert_eq!(
            lowered.filter,
            DiesObserverFilter {
                subject: DiesSubjectFilter::SelfOrMatching,
                controller: DiesControllerRelation::Any,
                subtypes_any: vec!["zombie".to_string()],
                ..DiesObserverFilter::default()
            }
        );

        let scion = dies_ability(
            "battlefield",
            json!({
                "any": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"all": [
                        {"all": [
                            {"field": "subtypes", "op": "contains_any", "value": ["vampire"]},
                            {"field": "controller", "op": "eq", "value": "$source.controller"},
                            {"field": "card", "op": "ne", "value": "$source.ref"}
                        ]},
                        {"field": "token", "op": "eq", "value": false}
                    ]}
                ]
            }),
        );
        let lowered = lower_dies_observer(&scion).unwrap().unwrap();
        assert_eq!(
            lowered.filter,
            DiesObserverFilter {
                subject: DiesSubjectFilter::SelfOrMatching,
                controller: DiesControllerRelation::SourceController,
                non_token_only: true,
                subtypes_any: vec!["vampire".to_string()],
                ..DiesObserverFilter::default()
            }
        );
    }

    #[test]
    fn k3b_greenwarden_self_incarnation() {
        let ability = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"}
                ]
            }),
        );
        let lowered = lower_dies_observer(&ability).unwrap().unwrap();
        assert_eq!(
            lowered.filter,
            DiesObserverFilter {
                subject: DiesSubjectFilter::SelfIncarnation,
                ..DiesObserverFilter::default()
            }
        );
    }

    #[test]
    fn k4_skyclave_blowfly_rayblade_and_slurrk() {
        let skyclave = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "counter_names", "op": "contains_any", "value": ["+1/+1"]}
                ]
            }),
        );
        assert_eq!(
            lower_dies_observer(&skyclave).unwrap().unwrap().filter,
            DiesObserverFilter {
                controller: DiesControllerRelation::SourceController,
                required_counter: Some(CounterKind::PlusOnePlusOne),
                ..DiesObserverFilter::default()
            }
        );

        let blowfly = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "counter_names", "op": "contains_any", "value": ["-1/-1"]}
                ]
            }),
        );
        assert_eq!(
            lower_dies_observer(&blowfly).unwrap().unwrap().filter,
            DiesObserverFilter {
                required_counter: Some(CounterKind::MinusOneMinusOne),
                ..DiesObserverFilter::default()
            }
        );

        let rayblade = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"all": [
                        {"field": "types", "op": "contains_any", "value": ["creature"]},
                        {"field": "controller", "op": "eq", "value": "$source.controller"},
                        {"field": "counter_names", "op": "contains_any", "value": ["+1/+1"]}
                    ]},
                    {"field": "token", "op": "eq", "value": false}
                ]
            }),
        );
        assert_eq!(
            lower_dies_observer(&rayblade).unwrap().unwrap().filter,
            DiesObserverFilter {
                controller: DiesControllerRelation::SourceController,
                non_token_only: true,
                required_counter: Some(CounterKind::PlusOnePlusOne),
                ..DiesObserverFilter::default()
            }
        );

        let slurrk = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"any": [
                        {"field": "card", "op": "eq", "value": "$source.ref"},
                        {"all": [
                            {"field": "types", "op": "contains_any", "value": ["creature"]},
                            {"field": "controller", "op": "eq", "value": "$source.controller"},
                            {"field": "card", "op": "ne", "value": "$source.ref"}
                        ]}
                    ]},
                    {"field": "counter_names", "op": "contains_any", "value": ["+1/+1"]}
                ]
            }),
        );
        assert_eq!(
            lower_dies_observer(&slurrk).unwrap().unwrap().filter,
            DiesObserverFilter {
                subject: DiesSubjectFilter::SelfOrMatching,
                controller: DiesControllerRelation::SourceController,
                required_counter: Some(CounterKind::PlusOnePlusOne),
                ..DiesObserverFilter::default()
            }
        );
    }

    #[test]
    fn k5_owner_nontoken_and_toughness_bounds() {
        let grim_harvest = dies_ability(
            "graveyard",
            json!({"field": "owner", "op": "eq", "value": "$source.owner"}),
        );
        let lowered = lower_dies_observer(&grim_harvest).unwrap().unwrap();
        assert_eq!(lowered.source, SourceRoster::Graveyard);
        assert_eq!(
            lowered.filter,
            DiesObserverFilter {
                owner: DiesOwnerRelation::SourceOwner,
                ..DiesObserverFilter::default()
            }
        );

        let field_of_souls = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "owner", "op": "eq", "value": "$source.controller"},
                    {"field": "token", "op": "eq", "value": false}
                ]
            }),
        );
        assert_eq!(
            lower_dies_observer(&field_of_souls)
                .unwrap()
                .unwrap()
                .filter,
            DiesObserverFilter {
                owner: DiesOwnerRelation::SourceController,
                non_token_only: true,
                ..DiesObserverFilter::default()
            }
        );

        let kheru = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "toughness", "op": "gte", "value": 4}
                ]
            }),
        );
        assert_eq!(
            lower_dies_observer(&kheru).unwrap().unwrap().filter,
            DiesObserverFilter {
                controller: DiesControllerRelation::SourceController,
                toughness: Some(ToughnessBound::AtLeast(4)),
                ..DiesObserverFilter::default()
            }
        );

        let massacre_girl = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "controller", "op": "ne", "value": "$source.controller"},
                    {"field": "toughness", "op": "lt", "value": 1}
                ]
            }),
        );
        assert_eq!(
            lower_dies_observer(&massacre_girl).unwrap().unwrap().filter,
            DiesObserverFilter {
                controller: DiesControllerRelation::NotSourceController,
                toughness: Some(ToughnessBound::AtMost(0)),
                ..DiesObserverFilter::default()
            }
        );

        let grim_feast = dies_ability(
            "battlefield",
            json!({"field": "owner", "op": "ne", "value": "$source.controller"}),
        );
        assert_eq!(
            lower_dies_observer(&grim_feast).unwrap().unwrap().filter,
            DiesObserverFilter {
                owner: DiesOwnerRelation::NotSourceController,
                ..DiesObserverFilter::default()
            }
        );
    }

    #[test]
    fn wave6_permanent_graveyard_core_shapes() {
        // Vastwood Zendikon: attached land goes to graveyard
        let vastwood = perm_gy_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "attachments", "op": "contains_any", "value": ["$source.ref"]},
                    {"field": "types", "op": "contains_any", "value": ["land"]}
                ]
            }),
        );
        let lowered = lower_zone_graveyard_observer(&vastwood).unwrap().unwrap();
        assert_eq!(lowered.event, GraveyardTriggerEvent::PermanentToGraveyard);
        assert_eq!(lowered.source, SourceRoster::Battlefield);
        assert_eq!(
            lowered.filter,
            ZoneGraveyardObserverFilter {
                subject: ZoneSubjectFilter::AttachedToSource,
                types_any: vec![CardType::Land],
                ..ZoneGraveyardObserverFilter::default()
            }
        );
        assert_eq!(lowered.to_dies_observer(), None);

        // Vat of Rebirth: another artifact or creature you controlled
        let vat = perm_gy_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["creature", "artifact"]},
                    {"field": "card", "op": "ne", "value": "$source.ref"}
                ]
            }),
        );
        assert_eq!(
            lower_zone_graveyard_observer(&vat).unwrap().unwrap().filter,
            ZoneGraveyardObserverFilter {
                subject: ZoneSubjectFilter::Another,
                previous_controller: DiesControllerRelation::SourceController,
                types_any: vec![CardType::Creature, CardType::Artifact],
                ..ZoneGraveyardObserverFilter::default()
            }
        );

        // Starfield Mystic / Wicked Visitor: enchantment you controlled
        let starfield = perm_gy_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["enchantment"]},
                    {"field": "previous_controller", "op": "eq", "value": "$source.controller"}
                ]
            }),
        );
        assert_eq!(
            lower_zone_graveyard_observer(&starfield)
                .unwrap()
                .unwrap()
                .filter,
            ZoneGraveyardObserverFilter {
                previous_controller: DiesControllerRelation::SourceController,
                types_any: vec![CardType::Enchantment],
                ..ZoneGraveyardObserverFilter::default()
            }
        );

        // Prowess of the Fair: `token falsy true`
        let prowess = perm_gy_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                    {"field": "owner", "op": "eq", "value": "$source.controller"},
                    {"field": "subtypes", "op": "contains_any", "value": ["elf"]},
                    {"field": "token", "op": "falsy", "value": true}
                ]
            }),
        );
        assert_eq!(
            lower_zone_graveyard_observer(&prowess)
                .unwrap()
                .unwrap()
                .filter,
            ZoneGraveyardObserverFilter {
                subject: ZoneSubjectFilter::Another,
                owner: ZoneOwnerRelation::SourceController,
                subtypes_any: vec!["elf".to_string()],
                non_token_only: true,
                ..ZoneGraveyardObserverFilter::default()
            }
        );

        // Rundvelt Hordemaster: `ANY(card_object_identity == logical_id, ALL(...))`
        let rundvelt = perm_gy_ability(
            "battlefield",
            json!({
                "any": [
                    {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"},
                    {"all": [
                        {"field": "controller", "op": "eq", "value": "$source.controller"},
                        {"field": "subtypes", "op": "contains_any", "value": ["goblin"]}
                    ]}
                ]
            }),
        );
        assert_eq!(
            lower_zone_graveyard_observer(&rundvelt)
                .unwrap()
                .unwrap()
                .filter,
            ZoneGraveyardObserverFilter {
                subject: ZoneSubjectFilter::SelfOrMatching {
                    match_self_by_logical_id: true,
                    other_requires_card_ne: false,
                    other_requires_types_any: false,
                },
                controller: DiesControllerRelation::SourceController,
                subtypes_any: vec!["goblin".to_string()],
                ..ZoneGraveyardObserverFilter::default()
            }
        );

        // Long Feng, Grand Secretariat
        let long_feng = perm_gy_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                    {"any": [
                        {"all": [
                            {"field": "types", "op": "contains_any", "value": ["creature"]},
                            {"field": "card", "op": "ne", "value": "$source.ref"}
                        ]},
                        {"field": "types", "op": "contains_any", "value": ["land"]}
                    ]}
                ]
            }),
        );
        assert_eq!(
            lower_zone_graveyard_observer(&long_feng)
                .unwrap()
                .unwrap()
                .filter,
            ZoneGraveyardObserverFilter {
                subject: ZoneSubjectFilter::LandOrAnotherCreature,
                previous_controller: DiesControllerRelation::SourceController,
                ..ZoneGraveyardObserverFilter::default()
            }
        );
    }

    #[test]
    fn wave6_expanded_creature_dies_and_permanent_graveyard_predicates() {
        // Grakmaw, Skyclave Ravager
        let grakmaw = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                    {"field": "counter_names", "op": "contains_any", "value": ["+1/+1"]}
                ]
            }),
        );
        assert_eq!(lower_dies_observer(&grakmaw).unwrap(), None);
        assert_eq!(
            lower_zone_graveyard_observer(&grakmaw)
                .unwrap()
                .unwrap()
                .filter,
            ZoneGraveyardObserverFilter {
                subject: ZoneSubjectFilter::Another,
                controller: DiesControllerRelation::SourceController,
                counter: Some(DiesCounterFilter::HasKind(CounterKind::PlusOnePlusOne)),
                ..ZoneGraveyardObserverFilter::default()
            }
        );

        // Luminous Broodmoth (`not keywords`)
        let broodmoth = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"not": {"field": "keywords", "op": "contains_any", "value": ["flying"]}},
                    {"field": "controller", "op": "eq", "value": "$source.controller"}
                ]
            }),
        );
        assert_eq!(
            lower_zone_graveyard_observer(&broodmoth)
                .unwrap()
                .unwrap()
                .filter,
            ZoneGraveyardObserverFilter {
                types_any: vec![CardType::Creature],
                controller: DiesControllerRelation::SourceController,
                excluded_keywords_any: vec!["flying".to_string()],
                ..ZoneGraveyardObserverFilter::default()
            }
        );

        // Arnyn, Deathbloom Botanist (`any(power <= 1, toughness <= 1)`)
        let arnyn = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"any": [
                        {"field": "power", "op": "lte", "value": 1},
                        {"field": "toughness", "op": "lte", "value": 1}
                    ]}
                ]
            }),
        );
        assert_eq!(
            lower_zone_graveyard_observer(&arnyn)
                .unwrap()
                .unwrap()
                .filter,
            ZoneGraveyardObserverFilter {
                types_any: vec![CardType::Creature],
                controller: DiesControllerRelation::SourceController,
                power_or_toughness: Some(PowerOrToughnessBound {
                    power: IntBound::AtMost(1),
                    toughness: IntBound::AtMost(1),
                }),
                ..ZoneGraveyardObserverFilter::default()
            }
        );

        // Nick Valentine (`types_all: [artifact, creature]`)
        let nick = dies_ability(
            "battlefield",
            json!({
                "any": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"all": [
                        {"field": "types", "op": "contains_any", "value": ["artifact"]},
                        {"field": "types", "op": "contains_any", "value": ["creature"]},
                        {"field": "controller", "op": "eq", "value": "$source.controller"},
                        {"field": "card", "op": "ne", "value": "$source.ref"}
                    ]}
                ]
            }),
        );
        assert_eq!(
            lower_zone_graveyard_observer(&nick)
                .unwrap()
                .unwrap()
                .filter,
            ZoneGraveyardObserverFilter {
                subject: ZoneSubjectFilter::SelfOrMatching {
                    match_self_by_logical_id: false,
                    other_requires_card_ne: true,
                    other_requires_types_any: true,
                },
                types_all: vec![CardType::Artifact, CardType::Creature],
                controller: DiesControllerRelation::SourceController,
                ..ZoneGraveyardObserverFilter::default()
            }
        );

        // Azlask, the Swelling Scourge (`colors eq []`)
        let azlask = dies_ability(
            "battlefield",
            json!({
                "any": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"all": [
                        {"field": "types", "op": "contains_any", "value": ["creature"]},
                        {"field": "colors", "op": "eq", "value": []},
                        {"field": "controller", "op": "eq", "value": "$source.controller"},
                        {"field": "card", "op": "ne", "value": "$source.ref"}
                    ]}
                ]
            }),
        );
        assert_eq!(
            lower_zone_graveyard_observer(&azlask)
                .unwrap()
                .unwrap()
                .filter
                .color,
            Some(ColorFilter::Colorless)
        );

        // The Swarmlord (`counter_names count_gte 1`)
        let swarmlord = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"all": [
                        {"field": "types", "op": "contains_any", "value": ["creature"]},
                        {"field": "controller", "op": "eq", "value": "$source.controller"}
                    ]},
                    {"field": "counter_names", "op": "count_gte", "value": 1}
                ]
            }),
        );
        assert_eq!(
            lower_zone_graveyard_observer(&swarmlord)
                .unwrap()
                .unwrap()
                .filter
                .counter,
            Some(DiesCounterFilter::CountAtLeast(1))
        );

        // Brazen Cannonade (`permanent_state_version == 1 && permanent_state_attacking == true`)
        let brazen = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "permanent_state_version", "op": "eq", "value": 1},
                    {"field": "permanent_state_attacking", "op": "eq", "value": true}
                ]
            }),
        );
        let lowered = lower_zone_graveyard_observer(&brazen).unwrap().unwrap();
        assert_eq!(lowered.filter.permanent_state_version, Some(1));
        assert!(lowered.filter.permanent_state_attacking);

        // Jackdaw Savior (outer `types: ["creature"]` + inner `SelfOrMatching`)
        let jackdaw = perm_gy_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"any": [
                        {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"},
                        {"all": [
                            {"field": "controller", "op": "eq", "value": "$source.controller"},
                            {"field": "keywords", "op": "contains_any", "value": ["flying"]}
                        ]}
                    ]}
                ]
            }),
        );
        assert_eq!(
            lower_zone_graveyard_observer(&jackdaw)
                .unwrap()
                .unwrap()
                .filter,
            ZoneGraveyardObserverFilter {
                subject: ZoneSubjectFilter::SelfOrMatching {
                    match_self_by_logical_id: true,
                    other_requires_card_ne: false,
                    other_requires_types_any: false,
                },
                outer_types_any: vec![CardType::Creature],
                controller: DiesControllerRelation::SourceController,
                keywords_any: vec!["flying".to_string()],
                ..ZoneGraveyardObserverFilter::default()
            }
        );

        // Rienne, Angel of Rebirth (`card_object_identity != logical_id`, `colors count_gte 2`)
        let rienne = perm_gy_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "colors", "op": "count_gte", "value": 2},
                    {"field": "card_object_identity", "op": "ne", "value": "$source.logical_object_id"}
                ]
            }),
        );
        assert_eq!(
            lower_zone_graveyard_observer(&rienne)
                .unwrap()
                .unwrap()
                .filter,
            ZoneGraveyardObserverFilter {
                subject: ZoneSubjectFilter::AnotherIncarnation,
                types_any: vec![CardType::Creature],
                previous_controller: DiesControllerRelation::SourceController,
                color: Some(ColorFilter::AtLeastCount(2)),
                ..ZoneGraveyardObserverFilter::default()
            }
        );

        // Caldaia Guardian (`mana_value gte 4`)
        let caldaia = dies_ability(
            "battlefield",
            json!({
                "any": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"all": [
                        {"field": "types", "op": "contains_any", "value": ["creature"]},
                        {"field": "controller", "op": "eq", "value": "$source.controller"},
                        {"field": "card", "op": "ne", "value": "$source.ref"},
                        {"field": "mana_value", "op": "gte", "value": 4}
                    ]}
                ]
            }),
        );
        assert_eq!(
            lower_zone_graveyard_observer(&caldaia)
                .unwrap()
                .unwrap()
                .filter
                .mana_value,
            Some(IntBound::AtLeast(4))
        );
    }

    #[test]
    fn fail_closed_on_k2_unknown_counters_and_malformed_shapes() {
        let blood_cultist = dies_ability(
            "battlefield",
            json!({
                "field": "source_dealt_damage_to_dead_incarnation_this_turn",
                "op": "eq",
                "value": true
            }),
        );
        assert_eq!(
            lower_dies_observer(&blood_cultist).unwrap().unwrap().filter,
            DiesObserverFilter {
                source_dealt_damage_this_turn: true,
                ..DiesObserverFilter::default()
            }
        );
        assert_eq!(lower_zone_graveyard_observer(&blood_cultist).unwrap(), None);

        let haunted = perm_gy_ability(
            "exile",
            json!({"field": "haunted_permanent_departure", "op": "eq", "value": true}),
        );
        assert_eq!(lower_zone_graveyard_observer(&haunted).unwrap(), None);

        let bounty = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "counter_names", "op": "contains_any", "value": ["bounty"]}
                ]
            }),
        );
        assert_eq!(
            lower_dies_observer(&bounty).unwrap().unwrap().filter,
            DiesObserverFilter {
                required_counter: Some(CounterKind::Bounty),
                ..DiesObserverFilter::default()
            }
        );
        assert_eq!(
            lower_zone_graveyard_observer(&bounty)
                .unwrap()
                .unwrap()
                .filter,
            ZoneGraveyardObserverFilter {
                types_any: vec![CardType::Creature],
                counter: Some(DiesCounterFilter::HasKind(CounterKind::Bounty)),
                ..ZoneGraveyardObserverFilter::default()
            }
        );

        let slime = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "counter_names", "op": "contains_any", "value": ["slime"]}
                ]
            }),
        );
        assert_eq!(
            lower_dies_observer(&slime).unwrap().unwrap().filter,
            DiesObserverFilter {
                required_counter: Some(CounterKind::Slime),
                ..DiesObserverFilter::default()
            }
        );
        assert_eq!(
            lower_zone_graveyard_observer(&slime)
                .unwrap()
                .unwrap()
                .filter,
            ZoneGraveyardObserverFilter {
                types_any: vec![CardType::Creature],
                counter: Some(DiesCounterFilter::HasKind(CounterKind::Slime)),
                ..ZoneGraveyardObserverFilter::default()
            }
        );

        let unknown_counter = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "counter_names", "op": "contains_any", "value": ["page"]}
                ]
            }),
        );
        assert_eq!(lower_dies_observer(&unknown_counter).unwrap(), None);
        assert_eq!(
            lower_zone_graveyard_observer(&unknown_counter).unwrap(),
            None
        );

        let int_token = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "owner", "op": "eq", "value": "$source.controller"},
                    {"field": "token", "op": "eq", "value": 0}
                ]
            }),
        );
        assert_eq!(lower_dies_observer(&int_token).unwrap(), None);
        assert_eq!(lower_zone_graveyard_observer(&int_token).unwrap(), None);

        let orphan_id = dies_ability(
            "battlefield",
            json!({
                "field": "card_object_identity",
                "op": "eq",
                "value": "$source.logical_object_id"
            }),
        );
        assert_eq!(lower_dies_observer(&orphan_id).unwrap(), None);
        assert_eq!(lower_zone_graveyard_observer(&orphan_id).unwrap(), None);

        let mut wrong_event = dies_ability(
            "battlefield",
            json!({"field": "owner", "op": "eq", "value": "$source.owner"}),
        );
        wrong_event.event = "permanent.leave".to_string();
        assert_eq!(lower_dies_observer(&wrong_event).unwrap(), None);
        assert_eq!(lower_zone_graveyard_observer(&wrong_event).unwrap(), None);

        // `permanent_state_attacking` without `permanent_state_version` fails closed
        let unversioned_attack = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "permanent_state_attacking", "op": "eq", "value": true}
                ]
            }),
        );
        assert_eq!(
            lower_zone_graveyard_observer(&unversioned_attack).unwrap(),
            None
        );

        // 4-key `fixed_public_state_condition` (Bridge from Below, Mausoleum Harpy)
        // must fail closed with Err rather than silently returning Ok(None).
        let mausoleum = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"all": [
                        {"field": "controller", "op": "eq", "value": "$source.controller"},
                        {"field": "card", "op": "ne", "value": "$source.ref"}
                    ]},
                    {
                        "condition": {"amount": null, "counter_name": null, "kind": "controller_has_citys_blessing", "schema_version": 1},
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true
                    }
                ]
            }),
        );
        assert!(lower_dies_observer(&mausoleum).is_err());
        assert!(lower_zone_graveyard_observer(&mausoleum).is_err());

        // Nested `alone_combat_death_snapshot.*` (Thijarian Witness) preceded by `object_id`
        // must fail closed with Err rather than silently returning Ok(None).
        let thijarian = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "object_id", "op": "ne", "value": "$source.object_id"},
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"any": [
                        {"field": "alone_combat_death_snapshot.was_attacking_alone", "op": "eq", "value": true},
                        {"field": "alone_combat_death_snapshot.was_blocking_alone", "op": "eq", "value": true}
                    ]}
                ]
            }),
        );
        assert!(lower_dies_observer(&thijarian).is_err());
        assert!(lower_zone_graveyard_observer(&thijarian).is_err());

        // Hawkeye K2 preceded by `departing_creature_controller_is_source_opponent`
        // returns Ok(None) because the opponent predicate is not lowered here.
        let hawkeye = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "departing_creature_controller_is_source_opponent", "op": "eq", "value": true},
                    {"field": "source_dealt_damage_to_dead_incarnation_this_turn", "op": "eq", "value": true}
                ]
            }),
        );
        assert_eq!(lower_dies_observer(&hawkeye).unwrap(), None);
        assert_eq!(lower_zone_graveyard_observer(&hawkeye).unwrap(), None);
    }

    #[test]
    fn wilhelt_death_keyword_absence_accept_and_adjacent_reject() {
        let wilhelt = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"all": [
                        {"field": "subtypes", "op": "contains_any", "value": ["zombie"]},
                        {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                        {"field": "card", "op": "ne", "value": "$source.ref"}
                    ]},
                    {
                        "condition": {
                            "keyword": "decayed",
                            "kind": "death_keyword_absence",
                            "schema_version": 1,
                            "subtype": "zombie"
                        },
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true
                    }
                ]
            }),
        );
        let lowered = lower_zone_graveyard_observer(&wilhelt)
            .expect("should not error")
            .expect("should lower Wilhelt death_keyword_absence");
        assert_eq!(lowered.event, GraveyardTriggerEvent::CreatureDies);
        assert_eq!(lowered.source, SourceRoster::Battlefield);
        assert_eq!(
            lowered.filter,
            ZoneGraveyardObserverFilter {
                subject: ZoneSubjectFilter::Another,
                previous_controller: DiesControllerRelation::SourceController,
                subtypes_any: vec!["zombie".to_string()],
                excluded_keywords_any: vec!["decayed".to_string()],
                ..ZoneGraveyardObserverFilter::default()
            }
        );
        assert_eq!(lowered.to_dies_observer(), None);
        // Legacy DiesObserverFilter cannot express excluded keywords or previous_controller.
        assert!(lower_dies_observer(&wilhelt).is_err());

        // Adjacent reject: conflicting subtype in `death_keyword_absence` returns Ok(None).
        let mismatched_subtype = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "subtypes", "op": "contains_any", "value": ["zombie"]},
                    {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                    {
                        "condition": {
                            "keyword": "decayed",
                            "kind": "death_keyword_absence",
                            "schema_version": 1,
                            "subtype": "goblin"
                        },
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true
                    }
                ]
            }),
        );
        assert_eq!(
            lower_zone_graveyard_observer(&mismatched_subtype).unwrap(),
            None
        );

        // Adjacent reject: unsupported schema_version fails closed with Err.
        let wrong_version = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "subtypes", "op": "contains_any", "value": ["zombie"]},
                    {
                        "condition": {
                            "keyword": "decayed",
                            "kind": "death_keyword_absence",
                            "schema_version": 2,
                            "subtype": "zombie"
                        },
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true
                    }
                ]
            }),
        );
        assert!(lower_zone_graveyard_observer(&wrong_version).is_err());
    }

    #[test]
    fn to_dies_observer_defaults_source_dealt_damage_this_turn_false() {
        let ability = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "controller", "op": "ne", "value": "$source.controller"}
                ]
            }),
        );
        let zone = lower_zone_graveyard_observer(&ability)
            .expect("should not error")
            .expect("should lower zone observer");
        let dies = zone
            .to_dies_observer()
            .expect("should convert cleanly to DiesObserverFilter");
        assert!(!dies.filter.source_dealt_damage_this_turn);
    }

    #[test]
    fn trophy_hunter_keywords_and_not_source_owner_lower_to_dies_observer() {
        let trophy_hunter = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {
                        "field": "source_dealt_damage_to_dead_incarnation_this_turn",
                        "op": "eq",
                        "value": true
                    },
                    {
                        "field": "keywords",
                        "op": "contains_any",
                        "value": ["flying"]
                    }
                ]
            }),
        );
        let lowered = lower_dies_observer(&trophy_hunter)
            .expect("should not error")
            .expect("should lower Trophy Hunter");
        assert_eq!(lowered.source, SourceRoster::Battlefield);
        assert_eq!(
            lowered.filter,
            DiesObserverFilter {
                keywords_any: vec!["flying".to_string()],
                source_dealt_damage_this_turn: true,
                ..DiesObserverFilter::default()
            }
        );
        assert_eq!(lowered.filter.validate(), Ok(()));

        // owner != $source.owner lowers cleanly into DiesOwnerRelation::NotSourceOwner.
        let not_owner = dies_ability(
            "graveyard",
            json!({"field": "owner", "op": "ne", "value": "$source.owner"}),
        );
        let lowered_owner = lower_dies_observer(&not_owner)
            .expect("should not error")
            .expect("should lower owner != $source.owner");
        assert_eq!(lowered_owner.source, SourceRoster::Graveyard);
        assert_eq!(
            lowered_owner.filter,
            DiesObserverFilter {
                owner: DiesOwnerRelation::NotSourceOwner,
                ..DiesObserverFilter::default()
            }
        );
        assert_eq!(lowered_owner.filter.validate(), Ok(()));

        // Adjacent fail-closed rejects: duplicate keywords, empty keywords, wrong op.
        let dup_keywords = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "keywords", "op": "contains_any", "value": ["flying"]},
                    {"field": "keywords", "op": "contains_any", "value": ["reach"]}
                ]
            }),
        );
        assert_eq!(lower_dies_observer(&dup_keywords).unwrap(), None);

        let empty_keywords = dies_ability(
            "battlefield",
            json!({"field": "keywords", "op": "contains_any", "value": []}),
        );
        assert_eq!(lower_dies_observer(&empty_keywords).unwrap(), None);

        let wrong_op = dies_ability(
            "battlefield",
            json!({"field": "keywords", "op": "eq", "value": ["flying"]}),
        );
        assert_eq!(lower_dies_observer(&wrong_op).unwrap(), None);
    }

    #[test]
    fn wave7_lower_dies_observer_extended_covers_five_shapes() {
        // 1. Arnyn, Deathbloom Botanist
        let arnyn = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"any": [
                        {"field": "power", "op": "lte", "value": 1},
                        {"field": "toughness", "op": "lte", "value": 1}
                    ]}
                ]
            }),
        );
        assert_eq!(
            lower_dies_observer_extended(&arnyn).unwrap().unwrap().filter,
            DiesObserverFilter {
                controller: DiesControllerRelation::SourceController,
                power_or_toughness_at_most: Some((1, 1)),
                ..DiesObserverFilter::default()
            }
        );

        // 2. Village Pillagers
        let pillagers = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"all": [
                        {"field": "types", "op": "contains_any", "value": ["creature"]},
                        {"field": "controller", "op": "ne", "value": "$source.controller"}
                    ]},
                    {"field": "counter_names", "op": "count_gte", "value": 1}
                ]
            }),
        );
        assert_eq!(
            lower_dies_observer_extended(&pillagers).unwrap().unwrap().filter,
            DiesObserverFilter {
                controller: DiesControllerRelation::NotSourceController,
                min_counter_kinds: Some(1),
                ..DiesObserverFilter::default()
            }
        );

        // 3. Caldaia Guardian
        let caldaia = dies_ability(
            "battlefield",
            json!({
                "any": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"all": [
                        {"field": "types", "op": "contains_any", "value": ["creature"]},
                        {"field": "controller", "op": "eq", "value": "$source.controller"},
                        {"field": "card", "op": "ne", "value": "$source.ref"},
                        {"field": "mana_value", "op": "gte", "value": 4}
                    ]}
                ]
            }),
        );
        assert_eq!(
            lower_dies_observer_extended(&caldaia).unwrap().unwrap().filter,
            DiesObserverFilter {
                subject: DiesSubjectFilter::SelfOrMatching,
                controller: DiesControllerRelation::SourceController,
                mana_value_min: Some(4),
                ..DiesObserverFilter::default()
            }
        );

        // 4. Wilhelt, the Rotcleaver
        let wilhelt = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"all": [
                        {"field": "subtypes", "op": "contains_any", "value": ["zombie"]},
                        {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                        {"field": "card", "op": "ne", "value": "$source.ref"}
                    ]},
                    {
                        "condition": {
                            "keyword": "decayed",
                            "kind": "death_keyword_absence",
                            "schema_version": 1,
                            "subtype": "zombie"
                        },
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true
                    }
                ]
            }),
        );
        assert_eq!(
            lower_dies_observer_extended(&wilhelt).unwrap().unwrap().filter,
            DiesObserverFilter {
                exclude_self: true,
                controller: DiesControllerRelation::SourceController,
                subtypes_any: vec!["zombie".to_string()],
                excluded_keywords_any: vec!["decayed".to_string()],
                ..DiesObserverFilter::default()
            }
        );

        // 5. Hawkeye, Avenging Archer
        let hawkeye = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "departing_creature_controller_is_source_opponent", "op": "eq", "value": true},
                    {"field": "source_dealt_damage_to_dead_incarnation_this_turn", "op": "eq", "value": true}
                ]
            }),
        );
        assert_eq!(
            lower_dies_observer_extended(&hawkeye).unwrap().unwrap().filter,
            DiesObserverFilter {
                controller: DiesControllerRelation::NotSourceController,
                source_dealt_damage_this_turn: true,
                ..DiesObserverFilter::default()
            }
        );

        // The production IR tags both historical guards as intervening. The
        // guard must remain on the sealed departure, even after re-entry.
        for (mut ability, witness, wrong_witness) in [
            (wilhelt.clone(), "controlled_creature_death_keyword_absence_v1",
                "intervening_damage_to_departing_creature"),
            (hawkeye.clone(), "intervening_damage_to_departing_creature",
                "controlled_creature_death_keyword_absence_v1"),
        ] {
            let baseline = lower_dies_observer_extended(&ability).unwrap().unwrap();
            ability.coverage.push("intervening_condition".into());
            assert_eq!(lower_dies_observer_extended(&ability).unwrap(), None);
            ability.coverage.push(wrong_witness.into());
            assert_eq!(lower_dies_observer_extended(&ability).unwrap(), None);
            ability.coverage.pop();
            ability.coverage.push(witness.into());
            let captured = lower_dies_observer_extended(&ability).unwrap().unwrap();
            assert_eq!(captured.filter, baseline.filter);
            assert!(captured.intervening.is_none());
        }

        // Adjacent fail-closed reject: conflicting Wilhelt subtype
        let bad_wilhelt = dies_ability(
            "battlefield",
            json!({
                "all": [
                    {"field": "subtypes", "op": "contains_any", "value": ["human"]},
                    {
                        "condition": {
                            "keyword": "decayed",
                            "kind": "death_keyword_absence",
                            "schema_version": 1,
                            "subtype": "zombie"
                        },
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true
                    }
                ]
            }),
        );
        assert_eq!(lower_dies_observer_extended(&bad_wilhelt).unwrap(), None);

        // Adjacent fail-closed reject: count_gte 0
        let zero_counters = dies_ability(
            "battlefield",
            json!({"field": "counter_names", "op": "count_gte", "value": 0}),
        );
        assert_eq!(lower_dies_observer_extended(&zero_counters).unwrap(), None);
    }

    #[test]
    fn wave9_lower_dies_observer_extended_covers_eight_cards() {
        // Grakmaw, Skyclave Ravager
        let grakmaw = dies_ability(
            "battlefield",
            json!({"all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "card", "op": "ne", "value": "$source.ref"},
                {"field": "counter_names", "op": "contains_any", "value": ["+1/+1"]}
            ]}),
        );
        let g = lower_dies_observer_extended(&grakmaw).unwrap().unwrap();
        assert_eq!(g.source, SourceRoster::Battlefield);
        assert_eq!(g.filter.controller, DiesControllerRelation::SourceController);
        assert!(g.filter.exclude_self);
        assert_eq!(g.filter.required_counter, Some(CounterKind::PlusOnePlusOne));
        assert_eq!(g.intervening, None);

        // Garna, Bloodfist of Keld
        let garna = dies_ability(
            "battlefield",
            json!({"all": [
                {"field": "types", "op": "contains_any", "value": ["creature"]},
                {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                {"field": "card", "op": "ne", "value": "$source.ref"},
                {"field": "permanent_state_version", "op": "eq", "value": 1}
            ]}),
        );
        let ga = lower_dies_observer_extended(&garna).unwrap().unwrap();
        assert_eq!(ga.filter.controller, DiesControllerRelation::SourceController);
        assert!(ga.filter.exclude_self);

        // Buzzard-Wasp Colony
        let buzzard = dies_ability(
            "battlefield",
            json!({"all": [
                {"field": "card", "op": "ne", "value": "$source.ref"},
                {"field": "types", "op": "contains_any", "value": ["creature"]},
                {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                {"field": "departure_counter_copy_has_counters", "op": "eq", "value": true}
            ]}),
        );
        let bw = lower_dies_observer_extended(&buzzard).unwrap().unwrap();
        assert_eq!(bw.filter.min_counter_kinds, Some(1));

        // Guardian of the Forgotten + Ondu Knotmaster
        let guardian = dies_ability(
            "battlefield",
            json!({"all": [
                {"field": "types", "op": "contains_any", "value": ["creature"]},
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "permanent_state_version", "op": "eq", "value": 1},
                {"field": "permanent_state_modified", "op": "eq", "value": true}
            ]}),
        );
        let gf = lower_dies_observer_extended(&guardian).unwrap().unwrap();
        assert!(gf.filter.require_modified);
        assert!(!gf.filter.exclude_self);

        let ondu = dies_ability(
            "battlefield",
            json!({"all": [
                {"field": "types", "op": "contains_any", "value": ["creature"]},
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "card", "op": "ne", "value": "$source.ref"},
                {"field": "permanent_state_version", "op": "eq", "value": 1},
                {"field": "permanent_state_modified", "op": "eq", "value": true}
            ]}),
        );
        let ok = lower_dies_observer_extended(&ondu).unwrap().unwrap();
        assert!(ok.filter.require_modified);
        assert!(ok.filter.exclude_self);

        // Species Specialist
        let species = dies_ability(
            "battlefield",
            json!({"all": [
                {"field": "source_annotation.chosen_creature_type", "op": "in", "value": "$context.subtypes"},
                {"field": "types", "op": "contains_any", "value": ["creature"]}
            ]}),
        );
        let sp = lower_dies_observer_extended(&species).unwrap().unwrap();
        assert!(sp.filter.matches_source_chosen_creature_type);

        // Bridge from Below (graveyard, intervening SourceInZone)
        let mut bridge0 = dies_ability(
            "graveyard",
            json!({"all": [
                {"all": [
                    {"field": "owner", "op": "eq", "value": "$source.owner"},
                    {"field": "token", "op": "eq", "value": false}
                ]},
                {"condition": {
                    "amount": null, "counter_name": null, "kind": "source_matches_query",
                    "predicate": {
                        "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                        "excluded_types": [], "include_phased_out": false, "keywords_all": [],
                        "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [],
                        "tapped": null, "token": null, "types_all": [], "types_any": [],
                        "zones": ["graveyard"]
                    },
                    "quantity": null, "schema_version": 2
                }, "field": "fixed_public_state_condition", "op": "truthy", "value": true}
            ]}),
        );
        bridge0.coverage.push("intervening_condition".to_string());
        let b0 = lower_dies_observer_extended(&bridge0).unwrap().unwrap();
        assert_eq!(b0.source, SourceRoster::Graveyard);
        assert_eq!(b0.filter.owner, DiesOwnerRelation::SourceOwner);
        assert!(b0.filter.non_token_only);
        assert_eq!(b0.intervening, Some(InterveningCondition::SourceInZone { zone: Zone::Graveyard }));

        // Lurking Skirge (battlefield, intervening SourceHasTypes)
        let mut skirge = dies_ability(
            "battlefield",
            json!({"all": [
                {"field": "owner", "op": "ne", "value": "$source.controller"},
                {"condition": {
                    "amount": null, "counter_name": null, "kind": "source_matches_query",
                    "predicate": {
                        "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                        "excluded_types": [], "include_phased_out": false, "keywords_all": [],
                        "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [],
                        "tapped": null, "token": null, "types_all": ["enchantment"], "types_any": [],
                        "zones": ["battlefield"]
                    },
                    "quantity": null, "schema_version": 2
                }, "field": "fixed_public_state_condition", "op": "truthy", "value": true}
            ]}),
        );
        skirge.coverage.push("intervening_condition".to_string());
        let ls = lower_dies_observer_extended(&skirge).unwrap().unwrap();
        assert_eq!(ls.source, SourceRoster::Battlefield);
        assert_eq!(ls.filter.owner, DiesOwnerRelation::NotSourceController);
        assert_eq!(
            ls.intervening,
            Some(InterveningCondition::SourceHasTypes {
                zone: Zone::Battlefield,
                types_all: vec![CardType::Enchantment],
            })
        );

        // Fail closed: permanent_state_modified without permanent_state_version == 1
        let bad_mod = dies_ability(
            "battlefield",
            json!({"field": "permanent_state_modified", "op": "eq", "value": true}),
        );
        assert_eq!(lower_dies_observer_extended(&bad_mod).unwrap(), None);
    }
}
