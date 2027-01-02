//! Pure extension traits over `np-rules-state-data` types used by `np-rules-actions-casting`.
//!
//! Contains only field accessors and trivial local queries — no cross-module rules
//! execution (those go through [`crate::host::ActionsCastingHost`]).

use std::collections::BTreeSet;

use crate::artifacts::attachment::AuraEnchant;
use crate::artifacts::cast_permissions::CastMethod;
use crate::artifacts::cost::{
    CostDeclaration, CostSlotId, DeclaredAddon, PaidCostReceipt, PaidObjectCost,
    PrintedSymbolPayment,
};
use crate::artifacts::{
    AbilityDefinition, AbilityId, CardDefinition, CardFaceDefinition, CardLayout, CardType,
    Keyword, ManaColor, ManaCost,
};
use crate::combat::{AttackAssignment, AttackRecipient, CombatState};
use crate::events::{EventError, EventId, EventKind, ZoneProposal};
use crate::layers::{CharacteristicFacts, PermanentStatuses};
use crate::scheduler::child_cast::ChildMana;
use crate::artifacts::instruction::TemporaryCastTimingScope;
use crate::state::{
    BestowForm, Card, ConsumedPlayPermission, ExileDesignation, ExileDesignationKind, ExileLink,
    FaceState, GoadDesignation, ManaPool, ManaSourceLot, ObjectId, ObjectRef, PermittedPlayPrice,
    PlayPermissionId, Player, PlayerCounterName, ResolutionGraveyardCast, RoomDoor, SeatId, State,
    StateError, SyntheticTokenForm, Zone,
};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PlayPermissionView {
    pub id: PlayPermissionId,
    pub price: PermittedPlayPrice,
}
use crate::wire::{Error, ErrorCode};
use np_game_state::objects::{
    PACKED_ACTIVATION_COUNT_MASK, PACKED_ACTIVATION_COUNT_SHIFT, PACKED_ACTIVATION_TURN_MASK,
    PACKED_ACTIVATION_USE_TAG,
};
use np_rules_state_data::actions::rules::{
    ActionRuleModes, AnnouncementTiming, CastSourcePlacement, LegendarySorceryRule,
};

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
    fn live_secondary_face(&self, card: &Card) -> Option<&CardFaceDefinition>;
    fn live_aura_enchant(&self, card: &Card) -> Option<&AuraEnchant>;
    fn modal_back_resolves_to_battlefield(&self, stack_card: &Card) -> bool;
    fn live_face_abilities(&self, card: &Card) -> &[AbilityDefinition];
    fn live_programs<'a>(&'a self, card: &Card) -> LiveAbilityPrograms<'a>;
}

impl CardDefinitionExt for CardDefinition {
    fn live_secondary_face(&self, card: &Card) -> Option<&CardFaceDefinition> {
        if card.face_state() != FaceState::Back || card.face_down {
            return None;
        }
        let active = match card.zone {
            Zone::Battlefield => matches!(
                self.layout,
                CardLayout::Transform | CardLayout::Flip | CardLayout::ModalDfc
            ),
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

    fn modal_back_resolves_to_battlefield(&self, stack_card: &Card) -> bool {
        stack_card.zone == Zone::Stack
            && self.layout.allows_non_transformed_back_on_battlefield()
            && self.live_secondary_face(stack_card).is_some_and(|face| {
                !face
                    .card_types
                    .iter()
                    .any(|kind| matches!(kind, CardType::Instant | CardType::Sorcery))
            })
    }

    fn live_face_abilities(&self, card: &Card) -> &[AbilityDefinition] {
        if card.face_down || card.phased_out {
            return &[];
        }
        self.live_secondary_face(card)
            .map_or(&self.abilities, |face| &face.abilities)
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
            if card.zone != Zone::Stack {
                return LiveAbilityPrograms([self.abilities.as_slice(), secondary]);
            }
        }
        LiveAbilityPrograms::single(self.live_face_abilities(card))
    }
}

pub trait ActionRuleModesExt: Sized {
    fn established() -> Self;
    fn current() -> Self;
    fn is_established(&self) -> bool;
    fn is_current(&self) -> bool;
    fn requires_legendary_enabler(&self) -> bool;
    fn places_cast_source_before_payment(&self) -> bool;
    fn places_all_cast_sources_before_payment(&self) -> bool;
    fn announces_targets_before_payment(&self) -> bool;
    fn validate(&self) -> Result<(), &'static str>;
    fn legendary_sorcery(&self) -> LegendarySorceryRule;
    fn cast_source_placement(&self) -> CastSourcePlacement;
    fn target_announcements(&self) -> AnnouncementTiming;
}

impl ActionRuleModesExt for ActionRuleModes {
    fn established() -> Self {
        Self {
            legendary_sorcery: LegendarySorceryRule::LegacyUnqualified,
            cast_source_placement: CastSourcePlacement::PhysicalBeforePayment,
            target_announcements: AnnouncementTiming::AfterPayment,
        }
    }
    fn current() -> Self {
        Self {
            legendary_sorcery: LegendarySorceryRule::ControlledLegendaryEnabler,
            cast_source_placement: CastSourcePlacement::BeforePayment,
            target_announcements: AnnouncementTiming::BeforePayment,
        }
    }
    fn is_established(&self) -> bool {
        *self == Self::established()
    }
    fn is_current(&self) -> bool {
        *self == Self::current()
    }
    fn requires_legendary_enabler(&self) -> bool {
        matches!(
            self.legendary_sorcery,
            LegendarySorceryRule::ControlledLegendaryEnabler
        )
    }
    fn places_cast_source_before_payment(&self) -> bool {
        matches!(
            self.cast_source_placement,
            CastSourcePlacement::PhysicalBeforePayment | CastSourcePlacement::BeforePayment
        )
    }
    fn places_all_cast_sources_before_payment(&self) -> bool {
        matches!(
            self.cast_source_placement,
            CastSourcePlacement::BeforePayment
        )
    }
    fn announces_targets_before_payment(&self) -> bool {
        matches!(self.target_announcements, AnnouncementTiming::BeforePayment)
    }
    fn validate(&self) -> Result<(), &'static str> {
        if self.announces_targets_before_payment() && !self.places_all_cast_sources_before_payment()
        {
            return Err(
                "target announcements before payment require cast source placement before payment",
            );
        }
        Ok(())
    }
    fn legendary_sorcery(&self) -> LegendarySorceryRule {
        self.legendary_sorcery
    }
    fn cast_source_placement(&self) -> CastSourcePlacement {
        self.cast_source_placement
    }
    fn target_announcements(&self) -> AnnouncementTiming {
        self.target_announcements
    }
}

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

pub trait ConsumedPlayPermissionExt {
    fn id(&self) -> PlayPermissionId;
    fn actor(&self) -> SeatId;
    fn object(&self) -> ObjectRef;
    fn price(&self) -> PermittedPlayPrice;
}
impl ConsumedPlayPermissionExt for crate::state::ConsumedPlayPermission {
    fn id(&self) -> PlayPermissionId { self.id }
    fn actor(&self) -> SeatId { self.permission.actor }
    fn object(&self) -> ObjectRef { self.permission.object }
    fn price(&self) -> PermittedPlayPrice { self.permission.price }
}
pub trait CardAccessExt {
    fn goad_designations(&self) -> &[GoadDesignation];
    fn is_bestowed(&self) -> bool;
    fn bestow_reverted_on_stack(&self) -> bool;
    fn permanent_statuses(&self) -> PermanentStatuses;
    fn face_state(&self) -> FaceState;
    fn entered_as_enchantment_only(&self) -> bool;
}

impl CardAccessExt for Card {
    #[inline] fn goad_designations(&self) -> &[GoadDesignation] { &self.goad_designations }
    #[inline] fn is_bestowed(&self) -> bool { self.bestow_form == Some(BestowForm::Bestowed) }
    #[inline] fn bestow_reverted_on_stack(&self) -> bool { self.bestow_form == Some(BestowForm::RevertedOnStack) }
    #[inline] fn permanent_statuses(&self) -> PermanentStatuses { self.permanent_statuses }
    #[inline] fn face_state(&self) -> FaceState { self.face_state }
    #[inline] fn entered_as_enchantment_only(&self) -> bool { self.bestow_form == Some(BestowForm::Bestowed) }
}

pub trait PlayerAccessExt {
    fn attachments(&self) -> &BTreeSet<ObjectRef>;
}

impl PlayerAccessExt for Player {
    #[inline]
    fn attachments(&self) -> &BTreeSet<ObjectRef> {
        &self.attachments
    }
}

fn decode_activation_use(encoded: u64) -> Option<(u64, u32)> {
    if encoded == Card::PACKED_EXHAUST_USED {
        return None;
    }
    if encoded & PACKED_ACTIVATION_USE_TAG == 0 {
        (encoded > 0 && encoded <= PACKED_ACTIVATION_TURN_MASK).then_some((encoded, 1))
    } else {
        let turn = encoded & PACKED_ACTIVATION_TURN_MASK;
        let count =
            ((encoded >> PACKED_ACTIVATION_COUNT_SHIFT) & PACKED_ACTIVATION_COUNT_MASK) as u32;
        (turn > 0 && count >= 2).then_some((turn, count))
    }
}

pub trait StateAccessExt {
    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_;
    fn synthetic_token_form(&self, occurrence: ObjectRef) -> Option<&SyntheticTokenForm>;
    fn is_saddled(&self, object: ObjectRef) -> bool;
    fn exerted_this_turn(&self, reference: ObjectRef) -> bool;
    fn restricted_mana_pool(&self, seat: SeatId) -> Result<ManaPool, StateError>;
    fn player_poison(&self, seat: SeatId) -> Result<u32, StateError>;
    fn player_energy(&self, seat: SeatId) -> Result<u32, StateError>;
    fn player_counter(&self, seat: SeatId, name: &PlayerCounterName) -> Result<u32, StateError>;
    fn monarch(&self) -> Option<SeatId>;
    fn recognized_incarnation(&self, reference: ObjectRef) -> bool;
    fn retained_object_owner(&self, object: ObjectId) -> Option<SeatId>;
    fn all_exile_links(&self) -> &[ExileLink];
    fn mana_source_lots(&self, seat: SeatId) -> Result<&[ManaSourceLot], StateError>;
    fn top_of_library(&self, seat: SeatId) -> Option<ObjectRef>;
    fn hand_objects(&self, owner: SeatId) -> Result<Vec<ObjectRef>, StateError>;
    fn activation_uses_this_turn(&self, object: ObjectRef, ability: &AbilityId) -> u32;
    fn activation_exhausted(&self, object: ObjectRef, ability: &AbilityId) -> bool;
    fn controlled_since_own_turn_start(&self, card: &Card) -> Result<bool, StateError>;
    fn library_known_to(&self, viewer: SeatId, reference: ObjectRef) -> bool;
    fn combat(&self) -> &CombatState;
    fn players(&self) -> &[Player];
    fn exile_designation_raw(&self, object: ObjectRef) -> Option<ExileDesignation>;
    fn has_live_foretold(&self, actor: SeatId, object: ObjectRef) -> bool;
    fn has_live_plotted(&self, actor: SeatId, object: ObjectRef) -> bool;
    fn has_live_warped(&self, actor: SeatId, object: ObjectRef) -> bool;
    fn has_live_rebound(&self, actor: SeatId, object: ObjectRef) -> bool;
    fn has_live_madness(&self, actor: SeatId, object: ObjectRef) -> bool;
    fn has_live_exile_designation(&self, actor: SeatId, object: ObjectRef, kind: ExileDesignationKind) -> bool;
    fn graveyard_turn_card_matches(&self, actor: SeatId, object: ObjectRef, definition: &CardDefinition) -> bool;
    fn can_play_from_graveyard_this_turn(&self, actor: SeatId, object: ObjectRef, definition: &CardDefinition) -> bool;
    fn has_library_top_life_play_turn(&self, actor: SeatId) -> bool;
    fn has_next_creature_card_timing(&self, actor: SeatId) -> bool;
    fn casting_locked_for_face(&self, actor: SeatId, creature: bool) -> bool;
    fn play_permission(&self, actor: SeatId, object: ObjectRef) -> Option<PlayPermissionView>;
    fn resolution_graveyard_cast(&self, actor: SeatId, object: ObjectRef) -> Option<ResolutionGraveyardCast>;
    fn resolution_free_cast(&self, actor: SeatId, object: ObjectRef) -> Option<crate::state::ResolutionFreeCast>;
    fn can_cast_from_graveyard_this_turn(&self, actor: SeatId, object: ObjectRef, definition: &CardDefinition) -> bool;
    fn has_one_owned_graveyard_creature_cast(&self, actor: SeatId) -> bool;
    fn linked_exile_creature_cast_source(&self, actor: SeatId, subject: ObjectRef) -> Option<ObjectRef>;
}

impl StateAccessExt for State {
    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_ {
        self.players
            .iter()
            .filter(|player| player.in_game)
            .map(|player| player.id)
    }

    fn synthetic_token_form(&self, occurrence: ObjectRef) -> Option<&SyntheticTokenForm> {
        self.object(occurrence).ok()?.synthetic_token_form.as_ref()
    }

    fn is_saddled(&self, object: ObjectRef) -> bool {
        self.object(object)
            .is_ok_and(|card| card.permanent_statuses().saddled)
    }

    fn exerted_this_turn(&self, reference: ObjectRef) -> bool {
        let Ok(card) = self.object(reference) else {
            return false;
        };
        card.zone == Zone::Battlefield
            && !card.phased_out
            && card.last_exerted_turn == Some(self.scheduler.turn.number)
    }

    fn restricted_mana_pool(&self, seat: SeatId) -> Result<ManaPool, StateError> {
        let player = self.player(seat)?;
        let mut total = [0u32; 6];
        for lot in &player.mana_lots {
            if lot.restriction.is_some() {
                for i in 0..6 {
                    total[i] = total[i]
                        .checked_add(lot.bundle[i])
                        .ok_or(StateError::InvalidSnapshot("restricted mana total overflow"))?;
                }
            }
        }
        Ok(total)
    }

    fn player_poison(&self, seat: SeatId) -> Result<u32, StateError> {
        Ok(self.player(seat)?.poison)
    }

    fn player_energy(&self, seat: SeatId) -> Result<u32, StateError> {
        Ok(self.player(seat)?.energy)
    }

    fn player_counter(&self, seat: SeatId, name: &PlayerCounterName) -> Result<u32, StateError> {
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

    fn recognized_incarnation(&self, reference: ObjectRef) -> bool {
        self.card(reference.id)
            .is_some_and(|card| card.incarnation >= reference.incarnation)
            || self
                .tombstones
                .get(&reference.id)
                .is_some_and(|last| last.reference.incarnation >= reference.incarnation)
    }

    fn retained_object_owner(&self, object: ObjectId) -> Option<SeatId> {
        self.card(object)
            .map(|card| card.owner)
            .or_else(|| self.tombstones.get(&object).map(|last| last.owner))
    }

    fn all_exile_links(&self) -> &[ExileLink] {
        &self.exile_links
    }

    fn mana_source_lots(&self, seat: SeatId) -> Result<&[ManaSourceLot], StateError> {
        Ok(&self.player(seat)?.mana_lots)
    }

    fn top_of_library(&self, seat: SeatId) -> Option<ObjectRef> {
        self.objects_in(seat, Zone::Library)
            .last()
            .and_then(|id| self.card(*id))
            .map(Card::reference)
    }

    fn hand_objects(&self, owner: SeatId) -> Result<Vec<ObjectRef>, StateError> {
        let _ = self.player(owner)?;
        Ok(self
            .objects_in(owner, Zone::Hand)
            .iter()
            .filter_map(|id| self.card(*id).map(Card::reference))
            .collect())
    }

    fn activation_uses_this_turn(&self, object: ObjectRef, ability: &AbilityId) -> u32 {
        let current_turn = self.scheduler.turn.number;
        if current_turn == 0 {
            return 0;
        }
        self.object(object)
            .ok()
            .and_then(|card| card.activation_uses.get(ability).copied())
            .and_then(decode_activation_use)
            .filter(|(turn, _)| *turn == current_turn)
            .map_or(0, |(_, count)| count)
    }

    fn activation_exhausted(&self, object: ObjectRef, ability: &AbilityId) -> bool {
        self.object(object).ok().is_some_and(|card| {
            card.activation_uses
                .get(ability)
                .copied()
                .is_some_and(|encoded| encoded == Card::PACKED_EXHAUST_USED)
        })
    }

    fn controlled_since_own_turn_start(&self, card: &Card) -> Result<bool, StateError> {
        let player = self.player(card.controller)?;
        if card.zone != Zone::Battlefield || !player.in_game {
            return Ok(false);
        }
        Ok(card.acquired_control_turn_count.map_or_else(
            || card.control_timestamp < player.last_turn_started_at,
            |acquired| acquired.previously_held(player.turns_begun),
        ))
    }

    fn library_known_to(&self, viewer: SeatId, reference: ObjectRef) -> bool {
        self.library_knowledge.get(&reference.id).is_some_and(|look| {
            let owner = look.owner.unwrap_or(look.viewer);
            (look.viewer == viewer || look.other_viewers.contains_key(&viewer))
                && look.incarnation == reference.incarnation
                && self
                    .object(reference)
                    .is_ok_and(|card| card.owner == owner && card.zone == Zone::Library)
        })
    }

    #[inline]
    fn combat(&self) -> &CombatState {
        &self.combat
    }

    #[inline]
    fn players(&self) -> &[Player] {
        &self.players
    }

    fn exile_designation_raw(&self, object: ObjectRef) -> Option<ExileDesignation> {
        self.play_permissions
            .exile_designations
            .get(&object.id)
            .copied()
            .filter(|designation| designation.object == object)
    }

    fn has_live_exile_designation(&self, actor: SeatId, object: ObjectRef, kind: ExileDesignationKind) -> bool {
        self.play_permissions
            .exile_designations
            .get(&object.id)
            .is_some_and(|d| {
                let current_turn = self.scheduler.turn.number;
                let active_timing = self.player(actor).is_ok_and(|p| {
                    if !p.in_game || p.turns_begun < d.issued_own_turn || d.issued_turn == 0 || d.issued_turn > current_turn {
                        return false;
                    }
                    match d.kind {
                        ExileDesignationKind::Foretell | ExileDesignationKind::Plot => current_turn > d.issued_turn,
                        ExileDesignationKind::Warp => d.issued_turn == current_turn,
                        ExileDesignationKind::Rebound => {
                            d.issued_own_turn.checked_add(1) == Some(p.turns_begun)
                                && self.scheduler.turn.active == actor
                                && self.scheduler.turn.step == crate::scheduler::Step::Upkeep
                        }
                        ExileDesignationKind::Suspend
                        | ExileDesignationKind::Madness
                        | ExileDesignationKind::Adventure => true,
                    }
                });
                let expects_face_down = matches!(d.kind, ExileDesignationKind::Foretell);
                d.actor == actor
                    && d.object == object
                    && d.kind == kind
                    && active_timing
                    && self.object(object).is_ok_and(|card| {
                        card.zone == Zone::Exile
                            && card.owner == actor
                            && card.face_down == expects_face_down
                    })
            })
    }

    fn has_live_foretold(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_exile_designation(actor, object, ExileDesignationKind::Foretell)
    }

    fn has_live_plotted(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_exile_designation(actor, object, ExileDesignationKind::Plot)
    }

    fn has_live_warped(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_exile_designation(actor, object, ExileDesignationKind::Warp)
    }

    fn has_live_rebound(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_exile_designation(actor, object, ExileDesignationKind::Rebound)
    }

    fn has_live_madness(&self, actor: SeatId, object: ObjectRef) -> bool {
        self.has_live_exile_designation(actor, object, ExileDesignationKind::Madness)
    }

    fn graveyard_turn_card_matches(&self, actor: SeatId, object: ObjectRef, definition: &CardDefinition) -> bool {
        self.scheduler.turn.number > 0
            && self.player(actor).is_ok_and(|player| player.in_game)
            && self.object(object).is_ok_and(|card| {
                card.owner == actor
                    && card.zone == Zone::Graveyard
                    && card.kind.is_card()
                    && card.definition == definition.id
                    && !card.face_down
            })
    }

    fn can_play_from_graveyard_this_turn(&self, actor: SeatId, object: ObjectRef, definition: &CardDefinition) -> bool {
        let turn = self.scheduler.turn.number;
        self.graveyard_turn_card_matches(actor, object, definition)
            && (self.play_permissions.graveyard_play_with_exile.get(&actor) == Some(&turn)
                || (definition.legendary
                    && self.play_permissions.legendary_graveyard_plays.get(&object.id).is_some_and(|grant| {
                        grant.source == object && grant.actor == actor && grant.issued_turn == turn
                    })))
    }

    fn has_library_top_life_play_turn(&self, actor: SeatId) -> bool {
        let turn = self.scheduler.turn.number;
        turn > 0
            && self.player(actor).is_ok_and(|player| player.in_game)
            && self
                .play_permissions
                .library_top_life_plays
                .iter()
                .any(|grant| grant.actor == actor && grant.issued_turn == turn)
    }

    fn has_next_creature_card_timing(&self, actor: SeatId) -> bool {
        let turn = self.scheduler.turn.number;
        turn > 0
            && self.player(actor).is_ok_and(|player| player.in_game)
            && self
                .play_permissions
                .temporary_cast_timing_grants
                .iter()
                .any(|grant| {
                    grant.actor == actor
                        && grant.issued_turn == turn
                        && matches!(grant.scope, TemporaryCastTimingScope::NextCreatureCard)
                })
    }

    fn casting_locked_for_face(&self, actor: SeatId, creature: bool) -> bool {
        let turn = self.scheduler.turn.number;
        let typed = if creature {
            &self.play_permissions.no_creature_spells_turn
        } else {
            &self.play_permissions.no_noncreature_spells_turn
        };
        (turn > 0 && self.play_permissions.no_more_spells_turn.get(&actor) == Some(&turn))
            || typed.get(&actor).is_some_and(|&locked| locked > 0 && locked == turn)
    }

    fn play_permission(&self, actor: SeatId, object: ObjectRef) -> Option<PlayPermissionView> {
        self.play_permissions
            .active
            .iter()
            .find_map(|(&id, permission)| {
                (permission.actor == actor
                    && permission.object == object
                    && self.player(actor).is_ok_and(|p| p.in_game)
                    && self.object(object).is_ok_and(|c| c.zone == Zone::Exile || c.zone == Zone::Graveyard || c.zone == Zone::Library))
                .then_some(PlayPermissionView {
                    id,
                    price: permission.price,
                })
            })
    }

    fn resolution_graveyard_cast(&self, actor: SeatId, object: ObjectRef) -> Option<ResolutionGraveyardCast> {
        let turn = self.scheduler.turn.number;
        let own_turn = self.player(actor).ok()?.turns_begun;
        self.play_permissions.resolution_graveyard_casts.get(&object.id).copied().filter(|g| {
            g.actor == actor && g.object == object && g.issued_turn == turn && g.issued_own_turn == own_turn
        })
    }
    fn resolution_free_cast(&self, actor: SeatId, object: ObjectRef) -> Option<crate::state::ResolutionFreeCast> {
        let turn = self.scheduler.turn.number;
        let own_turn = self.player(actor).ok()?.turns_begun;
        self.play_permissions.resolution_free_casts.get(&object.id).copied().filter(|g| {
            g.actor == actor && g.object == object && g.issued_turn == turn && g.issued_own_turn == own_turn
        })
    }
    fn can_cast_from_graveyard_this_turn(&self, actor: SeatId, object: ObjectRef, def: &CardDefinition) -> bool {
        let turn = self.scheduler.turn.number;
        self.can_play_from_graveyard_this_turn(actor, object, def)
            || (self.graveyard_turn_card_matches(actor, object, def)
                && self.play_permissions.graveyard_cast_with_exile.get(&actor) == Some(&turn))
    }
    fn has_one_owned_graveyard_creature_cast(&self, actor: SeatId) -> bool {
        let turn = self.scheduler.turn.number;
        turn > 0 && self.play_permissions.one_owned_graveyard_creature_casts.iter().any(|r| r.actor == actor && r.issued_turn == turn)
    }
    fn linked_exile_creature_cast_source(&self, actor: SeatId, subject: ObjectRef) -> Option<ObjectRef> {
        let turn = self.scheduler.turn.number;
        self.play_permissions.linked_exile_creature_casts.iter().find(|r| r.actor == actor && r.issued_turn == turn).filter(|_| {
            self.object(subject).is_ok_and(|c| c.zone == Zone::Exile)
        }).map(|r| r.source)
    }
}

pub trait AttackRecipientExt {
    fn recipient(&self) -> AttackRecipient;
}

impl AttackRecipientExt for AttackAssignment {
    #[inline]
    fn recipient(&self) -> AttackRecipient {
        match self.permanent {
            Some(permanent) => AttackRecipient::Object(crate::combat::AttackedObject {
                permanent,
                defending_player: self.defender,
            }),
            None => AttackRecipient::Player(self.defender),
        }
    }
}

pub trait ZoneDetailsExt {
    fn participant_match(&self, owner: SeatId, controller: SeatId) -> Option<bool>;
}
impl ZoneDetailsExt for crate::events::ZoneDetails {
    #[inline] fn participant_match(&self, owner: SeatId, controller: SeatId) -> Option<bool> {
        self.participants.map(|roles| roles.owner == owner && roles.controller == controller)
    }
}
pub trait CombatStateExt {
    fn attackers_declared(&self) -> bool;
}

impl CombatStateExt for CombatState {
    #[inline]
    fn attackers_declared(&self) -> bool {
        self.attackers_declared
    }
}

pub trait PaidCostReceiptExt: Sized {
    fn total_mana_spent(&self) -> Result<u32, Error>;
    fn mana_colors_spent(&self) -> impl Iterator<Item = ManaColor> + '_;
    fn paid_addon_count(&self, slot: CostSlotId) -> Option<u32>;
    fn object_for_slot(&self, slot: CostSlotId) -> Option<&PaidObjectCost>;
    fn departure_for_source(&self) -> Option<&PaidObjectCost>;
}

impl PaidCostReceiptExt for PaidCostReceipt {
    fn total_mana_spent(&self) -> Result<u32, Error> {
        self.mana_spent.into_iter().try_fold(0u32, |sum, units| {
            sum.checked_add(units)
                .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Paid mana total overflow"))
        })
    }

    fn mana_colors_spent(&self) -> impl Iterator<Item = ManaColor> + '_ {
        ManaColor::ALL
            .into_iter()
            .filter(|&color| color != ManaColor::Colorless && self.mana_spent[color.index()] != 0)
    }

    fn paid_addon_count(&self, slot: CostSlotId) -> Option<u32> {
        self.declaration
            .addons
            .iter()
            .find(|addon: &&DeclaredAddon| addon.slot == slot)
            .map(|addon| addon.repetitions)
    }

    fn object_for_slot(&self, slot: CostSlotId) -> Option<&PaidObjectCost> {
        self.objects.iter().find(|choice| choice.slot == slot)
    }

    fn departure_for_source(&self) -> Option<&PaidObjectCost> {
        self.objects
            .iter()
            .find(|choice| choice.object == self.announced_source)
    }
}

pub trait CostDeclarationExt: Sized {
    fn modes(&self) -> &[crate::artifacts::cost::ModeId];
}

impl CostDeclarationExt for CostDeclaration {
    #[inline]
    fn modes(&self) -> &[crate::artifacts::cost::ModeId] {
        self.declared_modes.as_slice()
    }
}

pub trait AttackFactsExt {
    fn attacks(&self) -> Option<&crate::events::departures::AttackFacts>;
}
impl AttackFactsExt for crate::events::departures::DepartureReceipt {
    #[inline] fn attacks(&self) -> Option<&crate::events::departures::AttackFacts> { self.facts.attack.as_ref() }
}
pub trait EventKindAttacksExt {
    fn attacks(&self) -> Option<bool>;
}
pub trait DepartureReceiptExt: Sized {
    fn effective(&self) -> Option<&CharacteristicFacts>;
    fn attack(&self, declaration: EventId) -> Option<&crate::events::departures::AttackFacts>;
}

impl DepartureReceiptExt for crate::events::departures::DepartureReceipt {
    #[inline]
    fn effective(&self) -> Option<&CharacteristicFacts> {
        self.facts.effective.as_ref()
    }

    #[inline]
    fn attack(&self, declaration: EventId) -> Option<&crate::events::departures::AttackFacts> {
        self.facts
            .attack
            .as_ref()
            .filter(|attack| attack.declaration == declaration)
    }
}

pub trait ChildManaExt: Copy {
    fn method(self) -> CastMethod;
    fn base(self) -> ManaCost;
    fn face(self) -> FaceState;
    fn printed_symbol(self) -> Option<PrintedSymbolPayment>;
    fn permits_foreign_exile(self) -> bool;
    fn is_printed_face(self) -> bool;
    fn admits_x(self, announced_x: Option<u32>) -> bool;
}

impl ChildManaExt for ChildMana {
    fn method(self) -> CastMethod {
        match self {
            Self::Free
            | Self::FreeDeclaration { .. }
            | Self::TopLibraryDeclaration { .. }
            | Self::ExileCohortDeclaration { .. }
            | Self::SiegeBack => CastMethod::WithoutManaCost,
            Self::Alternative { .. } => CastMethod::Printed,
            Self::PrintedFace { method, .. } => method,
        }
    }

    fn base(self) -> ManaCost {
        match self {
            Self::Free
            | Self::FreeDeclaration { .. }
            | Self::TopLibraryDeclaration { .. }
            | Self::ExileCohortDeclaration { .. }
            | Self::SiegeBack => ManaCost {
                generic: 0,
                colored: [0; 6],
            },
            Self::Alternative { base, .. } | Self::PrintedFace { base, .. } => base,
        }
    }

    fn face(self) -> FaceState {
        match self {
            Self::PrintedFace { face, .. }
            | Self::FreeDeclaration { face }
            | Self::TopLibraryDeclaration { face }
            | Self::ExileCohortDeclaration { face } => face,
            Self::SiegeBack => FaceState::Back,
            _ => FaceState::Front,
        }
    }

    fn printed_symbol(self) -> Option<PrintedSymbolPayment> {
        match self {
            Self::PrintedFace { symbol, .. } => symbol,
            _ => None,
        }
    }

    fn permits_foreign_exile(self) -> bool {
        matches!(self, Self::SiegeBack | Self::ExileCohortDeclaration { .. })
    }

    fn is_printed_face(self) -> bool {
        matches!(self, Self::PrintedFace { .. })
    }

    fn admits_x(self, announced_x: Option<u32>) -> bool {
        match self {
            Self::Free
            | Self::FreeDeclaration { .. }
            | Self::TopLibraryDeclaration { .. }
            | Self::ExileCohortDeclaration { .. }
            | Self::SiegeBack => announced_x.unwrap_or(0) == 0,
            Self::Alternative { x_units: 0, .. } | Self::PrintedFace { x_units: 0, .. } => {
                announced_x.is_none()
            }
            Self::Alternative { .. } | Self::PrintedFace { .. } => announced_x.is_some(),
        }
    }
}

pub trait ZoneProposalExt: Sized {
    fn for_object(state: &State, object: ObjectRef, destination: Zone, controller: Option<SeatId>) -> Result<Self, EventError>;
    fn with_discard_actor(self, actor: SeatId) -> Result<Self, EventError>;
}
impl ZoneProposalExt for ZoneProposal {
    fn for_object(state: &State, object: ObjectRef, destination: Zone, controller: Option<SeatId>) -> Result<Self, EventError> {
        let card = state.object(object)?;
        Ok(Self { object, origin: card.zone, owner: card.owner, destination, controller, discard_actor: None })
    }
    fn with_discard_actor(mut self, actor: SeatId) -> Result<Self, EventError> {
        if self.origin != Zone::Hand || self.destination != Zone::Graveyard {
            return Err(EventError::Invalid("discard actor requires hand to graveyard movement"));
        }
        self.discard_actor = Some(actor);
        Ok(self)
    }
}

pub trait EventKindExt: Sized {
    fn matches_cast_arrival(&self, origin: Zone, announced: ObjectRef, spell: ObjectRef) -> bool;
}

impl EventKindExt for EventKind {
    fn matches_cast_arrival(&self, origin: Zone, announced: ObjectRef, spell: ObjectRef) -> bool {
        announced.id == spell.id
            && announced.incarnation.checked_add(1) == Some(spell.incarnation)
            && matches!(self, Self::ZoneChanged {
                origin: actual_origin,
                from,
                to: Some(arrived),
                destination: Zone::Stack,
                ..
            } if *actual_origin == origin
                && *arrived == spell
                && *from == matches!(
                    origin,
                    Zone::Battlefield | Zone::Graveyard | Zone::Stack | Zone::Command
                ).then_some(announced))
    }
}

pub trait ZoneDraftPermissionExt {
    fn play_permission(&self) -> Option<&ConsumedPlayPermission>;
}
