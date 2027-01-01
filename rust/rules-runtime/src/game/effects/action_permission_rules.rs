//! Closed runtime evaluation helpers for Wave 6C static `action.permission` rules.
//!
//! Covers the 5 closed battlefield static permission families that wire directly
//! into existing activation and land-entry hooks without altering unrelated rules:
//! - `permission.action.forest-play-from-own-graveyard.v1` (*Titania, Nature's Force*)
//! - `permission.action.activate-controlled-creature-as-haste.v1` (*Shang-Chi, Master of Kung Fu*, *Thousand-Year Elixir*)
//! - `permission.action.controlled-planeswalker-loyalty-twice.v1` (*Oath of Teferi*)
//! - `permission.action.self-loyalty-instant.v1` (*Teferi, Master of Time*)
//! - `permission.action.library-top-action.v2` with `qualifier: "opponent_more_lands"` and
//!   unqualified land-only queries (*Verge Rangers*)

use serde::{Deserialize, Serialize};

use crate::game::artifacts::quantity::PublicCondition;
use crate::game::artifacts::{
    AbilityKind, CardFaceRef, CardType, Catalog, Keyword, QualifiedContinuousModifier,
    RecipientBinding,
};
use crate::game::attachments::current_object_attachment;
use crate::game::events::{self, EventKind};
use crate::game::layers::{
    CharacteristicRead, MatchContext, active_source_abilities, public_condition_holds,
};
use crate::game::scheduler::SchedulerEvent;
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode};

pub const HANDLER_FOREST_PLAY_OWN_GRAVEYARD: &str =
    "permission.action.forest-play-from-own-graveyard.v1";
pub const HANDLER_ACTIVATE_CONTROLLED_CREATURE_AS_HASTE: &str =
    "permission.action.activate-controlled-creature-as-haste.v1";
pub const HANDLER_CONTROLLED_PLANESWALKER_LOYALTY_TWICE: &str =
    "permission.action.controlled-planeswalker-loyalty-twice.v1";
pub const HANDLER_SELF_LOYALTY_INSTANT: &str = "permission.action.self-loyalty-instant.v1";
pub const HANDLER_ENTERED_SELF_LOYALTY_INSTANT: &str =
    "permission.action.entered-self-loyalty-instant.v1";
pub const HANDLER_LIBRARY_TOP_ACTION_V2: &str = "permission.action.library-top-action.v2";

/// Closed typed representation of the Wave 6C static `action.permission` rules.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum ActionPermissionRule {
    OpeningHandExileRedraw,
    LibraryTopLife,
    /// `permission.action.forest-play-from-own-graveyard.v1`
    /// Controller may play Forest land cards from their own graveyard.
    ForestPlayOwnGraveyard,
    /// `permission.action.activate-controlled-creature-as-haste.v1`
    /// Controller may activate abilities of creatures they control as though those
    /// creatures had haste (does not affect combat attack legality).
    ActivateControlledCreatureAsHaste,
    /// `permission.action.controlled-planeswalker-loyalty-twice.v1`
    /// Controller may activate loyalty abilities of planeswalkers they control
    /// up to twice each turn instead of once (CR 606.3 override).
    ActivateControlledLoyaltyTwice,
    /// `permission.action.self-loyalty-instant.v1`
    /// Controller may activate this permanent's loyalty abilities on any player's
    /// turn any time they could cast an instant (still subject to turn limit).
    ActivateSourceLoyaltyAtInstant,
    /// `permission.action.entered-self-loyalty-instant.v1`
    /// As long as this permanent entered the battlefield this turn, controller
    /// may activate its loyalty abilities any time they could cast an instant
    /// (still subject to turn limit).
    ActivateEnteredSourceLoyaltyAtInstant,
    /// `permission.action.library-top-action.v2` (`qualifier: "opponent_more_lands"`,
    /// unqualified land-only queries)
    /// As long as an opponent controls more lands than the controller, controller
    /// may play lands from the top of their library.
    LibraryTopLandPlayOpponentMoreLands,
    /// `permission.action.library-top-action.v2` (`qualifier: "distinct_creature_powers"`,
    /// unqualified creature spell query; *Augur of Autumn*).
    /// As long as controller controls three or more creatures with different powers,
    /// controller may cast creature spells from the top of their library.
    LibraryTopCreatureSpellDistinctPowers,
    /// `permission.action.library-top-action.v2` (`qualifier: "minimum_spell_mana_value"`,
    /// unqualified land + nonland queries; *Glarb, Calamity's Augur*).
    /// Controller may play lands and cast spells with mana value `minimum` or greater
    /// from the top of their library.
    LibraryTopLandAndMinManaValueSpell { minimum: u32 },
    /// `permission.action.library-top-action.v2` (`qualifier: "artifact_or_colorless_spell"`,
    /// artifact + colorless nonland queries; *Mystic Forge*).
    /// Controller may cast artifact spells and colorless spells from the top of their library.
    LibraryTopArtifactOrColorlessSpell,
    /// `permission.action.library-top-action.v2` (`qualifier: "chosen_creature_type"`,
    /// unqualified creature spell query; *Realmwalker*).
    /// Controller may cast creature spells of the source's chosen creature type from
    /// the top of their library.
    LibraryTopChosenCreatureTypeSpell,
    /// `permission.action.library-top-action.v2` (`qualifier: "attached_to_creature"`,
    /// unqualified creature spell query; *Summoning Materia*).
    /// As long as the source is attached to a creature, controller may cast creature
    /// spells from the top of their library.
    LibraryTopCreatureSpellWhenAttachedToCreature,
    /// `permission.action.library-top-action.v2` (`qualifier: "attached_to_creature"`,
    /// unqualified land + nonland queries; *The Reality Chip*).
    /// As long as the source is attached to a creature, controller may play lands and
    /// cast spells from the top of their library.
    LibraryTopAnyWhenAttachedToCreature,
    /// `permission.action.library-top-action.v2` (`qualifier: "source_attacked_this_turn"`,
    /// unqualified land + nonland queries; *The Lunar Whale*).
    /// As long as the source attacked this turn, controller may play the top card of
    /// their library.
    LibraryTopAnyWhenSourceAttackedThisTurn,
    /// `permission.action.library-top-action.v2` (`qualifier: "controller_cast_this_turn"`,
    /// unqualified land + nonland queries; *Fortune Teller's Talent*).
    /// As long as controller has cast a spell this turn, controller may play cards from
    /// the top of their library.
    LibraryTopAnyWhenControllerCastThisTurn,
}

impl ActionPermissionRule {
    pub const fn requires_v6(self) -> bool {
        true
    }

    pub fn validate(self) -> Result<(), Error> {
        match self {
            Self::LibraryTopLandAndMinManaValueSpell { minimum: 0 } => Err(Error::new(
                ErrorCode::InvalidArtifact,
                "library-top minimum_spell_mana_value requires a positive minimum",
            )),
            _ => Ok(()),
        }
    }
}

fn is_active_battlefield_object(state: &State, card_ref: ObjectRef) -> bool {
    let Ok(card) = state.object(card_ref) else {
        return false;
    };
    card.zone == Zone::Battlefield
        && !card.phased_out
        && !card.face_down
        && state.synthetic_token_form(card_ref).is_none()
}

fn controller_has_battlefield_rule(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    expected: ActionPermissionRule,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 {
        return Ok(false);
    }
    if !state.player(actor).is_ok_and(|player| player.in_game) {
        return Ok(false);
    }
    let frame = CharacteristicRead::new(state, catalog);
    for card in state.battlefield() {
        if card.controller != actor {
            continue;
        }
        let card_ref = card.reference();
        if !is_active_battlefield_object(state, card_ref) {
            continue;
        }
        let Some(active) = active_source_abilities(&frame, card_ref)? else {
            continue;
        };
        if active.programs.iter().any(|program| {
            crate::game::layers::component_ability_active(
                state,
                card,
                active.registry_owner,
                &program.id,
            ) && matches!(
                program.kind,
                AbilityKind::ActionPermissionRule { rule } if rule == expected
            )
        }) {
            return Ok(true);
        }
    }
    Ok(false)
}

/// Returns `true` iff `candidate` is a live Forest land card in `actor`'s own
/// graveyard and `actor` controls an active battlefield
/// [`ActionPermissionRule::ForestPlayOwnGraveyard`] source.
pub fn can_play_forest_from_own_graveyard(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    candidate: ObjectRef,
) -> Result<bool, Error> {
    if !controller_has_battlefield_rule(
        state,
        catalog,
        actor,
        ActionPermissionRule::ForestPlayOwnGraveyard,
    )? {
        return Ok(false);
    }
    let Ok(card) = state.object(candidate) else {
        return Ok(false);
    };
    if card.zone != Zone::Graveyard
        || card.owner != actor
        || card.physical.is_none()
        || card.face_down
        || card.phased_out
    {
        return Ok(false);
    }
    let Some(definition) = catalog.card(&card.definition) else {
        return Ok(false);
    };
    Ok(definition.has_type(CardType::Land)
        && definition
            .subtypes
            .iter()
            .any(|subtype| subtype.eq_ignore_ascii_case("Forest")))
}

/// Returns `true` iff `actor` controls an active battlefield
/// [`ActionPermissionRule::ActivateControlledCreatureAsHaste`] source.
pub fn can_activate_controlled_creature_as_haste(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<bool, Error> {
    controller_has_battlefield_rule(
        state,
        catalog,
        actor,
        ActionPermissionRule::ActivateControlledCreatureAsHaste,
    )
}

/// Returns the per-turn loyalty activation cap for planeswalkers controlled by
/// `actor`: `2` while `actor` controls an active battlefield
/// [`ActionPermissionRule::ActivateControlledLoyaltyTwice`] source, otherwise `1`.
pub fn controlled_planeswalker_loyalty_cap(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<u32, Error> {
    if controller_has_battlefield_rule(
        state,
        catalog,
        actor,
        ActionPermissionRule::ActivateControlledLoyaltyTwice,
    )? {
        Ok(2)
    } else {
        Ok(1)
    }
}

/// Returns `true` iff `source` is an active battlefield permanent with
/// [`ActionPermissionRule::ActivateSourceLoyaltyAtInstant`].
pub fn source_has_self_loyalty_instant(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 || !is_active_battlefield_object(state, source) {
        return Ok(false);
    }
    let Ok(card) = state.object(source) else {
        return Ok(false);
    };
    if !state
        .player(card.controller)
        .is_ok_and(|player| player.in_game)
    {
        return Ok(false);
    }
    let frame = CharacteristicRead::new(state, catalog);
    let Some(active) = active_source_abilities(&frame, source)? else {
        return Ok(false);
    };
    Ok(active.programs.iter().any(|program| {
        crate::game::layers::component_ability_active(
            state,
            card,
            active.registry_owner,
            &program.id,
        ) && match program.kind {
        AbilityKind::ActionPermissionRule {
            rule: ActionPermissionRule::ActivateSourceLoyaltyAtInstant,
        } => true,
        AbilityKind::ActionPermissionRule {
            rule: ActionPermissionRule::ActivateEnteredSourceLoyaltyAtInstant,
        } => {
            let turn = state.turn_sequence();
            turn > 0 && card.entered_on == turn
        }
        _ => false,
    }
    }))
}

/// Returns `true` iff at least one live opponent controls strictly more phased-in
/// lands on the battlefield than `actor` (layer-aware via [`CharacteristicRead`]).
pub fn opponent_controls_more_lands(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<bool, Error> {
    if !state.player(actor).is_ok_and(|player| player.in_game) {
        return Ok(false);
    }
    let frame = CharacteristicRead::new(state, catalog);
    let mut actor_lands: u64 = 0;
    let mut opponent_lands = std::collections::BTreeMap::<SeatId, u64>::new();
    for card in state.battlefield() {
        if card.phased_out {
            continue;
        }
        if !state
            .player(card.controller)
            .is_ok_and(|player| player.in_game)
        {
            continue;
        }
        let Some(facts) = frame.current(card.reference())? else {
            continue;
        };
        if !facts.has_type(CardType::Land) {
            continue;
        }
        if card.controller == actor {
            actor_lands = actor_lands.saturating_add(1);
        } else {
            let count = opponent_lands.entry(card.controller).or_insert(0);
            *count = count.saturating_add(1);
        }
    }
    Ok(opponent_lands.values().any(|&count| count > actor_lands))
}

/// Returns `true` iff `actor` controls an active battlefield
/// [`ActionPermissionRule::LibraryTopLandPlayOpponentMoreLands`] source AND at
/// least one live opponent currently controls strictly more lands than `actor`.
pub fn has_battlefield_opponent_more_lands_top_library_land_permission(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<bool, Error> {
    if !controller_has_battlefield_rule(
        state,
        catalog,
        actor,
        ActionPermissionRule::LibraryTopLandPlayOpponentMoreLands,
    )? {
        return Ok(false);
    }
    opponent_controls_more_lands(state, catalog, actor)
}

fn source_attached_to_creature(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
) -> Result<bool, Error> {
    let Some(link) = current_object_attachment(state, source)? else {
        return Ok(false);
    };
    let frame = CharacteristicRead::new(state, catalog);
    Ok(frame
        .current(link.recipient)?
        .is_some_and(|facts| facts.has_type(CardType::Creature)))
}

fn source_attacked_this_turn(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
) -> Result<bool, Error> {
    public_condition_holds(
        state,
        catalog,
        &PublicCondition::SourceAttackedThisTurn,
        MatchContext {
            controller: actor,
            source: Some(source),
        },
        None,
    )
}

fn controller_controls_distinct_creature_powers(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    minimum: u32,
) -> Result<bool, Error> {
    public_condition_holds(
        state,
        catalog,
        &PublicCondition::ControllerControlsDistinctCreaturePowersAtLeast { minimum },
        MatchContext {
            controller: actor,
            source: Some(source),
        },
        None,
    )
}

fn controller_cast_spell_this_turn(state: &State, actor: SeatId) -> bool {
    events::journal(state)
        .iter()
        .rev()
        .take_while(|event| {
            !matches!(
                event.kind,
                EventKind::Scheduler(SchedulerEvent::TurnBegan { .. })
            )
        })
        .any(|event| matches!(event.kind, EventKind::SpellCast { seat, .. } if seat == actor))
}

fn face_has_all_creature_types(face: CardFaceRef<'_>) -> bool {
    if face.keywords.contains(&Keyword::Changeling) {
        return true;
    }
    face.abilities.iter().any(|ability| {
        let matches_modifier = |modifier: &QualifiedContinuousModifier| {
            modifier.all_creature_types
                && matches!(
                    modifier.base.recipients,
                    RecipientBinding::SourceAllZones { .. }
                )
        };
        match &ability.kind {
            AbilityKind::QualifiedContinuous { modifier } => matches_modifier(modifier),
            AbilityKind::QualifiedContinuousGroup { modifiers } => {
                modifiers.iter().any(matches_modifier)
            }
            _ => false,
        }
    })
}

fn face_matches_chosen_creature_type(
    state: &State,
    source: ObjectRef,
    face: CardFaceRef<'_>,
) -> bool {
    if !face.has_type(CardType::Creature) {
        return false;
    }
    let Some(chosen) = state.chosen_creature_type(source) else {
        return false;
    };
    face_has_all_creature_types(face)
        || face
            .subtypes
            .iter()
            .any(|subtype| subtype.eq_ignore_ascii_case(chosen))
}

fn face_is_artifact_or_colorless(face: CardFaceRef<'_>) -> bool {
    if face.has_type(CardType::Land) {
        return false;
    }
    face.has_type(CardType::Artifact)
        || face.colors.is_empty()
        || face.keywords.contains(&Keyword::Devoid)
}

fn face_mana_value(face: CardFaceRef<'_>) -> u32 {
    face.mana_cost.map_or(0, |cost| {
        u32::from(cost.generic) + cost.colored.into_iter().map(u32::from).sum::<u32>()
    })
}

/// Returns `true` iff `actor` controls an active battlefield
/// [`ActionPermissionRule`] that currently authorizes playing a land from the
/// top of `actor`'s own library.
pub fn has_battlefield_top_library_land_action_permission(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 {
        return Ok(false);
    }
    if !state.player(actor).is_ok_and(|player| player.in_game) {
        return Ok(false);
    }
    let frame = CharacteristicRead::new(state, catalog);
    let mut opponent_more_lands: Option<bool> = None;
    let mut cast_this_turn: Option<bool> = None;
    for card in state.battlefield() {
        if card.controller != actor {
            continue;
        }
        let card_ref = card.reference();
        if !is_active_battlefield_object(state, card_ref) {
            continue;
        }
        let Some(active) = active_source_abilities(&frame, card_ref)? else {
            continue;
        };
        for program in active.programs {
            if !crate::game::layers::component_ability_active(
                state,
                card,
                active.registry_owner,
                &program.id,
            ) {
                continue;
            }
            let AbilityKind::ActionPermissionRule { rule } = program.kind else {
                continue;
            };
            let allowed = match rule {
                ActionPermissionRule::LibraryTopLandPlayOpponentMoreLands => {
                    if let Some(cached) = opponent_more_lands {
                        cached
                    } else {
                        let computed = opponent_controls_more_lands(state, catalog, actor)?;
                        opponent_more_lands = Some(computed);
                        computed
                    }
                }
                ActionPermissionRule::LibraryTopLandAndMinManaValueSpell { .. } | ActionPermissionRule::LibraryTopLife => true,
                ActionPermissionRule::LibraryTopAnyWhenAttachedToCreature => {
                    source_attached_to_creature(state, catalog, card_ref)?
                }
                ActionPermissionRule::LibraryTopAnyWhenSourceAttackedThisTurn => {
                    source_attacked_this_turn(state, catalog, actor, card_ref)?
                }
                ActionPermissionRule::LibraryTopAnyWhenControllerCastThisTurn => {
                    if let Some(cached) = cast_this_turn {
                        cached
                    } else {
                        let computed = controller_cast_spell_this_turn(state, actor);
                        cast_this_turn = Some(computed);
                        computed
                    }
                }
                ActionPermissionRule::ForestPlayOwnGraveyard
                | ActionPermissionRule::ActivateControlledCreatureAsHaste
                | ActionPermissionRule::ActivateControlledLoyaltyTwice
                | ActionPermissionRule::ActivateSourceLoyaltyAtInstant
                | ActionPermissionRule::ActivateEnteredSourceLoyaltyAtInstant
                | ActionPermissionRule::LibraryTopCreatureSpellDistinctPowers
                | ActionPermissionRule::LibraryTopArtifactOrColorlessSpell
                | ActionPermissionRule::LibraryTopChosenCreatureTypeSpell
                | ActionPermissionRule::LibraryTopCreatureSpellWhenAttachedToCreature
                | ActionPermissionRule::OpeningHandExileRedraw => false,
            };
            if allowed {
                return Ok(true);
            }
        }
    }
    Ok(false)
}

/// Returns `true` iff `actor` controls an active battlefield
/// [`ActionPermissionRule`] that currently authorizes casting `face` as a spell
/// from the top of `actor`'s own library.
///
/// Note: mana-value checks use the castable face's printed mana cost with X = 0
/// (CR 202.3e off-stack check).
pub fn has_battlefield_top_library_spell_permission(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    face: CardFaceRef<'_>,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 || face.has_type(CardType::Land) {
        return Ok(false);
    }
    if !state.player(actor).is_ok_and(|player| player.in_game) {
        return Ok(false);
    }
    let frame = CharacteristicRead::new(state, catalog);
    let mut cast_this_turn: Option<bool> = None;
    for card in state.battlefield() {
        if card.controller != actor {
            continue;
        }
        let card_ref = card.reference();
        if !is_active_battlefield_object(state, card_ref) {
            continue;
        }
        let Some(active) = active_source_abilities(&frame, card_ref)? else {
            continue;
        };
        for program in active.programs {
            if !crate::game::layers::component_ability_active(
                state,
                card,
                active.registry_owner,
                &program.id,
            ) {
                continue;
            }
            if matches!(&program.kind, AbilityKind::CastPermission {
                permission: crate::game::artifacts::CastPermission::PlayFromTopOfLibrary {
                    filter: crate::game::artifacts::cast_permissions::TopOfLibraryFilter::NoncreatureOrSpider,
                }
            }) && crate::game::artifacts::cast_permissions::is_noncreature_or_spider_spell(
                face.card_types, face.subtypes, face.keywords,
            ) {
                return Ok(true);
            }
            // The v1 query lowerer emits CastPermission, while conditional
            // v2 queries use ActionPermissionRule. Test the selected face
            // only after current controller and Class eligibility checks.
            if let AbilityKind::CastPermission {
                permission: crate::game::artifacts::CastPermission::PlayFromTopOfLibrary {
                    filter: crate::game::artifacts::cast_permissions::TopOfLibraryFilter::CardType {
                        card_type: CardType::Creature,
                    },
                },
            } = &program.kind
                && face.has_type(CardType::Creature)
            {
                return Ok(true);
            }
            let AbilityKind::ActionPermissionRule { rule } = program.kind else {
                continue;
            };
            let allowed = match rule {
                ActionPermissionRule::LibraryTopCreatureSpellDistinctPowers => {
                    face.has_type(CardType::Creature)
                        && controller_controls_distinct_creature_powers(
                            state, catalog, actor, card_ref, 3,
                        )?
                }
                ActionPermissionRule::LibraryTopLandAndMinManaValueSpell { minimum } => {
                    face_mana_value(face) >= minimum
                }
                ActionPermissionRule::LibraryTopArtifactOrColorlessSpell => {
                    face_is_artifact_or_colorless(face)
                }
                ActionPermissionRule::LibraryTopChosenCreatureTypeSpell => {
                    face_matches_chosen_creature_type(state, card_ref, face)
                }
                ActionPermissionRule::LibraryTopCreatureSpellWhenAttachedToCreature => {
                    face.has_type(CardType::Creature)
                        && source_attached_to_creature(state, catalog, card_ref)?
                }
                ActionPermissionRule::LibraryTopAnyWhenAttachedToCreature => {
                    source_attached_to_creature(state, catalog, card_ref)?
                }
                ActionPermissionRule::LibraryTopAnyWhenSourceAttackedThisTurn => {
                    source_attacked_this_turn(state, catalog, actor, card_ref)?
                }
                ActionPermissionRule::LibraryTopAnyWhenControllerCastThisTurn => {
                    if let Some(cached) = cast_this_turn {
                        cached
                    } else {
                        let computed = controller_cast_spell_this_turn(state, actor);
                        cast_this_turn = Some(computed);
                        computed
                    }
                }
                ActionPermissionRule::ForestPlayOwnGraveyard
                | ActionPermissionRule::ActivateControlledCreatureAsHaste
                | ActionPermissionRule::ActivateControlledLoyaltyTwice
                | ActionPermissionRule::ActivateSourceLoyaltyAtInstant
                | ActionPermissionRule::ActivateEnteredSourceLoyaltyAtInstant
                | ActionPermissionRule::LibraryTopLandPlayOpponentMoreLands
                | ActionPermissionRule::LibraryTopLife
                | ActionPermissionRule::OpeningHandExileRedraw => false,
            };
            if allowed {
                return Ok(true);
            }
        }
    }
    Ok(false)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, CardDefinition, CardProvenance, ManaCost, fixture_ability,
        fixture_catalog_v6,
    };
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    const FOREST: &str = "6c000000-0000-0000-0000-000000000001";
    const ISLAND: &str = "6c000000-0000-0000-0000-000000000002";
    const FOREST_ENABLER: &str = "6c000000-0000-0000-0000-000000000003";
    const HASTE_ENABLER: &str = "6c000000-0000-0000-0000-000000000004";
    const LOYALTY_TWICE: &str = "6c000000-0000-0000-0000-000000000005";
    const SELF_LOYALTY_INSTANT: &str = "6c000000-0000-0000-0000-000000000006";
    const VERGE_ENABLER: &str = "6c000000-0000-0000-0000-000000000007";

    fn card_def(
        id: &str,
        name: &str,
        types: Vec<CardType>,
        subtypes: Vec<&str>,
        abilities: Vec<AbilityDefinition>,
    ) -> CardDefinition {
        let pin = "2".repeat(64);
        let mana_cost = (!types.contains(&CardType::Land)).then_some(ManaCost {
            generic: 1,
            colored: [0; 6],
        });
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
            subtypes: subtypes.into_iter().map(str::to_owned).collect(),
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost,
            aura_enchant: None,
            abilities,
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn rule_card(id: &str, name: &str, card_type: CardType, rule: ActionPermissionRule) -> CardDefinition {
        card_def(
            id,
            name,
            vec![card_type],
            Vec::new(),
            vec![
                fixture_ability(format!("{id}:spell"), AbilityKind::Spell, Vec::new(), Vec::new()),
                fixture_ability(
                    format!("{id}:rule"),
                    AbilityKind::ActionPermissionRule { rule },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
        )
    }

    fn make_card(def: &str, owner: SeatId, zone: Zone) -> FixtureCard {
        FixtureCard {
            definition: def.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        }
    }

    fn basic_land_mana_ability(id: &str, bundle: [u32; 6]) -> AbilityDefinition {
        use crate::game::artifacts::{
            ActivationAccess, ActivationCost, ActivationRequirements, ActivationResult,
            ActivationSpec, ActivationTiming, ManaCost, ManaOutput,
        };
        fixture_ability(
            format!("{id}:mana"),
            AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 0,
                            colored: [0; 6],
                        },
                        tap_source: true,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Mana(ManaOutput::FixedBundle(bundle)),
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            },
            Vec::new(),
            Vec::new(),
        )
    }

    fn test_catalog() -> Catalog {
        fixture_catalog_v6(vec![
            card_def(
                FOREST,
                "Forest",
                vec![CardType::Land],
                vec!["Forest"],
                vec![basic_land_mana_ability(FOREST, [0, 0, 0, 0, 1, 0])],
            ),
            card_def(
                ISLAND,
                "Island",
                vec![CardType::Land],
                vec!["Island"],
                vec![basic_land_mana_ability(ISLAND, [0, 1, 0, 0, 0, 0])],
            ),
            rule_card(
                FOREST_ENABLER,
                "Forest Graveyard Enabler",
                CardType::Creature,
                ActionPermissionRule::ForestPlayOwnGraveyard,
            ),
            rule_card(
                HASTE_ENABLER,
                "Activate As Haste Enabler",
                CardType::Artifact,
                ActionPermissionRule::ActivateControlledCreatureAsHaste,
            ),
            rule_card(
                LOYALTY_TWICE,
                "Loyalty Twice Enabler",
                CardType::Enchantment,
                ActionPermissionRule::ActivateControlledLoyaltyTwice,
            ),
            rule_card(
                SELF_LOYALTY_INSTANT,
                "Self Loyalty Instant PW",
                CardType::Planeswalker,
                ActionPermissionRule::ActivateSourceLoyaltyAtInstant,
            ),
            rule_card(
                VERGE_ENABLER,
                "Opponent More Lands Enabler",
                CardType::Creature,
                ActionPermissionRule::LibraryTopLandPlayOpponentMoreLands,
            ),
        ])
        .unwrap()
    }

    #[test]
    fn action_permission_rule_serde_roundtrip() {
        for rule in [
            ActionPermissionRule::ForestPlayOwnGraveyard,
            ActionPermissionRule::ActivateControlledCreatureAsHaste,
            ActionPermissionRule::ActivateControlledLoyaltyTwice,
            ActionPermissionRule::ActivateSourceLoyaltyAtInstant,
            ActionPermissionRule::LibraryTopLandPlayOpponentMoreLands,
            ActionPermissionRule::LibraryTopCreatureSpellDistinctPowers,
            ActionPermissionRule::LibraryTopLandAndMinManaValueSpell { minimum: 4 },
            ActionPermissionRule::LibraryTopArtifactOrColorlessSpell,
            ActionPermissionRule::LibraryTopChosenCreatureTypeSpell,
            ActionPermissionRule::LibraryTopCreatureSpellWhenAttachedToCreature,
            ActionPermissionRule::LibraryTopAnyWhenAttachedToCreature,
            ActionPermissionRule::LibraryTopAnyWhenSourceAttackedThisTurn,
            ActionPermissionRule::LibraryTopAnyWhenControllerCastThisTurn,
        ] {
            let json = serde_json::to_string(&rule).unwrap();
            let decoded: ActionPermissionRule = serde_json::from_str(&json).unwrap();
            assert_eq!(decoded, rule);
            assert!(decoded.validate().is_ok());
            assert!(decoded.requires_v6());
        }
        assert!(
            ActionPermissionRule::LibraryTopLandAndMinManaValueSpell { minimum: 0 }
                .validate()
                .is_err()
        );
    }

    fn test_face_ref(def: &CardDefinition) -> CardFaceRef<'_> {
        CardFaceRef {
            name: &def.name,
            card_types: &def.card_types,
            legendary: def.legendary,
            basic: def.basic,
            snow: def.snow,
            world: def.world,
            subtypes: &def.subtypes,
            power: def.power,
            toughness: def.toughness,
            keywords: &def.keywords,
            colors: &def.colors,
            mana_cost: def.mana_cost,
            aura_enchant: def.aura_enchant.as_ref(),
            saga_final_chapter: def.saga_final_chapter,
            abilities: &def.abilities,
        }
    }

    #[test]
    fn top_noncreature_or_spider_rejects_lands_and_wrong_controllers() {
        use crate::game::artifacts::{CastPermission, cast_permissions::TopOfLibraryFilter};
        let id = "8b000000-0000-0000-0000-000000000099";
        let grant = card_def(id, "Top gate", vec![CardType::Enchantment], vec![], vec![
            fixture_ability(format!("{id}:spell"), AbilityKind::Spell, vec![], vec![]),
            fixture_ability(format!("{id}:top"), AbilityKind::CastPermission {
                permission: CastPermission::PlayFromTopOfLibrary {
                    filter: TopOfLibraryFilter::NoncreatureOrSpider,
                },
            }, vec![], vec![]),
        ]);
        let catalog = fixture_catalog_v6(vec![grant]).unwrap();
        let state = State::from_fixture(&catalog, Fixture {
            game_id: "top-filter".into(), seed: 3, first_player: SeatId(0),
            config: GameConfig::default(),
            players: vec![
                FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 },
            ],
            cards: vec![make_card(id, SeatId(0), Zone::Battlefield)],
        }).unwrap();
        for (kind, subtype, expected) in [
            (CardType::Creature,"Spider",true), (CardType::Creature,"Cat",false),
            (CardType::Sorcery,"Lesson",true), (CardType::Land,"Spider",false),
        ] {
            let subject = card_def("test", "Top", vec![kind], vec![subtype], vec![]);
            for seat in [SeatId(0), SeatId(1)] {
                assert_eq!(has_battlefield_top_library_spell_permission(
                    &state, &catalog, seat, test_face_ref(&subject),
                ).unwrap(), expected && seat == SeatId(0));
            }
        }
    }

    #[test]
    fn library_top_creature_permission_obeys_class_level_and_controller() {
        use crate::game::artifacts::{CastPermission, cast_permissions::TopOfLibraryFilter};
        let id = "8b000000-0000-0000-0000-000000000011";
        let child = format!("{id}:top");
        let class = card_def(id, "Test Class", vec![CardType::Enchantment], vec!["class"], vec![
            fixture_ability(format!("{id}:spell"), AbilityKind::Spell, vec![], vec![]),
            fixture_ability(format!("{id}:level"), AbilityKind::ClassLevelScope {
                minimum_level: 3, child_ability_ids: vec![child.clone()],
            }, vec![], vec![]),
            fixture_ability(child, AbilityKind::CastPermission {
                permission: CastPermission::PlayFromTopOfLibrary {
                    filter: TopOfLibraryFilter::CardType { card_type: CardType::Creature },
                },
            }, vec![], vec![]),
        ]);
        let catalog = fixture_catalog_v6(vec![class.clone()]).unwrap();
        let creature = card_def("host", "Test creature", vec![CardType::Creature], vec![], vec![]);
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "class-top".into(), seed: 3, first_player: SeatId(0),
            config: GameConfig::default(),
            players: vec![
                FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 },
            ],
            cards: vec![make_card(id, SeatId(0), Zone::Battlefield)],
        }).unwrap();
        let source = state.battlefield().next().unwrap().reference();
        let allowed = |state: &State, actor, card: &CardDefinition| {
            has_battlefield_top_library_spell_permission(state, &catalog, actor, test_face_ref(card)).unwrap()
        };
        for (expected, level) in [(None, 2), (Some(2), 3)] {
            assert!(!allowed(&state, SeatId(0), &creature));
            state.commit_permanent_status_change(
                source, crate::game::layers::PermanentStatusChange::SetClassLevel { expected, level },
            ).unwrap();
        }
        assert!(allowed(&state, SeatId(0), &creature));
        assert!(!allowed(&state, SeatId(1), &creature));
        assert!(!allowed(&state, SeatId(0), &class));
    }

    #[test]
    fn library_top_v2_coven_mv_artifact_colorless_and_chosen_type() {
        use crate::game::artifacts::{Keyword, ManaColor, Operation};
        use crate::game::state::ObjectKind;

        const AUGUR: &str = "8b000000-0000-0000-0000-000000000001";
        const GLARB: &str = "8b000000-0000-0000-0000-000000000002";
        const FORGE: &str = "8b000000-0000-0000-0000-000000000003";
        const REALMWALKER: &str = "8b000000-0000-0000-0000-000000000004";
        const SMALL_ELF: &str = "8b000000-0000-0000-0000-000000000005";
        const BIG_BEAST: &str = "8b000000-0000-0000-0000-000000000006";
        const ARTIFACT_ROCK: &str = "8b000000-0000-0000-0000-000000000007";
        const DEVOID_SPELL: &str = "8b000000-0000-0000-0000-000000000008";
        const CHANGELING: &str = "8b000000-0000-0000-0000-000000000009";
        const GREEN_SORCERY: &str = "8b000000-0000-0000-0000-00000000000a";

        let mut small_elf = card_def(
            SMALL_ELF,
            "Small Elf",
            vec![CardType::Creature],
            vec!["Elf"],
            vec![fixture_ability(format!("{SMALL_ELF}:spell"), AbilityKind::Spell, vec![], vec![])],
        );
        small_elf.power = Some(1);
        small_elf.toughness = Some(1);
        small_elf.colors = vec![ManaColor::Green];
        small_elf.color_identity = vec![ManaColor::Green];
        small_elf.mana_cost = Some(ManaCost { generic: 0, colored: [0, 0, 0, 0, 1, 0] });

        let mut big_beast = card_def(
            BIG_BEAST,
            "Big Beast",
            vec![CardType::Creature],
            vec!["Beast"],
            vec![fixture_ability(format!("{BIG_BEAST}:spell"), AbilityKind::Spell, vec![], vec![])],
        );
        big_beast.power = Some(4);
        big_beast.toughness = Some(4);
        big_beast.colors = vec![ManaColor::Green];
        big_beast.color_identity = vec![ManaColor::Green];
        big_beast.mana_cost = Some(ManaCost { generic: 3, colored: [0, 0, 0, 0, 1, 0] });

        let mut artifact_rock = card_def(
            ARTIFACT_ROCK,
            "Artifact Rock",
            vec![CardType::Artifact],
            vec![],
            vec![fixture_ability(format!("{ARTIFACT_ROCK}:spell"), AbilityKind::Spell, vec![], vec![])],
        );
        artifact_rock.colors = vec![ManaColor::Blue];
        artifact_rock.color_identity = vec![ManaColor::Blue];
        artifact_rock.mana_cost = Some(ManaCost { generic: 1, colored: [0, 1, 0, 0, 0, 0] });

        let mut devoid_spell = card_def(
            DEVOID_SPELL,
            "Devoid Spell",
            vec![CardType::Sorcery],
            vec![],
            vec![fixture_ability(
                format!("{DEVOID_SPELL}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![Operation::GainLife { amount: 1 }],
            )],
        );
        devoid_spell.colors = vec![ManaColor::Red];
        devoid_spell.color_identity = vec![ManaColor::Red];
        devoid_spell.keywords = vec![Keyword::Devoid];
        devoid_spell.mana_cost = Some(ManaCost { generic: 2, colored: [0, 0, 0, 1, 0, 0] });

        let mut changeling = card_def(
            CHANGELING,
            "Changeling",
            vec![CardType::Creature],
            vec!["Shapeshifter"],
            vec![fixture_ability(format!("{CHANGELING}:spell"), AbilityKind::Spell, vec![], vec![])],
        );
        changeling.power = Some(2);
        changeling.toughness = Some(2);
        changeling.keywords = vec![Keyword::Changeling];

        let mut green_sorcery = card_def(
            GREEN_SORCERY,
            "Green Sorcery",
            vec![CardType::Sorcery],
            vec![],
            vec![fixture_ability(
                format!("{GREEN_SORCERY}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![Operation::GainLife { amount: 1 }],
            )],
        );
        green_sorcery.colors = vec![ManaColor::Green];
        green_sorcery.color_identity = vec![ManaColor::Green];
        green_sorcery.mana_cost = Some(ManaCost { generic: 1, colored: [0, 0, 0, 0, 1, 0] });

        let catalog = fixture_catalog_v6(vec![
            rule_card(AUGUR, "Augur Test", CardType::Creature, ActionPermissionRule::LibraryTopCreatureSpellDistinctPowers),
            rule_card(GLARB, "Glarb Test", CardType::Creature, ActionPermissionRule::LibraryTopLandAndMinManaValueSpell { minimum: 4 }),
            rule_card(FORGE, "Forge Test", CardType::Artifact, ActionPermissionRule::LibraryTopArtifactOrColorlessSpell),
            rule_card(REALMWALKER, "Realmwalker Test", CardType::Creature, ActionPermissionRule::LibraryTopChosenCreatureTypeSpell),
            small_elf.clone(),
            big_beast.clone(),
            artifact_rock.clone(),
            devoid_spell.clone(),
            changeling.clone(),
            green_sorcery.clone(),
        ])
        .unwrap();

        // Coven: 2 distinct powers (Augur 2, Small Elf 1) -> false; 3 (+ Big Beast 4) -> true.
        let base_fixture = |game_id: &str, cards: Vec<FixtureCard>| Fixture {
            game_id: game_id.into(),
            seed: 801,
            first_player: SeatId(0),
            config: GameConfig::default(),
            players: vec![
                FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 },
            ],
            cards,
        };
        let state_two = State::from_fixture(
            &catalog,
            base_fixture(
                "w8-coven-two",
                vec![
                    make_card(AUGUR, SeatId(0), Zone::Battlefield),
                    make_card(SMALL_ELF, SeatId(0), Zone::Battlefield),
                ],
            ),
        )
        .unwrap();
        assert!(!has_battlefield_top_library_spell_permission(&state_two, &catalog, SeatId(0), test_face_ref(&small_elf)).unwrap());
        let state_three = State::from_fixture(
            &catalog,
            base_fixture(
                "w8-coven-three",
                vec![
                    make_card(AUGUR, SeatId(0), Zone::Battlefield),
                    make_card(SMALL_ELF, SeatId(0), Zone::Battlefield),
                    make_card(BIG_BEAST, SeatId(0), Zone::Battlefield),
                ],
            ),
        )
        .unwrap();
        assert!(has_battlefield_top_library_spell_permission(&state_three, &catalog, SeatId(0), test_face_ref(&small_elf)).unwrap());
        assert!(!has_battlefield_top_library_spell_permission(&state_three, &catalog, SeatId(0), test_face_ref(&green_sorcery)).unwrap());

        // Glarb: lands allowed; mv 1/2/3 rejected; mv 4 allowed.
        let state_glarb = State::from_fixture(
            &catalog,
            base_fixture("w8-glarb", vec![make_card(GLARB, SeatId(0), Zone::Battlefield)]),
        )
        .unwrap();
        assert!(has_battlefield_top_library_land_action_permission(&state_glarb, &catalog, SeatId(0)).unwrap());
        assert!(!has_battlefield_top_library_spell_permission(&state_glarb, &catalog, SeatId(0), test_face_ref(&small_elf)).unwrap());
        assert!(!has_battlefield_top_library_spell_permission(&state_glarb, &catalog, SeatId(0), test_face_ref(&devoid_spell)).unwrap());
        assert!(has_battlefield_top_library_spell_permission(&state_glarb, &catalog, SeatId(0), test_face_ref(&big_beast)).unwrap());

        // Mystic Forge: artifact and devoid/colorless allowed; colored non-artifact rejected.
        let state_forge = State::from_fixture(
            &catalog,
            base_fixture("w8-forge", vec![make_card(FORGE, SeatId(0), Zone::Battlefield)]),
        )
        .unwrap();
        assert!(!has_battlefield_top_library_land_action_permission(&state_forge, &catalog, SeatId(0)).unwrap());
        assert!(has_battlefield_top_library_spell_permission(&state_forge, &catalog, SeatId(0), test_face_ref(&artifact_rock)).unwrap());
        assert!(has_battlefield_top_library_spell_permission(&state_forge, &catalog, SeatId(0), test_face_ref(&devoid_spell)).unwrap());
        assert!(!has_battlefield_top_library_spell_permission(&state_forge, &catalog, SeatId(0), test_face_ref(&green_sorcery)).unwrap());

        // Realmwalker: no chosen type -> false; chosen "Elf" -> Elf + Changeling allowed, Beast + Sorcery rejected.
        let mut state_rw = State::from_fixture(&catalog, base_fixture("w8-realmwalker", vec![])).unwrap();
        let rw_hand = state_rw
            .insert_card(make_card(REALMWALKER, SeatId(0), Zone::Hand), ObjectKind::Card)
            .unwrap();
        let rw_bf = state_rw
            .move_object(rw_hand, Zone::Battlefield, Some(SeatId(0)))
            .unwrap();
        assert!(!has_battlefield_top_library_spell_permission(&state_rw, &catalog, SeatId(0), test_face_ref(&small_elf)).unwrap());
        state_rw.install_entry_creature_type(rw_bf, "Elf").unwrap();
        assert!(has_battlefield_top_library_spell_permission(&state_rw, &catalog, SeatId(0), test_face_ref(&small_elf)).unwrap());
        assert!(has_battlefield_top_library_spell_permission(&state_rw, &catalog, SeatId(0), test_face_ref(&changeling)).unwrap());
        assert!(!has_battlefield_top_library_spell_permission(&state_rw, &catalog, SeatId(0), test_face_ref(&big_beast)).unwrap());
        assert!(!has_battlefield_top_library_spell_permission(&state_rw, &catalog, SeatId(0), test_face_ref(&green_sorcery)).unwrap());
    }

    #[test]
    fn library_top_v2_attached_attacked_and_cast_this_turn() {
        use crate::game::combat::{AttackAssignment, CombatEvent};
        use crate::game::state::AttachmentTarget;

        const MATERIA: &str = "8b000000-0000-0000-0000-000000000011";
        const CHIP: &str = "8b000000-0000-0000-0000-000000000012";
        const WHALE: &str = "8b000000-0000-0000-0000-000000000013";
        const TALENT: &str = "8b000000-0000-0000-0000-000000000014";
        const BEAR: &str = "8b000000-0000-0000-0000-000000000015";
        const BOLT: &str = "8b000000-0000-0000-0000-000000000016";

        let bear = card_def(
            BEAR,
            "Bear",
            vec![CardType::Creature],
            vec!["Bear"],
            vec![fixture_ability(format!("{BEAR}:spell"), AbilityKind::Spell, vec![], vec![])],
        );
        let bolt = card_def(
            BOLT,
            "Bolt",
            vec![CardType::Instant],
            vec![],
            vec![fixture_ability(
                format!("{BOLT}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![crate::game::artifacts::Operation::GainLife { amount: 1 }],
            )],
        );
        let catalog = fixture_catalog_v6(vec![
            rule_card(MATERIA, "Materia Test", CardType::Artifact, ActionPermissionRule::LibraryTopCreatureSpellWhenAttachedToCreature),
            rule_card(CHIP, "Chip Test", CardType::Artifact, ActionPermissionRule::LibraryTopAnyWhenAttachedToCreature),
            rule_card(WHALE, "Whale Test", CardType::Artifact, ActionPermissionRule::LibraryTopAnyWhenSourceAttackedThisTurn),
            rule_card(TALENT, "Talent Test", CardType::Enchantment, ActionPermissionRule::LibraryTopAnyWhenControllerCastThisTurn),
            bear.clone(),
            bolt.clone(),
        ])
        .unwrap();

        // Attached qualifier: unattached = false; attached to live creature = true.
        let mut state_att = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w8-attached".into(),
                seed: 802,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "A".into(), life: 40 },
                    FixturePlayer { label: "B".into(), life: 40 },
                ],
                cards: vec![
                    make_card(MATERIA, SeatId(0), Zone::Battlefield),
                    make_card(BEAR, SeatId(0), Zone::Battlefield),
                ],
            },
        )
        .unwrap();
        let bf = state_att.objects_in(SeatId(0), Zone::Battlefield).to_vec();
        let materia_ref = state_att.card(bf[0]).unwrap().reference();
        let bear_ref = state_att.card(bf[1]).unwrap().reference();
        assert!(!has_battlefield_top_library_spell_permission(&state_att, &catalog, SeatId(0), test_face_ref(&bear)).unwrap());
        state_att.object_mut(materia_ref).unwrap().attached_to = Some(AttachmentTarget::Object(bear_ref));
        state_att.object_mut(bear_ref).unwrap().attachments.insert(materia_ref);
        assert!(has_battlefield_top_library_spell_permission(&state_att, &catalog, SeatId(0), test_face_ref(&bear)).unwrap());
        assert!(!has_battlefield_top_library_spell_permission(&state_att, &catalog, SeatId(0), test_face_ref(&bolt)).unwrap());
        assert!(!has_battlefield_top_library_land_action_permission(&state_att, &catalog, SeatId(0)).unwrap());

        let mut state_chip = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w8-chip".into(),
                seed: 803,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "A".into(), life: 40 },
                    FixturePlayer { label: "B".into(), life: 40 },
                ],
                cards: vec![
                    make_card(CHIP, SeatId(0), Zone::Battlefield),
                    make_card(BEAR, SeatId(0), Zone::Battlefield),
                ],
            },
        )
        .unwrap();
        let bf = state_chip.objects_in(SeatId(0), Zone::Battlefield).to_vec();
        let chip_ref = state_chip.card(bf[0]).unwrap().reference();
        let bear_ref = state_chip.card(bf[1]).unwrap().reference();
        state_chip.object_mut(chip_ref).unwrap().attached_to = Some(AttachmentTarget::Object(bear_ref));
        state_chip.object_mut(bear_ref).unwrap().attachments.insert(chip_ref);
        assert!(has_battlefield_top_library_land_action_permission(&state_chip, &catalog, SeatId(0)).unwrap());
        assert!(has_battlefield_top_library_spell_permission(&state_chip, &catalog, SeatId(0), test_face_ref(&bolt)).unwrap());

        // Source attacked this turn (exact ObjectRef incarnation + turn boundary).
        let mut state_whale = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w8-whale".into(),
                seed: 804,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "A".into(), life: 40 },
                    FixturePlayer { label: "B".into(), life: 40 },
                ],
                cards: vec![make_card(WHALE, SeatId(0), Zone::Battlefield)],
            },
        )
        .unwrap();
        let whale_ref = state_whale.card(state_whale.objects_in(SeatId(0), Zone::Battlefield)[0]).unwrap().reference();
        state_whale.scheduler.turn.number = 1;
        state_whale.scheduler.turn.active = SeatId(0);
        events::emit(&mut state_whale, EventKind::Scheduler(SchedulerEvent::TurnBegan { active: SeatId(0), number: 1 })).unwrap();
        assert!(!has_battlefield_top_library_land_action_permission(&state_whale, &catalog, SeatId(0)).unwrap());
        assert!(!has_battlefield_top_library_spell_permission(&state_whale, &catalog, SeatId(0), test_face_ref(&bolt)).unwrap());
        events::emit(
            &mut state_whale,
            EventKind::Combat(CombatEvent::AttackersDeclared {
                player: SeatId(0),
                attackers: vec![AttackAssignment {
                    attacker: whale_ref,
                    defender: SeatId(1),
                    permanent: None,
                }],
                declaration: None,
            }),
        )
        .unwrap();
        assert!(has_battlefield_top_library_land_action_permission(&state_whale, &catalog, SeatId(0)).unwrap());
        assert!(has_battlefield_top_library_spell_permission(&state_whale, &catalog, SeatId(0), test_face_ref(&bolt)).unwrap());
        state_whale.scheduler.turn.number = 2;
        state_whale.scheduler.turn.active = SeatId(1);
        events::emit(&mut state_whale, EventKind::Scheduler(SchedulerEvent::TurnBegan { active: SeatId(1), number: 2 })).unwrap();
        assert!(!has_battlefield_top_library_land_action_permission(&state_whale, &catalog, SeatId(0)).unwrap());

        // Controller cast a spell this turn.
        let mut state_talent = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w8-talent".into(),
                seed: 805,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "A".into(), life: 40 },
                    FixturePlayer { label: "B".into(), life: 40 },
                ],
                cards: vec![make_card(TALENT, SeatId(0), Zone::Battlefield)],
            },
        )
        .unwrap();
        let talent_ref = state_talent.card(state_talent.objects_in(SeatId(0), Zone::Battlefield)[0]).unwrap().reference();
        events::emit(&mut state_talent, EventKind::Scheduler(SchedulerEvent::TurnBegan { active: SeatId(0), number: 1 })).unwrap();
        assert!(!has_battlefield_top_library_land_action_permission(&state_talent, &catalog, SeatId(0)).unwrap());
        events::emit(
            &mut state_talent,
            EventKind::SpellCast {
                seat: SeatId(1),
                source: talent_ref,
                origin: Zone::Hand,
                ability: "spell".into(),
                targets: vec![],
                spent: [0; 6],
                spent_sources: vec![],
                kicker_paid: false,
                warped: false,
                evoked: false,
                offering: None,
                announced_x: None,
                addons: vec![],
                default_destination: None,
                facts: None,
            },
        )
        .unwrap();
        assert!(!has_battlefield_top_library_land_action_permission(&state_talent, &catalog, SeatId(0)).unwrap());
        events::emit(
            &mut state_talent,
            EventKind::SpellCast {
                seat: SeatId(0),
                source: talent_ref,
                origin: Zone::Hand,
                ability: "spell".into(),
                targets: vec![],
                spent: [0; 6],
                spent_sources: vec![],
                kicker_paid: false,
                warped: false,
                evoked: false,
                offering: None,
                announced_x: None,
                addons: vec![],
                default_destination: None,
                facts: None,
            },
        )
        .unwrap();
        assert!(has_battlefield_top_library_land_action_permission(&state_talent, &catalog, SeatId(0)).unwrap());
        assert!(has_battlefield_top_library_spell_permission(&state_talent, &catalog, SeatId(0), test_face_ref(&bolt)).unwrap());
    }

    #[test]
    fn forest_play_from_own_graveyard_allows_only_own_forests() {
        let catalog = test_catalog();
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w6c-forest-gy".into(),
                seed: 1,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "A".into(), life: 40 },
                    FixturePlayer { label: "B".into(), life: 40 },
                ],
                cards: vec![
                    make_card(FOREST_ENABLER, SeatId(0), Zone::Battlefield),
                    make_card(FOREST, SeatId(0), Zone::Graveyard),
                    make_card(ISLAND, SeatId(0), Zone::Graveyard),
                    make_card(FOREST, SeatId(1), Zone::Graveyard),
                ],
            },
        )
        .unwrap();
        let p0_gy = state.objects_in(SeatId(0), Zone::Graveyard);
        let p0_forest = state.card(p0_gy[0]).unwrap().reference();
        let p0_island = state.card(p0_gy[1]).unwrap().reference();
        let p1_forest = state
            .card(state.objects_in(SeatId(1), Zone::Graveyard)[0])
            .unwrap()
            .reference();

        assert!(can_play_forest_from_own_graveyard(&state, &catalog, SeatId(0), p0_forest).unwrap());
        assert!(!can_play_forest_from_own_graveyard(&state, &catalog, SeatId(0), p0_island).unwrap());
        assert!(!can_play_forest_from_own_graveyard(&state, &catalog, SeatId(0), p1_forest).unwrap());
        assert!(!can_play_forest_from_own_graveyard(&state, &catalog, SeatId(1), p1_forest).unwrap());
    }

    #[test]
    fn haste_loyalty_cap_and_self_loyalty_instant_respect_controller_and_phasing() {
        let catalog = test_catalog();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w6c-activation-perms".into(),
                seed: 2,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "A".into(), life: 40 },
                    FixturePlayer { label: "B".into(), life: 40 },
                ],
                cards: vec![
                    make_card(HASTE_ENABLER, SeatId(0), Zone::Battlefield),
                    make_card(LOYALTY_TWICE, SeatId(0), Zone::Battlefield),
                    make_card(SELF_LOYALTY_INSTANT, SeatId(0), Zone::Battlefield),
                    make_card(FOREST, SeatId(0), Zone::Battlefield),
                ],
            },
        )
        .unwrap();
        let bf = state.objects_in(SeatId(0), Zone::Battlefield).to_vec();
        let haste_ref = state.card(bf[0]).unwrap().reference();
        let loyalty_ref = state.card(bf[1]).unwrap().reference();
        let pw_ref = state.card(bf[2]).unwrap().reference();
        let other_ref = state.card(bf[3]).unwrap().reference();

        assert!(can_activate_controlled_creature_as_haste(&state, &catalog, SeatId(0)).unwrap());
        assert!(!can_activate_controlled_creature_as_haste(&state, &catalog, SeatId(1)).unwrap());
        assert_eq!(controlled_planeswalker_loyalty_cap(&state, &catalog, SeatId(0)).unwrap(), 2);
        assert_eq!(controlled_planeswalker_loyalty_cap(&state, &catalog, SeatId(1)).unwrap(), 1);
        assert!(source_has_self_loyalty_instant(&state, &catalog, pw_ref).unwrap());
        assert!(!source_has_self_loyalty_instant(&state, &catalog, other_ref).unwrap());

        state.object_mut(haste_ref).unwrap().phased_out = true;
        state.object_mut(loyalty_ref).unwrap().phased_out = true;
        state.object_mut(pw_ref).unwrap().phased_out = true;
        assert!(!can_activate_controlled_creature_as_haste(&state, &catalog, SeatId(0)).unwrap());
        assert_eq!(controlled_planeswalker_loyalty_cap(&state, &catalog, SeatId(0)).unwrap(), 1);
        assert!(!source_has_self_loyalty_instant(&state, &catalog, pw_ref).unwrap());
    }

    #[test]
    fn opponent_more_lands_top_library_land_permission_checks_counts() {
        let catalog = test_catalog();
        let state_equal = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w6c-verge-equal".into(),
                seed: 3,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "A".into(), life: 40 },
                    FixturePlayer { label: "B".into(), life: 40 },
                ],
                cards: vec![
                    make_card(VERGE_ENABLER, SeatId(0), Zone::Battlefield),
                    make_card(FOREST, SeatId(0), Zone::Battlefield),
                    make_card(ISLAND, SeatId(1), Zone::Battlefield),
                ],
            },
        )
        .unwrap();
        assert!(
            !has_battlefield_opponent_more_lands_top_library_land_permission(
                &state_equal,
                &catalog,
                SeatId(0),
            )
            .unwrap()
        );

        let state_behind = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w6c-verge-behind".into(),
                seed: 4,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "A".into(), life: 40 },
                    FixturePlayer { label: "B".into(), life: 40 },
                ],
                cards: vec![
                    make_card(VERGE_ENABLER, SeatId(0), Zone::Battlefield),
                    make_card(FOREST, SeatId(0), Zone::Battlefield),
                    make_card(ISLAND, SeatId(1), Zone::Battlefield),
                    make_card(ISLAND, SeatId(1), Zone::Battlefield),
                ],
            },
        )
        .unwrap();
        assert!(
            has_battlefield_opponent_more_lands_top_library_land_permission(
                &state_behind,
                &catalog,
                SeatId(0),
            )
            .unwrap()
        );
        assert!(
            !has_battlefield_opponent_more_lands_top_library_land_permission(
                &state_behind,
                &catalog,
                SeatId(1),
            )
            .unwrap()
        );
    }

    #[test]
    fn entered_self_loyalty_instant_checks_entered_on_turn() {
        const ENTERED_PW: &str = "6c000000-0000-0000-0000-000000000099";
        let catalog = fixture_catalog_v6(vec![rule_card(
            ENTERED_PW,
            "Entered PW",
            CardType::Planeswalker,
            ActionPermissionRule::ActivateEnteredSourceLoyaltyAtInstant,
        )]).unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w9-entered-loyalty-instant".into(),
                seed: 9,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "A".into(), life: 40 },
                    FixturePlayer { label: "B".into(), life: 40 },
                ],
                cards: vec![make_card(ENTERED_PW, SeatId(0), Zone::Battlefield)],
            },
        )
        .unwrap();
        let bf = state.objects_in(SeatId(0), Zone::Battlefield).to_vec();
        let pw_ref = state.card(bf[0]).unwrap().reference();

        state.scheduler.turn.number = 2;
        state.object_mut(pw_ref).unwrap().entered_on = 2;
        assert!(source_has_self_loyalty_instant(&state, &catalog, pw_ref).unwrap());

        state.object_mut(pw_ref).unwrap().entered_on = 1;
        assert!(!source_has_self_loyalty_instant(&state, &catalog, pw_ref).unwrap());

        state.object_mut(pw_ref).unwrap().entered_on = 2;
        state.object_mut(pw_ref).unwrap().phased_out = true;
        assert!(!source_has_self_loyalty_instant(&state, &catalog, pw_ref).unwrap());
    }
}
