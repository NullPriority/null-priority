//! W8_HOOKLIST:
//! Additive Wave 8T zero-compile runtime implementation module (`w8_rt_impl_02`)
//! providing concrete, self-contained, strictly-validated state machines, reversible
//! transition receipts, snapshot serde round-trips, and 10 focused unit tests for:
//!   1. CR 721 Station / Spacecraft / Planet
//!      - Sorcery-only activation tapping another untapped creature you control
//!      - Power clamping (`power <= 0` adds `0` charge counters, saturating add)
//!      - Multi-tier threshold unlocking & counter-loss de-activation
//!      - Non-creature Spacecraft invariant & Planet non-creature invariant
//!      - Optional printed P/T consistency validation
//!   2. CR 711 Leveler
//!      - Base band + contiguous, non-overlapping level bands (`N..=M`, final `N+`)
//!      - Sorcery-only level-up activation (+1 level counter) & arbitrary counter adjust
//!      - Non-cumulative (band-replacement) P/T, keywords, and ability unlocking
//!   3. CR 716 Class
//!      - Enters at level 1; strict sequential level 1 -> 2 -> 3 transitions (no skip)
//!      - Sorcery-only activation; cumulative unlocks across levels `1..=current_level`
//!      - "When this Class becomes level N" transition trigger emission
//!   4. CR 719 Case
//!      - Enters unsolved; intervening-if end-step solve check (CR 603.4)
//!      - Trigger check AND resolution re-check (explicit fizzle on condition loss)
//!      - Stays solved until zone departure; unlocks `Solved —` keywords/abilities
//!
//! Hook list for Wave 9 wiring (zero existing files modified in Wave 8T):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    - Register `pub mod w8_rt_impl_02;`
//! 2. `rust/rules-runtime/src/game/layers/facts.rs`:
//!    - Fold `EvaluatedCharacteristics` from `StationState::evaluate`,
//!      `LevelerState::evaluate`, `ClassState::evaluate`, and `CaseState::evaluate`
//!      into Layer 4 (types), Layer 6 (keywords/abilities), and Layer 7b (base P/T).
//! 3. `rust/rules-runtime/src/game/actions/activate.rs`:
//!    - Gate Station (`StationState::activate`), Level Up (`LevelerState::activate_level_up`),
//!      and Class level gain (`ClassState::advance_to_level`) on sorcery-speed timing
//!      and battlefield residency; store returned receipts for rollback/undo.
//! 4. `rust/rules-runtime/src/game/scheduler/` & `events/`:
//!    - Invoke `CaseState::check_end_step_trigger` when the controller's end step begins
//!      and `CaseState::resolve_end_step_solve` when the trigger resolves.
//!    - Invoke `reset_for_zone_change` on every zone departure so designations and
//!      battlefield-scoped counters clear cleanly.
//! 5. `rust/rules-runtime/src/game/state.rs`:
//!    - Persist `SpecialPermanentSnapshot` inside match snapshots and verify via
//!      `validate_against_spec` / `from_snapshot`.
//!
//! Zero card-name dispatch, zero silent fallbacks, zero placeholder macros,
//! zero modifications to existing files.

use std::collections::BTreeSet;
use std::fmt;

use serde::{Deserialize, Serialize};

use crate::game::artifacts::{CardType, Keyword};
use crate::game::state::{ObjectRef, SeatId, Zone};

/// Snapshot schema version emitted and accepted by this module.
pub const W8_RT_IMPL_02_SNAPSHOT_VERSION: u32 = 1;

/// Maximum nesting depth permitted for `CaseSolveCondition` combinators (`All` / `Any`).
pub const MAX_CASE_CONDITION_DEPTH: usize = 4;

/// Maximum Class level modeled by this module (CR 716 standard 1..=3 progression).
pub const MAX_CLASS_LEVEL: u8 = 3;

/// Result alias for `w8_rt_impl_02` validation, transition, and snapshot operations.
pub type W8RtResult<T> = Result<T, W8RtImpl02Error>;

/// Structured error type covering validation, legality, rollback, and snapshot checks.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum W8RtImpl02Error {
    // Common / snapshot
    UnsupportedSnapshotVersion {
        expected: u32,
        found: u32,
    },
    SpecIdMismatch {
        family: &'static str,
        expected: String,
        found: String,
    },
    ObjectMismatch {
        family: &'static str,
        expected: ObjectRef,
        found: ObjectRef,
    },
    EmptyIdentifier {
        family: &'static str,
        field: &'static str,
    },
    NotOnBattlefield {
        family: &'static str,
        zone: Zone,
    },
    OffBattlefieldStateNotReset {
        family: &'static str,
        zone: Zone,
        detail: String,
    },
    SorceryTimingRequired {
        family: &'static str,
        reason: &'static str,
    },
    DuplicateKey {
        family: &'static str,
        scope: String,
        key: String,
    },
    DuplicateKeyword {
        family: &'static str,
        scope: String,
        keyword: Keyword,
    },
    InvalidSnapshotJson(String),
    RollbackStateMismatch {
        family: &'static str,
        detail: String,
    },

    // CR 721 Station
    StationNoTiers,
    StationThresholdNotIncreasing {
        previous: u32,
        current: u32,
    },
    StationIncompletePtPair {
        minimum: u32,
    },
    StationPlanetCannotHavePt {
        minimum: u32,
    },
    StationNonCreatureSpacecraftCannotHavePt {
        minimum: u32,
    },
    StationCreatureSpacecraftMissingPtTier,
    StationPrintedPtMismatch {
        minimum: u32,
        expected: (i32, i32),
        found: (i32, i32),
    },
    StationInvalidTapCandidate {
        reason: &'static str,
    },

    // CR 711 Leveler
    LevelerNoBands,
    LevelerNegativeStat {
        scope: String,
        power: i32,
        toughness: i32,
    },
    LevelerBandRangeInvalid {
        band_index: usize,
        min_level: u32,
        max_level: Option<u32>,
    },
    LevelerBandGapOrOverlap {
        band_index: usize,
        expected_min: u32,
        found_min: u32,
    },
    LevelerFinalBandMustBeUnbounded {
        band_index: usize,
        found_max: u32,
    },
    LevelerInteriorBandUnbounded {
        band_index: usize,
    },

    // CR 716 Class
    ClassInvalidLevelCount {
        found: usize,
    },
    ClassInvalidLevelSequence {
        index: usize,
        expected: u8,
        found: u8,
    },
    ClassLevel1MustHaveNoCost,
    ClassLevelMissingCost {
        level: u8,
    },
    ClassInvalidTargetLevel {
        current_level: u8,
        target_level: u8,
    },

    // CR 719 Case
    CaseEmptyConditionCombinator {
        combinator: &'static str,
    },
    CaseConditionDepthExceeded {
        depth: usize,
        max_depth: usize,
    },
    CaseConditionZeroMinimum {
        predicate: &'static str,
    },
}

impl fmt::Display for W8RtImpl02Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::UnsupportedSnapshotVersion { expected, found } => {
                write!(f, "unsupported snapshot version {found} (expected {expected})")
            }
            Self::SpecIdMismatch {
                family,
                expected,
                found,
            } => write!(f, "{family} snapshot spec_id mismatch: expected `{expected}`, found `{found}`"),
            Self::ObjectMismatch {
                family,
                expected,
                found,
            } => write!(
                f,
                "{family} rollback/snapshot object mismatch: expected {expected:?}, found {found:?}"
            ),
            Self::EmptyIdentifier { family, field } => {
                write!(f, "{family} field `{field}` must not be empty or whitespace")
            }
            Self::NotOnBattlefield { family, zone } => {
                write!(f, "{family} action requires battlefield residency, found {zone:?}")
            }
            Self::OffBattlefieldStateNotReset {
                family,
                zone,
                detail,
            } => write!(f, "{family} in non-battlefield zone {zone:?} must be reset: {detail}"),
            Self::SorceryTimingRequired { family, reason } => {
                write!(f, "{family} activation requires sorcery timing: {reason}")
            }
            Self::DuplicateKey { family, scope, key } => {
                write!(f, "{family} ({scope}) contains duplicate ability key `{key}`")
            }
            Self::DuplicateKeyword {
                family,
                scope,
                keyword,
            } => write!(f, "{family} ({scope}) contains duplicate keyword {keyword:?}"),
            Self::InvalidSnapshotJson(msg) => write!(f, "invalid snapshot JSON: {msg}"),
            Self::RollbackStateMismatch { family, detail } => {
                write!(f, "{family} rollback mismatch: {detail}")
            }
            Self::StationNoTiers => write!(f, "station spec must contain at least one tier"),
            Self::StationThresholdNotIncreasing { previous, current } => write!(
                f,
                "station thresholds must be strictly increasing ({previous} followed by {current})"
            ),
            Self::StationIncompletePtPair { minimum } => {
                write!(f, "station tier {minimum}+ must specify both power and toughness or neither")
            }
            Self::StationPlanetCannotHavePt { minimum } => {
                write!(f, "Planet station tier {minimum}+ cannot grant creature P/T")
            }
            Self::StationNonCreatureSpacecraftCannotHavePt { minimum } => write!(
                f,
                "non-creature Spacecraft station tier {minimum}+ cannot grant creature P/T"
            ),
            Self::StationCreatureSpacecraftMissingPtTier => write!(
                f,
                "creature Spacecraft station spec must declare at least one tier with P/T"
            ),
            Self::StationPrintedPtMismatch {
                minimum,
                expected,
                found,
            } => write!(
                f,
                "station tier {minimum}+ P/T {found:?} does not match printed P/T {expected:?}"
            ),
            Self::StationInvalidTapCandidate { reason } => {
                write!(f, "invalid Station tap candidate: {reason}")
            }
            Self::LevelerNoBands => write!(f, "leveler spec must define at least one level band"),
            Self::LevelerNegativeStat {
                scope,
                power,
                toughness,
            } => write!(
                f,
                "leveler {scope} printed P/T must be non-negative, found ({power}/{toughness})"
            ),
            Self::LevelerBandRangeInvalid {
                band_index,
                min_level,
                max_level,
            } => write!(
                f,
                "leveler band {band_index} has invalid range ({min_level}..={max_level:?})"
            ),
            Self::LevelerBandGapOrOverlap {
                band_index,
                expected_min,
                found_min,
            } => write!(
                f,
                "leveler band {band_index} starts at {found_min}, expected contiguous {expected_min}"
            ),
            Self::LevelerFinalBandMustBeUnbounded {
                band_index,
                found_max,
            } => write!(
                f,
                "final leveler band {band_index} must be unbounded (None), found Some({found_max})"
            ),
            Self::LevelerInteriorBandUnbounded { band_index } => {
                write!(f, "interior leveler band {band_index} must specify an upper bound")
            }
            Self::ClassInvalidLevelCount { found } => {
                write!(f, "class spec must declare exactly {MAX_CLASS_LEVEL} levels, found {found}")
            }
            Self::ClassInvalidLevelSequence {
                index,
                expected,
                found,
            } => write!(
                f,
                "class level at index {index} must be level {expected}, found {found}"
            ),
            Self::ClassLevel1MustHaveNoCost => {
                write!(f, "class level 1 must not declare an activation cost")
            }
            Self::ClassLevelMissingCost { level } => {
                write!(f, "class level {level} must declare a non-empty activation cost")
            }
            Self::ClassInvalidTargetLevel {
                current_level,
                target_level,
            } => write!(
                f,
                "class at level {current_level} cannot advance directly to level {target_level}"
            ),
            Self::CaseEmptyConditionCombinator { combinator } => {
                write!(f, "case condition combinator `{combinator}` must not be empty")
            }
            Self::CaseConditionDepthExceeded { depth, max_depth } => {
                write!(f, "case condition nesting depth {depth} exceeds maximum {max_depth}")
            }
            Self::CaseConditionZeroMinimum { predicate } => {
                write!(f, "case condition `{predicate}` minimum must be at least 1")
            }
        }
    }
}

impl std::error::Error for W8RtImpl02Error {}

// ---------------------------------------------------------------------------
// Shared helpers & characteristic output
// ---------------------------------------------------------------------------

fn require_non_empty_trimmed(
    family: &'static str,
    field: &'static str,
    value: &str,
) -> W8RtResult<()> {
    if value.is_empty() || value.trim() != value {
        return Err(W8RtImpl02Error::EmptyIdentifier { family, field });
    }
    Ok(())
}

fn validate_unique_keywords(
    family: &'static str,
    scope: &str,
    keywords: &[Keyword],
) -> W8RtResult<()> {
    let mut seen = BTreeSet::new();
    for kw in keywords {
        if !seen.insert(*kw) {
            return Err(W8RtImpl02Error::DuplicateKeyword {
                family,
                scope: scope.to_string(),
                keyword: *kw,
            });
        }
    }
    Ok(())
}

fn validate_unique_keys_within(
    family: &'static str,
    scope: &str,
    keys: &[String],
    global_seen: &mut BTreeSet<String>,
) -> W8RtResult<()> {
    for key in keys {
        require_non_empty_trimmed(family, "ability_key", key)?;
        if !global_seen.insert(key.clone()) {
            return Err(W8RtImpl02Error::DuplicateKey {
                family,
                scope: scope.to_string(),
                key: key.clone(),
            });
        }
    }
    Ok(())
}

/// Sorcery-speed timing snapshot checked by Station (CR 721.2), Level Up (CR 702.87a),
/// and Class level advancement (CR 716.2b).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct SorceryTiming {
    pub is_active_player: bool,
    pub is_main_phase: bool,
    pub stack_is_empty: bool,
}

impl SorceryTiming {
    pub const fn legal_now() -> Self {
        Self {
            is_active_player: true,
            is_main_phase: true,
            stack_is_empty: true,
        }
    }

    pub fn validate(self, family: &'static str) -> W8RtResult<()> {
        if !self.is_active_player {
            return Err(W8RtImpl02Error::SorceryTimingRequired {
                family,
                reason: "not the active player's turn",
            });
        }
        if !self.is_main_phase {
            return Err(W8RtImpl02Error::SorceryTimingRequired {
                family,
                reason: "not a main phase",
            });
        }
        if !self.stack_is_empty {
            return Err(W8RtImpl02Error::SorceryTimingRequired {
                family,
                reason: "stack is not empty",
            });
        }
        Ok(())
    }
}

/// Common permanent identity carried in runtime state and snapshots.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
pub struct PermanentSnapshotKey {
    pub object: ObjectRef,
    pub controller: SeatId,
    pub zone: Zone,
}

/// Layer-projected characteristics computed from a permanent's special state machine.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
pub struct EvaluatedCharacteristics {
    pub granted_types: BTreeSet<CardType>,
    pub base_pt: Option<(i32, i32)>,
    pub granted_keywords: BTreeSet<Keyword>,
    pub unlocked_abilities: BTreeSet<String>,
}

// ===========================================================================
// 1. CR 721 Station / Spacecraft / Planet
// ===========================================================================

/// Subtype and creature-capability classification for a CR 721 Station permanent.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum StationKind {
    /// Spacecraft that can become an artifact creature once a P/T symbol tier is active.
    CreatureSpacecraft,
    /// Non-creature Spacecraft (e.g. mana/utility stations) that never gain creature P/T.
    NonCreatureSpacecraft,
    /// Planet land; lands never gain printed creature P/T from a station tier.
    Planet,
}

impl StationKind {
    pub const fn may_grant_creature_pt(self) -> bool {
        matches!(self, Self::CreatureSpacecraft)
    }

    pub const fn base_card_type(self) -> CardType {
        match self {
            Self::CreatureSpacecraft | Self::NonCreatureSpacecraft => CardType::Artifact,
            Self::Planet => CardType::Land,
        }
    }
}

/// One symbol threshold tier on a Station card (e.g., `8+ | Flying, 5/6`).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct StationTier {
    pub minimum: u32,
    pub power: Option<i32>,
    pub toughness: Option<i32>,
    pub keywords: Vec<Keyword>,
    pub ability_keys: Vec<String>,
}

impl StationTier {
    pub const fn grants_creature_pt(&self) -> bool {
        self.power.is_some() && self.toughness.is_some()
    }
}

/// Strictly validated specification for a CR 721 Station permanent.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct StationSpec {
    pub spec_id: String,
    pub kind: StationKind,
    pub expected_printed_pt: Option<(i32, i32)>,
    pub tiers: Vec<StationTier>,
}

impl StationSpec {
    pub fn validate(&self) -> W8RtResult<()> {
        const FAMILY: &str = "station";
        require_non_empty_trimmed(FAMILY, "spec_id", &self.spec_id)?;
        if self.tiers.is_empty() {
            return Err(W8RtImpl02Error::StationNoTiers);
        }

        let mut prev_min: Option<u32> = None;
        let mut saw_pt_tier = false;
        let mut seen_abilities = BTreeSet::new();

        for tier in &self.tiers {
            let scope = format!("tier_{}+", tier.minimum);
            match prev_min {
                None if tier.minimum == 0 => {
                    return Err(W8RtImpl02Error::StationThresholdNotIncreasing {
                        previous: 0,
                        current: 0,
                    });
                }
                Some(prev) if tier.minimum <= prev => {
                    return Err(W8RtImpl02Error::StationThresholdNotIncreasing {
                        previous: prev,
                        current: tier.minimum,
                    });
                }
                _ => prev_min = Some(tier.minimum),
            }

            match (tier.power, tier.toughness) {
                (Some(p), Some(t)) => {
                    match self.kind {
                        StationKind::Planet => {
                            return Err(W8RtImpl02Error::StationPlanetCannotHavePt {
                                minimum: tier.minimum,
                            });
                        }
                        StationKind::NonCreatureSpacecraft => {
                            return Err(
                                W8RtImpl02Error::StationNonCreatureSpacecraftCannotHavePt {
                                    minimum: tier.minimum,
                                },
                            );
                        }
                        StationKind::CreatureSpacecraft => {
                            if let Some(expected) = self.expected_printed_pt
                                && expected != (p, t)
                            {
                                return Err(W8RtImpl02Error::StationPrintedPtMismatch {
                                    minimum: tier.minimum,
                                    expected,
                                    found: (p, t),
                                });
                            }
                            saw_pt_tier = true;
                        }
                    }
                }
                (None, None) => {}
                _ => {
                    return Err(W8RtImpl02Error::StationIncompletePtPair {
                        minimum: tier.minimum,
                    });
                }
            }

            validate_unique_keywords(FAMILY, &scope, &tier.keywords)?;
            validate_unique_keys_within(FAMILY, &scope, &tier.ability_keys, &mut seen_abilities)?;
        }

        if self.kind == StationKind::CreatureSpacecraft && !saw_pt_tier {
            return Err(W8RtImpl02Error::StationCreatureSpacecraftMissingPtTier);
        }

        Ok(())
    }
}

/// Candidate creature inspected when paying the CR 721.2 Station tap cost.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct StationTapCandidate {
    pub object: ObjectRef,
    pub controller: SeatId,
    pub zone: Zone,
    pub is_creature: bool,
    pub is_tapped: bool,
    pub power: i32,
}

impl StationTapCandidate {
    pub fn validate(&self, source: &PermanentSnapshotKey) -> W8RtResult<u32> {
        if self.object == source.object {
            return Err(W8RtImpl02Error::StationInvalidTapCandidate {
                reason: "cannot tap the Station permanent itself",
            });
        }
        if self.controller != source.controller {
            return Err(W8RtImpl02Error::StationInvalidTapCandidate {
                reason: "must control the tapped creature",
            });
        }
        if self.zone != Zone::Battlefield {
            return Err(W8RtImpl02Error::StationInvalidTapCandidate {
                reason: "creature must be on the battlefield",
            });
        }
        if !self.is_creature {
            return Err(W8RtImpl02Error::StationInvalidTapCandidate {
                reason: "permanent must be a creature",
            });
        }
        if self.is_tapped {
            return Err(W8RtImpl02Error::StationInvalidTapCandidate {
                reason: "creature is already tapped",
            });
        }
        // CR 721.2a: if the creature's power is 0 or less, 0 charge counters are put on.
        Ok(self.power.max(0) as u32)
    }
}

/// Reversible receipt emitted by a CR 721 Station transition.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct StationReceipt {
    pub object: ObjectRef,
    pub previous_charge_counters: u32,
    pub new_charge_counters: u32,
    pub added_counters: u32,
    pub source_power: i32,
}

/// Serializable snapshot payload for a CR 721 Station permanent.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct StationStateSnapshot {
    pub schema_version: u32,
    pub spec_id: String,
    pub key: PermanentSnapshotKey,
    pub charge_counters: u32,
}

/// Runtime state machine for a CR 721 Station permanent.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct StationState {
    pub key: PermanentSnapshotKey,
    pub charge_counters: u32,
}

impl StationState {
    pub fn new(key: PermanentSnapshotKey) -> Self {
        Self {
            key,
            charge_counters: 0,
        }
    }

    pub fn activate(
        &mut self,
        spec: &StationSpec,
        timing: SorceryTiming,
        candidate: StationTapCandidate,
    ) -> W8RtResult<StationReceipt> {
        const FAMILY: &str = "station";
        spec.validate()?;
        if self.key.zone != Zone::Battlefield {
            return Err(W8RtImpl02Error::NotOnBattlefield {
                family: FAMILY,
                zone: self.key.zone,
            });
        }
        timing.validate(FAMILY)?;
        let added = candidate.validate(&self.key)?;
        let previous = self.charge_counters;
        let next = previous.saturating_add(added);
        self.charge_counters = next;
        Ok(StationReceipt {
            object: self.key.object,
            previous_charge_counters: previous,
            new_charge_counters: next,
            added_counters: next - previous,
            source_power: candidate.power,
        })
    }

    /// Removes up to `amount` charge counters (saturating at 0).
    pub fn remove_charge_counters(&mut self, amount: u32) -> W8RtResult<StationReceipt> {
        if self.key.zone != Zone::Battlefield {
            return Err(W8RtImpl02Error::NotOnBattlefield {
                family: "station",
                zone: self.key.zone,
            });
        }
        let previous = self.charge_counters;
        let next = previous.saturating_sub(amount);
        self.charge_counters = next;
        Ok(StationReceipt {
            object: self.key.object,
            previous_charge_counters: previous,
            new_charge_counters: next,
            added_counters: 0,
            source_power: 0,
        })
    }

    /// Restores the exact prior charge count from a receipt.
    pub fn restore(&mut self, receipt: StationReceipt) -> W8RtResult<()> {
        if self.key.object != receipt.object {
            return Err(W8RtImpl02Error::ObjectMismatch {
                family: "station",
                expected: self.key.object,
                found: receipt.object,
            });
        }
        if self.charge_counters != receipt.new_charge_counters {
            return Err(W8RtImpl02Error::RollbackStateMismatch {
                family: "station",
                detail: format!(
                    "expected current charge_counters {}, found {}",
                    receipt.new_charge_counters, self.charge_counters
                ),
            });
        }
        self.charge_counters = receipt.previous_charge_counters;
        Ok(())
    }

    /// Resets battlefield-scoped charge counters upon zone change.
    pub fn reset_for_zone_change(&mut self, new_object: ObjectRef, new_zone: Zone) {
        self.key.object = new_object;
        self.key.zone = new_zone;
        self.charge_counters = 0;
    }

    /// Evaluates active layers from current charge counters and validated spec.
    pub fn evaluate(&self, spec: &StationSpec) -> W8RtResult<EvaluatedCharacteristics> {
        spec.validate()?;
        let mut out = EvaluatedCharacteristics::default();
        out.granted_types.insert(spec.kind.base_card_type());

        if self.key.zone != Zone::Battlefield {
            return Ok(out);
        }

        let mut highest_pt: Option<(i32, i32)> = None;
        for tier in &spec.tiers {
            if self.charge_counters >= tier.minimum {
                for kw in &tier.keywords {
                    out.granted_keywords.insert(*kw);
                }
                for key in &tier.ability_keys {
                    out.unlocked_abilities.insert(key.clone());
                }
                if spec.kind.may_grant_creature_pt()
                    && let (Some(p), Some(t)) = (tier.power, tier.toughness)
                {
                    highest_pt = Some((p, t));
                }
            }
        }

        if let Some(pt) = highest_pt {
            out.granted_types.insert(CardType::Creature);
            out.base_pt = Some(pt);
        }
        Ok(out)
    }

    pub fn to_snapshot(&self, spec: &StationSpec) -> W8RtResult<StationStateSnapshot> {
        spec.validate()?;
        Ok(StationStateSnapshot {
            schema_version: W8_RT_IMPL_02_SNAPSHOT_VERSION,
            spec_id: spec.spec_id.clone(),
            key: self.key,
            charge_counters: self.charge_counters,
        })
    }

    pub fn from_snapshot(spec: &StationSpec, snap: StationStateSnapshot) -> W8RtResult<Self> {
        const FAMILY: &str = "station";
        spec.validate()?;
        if snap.schema_version != W8_RT_IMPL_02_SNAPSHOT_VERSION {
            return Err(W8RtImpl02Error::UnsupportedSnapshotVersion {
                expected: W8_RT_IMPL_02_SNAPSHOT_VERSION,
                found: snap.schema_version,
            });
        }
        if snap.spec_id != spec.spec_id {
            return Err(W8RtImpl02Error::SpecIdMismatch {
                family: FAMILY,
                expected: spec.spec_id.clone(),
                found: snap.spec_id,
            });
        }
        if snap.key.zone != Zone::Battlefield && snap.charge_counters != 0 {
            return Err(W8RtImpl02Error::OffBattlefieldStateNotReset {
                family: FAMILY,
                zone: snap.key.zone,
                detail: format!("charge_counters={}", snap.charge_counters),
            });
        }
        Ok(Self {
            key: snap.key,
            charge_counters: snap.charge_counters,
        })
    }
}

// ===========================================================================
// 2. CR 711 Leveler
// ===========================================================================

/// One level-counter band above a Leveler's base band (CR 711.2).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct LevelerBand {
    pub min_level: u32,
    /// `None` denotes an open-ended final band (`N+`).
    pub max_level: Option<u32>,
    pub power: i32,
    pub toughness: i32,
    pub keywords: Vec<Keyword>,
    pub ability_keys: Vec<String>,
}

/// Which band is currently active for a Leveler permanent.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LevelerActiveBand {
    Base,
    Band(usize),
}

/// Strictly validated specification for a CR 711 Leveler creature.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct LevelerSpec {
    pub spec_id: String,
    pub level_up_cost: String,
    pub base_max_level: u32,
    pub base_power: i32,
    pub base_toughness: i32,
    pub base_keywords: Vec<Keyword>,
    pub base_ability_keys: Vec<String>,
    pub bands: Vec<LevelerBand>,
}

impl LevelerSpec {
    pub fn validate(&self) -> W8RtResult<()> {
        const FAMILY: &str = "leveler";
        require_non_empty_trimmed(FAMILY, "spec_id", &self.spec_id)?;
        require_non_empty_trimmed(FAMILY, "level_up_cost", &self.level_up_cost)?;

        if self.base_power < 0 || self.base_toughness < 0 {
            return Err(W8RtImpl02Error::LevelerNegativeStat {
                scope: "base".to_string(),
                power: self.base_power,
                toughness: self.base_toughness,
            });
        }
        if self.bands.is_empty() {
            return Err(W8RtImpl02Error::LevelerNoBands);
        }

        let mut seen_abilities = BTreeSet::new();
        validate_unique_keywords(FAMILY, "base", &self.base_keywords)?;
        validate_unique_keys_within(FAMILY, "base", &self.base_ability_keys, &mut seen_abilities)?;

        let mut expected_min = self.base_max_level.saturating_add(1);
        let last_idx = self.bands.len() - 1;

        for (idx, band) in self.bands.iter().enumerate() {
            let scope = format!("band_{idx}");
            if band.min_level != expected_min {
                return Err(W8RtImpl02Error::LevelerBandGapOrOverlap {
                    band_index: idx,
                    expected_min,
                    found_min: band.min_level,
                });
            }
            if band.power < 0 || band.toughness < 0 {
                return Err(W8RtImpl02Error::LevelerNegativeStat {
                    scope,
                    power: band.power,
                    toughness: band.toughness,
                });
            }
            if idx < last_idx {
                let Some(max_level) = band.max_level else {
                    return Err(W8RtImpl02Error::LevelerInteriorBandUnbounded { band_index: idx });
                };
                if max_level < band.min_level {
                    return Err(W8RtImpl02Error::LevelerBandRangeInvalid {
                        band_index: idx,
                        min_level: band.min_level,
                        max_level: Some(max_level),
                    });
                }
                expected_min = max_level.saturating_add(1);
            } else if let Some(max_level) = band.max_level {
                return Err(W8RtImpl02Error::LevelerFinalBandMustBeUnbounded {
                    band_index: idx,
                    found_max: max_level,
                });
            }

            validate_unique_keywords(FAMILY, &scope, &band.keywords)?;
            validate_unique_keys_within(FAMILY, &scope, &band.ability_keys, &mut seen_abilities)?;
        }

        Ok(())
    }

    pub fn active_band(&self, level_counters: u32) -> LevelerActiveBand {
        if level_counters <= self.base_max_level {
            return LevelerActiveBand::Base;
        }
        for (idx, band) in self.bands.iter().enumerate() {
            let in_upper = match band.max_level {
                Some(hi) => level_counters <= hi,
                None => true,
            };
            if level_counters >= band.min_level && in_upper {
                return LevelerActiveBand::Band(idx);
            }
        }
        // Validated specs always end with an unbounded band.
        LevelerActiveBand::Band(self.bands.len().saturating_sub(1))
    }
}

/// Reversible receipt emitted by a CR 711 Leveler counter change.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct LevelerReceipt {
    pub object: ObjectRef,
    pub previous_level_counters: u32,
    pub new_level_counters: u32,
    pub previous_band: LevelerActiveBand,
    pub new_band: LevelerActiveBand,
}

/// Serializable snapshot payload for a CR 711 Leveler permanent.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct LevelerStateSnapshot {
    pub schema_version: u32,
    pub spec_id: String,
    pub key: PermanentSnapshotKey,
    pub level_counters: u32,
}

/// Runtime state machine for a CR 711 Leveler creature.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct LevelerState {
    pub key: PermanentSnapshotKey,
    pub level_counters: u32,
}

impl LevelerState {
    pub fn new(key: PermanentSnapshotKey) -> Self {
        Self {
            key,
            level_counters: 0,
        }
    }

    /// CR 702.87a: Level up activates only as a sorcery and puts 1 level counter on source.
    pub fn activate_level_up(
        &mut self,
        spec: &LevelerSpec,
        timing: SorceryTiming,
    ) -> W8RtResult<LevelerReceipt> {
        const FAMILY: &str = "leveler";
        spec.validate()?;
        if self.key.zone != Zone::Battlefield {
            return Err(W8RtImpl02Error::NotOnBattlefield {
                family: FAMILY,
                zone: self.key.zone,
            });
        }
        timing.validate(FAMILY)?;
        self.apply_counter_change(spec, 1)
    }

    /// Adjusts level counters by a signed delta (proliferate or counter removal), clamping at 0.
    pub fn adjust_level_counters(
        &mut self,
        spec: &LevelerSpec,
        delta: i32,
    ) -> W8RtResult<LevelerReceipt> {
        spec.validate()?;
        if self.key.zone != Zone::Battlefield {
            return Err(W8RtImpl02Error::NotOnBattlefield {
                family: "leveler",
                zone: self.key.zone,
            });
        }
        self.apply_counter_change(spec, delta)
    }

    fn apply_counter_change(&mut self, spec: &LevelerSpec, delta: i32) -> W8RtResult<LevelerReceipt> {
        let previous = self.level_counters;
        let previous_band = spec.active_band(previous);
        let next = if delta >= 0 {
            previous.saturating_add(delta as u32)
        } else {
            previous.saturating_sub(delta.unsigned_abs())
        };
        let new_band = spec.active_band(next);
        self.level_counters = next;
        Ok(LevelerReceipt {
            object: self.key.object,
            previous_level_counters: previous,
            new_level_counters: next,
            previous_band,
            new_band,
        })
    }

    pub fn restore(&mut self, receipt: LevelerReceipt) -> W8RtResult<()> {
        if self.key.object != receipt.object {
            return Err(W8RtImpl02Error::ObjectMismatch {
                family: "leveler",
                expected: self.key.object,
                found: receipt.object,
            });
        }
        if self.level_counters != receipt.new_level_counters {
            return Err(W8RtImpl02Error::RollbackStateMismatch {
                family: "leveler",
                detail: format!(
                    "expected current level_counters {}, found {}",
                    receipt.new_level_counters, self.level_counters
                ),
            });
        }
        self.level_counters = receipt.previous_level_counters;
        Ok(())
    }

    pub fn reset_for_zone_change(&mut self, new_object: ObjectRef, new_zone: Zone) {
        self.key.object = new_object;
        self.key.zone = new_zone;
        self.level_counters = 0;
    }

    /// CR 711.2a: Leveler band P/T, keywords, and abilities are **replacement** (non-cumulative).
    pub fn evaluate(&self, spec: &LevelerSpec) -> W8RtResult<EvaluatedCharacteristics> {
        spec.validate()?;
        let mut out = EvaluatedCharacteristics::default();
        out.granted_types.insert(CardType::Creature);

        let effective_level = if self.key.zone == Zone::Battlefield {
            self.level_counters
        } else {
            0
        };

        match spec.active_band(effective_level) {
            LevelerActiveBand::Base => {
                out.base_pt = Some((spec.base_power, spec.base_toughness));
                for kw in &spec.base_keywords {
                    out.granted_keywords.insert(*kw);
                }
                for key in &spec.base_ability_keys {
                    out.unlocked_abilities.insert(key.clone());
                }
            }
            LevelerActiveBand::Band(idx) => {
                let band = &spec.bands[idx];
                out.base_pt = Some((band.power, band.toughness));
                for kw in &band.keywords {
                    out.granted_keywords.insert(*kw);
                }
                for key in &band.ability_keys {
                    out.unlocked_abilities.insert(key.clone());
                }
            }
        }
        Ok(out)
    }

    pub fn to_snapshot(&self, spec: &LevelerSpec) -> W8RtResult<LevelerStateSnapshot> {
        spec.validate()?;
        Ok(LevelerStateSnapshot {
            schema_version: W8_RT_IMPL_02_SNAPSHOT_VERSION,
            spec_id: spec.spec_id.clone(),
            key: self.key,
            level_counters: self.level_counters,
        })
    }

    pub fn from_snapshot(spec: &LevelerSpec, snap: LevelerStateSnapshot) -> W8RtResult<Self> {
        const FAMILY: &str = "leveler";
        spec.validate()?;
        if snap.schema_version != W8_RT_IMPL_02_SNAPSHOT_VERSION {
            return Err(W8RtImpl02Error::UnsupportedSnapshotVersion {
                expected: W8_RT_IMPL_02_SNAPSHOT_VERSION,
                found: snap.schema_version,
            });
        }
        if snap.spec_id != spec.spec_id {
            return Err(W8RtImpl02Error::SpecIdMismatch {
                family: FAMILY,
                expected: spec.spec_id.clone(),
                found: snap.spec_id,
            });
        }
        if snap.key.zone != Zone::Battlefield && snap.level_counters != 0 {
            return Err(W8RtImpl02Error::OffBattlefieldStateNotReset {
                family: FAMILY,
                zone: snap.key.zone,
                detail: format!("level_counters={}", snap.level_counters),
            });
        }
        Ok(Self {
            key: snap.key,
            level_counters: snap.level_counters,
        })
    }
}

// ===========================================================================
// 3. CR 716 Class (Levels 1..=3, Cumulative Unlocks)
// ===========================================================================

/// Definition of a single Class level (`1`, `2`, or `3`).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct ClassLevelDef {
    pub level: u8,
    /// `None` for level 1; `Some(cost)` for levels 2 and 3.
    pub activation_cost: Option<String>,
    pub keywords: Vec<Keyword>,
    pub ability_keys: Vec<String>,
    /// Optional `"When this Class becomes level N"` trigger semantic key.
    pub on_become_level_trigger: Option<String>,
}

/// Strictly validated specification for a CR 716 Class enchantment (levels 1..=3).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct ClassSpec {
    pub spec_id: String,
    pub levels: Vec<ClassLevelDef>,
}

impl ClassSpec {
    pub fn validate(&self) -> W8RtResult<()> {
        const FAMILY: &str = "class";
        require_non_empty_trimmed(FAMILY, "spec_id", &self.spec_id)?;
        if self.levels.len() != MAX_CLASS_LEVEL as usize {
            return Err(W8RtImpl02Error::ClassInvalidLevelCount {
                found: self.levels.len(),
            });
        }

        let mut seen_abilities = BTreeSet::new();
        for (idx, def) in self.levels.iter().enumerate() {
            let expected = (idx as u8) + 1;
            if def.level != expected {
                return Err(W8RtImpl02Error::ClassInvalidLevelSequence {
                    index: idx,
                    expected,
                    found: def.level,
                });
            }
            if def.level == 1 {
                if def.activation_cost.is_some() {
                    return Err(W8RtImpl02Error::ClassLevel1MustHaveNoCost);
                }
            } else {
                match def.activation_cost.as_deref() {
                    Some(cost) if !cost.is_empty() && cost.trim() == cost => {}
                    _ => {
                        return Err(W8RtImpl02Error::ClassLevelMissingCost { level: def.level });
                    }
                }
            }

            let scope = format!("level_{}", def.level);
            validate_unique_keywords(FAMILY, &scope, &def.keywords)?;
            validate_unique_keys_within(FAMILY, &scope, &def.ability_keys, &mut seen_abilities)?;
            if let Some(trig) = &def.on_become_level_trigger {
                require_non_empty_trimmed(FAMILY, "on_become_level_trigger", trig)?;
                if !seen_abilities.insert(trig.clone()) {
                    return Err(W8RtImpl02Error::DuplicateKey {
                        family: FAMILY,
                        scope,
                        key: trig.clone(),
                    });
                }
            }
        }
        Ok(())
    }
}

/// Reversible receipt emitted when a Class advances to its next level.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct ClassReceipt {
    pub object: ObjectRef,
    pub previous_level: u8,
    pub new_level: u8,
    pub triggered_become_level_key: Option<String>,
}

/// Serializable snapshot payload for a CR 716 Class enchantment.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct ClassStateSnapshot {
    pub schema_version: u32,
    pub spec_id: String,
    pub key: PermanentSnapshotKey,
    pub current_level: u8,
}

/// Runtime state machine for a CR 716 Class enchantment.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct ClassState {
    pub key: PermanentSnapshotKey,
    pub current_level: u8,
}

impl ClassState {
    /// CR 716.2a: Class enchantments enter at level 1.
    pub fn new(key: PermanentSnapshotKey) -> Self {
        Self {
            key,
            current_level: 1,
        }
    }

    /// CR 716.2b / 716.3: Advances strictly sequentially (`current_level -> current_level + 1`)
    /// at sorcery speed while on the battlefield.
    pub fn advance_to_level(
        &mut self,
        spec: &ClassSpec,
        target_level: u8,
        timing: SorceryTiming,
    ) -> W8RtResult<ClassReceipt> {
        const FAMILY: &str = "class";
        spec.validate()?;
        if self.key.zone != Zone::Battlefield {
            return Err(W8RtImpl02Error::NotOnBattlefield {
                family: FAMILY,
                zone: self.key.zone,
            });
        }
        timing.validate(FAMILY)?;
        if target_level > MAX_CLASS_LEVEL || target_level != self.current_level.saturating_add(1) {
            return Err(W8RtImpl02Error::ClassInvalidTargetLevel {
                current_level: self.current_level,
                target_level,
            });
        }

        let previous = self.current_level;
        self.current_level = target_level;
        let triggered = spec.levels[(target_level - 1) as usize]
            .on_become_level_trigger
            .clone();
        Ok(ClassReceipt {
            object: self.key.object,
            previous_level: previous,
            new_level: target_level,
            triggered_become_level_key: triggered,
        })
    }

    pub fn restore(&mut self, receipt: ClassReceipt) -> W8RtResult<()> {
        if self.key.object != receipt.object {
            return Err(W8RtImpl02Error::ObjectMismatch {
                family: "class",
                expected: self.key.object,
                found: receipt.object,
            });
        }
        if self.current_level != receipt.new_level {
            return Err(W8RtImpl02Error::RollbackStateMismatch {
                family: "class",
                detail: format!(
                    "expected current_level {}, found {}",
                    receipt.new_level, self.current_level
                ),
            });
        }
        self.current_level = receipt.previous_level;
        Ok(())
    }

    pub fn reset_for_zone_change(&mut self, new_object: ObjectRef, new_zone: Zone) {
        self.key.object = new_object;
        self.key.zone = new_zone;
        self.current_level = 1;
    }

    /// CR 716.2a: Class unlocks are **cumulative** across levels `1..=current_level`.
    pub fn evaluate(&self, spec: &ClassSpec) -> W8RtResult<EvaluatedCharacteristics> {
        spec.validate()?;
        let mut out = EvaluatedCharacteristics::default();
        out.granted_types.insert(CardType::Enchantment);

        let effective_level = if self.key.zone == Zone::Battlefield {
            self.current_level.clamp(1, MAX_CLASS_LEVEL)
        } else {
            1
        };

        for def in &spec.levels {
            if def.level <= effective_level {
                for kw in &def.keywords {
                    out.granted_keywords.insert(*kw);
                }
                for key in &def.ability_keys {
                    out.unlocked_abilities.insert(key.clone());
                }
            }
        }
        Ok(out)
    }

    pub fn to_snapshot(&self, spec: &ClassSpec) -> W8RtResult<ClassStateSnapshot> {
        spec.validate()?;
        Ok(ClassStateSnapshot {
            schema_version: W8_RT_IMPL_02_SNAPSHOT_VERSION,
            spec_id: spec.spec_id.clone(),
            key: self.key,
            current_level: self.current_level,
        })
    }

    pub fn from_snapshot(spec: &ClassSpec, snap: ClassStateSnapshot) -> W8RtResult<Self> {
        const FAMILY: &str = "class";
        spec.validate()?;
        if snap.schema_version != W8_RT_IMPL_02_SNAPSHOT_VERSION {
            return Err(W8RtImpl02Error::UnsupportedSnapshotVersion {
                expected: W8_RT_IMPL_02_SNAPSHOT_VERSION,
                found: snap.schema_version,
            });
        }
        if snap.spec_id != spec.spec_id {
            return Err(W8RtImpl02Error::SpecIdMismatch {
                family: FAMILY,
                expected: spec.spec_id.clone(),
                found: snap.spec_id,
            });
        }
        if snap.current_level == 0 || snap.current_level > MAX_CLASS_LEVEL {
            return Err(W8RtImpl02Error::ClassInvalidTargetLevel {
                current_level: 1,
                target_level: snap.current_level,
            });
        }
        if snap.key.zone != Zone::Battlefield && snap.current_level != 1 {
            return Err(W8RtImpl02Error::OffBattlefieldStateNotReset {
                family: FAMILY,
                zone: snap.key.zone,
                detail: format!("current_level={}", snap.current_level),
            });
        }
        Ok(Self {
            key: snap.key,
            current_level: snap.current_level,
        })
    }
}

// ===========================================================================
// 4. CR 719 Case (End-Step Intervening-If Solve Check)
// ===========================================================================

/// Public/controller-observable numeric game facts used to evaluate CR 719 `To solve` conditions.
///
/// Note: `cards_in_hand` is a count only (public information under CR 400.2 / CR 402.1),
/// never exposing hidden card identities.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
pub struct CaseTurnFacts {
    pub is_controller_end_step: bool,
    pub creatures_controlled: u32,
    pub total_creature_power: u32,
    pub artifacts_controlled: u32,
    pub enchantments_controlled: u32,
    pub lands_controlled: u32,
    pub cards_in_hand: u32,
    pub cards_in_graveyard: u32,
    pub mana_spent_this_turn: u32,
    pub life_gained_this_turn: u32,
}

/// Concrete, deterministic AST for CR 719 `To solve` conditions.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CaseSolveCondition {
    AtLeastCreaturesControlled { min: u32 },
    AtLeastTotalCreaturePower { min: u32 },
    AtLeastArtifactsControlled { min: u32 },
    AtLeastEnchantmentsControlled { min: u32 },
    AtLeastLandsControlled { min: u32 },
    AtLeastCardsInHand { min: u32 },
    ExactCardsInHand { count: u32 },
    AtLeastCardsInGraveyard { min: u32 },
    AtLeastManaSpentThisTurn { min: u32 },
    AtLeastLifeGainedThisTurn { min: u32 },
    All(Vec<CaseSolveCondition>),
    Any(Vec<CaseSolveCondition>),
}

impl CaseSolveCondition {
    pub fn validate(&self) -> W8RtResult<()> {
        self.validate_depth(1)
    }

    fn validate_depth(&self, depth: usize) -> W8RtResult<()> {
        if depth > MAX_CASE_CONDITION_DEPTH {
            return Err(W8RtImpl02Error::CaseConditionDepthExceeded {
                depth,
                max_depth: MAX_CASE_CONDITION_DEPTH,
            });
        }
        match self {
            Self::AtLeastCreaturesControlled { min } if *min == 0 => {
                Err(W8RtImpl02Error::CaseConditionZeroMinimum {
                    predicate: "at_least_creatures_controlled",
                })
            }
            Self::AtLeastTotalCreaturePower { min } if *min == 0 => {
                Err(W8RtImpl02Error::CaseConditionZeroMinimum {
                    predicate: "at_least_total_creature_power",
                })
            }
            Self::AtLeastArtifactsControlled { min } if *min == 0 => {
                Err(W8RtImpl02Error::CaseConditionZeroMinimum {
                    predicate: "at_least_artifacts_controlled",
                })
            }
            Self::AtLeastEnchantmentsControlled { min } if *min == 0 => {
                Err(W8RtImpl02Error::CaseConditionZeroMinimum {
                    predicate: "at_least_enchantments_controlled",
                })
            }
            Self::AtLeastLandsControlled { min } if *min == 0 => {
                Err(W8RtImpl02Error::CaseConditionZeroMinimum {
                    predicate: "at_least_lands_controlled",
                })
            }
            Self::AtLeastCardsInHand { min } if *min == 0 => {
                Err(W8RtImpl02Error::CaseConditionZeroMinimum {
                    predicate: "at_least_cards_in_hand",
                })
            }
            Self::AtLeastCardsInGraveyard { min } if *min == 0 => {
                Err(W8RtImpl02Error::CaseConditionZeroMinimum {
                    predicate: "at_least_cards_in_graveyard",
                })
            }
            Self::AtLeastManaSpentThisTurn { min } if *min == 0 => {
                Err(W8RtImpl02Error::CaseConditionZeroMinimum {
                    predicate: "at_least_mana_spent_this_turn",
                })
            }
            Self::AtLeastLifeGainedThisTurn { min } if *min == 0 => {
                Err(W8RtImpl02Error::CaseConditionZeroMinimum {
                    predicate: "at_least_life_gained_this_turn",
                })
            }
            Self::ExactCardsInHand { .. }
            | Self::AtLeastCreaturesControlled { .. }
            | Self::AtLeastTotalCreaturePower { .. }
            | Self::AtLeastArtifactsControlled { .. }
            | Self::AtLeastEnchantmentsControlled { .. }
            | Self::AtLeastLandsControlled { .. }
            | Self::AtLeastCardsInHand { .. }
            | Self::AtLeastCardsInGraveyard { .. }
            | Self::AtLeastManaSpentThisTurn { .. }
            | Self::AtLeastLifeGainedThisTurn { .. } => Ok(()),
            Self::All(children) => {
                if children.is_empty() {
                    return Err(W8RtImpl02Error::CaseEmptyConditionCombinator {
                        combinator: "all",
                    });
                }
                for child in children {
                    child.validate_depth(depth + 1)?;
                }
                Ok(())
            }
            Self::Any(children) => {
                if children.is_empty() {
                    return Err(W8RtImpl02Error::CaseEmptyConditionCombinator {
                        combinator: "any",
                    });
                }
                for child in children {
                    child.validate_depth(depth + 1)?;
                }
                Ok(())
            }
        }
    }

    pub fn evaluate(&self, facts: &CaseTurnFacts) -> bool {
        match self {
            Self::AtLeastCreaturesControlled { min } => facts.creatures_controlled >= *min,
            Self::AtLeastTotalCreaturePower { min } => facts.total_creature_power >= *min,
            Self::AtLeastArtifactsControlled { min } => facts.artifacts_controlled >= *min,
            Self::AtLeastEnchantmentsControlled { min } => facts.enchantments_controlled >= *min,
            Self::AtLeastLandsControlled { min } => facts.lands_controlled >= *min,
            Self::AtLeastCardsInHand { min } => facts.cards_in_hand >= *min,
            Self::ExactCardsInHand { count } => facts.cards_in_hand == *count,
            Self::AtLeastCardsInGraveyard { min } => facts.cards_in_graveyard >= *min,
            Self::AtLeastManaSpentThisTurn { min } => facts.mana_spent_this_turn >= *min,
            Self::AtLeastLifeGainedThisTurn { min } => facts.life_gained_this_turn >= *min,
            Self::All(children) => children.iter().all(|c| c.evaluate(facts)),
            Self::Any(children) => children.iter().any(|c| c.evaluate(facts)),
        }
    }
}

/// Strictly validated specification for a CR 719 Case enchantment.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct CaseSpec {
    pub spec_id: String,
    pub solve_condition: CaseSolveCondition,
    pub base_keywords: Vec<Keyword>,
    pub base_ability_keys: Vec<String>,
    pub solved_keywords: Vec<Keyword>,
    pub solved_ability_keys: Vec<String>,
}

impl CaseSpec {
    pub fn validate(&self) -> W8RtResult<()> {
        const FAMILY: &str = "case";
        require_non_empty_trimmed(FAMILY, "spec_id", &self.spec_id)?;
        self.solve_condition.validate()?;

        let mut seen_abilities = BTreeSet::new();
        validate_unique_keywords(FAMILY, "base", &self.base_keywords)?;
        validate_unique_keys_within(FAMILY, "base", &self.base_ability_keys, &mut seen_abilities)?;
        validate_unique_keywords(FAMILY, "solved", &self.solved_keywords)?;
        validate_unique_keys_within(
            FAMILY,
            "solved",
            &self.solved_ability_keys,
            &mut seen_abilities,
        )?;
        Ok(())
    }
}

/// Outcome of resolving a CR 719.3b end-step solve trigger (intervening-if, CR 603.4).
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum CaseSolveOutcome {
    Solved(CaseReceipt),
    FizzledInterveningIf,
    AlreadySolved,
    NotOnBattlefield,
}

/// Reversible receipt emitted when a Case transitions from unsolved to solved.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct CaseReceipt {
    pub object: ObjectRef,
    pub previous_solved: bool,
    pub new_solved: bool,
}

/// Serializable snapshot payload for a CR 719 Case enchantment.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct CaseStateSnapshot {
    pub schema_version: u32,
    pub spec_id: String,
    pub key: PermanentSnapshotKey,
    pub is_solved: bool,
}

/// Runtime state machine for a CR 719 Case enchantment.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct CaseState {
    pub key: PermanentSnapshotKey,
    pub is_solved: bool,
}

impl CaseState {
    /// CR 719.3a: Case enchantments enter unsolved.
    pub fn new(key: PermanentSnapshotKey) -> Self {
        Self {
            key,
            is_solved: false,
        }
    }

    /// CR 719.3b / CR 603.4: Returns true iff the end-step solve trigger should be placed
    /// on the stack (controller's end step, on battlefield, unsolved, condition currently met).
    pub fn check_end_step_trigger(
        &self,
        spec: &CaseSpec,
        facts: &CaseTurnFacts,
    ) -> W8RtResult<bool> {
        spec.validate()?;
        Ok(self.key.zone == Zone::Battlefield
            && !self.is_solved
            && facts.is_controller_end_step
            && spec.solve_condition.evaluate(facts))
    }

    /// CR 719.3b / CR 603.4: Re-checks the intervening-if condition on resolution before
    /// marking the Case as solved.
    pub fn resolve_end_step_solve(
        &mut self,
        spec: &CaseSpec,
        facts: &CaseTurnFacts,
    ) -> W8RtResult<CaseSolveOutcome> {
        spec.validate()?;
        if self.key.zone != Zone::Battlefield {
            return Ok(CaseSolveOutcome::NotOnBattlefield);
        }
        if self.is_solved {
            return Ok(CaseSolveOutcome::AlreadySolved);
        }
        if !spec.solve_condition.evaluate(facts) {
            return Ok(CaseSolveOutcome::FizzledInterveningIf);
        }
        self.is_solved = true;
        Ok(CaseSolveOutcome::Solved(CaseReceipt {
            object: self.key.object,
            previous_solved: false,
            new_solved: true,
        }))
    }

    pub fn restore(&mut self, receipt: CaseReceipt) -> W8RtResult<()> {
        if self.key.object != receipt.object {
            return Err(W8RtImpl02Error::ObjectMismatch {
                family: "case",
                expected: self.key.object,
                found: receipt.object,
            });
        }
        if self.is_solved != receipt.new_solved {
            return Err(W8RtImpl02Error::RollbackStateMismatch {
                family: "case",
                detail: format!(
                    "expected is_solved {}, found {}",
                    receipt.new_solved, self.is_solved
                ),
            });
        }
        self.is_solved = receipt.previous_solved;
        Ok(())
    }

    pub fn reset_for_zone_change(&mut self, new_object: ObjectRef, new_zone: Zone) {
        self.key.object = new_object;
        self.key.zone = new_zone;
        self.is_solved = false;
    }

    /// Evaluates active layers: `Solved —` keywords/abilities unlock only while solved on
    /// the battlefield (CR 719.3c / CR 719.3d).
    pub fn evaluate(&self, spec: &CaseSpec) -> W8RtResult<EvaluatedCharacteristics> {
        spec.validate()?;
        let mut out = EvaluatedCharacteristics::default();
        out.granted_types.insert(CardType::Enchantment);

        for kw in &spec.base_keywords {
            out.granted_keywords.insert(*kw);
        }
        for key in &spec.base_ability_keys {
            out.unlocked_abilities.insert(key.clone());
        }

        if self.key.zone == Zone::Battlefield && self.is_solved {
            for kw in &spec.solved_keywords {
                out.granted_keywords.insert(*kw);
            }
            for key in &spec.solved_ability_keys {
                out.unlocked_abilities.insert(key.clone());
            }
        }
        Ok(out)
    }

    pub fn to_snapshot(&self, spec: &CaseSpec) -> W8RtResult<CaseStateSnapshot> {
        spec.validate()?;
        Ok(CaseStateSnapshot {
            schema_version: W8_RT_IMPL_02_SNAPSHOT_VERSION,
            spec_id: spec.spec_id.clone(),
            key: self.key,
            is_solved: self.is_solved,
        })
    }

    pub fn from_snapshot(spec: &CaseSpec, snap: CaseStateSnapshot) -> W8RtResult<Self> {
        const FAMILY: &str = "case";
        spec.validate()?;
        if snap.schema_version != W8_RT_IMPL_02_SNAPSHOT_VERSION {
            return Err(W8RtImpl02Error::UnsupportedSnapshotVersion {
                expected: W8_RT_IMPL_02_SNAPSHOT_VERSION,
                found: snap.schema_version,
            });
        }
        if snap.spec_id != spec.spec_id {
            return Err(W8RtImpl02Error::SpecIdMismatch {
                family: FAMILY,
                expected: spec.spec_id.clone(),
                found: snap.spec_id,
            });
        }
        if snap.key.zone != Zone::Battlefield && snap.is_solved {
            return Err(W8RtImpl02Error::OffBattlefieldStateNotReset {
                family: FAMILY,
                zone: snap.key.zone,
                detail: "is_solved=true".to_string(),
            });
        }
        Ok(Self {
            key: snap.key,
            is_solved: snap.is_solved,
        })
    }
}

// ===========================================================================
// Unified snapshot envelope across all 4 state machines
// ===========================================================================

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "family", rename_all = "snake_case")]
pub enum SpecialPermanentSnapshot {
    Station(StationStateSnapshot),
    Leveler(LevelerStateSnapshot),
    Class(ClassStateSnapshot),
    Case(CaseStateSnapshot),
}

impl SpecialPermanentSnapshot {
    pub fn to_json(&self) -> W8RtResult<String> {
        serde_json::to_string(self).map_err(|err| W8RtImpl02Error::InvalidSnapshotJson(err.to_string()))
    }

    pub fn from_json(raw: &str) -> W8RtResult<Self> {
        serde_json::from_str(raw).map_err(|err| W8RtImpl02Error::InvalidSnapshotJson(err.to_string()))
    }
}

// ===========================================================================
// 10 Focused Unit Tests
// ===========================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::ObjectId;

    fn obj(id: u64, incarnation: u32) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation,
        }
    }

    fn key(id: u64, controller: u16, zone: Zone) -> PermanentSnapshotKey {
        PermanentSnapshotKey {
            object: obj(id, 1),
            controller: SeatId(controller),
            zone,
        }
    }

    fn dual_tier_spacecraft_spec() -> StationSpec {
        StationSpec {
            spec_id: "spacecraft.dual_tier.test".to_string(),
            kind: StationKind::CreatureSpacecraft,
            expected_printed_pt: Some((5, 6)),
            tiers: vec![
                StationTier {
                    minimum: 2,
                    power: None,
                    toughness: None,
                    keywords: vec![Keyword::Vigilance],
                    ability_keys: vec!["station.tier1.anthem".to_string()],
                },
                StationTier {
                    minimum: 8,
                    power: Some(5),
                    toughness: Some(6),
                    keywords: vec![Keyword::Flying, Keyword::Lifelink],
                    ability_keys: vec!["station.tier2.attack_trigger".to_string()],
                },
            ],
        }
    }

    fn sample_leveler_spec() -> LevelerSpec {
        LevelerSpec {
            spec_id: "leveler.sample.test".to_string(),
            level_up_cost: "{1}{U}".to_string(),
            base_max_level: 1,
            base_power: 1,
            base_toughness: 1,
            base_keywords: vec![Keyword::Defender],
            base_ability_keys: vec!["leveler.base.wall".to_string()],
            bands: vec![
                LevelerBand {
                    min_level: 2,
                    max_level: Some(4),
                    power: 3,
                    toughness: 3,
                    keywords: vec![Keyword::Flying],
                    ability_keys: vec!["leveler.mid.loot".to_string()],
                },
                LevelerBand {
                    min_level: 5,
                    max_level: None,
                    power: 6,
                    toughness: 6,
                    keywords: vec![Keyword::Flying, Keyword::Hexproof],
                    ability_keys: vec!["leveler.top.draw_two".to_string()],
                },
            ],
        }
    }

    fn sample_class_spec() -> ClassSpec {
        ClassSpec {
            spec_id: "class.sample.test".to_string(),
            levels: vec![
                ClassLevelDef {
                    level: 1,
                    activation_cost: None,
                    keywords: vec![],
                    ability_keys: vec!["class.l1.static".to_string()],
                    on_become_level_trigger: None,
                },
                ClassLevelDef {
                    level: 2,
                    activation_cost: Some("{2}{G}".to_string()),
                    keywords: vec![Keyword::Trample],
                    ability_keys: vec!["class.l2.ramp".to_string()],
                    on_become_level_trigger: Some("class.l2.enter_trigger".to_string()),
                },
                ClassLevelDef {
                    level: 3,
                    activation_cost: Some("{4}{G}".to_string()),
                    keywords: vec![Keyword::Haste],
                    ability_keys: vec!["class.l3.finisher".to_string()],
                    on_become_level_trigger: Some("class.l3.enter_trigger".to_string()),
                },
            ],
        }
    }

    fn sample_case_spec() -> CaseSpec {
        CaseSpec {
            spec_id: "case.sample.test".to_string(),
            solve_condition: CaseSolveCondition::All(vec![
                CaseSolveCondition::AtLeastCreaturesControlled { min: 3 },
                CaseSolveCondition::Any(vec![
                    CaseSolveCondition::AtLeastTotalCreaturePower { min: 8 },
                    CaseSolveCondition::ExactCardsInHand { count: 0 },
                ]),
            ]),
            base_keywords: vec![],
            base_ability_keys: vec!["case.base.etb_draw".to_string()],
            solved_keywords: vec![Keyword::Indestructible],
            solved_ability_keys: vec!["case.solved.combat_buff".to_string()],
        }
    }

    #[test]
    fn t01_station_power_clamping_and_sorcery_legality() {
        let spec = dual_tier_spacecraft_spec();
        let src_key = key(10, 0, Zone::Battlefield);
        let mut st = StationState::new(src_key);

        let neg_power = StationTapCandidate {
            object: obj(11, 1),
            controller: SeatId(0),
            zone: Zone::Battlefield,
            is_creature: true,
            is_tapped: false,
            power: -3,
        };
        let r0 = st.activate(&spec, SorceryTiming::legal_now(), neg_power).unwrap();
        assert_eq!(r0.added_counters, 0);
        assert_eq!(st.charge_counters, 0);

        let zero_power = StationTapCandidate {
            power: 0,
            ..neg_power
        };
        let r1 = st.activate(&spec, SorceryTiming::legal_now(), zero_power).unwrap();
        assert_eq!(r1.added_counters, 0);
        assert_eq!(st.charge_counters, 0);

        let valid = StationTapCandidate {
            power: 4,
            ..neg_power
        };
        let r2 = st.activate(&spec, SorceryTiming::legal_now(), valid).unwrap();
        assert_eq!(r2.added_counters, 4);
        assert_eq!(st.charge_counters, 4);

        // Undo restores prior exact charge count.
        st.restore(r2).unwrap();
        assert_eq!(st.charge_counters, 0);

        // Illegal timing & candidate rejections.
        assert!(matches!(
            st.activate(
                &spec,
                SorceryTiming {
                    is_active_player: true,
                    is_main_phase: true,
                    stack_is_empty: false,
                },
                valid,
            ),
            Err(W8RtImpl02Error::SorceryTimingRequired { .. })
        ));
        assert!(matches!(
            st.activate(
                &spec,
                SorceryTiming::legal_now(),
                StationTapCandidate {
                    object: src_key.object,
                    ..valid
                },
            ),
            Err(W8RtImpl02Error::StationInvalidTapCandidate { .. })
        ));
        assert!(matches!(
            st.activate(
                &spec,
                SorceryTiming::legal_now(),
                StationTapCandidate {
                    is_tapped: true,
                    ..valid
                },
            ),
            Err(W8RtImpl02Error::StationInvalidTapCandidate { .. })
        ));
        assert!(matches!(
            st.activate(
                &spec,
                SorceryTiming::legal_now(),
                StationTapCandidate {
                    controller: SeatId(1),
                    ..valid
                },
            ),
            Err(W8RtImpl02Error::StationInvalidTapCandidate { .. })
        ));
        assert!(matches!(
            st.activate(
                &spec,
                SorceryTiming::legal_now(),
                StationTapCandidate {
                    is_creature: false,
                    ..valid
                },
            ),
            Err(W8RtImpl02Error::StationInvalidTapCandidate { .. })
        ));
    }

    #[test]
    fn t02_station_dual_tier_thresholds_and_counter_loss() {
        let spec = dual_tier_spacecraft_spec();
        let mut st = StationState::new(key(20, 0, Zone::Battlefield));

        let eval0 = st.evaluate(&spec).unwrap();
        assert!(!eval0.granted_types.contains(&CardType::Creature));
        assert_eq!(eval0.base_pt, None);
        assert!(eval0.granted_keywords.is_empty());

        let tap_3 = StationTapCandidate {
            object: obj(21, 1),
            controller: SeatId(0),
            zone: Zone::Battlefield,
            is_creature: true,
            is_tapped: false,
            power: 3,
        };
        st.activate(&spec, SorceryTiming::legal_now(), tap_3).unwrap();
        let eval1 = st.evaluate(&spec).unwrap();
        assert!(eval1.granted_types.contains(&CardType::Artifact));
        assert!(!eval1.granted_types.contains(&CardType::Creature));
        assert_eq!(eval1.base_pt, None);
        assert!(eval1.granted_keywords.contains(&Keyword::Vigilance));
        assert!(eval1.unlocked_abilities.contains("station.tier1.anthem"));

        let tap_5 = StationTapCandidate { power: 5, ..tap_3 };
        st.activate(&spec, SorceryTiming::legal_now(), tap_5).unwrap();
        assert_eq!(st.charge_counters, 8);
        let eval2 = st.evaluate(&spec).unwrap();
        assert!(eval2.granted_types.contains(&CardType::Creature));
        assert_eq!(eval2.base_pt, Some((5, 6)));
        assert!(eval2.granted_keywords.contains(&Keyword::Vigilance));
        assert!(eval2.granted_keywords.contains(&Keyword::Flying));
        assert!(eval2.granted_keywords.contains(&Keyword::Lifelink));
        assert!(eval2.unlocked_abilities.contains("station.tier2.attack_trigger"));

        // Losing 3 charge counters drops back to tier 1 (no longer a creature).
        st.remove_charge_counters(3).unwrap();
        let eval3 = st.evaluate(&spec).unwrap();
        assert!(!eval3.granted_types.contains(&CardType::Creature));
        assert_eq!(eval3.base_pt, None);
        assert!(eval3.unlocked_abilities.contains("station.tier1.anthem"));
        assert!(!eval3.unlocked_abilities.contains("station.tier2.attack_trigger"));
    }

    #[test]
    fn t03_station_non_creature_spacecraft_and_planet_invariants() {
        let bad_planet = StationSpec {
            spec_id: "planet.bad".to_string(),
            kind: StationKind::Planet,
            expected_printed_pt: None,
            tiers: vec![StationTier {
                minimum: 8,
                power: Some(4),
                toughness: Some(4),
                keywords: vec![],
                ability_keys: vec!["planet.mana".to_string()],
            }],
        };
        assert!(matches!(
            bad_planet.validate(),
            Err(W8RtImpl02Error::StationPlanetCannotHavePt { minimum: 8 })
        ));

        let bad_non_creature = StationSpec {
            spec_id: "spacecraft.non_creature.bad".to_string(),
            kind: StationKind::NonCreatureSpacecraft,
            expected_printed_pt: None,
            tiers: vec![StationTier {
                minimum: 12,
                power: Some(3),
                toughness: Some(3),
                keywords: vec![Keyword::Flying],
                ability_keys: vec!["nc.ability".to_string()],
            }],
        };
        assert!(matches!(
            bad_non_creature.validate(),
            Err(W8RtImpl02Error::StationNonCreatureSpacecraftCannotHavePt { minimum: 12 })
        ));

        let valid_non_creature = StationSpec {
            spec_id: "spacecraft.non_creature.ok".to_string(),
            kind: StationKind::NonCreatureSpacecraft,
            expected_printed_pt: None,
            tiers: vec![StationTier {
                minimum: 12,
                power: None,
                toughness: None,
                keywords: vec![Keyword::Indestructible],
                ability_keys: vec!["nc.tap_for_mana".to_string()],
            }],
        };
        let mut st = StationState::new(key(30, 0, Zone::Battlefield));
        let tap_12 = StationTapCandidate {
            object: obj(31, 1),
            controller: SeatId(0),
            zone: Zone::Battlefield,
            is_creature: true,
            is_tapped: false,
            power: 12,
        };
        st.activate(&valid_non_creature, SorceryTiming::legal_now(), tap_12).unwrap();
        let eval = st.evaluate(&valid_non_creature).unwrap();
        assert!(eval.granted_types.contains(&CardType::Artifact));
        assert!(!eval.granted_types.contains(&CardType::Creature));
        assert_eq!(eval.base_pt, None);
        assert!(eval.granted_keywords.contains(&Keyword::Indestructible));
        assert!(eval.unlocked_abilities.contains("nc.tap_for_mana"));
    }

    #[test]
    fn t04_station_spec_validation_and_snapshot_roundtrip() {
        let mut bad_order = dual_tier_spacecraft_spec();
        bad_order.tiers[1].minimum = 2;
        assert!(matches!(
            bad_order.validate(),
            Err(W8RtImpl02Error::StationThresholdNotIncreasing { .. })
        ));

        let mut incomplete_pt = dual_tier_spacecraft_spec();
        incomplete_pt.tiers[0].power = Some(2);
        assert!(matches!(
            incomplete_pt.validate(),
            Err(W8RtImpl02Error::StationIncompletePtPair { minimum: 2 })
        ));

        let mut pt_mismatch = dual_tier_spacecraft_spec();
        pt_mismatch.tiers[1].power = Some(7);
        assert!(matches!(
            pt_mismatch.validate(),
            Err(W8RtImpl02Error::StationPrintedPtMismatch { .. })
        ));

        let spec = dual_tier_spacecraft_spec();
        let mut st = StationState::new(key(40, 0, Zone::Battlefield));
        st.charge_counters = 9;
        let snap = st.to_snapshot(&spec).unwrap();
        let json = serde_json::to_string(&snap).unwrap();
        let parsed: StationStateSnapshot = serde_json::from_str(&json).unwrap();
        let restored = StationState::from_snapshot(&spec, parsed).unwrap();
        assert_eq!(restored, st);

        let mut off_bf = snap;
        off_bf.key.zone = Zone::Graveyard;
        assert!(matches!(
            StationState::from_snapshot(&spec, off_bf),
            Err(W8RtImpl02Error::OffBattlefieldStateNotReset { .. })
        ));
    }

    #[test]
    fn t05_leveler_band_transitions_replace_stats_and_keywords() {
        let spec = sample_leveler_spec();
        let mut st = LevelerState::new(key(50, 0, Zone::Battlefield));

        let e0 = st.evaluate(&spec).unwrap();
        assert_eq!(e0.base_pt, Some((1, 1)));
        assert!(e0.granted_keywords.contains(&Keyword::Defender));
        assert!(e0.unlocked_abilities.contains("leveler.base.wall"));

        let r1 = st.activate_level_up(&spec, SorceryTiming::legal_now()).unwrap();
        assert_eq!(r1.new_band, LevelerActiveBand::Base);
        let r2 = st.activate_level_up(&spec, SorceryTiming::legal_now()).unwrap();
        assert_eq!(r2.previous_band, LevelerActiveBand::Base);
        assert_eq!(r2.new_band, LevelerActiveBand::Band(0));

        // Band 0 replaces base P/T, keywords, and abilities (non-cumulative).
        let e1 = st.evaluate(&spec).unwrap();
        assert_eq!(e1.base_pt, Some((3, 3)));
        assert!(!e1.granted_keywords.contains(&Keyword::Defender));
        assert!(e1.granted_keywords.contains(&Keyword::Flying));
        assert!(!e1.unlocked_abilities.contains("leveler.base.wall"));
        assert!(e1.unlocked_abilities.contains("leveler.mid.loot"));

        // Proliferate / counter add up to band 1 (5+).
        let r3 = st.adjust_level_counters(&spec, 3).unwrap();
        assert_eq!(st.level_counters, 5);
        assert_eq!(r3.new_band, LevelerActiveBand::Band(1));
        let e2 = st.evaluate(&spec).unwrap();
        assert_eq!(e2.base_pt, Some((6, 6)));
        assert!(e2.granted_keywords.contains(&Keyword::Hexproof));
        assert!(!e2.unlocked_abilities.contains("leveler.mid.loot"));
        assert!(e2.unlocked_abilities.contains("leveler.top.draw_two"));

        // Undo restores band 0 and counter count 2.
        st.restore(r3).unwrap();
        assert_eq!(st.level_counters, 2);
        assert_eq!(st.evaluate(&spec).unwrap().base_pt, Some((3, 3)));

        // Counter removal past 0 clamps safely to 0.
        st.adjust_level_counters(&spec, -99).unwrap();
        assert_eq!(st.level_counters, 0);
        assert_eq!(st.evaluate(&spec).unwrap().base_pt, Some((1, 1)));
    }

    #[test]
    fn t06_leveler_spec_validation_and_snapshot_roundtrip() {
        let mut gap = sample_leveler_spec();
        gap.bands[0].min_level = 3;
        assert!(matches!(
            gap.validate(),
            Err(W8RtImpl02Error::LevelerBandGapOrOverlap { .. })
        ));

        let mut interior_unbounded = sample_leveler_spec();
        interior_unbounded.bands[0].max_level = None;
        assert!(matches!(
            interior_unbounded.validate(),
            Err(W8RtImpl02Error::LevelerInteriorBandUnbounded { band_index: 0 })
        ));

        let mut final_bounded = sample_leveler_spec();
        final_bounded.bands[1].max_level = Some(9);
        assert!(matches!(
            final_bounded.validate(),
            Err(W8RtImpl02Error::LevelerFinalBandMustBeUnbounded { band_index: 1, found_max: 9 })
        ));

        let spec = sample_leveler_spec();
        let mut st = LevelerState::new(key(60, 0, Zone::Battlefield));
        st.adjust_level_counters(&spec, 4).unwrap();
        let snap = st.to_snapshot(&spec).unwrap();
        let parsed: LevelerStateSnapshot =
            serde_json::from_str(&serde_json::to_string(&snap).unwrap()).unwrap();
        assert_eq!(LevelerState::from_snapshot(&spec, parsed).unwrap(), st);

        st.reset_for_zone_change(obj(60, 2), Zone::Exile);
        assert_eq!(st.level_counters, 0);
        assert_eq!(st.key.zone, Zone::Exile);
    }

    #[test]
    fn t07_class_level_1_to_3_cumulative_unlocks_and_sequential_gate() {
        let spec = sample_class_spec();
        let mut st = ClassState::new(key(70, 0, Zone::Battlefield));
        assert_eq!(st.current_level, 1);

        // Cannot skip level 1 -> 3 or re-buy level 1.
        assert!(matches!(
            st.advance_to_level(&spec, 3, SorceryTiming::legal_now()),
            Err(W8RtImpl02Error::ClassInvalidTargetLevel {
                current_level: 1,
                target_level: 3
            })
        ));
        assert!(matches!(
            st.advance_to_level(&spec, 1, SorceryTiming::legal_now()),
            Err(W8RtImpl02Error::ClassInvalidTargetLevel {
                current_level: 1,
                target_level: 1
            })
        ));

        let r2 = st
            .advance_to_level(&spec, 2, SorceryTiming::legal_now())
            .unwrap();
        assert_eq!(
            r2.triggered_become_level_key.as_deref(),
            Some("class.l2.enter_trigger")
        );
        let e2 = st.evaluate(&spec).unwrap();
        assert!(e2.granted_keywords.contains(&Keyword::Trample));
        assert!(e2.unlocked_abilities.contains("class.l1.static"));
        assert!(e2.unlocked_abilities.contains("class.l2.ramp"));
        assert!(!e2.unlocked_abilities.contains("class.l3.finisher"));

        let r3 = st
            .advance_to_level(&spec, 3, SorceryTiming::legal_now())
            .unwrap();
        assert_eq!(
            r3.triggered_become_level_key.as_deref(),
            Some("class.l3.enter_trigger")
        );
        let e3 = st.evaluate(&spec).unwrap();
        assert!(e3.granted_keywords.contains(&Keyword::Trample));
        assert!(e3.granted_keywords.contains(&Keyword::Haste));
        assert!(e3.unlocked_abilities.contains("class.l1.static"));
        assert!(e3.unlocked_abilities.contains("class.l2.ramp"));
        assert!(e3.unlocked_abilities.contains("class.l3.finisher"));

        // Rollback restores level 2 and removes level 3 unlock.
        st.restore(r3).unwrap();
        assert_eq!(st.current_level, 2);
        assert!(!st.evaluate(&spec).unwrap().unlocked_abilities.contains("class.l3.finisher"));
    }

    #[test]
    fn t08_class_spec_validation_zone_reset_and_snapshot_roundtrip() {
        let mut bad_l1_cost = sample_class_spec();
        bad_l1_cost.levels[0].activation_cost = Some("{1}".to_string());
        assert!(matches!(
            bad_l1_cost.validate(),
            Err(W8RtImpl02Error::ClassLevel1MustHaveNoCost)
        ));

        let mut missing_l2_cost = sample_class_spec();
        missing_l2_cost.levels[1].activation_cost = None;
        assert!(matches!(
            missing_l2_cost.validate(),
            Err(W8RtImpl02Error::ClassLevelMissingCost { level: 2 })
        ));

        let mut bad_seq = sample_class_spec();
        bad_seq.levels[1].level = 3;
        assert!(matches!(
            bad_seq.validate(),
            Err(W8RtImpl02Error::ClassInvalidLevelSequence { .. })
        ));

        let spec = sample_class_spec();
        let mut st = ClassState::new(key(80, 0, Zone::Battlefield));
        st.advance_to_level(&spec, 2, SorceryTiming::legal_now()).unwrap();
        let snap = st.to_snapshot(&spec).unwrap();
        let parsed: ClassStateSnapshot =
            serde_json::from_str(&serde_json::to_string(&snap).unwrap()).unwrap();
        assert_eq!(ClassState::from_snapshot(&spec, parsed).unwrap(), st);

        let mut bad_off_bf = snap;
        bad_off_bf.key.zone = Zone::Graveyard;
        assert!(matches!(
            ClassState::from_snapshot(&spec, bad_off_bf),
            Err(W8RtImpl02Error::OffBattlefieldStateNotReset { .. })
        ));

        st.reset_for_zone_change(obj(80, 2), Zone::Hand);
        assert_eq!(st.current_level, 1);
    }

    #[test]
    fn t09_case_end_step_intervening_if_trigger_and_fizzle() {
        let spec = sample_case_spec();
        let mut st = CaseState::new(key(90, 0, Zone::Battlefield));

        let met_facts = CaseTurnFacts {
            is_controller_end_step: true,
            creatures_controlled: 3,
            total_creature_power: 9,
            cards_in_hand: 4,
            ..CaseTurnFacts::default()
        };
        let opponent_end_step = CaseTurnFacts {
            is_controller_end_step: false,
            ..met_facts
        };
        assert!(!st.check_end_step_trigger(&spec, &opponent_end_step).unwrap());
        assert!(st.check_end_step_trigger(&spec, &met_facts).unwrap());

        // Condition becomes false before resolution -> intervening-if fizzles.
        let lost_power = CaseTurnFacts {
            total_creature_power: 5,
            cards_in_hand: 2,
            ..met_facts
        };
        assert_eq!(
            st.resolve_end_step_solve(&spec, &lost_power).unwrap(),
            CaseSolveOutcome::FizzledInterveningIf
        );
        assert!(!st.is_solved);

        // Condition holds through resolution via empty-hand OR branch -> solves.
        let empty_hand_branch = CaseTurnFacts {
            total_creature_power: 5,
            cards_in_hand: 0,
            ..met_facts
        };
        let outcome = st.resolve_end_step_solve(&spec, &empty_hand_branch).unwrap();
        assert!(matches!(outcome, CaseSolveOutcome::Solved(_)));
        assert!(st.is_solved);

        let eval = st.evaluate(&spec).unwrap();
        assert!(eval.granted_keywords.contains(&Keyword::Indestructible));
        assert!(eval.unlocked_abilities.contains("case.solved.combat_buff"));

        // Remains solved even after condition stops being true, and does not re-trigger.
        assert!(!st.check_end_step_trigger(&spec, &lost_power).unwrap());
        assert_eq!(
            st.resolve_end_step_solve(&spec, &lost_power).unwrap(),
            CaseSolveOutcome::AlreadySolved
        );
    }

    #[test]
    fn t10_case_validation_and_unified_snapshot_roundtrip() {
        let too_deep = CaseSpec {
            spec_id: "case.too_deep".to_string(),
            solve_condition: CaseSolveCondition::All(vec![CaseSolveCondition::Any(vec![
                CaseSolveCondition::All(vec![CaseSolveCondition::Any(vec![
                    CaseSolveCondition::AtLeastLandsControlled { min: 5 },
                ])]),
            ])]),
            base_keywords: vec![],
            base_ability_keys: vec![],
            solved_keywords: vec![],
            solved_ability_keys: vec![],
        };
        assert!(matches!(
            too_deep.validate(),
            Err(W8RtImpl02Error::CaseConditionDepthExceeded { depth: 5, max_depth: 4 })
        ));

        let empty_all = CaseSpec {
            solve_condition: CaseSolveCondition::All(vec![]),
            ..too_deep.clone()
        };
        assert!(matches!(
            empty_all.validate(),
            Err(W8RtImpl02Error::CaseEmptyConditionCombinator { combinator: "all" })
        ));

        let zero_min = CaseSpec {
            solve_condition: CaseSolveCondition::AtLeastManaSpentThisTurn { min: 0 },
            ..too_deep
        };
        assert!(matches!(
            zero_min.validate(),
            Err(W8RtImpl02Error::CaseConditionZeroMinimum { .. })
        ));

        // Unified envelope JSON round-trip across all 4 families.
        let s_spec = dual_tier_spacecraft_spec();
        let l_spec = sample_leveler_spec();
        let c_spec = sample_class_spec();
        let k_spec = sample_case_spec();

        let envelopes = vec![
            SpecialPermanentSnapshot::Station(
                StationState::new(key(1, 0, Zone::Battlefield))
                    .to_snapshot(&s_spec)
                    .unwrap(),
            ),
            SpecialPermanentSnapshot::Leveler(
                LevelerState::new(key(2, 0, Zone::Battlefield))
                    .to_snapshot(&l_spec)
                    .unwrap(),
            ),
            SpecialPermanentSnapshot::Class(
                ClassState::new(key(3, 0, Zone::Battlefield))
                    .to_snapshot(&c_spec)
                    .unwrap(),
            ),
            SpecialPermanentSnapshot::Case(
                CaseState::new(key(4, 0, Zone::Battlefield))
                    .to_snapshot(&k_spec)
                    .unwrap(),
            ),
        ];

        for env in envelopes {
            let raw = env.to_json().unwrap();
            let decoded = SpecialPermanentSnapshot::from_json(&raw).unwrap();
            assert_eq!(decoded, env);
        }

        // Zone reset clears Case solved status.
        let mut case_st = CaseState {
            key: key(99, 0, Zone::Battlefield),
            is_solved: true,
        };
        case_st.reset_for_zone_change(obj(99, 2), Zone::Graveyard);
        assert!(!case_st.is_solved);
        assert_eq!(case_st.key.zone, Zone::Graveyard);
    }
}
