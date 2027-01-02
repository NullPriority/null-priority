//! Minimal pure extension traits over `np-rules-state-data` types used by
//! `np-rules-events-occurrences`.

use np_card_program::artifacts::continuous::GrantedAbility;
use np_card_program::artifacts::{AbilityDefinition, CardDefinition, CardType, Keyword, ManaColor};
use np_game_catalog::artifacts::Catalog;
use np_card_program::event_spec::subscriptions::{LibraryTiming, UsageLimit};
use np_rules_state_data::actions::rules::{ActionRuleModes, AnnouncementTiming};
use np_rules_state_data::combat::{AttackAssignment, AttackedObject, AttackRecipient, CombatState};
use np_rules_state_data::events::damage::{DamageKeywords, DamageSource, SourceColors};
use np_rules_state_data::events::departures::{AttackFacts, DepartureHistory, DepartureReceipt, DepartureRow};
use np_rules_state_data::events::event_time_index::{EventTimeIndex, EventTimePhase, TimeSegment};
use crate::events::EventTimeStamp;
use np_rules_state_data::events::library_results::LibraryActionKind;
use np_rules_state_data::events::occurrences::TriggerContext;
use np_rules_state_data::events::subscriptions::{DrawCounts, DrawFacts, DrawHistory, TriggerUsage, UsageKey};
use np_rules_state_data::events::triggers::{Trigger, TriggerBatch, TriggerId, TriggerSpec, TriggerState};
use np_rules_state_data::events::{EventError, EventId};
use np_rules_state_data::layers::{CharacteristicFacts, TimedModifier};
use np_rules_state_data::state::{
    AttachmentTarget, Card, CommanderDesignationId, FaceState, ObjectId, ObjectRef,
    PlayerCounterName, SeatId, State, StateError, SyntheticTokenForm, UpkeepBoundary,
};

pub trait CharacteristicFactsExt {
    fn has_type(&self, card_type: CardType) -> bool;
    fn has_keyword(&self, keyword: Keyword) -> bool;
}
impl CharacteristicFactsExt for CharacteristicFacts {
    #[inline] fn has_type(&self, card_type: CardType) -> bool { self.types.contains(&card_type) }
    #[inline] fn has_keyword(&self, keyword: Keyword) -> bool { self.keywords.contains(&keyword) }
}

pub trait SourceColorsExt: Sized {
    fn from_colors(colors: &[ManaColor]) -> Self;
}
impl SourceColorsExt for SourceColors {
    fn from_colors(colors: &[ManaColor]) -> Self {
        let mut bits = 0;
        for color in colors.iter().filter(|&&c| c != ManaColor::Colorless) {
            bits |= 1 << color.index();
        }
        Self(bits)
    }
}

pub trait DamageSourceExt: Sized {
    fn from_facts(facts: &CharacteristicFacts, commander: Option<CommanderDesignationId>) -> Self;
    fn from_facts_for_catalog(facts: &CharacteristicFacts, commander: Option<CommanderDesignationId>, catalog: &Catalog) -> Self;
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
    fn from_facts_for_catalog(facts: &CharacteristicFacts, commander: Option<CommanderDesignationId>, catalog: &Catalog) -> Self {
        let mut source = Self::from_facts(facts, commander);
        if catalog.schema_version() >= 4 {
            source.protection_creature = Some(facts.has_type(CardType::Creature));
        }
        source
    }
}

pub trait AttackRecipientExt: Sized {
    fn defending_player(self) -> SeatId;
}
impl AttackRecipientExt for AttackRecipient {
    #[inline]
    fn defending_player(self) -> SeatId {
        match self { Self::Player(seat) => seat, Self::Object(obj) => obj.defending_player }
    }
}

pub trait AttackAssignmentExt: Sized {
    fn recipient(self) -> AttackRecipient;
}
impl AttackAssignmentExt for AttackAssignment {
    fn recipient(self) -> AttackRecipient {
        self.permanent.map_or(AttackRecipient::Player(self.defender), |permanent| {
            AttackRecipient::Object(AttackedObject { permanent, defending_player: self.defender })
        })
    }
}

pub trait CombatStateExt {
    fn is_attacking(&self, object: ObjectRef) -> bool;
}
impl CombatStateExt for CombatState {
    #[inline]
    fn is_attacking(&self, object: ObjectRef) -> bool {
        self.attacks.iter().any(|a| a.assignment.attacker == object)
    }
}

pub trait ActionRuleModesExt {
    fn announces_targets_before_payment(&self) -> bool;
    fn target_announcements(&self) -> AnnouncementTiming;
}
impl ActionRuleModesExt for ActionRuleModes {
    #[inline]
    fn announces_targets_before_payment(&self) -> bool {
        matches!(self.target_announcements, AnnouncementTiming::BeforePayment)
    }
    #[inline]
    fn target_announcements(&self) -> AnnouncementTiming { self.target_announcements }
}

pub trait TimedModifierExt {
    fn grants_trigger_body_to(&self, target: ObjectRef) -> bool;
}
impl TimedModifierExt for TimedModifier {
    fn grants_trigger_body_to(&self, target: ObjectRef) -> bool {
        self.target == target && self.modifier.granted_abilities.iter().any(|a| {
            matches!(a, GrantedAbility::Triggered { body: Some(_), .. })
        })
    }
}

pub trait CardOccExt {
    fn face_state(&self) -> FaceState;
    fn permanent_statuses(&self) -> np_rules_state_data::layers::PermanentStatuses;
}
impl CardOccExt for Card {
    #[inline] fn face_state(&self) -> FaceState { if self.flipped { FaceState::Back } else { self.face_state } }
    #[inline] fn permanent_statuses(&self) -> np_rules_state_data::layers::PermanentStatuses { self.permanent_statuses }
}

pub trait StateOccExt {
    fn players(&self) -> &[np_rules_state_data::state::Player];
    fn soulbond_pairs(&self) -> &[np_rules_state_data::layers::SoulbondPair];
    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_;
    fn retained_object_owner(&self, object: ObjectId) -> Option<SeatId>;
    fn retained_object_definition(&self, object: ObjectId) -> Option<&str>;
    fn recognized_incarnation(&self, reference: ObjectRef) -> bool;
    fn player_experience(&self, seat: SeatId) -> Result<u32, StateError>;
    fn face_state(&self, object: ObjectRef) -> Option<FaceState>;
    fn player_upkeep_boundary(&self, seat: SeatId) -> Option<UpkeepBoundary>;
    fn synthetic_token_form(&self, occurrence: ObjectRef) -> Option<&SyntheticTokenForm>;
    fn is_monstrous(&self, object: ObjectRef) -> bool;
    fn is_saddled(&self, object: ObjectRef) -> bool;
}
impl StateOccExt for State {
    #[inline] fn players(&self) -> &[np_rules_state_data::state::Player] { &self.players }
    #[inline] fn soulbond_pairs(&self) -> &[np_rules_state_data::layers::SoulbondPair] { self.soulbond_pairs.as_deref().unwrap_or_default() }
    #[inline]
    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_ {
        self.players.iter().filter(|p| p.in_game).map(|p| p.id)
    }
    fn retained_object_owner(&self, object: ObjectId) -> Option<SeatId> {
        self.card(object).map(|c| c.owner).or_else(|| self.tombstones.get(&object).map(|l| l.owner))
    }
    fn retained_object_definition(&self, object: ObjectId) -> Option<&str> {
        self.card(object).map(|c| c.definition.as_str()).or_else(|| self.tombstones.get(&object).map(|l| l.definition.as_str()))
    }
    fn recognized_incarnation(&self, reference: ObjectRef) -> bool {
        self.card(reference.id).is_some_and(|c| c.incarnation >= reference.incarnation)
            || self.tombstones.get(&reference.id).is_some_and(|l| l.reference.incarnation >= reference.incarnation)
    }
    fn player_experience(&self, seat: SeatId) -> Result<u32, StateError> {
        Ok(self.player(seat)?.player_counters.get(&PlayerCounterName::experience()).copied().unwrap_or(0))
    }
    #[inline]
    fn face_state(&self, object: ObjectRef) -> Option<FaceState> {
        self.object(object).ok().map(CardOccExt::face_state)
    }
    fn player_upkeep_boundary(&self, seat: SeatId) -> Option<UpkeepBoundary> {
        self.player(seat).ok()?.upkeep_boundary
    }
    fn synthetic_token_form(&self, occurrence: ObjectRef) -> Option<&SyntheticTokenForm> {
        self.object(occurrence).ok()?.synthetic_token_form.as_ref()
    }
    fn is_monstrous(&self, object: ObjectRef) -> bool {
        self.object(object).is_ok_and(|c| c.permanent_statuses.monstrous_value.is_some())
    }
    fn is_saddled(&self, object: ObjectRef) -> bool {
        self.object(object).is_ok_and(|c| c.permanent_statuses.saddled)
    }
}

pub trait DepartureReceiptExt {
    fn damage_source(&self) -> Option<DamageSource>;
    fn attack(&self, declaration: EventId) -> Option<AttackFacts>;
    fn effective(&self) -> Option<&CharacteristicFacts>;
    fn counters_before(&self) -> Option<&std::collections::BTreeMap<String, u32>>;
    fn was_attached_to(&self, target: AttachmentTarget) -> bool;
    fn had_attachment(&self, attachment: ObjectRef) -> bool;
    fn attacking_before(&self) -> Option<bool>;
    fn left_battlefield_to_graveyard(&self) -> bool;
}
impl DepartureReceiptExt for DepartureReceipt {
    fn damage_source(&self) -> Option<DamageSource> {
        self.facts.damage.or_else(|| self.facts.effective.as_ref().map(|f| DamageSource::from_facts(f, self.before.commander)))
    }
    fn attack(&self, declaration: EventId) -> Option<AttackFacts> {
        self.facts.attack.filter(|a| a.declaration == declaration)
    }
    #[inline] fn effective(&self) -> Option<&CharacteristicFacts> { self.facts.effective.as_ref() }
    #[inline] fn counters_before(&self) -> Option<&std::collections::BTreeMap<String, u32>> { self.facts.counters_before.as_ref() }
    fn was_attached_to(&self, target: AttachmentTarget) -> bool {
        self.facts.attachments.as_ref().is_some_and(|f| f.attached_to == Some(target))
    }
    fn had_attachment(&self, attachment: ObjectRef) -> bool {
        self.facts.attachments.as_ref().is_some_and(|f| f.attachments.contains(&attachment))
    }
    #[inline] fn attacking_before(&self) -> Option<bool> { self.facts.attacking_before }
    #[inline] fn left_battlefield_to_graveyard(&self) -> bool {
        self.before.origin == np_rules_state_data::state::Zone::Battlefield && self.destination == np_rules_state_data::state::Zone::Graveyard
    }
}

pub trait DepartureRowExt { fn subject(&self) -> ObjectRef; }
impl DepartureRowExt for DepartureRow {
    fn subject(&self) -> ObjectRef {
        match self { Self::Committed(r) => r.before.object, Self::Legacy(r) => r.subject }
    }
}

pub trait DepartureHistoryExt {
    fn index(&self, reference: ObjectRef) -> Result<usize, usize>;
    fn get(&self, reference: ObjectRef) -> Option<&DepartureReceipt>;
    fn damage_source(&self, reference: ObjectRef) -> Option<DamageSource>;
    fn attack(&self, reference: ObjectRef, declaration: EventId) -> Option<AttackFacts>;
}
impl DepartureHistoryExt for DepartureHistory {
    fn index(&self, reference: ObjectRef) -> Result<usize, usize> {
        self.0.binary_search_by_key(&reference, DepartureRow::subject)
    }
    fn get(&self, reference: ObjectRef) -> Option<&DepartureReceipt> {
        match self.0.get(self.index(reference).ok()?)? {
            DepartureRow::Committed(receipt) => Some(receipt),
            DepartureRow::Legacy(_) => None,
        }
    }
    fn damage_source(&self, reference: ObjectRef) -> Option<DamageSource> {
        match self.0.get(self.index(reference).ok()?)? {
            DepartureRow::Committed(receipt) => receipt.damage_source(),
            DepartureRow::Legacy(legacy) => legacy.damage.map(|r| r.source),
        }
    }
    fn attack(&self, reference: ObjectRef, declaration: EventId) -> Option<AttackFacts> {
        match self.0.get(self.index(reference).ok()?)? {
            DepartureRow::Committed(receipt) => receipt.attack(declaration),
            DepartureRow::Legacy(legacy) => legacy.attack.filter(|f| f.declaration == declaration),
        }
    }
}

pub trait TriggerStateExt {
    fn waiting(&self) -> impl Iterator<Item = &Trigger>;
    fn last_id(&self) -> u64;
    fn reserve_ids(&self, count: usize) -> Result<(), EventError>;
    fn enqueue_bound(&mut self, spec: TriggerSpec, cause: EventId, context: TriggerContext, source_damage: Option<DamageSource>, discovery: EventId) -> Result<Trigger, EventError>;
    fn enqueue_granted_bound(&mut self, spec: TriggerSpec, cause: EventId, context: TriggerContext, source_damage: Option<DamageSource>, discovery: EventId, reflexive_body: Vec<np_card_program::artifacts::Operation>) -> Result<Trigger, EventError>;
}
impl TriggerStateExt for TriggerState {
    fn waiting(&self) -> impl Iterator<Item = &Trigger> { self.pending.iter().flat_map(|b| b.triggers.iter()) }
    fn last_id(&self) -> u64 { self.last_trigger }
    fn reserve_ids(&self, count: usize) -> Result<(), EventError> {
        self.last_trigger.checked_add(u64::try_from(count).map_err(|_| EventError::Invalid("too many triggers"))?)
            .ok_or(EventError::Invalid("trigger ID exhausted"))?;
        Ok(())
    }
    fn enqueue_bound(&mut self, spec: TriggerSpec, cause: EventId, context: TriggerContext, source_damage: Option<DamageSource>, discovery: EventId) -> Result<Trigger, EventError> {
        self.reserve_ids(1)?;
        self.last_trigger += 1;
        let trigger = Trigger {
            id: TriggerId(self.last_trigger), source: spec.source, controller: spec.controller, card: spec.card,
            ability: spec.ability, cause, context, source_damage, discovery: Some(discovery),
            reflexive_body: Vec::new(), reflexive_paid_x: None, granted: false,
        };
        match self.pending.back_mut() {
            Some(batch) if !batch.started => batch.triggers.push(trigger.clone()),
            _ => self.pending.push_back(TriggerBatch { started: false, triggers: vec![trigger.clone()] }),
        }
        Ok(trigger)
    }
    fn enqueue_granted_bound(&mut self, spec: TriggerSpec, cause: EventId, context: TriggerContext, source_damage: Option<DamageSource>, discovery: EventId, reflexive_body: Vec<np_card_program::artifacts::Operation>) -> Result<Trigger, EventError> {
        self.reserve_ids(1)?;
        self.last_trigger += 1;
        let trigger = Trigger {
            id: TriggerId(self.last_trigger), source: spec.source, controller: spec.controller, card: spec.card,
            ability: spec.ability, cause, context, source_damage, discovery: Some(discovery),
            reflexive_body, reflexive_paid_x: None, granted: true,
        };
        match self.pending.back_mut() {
            Some(batch) if !batch.started => batch.triggers.push(trigger.clone()),
            _ => self.pending.push_back(TriggerBatch { started: false, triggers: vec![trigger.clone()] }),
        }
        Ok(trigger)
    }
}

pub trait TriggerUsageExt {
    fn was_used(&self, turn: u64, source: ObjectRef, ability: &str) -> bool;
    fn claim(&mut self, limit: UsageLimit, turn: u64, event_source: ObjectRef, live_source: Option<ObjectRef>, ability: &str) -> Result<bool, EventError>;
}
impl TriggerUsageExt for TriggerUsage {
    fn was_used(&self, turn: u64, source: ObjectRef, ability: &str) -> bool {
        self.turn == Some(turn) && self.used.binary_search_by(|k| k.source.cmp(&source).then_with(|| k.ability.as_str().cmp(ability))).is_ok()
    }
    fn claim(&mut self, limit: UsageLimit, turn: u64, event_source: ObjectRef, live_source: Option<ObjectRef>, ability: &str) -> Result<bool, EventError> {
        if self.turn.is_some_and(|r| r > turn) || ability.is_empty() {
            return Err(EventError::Invalid("trigger usage source or turn is invalid"));
        }
        if limit == UsageLimit::OncePerTurnLiveIncarnation && live_source != Some(event_source) { return Ok(false); }
        if self.turn != Some(turn) { self.used.clear(); self.turn = Some(turn); }
        let key = UsageKey { source: event_source, ability: ability.into() };
        match self.used.binary_search(&key) {
            Ok(_) => Ok(false),
            Err(i) => { self.used.insert(i, key); Ok(true) }
        }
    }
}

pub trait DrawHistoryExt {
    fn advance(&mut self, seat: SeatId, turn: u64, in_own_step: bool) -> Result<DrawFacts, EventError>;
}
impl DrawHistoryExt for DrawHistory {
    fn advance(&mut self, seat: SeatId, turn: u64, in_own_step: bool) -> Result<DrawFacts, EventError> {
        if self.turn.is_some_and(|p| p > turn) { return Err(EventError::Invalid("draw occurrence cannot rewind its turn")); }
        if self.turn != Some(turn) { self.turn = Some(turn); self.seats.clear(); }
        let counts = self.seats.entry(seat).or_default();
        let total = counts.total.checked_add(1).ok_or(EventError::Invalid("draw occurrence ordinal overflow"))?;
        let own_step = if in_own_step { counts.own_step.checked_add(1).ok_or(EventError::Invalid("own draw step ordinal overflow"))? } else { counts.own_step };
        *counts = DrawCounts { total, own_step };
        Ok(DrawFacts { turn, ordinal: total, own_step_ordinal: in_own_step.then_some(own_step) })
    }
}

pub trait EventTimeIndexExt {
    fn time(&self, event: EventId) -> Option<EventTimeStamp>;
    fn append(&mut self, event: EventId, time: EventTimeStamp) -> Result<(), EventError>;
}
impl EventTimeIndexExt for EventTimeIndex {
    fn time(&self, event: EventId) -> Option<EventTimeStamp> {
        let idx = self.segments.partition_point(|s| s.first <= event).checked_sub(1)?;
        let k = self.segments[idx].time;
        Some(EventTimeStamp { revision: k.revision, turn_sequence: k.turn_sequence, active_player: k.active_player, step: k.step, step_occurrence: k.step_occurrence, phase: EventTimePhase::for_step(k.step) })
    }
    fn append(&mut self, event: EventId, time: EventTimeStamp) -> Result<(), EventError> {
        let next = TimeSegment { first: event, time: np_rules_state_data::events::event_time_index::TimeKey { revision: time.revision, turn_sequence: time.turn_sequence, active_player: time.active_player, step: time.step, step_occurrence: time.step_occurrence } };
        if event.0 == 0 { return Err(EventError::Invalid("event time regressed before journal append")); }
        if self.segments.last().is_none_or(|p| p.time != next.time) { self.segments.push(next); }
        Ok(())
    }
}

pub trait CardDefinitionOccExt {
    fn live_face_abilities<'a>(&'a self, card: &Card) -> &'a [AbilityDefinition];
}
impl CardDefinitionOccExt for CardDefinition {
    #[inline]
    fn live_face_abilities<'a>(&'a self, card: &Card) -> &'a [AbilityDefinition] {
        match card.face_state() {
            FaceState::Back => self.secondary_face.as_ref().map(|f| f.abilities.as_slice()).unwrap_or(&self.abilities),
            _ => &self.abilities,
        }
    }
}

pub trait LibraryTimingExt {
    fn actor(self, actor: SeatId, owner: SeatId, action: LibraryActionKind) -> Option<SeatId>;
}
impl LibraryTimingExt for LibraryTiming {
    fn actor(self, actor: SeatId, owner: SeatId, action: LibraryActionKind) -> Option<SeatId> {
        match (self, action) {
            (Self::ScryPlayer | Self::ScryOrSurveilPlayer, LibraryActionKind::Scry { .. })
            | (Self::SurveilPlayer | Self::FirstSurveilPlayer | Self::ScryOrSurveilPlayer, LibraryActionKind::Surveil { .. }) => Some(owner),
            (Self::ExploringCreatureController, LibraryActionKind::Explore { creature: true, .. })
            | (Self::ExploringCreatureControllerLand, LibraryActionKind::Explore { creature: true, revealed_land: true, .. })
            | (Self::ExploringCreatureControllerNonland, LibraryActionKind::Explore { creature: true, revealed_nonland: true, .. })
            | (Self::ConnivingCreatureController, LibraryActionKind::Connive { creature: true, .. }) => Some(actor),
            (Self::Searcher, LibraryActionKind::Search { searched: true, .. }) => Some(actor),
            (Self::SearchedOwner, LibraryActionKind::Search { searched: true, .. }) => Some(owner),
            (Self::OwnLibrarySearcher, LibraryActionKind::Search { searched: true, .. })
                if actor == owner => Some(actor),
            _ => None,
        }
    }
}
