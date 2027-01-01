use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};

use super::super::artifacts::{
    AbilityId, AbilityKind, CardDefinition, CommanderPairingKind, CommanderPermission,
};
use super::{
    AttachmentTarget, Card, Catalog, CommanderDesignationId, FixtureCard, GameResult, ObjectId,
    ObjectKind, ObjectRef, PhysicalCardId, SeatId, State, StateError, Zone,
};

#[derive(Clone, Copy)]
enum ZoneMoveAuthority<'a> {
    Ordinary,
    ConsumedExileGrant(&'a super::ConsumedPlayPermission),
    ResolvingExileCast,
}

/// Relative insertion position when moving a card into a library.
/// Library vectors are ordered bottom = index `0`, top = index `len`.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LibraryPosition {
    #[default]
    Top,
    Bottom,
    /// 1-based ordinal from the top; values `>= 2` map to `len.saturating_sub(n - 1)`.
    FromTop(usize),
    /// Insert into the library, then shuffle the owner's library.
    Shuffle,
}

impl LibraryPosition {
    pub fn validate(self) -> Result<(), &'static str> {
        match self {
            Self::Top | Self::Bottom | Self::Shuffle => Ok(()),
            Self::FromTop(n) if n >= 2 => Ok(()),
            Self::FromTop(_) => Err("library ordinal position must be >= 2"),
        }
    }

    /// Exact parity with Python `ZoneTransitionModel.library_index`.
    pub fn insertion_index(self, library_len: usize) -> usize {
        match self {
            Self::Top | Self::Shuffle => library_len,
            Self::Bottom => 0,
            Self::FromTop(n) => library_len.saturating_sub(n.saturating_sub(1)),
        }
    }
}

// Backwards-compatible packed `(turn, count)` encoding inside `Card.activation_uses: BTreeMap<AbilityId, u64>`.
// Single-use entries (`count == 1`) store bare `turn` (byte-for-byte identical to legacy snapshots).
// Multi-use entries (`count >= 2`) set bit 63, store `count` in bits 48..62, and `turn` in bits 0..47.
// Exhaust-once entries (CR 702.177) use `Card::PACKED_EXHAUST_USED` (`u64::MAX`, reserved sentinel).
const PACKED_ACTIVATION_USE_TAG: u64 = 1u64 << 63;
const PACKED_ACTIVATION_COUNT_SHIFT: u32 = 48;
const PACKED_ACTIVATION_COUNT_MASK: u64 = 0x7FFF;
const PACKED_ACTIVATION_TURN_MASK: u64 = (1u64 << 48) - 1;

impl Card {
    /// Sentinel value stored in `Card.activation_uses` for an `ExhaustOnce` ability
    /// that has been activated on this permanent incarnation (CR 702.177).
    /// Uses `u64::MAX` so it is strictly distinct from `PACKED_ACTIVATION_USE_TAG`
    /// multi-use entries (guarded in both `encode_activation_use` and `decode_activation_use`).
    pub const PACKED_EXHAUST_USED: u64 = u64::MAX;

    pub(crate) fn entered_as_enchantment_only(&self) -> bool {
        self.enchantment_return.is_some()
    }
}

fn encode_activation_use(turn: u64, count: u32) -> Result<u64, StateError> {
    if turn == 0 || turn > PACKED_ACTIVATION_TURN_MASK || count == 0 {
        return Err(StateError::Limit("activation use turn"));
    }
    if count == 1 {
        return Ok(turn);
    }
    if u64::from(count) > PACKED_ACTIVATION_COUNT_MASK {
        return Err(StateError::Limit("activation use count"));
    }
    let encoded =
        PACKED_ACTIVATION_USE_TAG | (u64::from(count) << PACKED_ACTIVATION_COUNT_SHIFT) | turn;
    if encoded == Card::PACKED_EXHAUST_USED {
        return Err(StateError::Limit("activation use count"));
    }
    Ok(encoded)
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

fn card_commander_permissions(card: &CardDefinition) -> impl Iterator<Item = &CommanderPermission> {
    card.abilities.iter().filter_map(|ability| match &ability.kind {
        AbilityKind::CommanderPermission { permission } => Some(permission),
        _ => None,
    })
}

fn has_may_be_commander(card: &CardDefinition) -> bool {
    card_commander_permissions(card)
        .any(|permission| *permission == CommanderPermission::MayBeCommander)
}

fn commander_permission_valid(permission: &CommanderPermission, card: &CardDefinition) -> bool {
    card.legendary
        && !card.token
        && match permission {
            CommanderPermission::MayBeCommander => true,
            CommanderPermission::Pairing {
                pairing,
                partner_name,
            } => match (pairing, partner_name) {
                (CommanderPairingKind::PartnerWith, Some(name)) => {
                    !name.is_empty()
                        && name.trim() == name
                        && !name.chars().any(char::is_control)
                        && !name.eq_ignore_ascii_case(&card.name)
                }
                (CommanderPairingKind::PartnerWith, None) | (_, Some(_)) => false,
                (_, None) => true,
            },
        }
}

fn is_legendary_card(card: &CardDefinition) -> bool {
    card.legendary && !card.token
}

fn is_legendary_creature(card: &CardDefinition) -> bool {
    is_legendary_card(card) && card.has_type(super::CardType::Creature)
}

fn commander_pair_valid(
    first: &CardDefinition,
    second: &CardDefinition,
    declared: Option<CommanderPairingKind>,
) -> bool {
    use CommanderPairingKind as Kind;

    if first.id == second.id {
        return false;
    }
    let mut matches = Vec::new();
    for (speaker, receiver) in [(first, second), (second, first)] {
        for permission in card_commander_permissions(speaker) {
            if !commander_permission_valid(permission, speaker) {
                continue;
            }
            let CommanderPermission::Pairing { pairing, .. } = permission else {
                continue;
            };
            let allows = match pairing {
                Kind::ChooseABackground => {
                    is_legendary_card(receiver)
                        && receiver.has_type(super::CardType::Enchantment)
                        && receiver
                            .subtypes
                            .iter()
                            .any(|name| name.eq_ignore_ascii_case("background"))
                }
                Kind::DoctorsCompanion => {
                    is_legendary_creature(speaker)
                        && is_legendary_creature(receiver)
                        && receiver.subtypes.len() == 2
                        && receiver
                            .subtypes
                            .iter()
                            .any(|name| name.eq_ignore_ascii_case("doctor"))
                        && receiver
                            .subtypes
                            .iter()
                            .any(|name| name.eq_ignore_ascii_case("time lord"))
                }
                _ => false,
            };
            if allows {
                matches.push(*pairing);
            }
        }
    }
    for left in card_commander_permissions(first) {
        if !commander_permission_valid(left, first) {
            continue;
        }
        let CommanderPermission::Pairing {
            pairing,
            partner_name,
        } = left
        else {
            continue;
        };
        for right in card_commander_permissions(second) {
            if !commander_permission_valid(right, second) {
                continue;
            }
            let CommanderPermission::Pairing {
                pairing: matching,
                partner_name: reciprocal,
            } = right
            else {
                continue;
            };
            if pairing != matching {
                continue;
            }
            let allows = match pairing {
                Kind::Partner => is_legendary_creature(first) && is_legendary_creature(second),
                Kind::PartnerWith => {
                    is_legendary_creature(first)
                        && is_legendary_creature(second)
                        && partner_name
                            .as_ref()
                            .is_some_and(|name| name.eq_ignore_ascii_case(&second.name))
                        && reciprocal
                            .as_ref()
                            .is_some_and(|name| name.eq_ignore_ascii_case(&first.name))
                }
                Kind::CharacterSelect
                | Kind::FatherAndSon
                | Kind::FriendsForever
                | Kind::Survivors => is_legendary_card(first) && is_legendary_card(second),
                _ => false,
            };
            if allows {
                matches.push(*pairing);
            }
        }
    }
    matches
        .into_iter()
        .filter(|candidate| declared.is_none_or(|kind| kind == *candidate))
        .count()
        == 1
}

/// Describe a checked physical mutation after the event owner has settled
/// any destination replacement. This value never leaves the state owner.
struct ZoneArrival {
    reference: ObjectRef,
    incarnation: u32,
    owner: SeatId,
    controller: SeatId,
    origin: Zone,
    source_seat: SeatId,
    destination: Zone,
    library_position: LibraryPosition,
    play_permission: Option<super::ConsumedPlayPermission>,
}

impl State {
    pub fn cards(&self) -> impl Iterator<Item = &Card> {
        self.cards.values()
    }

    pub fn card(&self, id: ObjectId) -> Option<&Card> {
        self.cards.get(&id)
    }

    pub fn object(&self, reference: ObjectRef) -> Result<&Card, StateError> {
        let card = self
            .card(reference.id)
            .ok_or(StateError::UnknownObject(reference.id))?;
        if card.incarnation != reference.incarnation {
            return Err(StateError::StaleObject(reference));
        }
        Ok(card)
    }

    pub(crate) fn object_mut(&mut self, reference: ObjectRef) -> Result<&mut Card, StateError> {
        self.object(reference)?;
        Ok(self.cards.get_mut(&reference.id).expect("verified object"))
    }

    pub(super) fn require_battlefield_object(
        &self,
        reference: ObjectRef,
    ) -> Result<&Card, StateError> {
        let card = self.object(reference)?;
        if card.zone != Zone::Battlefield {
            return Err(StateError::WrongZone(card.zone));
        }
        Ok(card)
    }

    pub(super) fn require_present_permanent(
        &self,
        reference: ObjectRef,
        reason: &'static str,
    ) -> Result<&Card, StateError> {
        let card = self.object(reference)?;
        if card.zone != Zone::Battlefield || card.phased_out {
            return Err(StateError::InvalidMutation(reason));
        }
        Ok(card)
    }

    pub(super) fn require_owned_zone_card(
        &self,
        id: ObjectId,
        owner: SeatId,
        zone: Zone,
        reason: &'static str,
    ) -> Result<&Card, StateError> {
        let card = self.card(id).ok_or(StateError::UnknownObject(id))?;
        if card.owner != owner || card.zone != zone {
            return Err(StateError::InvalidSnapshot(reason));
        }
        Ok(card)
    }

    pub fn objects_in(&self, seat: SeatId, zone: Zone) -> &[ObjectId] {
        self.player(seat)
            .ok()
            .and_then(|player| player.zones.get(&zone))
            .map_or(&[], Vec::as_slice)
    }

    pub fn battlefield(&self) -> impl Iterator<Item = &Card> + '_ {
        self.players.iter().flat_map(|player| {
            self.objects_in(player.id, Zone::Battlefield)
                .iter()
                .filter_map(|id| self.card(*id))
        })
    }

    pub fn top_of_library(&self, seat: SeatId) -> Option<ObjectRef> {
        self.objects_in(seat, Zone::Library)
            .last()
            .and_then(|id| self.card(*id))
            .map(Card::reference)
    }

    pub(crate) fn insert_card(
        &mut self,
        input: FixtureCard,
        kind: ObjectKind,
    ) -> Result<ObjectRef, StateError> {
        self.player(input.owner)?;
        let controller = self.player(input.controller)?;
        let acquired = (input.zone == Zone::Battlefield).then_some(
            super::AcquiredControlTurnCount::Count(controller.turns_begun),
        );
        if input.definition.is_empty() || input.definition.trim() != input.definition {
            return Err(StateError::InvalidSetup(
                "expected a nonempty catalog identity",
            ));
        }
        if !matches!(input.zone, Zone::Battlefield | Zone::Stack) && input.owner != input.controller
        {
            return Err(StateError::InvalidSetup(
                "a private or nonbattlefield zone is owned by its seat",
            ));
        }
        if input.tapped && input.zone != Zone::Battlefield {
            return Err(StateError::InvalidSetup(
                "only a battlefield object may be tapped",
            ));
        }
        let id = self
            .next_object
            .checked_add(1)
            .ok_or(StateError::Limit("object identity"))?;
        let physical = if kind == ObjectKind::Card {
            Some(
                self.next_physical
                    .checked_add(1)
                    .ok_or(StateError::Limit("physical card identity"))?,
            )
        } else {
            None
        };
        if input.commander {
            let existing = self
                .cards
                .values()
                .filter(|card| card.owner == input.owner && card.commander.is_some())
                .count();
            let max_commanders =
                if self.rules_profile().edition() == super::RulesEdition::StateAuthority {
                    2
                } else {
                    1
                };
            if physical.is_none() || existing >= max_commanders {
                return Err(StateError::Unsupported(
                    "unsupported physical commander designation",
                ));
            }
        }
        let obscures_top =
            input.zone == Zone::Library && self.library_top_disclosures.contains_key(&input.owner);
        if obscures_top {
            self.preflight_library_disclosure_retirement(input.owner)?;
            self.check_zone_timestamps(2)?;
        }
        let timestamp = self.next_timestamp()?;
        let control_timestamp = if self.records_acquisition_timestamps() {
            timestamp
        } else {
            0
        };
        self.next_object = id;
        if let Some(value) = physical {
            self.next_physical = value;
        }
        let physical = physical.map(PhysicalCardId);
        let commander = physical
            .filter(|_| input.commander)
            .map(CommanderDesignationId);
        let (known_to, revealed_to) = self.visibility(input.zone, input.owner);
        let card = Card {
            id: ObjectId(id),
            incarnation: 0,
            physical,
            definition: input.definition,
            kind,
            public_ref: self.rng.reference_alias(&self.game_id, timestamp),
            commander,
            commander_zone_pending: commander.is_some()
                && matches!(input.zone, Zone::Graveyard | Zone::Exile),
            owner: input.owner,
            controller: input.controller,
            zone: input.zone,
            timestamp,
            control_since: self.turn_sequence(),
            acquired_control_turn_count: acquired,
            control_timestamp,
            entered_on: self.turn_sequence(),
            tapped: input.tapped,
            next_untap_skip_steps: 0,
            skip_untap_for: BTreeSet::new(),
            untap_locks_while_source_tapped: Vec::new(),
            marked_damage: 0,
            deathtouch_damage: false,
            counters: Default::default(),
            counter_timestamps: BTreeMap::new(),
            face_down: false,
            face_down_form: None,
            turn_face_up_cost: None,
            manifest_arrival: None,
            face_state: super::FaceState::Front,
            flipped: false,
            enchantment_return: None,
            transformed_timestamp: None,
            saga_final_chapter: None,
            copied_token_form: None,
            synthetic_token_form: None,
            phased_out: false,
            goad_designations: Vec::new(),
            merged_cards: Vec::new(),
            mutation_count: 0,
            suspected: false,
            permanent_statuses: Default::default(),
            world_supertype_timestamp: None,
            phasing_record: None,
            source_continuity: None,
            battle_protector: None,
            unlocked_doors: None,
            known_to,
            revealed_to,
            attached_to: None,
            bestow_form: None,
            attachment_timestamp: None,
            attachment_effect: None,
            last_activation_turn: None,
            last_exerted_turn: None,
            activation_uses: BTreeMap::new(),
            chosen_color: None,
            chosen_creature_type: None,
            chosen_player: None,
            chosen_opponent: None,
            chosen_siege_mode: None,
            stack_play_permission: None,
            registered_copy: None,
            attachments: Default::default(),
            has_left_battlefield: false,
            prepared: Default::default(),
            prototyped: false,
            legacy_identity: None,
        };
        let reference = card.reference();
        self.index_insert(&card);
        self.cards.insert(card.id, card);
        if obscures_top {
            self.retire_obscured_library_top(input.owner);
        }
        Ok(reference)
    }

    pub(crate) fn create_token(
        &mut self,
        definition: super::CardId,
        controller: SeatId,
    ) -> Result<ObjectRef, StateError> {
        self.insert_token(definition, controller, controller)
    }

    pub(super) fn insert_token(
        &mut self,
        definition: super::CardId,
        owner: SeatId,
        controller: SeatId,
    ) -> Result<ObjectRef, StateError> {
        self.insert_card(
            FixtureCard {
                definition,
                owner,
                controller,
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            },
            ObjectKind::Token,
        )
    }

    /// Insert a non-token copy (`ObjectKind::Copy`, CR 704.5e / 707.10 / 707.12)
    /// into `Zone::Stack` or `Zone::Battlefield`.
    /// Callers inserting into `Zone::Stack` must push the corresponding
    /// `StackKind::Spell` entry referencing this object before `State::validate`.
    pub(crate) fn insert_copy(
        &mut self,
        definition: super::CardId,
        owner: SeatId,
        controller: SeatId,
        zone: Zone,
        tapped: bool,
    ) -> Result<ObjectRef, StateError> {
        if !matches!(zone, Zone::Stack | Zone::Battlefield) {
            return Err(StateError::WrongZone(zone));
        }
        self.insert_card(
            FixtureCard {
                definition,
                owner,
                controller,
                zone,
                tapped,
                commander: false,
            },
            ObjectKind::Copy,
        )
    }

    /// CR 704.5e: true when `reference` is an `ObjectKind::Copy` outside the
    /// stack, battlefield, and outside-the-game zones.
    pub fn should_copy_cease(&self, reference: ObjectRef) -> bool {
        self.object(reference)
            .is_ok_and(|card| card.kind == ObjectKind::Copy && card.kind.ceases_in_zone(card.zone))
    }

    /// Mark a fresh battlefield arrival as entering tapped without recording a
    /// `SourceTransition::Tapped` continuity event.
    pub(crate) fn mark_arrival_tapped(
        &mut self,
        reference: ObjectRef,
    ) -> Result<(), StateError> {
        let card = self.require_present_permanent(
            reference,
            "entered-tapped requires a phased-in battlefield permanent",
        )?;
        if (card.kind == ObjectKind::Card && card.incarnation == 0)
            || card.tapped
            || card.source_continuity.is_some()
        {
            return Err(StateError::InvalidMutation(
                "entered-tapped requires a fresh untapped arrival",
            ));
        }
        self.object_mut(reference)?.tapped = true;
        Ok(())
    }

    pub(crate) fn install_enchantment_return(
        &mut self, reference: ObjectRef, death: super::super::events::EventId,
    ) -> Result<(), StateError> {
        let card = self.object_mut(reference)?;
        if card.zone != Zone::Battlefield || card.physical.is_none() || card.face_down
            || card.enchantment_return.is_some()
        {
            return Err(StateError::InvalidMutation("enchantment return requires a new physical permanent"));
        }
        card.enchantment_return = Some(death);
        Ok(())
    }

    /// Check the same visible incarnation through the linked departure.
    pub(crate) fn can_return_departed_permanent(
        &self,
        catalog: &Catalog,
        arrival: ObjectRef,
        destination: Zone,
    ) -> bool {
        matches!(destination, Zone::Graveyard | Zone::Exile | Zone::Command)
            && self.object(arrival).is_ok_and(|card| {
                card.zone == destination
                    && card.kind == ObjectKind::Card
                    && !card.face_down
                    && self.player(card.owner).is_ok_and(|owner| owner.in_game)
                    && catalog.card(&card.definition).is_some_and(super::object_forms::is_permanent_definition)
            })
    }

    /// Validate a target for `Operation::ReanimateTargets`: must be a face-up
    /// permanent card (`ObjectKind::Card`) in a live player's graveyard.
    pub(crate) fn validate_reanimate_target(
        &self,
        catalog: &Catalog,
        target: ObjectRef,
    ) -> Result<(), StateError> {
        let card = self.object(target)?;
        if card.kind != ObjectKind::Card
            || card.zone != Zone::Graveyard
            || card.face_down
            || !self.player(card.owner)?.in_game
        {
            return Err(StateError::InvalidMutation(
                "reanimate target must be a face-up card in a live player's graveyard",
            ));
        }
        let definition = catalog
            .card(&card.definition)
            .ok_or_else(|| StateError::UnknownCard(card.definition.clone()))?;
        if !super::object_forms::is_permanent_definition(definition) {
            return Err(StateError::InvalidMutation(
                "reanimate target must be a permanent card",
            ));
        }
        Ok(())
    }

    /// Validate the exiled card backing a `MadnessCastChoice` resolution: must
    /// be the live actor's face-up physical card in exile.
    pub(crate) fn validate_madness_exiled_card(
        &self,
        actor: SeatId,
        target: ObjectRef,
    ) -> Result<(), StateError> {
        self.require_live_seat(actor, "madness actor is no longer in the game")?;
        let card = self.object(target)?;
        if card.kind != ObjectKind::Card
            || card.zone != Zone::Exile
            || card.owner != actor
            || card.controller != actor
            || card.face_down
        {
            return Err(StateError::InvalidMutation(
                "madness requires the actor's face-up exiled card",
            ));
        }
        Ok(())
    }

    fn index_insert(&mut self, card: &Card) {
        if card.zone.is_indexed() {
            self.players[usize::from(card.index_seat().0)]
                .zones
                .entry(card.zone)
                .or_default()
                .push(card.id);
        }
    }

    pub(super) fn index_remove(&mut self, seat: SeatId, zone: Zone, id: ObjectId) {
        if let Some(members) = self.players[usize::from(seat.0)].zones.get_mut(&zone) {
            members.retain(|member| *member != id);
        }
    }

    fn visibility(&self, zone: Zone, owner: SeatId) -> (BTreeSet<SeatId>, BTreeSet<SeatId>) {
        if zone.is_public() {
            let known: BTreeSet<_> = self.players.iter().map(|player| player.id).collect();
            return (known.clone(), known);
        }
        let known = if zone == Zone::Hand {
            BTreeSet::from([owner])
        } else {
            BTreeSet::new()
        };
        (known, BTreeSet::new())
    }

    pub(crate) fn move_object(
        &mut self,
        reference: ObjectRef,
        destination: Zone,
        controller: Option<SeatId>,
    ) -> Result<ObjectRef, StateError> {
        self.move_object_with_library_position(
            reference,
            destination,
            controller,
            LibraryPosition::Top,
        )
    }

    pub(crate) fn move_object_with_library_position(
        &mut self,
        reference: ObjectRef,
        destination: Zone,
        controller: Option<SeatId>,
        library_position: LibraryPosition,
    ) -> Result<ObjectRef, StateError> {
        if destination == Zone::Library {
            library_position
                .validate()
                .map_err(StateError::InvalidMutation)?;
        }
        let Some(plan) = self.plan_zone_move(
            reference,
            destination,
            controller,
            false,
            ZoneMoveAuthority::Ordinary,
            library_position,
        )?
        else {
            return Ok(reference);
        };
        let owner = plan.owner;
        let obscures_top = destination == Zone::Library
            && self.library_top_disclosures.contains_key(&owner)
            && library_position
                .insertion_index(self.objects_in(owner, Zone::Library).len())
                == self.objects_in(owner, Zone::Library).len();
        if obscures_top {
            self.preflight_library_disclosure_retirement(owner)?;
        }
        self.check_zone_timestamps(1 + usize::from(obscures_top))?;
        let arrival = self.apply_zone_move(plan);
        if obscures_top {
            self.retire_obscured_library_top(owner);
        }
        Ok(arrival)
    }

    pub(crate) fn commit_resolved_zone_moves(
        &mut self,
        resolved: &super::super::events::ResolvedZoneMoves,
    ) -> Result<Vec<ObjectRef>, StateError> {
        let mut plans = Vec::with_capacity(resolved.movements().len());
        for movement in resolved.movements() {
            let reference = movement.reference();
            let card = self.object(reference)?;
            if card.zone != movement.origin()
                || card.owner != movement.owner()
                || card.commander != movement.commander()
            {
                return Err(StateError::InvalidMutation(
                    "resolved zone event no longer matches the live object",
                ));
            }
            let authority = match (movement.play_permission(), movement.is_resolving_exile_cast()) {
                (None, false) => ZoneMoveAuthority::Ordinary,
                (Some(receipt), false) => ZoneMoveAuthority::ConsumedExileGrant(receipt),
                (None, true) => ZoneMoveAuthority::ResolvingExileCast,
                (Some(_), true) => {
                    return Err(StateError::InvalidMutation(
                        "zone move has two cast authorities",
                    ));
                }
            };
            plans.push((
                reference,
                self.plan_zone_move(
                    reference,
                    movement.destination(),
                    movement.controller(),
                    true,
                    authority,
                    movement.library_position(),
                )?,
            ));
        }
        self.commit_zone_plans(plans, false)
    }

    fn plan_zone_move(
        &self,
        reference: ObjectRef,
        destination: Zone,
        controller: Option<SeatId>,
        commander_replacement_resolved: bool,
        authority: ZoneMoveAuthority<'_>,
        library_position: LibraryPosition,
    ) -> Result<Option<ZoneArrival>, StateError> {
        let card = self.object(reference)?;
        let origin = card.zone;
        let owner = card.owner;
        let old_controller = card.controller;
        let source_seat = card.index_seat();
        let controller = if matches!(destination, Zone::Battlefield | Zone::Stack) {
            controller.unwrap_or(if origin == Zone::Stack {
                old_controller
            } else {
                owner
            })
        } else {
            if controller.is_some_and(|seat| seat != owner) {
                return Err(StateError::InvalidMutation(
                    "a nonbattlefield zone is indexed by owner",
                ));
            }
            owner
        };
        self.player(controller)?;
        if origin == Zone::Outside {
            return Err(StateError::WrongZone(origin));
        }
        let play_permission = if let ZoneMoveAuthority::ConsumedExileGrant(receipt) = authority {
            if receipt.object() != reference
                || receipt.actor() != controller
                || origin != Zone::Exile
                || card.face_down
                || !matches!(destination, Zone::Stack | Zone::Battlefield)
                || !self.valid_play_permission_departure(receipt)
            {
                return Err(StateError::InvalidMutation(
                    "zone placement differs from the consumed play permission",
                ));
            }
            Some(receipt)
        } else {
            None
        };
        let resolving_exile_cast = matches!(authority, ZoneMoveAuthority::ResolvingExileCast);
        if resolving_exile_cast
            && (origin != Zone::Exile
                || destination != Zone::Stack
                || card.face_down
                || card.physical.is_none())
        {
            return Err(StateError::InvalidMutation(
                "Resolving exile cast must move its face-up physical card from exile to the stack",
            ));
        }
        if destination == Zone::Stack
            && controller != owner
            && play_permission.is_none()
            && !resolving_exile_cast
        {
            return Err(StateError::Unsupported(
                "casting an object owned by another player requires its exact consumed exile permission",
            ));
        }
        if card.kind.is_synthetic()
            && card.has_left_battlefield
            && destination != Zone::Outside
        {
            return Err(StateError::InvalidMutation(
                "a departed token or copy cannot move again",
            ));
        }
        if origin == destination && !matches!(origin, Zone::Exile | Zone::Command) {
            if origin == Zone::Battlefield && controller != old_controller {
                return Err(StateError::InvalidMutation(
                    "use the control transfer operation",
                ));
            }
            return Ok(None);
        }
        if card.commander.is_some()
            && matches!(destination, Zone::Hand | Zone::Library)
            && !commander_replacement_resolved
        {
            return Err(StateError::Unsupported(
                "moving a commander to hand or library requires its owner's zone replacement decision",
            ));
        }
        if origin.is_indexed() && !self.objects_in(source_seat, origin).contains(&reference.id) {
            return Err(StateError::InvalidSnapshot(
                "zone departure has no current membership",
            ));
        }
        let incarnation = card
            .incarnation
            .checked_add(1)
            .ok_or(StateError::Limit("object incarnation"))?;
        Ok(Some(ZoneArrival {
            reference,
            incarnation,
            owner,
            controller,
            origin,
            source_seat,
            destination,
            library_position,
            play_permission: play_permission.cloned(),
        }))
    }

    pub(super) fn check_zone_timestamps(&self, count: usize) -> Result<(), StateError> {
        self.timestamp
            .checked_add(count as u64)
            .ok_or(StateError::Limit("timestamp"))?;
        Ok(())
    }

    fn commit_zone_plans(
        &mut self,
        plans: Vec<(ObjectRef, Option<ZoneArrival>)>,
        below_current_library_top: bool,
    ) -> Result<Vec<ObjectRef>, StateError> {
        let mut seen = BTreeSet::new();
        if plans
            .iter()
            .any(|(reference, _)| !seen.insert(reference.id))
        {
            return Err(StateError::InvalidMutation("zone batch repeats an object"));
        }
        let mut obscured = BTreeSet::new();
        if !below_current_library_top && !self.library_top_disclosures.is_empty() {
            for plan in plans.iter().filter_map(|(_, plan)| plan.as_ref()) {
                if plan.destination != Zone::Library {
                    continue;
                }
                let library_len = self.objects_in(plan.owner, Zone::Library).len();
                if plan.library_position.insertion_index(library_len) != library_len {
                    continue;
                }
                if let Some(reveal) = self.library_top_disclosures.get(&plan.owner)
                    && !plans.iter().any(|(reference, movement)| {
                        *reference == reveal.occurrence && movement.is_some()
                    })
                    && obscured.insert(plan.owner)
                {
                    self.preflight_library_disclosure_retirement(plan.owner)?;
                }
            }
        }
        let stamps = plans
            .iter()
            .filter(|(_, plan)| plan.is_some())
            .count()
            .checked_add(obscured.len())
            .ok_or(StateError::Limit("timestamp"))?;
        self.check_zone_timestamps(stamps)?;
        let arrivals = plans
            .into_iter()
            .map(|(reference, plan)| plan.map_or(reference, |plan| self.apply_zone_move(plan)))
            .collect();
        for owner in obscured {
            self.retire_obscured_library_top(owner);
        }
        Ok(arrivals)
    }

    fn apply_zone_move(&mut self, plan: ZoneArrival) -> ObjectRef {
        let ZoneArrival {
            reference,
            incarnation,
            owner,
            controller,
            origin,
            source_seat,
            destination,
            library_position,
            play_permission,
        } = plan;
        let entered_on = self.turn_sequence();
        let controller_turns = self.players[usize::from(controller.0)].turns_begun;
        let timestamp = self
            .next_timestamp()
            .expect("timestamp reserved for checked zone movement");
        let control_timestamp = if self.records_acquisition_timestamps() {
            timestamp
        } else {
            0
        };
        let alias = self.rng.reference_alias(&self.game_id, timestamp);
        let (known_to, revealed_to) = self.visibility(destination, owner);
        if origin == Zone::Battlefield {
            crate::game::layers::expire_bound_land_source(self, reference, false);
            self.regeneration_prohibited.retain(|object| *object != reference);
            self.forget_soulbond_member(reference);
        }
        self.detach_for_departure(reference);
        self.index_remove(source_seat, origin, reference.id);
        if origin == Zone::Library {
            self.library_knowledge.remove(&reference.id);
            self.remove_library_disclosure(owner, reference);
        } else if origin == Zone::Exile {
            self.forget_object_play_permissions(reference.id);
            self.forget_exile_link_subject(reference);
        } else if origin == Zone::Graveyard {
            self.forget_object_play_permissions(reference.id);
        }
        let card = self
            .cards
            .get_mut(&reference.id)
            .expect("validated card disappeared");
        card.incarnation = incarnation;
        card.controller = controller;
        card.zone = destination;
        card.timestamp = timestamp;
        card.public_ref = alias;
        card.tapped = false;
        card.next_untap_skip_steps = 0;
        card.skip_untap_for.clear();
        card.untap_locks_while_source_tapped.clear();
        card.marked_damage = 0;
        card.deathtouch_damage = false;
        card.counters.clear();
        card.counter_timestamps.clear();
        card.face_down = false;
        card.face_down_form = None;
        card.turn_face_up_cost = None;
        card.manifest_arrival = None;
        card.face_state = super::FaceState::Front;
        card.transformed_timestamp = None;
        card.flipped = false;
        card.enchantment_return = None;
        card.saga_final_chapter = None;
        card.last_activation_turn = None;
        card.last_exerted_turn = None;
        card.activation_uses.clear();
        card.chosen_color = None;
        card.chosen_creature_type = None;
        card.chosen_player = None;
        card.chosen_opponent = None;
        card.chosen_siege_mode = None;
        card.stack_play_permission = if destination == Zone::Stack {
            play_permission
        } else {
            None
        };
        card.phased_out = false;
        card.goad_designations.clear();
        card.suspected = false;
        card.permanent_statuses = Default::default();
        card.prepared = Default::default();
        card.world_supertype_timestamp = None;
        card.phasing_record = None;
        card.source_continuity = None;
        card.battle_protector = None;
        card.unlocked_doors = None;
        card.known_to = known_to;
        card.revealed_to = revealed_to;
        card.commander_zone_pending =
            card.commander.is_some() && matches!(destination, Zone::Graveyard | Zone::Exile);
        if destination == Zone::Battlefield {
            card.acquired_control_turn_count =
                Some(super::AcquiredControlTurnCount::Count(controller_turns));
            card.control_since = entered_on;
            card.control_timestamp = control_timestamp;
            card.entered_on = entered_on;
        } else {
            card.acquired_control_turn_count = None;
            card.control_since = 0;
            card.control_timestamp = 0;
            card.entered_on = 0;
            if card.kind.is_synthetic() && origin == Zone::Battlefield {
                card.has_left_battlefield = true;
            }
        }
        let result = card.reference();
        if destination.is_indexed() {
            let zone = self.players[usize::from(card.index_seat().0)]
                .zones
                .entry(destination)
                .or_default();
            if destination == Zone::Library {
                let index = library_position.insertion_index(zone.len());
                zone.insert(index, card.id);
            } else {
                zone.push(card.id);
            }
        }
        result
    }

    pub fn activation_uses_this_turn(&self, object: ObjectRef, ability: &AbilityId) -> u32 {
        let current_turn = self.turn_sequence();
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

    pub(crate) fn activation_used_this_turn(
        &self,
        reference: ObjectRef,
        ability: &AbilityId,
    ) -> bool {
        self.activation_uses_this_turn(reference, ability) > 0
    }

    pub fn activation_exhausted(&self, object: ObjectRef, ability: &AbilityId) -> bool {
        self.object(object).ok().is_some_and(|card| {
            card.activation_uses
                .get(ability)
                .copied()
                .is_some_and(|encoded| encoded == Card::PACKED_EXHAUST_USED)
        })
    }

    pub(crate) fn record_exhaust_activation(
        &mut self,
        reference: ObjectRef,
        ability: &AbilityId,
    ) -> Result<(), StateError> {
        let card = self.object(reference)?;
        if card.zone != Zone::Battlefield
            || ability.is_empty()
            || self.activation_exhausted(reference, ability)
        {
            return Err(StateError::InvalidMutation(
                "exhaust activation has no current unused permanent occurrence",
            ));
        }
        let uses = &mut self.object_mut(reference)?.activation_uses;
        uses.insert(ability.clone(), Card::PACKED_EXHAUST_USED);
        Ok(())
    }

    pub(crate) fn record_activation_use_with_limit(
        &mut self,
        reference: ObjectRef,
        ability: &AbilityId,
        max_uses: u32,
    ) -> Result<u32, StateError> {
        let turn = self.turn_sequence();
        let card = self.object(reference)?;
        let current_uses = self.activation_uses_this_turn(reference, ability);
        if turn == 0
            || card.zone != Zone::Battlefield
            || ability.is_empty()
            || max_uses == 0
            || current_uses >= max_uses
        {
            return Err(StateError::InvalidMutation(
                "activation use has no current unused permanent occurrence",
            ));
        }
        let next_uses = current_uses
            .checked_add(1)
            .ok_or(StateError::Limit("activation use count"))?;
        let encoded = encode_activation_use(turn, next_uses)?;
        let uses = &mut self.object_mut(reference)?.activation_uses;
        uses.retain(|_, recorded| {
            *recorded == Card::PACKED_EXHAUST_USED
                || decode_activation_use(*recorded).is_some_and(|(t, _)| t == turn)
        });
        uses.insert(ability.clone(), encoded);
        Ok(next_uses)
    }

    pub(crate) fn record_activation_use(
        &mut self,
        reference: ObjectRef,
        ability: &AbilityId,
    ) -> Result<(), StateError> {
        self.record_activation_use_with_limit(reference, ability, 1)
            .map(|_| ())
    }

    pub(crate) fn change_control(
        &mut self,
        reference: ObjectRef,
        controller: SeatId,
    ) -> Result<(), StateError> {
        let controller_turns = self
            .require_live_seat(controller, "controller is no longer in the game")?
            .turns_begun;
        let card = self.require_battlefield_object(reference)?;
        let previous = card.controller;
        if previous != controller {
            super::super::combat::validate_removal_from_combat(self, reference).map_err(|_| {
                StateError::InvalidMutation(
                    "cannot remove a participant from a held damage assignment",
                )
            })?;
            let sequence = self.turn_sequence();
            let mut clock = self.timestamp;
            let control_timestamp = if self.records_acquisition_timestamps() {
                clock = clock
                    .checked_add(1)
                    .ok_or(StateError::Limit("control timestamp"))?;
                clock
            } else {
                0
            };
            let continuity = super::object_forms::continued_source(
                card.source_continuity,
                super::super::layers::SourceTransition::ControlChanged,
                &mut clock,
            )?;
            let _ = super::super::combat::remove_from_combat(self, reference);
            self.timestamp = clock;
            self.forget_soulbond_member(reference);
            self.index_remove(previous, Zone::Battlefield, reference.id);
            let card = self.object_mut(reference)?;
            card.controller = controller;
            card.control_since = sequence;
            card.acquired_control_turn_count =
                Some(super::AcquiredControlTurnCount::Count(controller_turns));
            card.control_timestamp = control_timestamp;
            card.source_continuity = continuity;
            if card.battle_protector == Some(controller) {
                card.battle_protector = None;
            }
            if card.face_down {
                card.known_to = BTreeSet::from([controller]);
            }
            self.players[usize::from(controller.0)]
                .zones
                .entry(Zone::Battlefield)
                .or_default()
                .push(reference.id);
        }
        Ok(())
    }

    pub(crate) fn clear_commander_zone_pending(
        &mut self,
        reference: ObjectRef,
    ) -> Result<(), StateError> {
        let card = self.object_mut(reference)?;
        if !card.commander_zone_pending {
            return Err(StateError::InvalidMutation(
                "no pending command-zone choice for incarnation",
            ));
        }
        card.commander_zone_pending = false;
        Ok(())
    }

    pub(crate) fn set_tapped(
        &mut self,
        reference: ObjectRef,
        tapped: bool,
    ) -> Result<(), StateError> {
        let card = self.require_present_permanent(
            reference,
            "only a phased-in battlefield object can tap or untap",
        )?;
        if card.tapped == tapped {
            return Ok(());
        }
        let transition = if tapped {
            super::super::layers::SourceTransition::Tapped
        } else {
            super::super::layers::SourceTransition::Untapped
        };
        let mut clock = self.timestamp;
        let continuity =
            super::object_forms::continued_source(card.source_continuity, transition, &mut clock)?;
        self.timestamp = clock;
        let card = self.object_mut(reference)?;
        card.tapped = tapped;
        card.source_continuity = continuity;
        if !tapped {
            super::super::layers::expire_tapped_source_modifiers(self, reference);
        }
        Ok(())
    }

    pub(crate) fn prohibit_next_untap(
        &mut self,
        reference: ObjectRef,
        steps: u8,
    ) -> Result<(), StateError> {
        if !matches!(steps, 1 | 2) {
            return Err(StateError::InvalidMutation(
                "next-untap prohibition step count must be 1 or 2",
            ));
        }
        self.require_present_permanent(
            reference,
            "next-untap prohibition requires a phased-in battlefield permanent",
        )?;
        let card = self.object_mut(reference).expect("checked permanent");
        card.next_untap_skip_steps = card.next_untap_skip_steps.max(steps);
        Ok(())
    }

    pub(crate) fn prohibit_actor_untap(
        &mut self,
        reference: ObjectRef,
        actor: SeatId,
    ) -> Result<(), StateError> {
        self.require_live_seat(actor, "untap prohibition needs a live actor")?;
        self.require_present_permanent(reference, "untap prohibition needs a present source")?;
        self.object_mut(reference)?.skip_untap_for.insert(actor);
        Ok(())
    }

    pub(crate) fn expire_actor_untap(&mut self, actor: SeatId) -> BTreeSet<ObjectRef> {
        let prohibited: BTreeSet<_> = self.battlefield()
            .filter(|card| card.skip_untap_for.contains(&actor))
            .map(Card::reference)
            .collect();
        for &reference in &prohibited {
            self.object_mut(reference).expect("current battlefield object")
                .skip_untap_for.remove(&actor);
        }
        prohibited
    }

    /// CR 701.39a: Exert a phased-in battlefield permanent so it skips the
    /// acting player's next untap step and records this turn for
    /// "if this creature hasn't been exerted this turn" checks.
    pub(crate) fn exert_permanent(&mut self, reference: ObjectRef) -> Result<(), StateError> {
        let actor = self.object(reference)?.controller;
        self.prohibit_actor_untap(reference, actor)?;
        let turn = self.turn_sequence();
        let card = self.object_mut(reference).expect("checked permanent");
        card.last_exerted_turn = Some(turn);
        Ok(())
    }

    /// Returns `true` if this exact battlefield permanent incarnation was
    /// exerted during the current turn (CR 701.39 / CR 400.7).
    pub fn exerted_this_turn(&self, reference: ObjectRef) -> bool {
        let Ok(card) = self.object(reference) else {
            return false;
        };
        card.zone == Zone::Battlefield
            && !card.phased_out
            && card.last_exerted_turn == Some(self.turn_sequence())
    }

    pub(crate) fn consume_next_untap_skip(
        &mut self,
        reference: ObjectRef,
    ) -> Result<bool, StateError> {
        let card = self.require_present_permanent(
            reference,
            "next-untap consumption requires a phased-in battlefield permanent",
        )?;
        if card.next_untap_skip_steps == 0 {
            return Ok(false);
        }
        let card = self.object_mut(reference).expect("checked permanent");
        card.next_untap_skip_steps -= 1;
        Ok(true)
    }

    /// Record that `target` does not untap during its controller's untap step
    /// for as long as `source` remains on the battlefield, phased in, and
    /// continuously tapped at `snapshot` (CR 611.2a).
    pub(crate) fn lock_untap_while_source_tapped(
        &mut self,
        target: ObjectRef,
        source: ObjectRef,
        snapshot: super::super::layers::SourceContinuitySnapshot,
    ) -> Result<bool, StateError> {
        self.require_present_permanent(
            target,
            "while-source-tapped untap lock requires a phased-in battlefield permanent",
        )?;
        let card = self.object_mut(target).expect("checked permanent");
        if let Some(existing) = card
            .untap_locks_while_source_tapped
            .iter_mut()
            .find(|lock| lock.source == source && lock.controller.is_none())
        {
            if existing.snapshot == snapshot {
                return Ok(false);
            }
            existing.snapshot = snapshot;
            return Ok(true);
        }
        card.untap_locks_while_source_tapped
            .push(super::UntapSourceLock { source, snapshot, controller: None });
        Ok(true)
    }

    pub(crate) fn lock_untap_while_source_controlled(
        &mut self, target: ObjectRef, source: ObjectRef, controller: SeatId,
    ) -> Result<bool, StateError> {
        self.require_present_permanent(target, "untap restraint requires a present permanent")?;
        if self.require_present_permanent(source, "untap restraint needs a present source")?.controller
            != controller
        {
            return Ok(false);
        }
        let snapshot = self.start_source_continuity(source)?.snapshot();
        let locks = &mut self.object_mut(target)?.untap_locks_while_source_tapped;
        if let Some(lock) = locks.iter_mut().find(|lock| lock.source == source && lock.controller.is_some()) {
            if lock.controller == Some(controller)
                && lock.snapshot.control_epoch == snapshot.control_epoch
                && lock.snapshot.phase_epoch == snapshot.phase_epoch
            {
                return Ok(false);
            }
            lock.controller = Some(controller);
            lock.snapshot = snapshot;
            return Ok(true);
        }
        locks.push(super::UntapSourceLock { source, snapshot, controller: Some(controller) });
        Ok(true)
    }

    /// Prune expired source-dependent untap locks on `reference` and return
    /// whether at least one lock still prohibits untapping during the untap step.
    pub(crate) fn retain_and_check_untap_source_locks(
        &mut self,
        reference: ObjectRef,
    ) -> Result<bool, StateError> {
        let card = self.require_present_permanent(
            reference,
            "untap source-lock check requires a phased-in battlefield permanent",
        )?;
        if card.untap_locks_while_source_tapped.is_empty() {
            return Ok(false);
        }
        let locks = card.untap_locks_while_source_tapped.clone();
        let kept: Vec<super::UntapSourceLock> = locks
            .into_iter()
            .filter(|lock| {
                self.object(lock.source).is_ok_and(|src| {
                    src.zone == Zone::Battlefield
                        && !src.phased_out
                        && src.source_continuity.is_some_and(|history| match lock.controller {
                            Some(controller) => src.controller == controller
                                && history.control_continues(lock.snapshot),
                            None => src.tapped && history.tap_continues(lock.snapshot),
                        })
                })
            })
            .collect();
        let locked = !kept.is_empty();
        let card = self.object_mut(reference).expect("checked permanent");
        card.untap_locks_while_source_tapped = kept;
        Ok(locked)
    }

    pub(crate) fn mark_damage(
        &mut self,
        reference: ObjectRef,
        amount: u32,
        deathtouch: bool,
    ) -> Result<(), StateError> {
        self.require_present_permanent(
            reference,
            "damage requires a phased-in battlefield object",
        )?;
        let card = self.object_mut(reference).expect("checked permanent");
        card.marked_damage = card
            .marked_damage
            .checked_add(amount)
            .ok_or(StateError::Limit("marked damage"))?;
        card.deathtouch_damage |= deathtouch && amount != 0;
        Ok(())
    }

    pub(crate) fn clear_regeneration_damage(
        &mut self,
        reference: ObjectRef,
    ) -> Result<(), StateError> {
        let card =
            self.require_present_permanent(reference, "regeneration requires a present permanent")?;
        if card.marked_damage != 0 || card.deathtouch_damage {
            let card = self.object_mut(reference)?;
            card.marked_damage = 0;
            card.deathtouch_damage = false;
        }
        Ok(())
    }

    pub(crate) fn clear_deathtouch_damage(
        &mut self,
        reference: ObjectRef,
    ) -> Result<(), StateError> {
        self.require_battlefield_object(reference)?;
        self.object_mut(reference)
            .expect("checked battlefield object")
            .deathtouch_damage = false;
        Ok(())
    }

    pub(crate) fn clear_damage(&mut self) {
        let members = self
            .players
            .iter()
            .filter_map(|player| player.zones.get(&Zone::Battlefield))
            .flatten();
        for id in members {
            let current = self
                .cards
                .get(id)
                .expect("battlefield membership has no object");
            if current.marked_damage == 0 && !current.deathtouch_damage {
                continue;
            }
            let card = self
                .cards
                .get_mut(id)
                .expect("battlefield membership has no object");
            card.marked_damage = 0;
            card.deathtouch_damage = false;
        }
    }

    /// CR 514.2 / CR 702.171b: clear all saddled designations during cleanup.
    pub(crate) fn clear_saddled_at_cleanup(&mut self) {
        let members = self
            .players
            .iter()
            .filter_map(|player| player.zones.get(&Zone::Battlefield))
            .flatten();
        for id in members {
            let current = self
                .cards
                .get(id)
                .expect("battlefield membership has no object");
            if !current.permanent_statuses.saddled {
                continue;
            }
            let card = self
                .cards
                .get_mut(id)
                .expect("battlefield membership has no object");
            card.permanent_statuses.saddled = false;
        }
    }

    pub(crate) fn add_counters(
        &mut self,
        reference: ObjectRef,
        name: &str,
        amount: u32,
    ) -> Result<u32, StateError> {
        let name = super::counters::canonical_counter_name(name);
        let counter = crate::game::artifacts::CounterKind::for_name(&name).ok_or(
            StateError::Unsupported("this counter has no native placement owner"),
        )?;
        let card = self.require_battlefield_object(reference)?;
        let before = card.counters.get(&name).copied().unwrap_or(0);
        let after = before
            .checked_add(amount)
            .ok_or(StateError::Limit("counters"))?;
        self.commit_counter_amounts(&[crate::game::events::CounterAmountUpdate {
            object: reference,
            counter,
            before,
            after,
        }])?;
        Ok(after)
    }

    pub(super) fn detach_for_departure(&mut self, reference: ObjectRef) {
        let card = self
            .cards
            .get_mut(&reference.id)
            .expect("validated card disappeared");
        let target = card.attached_to;
        card.clear_attachment();
        let attachments = std::mem::take(&mut card.attachments);
        match target {
            Some(AttachmentTarget::Object(target)) => {
                if let Ok(target) = self.object_mut(target) {
                    target.attachments.remove(&reference);
                }
            }
            Some(AttachmentTarget::Player(seat)) => {
                if let Ok(player) = self.player_mut(seat) {
                    player.attachments.remove(&reference);
                }
            }
            None => {}
        }
        for child in attachments {
            if let Ok(child) = self.object_mut(child) {
                child.clear_attachment();
            }
        }
    }

    pub(crate) fn draw(
        &mut self,
        seat: SeatId,
        count: usize,
    ) -> Result<Vec<ObjectRef>, StateError> {
        self.player(seat)?;
        let library = self.objects_in(seat, Zone::Library);
        let available = library.len();
        let mut plans = Vec::with_capacity(count.min(available));
        for id in library.iter().rev().take(count) {
            let card = self.require_owned_zone_card(
                *id,
                seat,
                Zone::Library,
                "draw requires current owner library membership",
            )?;
            let reference = card.reference();
            plans.push((
                reference,
                self.plan_zone_move(
                    reference,
                    Zone::Hand,
                    None,
                    false,
                    ZoneMoveAuthority::Ordinary,
                    LibraryPosition::Top,
                )?,
            ));
        }
        let cards = self.commit_zone_plans(plans, false)?;
        if count > available {
            self.mark_empty_draw_attempt(seat)?;
        }
        Ok(cards)
    }

    pub(crate) fn mark_empty_draw_attempt(&mut self, seat: SeatId) -> Result<(), StateError> {
        if !self.player(seat)?.in_game || !self.objects_in(seat, Zone::Library).is_empty() {
            return Err(StateError::InvalidMutation(
                "an empty draw attempt requires a live seat without a library card",
            ));
        }
        self.player_mut(seat)?.attempted_empty_draw = true;
        Ok(())
    }

    pub(crate) fn bottom_hand(
        &mut self,
        seat: SeatId,
        objects: &[ObjectRef],
    ) -> Result<(), StateError> {
        let plans = self.plan_hand_to_library(seat, objects.iter().copied())?;
        self.commit_zone_plans(plans, true)?;
        if !objects.is_empty() {
            let library = self
                .player_mut(seat)?
                .zones
                .get_mut(&Zone::Library)
                .expect("just inserted library cards");
            library.rotate_right(objects.len());
        }
        Ok(())
    }

    pub(crate) fn return_hand_to_library(&mut self, seat: SeatId) -> Result<(), StateError> {
        let references = self
            .objects_in(seat, Zone::Hand)
            .iter()
            .map(|id| {
                self.card(*id)
                    .map(Card::reference)
                    .ok_or(StateError::UnknownObject(*id))
            })
            .collect::<Result<Vec<_>, _>>()?;
        let plans = self.plan_hand_to_library(seat, references)?;
        self.commit_zone_plans(plans, false)?;
        Ok(())
    }

    fn plan_hand_to_library(
        &self,
        seat: SeatId,
        objects: impl IntoIterator<Item = ObjectRef>,
    ) -> Result<Vec<(ObjectRef, Option<ZoneArrival>)>, StateError> {
        self.player(seat)?;
        objects
            .into_iter()
            .map(|reference| {
                let card = self.object(reference)?;
                if card.owner != seat || card.zone != Zone::Hand {
                    return Err(StateError::InvalidMutation(
                        "a hand return requires cards in the acting hand",
                    ));
                }
                let plan = self.plan_zone_move(
                    reference,
                    Zone::Library,
                    None,
                    false,
                    ZoneMoveAuthority::Ordinary,
                    LibraryPosition::Top,
                )?;
                Ok((reference, plan))
            })
            .collect()
    }

    pub(crate) fn validate(&self, catalog: &Catalog) -> Result<(), StateError> {
        match (self.rules_profile().edition(), &self.stock_import_origin) {
            (super::RulesEdition::VerifiedStockV3, Some(origin))
                if self.isolated_import_aliases && self.revision >= origin.origin_revision =>
            {
                origin.validate()?;
            }
            (super::RulesEdition::VerifiedStockV3, _) | (_, Some(_)) => {
                return Err(StateError::InvalidSnapshot(
                    "historical rules and stored stock origin differ",
                ));
            }
            (_, None) => {}
        }
        self.validate_library_knowledge()?;
        self.validate_library_top_disclosures()?;
        self.validate_play_permissions()?;
        crate::game::actions::validate_hand_special_exiles(self, catalog)?;
        self.validate_exile_links(catalog)?;
        self.validate_player_counters()?;
        self.validate_emblems()?;
        self.validate_dungeon_state()?;
        crate::game::events::initiative::validate_history(self, catalog)
            .map_err(|_| StateError::InvalidSnapshot("initiative history or trigger changed"))?;
        crate::game::effects::dungeon::rooms::validate_history(catalog, self)
            .map_err(|_| StateError::InvalidSnapshot("dungeon history or command source changed"))?;
        match (self.rules_profile().edition(), self.spell_name_ledger()) {
            (super::RulesEdition::Established | super::RulesEdition::VerifiedStockV3, None) => {}
            (super::RulesEdition::StateAuthority, Some(ledger)) if ledger.has_cast_history() => {
                ledger
                    .validate(self, catalog)
                    .map_err(|_| StateError::InvalidSnapshot("invalid spell name history"))?;
            }
            _ => {
                return Err(StateError::InvalidSnapshot(
                    "spell name history differs from the active rules profile",
                ));
            }
        }
        if self.last_land_play_grant.is_some_and(|id| {
            catalog.schema_version() < 6
                || !matches!(
                    crate::game::events::event_at(self, id).map(|event| &event.kind),
                    Some(crate::game::events::EventKind::AdditionalLandPlayGranted {seat, turn})
                        if *turn > 0 && *turn <= self.turn_sequence() && self.player(*seat).is_ok()
                )
        }) {
            return Err(StateError::InvalidSnapshot(
                "land play allowance has no actual grant receipt",
            ));
        }
        self.validate_stack_play_permissions(catalog)?;
        self.validate_upkeep_boundaries()?;
        self.config.check()?;
        catalog
            .require_profile(self.config.review_profile)
            .map_err(|error| {
                StateError::Deck(super::super::wire::Error::new(
                    super::super::wire::ErrorCode::InvalidArtifact,
                    error.to_string(),
                ))
            })?;
        let profile = self.config.review_profile;
        use super::super::artifacts::CapabilityProfile;
        if profile != self.config.format.capability_profile()
            && !(self.config.format == super::GameFormat::Commander
                && profile == CapabilityProfile::CommanderDuel
                && self.players.len() == 2)
        {
            return Err(StateError::Unsupported(
                "review profile does not apply to this format and roster",
            ));
        }
        self.validate_registration(catalog)?;
        self.validate_mana_lots(catalog)?;
        self.rng.validate()?;
        self.validate_token_tombstones(catalog)?;
        if self.game_id.trim().is_empty()
            || !(2..=6).contains(&self.players.len())
            || self.players.len() > self.config.max_players
        {
            return Err(StateError::InvalidSnapshot("invalid game id or seat count"));
        }
        self.player(self.first_player)?;
        self.events
            .validate()
            .and_then(|()| self.events.validate_catalog(catalog))
            .and_then(|()| self.events.validate_timing(self.turn_sequence()))
            .and_then(|()| crate::game::events::validate_turn_occurrences(self))
            .and_then(|()| crate::game::events::validate_regeneration_targets(self))
            .and_then(|()| crate::game::events::validate_event_time(self, catalog))
            .and_then(|()| crate::game::effects::day_night::validate_journal(self, catalog))
            .and_then(|()| crate::game::effects::spell_grants::validate_journal(self, catalog))
            .and_then(|()| crate::game::events::chosen_type::validate_journal(self, catalog))
            .and_then(|()| crate::game::effects::static_payment::validate_history(self, catalog))
            .and_then(|()| crate::game::actions::colored_life::validate_history(self, catalog))
            .and_then(|()| crate::game::actions::printed_symbol::validate_history(self, catalog))
            .and_then(|()| crate::game::effects::validate_optional_hand_redraw_history(self, catalog))
            .map_err(|_| StateError::InvalidSnapshot("invalid event state"))?;
        super::super::layers::validate_journal(self, catalog)
            .map_err(|_| StateError::InvalidSnapshot("invalid continuous journal"))?;
        super::super::effects::validate_control_journal(self, catalog, &self.control_effects)
            .map_err(|_| StateError::InvalidSnapshot("invalid control journal"))?;
        self.validate_manifest_turns(catalog)?;
        crate::game::actions::disguise::validate_reveals(self, catalog)?;
        self.validate_retained_soulbond(catalog)?;
        let mut labels = BTreeSet::new();
        let mut indexed = BTreeSet::new();
        for (index, player) in self.players.iter().enumerate() {
            if usize::from(player.id.0) != index
                || player.label.trim().is_empty()
                || !labels.insert(&player.label)
            {
                return Err(StateError::InvalidSnapshot("invalid player order or label"));
            }
            if player.imported_deck_name.is_some()
                && (!self.isolated_import_aliases || self.registration_id(player.id).is_some())
            {
                return Err(StateError::InvalidSnapshot(
                    "invalid legacy deck name provenance",
                ));
            }
            if player.attack_truces.iter().any(|&seat| {
                !player.in_game || seat == player.id || !self.player(seat).is_ok_and(|source| source.in_game)
            }) {
                return Err(StateError::InvalidSnapshot("invalid attack truce participants"));
            }
            if player.last_turn_started_at > self.timestamp
                || (player.last_turn_started_at != 0 && player.turns_begun == 0)
                || (player.last_turn_started_at == 0
                    && player.turns_begun > 0
                    && !self.isolated_import_aliases)
            {
                return Err(StateError::InvalidSnapshot(
                    "invalid player turn-start clock",
                ));
            }
            for (zone, members) in &player.zones {
                if !zone.is_indexed() {
                    return Err(StateError::InvalidSnapshot("invalid indexed zone"));
                }
                for id in members {
                    let card = self.card(*id).ok_or(StateError::UnknownObject(*id))?;
                    if !indexed.insert(*id) || card.zone != *zone || card.index_seat() != player.id
                    {
                        return Err(StateError::InvalidSnapshot("inconsistent zone membership"));
                    }
                }
            }
            for reference in &player.attachments {
                if self.object(*reference)?.attached_to != Some(AttachmentTarget::Player(player.id))
                {
                    return Err(StateError::InvalidSnapshot(
                        "inconsistent player attachment",
                    ));
                }
            }
        }
        let mut stack_cards = BTreeSet::new();
        for entry in super::super::scheduler::stack(self) {
            if entry.object.kind != super::super::scheduler::StackKind::Spell {
                continue;
            }
            let source = entry.object.source.ok_or(StateError::InvalidSnapshot(
                "stack spell has no card incarnation",
            ))?;
            let card = self.object(source)?;
            if card.zone != Zone::Stack || !stack_cards.insert(card.id) {
                return Err(StateError::InvalidSnapshot(
                    "invalid or repeated stack-card membership",
                ));
            }
        }
        let mut physicals = BTreeSet::new();
        let mut aliases = BTreeSet::new();
        let mut designations = BTreeSet::new();
        let mut designated_owners: BTreeMap<SeatId, Vec<&CardDefinition>> = BTreeMap::new();
        for (id, card) in self.cards.iter() {
            self.player(card.owner)?;
            self.player(card.controller)?;
            let definition = catalog
                .card(&card.definition)
                .ok_or_else(|| StateError::UnknownCard(card.definition.clone()))?;
            self.validate_entry_designation(card, definition)?;
            if let Some(death) = card.enchantment_return {
                use crate::game::events::{self, EventKind};
                let valid = card.zone == Zone::Battlefield && card.physical.is_some()
                    && events::journal(self).iter().rev().any(|row| matches!(row.kind,
                        EventKind::ZoneChanged { from: Some(graveyard), to: Some(entered),
                            origin: Zone::Graveyard, destination: Zone::Battlefield, .. }
                        if entered == card.reference()
                            && events::enchantment_return_authorized(self, catalog, row.cause, death, graveyard)));
                if !valid {
                    return Err(StateError::InvalidSnapshot("enchantment return lacks its authorized entry"));
                }
            }
            let valid_kind = match card.kind {
                ObjectKind::Card => {
                    !definition.token
                        && card.copied_token_form.is_none()
                        && card.synthetic_token_form.is_none()
                }
                ObjectKind::Token => match &card.synthetic_token_form {
                    Some(syn) => {
                        card.copied_token_form.is_none()
                            && self.valid_synthetic_token_form(catalog, &card.definition, syn)
                            && syn.source().id != card.id
                    }
                    None => {
                        self.valid_synthetic_form(
                            catalog,
                            &card.definition,
                            card.copied_token_form.as_ref(),
                        ) && card
                            .copied_token_form
                            .as_ref()
                            .is_none_or(|form| form.source.id != card.id)
                    }
                },
                ObjectKind::Copy => {
                    !definition.token
                        && card.commander.is_none()
                        && card.physical.is_none()
                        && card.synthetic_token_form.is_none()
                        && card.copied_token_form.as_ref().is_none_or(|form| {
                            catalog.schema_version() >= 6
                                && form.definition == card.definition
                                && form.source.id != card.id
                                && form.exception.is_none()
                                && self.recognized_incarnation(form.source)
                                && matches!(
                                    form.additional_type,
                                    None | Some(super::CardType::Artifact)
                                )
                        })
                }
            };
            if !valid_kind {
                return Err(StateError::InvalidSnapshot(
                    "token definition and object kind disagree",
                ));
            }
            if (card.zone == Zone::Stack) != stack_cards.contains(id)
                || *id != card.id
                || id.0 == 0
                || id.0 > self.next_object
                || card.zone.is_indexed() != indexed.contains(id)
            {
                return Err(StateError::InvalidSnapshot(
                    "invalid object identity or membership",
                ));
            }
            let legacy_anchor = card
                .legacy_identity
                .as_ref()
                .filter(|identity| identity.incarnation() == card.incarnation);
            let alias = if legacy_anchor.is_some() && self.isolated_import_aliases {
                self.rng.imported_reference_alias(&self.game_id, card.id)
            } else {
                let alias_clock = legacy_anchor.map_or(card.timestamp, |_| card.id.0);
                self.rng.reference_alias(&self.game_id, alias_clock)
            };
            if (legacy_anchor.is_none() && card.timestamp == 0)
                || card.timestamp > self.timestamp
                || !aliases.insert(&card.public_ref)
                || alias != card.public_ref
            {
                return Err(StateError::InvalidSnapshot(
                    "invalid object timestamp or reference alias",
                ));
            }
            match (card.kind, card.physical) {
                (ObjectKind::Card, Some(id))
                    if id.0 > 0 && id.0 <= self.next_physical && physicals.insert(id) => {}
                (ObjectKind::Token | ObjectKind::Copy, None) => {}
                _ => {
                    return Err(StateError::InvalidSnapshot(
                        "invalid physical card identity",
                    ));
                }
            }
            if let Some(commander) = card.commander {
                if card.physical != Some(commander.0)
                    || !definition.legendary
                    || !definition.source.commander_legal
                    || !designations.insert(commander)
                {
                    return Err(StateError::InvalidSnapshot(
                        "invalid physical commander designation",
                    ));
                }
                designated_owners
                    .entry(card.owner)
                    .or_default()
                    .push(definition);
            }
            if card.commander_zone_pending
                && (card.commander.is_none() || !matches!(card.zone, Zone::Graveyard | Zone::Exile))
            {
                return Err(StateError::InvalidSnapshot(
                    "invalid command-zone decision scope",
                ));
            }
            if !matches!(card.zone, Zone::Battlefield | Zone::Stack)
                && card.controller != card.owner
            {
                return Err(StateError::InvalidSnapshot(
                    "invalid private zone controller",
                ));
            }
            self.validate_phasing_and_continuity(card)?;
            self.validate_goad_designations(card)?;
            self.validate_permanent_status_state(card)?;
            if card.permanent_statuses().case_solved && !crate::game::effects::cases::is_printed_case(definition) {
                return Err(StateError::InvalidSnapshot("solved designation has no registered Case"));
            }
            self.validate_prepared_state(catalog, card)?;
            if card.battle_protector.is_some_and(|seat| {
                catalog.schema_version() < 6
                    || card.zone != Zone::Battlefield
                    || card.face_down
                    || card.face_state != super::FaceState::Front
                    || !definition.has_type(super::CardType::Battle)
                    || seat == card.controller
                    || !self.player(seat).is_ok_and(|player| player.in_game)
            }) {
                return Err(StateError::InvalidSnapshot(
                    "Battle protector is not an exact eligible live opponent",
                ));
            }
            self.validate_face_down_form(catalog, card)?;
            self.validate_face_state(catalog, card)?;
            let room_faces = (card.zone == Zone::Battlefield && !card.face_down)
                .then(|| definition.printed_room_faces()).flatten();
            match (&card.unlocked_doors, room_faces) {
                (Some(doors), Some(faces)) if doors.printed
                    && doors.faces.iter().map(String::as_str).eq(faces) => doors.validate()?,
                (None, None) => {}
                _ => return Err(StateError::InvalidSnapshot(
                    "Room door state differs from the live registered faces",
                )),
            }
            self.validate_saga_state(catalog, card, definition)?;
            let enchant = definition.aura_enchant.as_ref();
            if card.bestow_form.is_some() && (catalog.schema_version() < 6
                || super::super::artifacts::attachment::bestow_enchant(definition).is_none()
                || card.face_down
                || match card.zone {
                    Zone::Stack => card.attached_to.is_some(),
                    Zone::Battlefield => !card.is_bestowed()
                        || !matches!(card.attached_to, Some(super::AttachmentTarget::Object(_))),
                    _ => true,
                })
            {
                return Err(StateError::InvalidSnapshot("bestowed form has no exact source or attachment"));
            }
            let manifested_aura = !card.face_down
                && card.attachment_timestamp.is_some()
                && definition.has_manifest_aura_entry(catalog.schema_version())
                && crate::game::layers::has_granted_enchant_creature(self, card.reference());
            self.validate_object_links(
                card,
                card.is_bestowed()
                    || manifested_aura
                    || enchant.is_some_and(|enchant| enchant.predicate.is_some())
                    || definition
                        .subtypes
                        .iter()
                        .any(|kind| kind.eq_ignore_ascii_case("equipment")),
                self.rules_profile().edition() == super::RulesEdition::StateAuthority
                    && enchant.is_some_and(|enchant| enchant.player.is_some()),
            )?;
            if card.counters.iter().any(|(name, value)| {
                *value == 0
                    || !crate::game::artifacts::CounterKind::for_name(name).is_some_and(|kind| {
                        self.supports_counter_kind(kind)
                            && (kind != crate::game::artifacts::CounterKind::Page
                                || catalog.schema_version() >= 5)
                    })
            }) {
                return Err(StateError::Unsupported(
                    "this counter has no native state owner",
                ));
            }
            for (index, lock) in card.untap_locks_while_source_tapped.iter().enumerate() {
                let Some(controller) = lock.controller else { continue };
                self.player(controller)?;
                if catalog.schema_version() < 6 || !self.recognized_incarnation(lock.source)
                    || card.untap_locks_while_source_tapped[..index].iter()
                        .any(|prior| prior.controller.is_some() && prior.source == lock.source)
                    || self.object(lock.source).is_ok_and(|source| {
                        source.source_continuity.is_none_or(|history|
                            lock.snapshot.control_epoch > history.control_epoch
                            || lock.snapshot.phase_epoch > history.phase_epoch
                            || lock.snapshot.untap_epoch > history.untap_epoch
                            || (history.control_continues(lock.snapshot)
                                && source.controller != controller))
                    })
                {
                    return Err(StateError::InvalidSnapshot("invalid control-bound untap restraint"));
                }
            }
            self.validate_permanent_counter_timestamps(card)?;
            if let Some(acquired) = card.acquired_control_turn_count {
                let controller_turns = self.player(card.controller)?.turns_begun;
                let valid = card.zone == Zone::Battlefield
                    && match acquired {
                        super::AcquiredControlTurnCount::Count(turns) => turns <= controller_turns,
                        super::AcquiredControlTurnCount::BeforeFirstRepresentedTurn(value) => {
                            value < 0
                                && card.legacy_identity.as_ref().is_some_and(|identity| {
                                    identity.incarnation() == card.incarnation
                                })
                        }
                    };
                if !valid {
                    return Err(StateError::InvalidSnapshot(
                        "invalid controller own-turn acquisition",
                    ));
                }
            }
            if card
                .last_activation_turn
                .is_some_and(|turn| card.zone != Zone::Battlefield || turn > self.turn_sequence())
                || card.control_timestamp > self.timestamp
                || (card.control_timestamp != 0 && !self.records_acquisition_timestamps())
                || card.control_since > self.turn_sequence()
                || card.entered_on > self.turn_sequence()
            {
                return Err(StateError::InvalidSnapshot(
                    "invalid control or battlefield arrival clock",
                ));
            }
            if !card.activation_uses.is_empty()
                && (catalog.schema_version() < 6
                    || card.zone != Zone::Battlefield
                    || card.activation_uses.iter().any(|(ability, &encoded)| {
                        catalog.ability(ability).is_none()
                            || (encoded != Card::PACKED_EXHAUST_USED
                                && decode_activation_use(encoded).is_none_or(|(turn, count)| {
                                    turn == 0 || turn > self.turn_sequence() || count == 0
                                }))
                    }))
            {
                return Err(StateError::InvalidSnapshot(
                    "invalid recorded activation use",
                ));
            }
            if card.skip_untap_for.iter().any(|&seat| self.player(seat).is_err()) {
                return Err(StateError::InvalidSnapshot("untap prohibition references unknown seat"));
            }
            if card
                .last_exerted_turn
                .is_some_and(|turn| turn > self.turn_sequence())
            {
                return Err(StateError::InvalidSnapshot("invalid recorded exert turn"));
            }
            if card.zone != Zone::Battlefield
                && (card.tapped
                    || card.next_untap_skip_steps != 0
                    || !card.skip_untap_for.is_empty()
                    || card.last_exerted_turn.is_some()
                    || !card.untap_locks_while_source_tapped.is_empty()
                    || card.marked_damage != 0
                    || card.deathtouch_damage
                    || card.counters.keys().any(|name| {
                        crate::game::artifacts::CounterKind::for_name(name)
                            .is_none_or(|counter| !self.counter_subject_is_live(card, counter))
                    }))
            {
                return Err(StateError::InvalidSnapshot(
                    "permanent state outside battlefield",
                ));
            }
            let owner_memory = card.legacy_identity.is_some()
                && card.zone == Zone::Library
                && card.known_to.iter().copied().eq([card.owner])
                && card.revealed_to.is_empty();
            if !owner_memory
                && !card.face_down
                && self.visibility(card.zone, card.owner)
                    != (card.known_to.clone(), card.revealed_to.clone())
            {
                return Err(StateError::Unsupported(
                    "explicit hidden-information grants require a native rules owner",
                ));
            }
        }
        for (owner, defs) in designated_owners {
            let pairing = self.commander_pairing(catalog, owner);
            let valid_owner_commanders = match defs.as_slice() {
                [only] => {
                    pairing.is_none()
                        && (only.has_type(super::CardType::Creature)
                            || (catalog.schema_version() >= 6 && has_may_be_commander(only)))
                }
                [first, second] if catalog.schema_version() >= 6 => {
                    (self.registration.is_none()
                        || self.is_registered_commander_pair(catalog, owner))
                        && commander_pair_valid(first, second, pairing)
                }
                _ => false,
            };
            if !valid_owner_commanders {
                return Err(StateError::InvalidSnapshot(
                    "invalid physical commander designation",
                ));
            }
        }
        for player in &self.players {
            if player
                .commander_damage
                .keys()
                .any(|designation| !designations.contains(designation))
                || player
                    .commander_casts
                    .keys()
                    .any(|designation| !designations.contains(designation))
            {
                return Err(StateError::InvalidSnapshot(
                    "unknown commander designation in player history",
                ));
            }
        }
        if let Some(GameResult::Winner(seat)) = self.result {
            if !self.player(seat)?.in_game {
                return Err(StateError::InvalidSnapshot(
                    "the winner is no longer in the game",
                ));
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn library_position_insertion_index_and_validation() {
        assert_eq!(LibraryPosition::Top.validate(), Ok(()));
        assert_eq!(LibraryPosition::Bottom.validate(), Ok(()));
        assert_eq!(LibraryPosition::Shuffle.validate(), Ok(()));
        assert_eq!(LibraryPosition::FromTop(2).validate(), Ok(()));
        assert_eq!(LibraryPosition::FromTop(4).validate(), Ok(()));
        assert!(LibraryPosition::FromTop(0).validate().is_err());
        assert!(LibraryPosition::FromTop(1).validate().is_err());

        // Matches Python ZoneTransitionModel.library_index (bottom=0, top=len).
        assert_eq!(LibraryPosition::Top.insertion_index(3), 3);
        assert_eq!(LibraryPosition::Shuffle.insertion_index(3), 3);
        assert_eq!(LibraryPosition::FromTop(2).insertion_index(3), 2);
        assert_eq!(LibraryPosition::FromTop(3).insertion_index(3), 1);
        assert_eq!(LibraryPosition::FromTop(4).insertion_index(3), 0);
        assert_eq!(LibraryPosition::Bottom.insertion_index(3), 0);

        assert_eq!(LibraryPosition::FromTop(2).insertion_index(1), 0);
        assert_eq!(LibraryPosition::FromTop(4).insertion_index(1), 0);

        assert_eq!(LibraryPosition::Top.insertion_index(0), 0);
        assert_eq!(LibraryPosition::Shuffle.insertion_index(0), 0);
        assert_eq!(LibraryPosition::Bottom.insertion_index(0), 0);
        assert_eq!(LibraryPosition::FromTop(2).insertion_index(0), 0);
    }

    #[test]
    fn packed_exhaust_used_is_distinct_from_turn_uses() {
        assert_eq!(Card::PACKED_EXHAUST_USED, u64::MAX);
        assert_ne!(Card::PACKED_EXHAUST_USED, PACKED_ACTIVATION_USE_TAG);
        assert_eq!(decode_activation_use(Card::PACKED_EXHAUST_USED), None);
        assert!(encode_activation_use(
            PACKED_ACTIVATION_TURN_MASK,
            PACKED_ACTIVATION_COUNT_MASK as u32,
        )
        .is_err());

        let single = encode_activation_use(5, 1).expect("single use");
        let multi = encode_activation_use(5, 2).expect("multi use");
        assert_ne!(single, Card::PACKED_EXHAUST_USED);
        assert_ne!(multi, Card::PACKED_EXHAUST_USED);
        assert_eq!(decode_activation_use(single), Some((5, 1)));
        assert_eq!(decode_activation_use(multi), Some((5, 2)));
    }

    #[test]
    fn citys_blessing_and_suspected_default_skip_serialization_and_roundtrip() {
        let mut state = State::empty(
            "designation-flags-test".into(),
            1,
            SeatId(0),
            super::super::GameConfig::default(),
            [("p0".into(), 40), ("p1".into(), 40)],
        )
        .expect("empty state");
        let permanent = state
            .insert_card(
                FixtureCard {
                    definition: "fixture-definition".into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .expect("insert card");

        assert!(!state.has_citys_blessing(SeatId(0)));
        assert!(!state.object(permanent).expect("card").is_suspected());
        assert!(state.detain_designations().is_empty());

        let default_json = serde_json::to_string(&state).expect("serialize default");
        assert!(!default_json.contains("\"citys_blessing\""));
        assert!(!default_json.contains("\"suspected\""));
        assert!(!default_json.contains("\"detain_designations\""));

        assert_eq!(state.grant_citys_blessing(SeatId(0)).expect("grant"), true);
        assert_eq!(state.grant_citys_blessing(SeatId(0)).expect("idempotent"), false);
        assert!(state.has_citys_blessing(SeatId(0)));
        assert!(!state.has_citys_blessing(SeatId(1)));

        state.object_mut(permanent).expect("card mut").set_suspected(true);
        assert!(state.object(permanent).expect("card").is_suspected());

        let active_json = serde_json::to_string(&state).expect("serialize active");
        assert!(active_json.contains("\"citys_blessing\":true"));
        assert!(active_json.contains("\"suspected\":true"));
        let decoded: State = serde_json::from_str(&active_json).expect("deserialize");
        assert!(decoded.has_citys_blessing(SeatId(0)));
        assert!(!decoded.has_citys_blessing(SeatId(1)));
        assert!(decoded.object(permanent).expect("decoded card").is_suspected());

        let player = state.player_mut(SeatId(1)).expect("player 1");
        player.set_citys_blessing(true);
        assert!(player.has_citys_blessing());
    }
}
