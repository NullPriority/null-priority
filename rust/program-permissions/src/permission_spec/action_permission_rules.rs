//! Versioned action-permission rule descriptors.

use np_game_types::error::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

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
    LibraryTopLandAndMinManaValueSpell {
        minimum: u32,
    },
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
