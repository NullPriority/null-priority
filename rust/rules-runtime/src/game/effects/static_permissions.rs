//! Closed runtime evaluation helpers for static `action.permission` rules
//! observed in `np_project_v6_wave5/results.jsonl`:
//!
//! - `permission.action.library-top-visibility.v1` (67 cards / 68 occurrences):
//!   - `{ scope: "controller", visibility: "controller" }` (51 cards, private look)
//!   - `{ scope: "controller", visibility: "public" }` (13 cards, public reveal)
//!   - `{ scope: "all_players", visibility: "public" }` (4 cards, public reveal)
//! - `permission.action.additional-land-play.v1` (19 cards: 18× `amount: 1`, 1× `amount: 2`)
//!   and `permission.action.additional-land-play.all-players.v1` (3 cards: `amount: 1`)
//! - `permission.action.opening-hand-battlefield.v1` (19 cards, `requires_complete_card_program: true`)
//! - `permission.action.land-play-own-graveyard.v1` (8 cards, `permission: "land_play_from_own_graveyard"`)
//!
//! This module is intentionally standalone (no edits to `effects.rs`, `state.rs`,
//! `lowering/`, or `view/`). Callers supply the active [`StaticPermissionSource`]
//! records derived from live objects so lowering and projection can wire in
//! cleanly in a single follow-up commit.

use serde::{Deserialize, Serialize};

use super::invalid_artifact;
use crate::game::artifacts::{CardType, Catalog};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, Viewer};

pub const HANDLER_LIBRARY_TOP_VISIBILITY: &str = "permission.action.library-top-visibility.v1";
pub const HANDLER_ADDITIONAL_LAND_PLAY: &str = "permission.action.additional-land-play.v1";
pub const HANDLER_ADDITIONAL_LAND_PLAY_ALL_PLAYERS: &str =
    "permission.action.additional-land-play.all-players.v1";
pub const HANDLER_OPENING_HAND_BATTLEFIELD: &str = "permission.action.opening-hand-battlefield.v1";
pub const HANDLER_LAND_PLAY_OWN_GRAVEYARD: &str = "permission.action.land-play-own-graveyard.v1";
pub const HANDLER_HAND_VISIBILITY_V1: &str = "permission.action.hand-visibility.v1";
pub const HANDLER_LIBRARY_SEARCH_RULE_V1: &str = "permission.action.library-search-rule.v1";
pub const HANDLER_EQUIP_INSTANT_V1: &str = "permission.action.equip-instant.v1";
pub const HANDLER_DOUBLE_TAP_MANA_V1: &str = "permission.action.double-tap-mana.v1";
pub const HANDLER_TRIPLE_TAP_MANA_V1: &str = "permission.action.triple-tap-mana.v1";
pub const HANDLER_TRIPLE_BASIC_LAND_TAP_MANA_V1: &str =
    "permission.action.triple-basic-land-tap-mana.v1";
pub const HANDLER_MANA_ANY_COLOR_V1: &str = "permission.action.mana-any-color.v1";
pub const HANDLER_MANA_ANY_TYPE_CREATURE_V1: &str = "permission.action.mana-any-type-creature.v1";
pub const HANDLER_MANA_WHITE_AS_RED_V1: &str = "permission.action.mana-white-as-red.v1";

/// Which players' libraries are affected by a static `library-top-visibility` rule.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LibraryTopScope {
    Controller,
    AllPlayers,
}

/// Who may see the top card of an affected library.
///
/// `Controller` is strictly private (look-at-top): opponents and spectators must
/// never observe the top card occurrence through this permission.
/// `Public` reveals the top card to every viewer (seats and spectators).
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LibraryTopVisibility {
    Controller,
    Public,
}

/// Which players receive additional land plays from a static land-play permission.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LandPlayScope {
    Controller,
    AllPlayers,
}

/// Which players' hands are revealed by `permission.action.hand-visibility.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum HandVisibilityScope {
    AllPlayers,
    SourceOpponents,
}

/// Restriction mode for `permission.action.library-search-rule.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LibrarySearchRuleMode {
    Prohibit,
    ProhibitControllerEffect,
    Top,
}

/// Player scope for `permission.action.library-search-rule.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LibrarySearchPlayerScope {
    All,
    Opponents,
}

/// Mana spending equivalence granted by `static-mana-spending-v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum StaticManaSpendingMode {
    AnyColor,
    AnyTypeCreature,
    WhiteAsRed,
}

/// Struct wrapper for `StaticActionPermission::StaticManaSpending` so internal
/// serde tagging (`#[serde(tag = "kind")]`) stays flat and valid JSON.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StaticManaSpendingSpec {
    pub mode: StaticManaSpendingMode,
}

impl StaticManaSpendingSpec {
    pub const fn requires_v6(self) -> bool {
        true
    }
}

/// Effective outcome when evaluating active `FixedLibrarySearchRule` sources.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum LibrarySearchDecision {
    Allowed,
    Prohibited,
    TopOnly { count: u32 },
}

/// Closed typed representation of the static `action.permission` families.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum StaticActionPermission {
    /// `permission.action.library-top-visibility.v1`
    LibraryTopVisibility {
        scope: LibraryTopScope,
        visibility: LibraryTopVisibility,
    },
    /// Private look at the controller's top card and ordinary play of their top land.
    LookAndPlayOwnLibraryTopLands,
    /// The printed land may be played after its authenticated discard this turn.
    MayhemOwnLand,
    /// `permission.action.additional-land-play.v1` and `.all-players.v1`
    AdditionalLandPlay {
        scope: LandPlayScope,
        amount: u32,
    },
    /// `permission.action.opening-hand-battlefield.v1` (CR 103.6 Leylines)
    OpeningHandBattlefield {
        requires_complete_card_program: bool,
    },
    /// `permission.action.land-play-own-graveyard.v1` (Crucible of Worlds, etc.)
    LandPlayOwnGraveyard,
    /// `permission.action.hand-visibility.v1` (*Revelation*, *Wandering Eye*, etc.; 4 cards)
    PublicHandVisibility {
        scope: HandVisibilityScope,
    },
    /// `permission.action.library-search-rule.v1` (*Mindlock Orb*, *Aven Mindcensor*, etc.; 3 cards)
    FixedLibrarySearchRule {
        requires_complete_card_program: bool,
        mode: LibrarySearchRuleMode,
        player_scope: LibrarySearchPlayerScope,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        top_count: Option<u32>,
    },
    /// `permission.action.equip-instant.v1` (*Leonin Shikari*; 1 card)
    ActivateEquipAtInstant,
    /// `tap-for-mana-production-multiplier-v1` (*Mana Reflection*, *Nyxbloom Ancient*, *Virtue of Strength*; 3 cards)
    TapManaMultiplier {
        multiplier: u32,
        basic_lands_only: bool,
    },
    /// `static-mana-spending-v1` (*Chromatic Orrery*, *Vizier of the Menagerie*, *Sunglasses of Urza*; 3 cards)
    StaticManaSpending(StaticManaSpendingSpec),
}

impl StaticActionPermission {
    pub const fn requires_v6(self) -> bool {
        true
    }
}

/// One static permission bound to its live source occurrence and controller.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StaticPermissionSource {
    pub source: ObjectRef,
    pub controller: SeatId,
    pub permission: StaticActionPermission,
}

/// Validate that a [`StaticActionPermission`] matches the closed wave5 corpus shapes.
pub fn validate_static_permission(permission: StaticActionPermission) -> Result<(), Error> {
    match permission {
        StaticActionPermission::LibraryTopVisibility {
            scope: LibraryTopScope::AllPlayers,
            visibility: LibraryTopVisibility::Controller,
        } => Err(invalid_artifact(
            "library-top-visibility with scope=all_players and visibility=controller is not admitted",
        )),
        StaticActionPermission::LibraryTopVisibility { .. }
        | StaticActionPermission::LookAndPlayOwnLibraryTopLands
        | StaticActionPermission::MayhemOwnLand => Ok(()),
        StaticActionPermission::AdditionalLandPlay { amount: 0, .. } => Err(invalid_artifact(
            "additional-land-play requires a positive amount",
        )),
        StaticActionPermission::AdditionalLandPlay { .. } => Ok(()),
        StaticActionPermission::OpeningHandBattlefield {
            requires_complete_card_program: false,
        } => Err(invalid_artifact(
            "opening-hand-battlefield requires requires_complete_card_program=true",
        )),
        StaticActionPermission::OpeningHandBattlefield {
            requires_complete_card_program: true,
        } => Ok(()),
        StaticActionPermission::LandPlayOwnGraveyard => Ok(()),
        StaticActionPermission::PublicHandVisibility { .. } => Ok(()),
        StaticActionPermission::FixedLibrarySearchRule {
            requires_complete_card_program: false,
            ..
        } => Err(invalid_artifact(
            "library-search-rule requires requires_complete_card_program=true",
        )),
        StaticActionPermission::FixedLibrarySearchRule {
            requires_complete_card_program: true,
            mode,
            player_scope,
            top_count,
        } => match mode {
            LibrarySearchRuleMode::Prohibit => {
                if top_count.is_some() {
                    return Err(invalid_artifact(
                        "library-search-rule prohibit mode requires top_count=null",
                    ));
                }
                Ok(())
            }
            LibrarySearchRuleMode::ProhibitControllerEffect => {
                if player_scope != LibrarySearchPlayerScope::Opponents {
                    return Err(invalid_artifact(
                        "library-search-rule prohibit_controller_effect mode requires player_scope=opponents",
                    ));
                }
                if top_count.is_some() {
                    return Err(invalid_artifact(
                        "library-search-rule prohibit_controller_effect mode requires top_count=null",
                    ));
                }
                Ok(())
            }
            LibrarySearchRuleMode::Top => {
                if player_scope != LibrarySearchPlayerScope::Opponents {
                    return Err(invalid_artifact(
                        "library-search-rule top mode requires player_scope=opponents",
                    ));
                }
                if !top_count.is_some_and(|n| n > 0) {
                    return Err(invalid_artifact(
                        "library-search-rule top mode requires a positive top_count",
                    ));
                }
                Ok(())
            }
        },
        StaticActionPermission::ActivateEquipAtInstant => Ok(()),
        StaticActionPermission::TapManaMultiplier {
            multiplier,
            basic_lands_only,
        } => match (multiplier, basic_lands_only) {
            (2, false) | (3, false) | (3, true) => Ok(()),
            _ => Err(invalid_artifact(
                "unsupported tap-mana multiplier shape (expected 2x all, 3x all, or 3x basic lands)",
            )),
        },
        StaticActionPermission::StaticManaSpending(_) => Ok(()),
    }
}

/// Returns `true` when `entry.source` is a live, face-up, phased-in permanent on
/// the battlefield currently controlled by the live seat `entry.controller`.
pub fn is_active_battlefield_source(state: &State, entry: &StaticPermissionSource) -> bool {
    if !state
        .player(entry.controller)
        .is_ok_and(|player| player.in_game)
    {
        return false;
    }
    let Ok(card) = state.object(entry.source) else {
        return false;
    };
    card.zone == Zone::Battlefield
        && card.controller == entry.controller
        && !card.phased_out
        && !card.face_down
}

// ---------------------------------------------------------------------------
// 1. library_top_visibility (look-at-top vs reveal-top with strict privacy)
// ---------------------------------------------------------------------------

/// This permission follows the actual discard arrival. Timing and land-play
/// limits are still checked by the ordinary land entry owners.
pub(crate) fn may_play_own_discarded_land(
    state: &State, printed: &crate::game::artifacts::CardDefinition,
    actor: SeatId, source: ObjectRef,
) -> bool {
    use crate::game::artifacts::AbilityKind;
    printed.has_type(crate::game::artifacts::CardType::Land)
        && printed.abilities.iter().any(|ability| matches!(ability.kind,
            AbilityKind::StaticActionPermission { permission: StaticActionPermission::MayhemOwnLand }))
        && crate::game::events::is_current_turn_discard_arrival(state, actor, source)
}

/// Returns `true` iff `viewer` is authorized by an active battlefield
/// `LibraryTopVisibility` source to see the exact top card of `library_owner`'s library.
///
/// Hidden-info invariant:
/// - `visibility: Controller` authorizes ONLY `Viewer::Seat(entry.controller)` —
///   never opponents, never `Viewer::Spectator`.
/// - `visibility: Public` authorizes every viewer (seats and spectators).
/// - Invalid combinations (e.g. `AllPlayers` + `Controller`) fail closed.
pub fn can_viewer_see_library_top(
    state: &State,
    viewer: Viewer,
    library_owner: SeatId,
    sources: &[StaticPermissionSource],
) -> bool {
    if !state.player(library_owner).is_ok_and(|p| p.in_game)
        || state.top_of_library(library_owner).is_none()
    {
        return false;
    }
    sources.iter().any(|entry| {
        if !is_active_battlefield_source(state, entry) {
            return false;
        }
        let (scope, visibility) = match entry.permission {
            StaticActionPermission::LibraryTopVisibility { scope, visibility } => (scope, visibility),
            StaticActionPermission::LookAndPlayOwnLibraryTopLands =>
                (LibraryTopScope::Controller, LibraryTopVisibility::Controller),
            _ => return false,
        };
        if validate_static_permission(entry.permission).is_err() {
            return false;
        }
        let scope_applies = match scope {
            LibraryTopScope::Controller => entry.controller == library_owner,
            LibraryTopScope::AllPlayers => true,
        };
        if !scope_applies {
            return false;
        }
        match visibility {
            LibraryTopVisibility::Controller => {
                matches!(viewer, Viewer::Seat(seat) if seat == entry.controller)
            }
            LibraryTopVisibility::Public => true,
        }
    })
}

/// Returns `true` iff `library_owner`'s top library card is publicly revealed
/// (i.e. visible even to `Viewer::Spectator`), as opposed to privately looked at.
pub fn is_library_top_public(
    state: &State,
    library_owner: SeatId,
    sources: &[StaticPermissionSource],
) -> bool {
    can_viewer_see_library_top(state, Viewer::Spectator, library_owner, sources)
}

/// Returns `Some(top_ref)` only when `viewer` is authorized to see the top card
/// of `library_owner`'s library via an active `LibraryTopVisibility` source.
pub fn visible_library_top_for_viewer(
    state: &State,
    viewer: Viewer,
    library_owner: SeatId,
    sources: &[StaticPermissionSource],
) -> Option<ObjectRef> {
    if can_viewer_see_library_top(state, viewer, library_owner, sources) {
        state.top_of_library(library_owner)
    } else {
        None
    }
}

/// Returns all `(library_owner, top_ref)` pairs currently visible to `viewer`,
/// sorted by `SeatId`.
pub fn visible_library_tops_for_viewer(
    state: &State,
    viewer: Viewer,
    sources: &[StaticPermissionSource],
) -> Vec<(SeatId, ObjectRef)> {
    let mut visible = Vec::new();
    for player in state.players() {
        if let Some(top) = visible_library_top_for_viewer(state, viewer, player.id, sources) {
            visible.push((player.id, top));
        }
    }
    visible.sort_by_key(|(seat, _)| *seat);
    visible
}

// ---------------------------------------------------------------------------
// 2. additional_land_play (controller-scoped and all-players)
// ---------------------------------------------------------------------------

/// Sums all additional land plays per turn granted to `seat` by active
/// battlefield `AdditionalLandPlay` sources.
pub fn additional_land_plays_for_player(
    state: &State,
    seat: SeatId,
    sources: &[StaticPermissionSource],
) -> Result<u32, Error> {
    if !state.player(seat).is_ok_and(|player| player.in_game) {
        return Ok(0);
    }
    let mut bonus: u32 = 0;
    for entry in sources {
        if !is_active_battlefield_source(state, entry) {
            continue;
        }
        let StaticActionPermission::AdditionalLandPlay { scope, amount } = entry.permission else {
            continue;
        };
        validate_static_permission(entry.permission)?;
        let applies = match scope {
            LandPlayScope::Controller => entry.controller == seat,
            LandPlayScope::AllPlayers => true,
        };
        if applies {
            bonus = bonus
                .checked_add(amount)
                .ok_or_else(|| invalid_artifact("additional land play allowance overflow"))?;
        }
    }
    Ok(bonus)
}

/// Computes `base_land_plays + additional_land_plays_for_player(state, seat, sources)`,
/// failing closed on overflow.
pub fn effective_land_plays_per_turn(
    state: &State,
    seat: SeatId,
    base_land_plays: u32,
    sources: &[StaticPermissionSource],
) -> Result<u32, Error> {
    let bonus = additional_land_plays_for_player(state, seat, sources)?;
    base_land_plays
        .checked_add(bonus)
        .ok_or_else(|| invalid_artifact("effective land play allowance overflow"))
}

// ---------------------------------------------------------------------------
// 3. opening_hand_battlefield (CR 103.6 Leylines)
// ---------------------------------------------------------------------------

/// Returns `true` iff `candidate` is eligible to begin the game on the
/// battlefield for `seat` under an `OpeningHandBattlefield` permission.
///
/// Enforces:
/// - `seat` is live and has not begun any turn (`turns_begun == 0`),
/// - `candidate` is owned by `seat` in `Zone::Hand`, physical, face-up, phased-in,
/// - `sources` contains a valid `OpeningHandBattlefield` entry for `candidate`
///   with `controller == seat`.
pub fn is_opening_hand_battlefield_eligible(
    state: &State,
    seat: SeatId,
    candidate: ObjectRef,
    sources: &[StaticPermissionSource],
) -> bool {
    let Ok(player) = state.player(seat) else {
        return false;
    };
    if !player.in_game || player.turns_begun != 0 {
        return false;
    }
    let Ok(card) = state.object(candidate) else {
        return false;
    };
    if card.zone != Zone::Hand
        || card.owner != seat
        || card.physical.is_none()
        || card.face_down
        || card.phased_out
    {
        return false;
    }
    sources.iter().any(|entry| {
        entry.source == candidate
            && entry.controller == seat
            && matches!(
                entry.permission,
                StaticActionPermission::OpeningHandBattlefield {
                    requires_complete_card_program: true,
                }
            )
    })
}

/// Lists all eligible opening-hand battlefield candidates for `seat`, sorted
/// by `ObjectRef`.
pub fn eligible_opening_hand_battlefield(
    state: &State,
    seat: SeatId,
    sources: &[StaticPermissionSource],
) -> Vec<ObjectRef> {
    let mut out = Vec::new();
    for entry in sources {
        if is_opening_hand_battlefield_eligible(state, seat, entry.source, sources) {
            out.push(entry.source);
        }
    }
    out.sort();
    out.dedup();
    out
}

/// Hidden-info-safe query for opening-hand battlefield candidates.
///
/// Before a player chooses to reveal and put an opening-hand card onto the
/// battlefield, only `Viewer::Seat(seat)` may observe its candidates. Opponents
/// and spectators always receive an empty list.
pub fn visible_opening_hand_candidates_for_viewer(
    state: &State,
    viewer: Viewer,
    seat: SeatId,
    sources: &[StaticPermissionSource],
) -> Vec<ObjectRef> {
    if !matches!(viewer, Viewer::Seat(v) if v == seat) {
        return Vec::new();
    }
    eligible_opening_hand_battlefield(state, seat, sources)
}

// ---------------------------------------------------------------------------
// 4. land_play_own_graveyard (Crucible of Worlds, Icetill Explorer, etc.)
// ---------------------------------------------------------------------------

/// Returns `true` iff `actor` controls an active battlefield permanent granting
/// `StaticActionPermission::LandPlayOwnGraveyard`.
pub fn has_land_play_own_graveyard_permission(
    state: &State,
    actor: SeatId,
    sources: &[StaticPermissionSource],
) -> bool {
    if !state.player(actor).is_ok_and(|player| player.in_game) {
        return false;
    }
    sources.iter().any(|entry| {
        is_active_battlefield_source(state, entry)
            && entry.controller == actor
            && matches!(
                entry.permission,
                StaticActionPermission::LandPlayOwnGraveyard
            )
    })
}

/// Returns `true` iff `candidate` is a live land card in `actor`'s own graveyard
/// and `actor` controls an active `LandPlayOwnGraveyard` source.
pub fn can_play_land_from_own_graveyard(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    candidate: ObjectRef,
    sources: &[StaticPermissionSource],
) -> bool {
    if !has_land_play_own_graveyard_permission(state, actor, sources) {
        return false;
    }
    let Ok(card) = state.object(candidate) else {
        return false;
    };
    if card.zone != Zone::Graveyard
        || card.owner != actor
        || card.physical.is_none()
        || card.face_down
        || card.phased_out
    {
        return false;
    }
    catalog
        .card(&card.definition)
        .is_some_and(|definition| definition.has_type(CardType::Land))
}

/// Lists all land occurrences in `actor`'s own graveyard currently playable via
/// an active `LandPlayOwnGraveyard` permission, sorted by `ObjectRef`.
pub fn graveyard_land_play_candidates(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    sources: &[StaticPermissionSource],
) -> Vec<ObjectRef> {
    if !has_land_play_own_graveyard_permission(state, actor, sources) {
        return Vec::new();
    }
    let mut out = Vec::new();
    for id in state.objects_in(actor, Zone::Graveyard) {
        let Some(card) = state.card(*id) else {
            continue;
        };
        let reference = card.reference();
        if can_play_land_from_own_graveyard(state, catalog, actor, reference, sources) {
            out.push(reference);
        }
    }
    out.sort();
    out.dedup();
    out
}

// ---------------------------------------------------------------------------
// 5. public_hand_visibility (Revelation, Wandering Eye, Telepathy, etc.)
// ---------------------------------------------------------------------------

/// Returns `true` iff `hand_owner`'s hand is publicly revealed to `viewer`
/// (seats and spectators alike) by an active battlefield `PublicHandVisibility` source.
///
/// A hand owner can always view their own hand regardless of this helper;
/// callers use this to grant visibility to opponents and spectators.
pub fn is_hand_publicly_visible_to_viewer(
    state: &State,
    viewer: Viewer,
    hand_owner: SeatId,
    sources: &[StaticPermissionSource],
) -> bool {
    if !state.player(hand_owner).is_ok_and(|player| player.in_game) {
        return false;
    }
    let _ = viewer;
    sources.iter().any(|entry| {
        if !is_active_battlefield_source(state, entry) {
            return false;
        }
        let StaticActionPermission::PublicHandVisibility { scope } = entry.permission else {
            return false;
        };
        match scope {
            HandVisibilityScope::AllPlayers => true,
            HandVisibilityScope::SourceOpponents => entry.controller != hand_owner,
        }
    })
}

// ---------------------------------------------------------------------------
// 6. fixed_library_search_rule (Mindlock Orb, Stranglehold, Aven Mindcensor)
// ---------------------------------------------------------------------------

/// Evaluates all active battlefield `FixedLibrarySearchRule` sources against a
/// library search by `searcher` caused by an effect controlled by `effect_controller`.
///
/// Precedence (fail-closed): `Prohibited` overrides `TopOnly`, and multiple
/// `TopOnly` rules compose by taking the minimum `count`.
pub fn evaluate_library_search_permission(
    state: &State,
    searcher: SeatId,
    effect_controller: SeatId,
    sources: &[StaticPermissionSource],
) -> LibrarySearchDecision {
    if !state.player(searcher).is_ok_and(|player| player.in_game) {
        return LibrarySearchDecision::Prohibited;
    }
    let mut top_limit: Option<u32> = None;
    for entry in sources {
        if !is_active_battlefield_source(state, entry) {
            continue;
        }
        let StaticActionPermission::FixedLibrarySearchRule {
            requires_complete_card_program,
            mode,
            player_scope,
            top_count,
        } = entry.permission
        else {
            continue;
        };
        if !requires_complete_card_program
            || validate_static_permission(entry.permission).is_err()
        {
            continue;
        }
        let searcher_matches = match player_scope {
            LibrarySearchPlayerScope::All => true,
            LibrarySearchPlayerScope::Opponents => entry.controller != searcher,
        };
        if !searcher_matches {
            continue;
        }
        match mode {
            LibrarySearchRuleMode::Prohibit => return LibrarySearchDecision::Prohibited,
            LibrarySearchRuleMode::ProhibitControllerEffect => {
                if effect_controller == entry.controller {
                    return LibrarySearchDecision::Prohibited;
                }
            }
            LibrarySearchRuleMode::Top => {
                if let Some(count) = top_count {
                    top_limit = Some(top_limit.map_or(count, |cur| cur.min(count)));
                }
            }
        }
    }
    match top_limit {
        Some(count) => LibrarySearchDecision::TopOnly { count },
        None => LibrarySearchDecision::Allowed,
    }
}

// ---------------------------------------------------------------------------
// 7. activate_equip_at_instant (Leonin Shikari)
// ---------------------------------------------------------------------------

/// Returns `true` iff `actor` controls an active battlefield permanent granting
/// `StaticActionPermission::ActivateEquipAtInstant`.
pub fn can_activate_equip_at_instant(
    state: &State,
    actor: SeatId,
    sources: &[StaticPermissionSource],
) -> bool {
    if !state.player(actor).is_ok_and(|player| player.in_game) {
        return false;
    }
    sources.iter().any(|entry| {
        is_active_battlefield_source(state, entry)
            && entry.controller == actor
            && matches!(
                entry.permission,
                StaticActionPermission::ActivateEquipAtInstant
            )
    })
}

// ---------------------------------------------------------------------------
// 8. tap_mana_multiplier (Mana Reflection, Nyxbloom Ancient, Virtue of Strength)
// ---------------------------------------------------------------------------

/// Computes the combined mana production multiplier for `actor` tapping a
/// permanent for mana (multiplicative across active sources per CR 106.12).
///
/// Fails closed on invalid specs or `u32` overflow.
pub fn effective_tap_mana_multiplier(
    state: &State,
    actor: SeatId,
    is_basic_land: bool,
    sources: &[StaticPermissionSource],
) -> Result<u32, Error> {
    if !state.player(actor).is_ok_and(|player| player.in_game) {
        return Ok(1);
    }
    let mut factor: u32 = 1;
    for entry in sources {
        if !is_active_battlefield_source(state, entry) || entry.controller != actor {
            continue;
        }
        let StaticActionPermission::TapManaMultiplier {
            multiplier,
            basic_lands_only,
        } = entry.permission
        else {
            continue;
        };
        validate_static_permission(entry.permission)?;
        if basic_lands_only && !is_basic_land {
            continue;
        }
        factor = factor
            .checked_mul(multiplier)
            .ok_or_else(|| invalid_artifact("tap mana multiplier overflow"))?;
    }
    Ok(factor)
}

// ---------------------------------------------------------------------------
// 9. static_mana_spending (Chromatic Orrery, Vizier of the Menagerie, Sunglasses of Urza)
// ---------------------------------------------------------------------------

/// Returns all distinct active [`StaticManaSpendingMode`]s granted to `actor`,
/// sorted deterministically.
pub fn static_mana_spending_modes(
    state: &State,
    actor: SeatId,
    sources: &[StaticPermissionSource],
) -> Vec<StaticManaSpendingMode> {
    if !state.player(actor).is_ok_and(|player| player.in_game) {
        return Vec::new();
    }
    let mut modes = Vec::new();
    for entry in sources {
        if !is_active_battlefield_source(state, entry) || entry.controller != actor {
            continue;
        }
        if let StaticActionPermission::StaticManaSpending(spec) = entry.permission {
            modes.push(spec.mode);
        }
    }
    modes.sort();
    modes.dedup();
    modes
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityKind, ActivationSpec, CardDefinition, CardProvenance, ManaColor, ManaCost,
        fixture_ability, fixture_catalog_v6,
    };
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    const P0: SeatId = SeatId(0);
    const P1: SeatId = SeatId(1);
    const PERM_DEF: &str = "90000000-0000-0000-0000-000000000001";
    const LAND_DEF: &str = "90000000-0000-0000-0000-000000000002";
    const SPELL_DEF: &str = "90000000-0000-0000-0000-000000000003";

    fn simple_def(id: &str, name: &str, types: Vec<CardType>) -> CardDefinition {
        let pin = "9".repeat(64);
        let is_land = types.contains(&CardType::Land);
        let is_creature = types.contains(&CardType::Creature);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: types,
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: Vec::new(),
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: if is_land {
                vec![ManaColor::Green]
            } else {
                Vec::new()
            },
            mana_cost: (!is_land).then_some(ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: if is_land {
                vec![fixture_ability(
                    format!("{id}:mana"),
                    AbilityKind::Activated {
                        activation: ActivationSpec::from_v1(ManaColor::Green),
                    },
                    Vec::new(),
                    Vec::new(),
                )]
            } else {
                vec![fixture_ability(
                    format!("{id}:spell"),
                    AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                )]
            },
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn card(definition: &str, owner: SeatId, zone: Zone) -> FixtureCard {
        FixtureCard {
            definition: definition.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        }
    }

    fn build_fixture() -> (Catalog, State) {
        let catalog = fixture_catalog_v6(vec![
            simple_def(PERM_DEF, "Permission Enabler", vec![CardType::Enchantment]),
            simple_def(LAND_DEF, "Forest", vec![CardType::Land]),
            simple_def(SPELL_DEF, "Bear", vec![CardType::Creature]),
        ])
        .unwrap();
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w9-static-permissions-test".into(),
                seed: 1,
                first_player: P0,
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
                    card(PERM_DEF, P0, Zone::Battlefield),
                    card(LAND_DEF, P0, Zone::Library),
                    card(LAND_DEF, P1, Zone::Library),
                    card(PERM_DEF, P0, Zone::Hand),
                    card(LAND_DEF, P0, Zone::Graveyard),
                    card(SPELL_DEF, P0, Zone::Graveyard),
                    card(LAND_DEF, P1, Zone::Graveyard),
                ],
            },
        )
        .unwrap();
        (catalog, state)
    }

    fn first_in_zone(state: &State, seat: SeatId, zone: Zone) -> ObjectRef {
        let id = state.objects_in(seat, zone)[0];
        state.card(id).unwrap().reference()
    }

    #[test]
    fn validation_matches_closed_wave5_shapes_and_fails_closed() {
        assert!(
            validate_static_permission(StaticActionPermission::LibraryTopVisibility {
                scope: LibraryTopScope::Controller,
                visibility: LibraryTopVisibility::Controller,
            })
            .is_ok()
        );
        assert!(
            validate_static_permission(StaticActionPermission::LibraryTopVisibility {
                scope: LibraryTopScope::Controller,
                visibility: LibraryTopVisibility::Public,
            })
            .is_ok()
        );
        assert!(
            validate_static_permission(StaticActionPermission::LibraryTopVisibility {
                scope: LibraryTopScope::AllPlayers,
                visibility: LibraryTopVisibility::Public,
            })
            .is_ok()
        );
        assert!(
            validate_static_permission(StaticActionPermission::LibraryTopVisibility {
                scope: LibraryTopScope::AllPlayers,
                visibility: LibraryTopVisibility::Controller,
            })
            .is_err()
        );
        assert!(
            validate_static_permission(StaticActionPermission::AdditionalLandPlay {
                scope: LandPlayScope::Controller,
                amount: 1,
            })
            .is_ok()
        );
        assert!(
            validate_static_permission(StaticActionPermission::AdditionalLandPlay {
                scope: LandPlayScope::Controller,
                amount: 2,
            })
            .is_ok()
        );
        assert!(
            validate_static_permission(StaticActionPermission::AdditionalLandPlay {
                scope: LandPlayScope::AllPlayers,
                amount: 0,
            })
            .is_err()
        );
        assert!(
            validate_static_permission(StaticActionPermission::OpeningHandBattlefield {
                requires_complete_card_program: true,
            })
            .is_ok()
        );
        assert!(
            validate_static_permission(StaticActionPermission::OpeningHandBattlefield {
                requires_complete_card_program: false,
            })
            .is_err()
        );
        assert!(validate_static_permission(StaticActionPermission::LandPlayOwnGraveyard).is_ok());
    }

    #[test]
    fn library_top_look_is_strictly_private_while_reveal_is_public() {
        let (_catalog, state) = build_fixture();
        let enabler = first_in_zone(&state, P0, Zone::Battlefield);
        let p0_top = state.top_of_library(P0).unwrap();
        let p1_top = state.top_of_library(P1).unwrap();

        // Private look-at-top (51 cards, e.g. One with the Multiverse / Cemetery Illuminator).
        let look_sources = [StaticPermissionSource {
            source: enabler,
            controller: P0,
            permission: StaticActionPermission::LibraryTopVisibility {
                scope: LibraryTopScope::Controller,
                visibility: LibraryTopVisibility::Controller,
            },
        }];
        assert_eq!(
            visible_library_top_for_viewer(&state, Viewer::Seat(P0), P0, &look_sources),
            Some(p0_top)
        );
        // Opponents and spectators must NEVER see a privately looked-at top card.
        assert_eq!(
            visible_library_top_for_viewer(&state, Viewer::Seat(P1), P0, &look_sources),
            None
        );
        assert_eq!(
            visible_library_top_for_viewer(&state, Viewer::Spectator, P0, &look_sources),
            None
        );
        assert!(!is_library_top_public(&state, P0, &look_sources));
        // Does not expose P1's library even to P0.
        assert_eq!(
            visible_library_top_for_viewer(&state, Viewer::Seat(P0), P1, &look_sources),
            None
        );

        // Public reveal of controller's top (13 cards, e.g. Melek / Magus of the Future).
        let reveal_ctrl_sources = [StaticPermissionSource {
            source: enabler,
            controller: P0,
            permission: StaticActionPermission::LibraryTopVisibility {
                scope: LibraryTopScope::Controller,
                visibility: LibraryTopVisibility::Public,
            },
        }];
        assert_eq!(
            visible_library_top_for_viewer(&state, Viewer::Seat(P0), P0, &reveal_ctrl_sources),
            Some(p0_top)
        );
        assert_eq!(
            visible_library_top_for_viewer(&state, Viewer::Seat(P1), P0, &reveal_ctrl_sources),
            Some(p0_top)
        );
        assert_eq!(
            visible_library_top_for_viewer(&state, Viewer::Spectator, P0, &reveal_ctrl_sources),
            Some(p0_top)
        );
        assert!(is_library_top_public(&state, P0, &reveal_ctrl_sources));
        assert_eq!(
            visible_library_top_for_viewer(&state, Viewer::Seat(P0), P1, &reveal_ctrl_sources),
            None
        );

        // Public reveal of all players' tops (4 cards, e.g. Field of Dreams / Wizened Snitches).
        let reveal_all_sources = [StaticPermissionSource {
            source: enabler,
            controller: P0,
            permission: StaticActionPermission::LibraryTopVisibility {
                scope: LibraryTopScope::AllPlayers,
                visibility: LibraryTopVisibility::Public,
            },
        }];
        assert_eq!(
            visible_library_tops_for_viewer(&state, Viewer::Spectator, &reveal_all_sources),
            vec![(P0, p0_top), (P1, p1_top)]
        );
    }

    #[test]
    fn additional_land_play_scopes_stack_and_ignore_inactive_sources() {
        let (_catalog, state) = build_fixture();
        let enabler = first_in_zone(&state, P0, Zone::Battlefield);
        let hand_card = first_in_zone(&state, P0, Zone::Hand);

        let sources = [
            // Azusa-style controller-only +2
            StaticPermissionSource {
                source: enabler,
                controller: P0,
                permission: StaticActionPermission::AdditionalLandPlay {
                    scope: LandPlayScope::Controller,
                    amount: 2,
                },
            },
            // Rites of Flourishing-style all-players +1
            StaticPermissionSource {
                source: enabler,
                controller: P0,
                permission: StaticActionPermission::AdditionalLandPlay {
                    scope: LandPlayScope::AllPlayers,
                    amount: 1,
                },
            },
            // Inactive (in hand) source must be ignored
            StaticPermissionSource {
                source: hand_card,
                controller: P0,
                permission: StaticActionPermission::AdditionalLandPlay {
                    scope: LandPlayScope::Controller,
                    amount: 1,
                },
            },
        ];

        assert_eq!(additional_land_plays_for_player(&state, P0, &sources).unwrap(), 3);
        assert_eq!(effective_land_plays_per_turn(&state, P0, 1, &sources).unwrap(), 4);
        assert_eq!(additional_land_plays_for_player(&state, P1, &sources).unwrap(), 1);
        assert_eq!(effective_land_plays_per_turn(&state, P1, 1, &sources).unwrap(), 2);
    }

    #[test]
    fn opening_hand_battlefield_is_pregame_only_and_private_to_owner() {
        let (_catalog, state) = build_fixture();
        let leyline_in_hand = first_in_zone(&state, P0, Zone::Hand);
        let on_battlefield = first_in_zone(&state, P0, Zone::Battlefield);

        let sources = [
            StaticPermissionSource {
                source: leyline_in_hand,
                controller: P0,
                permission: StaticActionPermission::OpeningHandBattlefield {
                    requires_complete_card_program: true,
                },
            },
            StaticPermissionSource {
                source: on_battlefield,
                controller: P0,
                permission: StaticActionPermission::OpeningHandBattlefield {
                    requires_complete_card_program: true,
                },
            },
        ];

        assert!(is_opening_hand_battlefield_eligible(
            &state,
            P0,
            leyline_in_hand,
            &sources
        ));
        assert!(!is_opening_hand_battlefield_eligible(
            &state,
            P0,
            on_battlefield,
            &sources
        ));
        assert_eq!(
            visible_opening_hand_candidates_for_viewer(&state, Viewer::Seat(P0), P0, &sources),
            vec![leyline_in_hand]
        );
        // Hidden from opponents and spectators before reveal choice.
        assert!(
            visible_opening_hand_candidates_for_viewer(&state, Viewer::Seat(P1), P0, &sources)
                .is_empty()
        );
        assert!(
            visible_opening_hand_candidates_for_viewer(&state, Viewer::Spectator, P0, &sources)
                .is_empty()
        );
    }

    #[test]
    fn land_play_own_graveyard_allows_only_own_graveyard_lands() {
        let (catalog, state) = build_fixture();
        let enabler = first_in_zone(&state, P0, Zone::Battlefield);
        let p0_gy_land = state
            .objects_in(P0, Zone::Graveyard)
            .iter()
            .filter_map(|id| state.card(*id))
            .find(|card| card.definition == LAND_DEF)
            .unwrap()
            .reference();
        let p0_gy_spell = state
            .objects_in(P0, Zone::Graveyard)
            .iter()
            .filter_map(|id| state.card(*id))
            .find(|card| card.definition == SPELL_DEF)
            .unwrap()
            .reference();
        let p1_gy_land = first_in_zone(&state, P1, Zone::Graveyard);

        let sources = [StaticPermissionSource {
            source: enabler,
            controller: P0,
            permission: StaticActionPermission::LandPlayOwnGraveyard,
        }];

        assert!(has_land_play_own_graveyard_permission(&state, P0, &sources));
        assert!(!has_land_play_own_graveyard_permission(&state, P1, &sources));
        assert!(can_play_land_from_own_graveyard(
            &state,
            &catalog,
            P0,
            p0_gy_land,
            &sources
        ));
        assert!(!can_play_land_from_own_graveyard(
            &state,
            &catalog,
            P0,
            p0_gy_spell,
            &sources
        ));
        assert!(!can_play_land_from_own_graveyard(
            &state,
            &catalog,
            P0,
            p1_gy_land,
            &sources
        ));
        assert_eq!(
            graveyard_land_play_candidates(&state, &catalog, P0, &sources),
            vec![p0_gy_land]
        );
    }

    #[test]
    fn exiled_land_and_remaining_validation_edges_fail_closed() {
        assert!(
            validate_static_permission(StaticActionPermission::AdditionalLandPlay {
                scope: LandPlayScope::AllPlayers,
                amount: 1,
            })
            .is_ok()
        );
        assert!(
            validate_static_permission(StaticActionPermission::AdditionalLandPlay {
                scope: LandPlayScope::Controller,
                amount: 0,
            })
            .is_err()
        );

        let catalog = fixture_catalog_v6(vec![
            simple_def(PERM_DEF, "Permission Enabler", vec![CardType::Enchantment]),
            simple_def(LAND_DEF, "Forest", vec![CardType::Land]),
        ])
        .unwrap();
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w9-static-permissions-exile-edge".into(),
                seed: 2,
                first_player: P0,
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
                    card(PERM_DEF, P0, Zone::Battlefield),
                    card(LAND_DEF, P0, Zone::Exile),
                    card(LAND_DEF, P1, Zone::Graveyard),
                ],
            },
        )
        .unwrap();

        let enabler = first_in_zone(&state, P0, Zone::Battlefield);
        let p0_exiled_land = first_in_zone(&state, P0, Zone::Exile);
        let p1_gy_land = first_in_zone(&state, P1, Zone::Graveyard);
        let gy_sources = [StaticPermissionSource {
            source: enabler,
            controller: P0,
            permission: StaticActionPermission::LandPlayOwnGraveyard,
        }];
        let opening_sources = [StaticPermissionSource {
            source: p0_exiled_land,
            controller: P0,
            permission: StaticActionPermission::OpeningHandBattlefield {
                requires_complete_card_program: true,
            },
        }];

        assert!(!can_play_land_from_own_graveyard(
            &state,
            &catalog,
            P0,
            p0_exiled_land,
            &gy_sources
        ));
        assert!(!can_play_land_from_own_graveyard(
            &state,
            &catalog,
            P0,
            p1_gy_land,
            &gy_sources
        ));
        assert!(graveyard_land_play_candidates(&state, &catalog, P0, &gy_sources).is_empty());
        assert!(!is_opening_hand_battlefield_eligible(
            &state,
            P0,
            p0_exiled_land,
            &opening_sources
        ));
    }

    #[test]
    fn phased_out_and_face_down_sources_and_candidates_fail_closed() {
        let (catalog, mut state) = build_fixture();
        let enabler = first_in_zone(&state, P0, Zone::Battlefield);
        let leyline_in_hand = first_in_zone(&state, P0, Zone::Hand);
        let p0_gy_land = state
            .objects_in(P0, Zone::Graveyard)
            .iter()
            .filter_map(|id| state.card(*id))
            .find(|card| card.definition == LAND_DEF)
            .unwrap()
            .reference();

        let top_sources = [StaticPermissionSource {
            source: enabler,
            controller: P0,
            permission: StaticActionPermission::LibraryTopVisibility {
                scope: LibraryTopScope::AllPlayers,
                visibility: LibraryTopVisibility::Public,
            },
        }];
        let land_sources = [
            StaticPermissionSource {
                source: enabler,
                controller: P0,
                permission: StaticActionPermission::AdditionalLandPlay {
                    scope: LandPlayScope::Controller,
                    amount: 1,
                },
            },
            StaticPermissionSource {
                source: enabler,
                controller: P0,
                permission: StaticActionPermission::AdditionalLandPlay {
                    scope: LandPlayScope::AllPlayers,
                    amount: 1,
                },
            },
        ];
        let gy_sources = [StaticPermissionSource {
            source: enabler,
            controller: P0,
            permission: StaticActionPermission::LandPlayOwnGraveyard,
        }];
        let opening_sources = [StaticPermissionSource {
            source: leyline_in_hand,
            controller: P0,
            permission: StaticActionPermission::OpeningHandBattlefield {
                requires_complete_card_program: true,
            },
        }];

        // Phase out the battlefield enabler: all three battlefield permissions shut off.
        state.object_mut(enabler).unwrap().phased_out = true;
        assert!(!is_active_battlefield_source(&state, &top_sources[0]));
        assert_eq!(
            visible_library_top_for_viewer(&state, Viewer::Seat(P0), P0, &top_sources),
            None
        );
        assert_eq!(
            visible_library_top_for_viewer(&state, Viewer::Spectator, P1, &top_sources),
            None
        );
        assert_eq!(
            additional_land_plays_for_player(&state, P0, &land_sources).unwrap(),
            0
        );
        assert_eq!(
            additional_land_plays_for_player(&state, P1, &land_sources).unwrap(),
            0
        );
        assert!(!has_land_play_own_graveyard_permission(
            &state,
            P0,
            &gy_sources
        ));
        assert!(graveyard_land_play_candidates(&state, &catalog, P0, &gy_sources).is_empty());

        // Restore phased_out and turn the enabler face down: still fails closed.
        state.object_mut(enabler).unwrap().phased_out = false;
        state.object_mut(enabler).unwrap().face_down = true;
        assert!(!is_active_battlefield_source(&state, &top_sources[0]));
        assert_eq!(
            visible_library_top_for_viewer(&state, Viewer::Seat(P0), P0, &top_sources),
            None
        );
        assert_eq!(
            additional_land_plays_for_player(&state, P0, &land_sources).unwrap(),
            0
        );
        assert!(!has_land_play_own_graveyard_permission(
            &state,
            P0,
            &gy_sources
        ));

        // Restore enabler, then phase out / turn face down the graveyard land candidate.
        state.object_mut(enabler).unwrap().face_down = false;
        state.object_mut(p0_gy_land).unwrap().phased_out = true;
        assert!(!can_play_land_from_own_graveyard(
            &state,
            &catalog,
            P0,
            p0_gy_land,
            &gy_sources
        ));
        state.object_mut(p0_gy_land).unwrap().phased_out = false;
        state.object_mut(p0_gy_land).unwrap().face_down = true;
        assert!(!can_play_land_from_own_graveyard(
            &state,
            &catalog,
            P0,
            p0_gy_land,
            &gy_sources
        ));

        // Phased-out or face-down opening-hand card is ineligible.
        state.object_mut(leyline_in_hand).unwrap().phased_out = true;
        assert!(!is_opening_hand_battlefield_eligible(
            &state,
            P0,
            leyline_in_hand,
            &opening_sources
        ));
        state.object_mut(leyline_in_hand).unwrap().phased_out = false;
        state.object_mut(leyline_in_hand).unwrap().face_down = true;
        assert!(!is_opening_hand_battlefield_eligible(
            &state,
            P0,
            leyline_in_hand,
            &opening_sources
        ));
    }

    #[test]
    fn multiplayer_opponent_scoping_and_privacy_across_three_seats() {
        const P2: SeatId = SeatId(2);
        let catalog = fixture_catalog_v6(vec![
            simple_def(PERM_DEF, "Permission Enabler", vec![CardType::Enchantment]),
            simple_def(LAND_DEF, "Forest", vec![CardType::Land]),
        ])
        .unwrap();
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w9-static-permissions-multiplayer".into(),
                seed: 3,
                first_player: P0,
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
                    FixturePlayer {
                        label: "P2".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    card(PERM_DEF, P0, Zone::Battlefield),
                    card(LAND_DEF, P0, Zone::Library),
                    card(LAND_DEF, P1, Zone::Library),
                    card(LAND_DEF, P2, Zone::Library),
                    card(PERM_DEF, P0, Zone::Hand),
                    card(PERM_DEF, P1, Zone::Hand),
                    card(LAND_DEF, P0, Zone::Graveyard),
                    card(LAND_DEF, P1, Zone::Graveyard),
                    card(LAND_DEF, P2, Zone::Graveyard),
                ],
            },
        )
        .unwrap();

        let enabler = first_in_zone(&state, P0, Zone::Battlefield);
        let p0_top = state.top_of_library(P0).unwrap();
        let p1_top = state.top_of_library(P1).unwrap();
        let p2_top = state.top_of_library(P2).unwrap();
        let p0_hand = first_in_zone(&state, P0, Zone::Hand);
        let p1_hand = first_in_zone(&state, P1, Zone::Hand);
        let p1_gy_land = first_in_zone(&state, P1, Zone::Graveyard);
        let p2_gy_land = first_in_zone(&state, P2, Zone::Graveyard);

        // 1. LibraryTopVisibility: private controller look hides from P1, P2, Spectator.
        let look_sources = [StaticPermissionSource {
            source: enabler,
            controller: P0,
            permission: StaticActionPermission::LibraryTopVisibility {
                scope: LibraryTopScope::Controller,
                visibility: LibraryTopVisibility::Controller,
            },
        }];
        assert_eq!(
            visible_library_tops_for_viewer(&state, Viewer::Seat(P0), &look_sources),
            vec![(P0, p0_top)]
        );
        assert!(
            visible_library_tops_for_viewer(&state, Viewer::Seat(P1), &look_sources).is_empty()
        );
        assert!(
            visible_library_tops_for_viewer(&state, Viewer::Seat(P2), &look_sources).is_empty()
        );
        assert!(
            visible_library_tops_for_viewer(&state, Viewer::Spectator, &look_sources).is_empty()
        );

        // Public reveal of all players exposes all 3 tops sorted by SeatId.
        let reveal_all = [StaticPermissionSource {
            source: enabler,
            controller: P0,
            permission: StaticActionPermission::LibraryTopVisibility {
                scope: LibraryTopScope::AllPlayers,
                visibility: LibraryTopVisibility::Public,
            },
        }];
        assert_eq!(
            visible_library_tops_for_viewer(&state, Viewer::Seat(P2), &reveal_all),
            vec![(P0, p0_top), (P1, p1_top), (P2, p2_top)]
        );

        // 2. AdditionalLandPlay: Controller applies only to P0; AllPlayers applies to P0/P1/P2.
        let land_sources = [
            StaticPermissionSource {
                source: enabler,
                controller: P0,
                permission: StaticActionPermission::AdditionalLandPlay {
                    scope: LandPlayScope::Controller,
                    amount: 2,
                },
            },
            StaticPermissionSource {
                source: enabler,
                controller: P0,
                permission: StaticActionPermission::AdditionalLandPlay {
                    scope: LandPlayScope::AllPlayers,
                    amount: 1,
                },
            },
        ];
        assert_eq!(
            additional_land_plays_for_player(&state, P0, &land_sources).unwrap(),
            3
        );
        assert_eq!(
            additional_land_plays_for_player(&state, P1, &land_sources).unwrap(),
            1
        );
        assert_eq!(
            additional_land_plays_for_player(&state, P2, &land_sources).unwrap(),
            1
        );

        // 3. OpeningHandBattlefield: P0 and P1 candidates never leak across seats or to P2/Spectator.
        let opening_sources = [
            StaticPermissionSource {
                source: p0_hand,
                controller: P0,
                permission: StaticActionPermission::OpeningHandBattlefield {
                    requires_complete_card_program: true,
                },
            },
            StaticPermissionSource {
                source: p1_hand,
                controller: P1,
                permission: StaticActionPermission::OpeningHandBattlefield {
                    requires_complete_card_program: true,
                },
            },
        ];
        assert_eq!(
            visible_opening_hand_candidates_for_viewer(&state, Viewer::Seat(P0), P0, &opening_sources),
            vec![p0_hand]
        );
        assert!(
            visible_opening_hand_candidates_for_viewer(&state, Viewer::Seat(P0), P1, &opening_sources)
                .is_empty()
        );
        assert!(
            visible_opening_hand_candidates_for_viewer(&state, Viewer::Seat(P2), P0, &opening_sources)
                .is_empty()
        );
        assert!(
            visible_opening_hand_candidates_for_viewer(&state, Viewer::Seat(P2), P1, &opening_sources)
                .is_empty()
        );

        // 4. LandPlayOwnGraveyard: P0's enabler never grants permission to P1/P2 or access to their graveyards.
        let gy_sources = [StaticPermissionSource {
            source: enabler,
            controller: P0,
            permission: StaticActionPermission::LandPlayOwnGraveyard,
        }];
        assert!(!has_land_play_own_graveyard_permission(
            &state,
            P1,
            &gy_sources
        ));
        assert!(!has_land_play_own_graveyard_permission(
            &state,
            P2,
            &gy_sources
        ));
        assert!(!can_play_land_from_own_graveyard(
            &state,
            &catalog,
            P0,
            p1_gy_land,
            &gy_sources
        ));
        assert!(!can_play_land_from_own_graveyard(
            &state,
            &catalog,
            P0,
            p2_gy_land,
            &gy_sources
        ));
    }

    #[test]
    fn control_change_elimination_turns_begun_and_overflow_fail_closed() {
        let (_catalog, mut state) = build_fixture();
        let enabler = first_in_zone(&state, P0, Zone::Battlefield);
        let leyline_in_hand = first_in_zone(&state, P0, Zone::Hand);

        // Invalid AllPlayers + Controller combination fails closed even on an active source.
        let invalid_top = [StaticPermissionSource {
            source: enabler,
            controller: P0,
            permission: StaticActionPermission::LibraryTopVisibility {
                scope: LibraryTopScope::AllPlayers,
                visibility: LibraryTopVisibility::Controller,
            },
        }];
        assert!(!can_viewer_see_library_top(
            &state,
            Viewer::Seat(P0),
            P0,
            &invalid_top
        ));
        assert!(!can_viewer_see_library_top(
            &state,
            Viewer::Seat(P1),
            P1,
            &invalid_top
        ));

        // Overflow on effective_land_plays_per_turn fails closed.
        let land_source = [StaticPermissionSource {
            source: enabler,
            controller: P0,
            permission: StaticActionPermission::AdditionalLandPlay {
                scope: LandPlayScope::Controller,
                amount: 1,
            },
        }];
        assert!(effective_land_plays_per_turn(&state, P0, u32::MAX, &land_source).is_err());

        // Stale controller record after control change fails closed.
        state.object_mut(enabler).unwrap().controller = P1;
        assert!(!is_active_battlefield_source(&state, &land_source[0]));
        assert_eq!(
            additional_land_plays_for_player(&state, P0, &land_source).unwrap(),
            0
        );
        assert_eq!(
            additional_land_plays_for_player(&state, P1, &land_source).unwrap(),
            0
        );

        // After P0 begins a turn, OpeningHandBattlefield is no longer eligible.
        let opening_sources = [StaticPermissionSource {
            source: leyline_in_hand,
            controller: P0,
            permission: StaticActionPermission::OpeningHandBattlefield {
                requires_complete_card_program: true,
            },
        }];
        state.player_mut(P0).unwrap().turns_begun = 1;
        assert!(!is_opening_hand_battlefield_eligible(
            &state,
            P0,
            leyline_in_hand,
            &opening_sources
        ));
        assert!(
            visible_opening_hand_candidates_for_viewer(&state, Viewer::Seat(P0), P0, &opening_sources)
                .is_empty()
        );

        // Eliminated seat receives zero permissions across all queries.
        state.object_mut(enabler).unwrap().controller = P0;
        state.player_mut(P0).unwrap().turns_begun = 0;
        state.player_mut(P0).unwrap().in_game = false;
        assert!(!is_active_battlefield_source(&state, &land_source[0]));
        assert_eq!(
            additional_land_plays_for_player(&state, P0, &land_source).unwrap(),
            0
        );
        assert!(!is_opening_hand_battlefield_eligible(
            &state,
            P0,
            leyline_in_hand,
            &opening_sources
        ));
        assert!(!can_viewer_see_library_top(
            &state,
            Viewer::Seat(P0),
            P0,
            &[StaticPermissionSource {
                source: enabler,
                controller: P0,
                permission: StaticActionPermission::LibraryTopVisibility {
                    scope: LibraryTopScope::Controller,
                    visibility: LibraryTopVisibility::Public,
                },
            }]
        ));
        assert!(!has_land_play_own_graveyard_permission(
            &state,
            P0,
            &[StaticPermissionSource {
                source: enabler,
                controller: P0,
                permission: StaticActionPermission::LandPlayOwnGraveyard,
            }]
        ));
    }

    #[test]
    fn wave8_five_variants_validate_and_roundtrip_serde() {
        let valid_cases = [
            StaticActionPermission::PublicHandVisibility {
                scope: HandVisibilityScope::AllPlayers,
            },
            StaticActionPermission::PublicHandVisibility {
                scope: HandVisibilityScope::SourceOpponents,
            },
            StaticActionPermission::FixedLibrarySearchRule {
                requires_complete_card_program: true,
                mode: LibrarySearchRuleMode::Prohibit,
                player_scope: LibrarySearchPlayerScope::All,
                top_count: None,
            },
            StaticActionPermission::FixedLibrarySearchRule {
                requires_complete_card_program: true,
                mode: LibrarySearchRuleMode::ProhibitControllerEffect,
                player_scope: LibrarySearchPlayerScope::Opponents,
                top_count: None,
            },
            StaticActionPermission::FixedLibrarySearchRule {
                requires_complete_card_program: true,
                mode: LibrarySearchRuleMode::Top,
                player_scope: LibrarySearchPlayerScope::Opponents,
                top_count: Some(4),
            },
            StaticActionPermission::ActivateEquipAtInstant,
            StaticActionPermission::TapManaMultiplier {
                multiplier: 2,
                basic_lands_only: false,
            },
            StaticActionPermission::TapManaMultiplier {
                multiplier: 3,
                basic_lands_only: false,
            },
            StaticActionPermission::TapManaMultiplier {
                multiplier: 3,
                basic_lands_only: true,
            },
            StaticActionPermission::StaticManaSpending(StaticManaSpendingSpec {
                mode: StaticManaSpendingMode::AnyColor,
            }),
            StaticActionPermission::StaticManaSpending(StaticManaSpendingSpec {
                mode: StaticManaSpendingMode::AnyTypeCreature,
            }),
            StaticActionPermission::StaticManaSpending(StaticManaSpendingSpec {
                mode: StaticManaSpendingMode::WhiteAsRed,
            }),
        ];
        for permission in valid_cases {
            assert!(permission.requires_v6());
            assert!(validate_static_permission(permission).is_ok());
            let json = serde_json::to_string(&permission).expect("serialize");
            let back: StaticActionPermission = serde_json::from_str(&json).expect("deserialize");
            assert_eq!(back, permission);
        }

        // Invalid shapes fail closed.
        let invalid_cases = [
            StaticActionPermission::FixedLibrarySearchRule {
                requires_complete_card_program: false,
                mode: LibrarySearchRuleMode::Prohibit,
                player_scope: LibrarySearchPlayerScope::All,
                top_count: None,
            },
            StaticActionPermission::FixedLibrarySearchRule {
                requires_complete_card_program: true,
                mode: LibrarySearchRuleMode::Prohibit,
                player_scope: LibrarySearchPlayerScope::All,
                top_count: Some(4),
            },
            StaticActionPermission::FixedLibrarySearchRule {
                requires_complete_card_program: true,
                mode: LibrarySearchRuleMode::ProhibitControllerEffect,
                player_scope: LibrarySearchPlayerScope::All,
                top_count: None,
            },
            StaticActionPermission::FixedLibrarySearchRule {
                requires_complete_card_program: true,
                mode: LibrarySearchRuleMode::Top,
                player_scope: LibrarySearchPlayerScope::All,
                top_count: Some(4),
            },
            StaticActionPermission::FixedLibrarySearchRule {
                requires_complete_card_program: true,
                mode: LibrarySearchRuleMode::Top,
                player_scope: LibrarySearchPlayerScope::Opponents,
                top_count: Some(0),
            },
            StaticActionPermission::FixedLibrarySearchRule {
                requires_complete_card_program: true,
                mode: LibrarySearchRuleMode::Top,
                player_scope: LibrarySearchPlayerScope::Opponents,
                top_count: None,
            },
            StaticActionPermission::TapManaMultiplier {
                multiplier: 2,
                basic_lands_only: true,
            },
            StaticActionPermission::TapManaMultiplier {
                multiplier: 4,
                basic_lands_only: false,
            },
        ];
        for permission in invalid_cases {
            assert!(validate_static_permission(permission).is_err());
        }
    }

    #[test]
    fn wave8_five_variants_runtime_queries_enforce_scope_and_fail_closed() {
        let (_catalog, mut state) = build_fixture();
        let enabler = first_in_zone(&state, P0, Zone::Battlefield);

        // 1. PublicHandVisibility
        let all_hands = [StaticPermissionSource {
            source: enabler,
            controller: P0,
            permission: StaticActionPermission::PublicHandVisibility {
                scope: HandVisibilityScope::AllPlayers,
            },
        }];
        let opp_hands = [StaticPermissionSource {
            source: enabler,
            controller: P0,
            permission: StaticActionPermission::PublicHandVisibility {
                scope: HandVisibilityScope::SourceOpponents,
            },
        }];
        assert!(is_hand_publicly_visible_to_viewer(&state, Viewer::Spectator, P0, &all_hands));
        assert!(is_hand_publicly_visible_to_viewer(&state, Viewer::Seat(P1), P0, &all_hands));
        assert!(!is_hand_publicly_visible_to_viewer(&state, Viewer::Seat(P1), P0, &opp_hands));
        assert!(is_hand_publicly_visible_to_viewer(&state, Viewer::Seat(P0), P1, &opp_hands));
        assert!(is_hand_publicly_visible_to_viewer(&state, Viewer::Spectator, P1, &opp_hands));

        // 2. FixedLibrarySearchRule
        let search_rules = [
            StaticPermissionSource {
                source: enabler,
                controller: P0,
                permission: StaticActionPermission::FixedLibrarySearchRule {
                    requires_complete_card_program: true,
                    mode: LibrarySearchRuleMode::Top,
                    player_scope: LibrarySearchPlayerScope::Opponents,
                    top_count: Some(4),
                },
            },
            StaticPermissionSource {
                source: enabler,
                controller: P0,
                permission: StaticActionPermission::FixedLibrarySearchRule {
                    requires_complete_card_program: true,
                    mode: LibrarySearchRuleMode::ProhibitControllerEffect,
                    player_scope: LibrarySearchPlayerScope::Opponents,
                    top_count: None,
                },
            },
        ];
        assert_eq!(
            evaluate_library_search_permission(&state, P0, P0, &search_rules),
            LibrarySearchDecision::Allowed
        );
        assert_eq!(
            evaluate_library_search_permission(&state, P1, P1, &search_rules),
            LibrarySearchDecision::TopOnly { count: 4 }
        );
        assert_eq!(
            evaluate_library_search_permission(&state, P1, P0, &search_rules),
            LibrarySearchDecision::Prohibited
        );

        // 3. ActivateEquipAtInstant
        let equip_sources = [StaticPermissionSource {
            source: enabler,
            controller: P0,
            permission: StaticActionPermission::ActivateEquipAtInstant,
        }];
        assert!(can_activate_equip_at_instant(&state, P0, &equip_sources));
        assert!(!can_activate_equip_at_instant(&state, P1, &equip_sources));

        // 4. TapManaMultiplier
        let mana_sources = [
            StaticPermissionSource {
                source: enabler,
                controller: P0,
                permission: StaticActionPermission::TapManaMultiplier {
                    multiplier: 2,
                    basic_lands_only: false,
                },
            },
            StaticPermissionSource {
                source: enabler,
                controller: P0,
                permission: StaticActionPermission::TapManaMultiplier {
                    multiplier: 3,
                    basic_lands_only: true,
                },
            },
        ];
        assert_eq!(effective_tap_mana_multiplier(&state, P0, false, &mana_sources).unwrap(), 2);
        assert_eq!(effective_tap_mana_multiplier(&state, P0, true, &mana_sources).unwrap(), 6);
        assert_eq!(effective_tap_mana_multiplier(&state, P1, true, &mana_sources).unwrap(), 1);

        // 5. StaticManaSpending
        let spend_sources = [
            StaticPermissionSource {
                source: enabler,
                controller: P0,
                permission: StaticActionPermission::StaticManaSpending(StaticManaSpendingSpec {
                    mode: StaticManaSpendingMode::WhiteAsRed,
                }),
            },
            StaticPermissionSource {
                source: enabler,
                controller: P0,
                permission: StaticActionPermission::StaticManaSpending(StaticManaSpendingSpec {
                    mode: StaticManaSpendingMode::AnyColor,
                }),
            },
            StaticPermissionSource {
                source: enabler,
                controller: P0,
                permission: StaticActionPermission::StaticManaSpending(StaticManaSpendingSpec {
                    mode: StaticManaSpendingMode::AnyColor,
                }),
            },
        ];
        assert_eq!(
            static_mana_spending_modes(&state, P0, &spend_sources),
            vec![
                StaticManaSpendingMode::AnyColor,
                StaticManaSpendingMode::WhiteAsRed,
            ]
        );
        assert!(static_mana_spending_modes(&state, P1, &spend_sources).is_empty());

        // Phasing out disables every permission.
        state.object_mut(enabler).unwrap().phased_out = true;
        assert!(!is_hand_publicly_visible_to_viewer(&state, Viewer::Spectator, P1, &all_hands));
        assert_eq!(
            evaluate_library_search_permission(&state, P1, P0, &search_rules),
            LibrarySearchDecision::Allowed
        );
        assert!(!can_activate_equip_at_instant(&state, P0, &equip_sources));
        assert_eq!(effective_tap_mana_multiplier(&state, P0, true, &mana_sources).unwrap(), 1);
        assert!(static_mana_spending_modes(&state, P0, &spend_sources).is_empty());
    }
}
