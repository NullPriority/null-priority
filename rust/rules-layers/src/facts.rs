#[allow(unused_imports)]
use crate::host::prelude::*;

pub use np_rules_state_data::layers::facts::{CharacteristicFacts};

use std::cell::{OnceCell, RefCell};
use std::collections::BTreeMap;
use std::sync::Arc;


use super::forms::{EarlyFacts, early_facts};
use super::modifiers;
use super::predicates::PredicateFacts;
use super::quantities::public_condition_holds;
use super::{EffectiveCreature, MatchContext, definition};
use np_rules_state_data::artifacts::protection::ProtectionQuality;
use np_rules_state_data::artifacts::{
    AbilityDefinition, AbilityKind, CardDefinition, CardLayout, CardType, Catalog, Keyword,
    ManaCost,
};
use np_rules_state_data::state::{Card, FaceState, ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::{Error, ErrorCode};



pub use np_rules_layers_queries::CharacteristicFactsExt;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CastingSubject {
    pub source: ObjectRef,
    pub actor: SeatId,
    pub origin: Zone,
}

pub(super) fn available_card<'s>(host: &dyn LayerHost, state: &'s State, reference: ObjectRef) -> Result<Option<&'s Card>, Error> {
    let card = state.card(reference.id).filter(|card| {
        card.reference() == reference && card.zone != Zone::Outside && !card.phased_out
    });
    if let Some(card) = card.filter(|card| card.face_down && state.face_down_form(reference).is_none())
    {
        // Public reads have no characteristics to return for a foretold card.
        // Its owner gets prospective spell facts only through the cast route.
        if card.zone == Zone::Exile
            && card.known_to.len() == 1
            && card.known_to.contains(&card.owner)
            && host.exile_designation(state, reference).is_some_and(|designation| {
                designation.kind == np_rules_state_data::state::ExileDesignationKind::Foretell
                    && designation.actor == card.owner
                    && designation.action_event.is_some()
            })
        {
            return Ok(None);
        }
        return Err(Error::new(ErrorCode::UnsupportedCapability, "face-down characteristics are outside the admitted layer model"));
    }
    Ok(card)
}

pub(super) fn battlefield_card<'s>(host: &dyn LayerHost, state: &'s State, reference: ObjectRef) -> Result<Option<&'s Card>, Error> {
    Ok(available_card(host, state, reference)?.filter(|card| card.zone == Zone::Battlefield))
}

fn assemble_characteristics(
    card: &Card,
    early: EarlyFacts<'_>,
    zone: Zone,
    controller: SeatId,
    values: modifiers::ResultValues,
) -> CharacteristicFacts {
    let mana_value = Some(early.mana_value());
    CharacteristicFacts {
        reference: card.reference(),
        zone,
        controller,
        name: early.name().to_owned(),
        legendary: early.legendary,
        basic: early.basic,
        snow: early.snow,
        world: early.world,
        types: early.types.into_owned(),
        subtypes: early.subtypes.into_owned(),
        all_creature_types: early.all_creature_types,
        colors: early.colors.into_owned(),
        mana_value,
        power: values.power,
        toughness: values.toughness,
        keywords: values.keywords,
        protection: values.protection,
        hexproof_from: values.hexproof_from,
        hexproof_from_qualities: values.hexproof_from_qualities,
        toxic_value: values.toxic_value,
        declaration_rules: values.declaration_rules,
        band_qualities: values.band_qualities,
    }
}

fn face_mana_value(cost: Option<ManaCost>, ordinary_spell: Option<&np_rules_state_data::artifacts::AbilityDefinition>) -> u32 {
    let Some(base) = cost else { return 0 };
    let extended = ordinary_spell.and_then(|ability| ability.costs.as_ref())
        .and_then(|cost| cost.extended_mana.as_ref());
    // Catalog validation checks this sum for the exact ordinary face price.
    np_rules_state_data::artifacts::cost::checked_mana_cost_total_value(base, extended).unwrap_or(u32::MAX)
}

/// Primary printed mana value with X equal to zero.
pub fn printed_mana_value(definition: &CardDefinition) -> u32 {
    face_mana_value(definition.mana_cost, definition.spell_ability())
}

/// Layout-aware printed mana value. X is zero here and is bound by the stack
/// occurrence. A split card outside the stack contributes both faces.
pub fn printed_mana_value_for_face(def: &CardDefinition, face: FaceState, zone: Zone) -> u32 {
    let front_mv = printed_mana_value(def);
    let secondary_mv = || {
        def.secondary_face.as_ref().map_or(front_mv, |secondary| {
            let spell = secondary.abilities.iter().find(|ability|
                ability.kind == np_rules_state_data::artifacts::AbilityKind::Spell);
            face_mana_value(secondary.mana_cost, spell)
        })
    };
    match def.layout {
        CardLayout::Transform | CardLayout::Flip => front_mv,
        CardLayout::ModalDfc if face == FaceState::Back => secondary_mv(),
        CardLayout::Adventure | CardLayout::Prepare if face == FaceState::Back && zone == Zone::Stack =>
            secondary_mv(),
        CardLayout::Split if zone == Zone::Stack && face == FaceState::Back => secondary_mv(),
        CardLayout::Split if zone != Zone::Stack && def.secondary_face.is_some() =>
            front_mv.saturating_add(secondary_mv()),
        _ => front_mv,
    }
}

/// Reuse the static sources discovered during one immutable batch of rules reads.
/// Note for S17: `combat/declaration_rules.rs:263` (`defender_land_subtypes`) is
/// currently `pub` while borrowing this `pub(crate)` type, producing a
/// `private_interfaces` warning; mark `defender_land_subtypes` `pub(crate)` there
/// rather than widening this internal read cache to `pub`.
pub struct CharacteristicRead<'a> {
    host: &'a dyn crate::host::LayerHost,
    state: &'a State,
    catalog: &'a Catalog,
    sources: OnceCell<Result<modifiers::StaticSources<'a>, Error>>,
    announcing_bestow: Option<CastingSubject>,

    global_forms: super::forms::GlobalForms<'a>,
    // Repeated battlefield scans may ask about each grantor for every
    // legal candidate. The active programs depend only on this read.
    active: RefCell<BTreeMap<ObjectRef, Option<ActiveAbilities<'a>>>>,
    // Negative inventory only. Never reuse the answer to a particular
    // tap, a recipient predicate, an excluded provider or a payment.
    pub(crate) no_static_trigger_grants: std::cell::Cell<bool>,
    pub(crate) no_tap_subscriptions: std::cell::Cell<bool>,
    pub(crate) no_land_choice_riders: std::cell::Cell<bool>,
    pub(crate) no_mana_multiplier_for: std::cell::Cell<Option<SeatId>>,
    // Several spells may query the same object during one immutable priority
    // decision. Do not cache legal targets or any source/actor-dependent answer.
    targets: RefCell<BTreeMap<ObjectRef, Arc<CharacteristicFacts>>>,
}

impl<'a> CharacteristicRead<'a> {
    pub fn new(host: &'a dyn crate::host::LayerHost, state: &'a State, catalog: &'a Catalog) -> Self {
        Self {
            host,
            state,
            catalog,
            sources: OnceCell::new(),
            announcing_bestow: None,

            global_forms: Default::default(),
            active: RefCell::new(BTreeMap::new()),
            no_static_trigger_grants: Default::default(),
            no_tap_subscriptions: Default::default(),
            no_land_choice_riders: Default::default(),
            no_mana_multiplier_for: Default::default(),
            targets: RefCell::new(BTreeMap::new()),
        }
    }

    pub fn with_bestow_announcement(mut self, subject: CastingSubject) -> Self {
        self.targets.get_mut().remove(&subject.source);
        self.announcing_bestow = Some(subject);
        self
    }


    fn early(&self, card: &Card) -> Result<EarlyFacts<'a>, Error> {
        super::forms::early_in_read(self.host, self.state, self.catalog, card, &self.global_forms)
    }

    pub fn host(&self) -> &'a dyn crate::host::LayerHost {
        self.host
    }

    pub fn state(&self) -> &'a State {
        self.state
    }

    pub fn catalog(&self) -> &'a Catalog {
        self.catalog
    }

    fn static_sources(&self) -> Result<&modifiers::StaticSources<'a>, Error> {
        self.sources
            .get_or_init(|| {
                modifiers::StaticSources::collect(self.host, self.state, self.catalog)
            })
            .as_ref()
            .map_err(Clone::clone)
    }

    /// Reuse only a successful read for this exact incarnation. A mutation
    /// requires ending the State borrow and starting a fresh read. Infrequent
    /// callers keep using current() without paying for the map.
    pub fn target_facts(&self, target: ObjectRef) -> Result<Option<Arc<CharacteristicFacts>>, Error> {
        if let Some(facts) = self.targets.borrow().get(&target) {
            return Ok(Some(Arc::clone(facts)));
        }
        let Some(facts) = self.current(target)? else { return Ok(None) };
        let facts = Arc::new(facts);
        self.targets.borrow_mut().insert(target, Arc::clone(&facts));
        Ok(Some(facts))
    }

    /// Derive rules facts. The caller establishes scope before exposing them.
    pub fn current(&self, target: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> {
        if let Some(subject) = self.announcing_bestow.filter(|subject| subject.source == target) {
            return casting_characteristics_for_method(self.host, self.state, self.catalog, subject, FaceState::Front, true).map(Some);
        }
        let Some(card) = available_card(self.host, self.state, target)? else {
            return Ok(None);
        };
        let early = self.early(card)?;
        let mut values = if card.zone == Zone::Battlefield {
            // Keep the complete modifier path: copied keywords and
            // conditional Flash can change even on an unattached card.
            modifiers::current_values(self.host, self.state, card, &early, self.static_sources()?)?
        } else {
            let controller = if card.zone == Zone::Stack {
                card.controller
            } else {
                card.owner
            };
            base_values(self.host, self.state, self.catalog, card, &early, controller)?
        };
        if card.zone == Zone::Stack
            && super::conditional_flash::holds(self.host, self.state, self.catalog, card, &early)?
        {
            super::keyword_order::grant_keywords(&mut values.keywords, &[Keyword::Flash]);
        }
        if card.zone == Zone::Stack && modifiers::suspended_spell_has_haste(self.state, target) {
            super::keyword_order::grant_keywords(&mut values.keywords, &[Keyword::Haste]);
        }
        Ok(Some(assemble_characteristics(
            card,
            early,
            card.zone,
            card.controller,
            values,
        )))
    }

    pub fn power_above_base(&self, target: ObjectRef) -> Result<u32, Error> {
        let Some(card) = battlefield_card(self.host, self.state, target)? else {
            return Ok(0);
        };
        let early = early_facts(self.host, self.state, self.catalog, card)?;
        let (values, base_power) = modifiers::current_values_with_base_power(self.host, 
            self.state, card, &early, self.static_sources()?, None,
        )?;
        match (values.power, base_power) {
            (Some(current), Some(base)) if i64::from(current) > base =>
                u32::try_from(i64::from(current) - base)
                    .map_err(|_| Error::new(ErrorCode::InvalidState, "power above base exceeds counter range")),
            _ => Ok(0),
        }
    }

    pub fn protection_for_existing_attachment(
        &self,
        target: ObjectRef,
        attachment: ObjectRef,
        is_aura_or_equipment: bool,
    ) -> Result<Option<Vec<ProtectionQuality>>, Error> {
        let Some(card) = battlefield_card(self.host, self.state, target)? else {
            return Ok(None);
        };
        let early = early_facts(self.host, self.state, self.catalog, card)?;
        let values = modifiers::current_values_for_attachment(self.host, 
            self.state, card, &early, self.static_sources()?, Some((attachment, is_aura_or_equipment)),
        )?;
        Ok(Some(values.protection))
    }

    pub fn ability_available(
        &self,
        source: ObjectRef,
        ability: &str,
    ) -> Result<bool, Error> {
        let Some(card) = battlefield_card(self.host, self.state, source)? else {
            return Ok(false);
        };
        Ok(active_source_abilities(self, source)?.is_some_and(|active| {
            active.programs.iter().any(|program| program.id == ability)
                && modifiers::station_ability_active(card, active.registry_owner, ability)
                && modifiers::component_ability_active(self.host, self.state, card, active.registry_owner, ability)
        }))
    }
}

pub(crate) struct GrantedEquip<'a> {
    pub grantor: ObjectRef,
    pub registry_owner: &'a CardDefinition,
    pub ability: &'a AbilityDefinition,
}

pub(crate) fn granted_equips<'a>(
    read: &CharacteristicRead<'a>,
    equipment: ObjectRef,
) -> Result<Vec<GrantedEquip<'a>>, Error> {
    if read.catalog.schema_version() < 6 {
        return Ok(Vec::new());
    }
    let Some(card) = battlefield_card(read.host(), read.state, equipment)? else {
        return Ok(Vec::new());
    };
    let early = read.early(card)?;
    if !early.has_type(CardType::Artifact) || !early.has_subtype("equipment") {
        return Ok(Vec::new());
    }
    let facts = PredicateFacts::before_modifiers(card, &early);
    let mut grants = Vec::new();
    for &(grantor, registry_owner, grant) in &read.static_sources()?.equipment_grants {
        if early.ability_loss_at.is_some_and(|loss| loss > grantor.timestamp) {
            continue;
        }
        let context = MatchContext { controller: grantor.controller, source: Some(grantor.reference()) };
        if !facts.matches(&grant.recipients, context)
            || !public_condition_holds(read.host(), read.state, read.catalog, &grant.condition, context, Some(equipment))?
        {
            continue;
        }
        let ability = registry_owner.live_programs(grantor).iter().find(|ability| {
            ability.id == grant.ability && matches!(ability.kind, AbilityKind::GrantedEquip { .. })
        }).ok_or_else(|| Error::new(ErrorCode::InvalidArtifact, "Equipment grant lacks its verified program"))?;
        grants.push(GrantedEquip { grantor: grantor.reference(), registry_owner, ability });
    }
    Ok(grants)
}

/// The recipient card's owner is independent of the player casting it.
/// This grants timing, never permission to cast from an otherwise closed zone.
pub fn owned_creature_flash(host: &dyn LayerHost, state: &State, catalog: &Catalog, card: &Card) -> Result<bool, Error> {
    if catalog.schema_version() < 6 || !card.kind.is_card()
        || matches!(card.zone, Zone::Battlefield | Zone::Outside)
    {
        return Ok(false);
    }
    let read = CharacteristicRead::new(host, state, catalog);
    for source in state.battlefield().filter(|source| source.controller == card.owner) {
        if active_source_abilities(&read, source.reference())?.is_some_and(|active|
            active.programs.iter().any(|ab| matches!(ab.kind, AbilityKind::OwnedCreatureFlash)))
        {
            return Ok(true);
        }
    }
    Ok(false)
}


#[derive(Clone, Copy)]
pub struct ActiveAbilities<'a> {
    pub registry_owner: &'a CardDefinition,
    pub programs: crate::host::LiveAbilityPrograms<'a>,
}

pub fn retains_ability_granted_at(host: &dyn LayerHost, state: &State, catalog: &Catalog, source: ObjectRef, timestamp: u64,
) -> Result<bool, Error> {
    let Some(card) = battlefield_card(host, state, source)? else { return Ok(false) };
    let facts = early_facts(host, state, catalog, card)?;
    Ok(facts.ability_loss_at.is_none_or(|removed| removed < timestamp))
}

pub fn active_source_abilities<'a>(
    read: &CharacteristicRead<'a>,
    source: ObjectRef,
) -> Result<Option<ActiveAbilities<'a>>, Error> {
    if let Some(cached) = read.active.borrow().get(&source) {
        return Ok(*cached);
    }
    let Some(card) = battlefield_card(read.host(), read.state, source)? else {
        return Ok(None);
    };
    let active = active_programs(read, card)?;
    read.active.borrow_mut().insert(source, active);
    Ok(active)
}

fn active_programs<'a>(
    read: &CharacteristicRead<'a>,
    card: &Card,
) -> Result<Option<ActiveAbilities<'a>>, Error> {
    let early = read.early(card)?;
    Ok(early
        .printed
        .filter(|_| early.ability_loss_at.is_none())
        .map(|owner| ActiveAbilities {
            registry_owner: owner,
            programs: owner.live_programs(card),
        }))
}

/// CR 104.2c and 104.3. Only effects that win and state-based losses call
/// this predicate. A concession or last-survivor victory remains unconditional.
pub fn match_outcome_prohibited(
    read: &CharacteristicRead<'_>,
    seat: SeatId,
    winning: bool,
) -> Result<bool, Error> {
    if read.catalog.schema_version() < 6 {
        return Ok(false);
    }
    for source in read.state.battlefield() {
        let Some(active) = active_source_abilities(read, source.reference())? else { continue };
        let own = source.controller == seat;
        for ability in active.programs {
            match ability.kind {
                AbilityKind::ControllerCannotLose if own != winning => return Ok(true),
                AbilityKind::ControllerCannotWin if own == winning => return Ok(true),
                _ => {}
            }
        }
    }
    Ok(false)
}

pub fn active_granted_abilities(
    read: &CharacteristicRead<'_>,
    source: ObjectRef,
) -> Result<Vec<np_rules_state_data::artifacts::continuous::GrantedAbility>, Error> {
    if read.catalog.schema_version() < 6 {
        return Ok(Vec::new());
    }
    let Some(card) = battlefield_card(read.host(), read.state, source)? else {
        return Ok(Vec::new());
    };
    let early = read.early(card)?;
    let sources = read.static_sources()?;
    let mut values = modifiers::current_values(read.host(), read.state, card, &early, sources)?;
    if card.face_down {
        values.granted_abilities.retain(|grant| matches!(grant,
            np_rules_state_data::artifacts::continuous::GrantedAbility::TemporaryActivated { .. }
        ));
    }
    Ok(values.granted_abilities)
}

pub fn player_has_protection_from_opponents(
    read: &CharacteristicRead<'_>, player: SeatId,
) -> Result<bool, Error> {
    use np_rules_state_data::artifacts::PlayerTargetProtection;
    if read.catalog.schema_version() != 6 { return Ok(false); }
    for provider in read.state.battlefield().filter(|permanent| permanent.controller == player) {
        if active_source_abilities(read, provider.reference())?.is_some_and(|active|
            active.programs.iter().any(|ability| matches!(ability.kind, AbilityKind::ControllerPlayerTargetProtection {
                protection: PlayerTargetProtection::ProtectionFromOpponents,
            })))
        {
            return Ok(true);
        }
    }
    Ok(false)
}

/// Current Ward instances also include intrinsic face-down and external grants.
pub fn active_ward_abilities(
    read: &CharacteristicRead<'_>,
    source: ObjectRef,
) -> Result<Vec<np_rules_state_data::artifacts::continuous::GrantedAbility>, Error> {
    let Some(card) = battlefield_card(read.host(), read.state, source)? else { return Ok(Vec::new()) };
    let early = read.early(card)?;
    let values = modifiers::current_values(read.host(), read.state, card, &early, read.static_sources()?)?;
    Ok(values.granted_abilities.into_iter().filter(|ability| ability.is_ward()).collect())
}

/// Return executable triggered abilities granted to `source` via active
/// continuous modifiers (`GrantedAbility::Triggered { body: Some(def), .. }`).
///
/// Honors Layer 6 ability-loss timestamp ordering (CR 613.1f / 613.7): grants
/// applied at or after `early.ability_loss_at` remain active even when the
/// permanent's printed abilities have been removed.
pub fn active_granted_triggers<'a>(
    read: &CharacteristicRead<'a>,
    source: ObjectRef,
) -> Result<Vec<AbilityDefinition>, Error> {
    Ok(active_granted_abilities(read, source)?
        .into_iter()
        .filter_map(|granted| match granted {
            np_rules_state_data::artifacts::continuous::GrantedAbility::Triggered {
                body: Some(def),
                ..
            } => Some(*def),
            _ => None,
        })
        .collect())
}

/// CR 305.7: returns `(printed_owner, active_printed_programs)` for intrinsic mana
/// synthesis. When a CR 305.7 basic land type override introduced the only Layer 6
/// ability-loss timestamp (no later `RemoveAllAbilities`), returns an empty slice of
/// printed programs so fresh intrinsic mana abilities are synthesized for the new
/// basic land subtypes.
pub fn active_source_abilities_for_intrinsic_mana<'a>(
    read: &CharacteristicRead<'a>,
    source: ObjectRef,
) -> Result<Option<(&'a CardDefinition, &'a [AbilityDefinition])>, Error> {
    let Some(card) = battlefield_card(read.host(), read.state, source)? else {
        return Ok(None);
    };
    let early = read.early(card)?;
    let Some(owner) = early.printed else {
        return Ok(None);
    };
    if !np_rules_state_data::artifacts::land_type_override::intrinsic_mana_survives_ability_loss(
        early.ability_loss_at,
        early.basic_land_type_override_at,
    ) {
        return Ok(None);
    }
    let programs: &[AbilityDefinition] = if early.ability_loss_at.is_none() {
        owner.live_face_abilities(card)
    } else {
        &[]
    };
    Ok(Some((owner, programs)))
}

/// CR 602 / 305.6 / 305.7 / 613.1f: whether a live, phased-in battlefield permanent
/// currently has an activated ability with `{T}` in its cost (printed, copied,
/// synthesized intrinsic basic-land mana ability, or Layer-6 granted `{T}` ability).
/// Summoning sickness does not remove the ability; Layer-6 ability loss suppresses
/// printed/prior abilities while preserving newer grants and CR 305.7 intrinsic mana.
pub fn has_active_activated_tap_ability(
    read: &CharacteristicRead<'_>,
    source: ObjectRef,
    facts: &CharacteristicFacts,
) -> Result<bool, Error> {
    let Some(card) = battlefield_card(read.host(), read.state, source)? else {
        return Ok(false);
    };
    if card.face_down {
        return Ok(false);
    }
    let early = read.early(card)?;
    if early.ability_loss_at.is_none()
        && let Some(owner) = early.printed
        && owner.live_programs(card).iter().any(|ability| {
            matches!(
                &ability.kind,
                AbilityKind::Activated { activation } if activation.cost.tap_source
            ) && modifiers::station_ability_active(card, owner, &ability.id)
                && modifiers::component_ability_active(read.host(), read.state, card, owner, &ability.id)
                && modifiers::leveler_ability_active(card, owner, &ability.id)
        })
    {
        return Ok(true);
    }
    if np_rules_state_data::artifacts::land_type_override::intrinsic_mana_survives_ability_loss(
        early.ability_loss_at,
        early.basic_land_type_override_at,
    ) && facts.has_type(CardType::Land)
        && facts.subtypes.iter().any(|subtype| {
            matches!(
                subtype.to_ascii_lowercase().as_str(),
                "plains" | "island" | "swamp" | "mountain" | "forest"
            )
        })
    {
        return Ok(true);
    }
    let sources = read.static_sources()?;
    let values = modifiers::current_values(read.host(), read.state, card, &early, sources)?;
    Ok(values.granted_abilities.iter().any(|granted| {
        matches!(
            granted,
            np_rules_state_data::artifacts::continuous::GrantedAbility::TreasureManaTap
                | np_rules_state_data::artifacts::continuous::GrantedAbility::ColorlessLandManaTap
                | np_rules_state_data::artifacts::continuous::GrantedAbility::ActivatedManaTap { .. }
                | np_rules_state_data::artifacts::continuous::GrantedAbility::TemporaryLandMana { .. }
                | np_rules_state_data::artifacts::continuous::GrantedAbility::TapActivated { .. }
        )
    }))
}

/// CR 510.1. Use the evaluated layer-six grants so that attachment,
/// controller, keyword predicates and loss of abilities all remain live.
pub fn granted_as_unblocked(
    read: &CharacteristicRead<'_>,
    source: ObjectRef,
) -> Result<bool, Error> {
    if read.catalog.schema_version() < 6 {
        return Ok(false);
    }
    let Some(card) = battlefield_card(read.host(), read.state, source)? else {
        return Ok(false);
    };
    let early = read.early(card)?;
    let values = modifiers::current_values(read.host(), read.state, card, &early, read.static_sources()?)?;
    Ok(values.granted_abilities.contains(
        &np_rules_state_data::artifacts::continuous::GrantedAbility::AssignCombatDamageAsUnblocked,
    ))
}

pub fn activation_available(host: &dyn LayerHost, state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    ability: &str,
) -> Result<bool, Error> {
    CharacteristicRead::new(host, state, catalog).ability_available(source, ability)
}

/// Derive a single authorized rules read without retaining a batch.
pub fn current_characteristics(host: &dyn LayerHost, state: &State,
    catalog: &Catalog,
    target: ObjectRef,
) -> Result<Option<CharacteristicFacts>, Error> {
    CharacteristicRead::new(host, state, catalog).current(target)
}

/// Return the base power of a live creature object (printed, characteristic-defining,
/// copy/token/face-down override) using the canonical `base_values` owner.
pub fn base_power(host: &dyn LayerHost, state: &State,
    catalog: &Catalog,
    target: ObjectRef,
) -> Result<Option<i32>, Error> {
    let Some(card) = available_card(host, state, target)? else {
        return Ok(None);
    };
    let early = early_facts(host, state, catalog, card)?;
    if !early.has_type(CardType::Creature) {
        return Ok(None);
    }
    Ok(base_values(host, state, catalog, card, &early, card.controller)?.power)
}

/// The admitted single-face spell placed prospectively on the stack for pricing.
/// The reference is still the exact original object for validating that proposal.
pub fn casting_characteristics(host: &dyn LayerHost, state: &State,
    catalog: &Catalog,
    subject: CastingSubject,
) -> Result<CharacteristicFacts, Error> {
    casting_characteristics_for_face(host, state, catalog, subject, FaceState::Front)
}

pub fn casting_characteristics_for_face(host: &dyn LayerHost, state: &State,
    catalog: &Catalog,
    subject: CastingSubject,
    face: FaceState,
) -> Result<CharacteristicFacts, Error> {
    casting_characteristics_for_method(host, state, catalog, subject, face, false)
}

pub fn casting_characteristics_for_method(host: &dyn LayerHost, state: &State,
    catalog: &Catalog,
    subject: CastingSubject,
    face: FaceState,
    bestow: bool,
) -> Result<CharacteristicFacts, Error> {
    let invalid_cast = || {
        Error::new(ErrorCode::IllegalAction, "prospective spell has a stale source or actor")
    };
    let foretold = catalog.schema_version() >= 6 && !bestow && face == FaceState::Front
        && subject.origin == Zone::Exile
        && host.has_live_foretold(state, subject.actor, subject.source);
    let card = if foretold {
        // The actor's designation authorizes prospective printed facts only.
        // General characteristic reads do not expose the hidden exile face.
        state.object(subject.source).ok().filter(|card|
            card.zone == Zone::Exile && card.owner == subject.actor && card.face_down
                && !card.phased_out && card.known_to.contains(&subject.actor))
    } else {
        available_card(host, state, subject.source)?.filter(|card| card.zone == subject.origin)
    }.ok_or_else(invalid_cast)?;
    let prepared = subject.origin == Zone::Battlefield && face == FaceState::Back && !bestow
        && host.paid_prepared_inset(state, catalog, subject.actor, subject.source).is_some();
    if (matches!(subject.origin, Zone::Battlefield | Zone::Stack | Zone::Outside) && !prepared)
        || !state
        .player(subject.actor)
        .is_ok_and(|player| player.in_game)
    {
        return Err(invalid_cast());
    }
    let printed = definition(catalog, card)?;
    let (mut early, keywords) = match face {
        FaceState::Front => (EarlyFacts::printed(printed), printed.keywords.as_slice()),
        FaceState::Back => {
            let secondary = printed.secondary_face.as_ref().ok_or_else(invalid_cast)?;
            (EarlyFacts::printed_secondary(printed, secondary, card), secondary.keywords.as_slice())
        }
    };
    if early.has_type(CardType::Land) {
        return Err(Error::new(ErrorCode::IllegalAction, "a land is not a prospective spell"));
    }
    if bestow {
        if face != FaceState::Front || printed.secondary_face.is_some() {
            return Err(invalid_cast());
        }
        super::forms::apply_bestow(&mut early);
    }
    super::forms::apply_nonbattlefield_types(host, state, catalog, card, Some(subject.actor), &mut early)?;
    let mut values = base_values(host, state, catalog, card, &early, subject.actor)?;
    if face == FaceState::Back {
        early.printed_mana_value_override = Some(printed_mana_value_for_face(printed, face, Zone::Stack));
        values.keywords = keywords.to_vec();
    } else if super::conditional_flash::prospective(host, state, catalog, card, &early, subject.actor)? {
        super::keyword_order::grant_keywords(&mut values.keywords, &[Keyword::Flash]);
    }
    Ok(assemble_characteristics(
        card,
        early,
        Zone::Stack,
        subject.actor,
        values,
    ))
}

pub fn prospective_disguise_facts(host: &dyn LayerHost, state: &State,
    catalog: &Catalog,
    subject: CastingSubject,
) -> Result<CharacteristicFacts, Error> {
    let card = state.object(subject.source)?;
    let form = np_rules_state_data::state::FaceDownForm::Disguise;
    let early = EarlyFacts::face_down(form);
    let values = base_values(host, state, catalog, card, &early, subject.actor)?;
    Ok(assemble_characteristics(card, early, Zone::Stack, subject.actor, values))
}

/// Existing consumer fast path uses the same evaluation without cloning name or types.
pub fn effective_creature(host: &dyn LayerHost, state: &State,
    catalog: &Catalog,
    target: ObjectRef,
) -> Result<Option<EffectiveCreature>, Error> {
    let Some(card) = battlefield_card(host, state, target)? else {
        return Ok(None);
    };
    let early = early_facts(host, state, catalog, card)?;
    if !early.has_type(CardType::Creature) {
        return Ok(None);
    }
    let sources = modifiers::StaticSources::collect(host, state, catalog)?;
    let values = modifiers::current_values(host, state, card, &early, &sources)?;
    let (Some(power), Some(toughness)) = (values.power, values.toughness) else {
        return Err(Error::new(ErrorCode::InvalidArtifact, "admitted creature needs fixed power and toughness"));
    };
    Ok(Some(EffectiveCreature {
        power,
        toughness,
        keywords: values.keywords,
    }))
}

pub(super) fn base_values(
    host: &dyn LayerHost,
    state: &State,
    catalog: &Catalog,
    card: &Card,
    early: &EarlyFacts<'_>,
    contextual_controller: SeatId,
) -> Result<modifiers::ResultValues, Error> {
    use super::keyword_order::grant_keywords;
    use super::quantities::{ReadStage, read_quantity};
    use crate::host::counter_name;
    use np_rules_state_data::artifacts::quantity::{EffectiveStat, QueryDomain, QueryQuantity};

    let invalid_state = |detail: &'static str| Error::new(ErrorCode::InvalidState, detail);
    let mut values = modifiers::ResultValues::printed(early.printed, card);
    if early.has_type(CardType::Creature) && super::owned_creature_flash(host, state, catalog, card)? {
        grant_keywords(&mut values.keywords, &[Keyword::Flash]);
    }
    if card.zone == Zone::Battlefield && card.permanent_statuses().unearthed {
        grant_keywords(&mut values.keywords, &[Keyword::Haste]);
    }
    if card.zone == Zone::Battlefield && catalog.schema_version() >= 6 {
        if let Some(exc) = state
            .copied_token_form(card.reference())
            .and_then(|f| f.exception.as_ref())
        {
            grant_keywords(&mut values.keywords, &exc.add_keywords);
        }
    }
    let context = MatchContext {
        controller: contextual_controller,
        source: Some(card.reference()),
    };
    for ability in early
        .printed
        .filter(|_| early.ability_loss_at.is_none())
        .into_iter()
        .flat_map(|printed| printed.live_programs(card))
    {
        let AbilityKind::StatDefinition { definition } = &ability.kind else {
            continue;
        };
        // A CDA reads the precise current card even off the battlefield.
        // Ordinary resolving SourceCounter operands still need a live permanent.
        let read_term = |term: &QueryQuantity| -> Result<i32, Error> {
            if let QueryDomain::SourceCounter { counter } = term.domain {
                let count = card.counters.get(counter_name(counter)).copied().unwrap_or(0);
                return i32::try_from(count).map_err(|_| invalid_state("stat counter overflow"));
            }
            read_quantity(host, state, catalog, term, context, ReadStage::StablePublic)?
                .ok_or_else(|| invalid_state("characteristic definition requires available public facts"))
        };
        let quantity = match &definition.quantity.domain {
            QueryDomain::Sum { terms } => {
                let mut total = 0i32;
                for term in terms {
                    total = total.checked_add(read_term(term)?)
                        .ok_or_else(|| invalid_state("stat sum overflow"))?;
                }
                total
            }
            _ => read_term(&definition.quantity)?,
        };
        let value = quantity
            .checked_add(definition.offset)
            .ok_or_else(|| invalid_state("stat definition offset overflow"))?;
        let slot = match definition.characteristic {
            EffectiveStat::Power => &mut values.power,
            EffectiveStat::Toughness => &mut values.toughness,
        };
        if slot.replace(value).is_some() {
            return Err(Error::new(ErrorCode::InvalidArtifact, "base stat defined more than once"));
        }
    }
    if let Some((power, toughness)) = early.base_override {
        values.power = Some(power);
        values.toughness = Some(toughness);
    }
    if !early.has_type(CardType::Creature) {
        values.power = None;
        values.toughness = None;
    } else if values.power.is_none() || values.toughness.is_none() {
        let target_ref = card.reference();
        // The earlier type layer has already seen the copy. Read its Layer 1
        // stats before rejecting a creature whose printed face has no stats.
        if card.zone == Zone::Battlefield {
            let copied_stat = |get: fn(&super::forms::CopyValues) -> Option<Option<i32>>| {
                state.continuous_effects.iter().enumerate().filter_map(|(index, effect)| {
                    if effect.target != target_ref || super::forms::copy_duration_survived_cleanup(
                        effect.duration, effect.applied_turn, state.turn_sequence(),
                    ) {
                        return None;
                    }
                    let copy = effect.copy_values.as_ref()?;
                    let stat = get(copy).or_else(|| {
                        (copy.power.is_none() && copy.toughness.is_none()
                            && copy.card_types.as_ref().is_some_and(|types| !types.contains(&CardType::Creature)))
                            .then_some(None)
                    })?;
                    Some((effect.copy_timestamp.unwrap_or(0), index, stat))
                }).max_by_key(|&(timestamp, index, _)| (timestamp, index))
                    .and_then(|(_, _, stat)| stat)
            };
            values.power = values.power.or_else(|| copied_stat(|copy| copy.power));
            values.toughness = values.toughness.or_else(|| copied_stat(|copy| copy.toughness));
        }
        for effect in &state.continuous_effects {
            if effect.target == target_ref {
                if let Some(p) = effect.base_power {
                    values.power = Some(p);
                }
                if let Some(t) = effect.base_toughness {
                    values.toughness = Some(t);
                }
            }
        }
        if values.power.is_none() || values.toughness.is_none() {
            return Err(Error::new(ErrorCode::InvalidArtifact, "admitted creature lacks a fixed or defined stat"));
        }
    }
    Ok(values)
}
