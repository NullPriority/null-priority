//! Pure extension traits over `np-rules-state-data` types used by `np-rules-combat`.
//!
//! Contains only field accessors and trivial local queries — no cross-module rules
//! execution (those go through [`crate::host::CombatHost`]).

use std::collections::BTreeSet;

use crate::artifacts::attachment::AuraEnchant;
use crate::artifacts::{
    AbilityDefinition, CardDefinition, CardLayout, CardType, Catalog, Keyword, ManaColor,
};
use crate::events::{DamageKeywords, DamageSource, SourceColors};
use crate::layers::{CharacteristicFacts, PermanentStatuses};
use crate::state::{
    AttachmentTarget, BestowForm, Card, CommanderDesignationId, FaceState, GoadDesignation,
    ManaPool, ObjectRef, Player, RoomDoor, SeatId, State, StateError, SyntheticTokenForm, Zone,
};

pub trait CharacteristicFactsExt {
    fn has_type(&self, card_type: CardType) -> bool;
    fn has_keyword(&self, keyword: Keyword) -> bool;
}

impl CharacteristicFactsExt for CharacteristicFacts {
    #[inline]
    fn has_type(&self, card_type: CardType) -> bool {
        self.types.contains(&card_type)
    }

    #[inline]
    fn has_keyword(&self, keyword: Keyword) -> bool {
        self.keywords.contains(&keyword)
    }
}

pub trait SourceColorsExt: Sized {
    fn from_colors(colors: &[ManaColor]) -> Self;
    fn contains(self, color: ManaColor) -> bool;
    fn unpack(self) -> ([ManaColor; 5], usize);
    fn is_empty(&self) -> bool;
}

impl SourceColorsExt for SourceColors {
    fn from_colors(colors: &[ManaColor]) -> Self {
        let mut bits = 0;
        for color in colors.iter().filter(|&&color| color != ManaColor::Colorless) {
            bits |= 1 << color.index();
        }
        Self(bits)
    }

    fn contains(self, color: ManaColor) -> bool {
        color != ManaColor::Colorless && self.0 & (1 << color.index()) != 0
    }

    fn unpack(self) -> ([ManaColor; 5], usize) {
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

pub trait DamageSourceExt: Sized {
    fn from_facts(facts: &CharacteristicFacts, commander: Option<CommanderDesignationId>) -> Self;
    fn from_facts_for_catalog(
        facts: &CharacteristicFacts,
        commander: Option<CommanderDesignationId>,
        catalog: &Catalog,
    ) -> Self;
}

impl DamageSourceExt for DamageSource {
    fn from_facts(facts: &CharacteristicFacts, commander: Option<CommanderDesignationId>) -> Self {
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

    fn from_facts_for_catalog(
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

#[derive(Clone, Copy)]
pub struct LiveAbilityPrograms<'a>([&'a [AbilityDefinition]; 2]);

impl<'a> LiveAbilityPrograms<'a> {
    pub const fn single(programs: &'a [AbilityDefinition]) -> Self {
        Self([programs, &[]])
    }

    pub fn iter(
        self,
    ) -> std::iter::Chain<
        std::slice::Iter<'a, AbilityDefinition>,
        std::slice::Iter<'a, AbilityDefinition>,
    > {
        self.into_iter()
    }
}

impl<'a> IntoIterator for LiveAbilityPrograms<'a> {
    type Item = &'a AbilityDefinition;
    type IntoIter = std::iter::Chain<
        std::slice::Iter<'a, AbilityDefinition>,
        std::slice::Iter<'a, AbilityDefinition>,
    >;

    fn into_iter(self) -> Self::IntoIter {
        self.0[0].iter().chain(self.0[1].iter())
    }
}

pub trait CardDefinitionExt: Sized {
    fn live_secondary_face(
        &self,
        card: &Card,
    ) -> Option<&crate::artifacts::CardFaceDefinition>;
    fn live_aura_enchant(&self, card: &Card) -> Option<&AuraEnchant>;
    fn live_programs<'a>(&'a self, card: &Card) -> LiveAbilityPrograms<'a>;
}

impl CardDefinitionExt for CardDefinition {
    fn live_secondary_face(
        &self,
        card: &Card,
    ) -> Option<&crate::artifacts::CardFaceDefinition> {
        if card.face_state != FaceState::Back || card.face_down {
            return None;
        }
        let active = match card.zone {
            Zone::Battlefield => {
                matches!(
                    self.layout,
                    CardLayout::Transform | CardLayout::Flip | CardLayout::ModalDfc
                )
            }
            Zone::Stack => {
                self.layout.allows_back_face_on_stack()
                    || np_card_program::vocabulary::siege::back_spell(self).is_some()
            }
            _ => false,
        };
        self.secondary_face.as_ref().filter(|_| active)
    }

    fn live_aura_enchant(&self, card: &Card) -> Option<&AuraEnchant> {
        if card.face_down {
            return None;
        }
        self.live_secondary_face(card)
            .map_or(self.aura_enchant.as_ref(), |face| face.aura_enchant.as_ref())
    }

    fn live_programs<'a>(&'a self, card: &Card) -> LiveAbilityPrograms<'a> {
        if card.face_down || card.phased_out {
            return LiveAbilityPrograms::single(&[]);
        }
        let secondary = self
            .secondary_face
            .as_ref()
            .map_or(&[][..], |face| face.abilities.as_slice());
        if self.printed_room_faces().is_some() {
            if card.zone == Zone::Battlefield {
                let Some(doors) = card.unlocked_doors.as_ref() else {
                    return LiveAbilityPrograms::single(&[]);
                };
                let left = if doors.is_unlocked(RoomDoor::Left) {
                    self.abilities.as_slice()
                } else {
                    &[]
                };
                let right = if doors.is_unlocked(RoomDoor::Right) {
                    secondary
                } else {
                    &[]
                };
                return LiveAbilityPrograms([left, right]);
            }
            return LiveAbilityPrograms([self.abilities.as_slice(), secondary]);
        }
        LiveAbilityPrograms::single(
            self.live_secondary_face(card)
                .map_or(&self.abilities, |face| &face.abilities),
        )
    }
}

pub trait CardCombatExt {
    fn goad_designations(&self) -> &[GoadDesignation];
    fn is_bestowed(&self) -> bool;
    fn permanent_statuses(&self) -> PermanentStatuses;
}

impl CardCombatExt for Card {
    fn goad_designations(&self) -> &[GoadDesignation] {
        &self.goad_designations
    }

    fn is_bestowed(&self) -> bool {
        self.bestow_form == Some(BestowForm::Bestowed)
    }

    fn permanent_statuses(&self) -> PermanentStatuses {
        self.permanent_statuses
    }
}

pub trait StateCombatExt {
    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_;
    fn forced_attack_player(&self, attacker: ObjectRef, turn: u64) -> Option<SeatId>;
    fn is_saddled(&self, object: ObjectRef) -> bool;
    fn recognized_incarnation(&self, reference: ObjectRef) -> bool;
    fn attachment_chain_cycles(
        &self,
        source: ObjectRef,
        cursor: ObjectRef,
    ) -> Result<bool, StateError>;
    fn exerted_this_turn(&self, reference: ObjectRef) -> bool;
    fn synthetic_token_form(&self, occurrence: ObjectRef) -> Option<&SyntheticTokenForm>;
    fn restricted_mana_pool(&self, seat: SeatId) -> Result<ManaPool, StateError>;
}

impl StateCombatExt for State {
    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_ {
        self.players
            .iter()
            .filter(|player| player.in_game)
            .map(|player| player.id)
    }

    fn forced_attack_player(&self, attacker: ObjectRef, turn: u64) -> Option<SeatId> {
        self.forced_attack_targets
            .iter()
            .find(|entry| entry.attacker == attacker && entry.turn == turn)
            .filter(|entry| {
                self.object(attacker)
                    .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
                    && self.player(entry.defender).is_ok_and(|player| player.in_game)
            })
            .map(|entry| entry.defender)
    }

    fn is_saddled(&self, object: ObjectRef) -> bool {
        self.object(object)
            .is_ok_and(|card| card.permanent_statuses().saddled)
    }

    fn recognized_incarnation(&self, reference: ObjectRef) -> bool {
        self.card(reference.id)
            .is_some_and(|card| card.incarnation >= reference.incarnation)
            || self
                .tombstones
                .get(&reference.id)
                .is_some_and(|last| last.reference.incarnation >= reference.incarnation)
    }

    fn attachment_chain_cycles(
        &self,
        source: ObjectRef,
        mut cursor: ObjectRef,
    ) -> Result<bool, StateError> {
        let mut seen = BTreeSet::new();
        loop {
            if cursor == source || !seen.insert(cursor) {
                return Ok(true);
            }
            match self.object(cursor)?.attached_to {
                Some(AttachmentTarget::Object(next)) => cursor = next,
                _ => return Ok(false),
            }
        }
    }

    fn exerted_this_turn(&self, reference: ObjectRef) -> bool {
        let Ok(card) = self.object(reference) else {
            return false;
        };
        card.zone == Zone::Battlefield
            && !card.phased_out
            && card.last_exerted_turn == Some(self.scheduler.turn.number)
    }

    fn synthetic_token_form(&self, occurrence: ObjectRef) -> Option<&SyntheticTokenForm> {
        self.object(occurrence).ok()?.synthetic_token_form.as_ref()
    }

    fn restricted_mana_pool(&self, seat: SeatId) -> Result<ManaPool, StateError> {
        restricted_total(self.player(seat)?)
    }
}

fn checked_add_mana_pool(a: ManaPool, b: ManaPool) -> Result<ManaPool, StateError> {
    let mut out = [0u32; 6];
    for i in 0..6 {
        out[i] = a[i]
            .checked_add(b[i])
            .ok_or(StateError::InvalidSnapshot("restricted mana total overflow"))?;
    }
    Ok(out)
}

fn restricted_total(player: &Player) -> Result<ManaPool, StateError> {
    let mut total = [0u32; 6];
    for lot in &player.mana_lots {
        if lot.restriction.is_some() {
            total = checked_add_mana_pool(total, lot.bundle)?;
        }
    }
    Ok(total)
}

pub trait PlayerCombatExt {
    fn attachments(&self) -> &BTreeSet<ObjectRef>;
}

impl PlayerCombatExt for Player {
    #[inline]
    fn attachments(&self) -> &BTreeSet<ObjectRef> {
        &self.attachments
    }
}

pub trait DepartureReceiptExt {
    fn quantity(
        &self,
        demand: &crate::events::QuantityDemand,
    ) -> Option<&crate::events::QuantitySeal>;
}

impl DepartureReceiptExt for crate::events::DepartureReceipt {
    fn quantity(
        &self,
        demand: &crate::events::QuantityDemand,
    ) -> Option<&crate::events::QuantitySeal> {
        self.facts
            .quantities
            .iter()
            .find(|sealed| sealed.demand == *demand)
    }
}

pub trait StateExtraReadExt {
    fn player_poison(&self, seat: SeatId) -> Result<u32, StateError>;
    fn player_counter(
        &self,
        seat: SeatId,
        name: &crate::state::PlayerCounterName,
    ) -> Result<u32, StateError>;
    fn monarch(&self) -> Option<SeatId>;
}

impl StateExtraReadExt for State {
    fn player_poison(&self, seat: SeatId) -> Result<u32, StateError> {
        Ok(self.player(seat)?.poison)
    }

    fn player_counter(
        &self,
        seat: SeatId,
        name: &crate::state::PlayerCounterName,
    ) -> Result<u32, StateError> {
        let player = self.player(seat)?;
        Ok(match name.as_str() {
            "poison" => player.poison,
            "energy" => player.energy,
            _ => player.player_counters.get(name).copied().unwrap_or(0),
        })
    }

    fn monarch(&self) -> Option<SeatId> {
        self.designations.monarch
    }
}
