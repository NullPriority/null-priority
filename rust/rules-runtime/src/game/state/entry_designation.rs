//! Per-incarnation battlefield designation installed by an actual entry choice.

use crate::game::artifacts::{CardDefinition, EntryRule, ManaColor};
use serde::{Deserialize, Serialize};

use super::{Card, ObjectRef, SeatId, State, StateError, Zone};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SiegeMode {
    Khans,
    Dragons,
}

const MAX_CREATURE_TYPE_LEN: usize = 256;

fn is_fresh_entry_arrival(card: &Card) -> bool {
    card.zone == Zone::Battlefield
        && !card.face_down
        && !card.phased_out
        && card.manifest_arrival.is_none()
        && !card.has_left_battlefield
        && (card.incarnation > 0 || card.kind.is_synthetic())
}

impl State {
    pub fn has_entry_designation(&self, occurrence: ObjectRef) -> bool {
        let Ok(card) = self.require_battlefield_object(occurrence) else {
            return false;
        };
        !card.face_down
            && (card.chosen_color.is_some()
                || card.chosen_creature_type.is_some()
                || card.chosen_player.is_some()
                || card.chosen_opponent.is_some()
                || card.chosen_siege_mode.is_some())
    }

    pub fn chosen_color(&self, occurrence: ObjectRef) -> Option<ManaColor> {
        let card = self.require_battlefield_object(occurrence).ok()?;
        (!card.face_down).then_some(card.chosen_color).flatten()
    }

    pub fn chosen_creature_type(&self, occurrence: ObjectRef) -> Option<&str> {
        let card = self.require_battlefield_object(occurrence).ok()?;
        (!card.face_down)
            .then_some(card.chosen_creature_type.as_deref())
            .flatten()
    }

    pub fn chosen_player(&self, occurrence: ObjectRef) -> Option<SeatId> {
        let card = self.require_battlefield_object(occurrence).ok()?;
        (!card.face_down).then_some(card.chosen_player).flatten()
    }

    pub fn chosen_opponent(&self, occurrence: ObjectRef) -> Option<SeatId> {
        let card = self.require_battlefield_object(occurrence).ok()?;
        (!card.face_down).then_some(card.chosen_opponent).flatten()
    }

    pub fn chosen_siege_mode(&self, occurrence: ObjectRef) -> Option<SiegeMode> {
        let card = self.require_battlefield_object(occurrence).ok()?;
        (!card.face_down)
            .then_some(card.chosen_siege_mode)
            .flatten()
    }

    /// The Events owner supplies the exact fresh successor from its private
    /// resolved entry plan. Install before the public entry occurrence.
    pub(crate) fn install_entry_color(
        &mut self,
        occurrence: ObjectRef,
        color: ManaColor,
    ) -> Result<(), StateError> {
        let card = self.require_present_permanent(
            occurrence,
            "entry color requires a fresh present arrival and one actual color",
        )?;
        if color == ManaColor::Colorless
            || !is_fresh_entry_arrival(card)
            || card.chosen_color.is_some()
        {
            return Err(StateError::InvalidMutation(
                "entry color requires a fresh present arrival and one actual color",
            ));
        }
        self.object_mut(occurrence)?.chosen_color = Some(color);
        Ok(())
    }

    pub(crate) fn install_entry_creature_type(
        &mut self,
        occurrence: ObjectRef,
        creature_type: &str,
    ) -> Result<(), StateError> {
        let normalized = creature_type.trim();
        if normalized.is_empty()
            || normalized.chars().count() > MAX_CREATURE_TYPE_LEN
            || normalized.chars().any(char::is_control)
        {
            return Err(StateError::InvalidMutation(
                "entry creature type must be nonempty, bounded, and free of control characters",
            ));
        }
        let card = self.require_present_permanent(
            occurrence,
            "entry creature type requires a fresh present arrival",
        )?;
        if !is_fresh_entry_arrival(card) || card.chosen_creature_type.is_some() {
            return Err(StateError::InvalidMutation(
                "entry creature type requires a fresh present arrival",
            ));
        }
        self.object_mut(occurrence)?.chosen_creature_type = Some(normalized.to_owned());
        Ok(())
    }

    pub(crate) fn install_entry_player(
        &mut self,
        occurrence: ObjectRef,
        seat: SeatId,
    ) -> Result<(), StateError> {
        self.require_live_seat(seat, "entry chosen player must be in the game")?;
        let card = self.require_present_permanent(
            occurrence,
            "entry chosen player requires a fresh present arrival",
        )?;
        if !is_fresh_entry_arrival(card) || card.chosen_player.is_some() {
            return Err(StateError::InvalidMutation(
                "entry chosen player requires a fresh present arrival",
            ));
        }
        self.object_mut(occurrence)?.chosen_player = Some(seat);
        Ok(())
    }

    pub(crate) fn install_entry_opponent(
        &mut self,
        occurrence: ObjectRef,
        seat: SeatId,
    ) -> Result<(), StateError> {
        self.require_live_seat(seat, "entry chosen opponent must be in the game")?;
        let card = self.require_present_permanent(
            occurrence,
            "entry chosen opponent requires a fresh present arrival",
        )?;
        if seat == card.controller
            || !is_fresh_entry_arrival(card)
            || card.chosen_opponent.is_some()
        {
            return Err(StateError::InvalidMutation(
                "entry chosen opponent requires a fresh present arrival and a live opponent",
            ));
        }
        self.object_mut(occurrence)?.chosen_opponent = Some(seat);
        Ok(())
    }

    pub(crate) fn install_entry_siege_mode(
        &mut self,
        occurrence: ObjectRef,
        mode: SiegeMode,
    ) -> Result<(), StateError> {
        let card = self.require_present_permanent(
            occurrence,
            "Siege mode requires a fresh exact battlefield arrival",
        )?;
        if !is_fresh_entry_arrival(card) || card.chosen_siege_mode.is_some() {
            return Err(StateError::InvalidMutation(
                "Siege mode requires a fresh exact battlefield arrival",
            ));
        }
        self.object_mut(occurrence)?.chosen_siege_mode = Some(mode);
        Ok(())
    }

    pub(super) fn validate_entry_designation(
        &self,
        card: &Card,
        definition: &CardDefinition,
    ) -> Result<(), StateError> {
        let mut color_rules = 0usize;
        let mut excluded_color: Option<ManaColor> = None;
        let siege_mode_rules = definition
            .entry_rules()
            .filter(|rule| matches!(rule, EntryRule::ChooseSiegeMode))
            .count();
        let mut creature_type_options: Option<&[String]> = None;
        let mut creature_type_rules = 0usize;
        let mut player_rules = 0usize;
        let mut opponent_rules = 0usize;
        for rule in definition.entry_rules() {
            match rule {
                EntryRule::ChooseColor => {
                    color_rules += 1;
                }
                EntryRule::ChooseColorExcluding { excluded } => {
                    color_rules += 1;
                    excluded_color = Some(*excluded);
                }
                EntryRule::ChooseCreatureType { options, .. } => {
                    creature_type_rules += 1;
                    creature_type_options = Some(options.as_slice());
                }
                EntryRule::ChoosePlayer { .. } => {
                    player_rules += 1;
                }
                EntryRule::ChooseOpponent { .. } => {
                    opponent_rules += 1;
                }
                _ => {}
            }
        }
        if color_rules > 1
            || siege_mode_rules > 1
            || creature_type_rules > 1
            || player_rules > 1
            || opponent_rules > 1
        {
            return Err(StateError::InvalidSnapshot(
                "card definition repeats an entry designation choice",
            ));
        }
        let face_up_entry =
            card.zone == Zone::Battlefield && !card.face_down && card.manifest_arrival.is_none();
        let requires = face_up_entry && color_rules == 1;
        if card.chosen_color.is_some() != requires
            || card.chosen_color == Some(ManaColor::Colorless)
            || matches!(
                (card.chosen_color, excluded_color),
                (Some(chosen), Some(excluded)) if chosen == excluded
            )
        {
            return Err(StateError::InvalidSnapshot(
                "battlefield designation differs from the admitted entry choice",
            ));
        }
        let requires_siege_mode = face_up_entry && siege_mode_rules == 1;
        if card.chosen_siege_mode.is_some() != requires_siege_mode {
            return Err(StateError::InvalidSnapshot(
                "battlefield Siege mode differs from the admitted entry choice",
            ));
        }
        if let Some(creature_type) = &card.chosen_creature_type {
            if !face_up_entry
                || creature_type.is_empty()
                || creature_type.trim() != creature_type
                || creature_type.chars().count() > MAX_CREATURE_TYPE_LEN
                || creature_type.chars().any(char::is_control)
            {
                return Err(StateError::InvalidSnapshot(
                    "battlefield chosen creature type is invalid",
                ));
            }
            if let Some(options) = creature_type_options
                && !options.is_empty()
                && !options
                    .iter()
                    .any(|option| option.eq_ignore_ascii_case(creature_type))
            {
                return Err(StateError::InvalidSnapshot(
                    "battlefield chosen creature type is outside the admitted options",
                ));
            }
        }
        // Glue note: `ChoosePlayer { count: 2 }` requires upgrading `Card.chosen_player`
        // from `Option<SeatId>` to a bounded seat list.
        if let Some(seat) = card.chosen_player {
            if !face_up_entry || self.player(seat).is_err() {
                return Err(StateError::InvalidSnapshot(
                    "battlefield chosen player is invalid",
                ));
            }
        }
        // Do not reject `seat == card.controller` here: a later control change preserves
        // the original entry-chosen opponent (enforced at install time).
        if let Some(seat) = card.chosen_opponent {
            if !face_up_entry || self.player(seat).is_err() {
                return Err(StateError::InvalidSnapshot(
                    "battlefield chosen opponent is invalid",
                ));
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::{FixtureCard, ObjectKind};

    fn fresh_permanent(state: &mut State, owner: SeatId) -> ObjectRef {
        let initial = state
            .insert_card(
                FixtureCard {
                    definition: "fixture-definition".into(),
                    owner,
                    controller: owner,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap();
        state
            .move_object(initial, Zone::Battlefield, Some(owner))
            .unwrap()
    }

    #[test]
    fn entry_designations_install_hide_on_face_down_and_clear_on_zone_move() {
        let mut state = super::super::tests::match_state(701, 2);
        let alice = SeatId(0);
        let bob = SeatId(1);
        let perm = fresh_permanent(&mut state, alice);

        assert!(state.install_entry_color(perm, ManaColor::Colorless).is_err());
        state.install_entry_color(perm, ManaColor::Blue).unwrap();
        assert!(state.install_entry_color(perm, ManaColor::Red).is_err());
        assert_eq!(state.chosen_color(perm), Some(ManaColor::Blue));
        assert!(state.has_entry_designation(perm));

        assert!(state.install_entry_creature_type(perm, "   ").is_err());
        assert!(state.install_entry_creature_type(perm, "Wiz\nard").is_err());
        state
            .install_entry_creature_type(perm, " Wizard ")
            .unwrap();
        assert_eq!(state.chosen_creature_type(perm), Some("Wizard"));
        assert!(state.install_entry_creature_type(perm, "Goblin").is_err());

        state.install_entry_player(perm, alice).unwrap();
        assert_eq!(state.chosen_player(perm), Some(alice));

        assert!(state.install_entry_opponent(perm, alice).is_err());
        state.install_entry_opponent(perm, bob).unwrap();
        assert_eq!(state.chosen_opponent(perm), Some(bob));

        state.install_entry_siege_mode(perm, SiegeMode::Khans).unwrap();
        assert_eq!(state.chosen_siege_mode(perm), Some(SiegeMode::Khans));
        assert!(
            state
                .install_entry_siege_mode(perm, SiegeMode::Dragons)
                .is_err()
        );

        // Face-down status conceals every designation without erasing it.
        state.object_mut(perm).unwrap().face_down = true;
        assert!(!state.has_entry_designation(perm));
        assert_eq!(state.chosen_color(perm), None);
        assert_eq!(state.chosen_creature_type(perm), None);
        assert_eq!(state.chosen_player(perm), None);
        assert_eq!(state.chosen_opponent(perm), None);
        assert_eq!(state.chosen_siege_mode(perm), None);
        state.object_mut(perm).unwrap().face_down = false;
        assert!(state.has_entry_designation(perm));

        // Zone change increments incarnation and clears all designations.
        let grave = state.move_object(perm, Zone::Graveyard, None).unwrap();
        assert_eq!(grave.incarnation, perm.incarnation + 1);
        let card = state.object(grave).unwrap();
        assert!(card.chosen_color.is_none());
        assert!(card.chosen_creature_type.is_none());
        assert!(card.chosen_player.is_none());
        assert!(card.chosen_opponent.is_none());
        assert!(card.chosen_siege_mode.is_none());
    }

    #[test]
    fn entry_designations_allow_fresh_tokens_and_copies_at_incarnation_zero() {
        let mut state = super::super::tests::match_state(702, 2);
        let alice = SeatId(0);
        let bob = SeatId(1);

        let token = state.create_token("fixture-definition".into(), alice).unwrap();
        assert_eq!(token.incarnation, 0);
        state.install_entry_color(token, ManaColor::Green).unwrap();
        state
            .install_entry_creature_type(token, "Elf")
            .unwrap();
        state.install_entry_player(token, alice).unwrap();
        state.install_entry_opponent(token, bob).unwrap();
        state.install_entry_siege_mode(token, SiegeMode::Dragons).unwrap();
        assert_eq!(state.chosen_color(token), Some(ManaColor::Green));
        assert_eq!(state.chosen_creature_type(token), Some("Elf"));
        assert_eq!(state.chosen_player(token), Some(alice));
        assert_eq!(state.chosen_opponent(token), Some(bob));
        assert_eq!(state.chosen_siege_mode(token), Some(SiegeMode::Dragons));

        let copy = state
            .insert_copy("fixture-definition".into(), alice, alice, Zone::Battlefield, false)
            .unwrap();
        assert_eq!(copy.incarnation, 0);
        state.install_entry_color(copy, ManaColor::White).unwrap();
        assert_eq!(state.chosen_color(copy), Some(ManaColor::White));

        let seeded_card = state
            .insert_card(
                FixtureCard {
                    definition: "fixture-definition".into(),
                    owner: alice,
                    controller: alice,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap();
        assert_eq!(seeded_card.incarnation, 0);
        assert!(state.install_entry_color(seeded_card, ManaColor::Red).is_err());
    }

    fn thriving_land_definition(excluded: ManaColor) -> CardDefinition {
        use crate::game::artifacts::{
            AbilityDefinition, AbilityKind, CardProvenance, CardType,
        };

        let pin = "0".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: "thriving-land-fixture".into(),
            name: "Thriving Land Fixture".into(),
            card_types: vec![CardType::Land],
            legendary: false,
            world: false,
            basic: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            snow: false,
            color_identity: vec![excluded],
            colors: Vec::new(),
            aura_enchant: None,
            mana_cost: None,
            abilities: vec![AbilityDefinition {
                id: "thriving-land-fixture:entry".into(),
                kind: AbilityKind::Entry {
                    rule: EntryRule::ChooseColorExcluding { excluded },
                },
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    #[test]
    fn validate_entry_designation_accepts_non_excluded_color() {
        let mut state = super::super::tests::match_state(703, 2);
        let perm = fresh_permanent(&mut state, SeatId(0));
        let def = thriving_land_definition(ManaColor::White);
        state.install_entry_color(perm, ManaColor::Blue).unwrap();
        let card = state.object(perm).unwrap();
        assert!(state.validate_entry_designation(card, &def).is_ok());
    }

    #[test]
    fn validate_entry_designation_rejects_excluded_color() {
        let mut state = super::super::tests::match_state(704, 2);
        let perm = fresh_permanent(&mut state, SeatId(0));
        let def = thriving_land_definition(ManaColor::White);
        state.install_entry_color(perm, ManaColor::White).unwrap();
        let card = state.object(perm).unwrap();
        assert!(matches!(
            state.validate_entry_designation(card, &def),
            Err(StateError::InvalidSnapshot(
                "battlefield designation differs from the admitted entry choice"
            ))
        ));
    }

    #[test]
    fn validate_entry_designation_rejects_colorless_for_excluding_rule() {
        let mut state = super::super::tests::match_state(705, 2);
        let perm = fresh_permanent(&mut state, SeatId(0));
        let def = thriving_land_definition(ManaColor::White);
        state.object_mut(perm).unwrap().chosen_color = Some(ManaColor::Colorless);
        let card = state.object(perm).unwrap();
        assert!(matches!(
            state.validate_entry_designation(card, &def),
            Err(StateError::InvalidSnapshot(
                "battlefield designation differs from the admitted entry choice"
            ))
        ));
    }
}
