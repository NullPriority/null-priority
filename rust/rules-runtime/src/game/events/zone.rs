use crate::game::artifacts::CardDefinitionExt as _;
use super::departures::{DepartureRequests, capture_batch, record_captured};
use super::entry_precommit::{EntryPlan, EntryResult, merge_entry_counters, prepare_entry_plan_for_face};
use super::occurrences::{capture_entry, capture_zone_before, publish_zone_subscriptions};
use super::replacement_order::{
    self, Candidate, EventPath, IntrinsicRule, ReplacementClass, RuleOccurrence,
};
use super::{DepartureCause, DepartureDemand};
use super::{EventError, EventId, EventKind, emit};
use crate::game::artifacts::attachment::AuraEnchant;
use crate::game::artifacts::{CardId, Catalog, ManaColor};
use crate::game::attachments::{PreparedAuraAttachment, validate_prepared_aura_attachment};
use crate::game::scheduler::apnap_order;
use crate::game::state::{
    CommanderDesignationId, LibraryPosition, ObjectRef, PhysicalCardId, SeatId, SiegeMode, State, Zone,
};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneProposal {
    pub object: ObjectRef,
    pub origin: Zone,
    pub owner: SeatId,
    pub destination: Zone,
    pub controller: Option<SeatId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub discard_actor: Option<SeatId>,
}

impl ZoneProposal {
    pub fn for_object(
        state: &State,
        object: ObjectRef,
        destination: Zone,
        controller: Option<SeatId>,
    ) -> Result<Self, EventError> {
        let card = state.object(object)?;
        Ok(Self {
            object,
            origin: card.zone,
            owner: card.owner,
            destination,
            controller,
            discard_actor: None,
        })
    }

    /// Record the seat whose effect or action is causing this hand-to-graveyard discard.
    #[allow(dead_code)]
    pub fn with_discard_actor(mut self, actor: SeatId) -> Result<Self, EventError> {
        if self.origin != Zone::Hand || self.destination != Zone::Graveyard {
            return Err(EventError::Invalid(
                "discard actor requires a hand-to-graveyard proposal",
            ));
        }
        self.discard_actor = Some(actor);
        Ok(self)
    }

    /// True when this proposal discards from the owner's hand due to an opponent's effect.
    #[allow(dead_code)]
    pub fn is_opponent_discard(&self) -> bool {
        self.origin == Zone::Hand
            && self.destination == Zone::Graveyard
            && self.discard_actor.is_some_and(|actor| actor != self.owner)
    }

    /// True when this proposal is a hand-to-graveyard discard eligible for madness redirection (CR 702.35a).
    #[allow(dead_code)]
    pub fn is_madness_candidate(&self) -> bool {
        self.origin == Zone::Hand && self.destination == Zone::Graveyard
    }

    /// True when this proposal is a battlefield-to-graveyard move eligible for CR 122.1h finality replacement.
    #[allow(dead_code)]
    pub fn is_finality_candidate(&self) -> bool {
        self.origin == Zone::Battlefield && self.destination == Zone::Graveyard
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ZoneSelection {
    Normal,
    Command,
    PayLife,
    EnterTapped,
    ChooseColor { color: ManaColor },
    ChooseSiegeMode { mode: SiegeMode },
    ChooseCreatureType { creature_type: String },
    ChoosePlayer { seat: SeatId },
    ChooseOpponent { seat: SeatId },
    SacrificeLand { object: ObjectRef },
    RevealFromHand { object: Option<ObjectRef> },
    EnterWithKeywordCounter { counter: crate::game::artifacts::instruction::CounterKeyword },
    EnterWithCounters,
    DeclineEntryCounters,
    EnterWithKeyword {
        keyword: crate::game::artifacts::Keyword,
    },
    ChooseReadAheadChapter {
        chapter: u8,
    },
}

#[derive(Clone, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ZoneChoiceKind {
    #[default]
    CommanderDestination,
    EntryPayLife {
        amount: u32,
    },
    EntryColor {
        colors: Vec<ManaColor>,
    },
    EntrySiegeMode,
    EntryCreatureType {
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        options: Vec<String>,
    },
    EntryLandSacrifice { candidates: Vec<ObjectRef> },
    EntryPlayer {
        candidates: Vec<SeatId>,
    },
    EntryOpponent {
        candidates: Vec<SeatId>,
    },
    RevealFromHand {
        candidates: Vec<ObjectRef>,
    },
    EntryKeywordCounter { options: [crate::game::artifacts::instruction::CounterKeyword; 2] },
    EntryOptionalCounters {
        counter: crate::game::artifacts::CounterKind,
        amount: u32,
    },
    EntryRiot {
        amount: u32,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        provider: Option<ObjectRef>,
    },
    EntryTribute {
        amount: u32,
    },
    EntryReadAhead {
        chapters: Vec<u8>,
    },
}

impl ZoneChoiceKind {
    fn is_commander(&self) -> bool {
        matches!(self, Self::CommanderDestination)
    }

    pub(crate) fn has_valid_entry_colors(colors: &[ManaColor]) -> bool {
        if colors.is_empty() || colors.len() > 5 {
            return false;
        }
        let mut seen = [false; 5];
        for &color in colors {
            let index = match color {
                ManaColor::White => 0,
                ManaColor::Blue => 1,
                ManaColor::Black => 2,
                ManaColor::Red => 3,
                ManaColor::Green => 4,
                ManaColor::Colorless => return false,
            };
            if seen[index] {
                return false;
            }
            seen[index] = true;
        }
        true
    }

    fn accepts(&self, selection: &ZoneSelection) -> bool {
        match (self, selection) {
            (Self::CommanderDestination, ZoneSelection::Normal | ZoneSelection::Command)
            | (Self::EntryPayLife { .. }, ZoneSelection::PayLife | ZoneSelection::EnterTapped) => {
                true
            }
            (Self::EntryColor { colors }, ZoneSelection::ChooseColor { color }) => {
                Self::has_valid_entry_colors(colors) && colors.contains(color)
            }
            (Self::EntrySiegeMode, ZoneSelection::ChooseSiegeMode { .. }) => true,
            (
                Self::EntryCreatureType { options },
                ZoneSelection::ChooseCreatureType { creature_type },
            ) => {
                let normalized = creature_type.trim();
                !normalized.is_empty()
                    && normalized.chars().count() <= 256
                    && !normalized.chars().any(char::is_control)
                    && (options.is_empty()
                        || options
                            .iter()
                            .any(|option| option.eq_ignore_ascii_case(normalized)))
            }
            (Self::EntryLandSacrifice { candidates }, ZoneSelection::SacrificeLand { object }) => {
                candidates.contains(object)
            }
            (Self::EntryPlayer { candidates }, ZoneSelection::ChoosePlayer { seat }) => {
                candidates.contains(seat)
            }
            (Self::EntryOpponent { candidates }, ZoneSelection::ChooseOpponent { seat }) => {
                candidates.contains(seat)
            }
            (Self::RevealFromHand { candidates }, ZoneSelection::RevealFromHand { object }) => {
                match object {
                    Some(card) => candidates.contains(card),
                    None => true,
                }
            }
            (
                Self::EntryOptionalCounters { .. } | Self::EntryTribute { .. },
                ZoneSelection::EnterWithCounters | ZoneSelection::DeclineEntryCounters,
            ) => true,
            (Self::EntryKeywordCounter { options }, ZoneSelection::EnterWithKeywordCounter { counter }) => {
                options[0] != options[1] && options.contains(counter)
            }
            (Self::EntryRiot { .. }, ZoneSelection::EnterWithCounters) => true,
            (Self::EntryRiot { .. }, ZoneSelection::EnterWithKeyword { keyword }) => {
                *keyword == crate::game::artifacts::Keyword::Haste
            }
            (
                Self::EntryReadAhead { chapters },
                ZoneSelection::ChooseReadAheadChapter { chapter },
            ) => super::entry_precommit::validate_read_ahead_choice(chapters, *chapter).is_ok(),
            _ => false,
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneChoice {
    pub actor: SeatId,
    pub object: ObjectRef,
    pub destination: Zone,
    #[serde(default, skip_serializing_if = "ZoneChoiceKind::is_commander")]
    pub kind: ZoneChoiceKind,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneDeparture {
    pub object: ObjectRef,
    pub origin: Zone,
    pub definition: CardId,
    pub owner: SeatId,
    pub controller: SeatId,
    pub physical: Option<PhysicalCardId>,
    pub commander: Option<CommanderDesignationId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub discard_actor: Option<SeatId>,
}

impl ZoneDeparture {
    pub(super) fn from_card(
        card: &crate::game::state::Card,
        discard_actor: Option<SeatId>,
    ) -> Self {
        Self {
            object: card.reference(),
            origin: card.zone,
            definition: card.definition.clone(),
            owner: card.owner,
            controller: card.controller,
            physical: card.physical,
            commander: card.commander,
            discard_actor,
        }
    }

    /// True when this departure originated as a discard caused by an opponent.
    #[allow(dead_code)]
    pub fn is_opponent_discard(&self) -> bool {
        self.origin == Zone::Hand && self.discard_actor.is_some_and(|actor| actor != self.owner)
    }
}

/// Play-permission metadata preserved when a discarded madness card is redirected to exile.
#[allow(dead_code)]
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MadnessRedirect {
    pub mana: crate::game::artifacts::ManaCost,
    pub entry_ability: crate::game::artifacts::AbilityId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub cast_ability: Option<crate::game::artifacts::AbilityId>,
}

/// Inspect a card definition for an authored madness discard replacement cost.
/// Accepts zero-cost madness (`{0}`) per CR 702.35; fails closed on duplicate
/// madness rules, missing discard replacement, or entry/cast cost mismatch.
#[allow(dead_code)]
pub fn madness_discard_redirect(
    definition: &crate::game::artifacts::CardDefinition,
) -> Result<Option<MadnessRedirect>, EventError> {
    use crate::game::artifacts::AbilityKind;
    use crate::game::artifacts::cast_permissions::CastPermission;
    use crate::game::artifacts::entry::EntryRule;

    let mut entry_rule: Option<(crate::game::artifacts::ManaCost, &str)> = None;
    let mut cast_perm: Option<(crate::game::artifacts::ManaCost, &str)> = None;
    for ability in &definition.abilities {
        match &ability.kind {
            AbilityKind::Entry {
                rule: EntryRule::MadnessDiscard { mana },
            } => {
                if entry_rule.replace((*mana, ability.id.as_str())).is_some() {
                    return Err(EventError::Unsupported(
                        "competing madness discard replacements on card",
                    ));
                }
            }
            AbilityKind::CastPermission {
                permission: CastPermission::Madness { mana },
            } => {
                if cast_perm.replace((*mana, ability.id.as_str())).is_some() {
                    return Err(EventError::Unsupported(
                        "competing madness cast permissions on card",
                    ));
                }
            }
            _ => {}
        }
    }
    match (entry_rule, cast_perm) {
        (None, None) => Ok(None),
        (None, Some(_)) => Err(EventError::Invalid(
            "madness cast permission lacks its discard replacement rule",
        )),
        (Some((mana, entry_id)), None) => Ok(Some(MadnessRedirect {
            mana,
            entry_ability: entry_id.into(),
            cast_ability: None,
        })),
        (Some((mana, entry_id)), Some((perm_mana, cast_id))) => {
            if mana != perm_mana {
                return Err(EventError::Invalid(
                    "madness discard cost disagrees with cast permission cost",
                ));
            }
            Ok(Some(MadnessRedirect {
                mana,
                entry_ability: entry_id.into(),
                cast_ability: Some(cast_id.into()),
            }))
        }
    }
}

/// Redirect a discarded madness card to `Zone::Exile` while preserving its madness
/// play-permission metadata and any `discard_actor` origin fact.
#[allow(dead_code)]
pub fn redirect_madness_discard(
    catalog: &Catalog,
    before: &ZoneDeparture,
    proposal: ZoneProposal,
) -> Result<Option<(ZoneProposal, MadnessRedirect)>, EventError> {
    if before.object != proposal.object
        || before.origin != proposal.origin
        || before.owner != proposal.owner
        || before.discard_actor != proposal.discard_actor
    {
        return Err(EventError::Invalid(
            "madness discard departure does not match its proposal",
        ));
    }
    if !proposal.is_madness_candidate() {
        return Ok(None);
    }
    let definition = catalog
        .card(&before.definition)
        .ok_or(EventError::Invalid("discard source has no loaded definition"))?;
    let Some(redirect) = madness_discard_redirect(definition)? else {
        return Ok(None);
    };
    Ok(Some((
        ZoneProposal {
            destination: Zone::Exile,
            controller: None,
            ..proposal
        },
        redirect,
    )))
}

/// CR 704.5d / 704.5e: determine whether a synthetic object (token or copy) ceases
/// to exist as a state-based action outside its legal zone(s).
/// Note: `state::ObjectKind` currently models copies via `ObjectKind::Token` and
/// `State::copied_token_form` rather than a separate `ObjectKind::Copy` variant.
#[allow(dead_code)]
pub fn ceases_outside_legal_zone(
    kind: crate::game::state::ObjectKind,
    is_copy: bool,
    destination: Zone,
) -> bool {
    if is_copy {
        !matches!(destination, Zone::Battlefield | Zone::Stack)
    } else if kind == crate::game::state::ObjectKind::Token {
        destination != Zone::Battlefield
    } else {
        false
    }
}

/// CR 903.9b: a commander moving into its owner's hand or library offers a
/// replacement choice to put it into the command zone instead.
#[allow(dead_code)]
pub fn requires_commander_zone_choice(before: &ZoneDeparture, destination: Zone) -> bool {
    before.commander.is_some() && matches!(destination, Zone::Hand | Zone::Library)
}

/// Verify whether a captured departure represents a physical permanent card
/// for `EffectCondition::PriorZonePermanentCard`.
#[allow(dead_code)]
pub fn is_permanent_card_departure(
    catalog: &Catalog,
    departure: &ZoneDeparture,
) -> Result<bool, EventError> {
    departure.is_permanent_card(catalog)
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ZoneArrival {
    pub previous: ObjectRef,
    pub object: ObjectRef,
    pub destination: Zone,
    pub event: EventId,
    pub departure: ZoneDeparture,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct LandSacrifice {
    source: ObjectRef,
    actor: SeatId,
    ability: crate::game::artifacts::AbilityId,
    candidates: Vec<ObjectRef>,
    failure: Zone,
}

fn land_entry_sacrifice(
    state: &State, catalog: &Catalog, proposal: &ZoneProposal, before: &ZoneDeparture,
    declared_back_land: bool,
) -> Result<Option<LandSacrifice>, EventError> {
    use crate::game::artifacts::{AbilityKind, EntryRule, CardType};
    if proposal.destination != Zone::Battlefield || catalog.schema_version() < 6 {
        return Ok(None);
    }
    let Some(definition) = catalog.card(&before.definition) else { return Ok(None) };
    let actor = proposal.controller.unwrap_or(if before.origin == Zone::Stack {
        before.controller
    } else {
        before.owner
    });
    let abilities = if declared_back_land {
        &definition.secondary_face.as_ref().ok_or(EventError::Invalid("declared land lost its back face"))?.abilities
    } else {
        &definition.abilities
    };
    for ability in abilities {
        let AbilityKind::Entry { rule: EntryRule::SacrificeLandAsEntry { subtype, untapped } }
            = &ability.kind else { continue };
        let mut candidates = Vec::new();
        for card in state.battlefield() {
            if card.phased_out || (*untapped && card.tapped) || card.reference() == proposal.object {
                continue;
            }
            let Some(facts) = crate::game::layers::current_characteristics(state, catalog, card.reference())
                .map_err(EventError::Dependency)? else { continue };
            if facts.controller == actor && facts.has_type(CardType::Land)
                && facts.subtypes.iter().any(|name| name.eq_ignore_ascii_case(subtype.as_str()))
            {
                candidates.push(card.reference());
            }
        }
        let fallback = ZoneProposal { destination: Zone::Graveyard, controller: None, ..*proposal };
        let failure = if candidates.is_empty()
            && matches_graveyard_exile_replacement(state, catalog, before, &fallback)?
        {
            Zone::Exile
        } else {
            Zone::Graveyard
        };
        return Ok(Some(LandSacrifice {
            source: proposal.object, actor, ability: ability.id.clone(), candidates, failure,
        }));
    }
    Ok(None)
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct ZoneBasis {
    prior: Vec<ZoneDeparture>,
    apnap: Vec<SeatId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    entries: Vec<EntryPlan>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    land_sacrifice: Option<LandSacrifice>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    finality_exile: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    unearth_exile: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    death_exile: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    death_library: Vec<(ObjectRef, crate::game::state::LibraryPosition)>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    madness_redirects: Vec<(ObjectRef, MadnessRedirect)>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    graveyard_exile: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    self_shuffle: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    noncast_entry_exile: Vec<ObjectRef>,
}

#[allow(clippy::too_many_arguments)]
fn resolve_zone_destination(
    proposal: &ZoneProposal,
    enters_command: bool,
    finality_exile: bool,
    unearth_exile: bool,
    death_exile: bool,
    madness_redirected: bool,
    graveyard_exile: bool,
    noncast_entry_exile: bool,
) -> Zone {
    if enters_command {
        Zone::Command
    } else if unearth_exile
        && proposal.origin == Zone::Battlefield
        && proposal.destination != Zone::Exile
    {
        // CR 702.84a: if an unearthed permanent would leave the battlefield,
        // exile it instead of putting it anywhere else.
        Zone::Exile
    } else if (finality_exile || death_exile)
        && proposal.origin == Zone::Battlefield
        && proposal.destination == Zone::Graveyard
    {
        // CR 122.1h / CR 614.6: a permanent with a finality counter or an active
        // death-to-exile mark put into a graveyard from the battlefield is exiled instead.
        Zone::Exile
    } else if madness_redirected
        && proposal.origin == Zone::Hand
        && proposal.destination == Zone::Graveyard
    {
        // CR 702.35a: discarding a card with madness exiles it instead.
        Zone::Exile
    } else if graveyard_exile
        && proposal.origin != Zone::Graveyard
        && proposal.destination == Zone::Graveyard
    {
        // CR 614.6: battlefield graveyard-exile replacements (Rest in Peace,
        // Leyline of the Void, Dryad Militant, Anafenza, etc.).
        Zone::Exile
    } else if noncast_entry_exile
        && proposal.origin != Zone::Stack
        && proposal.destination == Zone::Battlefield
    {
        // CR 614.1c / CR 614.12: non-cast creature entry replacement (Containment Priest).
        Zone::Exile
    } else {
        proposal.destination
    }
}

fn matches_graveyard_exile_replacement(
    state: &State,
    catalog: &Catalog,
    before: &ZoneDeparture,
    proposal: &ZoneProposal,
) -> Result<bool, EventError> {
    use crate::game::artifacts::entry::{EntryRule, GraveyardExileScope};
    use crate::game::artifacts::{AbilityKind, CardType};
    use crate::game::layers::current_characteristics;
    use crate::game::state::ObjectKind;

    if proposal.destination != Zone::Graveyard || before.origin == Zone::Graveyard {
        return Ok(false);
    }

    let subject = state.object(proposal.object)?;
    let is_card = subject.kind.is_card();
    // This replaces a move to the grantee's graveyard from any other zone,
    // including the resolving spell itself. Tokens are not cards.
    if catalog.schema_version() >= 6 && is_card && state.graveyard_exile_this_turn(before.owner) {
        return Ok(true);
    }
    let is_card_or_token = matches!(subject.kind, ObjectKind::Card | ObjectKind::Token);
    let subject_definition_id = state
        .copied_token_form(proposal.object)
        .map_or(&subject.definition, |form| &form.definition);
    let subject_definition = catalog.card(subject_definition_id).ok_or(EventError::Invalid(
        "zone proposal object has no loaded definition",
    ))?;
    // CR 614.6 / CR 712.8 / CR 702.146a: `SelfFromAnywhere` applies to the
    // object itself from any non-graveyard origin (battlefield, stack, hand,
    // library, etc.) on its active face, unless phased out or face down on the
    // battlefield (CR 702.26b / CR 708.2a).
    if !(before.origin == Zone::Battlefield && (subject.phased_out || subject.face_down))
        && subject_definition.live_programs(subject).iter().any(|ability| {
            matches!(
                &ability.kind,
                AbilityKind::Entry {
                    rule: EntryRule::GraveyardExileReplacement {
                        scope: GraveyardExileScope::SelfFromAnywhere,
                    },
                }
            )
        })
    {
        return Ok(true);
    }
    let is_creature = if before.origin == Zone::Battlefield {
        current_characteristics(state, catalog, proposal.object)
            .map_err(EventError::Dependency)?
            .map_or_else(
                || subject_definition.has_type(CardType::Creature),
                |facts| facts.has_type(CardType::Creature),
            )
    } else {
        subject_definition.has_type(CardType::Creature)
    };
    let is_instant_or_sorcery = subject_definition.has_type(CardType::Instant)
        || subject_definition.has_type(CardType::Sorcery);

    for source in state.battlefield() {
        let reference = source.reference();
        // Do NOT skip `reference == proposal.object`: Rest in Peace and SourceDies
        // must exile themselves when moving from the battlefield to a graveyard.
        if source.phased_out || source.face_down {
            continue;
        }
        if !state.player(source.controller)?.in_game {
            continue;
        }
        let source_definition_id = state
            .copied_token_form(reference)
            .map_or(&source.definition, |form| &form.definition);
        let source_definition = catalog.card(source_definition_id).ok_or(EventError::Invalid(
            "graveyard exile replacement source has no loaded definition",
        ))?;
        for ability in source_definition.live_programs(source) {
            let AbilityKind::Entry {
                rule: EntryRule::GraveyardExileReplacement { scope },
            } = &ability.kind
            else {
                continue;
            };
            let matched = match scope {
                GraveyardExileScope::CardOrToken => is_card_or_token,
                GraveyardExileScope::OpponentCard => is_card && before.owner != source.controller,
                GraveyardExileScope::Permanent => before.origin == Zone::Battlefield,
                GraveyardExileScope::OpponentCreatureCard => {
                    is_card && is_creature && before.owner != source.controller
                }
                GraveyardExileScope::InstantOrSorceryCard => is_card && is_instant_or_sorcery,
                GraveyardExileScope::OpponentControlledCreature => {
                    before.origin == Zone::Battlefield
                        && is_creature
                        && before.controller != source.controller
                }
                GraveyardExileScope::SourceDies => {
                    reference == proposal.object && before.origin == Zone::Battlefield
                }
                GraveyardExileScope::SelfFromAnywhere => reference == proposal.object,
                GraveyardExileScope::DamagedBySelfThisTurn => {
                    before.origin == Zone::Battlefield
                        && is_creature
                        && state
                            .damage_pairs_this_turn
                            .contains(&(reference, proposal.object))
                }
                GraveyardExileScope::DamagedByEnchantedCreatureThisTurn => {
                    before.origin == Zone::Battlefield
                        && is_creature
                        && matches!(
                            source.attached_to,
                            Some(crate::game::state::AttachmentTarget::Object(dealer))
                                if state
                                    .damage_pairs_this_turn
                                    .contains(&(dealer, proposal.object))
                        )
                }
            };
            if matched {
                return Ok(true);
            }
        }
    }
    Ok(false)
}

#[cfg(test)]
fn matches_noncast_creature_entry_exile(
    state: &State, catalog: &Catalog, proposal: &ZoneProposal,
) -> Result<bool, EventError> {
    matches_noncast_entry_exile_for_form(state, catalog, proposal, false, false, false, false)
}

fn matches_noncast_entry_exile_for_form(
    state: &State,
    catalog: &Catalog,
    proposal: &ZoneProposal,
    face_down: bool,
    declared_back_land: bool,
    enchantment_return: bool,
    becomes_creature: bool,
) -> Result<bool, EventError> {
    use crate::game::artifacts::entry::EntryRule;
    use crate::game::artifacts::{AbilityKind, CardType};
    use crate::game::layers::current_characteristics;

    if proposal.destination != Zone::Battlefield || proposal.origin == Zone::Stack || enchantment_return {
        return Ok(false);
    }
    let subject = state.object(proposal.object)?;
    let is_card = subject.kind.is_card();
    let subject_definition_id = state
        .copied_token_form(proposal.object)
        .map_or(&subject.definition, |form| &form.definition);
    let subject_definition = catalog.card(subject_definition_id).ok_or(EventError::Invalid(
        "zone proposal object has no loaded definition",
    ))?;
    let is_creature = face_down || becomes_creature || if declared_back_land {
        subject_definition.secondary_face.as_ref().ok_or(EventError::Invalid(
            "declared land lost its prospective face",
        ))?.card_types.contains(&CardType::Creature)
    } else if proposal.origin == Zone::Battlefield {
        current_characteristics(state, catalog, proposal.object)
            .map_err(EventError::Dependency)?
            .map_or_else(
                || subject_definition.has_type(CardType::Creature),
                |facts| facts.has_type(CardType::Creature),
            )
    } else {
        subject_definition.has_type(CardType::Creature)
    };
    if !is_creature {
        return Ok(false);
    }
    for source in state.battlefield() {
        let reference = source.reference();
        if reference == proposal.object || source.phased_out || source.face_down {
            continue;
        }
        if !state.player(source.controller)?.in_game {
            continue;
        }
        let source_definition_id = state
            .copied_token_form(reference)
            .map_or(&source.definition, |form| &form.definition);
        let source_definition = catalog.card(source_definition_id).ok_or(EventError::Invalid(
            "noncast creature entry exile source has no loaded definition",
        ))?;
        for ability in source_definition.live_programs(source) {
            let AbilityKind::Entry {
                rule: EntryRule::NoncastCreatureEntryExile { nontoken_only },
            } = &ability.kind
            else {
                continue;
            };
            if !*nontoken_only || is_card {
                return Ok(true);
            }
        }
    }
    Ok(false)
}

impl ZoneBasis {
    fn capture(
        state: &State,
        catalog: &Catalog,
        proposals: &[ZoneProposal],
        options: &ZoneOptions,
        face_down: bool,
    ) -> Result<Self, EventError> {
        let apnap = apnap_order(state);
        let mut prior = Vec::with_capacity(proposals.len());
        let mut seen = BTreeSet::new();
        for proposal in proposals {
            let card = state.object(proposal.object)?;
            if card.owner != proposal.owner || card.zone != proposal.origin {
                return Err(EventError::Invalid("zone proposal origin or owner changed"));
            }
            if !apnap.contains(&card.owner) {
                return Err(EventError::Invalid(
                    "zone proposal owner is not in the game",
                ));
            }
            if proposal.origin == proposal.destination
                && !matches!(proposal.origin, Zone::Exile | Zone::Command)
            {
                return Err(EventError::Invalid(
                    "zone proposal does not change the object",
                ));
            }
            if !seen.insert(card.id) {
                return Err(EventError::Invalid("zone batch repeats an object"));
            }
            if let Some(controller) = proposal.controller {
                if !apnap.contains(&controller) {
                    return Err(EventError::Invalid(
                        "zone proposal controller is not in the game",
                    ));
                }
                if !matches!(proposal.destination, Zone::Battlefield | Zone::Stack)
                    && controller != card.owner
                {
                    return Err(EventError::Invalid("destination belongs to the owner"));
                }
            }
            if let Some(actor) = proposal.discard_actor {
                if !apnap.contains(&actor) {
                    return Err(EventError::Invalid(
                        "zone proposal discard actor is not in the game",
                    ));
                }
                if proposal.origin != Zone::Hand || proposal.destination != Zone::Graveyard {
                    return Err(EventError::Invalid(
                        "discard actor requires a hand-to-graveyard proposal",
                    ));
                }
            }
            if card.commander.is_some() && card.physical.is_none() {
                return Err(EventError::Invalid(
                    "commander movement requires a physical card",
                ));
            }
            if card.kind == crate::game::state::ObjectKind::Token
                && card.has_left_battlefield
                && proposal.destination != Zone::Outside
            {
                return Err(EventError::Invalid(
                    "a departed token cannot move to another zone",
                ));
            }
            // CR 704.5e still applies at the next SBA check. The only
            // immediate cast out of a ceasing zone is from the exact
            // fresh copy made by the resolving Cipher trigger (CR 707.12).
            if state.copied_token_form(proposal.object).is_some()
                && !matches!(proposal.origin, Zone::Battlefield | Zone::Stack)
                && proposal.destination != Zone::Outside
                && !(proposals.len() == 1
                    && options.cause.is_some_and(|creation|
                        *options == ZoneOptions { cause: Some(creation), ..Default::default() }
                            && crate::game::effects::cipher::authorizes_copy_cast_move(
                                state, catalog, proposal, creation,
                            )))
            {
                return Err(EventError::Invalid(
                    "a copy outside the battlefield or stack has ceased to exist",
                ));
            }
            prior.push(ZoneDeparture::from_card(card, proposal.discard_actor));
        }
        let mut entries = Vec::new();
        let mut land_sacrifice = None;
        let mut finality_exile = Vec::new();
        let mut unearth_exile = Vec::new();
        let mut death_exile = Vec::new();
        let mut death_library = Vec::new();
        let mut madness_redirects = Vec::new();
        let mut graveyard_exile = Vec::new();
        let mut self_shuffle = Vec::new();
        let mut noncast_entry_exile = Vec::new();
        let turn_seq = state.turn_sequence();
        for (proposal, before) in proposals.iter().zip(&prior) {
            // CR 122.1h: track battlefield->graveyard moves of permanents with finality counters.
            if proposal.is_finality_candidate() && state.has_finality_counter(proposal.object) {
                finality_exile.push(proposal.object);
            }
            // Unearth and reanimation both replace any non-exile battlefield departure.
            if proposal.origin == Zone::Battlefield
                && proposal.destination != Zone::Exile
                && (state.object(proposal.object).is_ok_and(|card| card.permanent_statuses().unearthed)
                    || super::has_leave_to_exile(state, proposal.object))
            {
                unearth_exile.push(proposal.object);
            }
            // CR 614.6: track battlefield->graveyard moves of incarnations with an active death-to-exile mark.
            if proposal.origin == Zone::Battlefield
                && proposal.destination == Zone::Graveyard
                && super::has_death_exile_mark(&state.death_exile_marks, proposal.object, turn_seq)
            {
                death_exile.push(proposal.object);
            }
            // CR 702.35a: capture validated madness discard-to-exile redirects.
            if let Some((_, redirect)) = redirect_madness_discard(catalog, before, *proposal)? {
                madness_redirects.push((proposal.object, redirect));
            }
            // CR 614.6: capture battlefield graveyard-exile replacements (including self).
            if proposal.destination == Zone::Graveyard
                && before.origin != Zone::Graveyard
                && matches_graveyard_exile_replacement(state, catalog, before, proposal)?
            {
                graveyard_exile.push(proposal.object);
            }
            if proposal.destination == Zone::Graveyard && catalog.schema_version() >= 6 {
                let subject = state.object(proposal.object)?;
                let definition = state.copied_token_form(proposal.object)
                    .map_or(&subject.definition, |form| &form.definition);
                if subject.kind.is_card() && !(subject.zone == Zone::Battlefield
                    && (subject.face_down || subject.phased_out))
                    && catalog.card(definition).is_some_and(|card| card.abilities.iter().any(|ability|
                        matches!(ability.kind, crate::game::artifacts::AbilityKind::Entry {
                            rule: crate::game::artifacts::EntryRule::SelfGraveyardShuffle,
                        })))
                {
                    if finality_exile.contains(&proposal.object) || unearth_exile.contains(&proposal.object)
                        || death_exile.contains(&proposal.object) || graveyard_exile.contains(&proposal.object)
                        || madness_redirects.iter().any(|(object, _)| *object == proposal.object)
                    {
                        return Err(EventError::Unsupported("competing graveyard shuffle replacements need an ordering choice"));
                    }
                    self_shuffle.push(proposal.object);
                }
            }
            if proposal.origin == Zone::Battlefield && proposal.destination == Zone::Graveyard
                && catalog.schema_version() >= 6
            {
                use crate::game::artifacts::{AbilityKind, EntryRule};
                use crate::game::state::LibraryPosition;
                let card = state.object(proposal.object)?;
                let definition = state.copied_token_form(proposal.object)
                    .map_or(&card.definition, |form| &form.definition);
                if !card.face_down && !card.phased_out
                    && let Some(bottom) = catalog.card(definition).and_then(|def| {
                        def.abilities.iter().find_map(|ability| match &ability.kind {
                            AbilityKind::Entry { rule: EntryRule::SelfDeathToLibrary { bottom } } => Some(*bottom),
                            _ => None,
                        })
                    })
                {
                    if finality_exile.contains(&proposal.object) || unearth_exile.contains(&proposal.object)
                        || death_exile.contains(&proposal.object) || graveyard_exile.contains(&proposal.object)
                        || self_shuffle.contains(&proposal.object)
                    {
                        return Err(EventError::Unsupported("competing death replacements require ordering"));
                    }
                    let position = if bottom { LibraryPosition::Bottom } else { LibraryPosition::Top };
                    if death_library.iter().any(|(other, p)| *p == position
                        && state.object(*other).is_ok_and(|prior| prior.owner == before.owner))
                    {
                        return Err(EventError::Unsupported("simultaneous library placement needs owner ordering"));
                    }
                    death_library.push((proposal.object, position));
                }
            }
            let declared_back_land = options.declared_back_land == Some(proposal.object);
            let enchantment_return = options.enchantment_return.is_some();
            // CR 614.1c / CR 614.12: exile non-cast entering creatures instead of entering.
            if proposal.destination == Zone::Battlefield
                && proposal.origin != Zone::Stack
                && matches_noncast_entry_exile_for_form(state, catalog, proposal, face_down, declared_back_land, enchantment_return,
                    options.reanimated_form == Some((proposal.object,
                        crate::game::artifacts::instruction::ReanimatedForm::FlyingSpiritCreature)))?
            {
                noncast_entry_exile.push(proposal.object);
                continue;
            }
            // The anonymous creature has no printed land sacrifice rule.
            // External entry replacements still apply to its masked characteristics.
            if !face_down && !enchantment_return && let Some(rule) = land_entry_sacrifice(state, catalog, proposal, before, declared_back_land)? {
                if proposals.len() != 1 || !options.enters_transformed.is_empty() {
                    return Err(EventError::Unsupported("simultaneous land sacrifice replacements require ordering"));
                }
                let failed = rule.candidates.is_empty();
                land_sacrifice = Some(rule);
                if failed { continue; }
            }
            let transformed = siege_spell_enters_transformed(state, catalog, proposal)
                || options.enters_transformed.contains(&proposal.object)
                || crate::game::effects::day_night::enters_on_night_face(state, catalog, &before.definition, face_down);
            if let Some(entry) = prepare_entry_plan_for_face(
                state,
                catalog,
                proposal,
                before,
                transformed,
                declared_back_land,
                options.counterless_stun_return.is_some(),
                options.distinct_land_entry == Some(proposal.object),
                options.throne_entry == Some(proposal.object),
                face_down,
                enchantment_return,
                options.fixed_entry_counter.and_then(|(subject, counter)|
                    (subject == proposal.object).then_some(counter)),
                options.reanimated_form.and_then(|(subject, form)|
                    (subject == proposal.object).then_some(form)),
            )? {
                if entry.extended {
                    entries.push(entry);
                }
            }
        }
        Ok(Self {
            prior,
            apnap,
            entries,
            land_sacrifice,
            finality_exile,
            unearth_exile,
            death_exile,
            death_library,
            madness_redirects,
            graveyard_exile,
            self_shuffle,
            noncast_entry_exile,
        })
    }

    fn next_choice(
        &self,
        proposals: &[ZoneProposal],
        accepted: &[DecisionReceipt],
    ) -> Result<Option<ZoneChoice>, EventError> {
        let mut reserved = BTreeMap::<SeatId, u32>::new();
        for receipt in accepted {
            if let (ZoneChoiceKind::EntryPayLife { amount }, ZoneSelection::PayLife) =
                (&receipt.choice.kind, &receipt.selected)
            {
                let paid = reserved.entry(receipt.choice.actor).or_default();
                *paid = paid
                    .checked_add(*amount)
                    .ok_or(EventError::Invalid("entry payment total overflow"))?;
            }
        }

        let mut all = Vec::new();
        for (index, (proposal, prior)) in proposals.iter().zip(&self.prior).enumerate() {
            let mut add = |actor, kind, rule, optional| {
                let choice = ZoneChoice {
                    actor,
                    object: proposal.object,
                    destination: proposal.destination,
                    kind,
                };
                if accepted.iter().any(|receipt| receipt.choice == choice) {
                    return;
                }
                all.push((
                    Candidate {
                        application: replacement_order::Application {
                            event: EventPath {
                                root: EventId(index as u64 + 1),
                                members: Vec::new(),
                            },
                            rule,
                        },
                        affected: actor,
                        class: ReplacementClass::Other,
                        optional,
                        shared_use: None,
                    },
                    choice,
                ));
            };
            if self.apnap.contains(&prior.owner)
                && requires_commander_zone_choice(prior,
                    if self.self_shuffle.contains(&proposal.object) || self.death_library.iter().any(|(object, _)| *object == proposal.object) { Zone::Library } else { proposal.destination })
            {
                add(
                    prior.owner,
                    ZoneChoiceKind::CommanderDestination,
                    RuleOccurrence::Intrinsic {
                        subject: prior.object,
                        rule: IntrinsicRule::CommanderDestination,
                    },
                    true,
                );
            }
            if let Some(rule) = &self.land_sacrifice
                && rule.source == proposal.object && !rule.candidates.is_empty()
            {
                add(rule.actor, ZoneChoiceKind::EntryLandSacrifice { candidates: rule.candidates.clone() },
                    RuleOccurrence::Artifact { provider: rule.source, ability: rule.ability.clone() }, false);
            }
            if let Some(entry) = self
                .entries
                .iter()
                .find(|entry| entry.subject == proposal.object)
            {
                let chosen_opponent = accepted.iter().find_map(|receipt| {
                    (receipt.choice.object == proposal.object
                        && matches!(receipt.choice.kind, ZoneChoiceKind::EntryOpponent { .. }))
                    .then_some(match receipt.selected {
                        ZoneSelection::ChooseOpponent { seat } => Some(seat),
                        _ => None,
                    })
                    .flatten()
                });
                let choices: Vec<_> = entry
                    .choices(reserved.get(&entry.controller).copied().unwrap_or(0))
                    .collect();
                let has_pending_opponent = choices.iter().any(|(_, kind)| {
                    matches!(kind, ZoneChoiceKind::EntryOpponent { .. })
                        && !accepted.iter().any(|receipt| {
                            receipt.choice.object == proposal.object
                                && receipt.choice.kind == *kind
                        })
                });
                for (ability, kind) in choices {
                    if let ZoneChoiceKind::EntryColor { colors } = &kind
                        && !ZoneChoiceKind::has_valid_entry_colors(colors)
                    {
                        return Err(EventError::Invalid(
                            "entry color choice must contain 1 to 5 distinct WUBRG colors",
                        ));
                    }
                    if let ZoneChoiceKind::EntryReadAhead { chapters } = &kind
                        && (chapters.is_empty()
                            || chapters[0] == 0
                            || chapters.windows(2).any(|pair| pair[0] >= pair[1]))
                    {
                        return Err(EventError::Invalid(
                            "read ahead chapters must be nonempty, positive, and strictly increasing",
                        ));
                    }
                    let actor = if matches!(kind, ZoneChoiceKind::EntryTribute { .. }) {
                        if let Some(opponent) = chosen_opponent {
                            opponent
                        } else if has_pending_opponent {
                            // Offer EntryOpponent first; EntryTribute routes strictly to chosen_opponent.
                            continue;
                        } else {
                            return Err(EventError::Invalid(
                                "tribute entry choice requires a chosen opponent",
                            ));
                        }
                    } else {
                        entry.controller
                    };
                    let optional = matches!(
                        kind,
                        ZoneChoiceKind::EntryPayLife { .. }
                            | ZoneChoiceKind::RevealFromHand { .. }
                            | ZoneChoiceKind::EntryOptionalCounters { .. }
                            | ZoneChoiceKind::EntryTribute { .. }
                    );
                    let provider = match &kind {
                        ZoneChoiceKind::EntryRiot { provider: Some(source), .. } => *source,
                        _ => entry.subject,
                    };
                    add(
                        actor,
                        kind,
                        RuleOccurrence::Artifact {
                            provider,
                            ability: ability.clone(),
                        },
                        optional,
                    );
                }
            }
        }
        if all.is_empty() {
            return Ok(None);
        }
        let applications = all.iter().map(|(candidate, _)| candidate.clone());
        let Some(offer) =
            replacement_order::next_offer(applications, &self.apnap, &BTreeSet::new())?
        else {
            return Ok(None);
        };
        let application = &offer
            .choices
            .first()
            .ok_or(EventError::Invalid("zone replacement has no choice"))?
            .application;
        all.iter()
            .find_map(|(candidate, choice)| {
                (&candidate.application == application).then(|| choice.clone())
            })
            .map(Some)
            .ok_or(EventError::Invalid(
                "zone replacement lost its exact occurrence",
            ))
    }

    fn verify_prefix(
        &self,
        proposals: &[ZoneProposal],
        accepted: &[DecisionReceipt],
    ) -> Result<(), EventError> {
        for (index, receipt) in accepted.iter().enumerate() {
            if self.next_choice(proposals, &accepted[..index])?.as_ref() != Some(&receipt.choice)
                || !receipt.choice.kind.accepts(&receipt.selected)
            {
                return Err(EventError::Invalid(
                    "zone replacement choice prefix diverged",
                ));
            }
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct DecisionReceipt {
    choice: ZoneChoice,
    selected: ZoneSelection,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneContinuation {
    proposals: Vec<ZoneProposal>,
    basis: ZoneBasis,
    #[serde(default, skip_serializing_if = "ZoneOptions::is_empty")]
    options: ZoneOptions,
    accepted: Vec<DecisionReceipt>,
    choice: ZoneChoice,
}

impl ZoneContinuation {
    pub fn choice(&self) -> &ZoneChoice {
        &self.choice
    }

    pub fn proposals(&self) -> &[ZoneProposal] {
        &self.proposals
    }

    pub fn options(&self) -> &ZoneOptions {
        &self.options
    }

    #[allow(dead_code)]
    pub fn is_commander_choice(&self) -> bool {
        self.choice.kind.is_commander()
    }
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneOptions {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) attacking_hand_entry: Option<AttackingHandEntry>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub enters_tapped: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub enters_transformed: Vec<ObjectRef>,
    /// Exact death event authorizing a single enchantment-form return.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub enchantment_return: Option<EventId>,
    /// The exact exiled modal land played using its printed back face.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub declared_back_land: Option<ObjectRef>,
    /// Committed death of the exact counterless incarnation being returned.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub counterless_stun_return: Option<EventId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub distinct_land_entry: Option<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub throne_entry: Option<ObjectRef>,
    /// One counter placement bound to its exact returning incarnation.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub fixed_entry_counter: Option<(ObjectRef, crate::game::artifacts::instruction::LinkedEntryCounter)>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub reanimated_form: Option<(ObjectRef, crate::game::artifacts::instruction::ReanimatedForm)>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub entry_counters: Vec<ConditionalEntryCounter>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub library_positions: Vec<LibraryPlacement>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub cause: Option<EventId>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub milled: bool,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct AttackingHandEntry {
    pub previous:ObjectRef,
    pub actor:SeatId,
    pub combat:EventId,
    pub aim:crate::game::combat::AttackRecipient,
    pub receipt:EventId,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LibraryPlacement {
    pub object: ObjectRef,
    pub position: crate::game::state::LibraryPosition,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ConditionalEntryCounter {
    pub object: ObjectRef,
    pub kind: crate::game::artifacts::CounterKind,
    pub count: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub required_type: Option<crate::game::artifacts::CardType>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub required_subtype: Option<String>,
}

fn is_proposed_battlefield_entry(proposals: &[ZoneProposal], object: ObjectRef) -> bool {
    proposals.iter().any(|proposal| {
        proposal.object == object
            && proposal.origin != Zone::Battlefield
            && proposal.destination == Zone::Battlefield
    })
}

impl ZoneOptions {
    fn is_empty(&self) -> bool {
        self.attacking_hand_entry.is_none()
            && self.enters_tapped.is_empty()
            && self.enters_transformed.is_empty()
            && self.enchantment_return.is_none()
            && self.declared_back_land.is_none()
            && self.counterless_stun_return.is_none()
            && self.distinct_land_entry.is_none()
            && self.throne_entry.is_none()
            && self.fixed_entry_counter.is_none()
            && self.reanimated_form.is_none()
            && self.cause.is_none()
            && self.entry_counters.is_empty()
            && self.library_positions.is_empty()
            && !self.milled
    }

    fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: &[ZoneProposal],
    ) -> Result<(), EventError> {
        if let Some(request)=self.attacking_hand_entry {
            let valid=catalog.schema_version()==6
                && matches!(proposals,[proposal] if proposal.object==request.previous
                    && proposal.origin==Zone::Hand && proposal.destination==Zone::Battlefield)
                && self.enters_tapped==[request.previous]
                && super::event_at(state,request.receipt).is_some_and(|row| row.cause==self.cause
                    && matches!(row.kind,super::EventKind::Scheduler(
                        crate::game::scheduler::SchedulerEvent::EnteringAttackChosen {actor,object,combat,aim,..})
                        if (actor,object,combat,aim)==(request.actor,request.previous,request.combat,request.aim)));
            if !valid {return Err(EventError::Invalid("attacking hand entry lost its exact choice and proposal"));}
        }
        if let Some(death) = self.enchantment_return {
            let valid = catalog.schema_version() >= 6
                && matches!(proposals, [proposal] if proposal.origin == Zone::Graveyard
                    && proposal.destination == Zone::Battlefield
                    && proposal.controller == Some(proposal.owner)
                    && super::enchantment_return_authorized(state, catalog, self.cause, death, proposal.object))
                && self.enters_tapped.is_empty() && self.enters_transformed.is_empty()
                && self.declared_back_land.is_none() && self.counterless_stun_return.is_none()
                && self.distinct_land_entry.is_none() && self.throne_entry.is_none()
                && self.fixed_entry_counter.is_none() && self.entry_counters.is_empty()
                && self.library_positions.is_empty() && !self.milled;
            if !valid {
                return Err(EventError::Invalid("enchantment return needs its authorized death and graveyard object"));
            }
        }
        if let Some(source) = self.declared_back_land {
            let valid = catalog.schema_version() >= 6
                && matches!(proposals, [proposal] if proposal.object == source
                    && proposal.origin == Zone::Exile && proposal.destination == Zone::Battlefield
                    && proposal.controller == Some(proposal.owner))
                && self.cause.and_then(|id| super::event_at(state, id)).is_some_and(|event| {
                    matches!(&event.kind, EventKind::FaceUpExiled { actor, contents, .. }
                        if proposals[0].controller == Some(*actor)
                            && contents.iter().any(|face| face.object == source))
                })
                && self.enters_transformed.is_empty()
                && self.counterless_stun_return.is_none() && self.distinct_land_entry.is_none()
                && self.throne_entry.is_none() && self.fixed_entry_counter.is_none()
                && self.entry_counters.is_empty() && self.library_positions.is_empty() && !self.milled
                && state.object(source).is_ok_and(|card| {
                    card.physical.is_some() && !card.face_down && !card.phased_out
                        && catalog.card(&card.definition).is_some_and(|definition| {
                            definition.layout == crate::game::artifacts::CardLayout::ModalDfc
                                && definition.secondary_face.as_ref().is_some_and(|face| {
                                    face.card_types.contains(&crate::game::artifacts::CardType::Land)
                                        && face.aura_enchant.is_none()
                                })
                        })
                });
            if !valid {
                return Err(EventError::Invalid("declared back land needs its exact exiled modal land proposal"));
            }
        }
        if self.throne_entry.is_some() {
            crate::game::effects::throne::validate_entry_option(state, catalog, self, proposals)
                .map_err(EventError::Dependency)?;
        }
        if self.counterless_stun_return.is_some() && self.distinct_land_entry.is_some() {
            return Err(EventError::Invalid("conflicting entry counter origins"));
        }
        if let Some(event) = self.counterless_stun_return {
            let [proposal] = proposals else {
                return Err(EventError::Invalid("stun return needs one exact proposal"));
            };
            let Some(EventKind::ZoneChanged {
                origin: Zone::Battlefield, from: Some(prior), destination: Zone::Graveyard,
                to: Some(arrival), ..
            }) = super::event_at(state, event).map(|row| &row.kind) else {
                return Err(EventError::Invalid("stun return lost its committed death"));
            };
            let receipt = super::departure(state, *prior)
                .ok_or(EventError::Invalid("stun return lacks a departure receipt"))?;
            if catalog.schema_version() < 6 || proposal.object != *arrival
                || proposal.origin != Zone::Graveyard || proposal.destination != Zone::Battlefield
                || proposal.controller != Some(proposal.owner) || proposal.owner != receipt.before.owner
                || receipt.event != event || receipt.arrival != *arrival
                || !receipt.left_battlefield_to_graveyard() || !receipt.before.is_physical_card()
                || !receipt.counters_before().is_some_and(|map| map.values().all(|&n| n == 0))
                || self.enters_tapped.as_slice() != [*arrival] || !self.enters_transformed.is_empty()
                || !self.entry_counters.is_empty() || !self.library_positions.is_empty() || self.milled
            {
                return Err(EventError::Invalid("stun return differs from the counterless death"));
            }
        }
        if let Some(object) = self.distinct_land_entry {
            let Some(top) = crate::game::scheduler::stack(state).last() else {
                return Err(EventError::Invalid("distinct-land entry lacks an activation"));
            };
            if catalog.schema_version() < 6 || !self.enters_tapped.is_empty()
                || !self.enters_transformed.is_empty() || !self.entry_counters.is_empty()
                || top.object.kind != crate::game::scheduler::StackKind::ActivatedAbility
                || !top.targets_checked || top.instruction != 0
                || !matches!(proposals, [p] if p.object == object && p.origin == Zone::Hand
                    && p.destination == Zone::Battlefield && p.controller == Some(top.object.controller)
                    && p.owner == top.object.controller)
                || !top.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
                    .is_some_and(|ability| matches!(ability.instructions.as_slice(), [
                        crate::game::artifacts::Operation::SelectFromHand {
                            instruction: crate::game::artifacts::HandSelection::PutCreatureOrSpacecraftWithLandCounters
                        }
                    ]))
            {
                return Err(EventError::Invalid("distinct-land counters lack their exact hand entry"));
            }
        }
        if let Some((object, counter)) = self.fixed_entry_counter
            && (catalog.schema_version() < 6 || counter.count == 0
                || self.cause.is_none()
                || self.counterless_stun_return.is_some() || self.distinct_land_entry.is_some()
                || self.throne_entry.is_some() || !self.entry_counters.is_empty()
                || !matches!(proposals, [proposal] if proposal.object == object
                    && proposal.origin == Zone::Graveyard && proposal.destination == Zone::Battlefield))
        {
            return Err(EventError::Invalid("fixed return counter requires its exact sourced battlefield arrival"));
        }
        if let Some((subject, _)) = self.reanimated_form
            && (catalog.schema_version() != 6 || self.enters_transformed.contains(&subject)
                || self.declared_back_land.is_some() || self.counterless_stun_return.is_some()
                || self.distinct_land_entry.is_some() || self.throne_entry.is_some()
                || self.fixed_entry_counter.is_some()
                || !matches!(proposals, [proposal] if proposal.object == subject
                    && proposal.origin == Zone::Graveyard && proposal.destination == Zone::Battlefield))
        {
            return Err(EventError::Invalid("reanimation form requires its exact public graveyard entry"));
        }
        let mut conditional = BTreeSet::new();
        if !self.entry_counters.is_empty()
            && (catalog.schema_version() < 5
                || self.entry_counters.iter().any(|counter| {
                    counter.count == 0
                        || !conditional.insert(counter.object)
                        || !is_proposed_battlefield_entry(proposals, counter.object)
                        || counter.required_subtype.as_deref().is_some_and(|subtype|
                            catalog.schema_version() < 6
                                || crate::game::effects::CREATURE_SUBTYPES.binary_search(&subtype).is_err())
                }))
        {
            return Err(EventError::Invalid(
                "conditional counters require an exact proposed V5 entry",
            ));
        }
        if self
            .cause
            .is_some_and(|id| super::event_at(state, id).is_none())
        {
            return Err(EventError::Invalid("zone options lack a committed cause"));
        }
        if self.milled && proposals.iter().any(|proposal| proposal.origin != Zone::Library) {
            return Err(EventError::Invalid("milled zone options require library origin"));
        }
        let mut seen = BTreeSet::new();
        if self.enters_tapped.iter().any(|object| {
            !seen.insert(*object) || !is_proposed_battlefield_entry(proposals, *object)
        }) {
            return Err(EventError::Invalid(
                "tapped entry requires an exact proposed arrival",
            ));
        }
        let mut transformed = BTreeSet::new();
        if !self.enters_transformed.is_empty()
            && (catalog.schema_version() < 6
                || self.enters_transformed.iter().any(|object| {
                    !transformed.insert(*object)
                        || !is_proposed_battlefield_entry(proposals, *object)
                        || !state.object(*object).is_ok_and(|card| {
                            card.kind != crate::game::state::ObjectKind::Copy
                                && !card.face_down
                                && card.face_state() == crate::game::state::FaceState::Front
                                && catalog.card(&card.definition).is_some_and(|def| {
                                    def.layout == crate::game::artifacts::CardLayout::Transform
                                        && def.secondary_face.is_some()
                                })
                        })
                }))
        {
            return Err(EventError::Invalid(
                "transformed entry requires a distinct proposed V6 transforming DFC arrival",
            ));
        }
        let mut placed = BTreeSet::new();
        for placement in &self.library_positions {
            placement.position.validate().map_err(EventError::Invalid)?;
            if !placed.insert(placement.object)
                || !proposals.iter().any(|proposal| {
                    proposal.object == placement.object && proposal.destination == Zone::Library
                })
            {
                return Err(EventError::Invalid(
                    "library position requires a distinct proposed library move",
                ));
            }
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ZoneDraft {
    face_down: Option<crate::game::state::FaceDownForm>,
    sneak_entry: Option<crate::game::combat::PaidUnblockedDeparture>,
    cast_back: Option<ObjectRef>,
    effect_sacrifice: bool,
    proposals: Vec<ZoneProposal>,
    basis: ZoneBasis,
    options: ZoneOptions,
    accepted: Vec<DecisionReceipt>,
    resolved: ResolvedZoneMoves,
    entry_sacrifice: Option<ObjectRef>,
    kicked_entry: Option<EventId>,
    paid_entry_copy: Option<super::PaidEntryCopyReceipt>,
    source_sacrifice: bool,
    madness_cast: Option<EventId>,
    entry_paid_method: Option<super::subscriptions::EntryPaidMethod>,
    promised_gift: Option<(EventId, SeatId)>,
}

impl ZoneDraft {
    pub(crate) fn single_battlefield_arrival_controller(
        &self, source: ObjectRef, owner: SeatId,
    ) -> Option<SeatId> {
        let [movement] = self.resolved.movements() else { return None; };
        (movement.reference() == source && movement.destination() == Zone::Battlefield)
            .then(|| movement.controller().unwrap_or(owner))
    }

    /// Physical battlefield objects whose actual replacement-aware destination is exile.
    pub(crate) fn physical_battlefield_exile_departures(&self) -> impl Iterator<Item = ObjectRef> + '_ {
        self.resolved.movements().iter().zip(&self.basis.prior)
            .filter(|(movement, before)| before.origin == Zone::Battlefield
                && before.physical.is_some() && movement.destination() == Zone::Exile)
            .map(|(_, before)| before.object)
    }

    pub(crate) fn authorize_resolving_exile_cast(
        &mut self,
        state: &State,
        catalog: &Catalog,
        quote: &crate::game::scheduler::child_cast::ChildQuote,
    ) -> Result<(), EventError> {
        let [movement] = self.resolved.0.as_mut_slice() else {
            return Err(EventError::Invalid("Resolving exile cast requires one exact move"));
        };
        if movement.origin() != Zone::Exile
            || movement.destination() != Zone::Stack
            || self.cast_back != (quote.mana().face() == crate::game::state::FaceState::Back)
                .then_some(movement.reference())
            || !movement.controller().is_some_and(|actor| {
                quote.permits_foreign_exile_placement(state, catalog, movement.reference(), actor)
            })
        {
            return Err(EventError::Invalid(
                "Resolving cast changed its authorized exile departure",
            ));
        }
        movement.resolving_exile_cast = true;
        Ok(())
    }

    pub(crate) fn select_cast_face(
        &mut self,
        source: ObjectRef,
        face: crate::game::state::FaceState,
    ) -> Result<(), EventError> {
        if face == crate::game::state::FaceState::Front {
            return Ok(());
        }
        if !matches!(self.resolved.movements(), [move_]
            if move_.reference() == source && move_.destination() == Zone::Stack)
            || self.cast_back.replace(source).is_some()
        {
            return Err(EventError::Invalid("selected face needs the exact cast arrival"));
        }
        Ok(())
    }

    /// Re-derived after every replacement choice. This is an effect, not a paid cost.
    pub(crate) fn mark_source_sacrifice(
        &mut self, source: ObjectRef, controller: SeatId,
    ) -> Result<(), EventError> {
        if !matches!(self.proposals.as_slice(), [proposal] if proposal.object == source
            && proposal.origin == Zone::Battlefield && proposal.destination == Zone::Graveyard)
            || !matches!(self.basis.prior.as_slice(), [prior] if prior.object == source
                && prior.controller == controller)
        {
            return Err(EventError::Invalid("source sacrifice changed its controlled permanent"));
        }
        self.source_sacrifice = true;
        Ok(())
    }

    pub(crate) fn failed_land_destination(&self, source: ObjectRef) -> Option<Zone> {
        self.basis.land_sacrifice.as_ref().filter(|rule|
            rule.source == source && rule.candidates.is_empty()).map(|rule| rule.failure)
    }

    pub(crate) fn mark_opponent_sacrifices(
        &mut self, state: &State, actors: &[SeatId],
    ) -> Result<(),EventError> {
        if actors.len() != self.proposals.len() || actors.iter().collect::<BTreeSet<_>>().len() != actors.len() {
            return Err(EventError::Invalid("opponent sacrifice must bind one subject per nonpayer"));
        }
        for (proposal,actor) in self.proposals.iter().zip(actors) {
            if proposal.origin != Zone::Battlefield || proposal.destination != Zone::Graveyard
                || state.object(proposal.object)?.controller != *actor
            {
                return Err(EventError::Invalid("opponent sacrifice changed its controlled recipient"));
            }
        }
        self.effect_sacrifice = true;
        Ok(())
    }

    pub(crate) fn as_effect_sacrifice(mut self) -> Result<Self, EventError> {
        if self.proposals.is_empty() || !self.proposals.iter().all(|proposal|
            proposal.origin == Zone::Battlefield && proposal.destination == Zone::Graveyard)
        {
            return Err(EventError::Invalid("invalid effect sacrifice proposal"));
        }
        self.effect_sacrifice = true;
        Ok(self)
    }

    pub(crate) fn enters_battlefield(&self, object: ObjectRef) -> bool {
        self.resolved.movements().iter().any(|movement|
            movement.reference() == object && movement.destination() == Zone::Battlefield)
    }

    pub(super) fn is_single_hand_arrival(&self, object: ObjectRef) -> bool {
        matches!(self.resolved.movements(), [movement]
            if movement.reference() == object && movement.destination() == Zone::Hand)
    }

    pub(super) fn proposals(&self) -> &[ZoneProposal] {
        &self.proposals
    }

    pub(super) fn options(&self) -> &ZoneOptions {
        &self.options
    }

    #[allow(dead_code)]
    pub fn madness_redirect_for(&self, object: ObjectRef) -> Option<&MadnessRedirect> {
        self.basis
            .madness_redirects
            .iter()
            .find_map(|(subject, redirect)| (*subject == object).then_some(redirect))
    }

    #[allow(dead_code)]
    pub fn madness_redirects(&self) -> &[(ObjectRef, MadnessRedirect)] {
        &self.basis.madness_redirects
    }

    #[allow(dead_code)]
    pub fn finality_exile_objects(&self) -> &[ObjectRef] {
        &self.basis.finality_exile
    }

    #[allow(dead_code)]
    pub fn is_finality_exile(&self, object: ObjectRef) -> bool {
        self.basis.finality_exile.contains(&object)
    }

    #[allow(dead_code)]
    pub fn was_redirected_to_exile(&self, object: ObjectRef) -> bool {
        self.is_finality_exile(object) || self.madness_redirect_for(object).is_some()
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum ZoneProgress {
    Complete(ZoneDraft),
    Awaiting(ZoneContinuation),
}

/// An opaque rules approval for mutation, including sensitive commander moves.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ResolvedZoneMoves(Vec<ResolvedZoneMove>);

impl ResolvedZoneMoves {
    pub(crate) fn movements(&self) -> &[ResolvedZoneMove] {
        &self.0
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ResolvedZoneMove {
    proposal: ZoneProposal,
    commander: Option<CommanderDesignationId>,
    destination: Zone,
    library_position: crate::game::state::LibraryPosition,
    play_permission: Option<crate::game::state::ConsumedPlayPermission>,
    resolving_exile_cast: bool,
}

impl ResolvedZoneMove {
    pub(crate) fn reference(&self) -> ObjectRef {
        self.proposal.object
    }

    pub(crate) fn origin(&self) -> Zone {
        self.proposal.origin
    }

    pub(crate) fn owner(&self) -> SeatId {
        self.proposal.owner
    }

    pub(crate) fn commander(&self) -> Option<CommanderDesignationId> {
        self.commander
    }

    pub(crate) fn destination(&self) -> Zone {
        self.destination
    }

    #[allow(dead_code)]
    pub(crate) fn library_position(&self) -> crate::game::state::LibraryPosition {
        self.library_position
    }

    pub(crate) fn play_permission(&self) -> Option<&crate::game::state::ConsumedPlayPermission> {
        self.play_permission.as_ref()
    }

    pub(crate) fn is_resolving_exile_cast(&self) -> bool {
        self.resolving_exile_cast
    }

    pub(crate) fn controller(&self) -> Option<SeatId> {
        if self.proposal.destination == self.destination {
            self.proposal.controller
        } else {
            None
        }
    }
}

fn progress(
    proposals: Vec<ZoneProposal>,
    basis: ZoneBasis,
    options: ZoneOptions,
    accepted: Vec<DecisionReceipt>,
) -> Result<ZoneProgress, EventError> {
    if let Some(choice) = basis.next_choice(&proposals, &accepted)? {
        return Ok(ZoneProgress::Awaiting(ZoneContinuation {
            proposals,
            basis,
            options,
            accepted,
            choice,
        }));
    }
    let command: BTreeSet<_> = accepted
        .iter()
        .filter_map(|receipt| {
            (receipt.selected == ZoneSelection::Command).then_some(receipt.choice.object)
        })
        .collect();
    let resolved = ResolvedZoneMoves(
        proposals
            .iter()
            .zip(&basis.prior)
            .map(|(proposal, prior)| {
                let destination = resolve_zone_destination(
                    proposal,
                    command.contains(&proposal.object),
                    basis.finality_exile.contains(&proposal.object),
                    basis.unearth_exile.contains(&proposal.object),
                    basis.death_exile.contains(&proposal.object),
                    basis
                        .madness_redirects
                        .iter()
                        .any(|(subject, _)| *subject == proposal.object),
                    basis.graveyard_exile.contains(&proposal.object),
                    basis.noncast_entry_exile.contains(&proposal.object),
                );
                let destination = if destination == Zone::Graveyard
                    && basis.self_shuffle.contains(&proposal.object)
                {
                    Zone::Library
                } else {
                    destination
                };
                let destination = basis.land_sacrifice.as_ref()
                    .filter(|rule| rule.source == proposal.object && rule.candidates.is_empty())
                    .map_or(destination, |rule| rule.failure);
                let death_position = basis.death_library.iter()
                    .find(|(object, _)| *object == proposal.object)
                    .map(|(_, position)| *position)
                    .filter(|_| destination == Zone::Graveyard);
                let destination = if death_position.is_some() { Zone::Library } else { destination };
                let library_position = if let Some(position) = death_position {
                    position
                } else if destination == Zone::Library {
                    options
                        .library_positions
                        .iter()
                        .find(|placement| placement.object == proposal.object)
                        .map_or(crate::game::state::LibraryPosition::Top, |placement| {
                            placement.position
                        })
                } else {
                    crate::game::state::LibraryPosition::Top
                };
                ResolvedZoneMove {
                    commander: prior.commander,
                    proposal: *proposal,
                    destination,
                    library_position,
                    play_permission: None,
                    resolving_exile_cast: false,
                }
            })
            .collect(),
    );
    Ok(ZoneProgress::Complete(ZoneDraft {
        face_down: None,
        sneak_entry: None,
        cast_back: None,
        effect_sacrifice: false,
        proposals,
        basis,
        options,
        accepted,
        resolved,
        entry_sacrifice: None,
        kicked_entry: None,
        paid_entry_copy: None, madness_cast: None, entry_paid_method: None, promised_gift: None,
        source_sacrifice: false,
    }))
}

/// Capture actual departures and prospective entry choices without mutation.
pub fn prepare_zone_change(
    state: &State,
    catalog: &Catalog,
    proposals: Vec<ZoneProposal>,
) -> Result<ZoneProgress, EventError> {
    prepare_zone_with_options(state, catalog, proposals, ZoneOptions::default())
}

/// A replacement can redirect the card. Only an actual Manifest arrival
/// on the battlefield binds an ObjectManifested event.
pub(crate) struct FaceDownArrival {
    pub(crate) arrival: ZoneArrival,
    pub(crate) manifest_event: Option<EventId>,
}

/// The controller selected this exact occurrence from a private domain
/// or a verified library prefix. Only this internal draft carries the form.
pub(crate) fn enter_face_down(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    object: ObjectRef,
    form: crate::game::state::FaceDownForm,
    cause: Option<EventId>,
) -> Result<FaceDownArrival, EventError> {
    use crate::game::state::FaceDownForm;
    let proposal = ZoneProposal::for_object(state, object, Zone::Battlefield, Some(actor))?;
    if catalog.schema_version() < 6
        || proposal.owner != actor
        || !state.object(object)?.kind.is_card()
        || !matches!(
            (proposal.origin, form),
            (Zone::Library, FaceDownForm::Manifest | FaceDownForm::Cloak)
                | (Zone::Hand, FaceDownForm::Manifest)
        )
    {
        return Err(EventError::Invalid("invalid face-down entry scope"));
    }
    let options = ZoneOptions { cause, ..ZoneOptions::default() };
    options.validate(state, catalog, &[proposal])?;
    let basis = ZoneBasis::capture(state, catalog, &[proposal], &options, true)?;
    let ZoneProgress::Complete(mut draft) = progress(vec![proposal], basis, options, vec![])? else {
        return Err(EventError::Unsupported("face-down entry still requires a replacement choice"));
    };
    draft.face_down = Some(form);
    let [arrival]: [ZoneArrival; 1] = commit_zone_change(state, catalog, draft)?
        .try_into()
        .map_err(|_| EventError::Invalid("expected one face-down movement"))?;
    let manifest_event = if form == FaceDownForm::Manifest && arrival.destination == Zone::Battlefield {
        let event = super::emit_caused(
            state,
            arrival.event,
            EventKind::ObjectManifested { object: arrival.object, controller: actor },
        )?;
        state.bind_manifest_receipt(arrival.object, event)?;
        Some(event)
    } else {
        None
    };
    Ok(FaceDownArrival { arrival, manifest_event })
}

pub fn prepare_zone_with_options(
    state: &State,
    catalog: &Catalog,
    proposals: Vec<ZoneProposal>,
    options: ZoneOptions,
) -> Result<ZoneProgress, EventError> {
    options.validate(state, catalog, &proposals)?;
    let basis = ZoneBasis::capture(state, catalog, &proposals, &options, false)?;
    progress(proposals, basis, options, Vec::new())
}

pub fn validate_zone_continuation(
    state: &State,
    catalog: &Catalog,
    continuation: &ZoneContinuation,
) -> Result<(), EventError> {
    continuation
        .options
        .validate(state, catalog, &continuation.proposals)?;
    let basis = ZoneBasis::capture(state, catalog, &continuation.proposals, &continuation.options, false)?;
    if basis != continuation.basis {
        return Err(EventError::Invalid(
            "zone departure or entry facts changed during decision",
        ));
    }
    basis.verify_prefix(&continuation.proposals, &continuation.accepted)?;
    if basis.next_choice(&continuation.proposals, &continuation.accepted)?
        != Some(continuation.choice.clone())
    {
        return Err(EventError::Invalid(
            "zone continuation does not reproduce its offer",
        ));
    }
    Ok(())
}

pub fn resume_zone_change(
    state: &State,
    catalog: &Catalog,
    mut continuation: ZoneContinuation,
    selection: ZoneSelection,
) -> Result<ZoneProgress, EventError> {
    validate_zone_continuation(state, catalog, &continuation)?;
    if !continuation.choice.kind.accepts(&selection) {
        return Err(EventError::Invalid(
            "zone answer is outside the actual choice",
        ));
    }
    continuation.accepted.push(DecisionReceipt {
        choice: continuation.choice,
        selected: selection,
    });
    progress(
        continuation.proposals,
        continuation.basis,
        continuation.options,
        continuation.accepted,
    )
}

fn siege_spell_enters_transformed(state: &State, catalog: &Catalog, proposal: &ZoneProposal) -> bool {
    proposal.origin == Zone::Stack
        && proposal.destination == Zone::Battlefield
        && state.object(proposal.object).is_ok_and(|spell| {
            spell.face_state() == crate::game::state::FaceState::Back
                && catalog.card(&spell.definition)
                    .and_then(crate::game::effects::siege_defeat::back_spell).is_some()
        })
}

struct ZonePublication {
    from: Option<ObjectRef>,
    origin: Zone,
    destination: Zone,
    definition: CardId,
    observes_entry: bool,
    departing_controller: Option<SeatId>,
    blocking_before: Option<bool>,
    kicked_entry: Option<EventId>,
    paid_entry_copy: Option<super::PaidEntryCopyReceipt>,
    madness_cast: Option<EventId>,
    entry_paid_method: Option<super::subscriptions::EntryPaidMethod>,
    promised_gift: Option<(EventId, SeatId)>,
    unpaid_tribute_link: Option<String>,
    sacrificed: bool,
    milled: bool,
}

impl ZonePublication {
    fn plan(
        catalog: &Catalog,
        from: Option<ObjectRef>,
        origin: Zone,
        destination: Zone,
        definition: &str,
        observes_entry: bool,
    ) -> Result<Self, EventError> {
        if destination == Zone::Battlefield && catalog.card(definition).is_none() {
            return Err(EventError::Unsupported(
                "entered card has no native definition",
            ));
        }
        Ok(Self {
            from,
            origin,
            destination,
            definition: definition.into(),
            observes_entry,
            departing_controller: None,
            blocking_before: None,
            kicked_entry: None,
            paid_entry_copy: None, madness_cast: None, entry_paid_method: None, promised_gift: None,
            unpaid_tribute_link: None,
            sacrificed: false,
            milled: false,
        })
    }

    fn publish(
        self,
        state: &mut State,
        catalog: &Catalog,
        to: ObjectRef,
        before: Option<crate::game::layers::CharacteristicFacts>,
    ) -> Result<EventId, EventError> {
        self.publish_with_cause(state, catalog, to, before, None, None)
    }

    fn publish_with_cause(
        self,
        state: &mut State,
        catalog: &Catalog,
        to: ObjectRef,
        before: Option<crate::game::layers::CharacteristicFacts>,
        equipped: Option<bool>,
        cause: Option<EventId>,
    ) -> Result<EventId, EventError> {
        let arrived = state.object(to)?;
        if arrived.zone != self.destination
            || arrived.definition != self.definition
            || self.from.is_some_and(|previous| {
                previous.id != to.id || previous.incarnation.checked_add(1) != Some(to.incarnation)
            })
        {
            return Err(EventError::Invalid(
                "zone publication lost its committed arrival",
            ));
        }
        let entry = if self.destination == Zone::Battlefield && self.observes_entry {
            capture_entry(state, catalog, to)?
        } else {
            None
        };
        let mut controller_attachments = Vec::new();
        if catalog.schema_version() >= 6 && let Some(facts) = &entry {
            for &source in state.player(facts.controller)?.attachments() {
                let aura = state.object(source)?;
                if aura.zone == Zone::Battlefield && !aura.phased_out && !aura.face_down
                    && aura.attached_to == Some(crate::game::state::AttachmentTarget::Player(facts.controller))
                {
                    controller_attachments.push(source);
                }
            }
        }
        let participants = if super::has_event_time(state) {
            let controller = if self.origin == Zone::Battlefield {
                self.departing_controller.ok_or(EventError::Invalid(
                    "battlefield movement lacks its pre-commit controller",
                ))?
            } else {
                arrived.controller
            };
            Some(super::event_context::ZoneChangeParticipants { owner: arrived.owner, controller })
        } else {
            None
        };
        let is_token = arrived.kind == crate::game::state::ObjectKind::Token;
        let mana_value = if self.destination == Zone::Battlefield && arrived.face_down {
            Some(0)
        } else if self.destination == Zone::Battlefield {
            Some(
                catalog
                    .card(&self.definition)
                    .and_then(|card| card.mana_cost.as_ref())
                    .map_or(0, |cost| {
                        u32::from(cost.generic)
                            + cost
                                .colored
                                .iter()
                                .map(|&amount| u32::from(amount))
                                .sum::<u32>()
                    }),
            )
        } else {
            None
        };
        let commander = if catalog.schema_version() >= 5 && self.destination == Zone::Battlefield {
            arrived
                .commander
                .map(|designation| crate::game::combat::DeclaredCommander {
                    designation,
                    owner: arrived.owner,
                })
        } else {
            None
        };
        let entered_face_down = super::has_event_time(state) && entry.is_some() && arrived.face_down;
        let entered_tapped = (catalog.schema_version() == 6 && entry.is_some()
            && catalog.cards().any(|definition| definition.abilities.iter().chain(
                definition.secondary_face.iter().flat_map(|face| &face.abilities),
            ).any(|ability| ability.all_instruction_bodies().any(|body|
                body.contains(&crate::game::artifacts::Operation::UntapTappedEntrant)))))
            .then_some(arrived.tapped);
        let face_up_exile = self.destination == Zone::Exile
            && state.object(to).is_ok_and(|card| !card.face_down);
        let kind = EventKind::ZoneChanged {
            from: if public_object_zone(self.origin) {
                self.from
            } else {
                None
            },
            origin: self.origin,
            to: (public_object_zone(self.destination) || face_up_exile).then_some(to),
            destination: self.destination,
            entry,
            details: Some(super::ZoneDetails {
                mana_value,
                blocking_before: self.blocking_before,
                controller_attachments,
                kicked_entry: self.kicked_entry,
                paid_entry_copy: self.paid_entry_copy,
                madness_cast: self.madness_cast,
                entry_paid_method: self.entry_paid_method,
                promised_gift: self.promised_gift,
                unpaid_tribute_link: self.unpaid_tribute_link,
                commander,
                sacrificed: self.sacrificed && public_object_zone(self.origin),
                entered_face_down,
                entered_tapped,
                chosen_entry_type: (self.destination == Zone::Battlefield
                    && super::has_event_time(state)
                    && catalog.card(&self.definition).is_some_and(super::chosen_type::requires_receipt))
                    .then(|| state.chosen_creature_type(to).map(str::to_owned)).flatten(),
                milled: self.milled
                    && self.origin == Zone::Library
                    && self.destination == Zone::Graveyard,
                ..super::ZoneDetails::departure(participants, before, is_token, equipped)
            }),
        };
        let event = if let Some(cause) = cause {
            super::emit_caused(state, cause, kind)?
        } else {
            emit(state, kind)?
        };
        Ok(event)
    }
}

impl EventKind {
    /// Match a committed payment to the announced object even when its old zone
    /// was private. A private departure never discloses an object reference.
    pub(crate) fn matches_cast_arrival(
        &self,
        origin: Zone,
        announced: ObjectRef,
        spell: ObjectRef,
    ) -> bool {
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
                && *from == public_object_zone(origin).then_some(announced))
    }
}

fn public_object_zone(zone: Zone) -> bool {
    // Exile can contain face-down objects. The shared journal has no
    // explicit reveal receipt for those incarnations yet.
    matches!(
        zone,
        Zone::Battlefield | Zone::Graveyard | Zone::Stack | Zone::Command
    )
}

fn reserve_publications(state: &State, publications: &[ZonePublication]) -> Result<(), EventError> {
    super::history::reserve_event_ids(state, publications.len(), "event ID exhausted")
}

/// Commit every final move before publishing the simultaneous batch in its
/// original occurrence order. For Library the represented insertion is top.
/// A shuffle, ordered partition or bottom insertion remains producer-owned.
pub fn commit_zone_change(
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
) -> Result<Vec<ZoneArrival>, EventError> {
    commit_zone_change_with_demands(state, catalog, draft, BTreeMap::new())
}

pub(crate) fn commit_permitted_zone_change(
    state: &mut State,
    catalog: &Catalog,
    mut draft: ZoneDraft,
    permission: crate::game::state::ConsumedPlayPermission,
) -> Result<Vec<ZoneArrival>, EventError> {
    let [movement] = draft.resolved.0.as_mut_slice() else {
        return Err(EventError::Invalid("a play grant binds one actual arrival"));
    };
    if movement.origin() != Zone::Exile
        || !matches!(movement.destination(), Zone::Stack | Zone::Battlefield)
        || movement.reference() != permission.object()
        || movement.controller() != Some(permission.actor())
        || super::event_at(state, permission.cause()).is_none()
        || !state.valid_play_permission_departure(&permission)
    {
        return Err(EventError::Invalid(
            "play grant does not bind this exile departure",
        ));
    }
    let original = permission.object();
    movement.play_permission = Some(permission);
    commit_zone_change_with_demands(
        state,
        catalog,
        draft,
        BTreeMap::from([(original, DepartureDemand::default())]),
    )
}

pub(crate) fn validate_permitted_zone_arrival(
    state: &State,
    permission: &crate::game::state::ConsumedPlayPermission,
    arrival: EventId,
    successor: ObjectRef,
) -> Result<(), EventError> {
    if !state.play_permission_consumed(permission) {
        return Err(EventError::Invalid(
            "played exile permission is not an actual spent grant",
        ));
    }
    let departure = super::departure(state, permission.object()).ok_or(EventError::Invalid(
        "spent grant lacks its exact original exile departure",
    ))?;
    let occurred = super::event_at(state, arrival).ok_or(EventError::Invalid(
        "spent grant lacks its actual arrival event",
    ))?;
    let card = state.object(successor)?;
    let parent = occurred.cause.and_then(|id| super::event_at(state, id));
    let child_of_grant = occurred.cause == Some(permission.cause())
        || parent.is_some_and(|row| row.cause == Some(permission.cause())
            && matches!(&row.kind, EventKind::EntryLifePaid {seat,..} if *seat == permission.actor()));
    if departure.before.origin != Zone::Exile
        || departure.event != arrival
        || departure.arrival != successor
        || card.controller != permission.actor()
        || card.zone != departure.destination
        || !child_of_grant
        || !matches!(&occurred.kind,
            EventKind::ZoneChanged {origin:Zone::Exile, destination:Zone::Stack | Zone::Battlefield, to:Some(target),..}
                if *target == successor)
    {
        return Err(EventError::Invalid(
            "spent grant does not match the committed exact arrival",
        ));
    }
    Ok(())
}

fn departure_requests(demands: BTreeMap<ObjectRef, DepartureDemand>) -> DepartureRequests {
    demands
        .into_iter()
        .map(|(object, demand)| (object, (DepartureCause::Move, demand)))
        .collect()
}

/// Capture the exact demanded prior operands of the same ordinary ZoneDraft
/// immediately before its resolved batch mutates the active state.
pub fn commit_zone_change_with_demands(
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
    demands: BTreeMap<ObjectRef, DepartureDemand>,
) -> Result<Vec<ZoneArrival>, EventError> {
    let requests = departure_requests(demands);
    commit_zone_change_inner(
        state,
        catalog,
        draft,
        requests,
        None,
        super::EntryRequirement::Normal,
    )
}

/// A resolving effect can sacrifice permanents without paying a cost.
/// Preserve the sacrifice on the publication even when replacement changes
/// the destination of the original battlefield-to-graveyard proposal.
pub(crate) fn commit_effect_sacrifices(
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
    demands: BTreeMap<ObjectRef, DepartureDemand>,
) -> Result<Vec<ZoneArrival>, EventError> {
    if draft.proposals.is_empty() || demands.len() != draft.proposals.len()
        || draft.proposals.iter().any(|proposal| {
            proposal.origin != Zone::Battlefield || proposal.destination != Zone::Graveyard
                || !demands.contains_key(&proposal.object)
        })
    {
        return Err(EventError::Invalid("sacrifice batch lacks exact permanent proposals"));
    }
    commit_zone_transaction(
        state, catalog, draft, departure_requests(demands), None,
        super::EntryRequirement::Normal, true, |_| Ok(()),
    )
}

fn commit_zone_change_inner(
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
    requests: DepartureRequests,
    attachment: Option<(&AuraEnchant, PreparedAuraAttachment)>,
    entry_requirement: super::EntryRequirement,
) -> Result<Vec<ZoneArrival>, EventError> {
    commit_zone_transaction(
        state,
        catalog,
        draft,
        requests,
        attachment,
        entry_requirement,
        false,
        |_| Ok(()),
    )
}

#[allow(dead_code)]
pub(super) fn commit_zone_change_before_publication(
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
    together: impl FnOnce(&mut State) -> Result<(), EventError>,
) -> Result<Vec<ZoneArrival>, EventError> {
    commit_zone_change_before_publication_with_demands(
        state,
        catalog,
        draft,
        BTreeMap::new(),
        together,
    )
}

pub(super) fn commit_zone_change_before_publication_with_demands(
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
    demands: BTreeMap<ObjectRef, DepartureDemand>,
    together: impl FnOnce(&mut State) -> Result<(), EventError>,
) -> Result<Vec<ZoneArrival>, EventError> {
    let requests = departure_requests(demands);
    commit_zone_transaction(
        state,
        catalog,
        draft,
        requests,
        None,
        super::EntryRequirement::Normal,
        false,
        together,
    )
}

fn build_entry_counter_updates(
    state: &State,
    object: ObjectRef,
    placed: &[super::entry_precommit::EntryCounters],
) -> Result<Vec<super::CounterAmountUpdate>, EventError> {
    let card = state.object(object)?;
    let mut updates = Vec::with_capacity(placed.len());
    for counters in placed {
        let before = card
            .counters
            .get(super::counter_name(counters.kind))
            .copied()
            .unwrap_or(0);
        let after = before
            .checked_add(counters.amount)
            .ok_or(EventError::Invalid("entry counter count overflow"))?;
        updates.push(super::CounterAmountUpdate {
            object,
            counter: counters.kind,
            before,
            after,
        });
    }
    Ok(updates)
}

#[derive(Clone, Copy, Debug, Default)]
struct DiesObserverDemands {
    effective: bool,
    counters: bool,
    modified: bool,
    damage_source: bool,
    attacking: bool,
}

fn dies_observer_demands(
    state: &State,
    catalog: &Catalog,
) -> Result<DiesObserverDemands, EventError> {
    let mut demands = DiesObserverDemands::default();
    if catalog.schema_version() < 6 {
        return Ok(demands);
    }
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    for seat in state.live_seats() {
        for zone in [Zone::Battlefield, Zone::Graveyard] {
            for &id in state.objects_in(seat, zone) {
                let card = state
                    .card(id)
                    .ok_or(EventError::Invalid("dies observer roster is stale"))?;
                if !state.player(card.controller)?.in_game || card.face_down || card.phased_out {
                    continue;
                }
                let Some((_definition, programs)) = (if zone == Zone::Graveyard {
                    if state.synthetic_token_form(card.reference()).is_some() {
                        None
                    } else {
                        catalog
                            .card(&card.definition)
                            .map(|def| (def, crate::game::artifacts::LiveAbilityPrograms::single(&def.abilities)))
                    }
                } else {
                    super::occurrences::source_programs(&read, catalog, card)?
                }) else {
                    continue;
                };
                for ability in programs {
                    use crate::game::artifacts::{AbilityKind, Operation, TriggerEvent};
                    use crate::game::artifacts::quantity::{
                        AmountExpr, BoundAmountRef, ObjectRead, PaidObjectCharacteristic,
                    };
                    use crate::game::events::{Cardinality, SourceRoster, Timing, ZoneTiming};

                    if let AbilityKind::Triggered { event } = &ability.kind
                        && zone == Zone::Battlefield
                        && matches!(&ability.instructions[..], [Operation::DamageFromOccurrence {
                            amount: AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
                                characteristic: PaidObjectCharacteristic::Power,
                                read: ObjectRead::CurrentOrDeparture,
                            }), ..
                        }])
                        && (matches!(event, TriggerEvent::DiesObserverFiltered {
                            source: SourceRoster::Battlefield, ..
                        }) || (!event.subscriptions().is_empty() && event.subscriptions().iter().all(|sub| {
                            sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
                                && matches!(sub.timing, Timing::Zone { transition: ZoneTiming::Dies, .. }
                                    | Timing::ZoneFiltered { transition: ZoneTiming::Dies, .. })
                        })))
                    {
                        // Before discovery there is no waiting or stacked trigger
                        // yet. Preserve the dying creature's own source traits.
                        demands.effective = true;
                        demands.damage_source = true;
                    }
                    if let AbilityKind::Triggered {
                        event: TriggerEvent::DiesObserverFiltered {
                            source: roster,
                            filter,
                            ..
                        },
                    } = &ability.kind
                        && roster.zone() == zone
                    {
                        demands.effective = true;
                        if filter.required_counter.is_some() || filter.min_counter_kinds.is_some() {
                            demands.counters = true;
                        }
                        if filter.require_modified {
                            demands.modified = true;
                        }
                    }
                    if zone == Zone::Battlefield && crate::game::effects::is_reflexive_own_death_power(ability) {
                        demands.effective = true;
                        demands.damage_source = true;
                    }
                    if zone == Zone::Battlefield
                        && matches!(ability.instructions.as_slice(),
                            [Operation::DrawIfAnotherCreatureDiedAttacking { .. }])
                    {
                        demands.effective = true;
                        demands.damage_source = true;
                        demands.attacking = true;
                    }
                    if zone == Zone::Battlefield && matches!(&ability.kind, AbilityKind::Triggered { event }
                        if event.subscriptions().iter().any(|sub|
                            matches!(sub.timing, super::Timing::OwnedAttackingSubtypeDeath { .. })))
                    {
                        demands.effective = true;
                        demands.attacking = true;
                    }
                    if demands.effective && demands.counters && demands.modified && demands.damage_source && demands.attacking {
                        return Ok(demands);
                    }
                }
            }
        }
    }
    Ok(demands)
}

fn commit_zone_transaction(
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
    mut requests: DepartureRequests,
    attachment: Option<(&AuraEnchant, PreparedAuraAttachment)>,
    entry_requirement: super::EntryRequirement,
    effect_sacrifice: bool,
    together: impl FnOnce(&mut State) -> Result<(), EventError>,
) -> Result<Vec<ZoneArrival>, EventError> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("events.zone_commit");
    if ZoneBasis::capture(
        state, catalog, &draft.proposals, &draft.options, draft.face_down.is_some(),
    )? != draft.basis {
        return Err(EventError::Invalid("zone draft is stale"));
    }
    let mut draft = draft;
    // A replaced mill stays in its library. Do not manufacture a departure,
    // incarnation increment or mill trigger for an unchanged zone.
    let mut shuffle_cards: BTreeMap<SeatId, Vec<ObjectRef>> = BTreeMap::new();
    if !draft.basis.self_shuffle.is_empty() {
        for index in (0..draft.resolved.0.len()).rev() {
            let movement = &draft.resolved.0[index];
            if movement.origin() == Zone::Library && movement.destination() == Zone::Library
                && draft.basis.self_shuffle.contains(&movement.reference())
            {
                if requests.contains_key(&movement.reference()) {
                    return Err(EventError::Unsupported("replaced mill cannot supply a departure receipt"));
                }
                shuffle_cards.entry(movement.owner()).or_default().push(movement.reference());
                draft.resolved.0.remove(index);
                draft.basis.prior.remove(index);
            }
        }
        for cards in shuffle_cards.values_mut() {
            cards.reverse();
        }
    }
    let bestowed_entry = attachment.is_some_and(|(_, prepared)|
        state.object(prepared.source).is_ok_and(|card| card.is_bestowed()));
    if let Some((enchant, prepared)) = attachment {
        let [movement] = draft.resolved.movements() else {
            return Err(EventError::Invalid(
                "Aura attachment is sealed for one actual arrival",
            ));
        };
        let [before] = draft.basis.prior.as_slice() else {
            return Err(EventError::Invalid(
                "Aura attachment has no exact prior object",
            ));
        };
        let controller = movement
            .controller()
            .unwrap_or(if before.origin == Zone::Stack {
                before.controller
            } else {
                before.owner
            });
        if before.object != prepared.source
            || before.origin != prepared.origin
            || prepared.controller != controller
            || movement.destination() != Zone::Battlefield
            || !state.object(before.object).is_ok_and(|source|
                catalog.card(&before.definition).and_then(|card| card.live_aura_enchant(source)) == Some(enchant)
                || crate::game::attachments::bestowed_enchant(catalog, source).as_ref() == Some(enchant))
        {
            return Err(EventError::Invalid(
                "Aura attachment does not bind this zone transition",
            ));
        }
        validate_prepared_aura_attachment(state, catalog, enchant, &prepared)
            .map_err(EventError::Dependency)?;
    }

    if let Some(rule) = &draft.basis.land_sacrifice && !rule.candidates.is_empty() {
        let selected = draft.accepted.iter().find_map(|receipt| {
            match receipt.selected {
                ZoneSelection::SacrificeLand { object }
                    if receipt.choice.actor == rule.actor && receipt.choice.object == rule.source
                        && rule.candidates.contains(&object) => Some(object),
                _ => None,
            }
        }).ok_or(EventError::Invalid("required land sacrifice was not selected"))?;
        // The sacrifice precedes entry. Publish a genuine sacrifice rather than
        // treating the land as an ordinary zone move or a spell cost.
        let sacrifice = ZoneProposal::for_object(state, selected, Zone::Graveyard, None)?;
        let ZoneProgress::Complete(mut ready) = prepare_zone_change(state, catalog, vec![sacrifice])?
        else { return Err(EventError::Unsupported("sacrificed land needs a nested replacement choice")) };
        ready.entry_sacrifice = Some(selected);
        commit_zone_change(state, catalog, ready)?;
    }
    let mut entries = Vec::with_capacity(draft.basis.prior.len());
    let mut publications = Vec::with_capacity(draft.basis.prior.len());
    for (movement, before) in draft.resolved.movements().iter().zip(&draft.basis.prior) {
        let destination = movement.destination();
        let proposal = ZoneProposal { destination, ..movement.proposal };
        let enters_transformed = siege_spell_enters_transformed(state, catalog, &proposal)
            || draft.options.enters_transformed.contains(&before.object)
            || crate::game::effects::day_night::enters_on_night_face(
                state, catalog, &before.definition, draft.face_down.is_some());
        if destination == Zone::Battlefield
            && draft.face_down.is_none()
            && attachment.is_none()
            && draft.options.enchantment_return.is_none()
            && draft.options.declared_back_land != Some(before.object)
            && catalog.card(&before.definition).is_some_and(|card| {
                if enters_transformed {
                    card.secondary_face.as_ref().is_some_and(|face| face.aura_enchant.is_some())
                } else {
                    state.object(before.object).is_ok_and(|source| card.live_aura_enchant(source).is_some())
                }
            })
        {
            return Err(EventError::Unsupported(
                "Aura requires exact precommit attachment",
            ));
        }
        let mut plan = prepare_entry_plan_for_face(
            state,
            catalog,
            &proposal,
            before,
            enters_transformed,
            draft.options.declared_back_land == Some(proposal.object),
            draft.options.counterless_stun_return.is_some(),
            draft.options.distinct_land_entry == Some(proposal.object),
            draft.options.throne_entry == Some(proposal.object),
            draft.face_down.is_some(),
            draft.options.enchantment_return.is_some(),
            draft.options.fixed_entry_counter.and_then(|(subject, counter)|
                (subject == proposal.object).then_some(counter)),
            draft.options.reanimated_form.and_then(|(subject, form)|
                (subject == proposal.object).then_some(form)),
        )?;
        let mut result = if let Some(plan) = &plan {
            plan.result(draft.accepted.iter().filter_map(|receipt| {
                (receipt.choice.object == proposal.object && !receipt.choice.kind.is_commander()
                    && !matches!(receipt.selected, ZoneSelection::SacrificeLand { .. }))
                    .then(|| receipt.selected.clone())
            }))?
        } else {
            EntryResult::default()
        };
        if let Some(plan) = plan.as_mut() {
            plan.finish_riot_counters(
                state, catalog, before, &mut result,
                draft.options.throne_entry == Some(proposal.object),
            )?;
        }
        let keyword_counter = result.keyword_counter;
        let unpaid_tribute_link = result.unpaid_tribute_link.clone();
        entries.push((plan.map(|entry| entry.controller), result, keyword_counter));
        let mut publication = ZonePublication::plan(
            catalog,
            Some(before.object),
            before.origin,
            destination,
            &before.definition,
            true,
        )?;
        publication.unpaid_tribute_link = unpaid_tribute_link;
        publication.kicked_entry = draft.kicked_entry;
        publication.paid_entry_copy = draft.paid_entry_copy.clone();
        publication.madness_cast = draft.madness_cast;
        publication.entry_paid_method = draft.entry_paid_method;
        publication.promised_gift = draft.promised_gift;
        publication.sacrificed = draft.effect_sacrifice || draft.source_sacrifice || effect_sacrifice || draft.entry_sacrifice == Some(before.object) || matches!(
            requests.get(&before.object).map(|(cause, _)| cause),
            Some(
                DepartureCause::PaidCost {
                    operation: super::departures::PaidDepartureKind::Sacrifice,
                    ..
                } | DepartureCause::SelectedPaidCost {
                    operation: super::departures::PaidDepartureKind::Sacrifice,
                    ..
                }
            )
        );
        publication.milled = draft.options.milled
            && before.origin == Zone::Library
            && destination == Zone::Graveyard;
        // Discard publication authenticates the hand departure even during
        // untimed cleanup on older schemas. Preserve any paid-cost demand.
        if before.origin == Zone::Hand && before.discard_actor.is_some() {
            requests
                .entry(before.object)
                .or_insert_with(|| (DepartureCause::Move, DepartureDemand::default()));
        }
        if super::has_event_time(state) {
            if before.origin == Zone::Battlefield {
                publication.departing_controller = Some(before.controller);
            }
            if catalog.schema_version() >= 5
                && matches!(before.origin, Zone::Hand | Zone::Library | Zone::Exile)
                && matches!(movement.destination(), Zone::Hand | Zone::Library | Zone::Exile)
                && (super::has_event_time(state)
                    || draft
                        .basis
                        .madness_redirects
                        .iter()
                        .any(|(subject, _)| *subject == before.object))
            {
                requests
                    .entry(before.object)
                    .or_insert_with(|| (DepartureCause::Move, DepartureDemand::default()));
            }
        }
        publications.push(publication);
    }
    if entry_requirement == super::EntryRequirement::Tapped
        && publications
            .iter()
            .any(|row| row.destination != Zone::Battlefield)
    {
        return Err(EventError::Invalid(
            "tapped entry requires an actual battlefield arrival",
        ));
    }
    reserve_publications(state, &publications)?;
    let mut observations = capture_zone_before(state, catalog, &draft.basis.prior)?;
    if observations.needs_departure_counters() {
        for prior in draft.basis.prior.iter().filter(|prior| prior.origin == Zone::Battlefield) {
            // A captured empty map is evidence of zero counters. Missing
            // evidence cannot satisfy a negative filter.
            requests.entry(prior.object)
                .or_insert_with(|| (DepartureCause::Move, DepartureDemand::default()))
                .1.counters = true;
        }
    }
    if catalog.schema_version() >= 6 {
        use crate::game::artifacts::instruction::PublicDrawCount;
        use crate::game::artifacts::Operation;
        let mut departures = draft.resolved.movements().iter().zip(&draft.basis.prior)
            .filter(|(movement, before)| before.origin == Zone::Battlefield
                && movement.destination() != Zone::Battlefield
                && state.object(before.object).is_ok_and(|card| card.kind.is_token()))
            .peekable();
        if departures.peek().is_some()
            && catalog.cards().any(|card| card.all_face_abilities().any(|ability|
                ability.instructions == [Operation::DrawByPublicCount { quantity: PublicDrawCount::DepartingCreatureToken }]))
        {
            for (_, before) in departures {
                let demand = &mut requests.entry(before.object)
                    .or_insert_with(|| (DepartureCause::Move, DepartureDemand::default())).1;
                demand.attacking = true;
                demand.effective = true;
            }
        }
    }
    if catalog.schema_version() >= 6
        && draft
            .resolved
            .movements()
            .iter()
            .zip(&draft.basis.prior)
            .any(|(movement, before)| {
                before.origin == Zone::Battlefield && movement.destination() == Zone::Graveyard
            })
    {
        for publication in &mut publications {
            if publication.origin == Zone::Battlefield && publication.destination == Zone::Graveyard
                && let Some(prior) = publication.from
                && observations.needs_prior_blocking(prior)
            {
                publication.blocking_before = Some(state.combat().is_blocking(prior));
            }
        }
        let retain_history = super::occurrences::catalog_counts_filtered_deaths(catalog);
        let observer_demands = dies_observer_demands(state, catalog)?;
        let read = crate::game::layers::CharacteristicRead::new(state, catalog);
        let counter_read = if observer_demands.counters {
            None
        } else {
            Some(&read)
        };
        for (movement, before) in draft.resolved.movements().iter().zip(&draft.basis.prior) {
            if before.origin != Zone::Battlefield || movement.destination() != Zone::Graveyard {
                continue;
            }
            if retain_history {
                observations.retain_death_facts(state, catalog, before.object)?;
            }
            let self_needs_counters = if observer_demands.counters {
                true
            } else if let (Some(read), Some(card)) = (counter_read, state.object(before.object).ok()) {
                super::occurrences::source_programs(read, catalog, card)?
                    .is_some_and(|(_def, programs)| {
                        programs.iter().any(|ability| {
                            ability.instructions.iter().any(|op| {
                                matches!(
                                    op,
                                    crate::game::artifacts::instruction::Operation::DeathReturnWithCounter { .. }
                                ) || matches!(
                                    op,
                                    crate::game::artifacts::instruction::Operation::CreateTokenDynamicPT {
                                        power_expr, toughness_expr, ..
                                    } if power_expr.iter().chain(toughness_expr.iter()).any(|expr| {
                                        use crate::game::artifacts::quantity::{AmountExpr, QueryDomain};
                                        matches!(expr, AmountExpr::PublicQuery { quantity, .. }
                                            if matches!(quantity.domain, QueryDomain::SourceCounter { .. }))
                                    })
                                )
                            })
                        })
                    })
            } else {
                false
            };
            let enchantment_return_death = state.object(before.object).is_ok_and(|card| !card.face_down)
                && super::occurrences::source_programs(&read, catalog, state.object(before.object)?)?
                    .is_some_and(|(_, programs)| programs.iter().any(|ability| ability.instructions.iter().any(|operation|
                        matches!(operation, crate::game::artifacts::instruction::Operation::ReanimateContextCardLki {
                            return_as_enchantment: true, ..
                        }))));
            if observer_demands.effective || enchantment_return_death || self_needs_counters
                || observer_demands.modified || observer_demands.attacking
            {
                let demand = &mut requests
                    .entry(before.object)
                    .or_insert_with(|| (DepartureCause::Move, DepartureDemand::default()))
                    .1;
                if observer_demands.effective || enchantment_return_death {
                    demand.effective = true;
                }
                if observer_demands.damage_source {
                    demand.damage = true;
                }
                if observer_demands.attacking {
                    demand.attacking = true;
                }
                if self_needs_counters {
                    demand.counters = true;
                }
                if observer_demands.modified {
                    demand.modified = true;
                }
            }
        }
    }
    let mut captures = capture_batch(state, catalog, &draft.basis.prior, requests)?;
    let mut paid = Vec::with_capacity(entries.len());
    for (controller, result, _) in &entries {
        let event = if result.life_paid > 0 {
            let controller =
                controller.ok_or(EventError::Invalid("entry payment has no authorized actor"))?;
            Some(super::life::apply_entry_life_payment(
                state,
                catalog,
                controller,
                result.life_paid,
                draft.options.cause,
            )?)
        } else {
            None
        };
        paid.push(event);
    }
    let siege_back_entries = draft.resolved.movements().iter()
        .filter_map(|movement| {
            let proposal = ZoneProposal { destination: movement.destination(), ..movement.proposal };
            siege_spell_enters_transformed(state, catalog, &proposal).then_some(movement.reference())
        })
        .collect::<BTreeSet<_>>();
    let modal_back_entries = draft.resolved.movements().iter()
        .filter(|movement| movement.origin() == Zone::Stack && movement.destination() == Zone::Battlefield)
        .filter_map(|movement| {
            let source = state.object(movement.reference()).ok()?;
            let definition = catalog.card(&source.definition)?;
            definition.modal_back_resolves_to_battlefield(source).then_some(movement.reference())
        })
        .collect::<BTreeSet<_>>();
    let room_arrivals = draft.resolved.movements().iter().zip(&publications)
        .map(|(movement, publication)| {
            let before = state.object(movement.reference())?;
            let printed_room = publication.destination == Zone::Battlefield && draft.face_down.is_none()
                && catalog.card(&before.definition)
                    .is_some_and(|definition| definition.printed_room_faces().is_some());
            let initial = (before.zone == Zone::Stack).then(|| match before.face_state() {
                crate::game::state::FaceState::Front => crate::game::state::RoomDoor::Left,
                crate::game::state::FaceState::Back => crate::game::state::RoomDoor::Right,
            });
            Ok::<_, EventError>(printed_room.then_some(initial))
        }).collect::<Result<Vec<_>, _>>()?;
    let reveal_disguises = draft.resolved.movements().iter().filter_map(|movement| {
        let object = movement.reference();
        let card = state.object(object).ok()?;
        (state.face_down_form(object) == Some(crate::game::state::FaceDownForm::Disguise)
            && !(movement.origin() == Zone::Stack && movement.destination() == Zone::Battlefield))
            .then(|| (object, (card.owner, super::ExileFace { object, definition: card.definition.clone() })))
    }).collect::<BTreeMap<_, _>>();
    let subtype_counter_sources = if draft.resolved.movements().iter().any(|movement|
        movement.destination() == Zone::Battlefield && movement.origin() != Zone::Battlefield
    ) {
        super::entry_precommit::chosen_subtype_counter_sources(state, catalog, &[])?
    } else {
        Vec::new()
    };
    let arrived = state.commit_resolved_zone_moves(&draft.resolved)?;
    if arrived.len() != publications.len() {
        return Err(EventError::Invalid("zone commit is missing an arrival"));
    }
    for (&object, &initial) in arrived.iter().zip(&room_arrivals) {
        if let Some(initial) = initial {
            state.install_room_entry(catalog, object, initial)?;
        }
    }
    if let Some(form) = draft.face_down {
        use crate::game::state::FaceDownForm;
        let [object] = arrived.as_slice() else { return Err(EventError::Invalid("expected one face-down arrival")); };
        if state.object(*object)?.zone == Zone::Battlefield {
            match form {
                FaceDownForm::Manifest => state.install_face_down_manifest(*object)?,
                FaceDownForm::Cloak => { state.install_face_down_form(catalog,*object,form,None)?; }
                FaceDownForm::Disguise => {
                    let card = state.object(*object)?;
                    let price = catalog.card(&card.definition)
                        .and_then(crate::game::actions::disguise::turn_price)
                        .ok_or(EventError::Invalid("Disguise arrival lacks its exact printed price"))?;
                    state.install_face_down_form(catalog, *object, form, Some(price))?;
                }
                _ => return Err(EventError::Invalid("unsupported face-down form")),
            }
        }
    }
    let committed_attachment = if let Some((_, prepared)) = attachment {
        let [object] = arrived.as_slice() else {
            return Err(EventError::Invalid("Aura has no actual new incarnation"));
        };
        match prepared.recipient {
            crate::game::state::AttachmentTarget::Object(target) => state.attach_to_object(*object, target)?,
            crate::game::state::AttachmentTarget::Player(target) => state.attach_to_player(catalog, *object, target)?,
        }
        if bestowed_entry {
            state.install_bestowed_form(catalog, *object)?;
        }
        Some((*object, prepared.recipient))
    } else {
        None
    };
    let mut installed_counters = Vec::with_capacity(arrived.len());
    for ((&object, (_, entry, keyword_counter)), movement) in
        arrived.iter().zip(&entries).zip(draft.resolved.movements())
    {
        if draft.cast_back == Some(movement.reference()) {
            state.install_declared_back_face(catalog, object, Zone::Stack)?;
        } else if modal_back_entries.contains(&movement.reference())
            || movement.destination() == Zone::Battlefield
                && draft.options.declared_back_land == Some(movement.reference())
        {
            state.install_declared_back_face(catalog, object, Zone::Battlefield)?;
        }
        let needs_night_face = movement.destination() == Zone::Battlefield
            && crate::game::effects::day_night::enters_on_night_face(
                state, catalog, &state.object(object)?.definition, draft.face_down.is_some());
        if siege_back_entries.contains(&movement.reference())
            || draft.options.enters_transformed.contains(&movement.reference()) || needs_night_face
        {
            state.install_transformed_entry(catalog, object)?;
        }
        if movement.destination() == Zone::Battlefield
            && let Some(death) = draft.options.enchantment_return
        {
            state.install_enchantment_return(object, death)?;
        }
        if movement.origin() == Zone::Stack && movement.destination() == Zone::Battlefield {
            crate::game::layers::carry_stack_spell_color(state, movement.reference(), object);
            let controller = state.object(object)?.controller;
            let spell = crate::game::scheduler::stack(state).last()
                .filter(|entry| entry.object.source == Some(movement.reference()));
            if spell.is_some_and(|entry| entry.object.controller == controller) {
                crate::game::layers::carry_suspend_haste(state, movement.reference(), object, controller)
                    .map_err(EventError::Dependency)?;
            }
        }
        if movement.destination() == Zone::Battlefield
            && let Some((subject, form)) = draft.options.reanimated_form
            && subject == movement.reference()
        {
            crate::game::layers::install_reanimated_form(state, catalog, object, form)
                .map_err(EventError::Dependency)?;
        }
        if entry.tapped
            || entry_requirement == super::EntryRequirement::Tapped
            || draft.options.enters_tapped.contains(&movement.reference())
        {
            state.set_tapped(object, true)?;
        }
        if entry.prepared {
            state.commit_prepared(catalog, object)?;
        }
        if let Some(color) = entry.color {
            state.install_entry_color(object, color)?;
        }
        if let Some(creature_type) = entry.creature_type.as_deref() {
            state.install_entry_creature_type(object, creature_type)?;
        }
        if let Some(player) = entry.player {
            state.install_entry_player(object, player)?;
        }
        if let Some(opponent) = entry.opponent {
            state.install_entry_opponent(object, opponent)?;
        }
        if let Some(mode) = entry.siege_mode {
            state.install_entry_siege_mode(object, mode)?;
        }
        if let Some(haste) = entry.mana_paid_haste {
            haste.install(state, catalog, object)?;
        }
        if let Some(keyword) = entry.granted_keyword {
            crate::game::layers::add_zone_object_keywords(
                state,
                catalog,
                object,
                vec![keyword],
            )
            .map_err(EventError::Dependency)?;
        }
        if let Some(revealed) = entry.revealed_card {
            let controller = state.object(object)?.controller;
            let live_opponents: Vec<SeatId> = state
                .players()
                .iter()
                .filter(|player| player.in_game && player.id != controller)
                .map(|player| player.id)
                .collect();
            let hand_card = state.object_mut(revealed)?;
            if hand_card.zone != Zone::Hand || hand_card.owner != controller {
                return Err(EventError::Invalid(
                    "revealed entry card is no longer in its controller's hand",
                ));
            }
            hand_card.revealed_to.extend(live_opponents);
        }
        let mut placed = Vec::with_capacity(3);
        if movement.destination() == Zone::Battlefield
            && movement.origin() != Zone::Battlefield
            && let Some(counters) = super::entry_precommit::chosen_subtype_entry_counters(
                state, catalog, object, &subtype_counter_sources,
            )?
        {
            merge_entry_counters(&mut placed, counters)?;
        }
        if let Some(counters) = entry.counters {
            merge_entry_counters(&mut placed, counters)?;
        }
        // Slice 7C: carry kicked keyword counters into the same multi-counter entry commit.
        if let Some(keyword) = *keyword_counter {
            merge_entry_counters(&mut placed, keyword)?;
        }
        if let Some(counter) = draft
            .options
            .entry_counters
            .iter()
            .find(|row| row.object == movement.reference())
        {
            let facts = crate::game::layers::current_characteristics(state, catalog, object)
                .map_err(EventError::Dependency)?
                .ok_or(EventError::Invalid(
                    "conditional entry counter lacks actual arrived characteristics",
                ))?;
            if counter.required_type.is_none_or(|kind| facts.has_type(kind))
                && counter.required_subtype.as_deref().is_none_or(|subtype|
                    facts.all_creature_types || facts.subtypes.iter().any(|kind| kind.eq_ignore_ascii_case(subtype)))
            {
                merge_entry_counters(
                    &mut placed,
                    super::entry_precommit::EntryCounters {
                        kind: counter.kind,
                        amount: counter.count,
                    },
                )?;
            }
        }
        let updates = build_entry_counter_updates(state, object, &placed)?;
        if !updates.is_empty() {
            state.commit_counter_amounts(&updates)?;
        }
        installed_counters.push((placed, entry.opponent));
    }
    crate::game::layers::prune_stale_modifiers(state);
    if !state.death_exile_marks.is_empty() {
        let mut marks = std::mem::take(&mut state.death_exile_marks);
        super::prune_death_exile_marks(state, &mut marks);
        state.death_exile_marks = marks;
    }
    together(state)?;
    super::destruction_regeneration::prune_regeneration_shields(state);

    let mut results = Vec::with_capacity(arrived.len());
    for ((((((object, departure), publication), (counters, chosen_opponent)), payment), movement), room) in
        arrived
            .into_iter()
            .zip(draft.basis.prior)
            .zip(publications)
            .zip(installed_counters)
            .zip(paid)
            .zip(draft.resolved.movements())
            .zip(room_arrivals)
    {
        let destination = publication.destination;
        if destination == Zone::Exile
            && departure.origin == Zone::Hand
            && draft
                .basis
                .madness_redirects
                .iter()
                .any(|(subject, _)| *subject == departure.object)
            && state.turn_sequence() > 0
            && state.exile_designation(object).is_none()
        {
            state.mark_exile_designation(
                departure.owner,
                object,
                crate::game::state::ExileDesignationKind::Madness,
            )?;
        }
        let cause = payment
            .or_else(|| movement.play_permission().map(|grant| grant.cause()))
            .or(draft.options.cause);
        let before_facts = observations.facts(departure.object);
        let before_equipped = observations.equipped(departure.object);
        let event = publication.publish_with_cause(
            state,
            catalog,
            object,
            before_facts,
            before_equipped,
            cause,
        )?;
        if destination == Zone::Battlefield && catalog.schema_version() == 6 {
            crate::game::effects::day_night::on_entry(state, catalog, object, event)?;
        }
        if let Some(Some(door)) = room {
            super::publish_room_unlocked(state, catalog, Some(event), object, door, false)?;
        }
        if let Some((owner, face)) = reveal_disguises.get(&departure.object) {
            super::emit_caused(state, event, EventKind::DisguiseRevealed {
                owner: *owner, contents: vec![face.clone()],
            })?;
        }
        if let Some((attached_obj, recipient)) = committed_attachment
            && attached_obj == object
        {
            let (attach_kind, target_is_player) = match recipient {
                crate::game::state::AttachmentTarget::Object(target) => (
                    EventKind::AttachmentChanged {
                        source: attached_obj,
                        target,
                        previous: None,
                    },
                    false,
                ),
                crate::game::state::AttachmentTarget::Player(target) => (
                    EventKind::PlayerAttachmentChanged {
                        source: attached_obj,
                        target,
                        previous: None,
                    },
                    true,
                ),
            };
            let attach_event = super::emit_caused(state, event, attach_kind)?;
            super::occurrences::discover_attachment_changed(
                state,
                catalog,
                attach_event,
                attached_obj,
                target_is_player,
            )?;
        }
        if destination == Zone::Battlefield && catalog.schema_version() >= 6 {
            let battle_controller = {
                let card = state.object(object)?;
                (!card.phased_out
                    && !card.face_down
                    && card.face_state() == crate::game::state::FaceState::Front
                    && card.battle_protector.is_none()
                    && catalog
                        .card(&card.definition)
                        .is_some_and(|def| def.has_type(crate::game::artifacts::CardType::Battle)))
                .then_some(card.controller)
            };
            if let Some(controller) = battle_controller {
                let protector = chosen_opponent
                    .filter(|&seat| {
                        seat != controller && state.player(seat).is_ok_and(|player| player.in_game)
                    })
                    .or_else(|| {
                        let mut live_opponents = state
                            .players()
                            .iter()
                            .filter(|player| player.in_game && player.id != controller)
                            .map(|player| player.id);
                        let first = live_opponents.next()?;
                        live_opponents.next().is_none().then_some(first)
                    });
                if let Some(protector) = protector {
                    super::entry::assign_battle_entry_protector(
                        state,
                        catalog,
                        object,
                        event,
                        protector,
                    )?;
                }
            }
        }
        for counters in counters {
            super::entry::record_entry_counters_with_catalog(
                state,
                catalog,
                object,
                event,
                counters.kind,
                counters.amount,
            )?;
        }
        if let Some(capture) = captures.remove(&departure.object) {
            record_captured(
                state,
                capture,
                event,
                destination,
                object,
                catalog.schema_version() >= 5,
            )?;
        }
        results.push(ZoneArrival {
            previous: departure.object,
            object,
            destination,
            event,
            departure,
        });
    }
    if let Some(paid) = draft.sneak_entry
        && let [arrival] = results.as_slice()
        && arrival.destination == Zone::Battlefield
        && crate::game::combat::beginning_combat_receipt(state) == Some(paid.combat)
        && state.object(arrival.object)?.controller == state.active_player()
    {
        let actor = state.object(arrival.object)?.controller;
        crate::game::combat::commit_attacking_entry(
            state, catalog, crate::game::combat::EnteringAttack {
                controller: actor, arrival: arrival.object, arrival_event: arrival.event,
                combat: paid.combat, aim: crate::game::combat::EntryAim::FromPaidAttacker(paid),
            },
        ).map_err(EventError::Dependency)?;
    }
    if let Some(request)=draft.options.attacking_hand_entry
        && let [arrival]=results.as_slice() && arrival.previous==request.previous
        && arrival.destination==Zone::Battlefield && state.object(arrival.object)?.controller==request.actor
    {
        crate::game::combat::commit_attacking_entry(state,catalog,crate::game::combat::EnteringAttack {
            controller:request.actor,arrival:arrival.object,arrival_event:arrival.event,combat:request.combat,
            aim:crate::game::combat::EntryAim::Chosen(request.aim),
        }).map_err(EventError::Dependency)?;
    }
    crate::game::effects::gain_control::reconcile_departed_attachment_control(
        state, catalog, &results,
    ).map_err(EventError::Dependency)?;
    let events: Vec<_> = results.iter().map(|arrival| arrival.event).collect();
    publish_zone_subscriptions(state, catalog, observations, &events)?;
    if catalog.schema_version() >= 6 {
        for &event in &events {
            super::triggers::advance_entry_delays_at(state, event)?;
        }
    }
    if catalog.schema_version() >= 6 {
        super::occurrences::commit_departure_phase_returns(state, &results)?;
    }
    if !draft.basis.self_shuffle.is_empty() {
        for arrival in &results {
            if arrival.destination == Zone::Library
                && draft.basis.self_shuffle.contains(&arrival.previous)
            {
                shuffle_cards.entry(arrival.departure.owner).or_default().push(arrival.object);
            }
        }
        // Publish only replaced cards, never other cards being shuffled.
        // Reveal all subjects before changing any owner's library order.
        let mut revealed = Vec::new();
        for owner in &draft.basis.apnap {
            if let Some(cards) = shuffle_cards.get(owner) {
                let reveal = super::publish_selected_library_reveal(state, *owner, cards, draft.options.cause)?;
                revealed.push((*owner, reveal));
            }
        }
        for (owner, cause) in revealed {
            super::shuffle_library_for_effect(state, owner, cause)?;
        }
    }
    crate::game::effects::earthbend::record_zone_arrivals(state, &results);
    Ok(results)
}

pub fn commit_zone_change_attached(
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
    enchant: &AuraEnchant,
    prepared: PreparedAuraAttachment,
) -> Result<ZoneArrival, EventError> {
    commit_zone_change_inner(
        state,
        catalog,
        draft,
        BTreeMap::new(),
        Some((enchant, prepared)),
        super::EntryRequirement::Normal,
    )?
    .pop()
    .ok_or(EventError::Invalid(
        "Aura zone transaction did not produce an arrival",
    ))
}

pub(crate) fn commit_bestowed_spell_to_stack(
    state: &mut State,
    catalog: &Catalog,
    draft: ZoneDraft,
    source: ObjectRef,
) -> Result<ZoneArrival, EventError> {
    if !matches!(draft.resolved.movements(), [movement] if movement.reference() == source
        && movement.origin() == Zone::Hand && movement.destination() == Zone::Stack)
    {
        return Err(EventError::Invalid("Bestow requires the admitted hand cast"));
    }
    let next = ObjectRef {
        id: source.id,
        incarnation: source.incarnation.checked_add(1)
            .ok_or(EventError::Invalid("Bestow incarnation exhausted"))?,
    };
    commit_zone_change_before_publication(state, catalog, draft, |state| {
        if state.object(next)?.zone != Zone::Stack {
            return Err(EventError::Invalid("Bestow has no exact stack arrival"));
        }
        state.install_bestowed_form(catalog, next)?;
        Ok(())
    })?.pop().ok_or(EventError::Invalid("Bestow cast has no zone arrival"))
}

pub fn move_zone_attached(
    state: &mut State,
    catalog: &Catalog,
    proposal: ZoneProposal,
    enchant: &AuraEnchant,
    prepared: PreparedAuraAttachment,
) -> Result<ZoneArrival, EventError> {
    let ZoneProgress::Complete(draft) = prepare_zone_change(state, catalog, vec![proposal])? else {
        return Err(EventError::Unsupported(
            "Aura entry still requires an owner choice",
        ));
    };
    commit_zone_change_attached(state, catalog, draft, enchant, prepared)
}

pub fn move_zone_for_cost(
    state: &mut State,
    catalog: &Catalog,
    proposal: ZoneProposal,
    cause: DepartureCause,
    demand: DepartureDemand,
) -> Result<ZoneArrival, EventError> {
    move_zones_for_cost(state,catalog,vec![(proposal,cause,demand)])?.pop()
        .ok_or(EventError::Invalid("paid zone transaction did not produce an arrival"))
}

pub fn move_zones_for_cost(
    state:&mut State,catalog:&Catalog,costs:Vec<(ZoneProposal,DepartureCause,DepartureDemand)>,
) -> Result<Vec<ZoneArrival>,EventError> {
    let mut proposals=Vec::with_capacity(costs.len());
    let mut requests=BTreeMap::new();
    for (proposal,cause,demand) in costs {
        if !matches!(cause, DepartureCause::PaidCost {..} | DepartureCause::SelectedPaidCost {..})
            || requests.insert(proposal.object,(cause,demand)).is_some() {
            return Err(EventError::Invalid("cost movements require distinct authenticated paid choices"));
        }
        proposals.push(proposal);
    }
    let ZoneProgress::Complete(draft) = prepare_zone_change(state, catalog, proposals)? else {
        return Err(EventError::Unsupported(
            "paid zone movement still requires an owner choice",
        ));
    };
    commit_zone_change_inner(
        state,
        catalog,
        draft,
        requests,
        None,
        super::EntryRequirement::Normal,
    )
}
pub(super) fn move_zone_with_entry(
    state: &mut State,
    catalog: &Catalog,
    proposal: ZoneProposal,
    entry: super::EntryRequirement,
) -> Result<ZoneArrival, EventError> {
    let ZoneProgress::Complete(draft) = prepare_zone_change(state, catalog, vec![proposal])? else {
        return Err(EventError::Unsupported(
            "library arrival still requires its zone choice",
        ));
    };
    commit_zone_change_inner(state, catalog, draft, BTreeMap::new(), None, entry)?
        .pop()
        .ok_or(EventError::Invalid(
            "library arrival has no committed object",
        ))
}

/// Apply a known non-interactive batch. The caller must route an optional
/// commander move through the typed continuation instead of declining it.
pub fn move_zones(
    state: &mut State,
    catalog: &Catalog,
    proposals: Vec<ZoneProposal>,
) -> Result<Vec<ZoneArrival>, EventError> {
    let ZoneProgress::Complete(draft) = prepare_zone_change(state, catalog, proposals)? else {
        return Err(EventError::Unsupported(
            "this zone movement requires a commander owner decision",
        ));
    };
    commit_zone_change(state, catalog, draft)
}

/// Move a special-action card and install its public orientation before publication.
pub(crate) fn commit_hand_special_exile(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    kind: crate::game::state::ExileDesignationKind,
) -> Result<ZoneArrival, EventError> {
    let card = state.object(source)?;
    if card.zone != Zone::Hand || card.owner != actor || card.physical.is_none() {
        return Err(EventError::Invalid("special action requires a physical card in the actor's hand"));
    }
    let next = ObjectRef {
        id: source.id,
        incarnation: source.incarnation.checked_add(1)
            .ok_or(EventError::Invalid("special-action incarnation overflow"))?,
    };
    let proposal = ZoneProposal::for_object(state, source, Zone::Exile, None)?;
    let ZoneProgress::Complete(draft) = prepare_zone_change(state, catalog, vec![proposal])? else {
        return Err(EventError::Invalid("special-action exile unexpectedly requires a choice"));
    };
    let mut arrivals = commit_zone_change_before_publication(state, catalog, draft, |state| {
        let card = state.object_mut(next)?;
        if card.zone != Zone::Exile {
            return Err(EventError::Invalid("special action did not arrive in exile"));
        }
        if kind.expects_face_down() {
            card.face_down = true;
            card.known_to = BTreeSet::from([actor]);
            card.revealed_to.clear();
        }
        state.mark_exile_designation(actor, next, kind)?;
        Ok(())
    })?;
    let arrival = arrivals.pop().ok_or(EventError::Invalid("missing special-action exile"))?;
    if !arrivals.is_empty() || arrival.object != next || arrival.destination != Zone::Exile {
        return Err(EventError::Invalid("special action lost its exact exile arrival"));
    }
    Ok(arrival)
}

impl super::ZoneDetails {
    pub(crate) fn participant_match(&self, owner: SeatId, controller: SeatId) -> Option<bool> {
        self.participants.map(|roles| roles.owner == owner && roles.controller == controller)
    }

    pub(crate) fn matches_participants_if_known(&self, owner: SeatId, controller: SeatId) -> bool {
        self.participant_match(owner, controller).unwrap_or(true)
    }
}

pub(crate) fn place_disguised_spell(
    state: &mut State,
    catalog: &Catalog,
    proposal: ZoneProposal,
) -> Result<ZoneArrival, EventError> {
    let card = state.object(proposal.object)?;
    let actor = proposal.controller.ok_or(EventError::Invalid("missing Disguise actor"))?;
    if card.zone != Zone::Hand || card.owner != actor || card.physical.is_none()
        || proposal.destination != Zone::Stack
        || catalog.card(&card.definition).and_then(crate::game::actions::disguise::turn_price).is_none()
    {
        return Err(EventError::Invalid("invalid Disguise cast placement"));
    }
    let next = ObjectRef { id: card.id, incarnation: card.incarnation.checked_add(1)
        .ok_or(EventError::Invalid("Disguise incarnation overflow"))? };
    let ZoneProgress::Complete(draft) = prepare_zone_change(state, catalog, vec![proposal])? else {
        return Err(EventError::Invalid("Disguise cast placement unexpectedly awaits a choice"));
    };
    commit_zone_change_before_publication(state, catalog, draft, |state| {
        state.install_disguised_stack_face(next, actor)?;
        Ok(())
    })?.pop().ok_or(EventError::Invalid("missing Disguise stack arrival"))
}

pub(crate) fn resolve_disguised_spell(
    state: &mut State,
    catalog: &Catalog,
    entry: &crate::game::scheduler::StackEntry,
    proposal: ZoneProposal,
) -> Result<ZoneArrival, EventError> {
    use crate::game::state::FaceDownForm;
    if !crate::game::actions::disguise::is_disguised_spell(entry)
        || entry.object.source != Some(proposal.object)
        || state.face_down_form(proposal.object) != Some(FaceDownForm::Disguise)
        || proposal.destination != Zone::Battlefield
    {
        return Err(EventError::Invalid("invalid resolving Disguise spell"));
    }
    let options = ZoneOptions { cause: entry.action_announcement, ..ZoneOptions::default() };
    let basis = ZoneBasis::capture(state, catalog, &[proposal], &options, true)?;
    let ZoneProgress::Complete(mut draft) = progress(vec![proposal], basis, options, vec![])? else {
        return Err(EventError::Unsupported("Disguise replacement requires an entry continuation"));
    };
    draft.face_down = Some(FaceDownForm::Disguise);
    commit_stack_spell_zone(state, catalog, entry, draft)?.pop()
        .ok_or(EventError::Invalid("missing Disguise resolution arrival"))
}

pub fn move_zone(
    state: &mut State,
    catalog: &Catalog,
    proposal: ZoneProposal,
) -> Result<ZoneArrival, EventError> {
    move_zones(state, catalog, vec![proposal])?
        .pop()
        .ok_or(EventError::Invalid(
            "single zone movement did not produce an arrival",
        ))
}

/// Bind a leaving spell to its exact accepted cast method while the stack
/// entry still authenticates the originating receipt.
pub fn move_stack_spell_zone(
    state: &mut State,
    catalog: &Catalog,
    entry: &crate::game::scheduler::StackEntry,
    proposal: ZoneProposal,
) -> Result<ZoneArrival, EventError> {
    move_stack_spell_zone_positioned(state, catalog, entry, proposal, None)
}

pub(crate) fn move_stack_spell_zone_positioned(
    state: &mut State,
    catalog: &Catalog,
    entry: &crate::game::scheduler::StackEntry,
    proposal: ZoneProposal,
    position: Option<LibraryPosition>,
) -> Result<ZoneArrival, EventError> {
    use crate::game::scheduler::{StackKind, stack};
    if entry.object.kind != StackKind::Spell
        || entry.object.source != Some(proposal.object)
        || proposal.origin != Zone::Stack
        || !stack(state).iter().any(|actual| actual == entry)
    {
        return Err(EventError::Invalid(
            "stack departure lacks its exact active spell",
        ));
    }
    let is_graveyard_dest = proposal.destination == Zone::Graveyard;
    let marked_exile = state.clear_stack_exile_on_departure(proposal.object.id);
    let proposal = if entry
        .paid_cost
        .as_ref()
        .is_some_and(|paid| paid.declaration.cast_method.exiles_on_stack_departure())
        || (is_graveyard_dest && marked_exile)
    {
        ZoneProposal {
            destination: Zone::Exile,
            controller: None,
            ..proposal
        }
    } else {
        proposal
    };
    let cause = if catalog.schema_version() >= 5 {
        entry.action_announcement
    } else {
        None
    };
    let library_positions = position.filter(|_| proposal.destination == Zone::Library)
        .map(|position| LibraryPlacement { object: proposal.object, position })
        .into_iter().collect();
    let ZoneProgress::Complete(draft) = prepare_zone_with_options(
        state,
        catalog,
        vec![proposal],
        ZoneOptions {
            cause,
            library_positions,
            ..ZoneOptions::default()
        },
    )?
    else {
        return Err(EventError::Unsupported(
            "leaving stack spell still requires a zone choice",
        ));
    };
    commit_stack_spell_zone(state, catalog, entry, draft)?
        .pop()
        .ok_or(EventError::Invalid(
            "stack departure has no committed arrival",
        ))
}

pub(crate) fn commit_stack_spell_zone(
    state: &mut State, catalog: &Catalog, entry: &crate::game::scheduler::StackEntry, draft: ZoneDraft,
) -> Result<Vec<ZoneArrival>, EventError> {
    commit_stack_spell_zone_with_attachment(state, catalog, entry, draft, None)
}

pub(crate) fn commit_stack_spell_zone_with_attachment(
    state: &mut State,
    catalog: &Catalog,
    entry: &crate::game::scheduler::StackEntry,
    mut draft: ZoneDraft,
    attachment: Option<(&AuraEnchant, PreparedAuraAttachment)>,
) -> Result<Vec<ZoneArrival>, EventError> {
    use crate::game::scheduler::{StackKind, stack};
    let [movement] = draft.resolved.movements() else {
        return Err(EventError::Invalid(
            "one resolving spell must bind one zone movement",
        ));
    };
    if entry.object.kind != StackKind::Spell
        || movement.origin() != Zone::Stack
        || entry.object.source != Some(movement.reference())
        || !stack(state).iter().any(|current| current == entry)
        || (movement.destination() == Zone::Battlefield && stack(state).last() != Some(entry))
    {
        return Err(EventError::Invalid(
            "zone draft differs from its active resolving spell",
        ));
    }
    if catalog.schema_version() >= 5 {
        draft.options.cause = entry.action_announcement;
        if catalog.schema_version() >= 6 && movement.destination() == Zone::Battlefield {
            draft.entry_paid_method = super::occurrences::record_entry_paid_method(state, catalog, entry)?;
        }
        if crate::game::actions::sneak::is_cast(entry) && movement.destination() == Zone::Battlefield {
            let receipt = crate::game::actions::sneak::proof(state, entry)
                .map_err(EventError::Dependency)?
                .ok_or(EventError::Invalid("Sneak arrival lacks its paid return"))?;
            if draft.options.enters_tapped.as_slice() != [movement.reference()] {
                return Err(EventError::Invalid("Sneak creature must enter tapped"));
            }
            draft.sneak_entry = Some(receipt);
        }
        if catalog.schema_version() >= 6 && movement.destination() == Zone::Battlefield
            && let Some(paid) = entry.paid_cost.as_ref()
            && (paid.declaration.cast_method == crate::game::artifacts::CastMethod::Madness
                || paid.declaration.gift_recipient.is_some())
        {
            let event = entry.action_announcement.ok_or(EventError::Invalid("paid arrival lacks its announcement"))?;
            let Some(EventKind::SpellCast { seat, source, ability, spent, origin, .. }) =
                super::event_at(state, event).map(|row| &row.kind)
            else { return Err(EventError::Invalid("paid arrival requires a spell cast")); };
            if entry.is_copy || paid.payer != entry.object.controller || *seat != paid.payer
                || *source != movement.reference() || paid.announced_source.id != source.id
                || paid.announced_source.incarnation.checked_add(1) != Some(source.incarnation)
                || entry.object.program.ability.as_deref() != Some(paid.ability.as_str())
                || ability != &paid.ability || spent != &paid.mana_spent
            {
                return Err(EventError::Invalid("paid arrival differs from the resolving cast"));
            }
            if paid.declaration.cast_method == crate::game::artifacts::CastMethod::Madness {
                if *origin != Zone::Exile {
                    return Err(EventError::Invalid("madness cast did not originate in exile"));
                }
                draft.madness_cast = Some(event);
            }
            if let Some(recipient) = paid.declaration.gift_recipient {
                let gift = catalog.ability(ability).and_then(|ab| ab.costs.as_ref()).and_then(|cost| cost.gift);
                if recipient == paid.payer || state.player(recipient).is_err()
                    || !gift.is_some_and(|gift| gift.kind == crate::game::artifacts::cost::GiftKind::Octopus)
                {
                    return Err(EventError::Invalid("gift arrival lacks its declared opponent or price"));
                }
                draft.promised_gift = Some((event, recipient));
            }
        }
        if movement.destination() == Zone::Battlefield
            && let Some(paid) = entry
                .paid_cost
                .as_ref()
                .filter(|paid| paid.declaration.kicker_paid)
        {
            let cast = entry
                .action_announcement
                .ok_or(EventError::Invalid("kicked entry lacks its cast receipt"))?;
            if paid.payer != entry.object.controller
                || paid.announced_source.id != movement.reference().id
                || paid.announced_source.incarnation.checked_add(1)
                    != Some(movement.reference().incarnation)
                || entry.object.program.ability.as_deref() != Some(paid.ability.as_str())
                || !matches!(super::event_at(state, cast).map(|row| &row.kind),
                    Some(EventKind::SpellCast { seat, source, ability, spent, kicker_paid: true, .. })
                        if *seat == paid.payer && *source == movement.reference()
                            && ability == &paid.ability && *spent == paid.mana_spent)
            {
                return Err(EventError::Invalid(
                    "kicked entry differs from its exact paid cast",
                ));
            }
            draft.kicked_entry = Some(cast);
        }
        if catalog.schema_version() >= 6
            && movement.destination() == Zone::Battlefield
            && let Some(paid) = entry.paid_cost.as_ref()
            && let Ok(source) = state.object(movement.reference())
            && let Some(card) = catalog.card(&source.definition)
            && let Some(spell_ability) = card.live_face_abilities(source).iter().find(|ability| {
                ability.id == paid.ability
                    && matches!(
                        ability.kind,
                        crate::game::artifacts::AbilityKind::Spell
                            | crate::game::artifacts::AbilityKind::OverloadedSpell { .. }
                            | crate::game::artifacts::AbilityKind::CleavedSpell { .. }
                            | crate::game::artifacts::AbilityKind::AwakenedSpell { .. }
                    )
            })
            && let Some(cost) = spell_ability.costs.as_ref()
            && let Some(pec) = cost.paid_entry_copy.as_ref()
        {
            let cast = entry
                .action_announcement
                .ok_or(EventError::Invalid("paid entry copy lacks its cast receipt"))?;
            if paid.payer != entry.object.controller
                || paid.announced_source.id != movement.reference().id
                || paid.announced_source.incarnation.checked_add(1)
                    != Some(movement.reference().incarnation)
                || entry.object.program.ability.as_deref() != Some(paid.ability.as_str())
                || !matches!(
                    super::event_at(state, cast).map(|row| &row.kind),
                    Some(EventKind::SpellCast {
                        seat,
                        source,
                        ability,
                        spent,
                        addons,
                        ..
                    }) if *seat == paid.payer
                        && *source == movement.reference()
                        && ability == &paid.ability
                        && *spent == paid.mana_spent
                        && addons == &paid.declaration.addons
                )
            {
                return Err(EventError::Invalid(
                    "paid entry copy differs from its exact paid cast",
                ));
            }
            let count = paid
                .checked_addon_count(Some(cost), pec.slot)
                .map_err(EventError::Dependency)?;
            if pec.keyword.max_repetitions().is_some_and(|max| count > max) {
                return Err(EventError::Invalid(
                    "paid entry copy count exceeds keyword limit",
                ));
            }
            if count > 0 {
                draft.paid_entry_copy = Some(super::PaidEntryCopyReceipt {
                    instance_id: pec.instance_id.clone(),
                    count,
                });
            }
        }
    }
    if let Some((enchant, prepared)) = attachment {
        Ok(vec![commit_zone_change_attached(state, catalog, draft, enchant, prepared)?])
    } else {
        commit_zone_change(state, catalog, draft)
    }
}

fn publish_external_arrivals(
    state: &mut State,
    catalog: &Catalog,
    arrivals: &[ObjectRef],
    publications: Vec<ZonePublication>,
    record_creation: bool,
    entry_counters: &[Option<super::entry_precommit::EntryCounters>],
) -> Result<Vec<EventId>, EventError> {
    reserve_publications(state, &publications)?;
    let observations = capture_zone_before(state, catalog, &[])?;
    let events = arrivals
        .iter()
        .copied()
        .zip(publications)
        .enumerate()
        .map(|(index, (reference, publication))| {
            let arrival = publication.publish(state, catalog, reference, None)?;
            if let Some(Some(counters)) = entry_counters.get(index) {
                super::entry::record_entry_counters_with_catalog(
                    state, catalog, reference, arrival, counters.kind, counters.amount,
                )?;
            }
            Ok::<_, EventError>(arrival)
        })
        .collect::<Result<Vec<_>, _>>()?;
    if record_creation {
        let mut start = 0;
        while start < arrivals.len() {
            let creator = state.object(arrivals[start])?.owner;
            let mut end = start + 1;
            while end < arrivals.len() && state.object(arrivals[end])?.owner == creator {
                end += 1;
            }
            let actual = arrivals[start..end].iter().copied()
                .zip(events[start..end].iter().copied()).collect::<Vec<_>>();
            if let Some(event) = super::turn_occurrences::record_created_tokens(state, creator, &actual)? {
                super::token_observers::discover(state, catalog, event)?;
            }
            start = end;
        }
    }
    publish_zone_subscriptions(state, catalog, observations, &events)?;
    if catalog.schema_version() >= 6 {
        for &event in &events {
            super::triggers::advance_entry_delays_at(state, event)?;
        }
    }
    Ok(events)
}

fn publish_existing_arrival(
    state: &mut State,
    catalog: &Catalog,
    from: Option<ObjectRef>,
    origin: Zone,
    to: ObjectRef,
) -> Result<EventId, EventError> {
    if super::has_event_time(state) {
        return Err(EventError::Unsupported("native V6 moves require the canonical zone transaction"));
    }
    let card = state.object(to)?;
    let publication = ZonePublication::plan(
        catalog,
        from,
        origin,
        card.zone,
        &card.definition,
        !card.face_down && !card.phased_out,
    )?;
    publish_external_arrivals(state, catalog, &[to], vec![publication], false, &[])?
        .pop()
        .ok_or(EventError::Invalid("zone arrival has no actual event"))
}

/// Compatibility for a producer with separately committed movement.
pub fn publish_zone_change(
    state: &mut State,
    catalog: &Catalog,
    from: ObjectRef,
    origin: Zone,
    to: ObjectRef,
) -> Result<EventId, EventError> {
    publish_existing_arrival(state, catalog, Some(from), origin, to)
}

/// Publish a token's first arrival without inventing a prior incarnation.
pub fn publish_token_entry(
    state: &mut State,
    catalog: &Catalog,
    to: ObjectRef,
) -> Result<EventId, EventError> {
    publish_token_entries(state, catalog, &[to])?
        .pop()
        .ok_or(EventError::Invalid(
            "token introduction has no actual event",
        ))
}

/// State creates all tokens before calling this once for the simultaneous cohort.
pub fn publish_token_entries(
    state: &mut State,
    catalog: &Catalog,
    arrivals: &[ObjectRef],
) -> Result<Vec<EventId>, EventError> {
    publish_token_entries_with_creator(state, catalog, arrivals, None, false)
}

/// Called by an actual V-next token creation operation with its bound creator.
pub fn publish_created_token_entries(
    state: &mut State,
    catalog: &Catalog,
    creator: SeatId,
    arrivals: &[ObjectRef],
) -> Result<Vec<EventId>, EventError> {
    publish_token_entries_with_creator(state, catalog, arrivals, Some(creator), true)
}

pub(crate) fn publish_distributed_token_entries(
    state: &mut State, catalog: &Catalog, arrivals: &[ObjectRef],
) -> Result<Vec<EventId>, EventError> {
    publish_token_entries_with_creator(state, catalog, arrivals, None, true)
}

fn publish_token_entries_with_creator(
    state: &mut State,
    catalog: &Catalog,
    arrivals: &[ObjectRef],
    creator: Option<SeatId>,
    record_creation: bool,
) -> Result<Vec<EventId>, EventError> {
    let mut seen = BTreeSet::new();
    let mut publications = Vec::with_capacity(arrivals.len());
    for &reference in arrivals {
        let card = state.object(reference)?;
        if card.zone != Zone::Battlefield
            || card.kind != crate::game::state::ObjectKind::Token
            || creator.is_some_and(|creator| creator != card.owner)
            || !seen.insert(reference)
        {
            return Err(EventError::Invalid(
                "token batch must identify distinct actual battlefield arrivals",
            ));
        }
        publications.push(ZonePublication::plan(
            catalog,
            None,
            Zone::Outside,
            card.zone,
            &card.definition,
            !card.face_down && !card.phased_out,
        )?);
    }
    let sources = super::entry_precommit::chosen_subtype_counter_sources(state, catalog, arrivals)?;
    let counter_batches = arrivals.iter().map(|&object| {
        super::entry_precommit::chosen_subtype_entry_counters(state, catalog, object, &sources)
    }).collect::<Result<Vec<_>, _>>()?;
    for (&object, counters) in arrivals.iter().zip(&counter_batches) {
        if let Some(counters) = counters {
            let updates = build_entry_counter_updates(state, object, &[*counters])?;
            state.commit_counter_amounts(&updates)?;
        }
    }
    publish_external_arrivals(state, catalog, arrivals, publications, record_creation, &counter_batches)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::cast_permissions::CastPermission;
    use crate::game::artifacts::entry::EntryRule;
    use crate::game::artifacts::{AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, ManaCost};
    use crate::game::state::ObjectId;

    fn card_with_abilities(id: &str, abilities: Vec<AbilityDefinition>) -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: id.into(),
            card_types: Vec::new(),
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant: None,
            abilities,
            source: CardProvenance {
                oracle_source_hash: "oracle".into(),
                rulings_source_hash: "rulings".into(),
                card_program_fingerprint: "fp".into(),
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    fn ability(id: &str, kind: AbilityKind) -> AbilityDefinition {
        AbilityDefinition {
            id: id.into(),
            kind,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }
    }

    #[test]
    fn discard_actor_tracks_opponent_origin_and_omits_when_none() {
        let object = ObjectRef {
            id: ObjectId(3),
            incarnation: 1,
        };
        let owner = SeatId(0);
        let opponent = SeatId(1);
        let base = ZoneProposal {
            object,
            origin: Zone::Hand,
            owner,
            destination: Zone::Graveyard,
            controller: None,
            discard_actor: None,
        };
        assert!(!base.is_opponent_discard());
        assert!(serde_json::to_value(base).unwrap().get("discard_actor").is_none());

        let self_discard = base.with_discard_actor(owner).unwrap();
        assert!(!self_discard.is_opponent_discard());

        let opp_discard = base.with_discard_actor(opponent).unwrap();
        assert!(opp_discard.is_opponent_discard());
        let restored: ZoneProposal =
            serde_json::from_slice(&serde_json::to_vec(&opp_discard).unwrap()).unwrap();
        assert_eq!(restored, opp_discard);

        let non_hand = ZoneProposal {
            origin: Zone::Battlefield,
            ..base
        };
        assert!(non_hand.with_discard_actor(opponent).is_err());
    }

    #[test]
    fn madness_discard_redirect_preserves_metadata_and_fails_closed() {
        let cost = ManaCost {
            generic: 1,
            colored: [0, 0, 1, 0, 0, 0],
        };
        let wrong_cost = ManaCost {
            generic: 2,
            colored: [0, 0, 1, 0, 0, 0],
        };
        let zero_cost = ManaCost {
            generic: 0,
            colored: [0; 6],
        };

        let ordinary = card_with_abilities("plain", Vec::new());
        assert_eq!(madness_discard_redirect(&ordinary).unwrap(), None);

        let matched = card_with_abilities(
            "fiery",
            vec![
                ability(
                    "madness-entry",
                    AbilityKind::Entry {
                        rule: EntryRule::MadnessDiscard { mana: cost },
                    },
                ),
                ability(
                    "madness-cast",
                    AbilityKind::CastPermission {
                        permission: CastPermission::Madness { mana: cost },
                    },
                ),
            ],
        );
        let redirect = madness_discard_redirect(&matched).unwrap().unwrap();
        assert_eq!(redirect.mana, cost);
        assert_eq!(redirect.entry_ability, "madness-entry");
        assert_eq!(redirect.cast_ability.as_deref(), Some("madness-cast"));

        let mismatched = card_with_abilities(
            "bad-cost",
            vec![
                ability(
                    "madness-entry",
                    AbilityKind::Entry {
                        rule: EntryRule::MadnessDiscard { mana: cost },
                    },
                ),
                ability(
                    "madness-cast",
                    AbilityKind::CastPermission {
                        permission: CastPermission::Madness { mana: wrong_cost },
                    },
                ),
            ],
        );
        assert!(madness_discard_redirect(&mismatched).is_err());

        let zero = card_with_abilities(
            "zero",
            vec![
                ability(
                    "madness-entry",
                    AbilityKind::Entry {
                        rule: EntryRule::MadnessDiscard { mana: zero_cost },
                    },
                ),
                ability(
                    "madness-cast",
                    AbilityKind::CastPermission {
                        permission: CastPermission::Madness { mana: zero_cost },
                    },
                ),
            ],
        );
        let zero_redirect = madness_discard_redirect(&zero).unwrap().unwrap();
        assert_eq!(zero_redirect.mana, zero_cost);
        assert_eq!(zero_redirect.entry_ability, "madness-entry");
        assert_eq!(zero_redirect.cast_ability.as_deref(), Some("madness-cast"));
    }

    #[test]
    fn resolve_zone_destination_applies_commander_finality_and_madness_redirects() {
        let object = ObjectRef {
            id: ObjectId(8),
            incarnation: 1,
        };
        let owner = SeatId(0);
        let die = ZoneProposal {
            object,
            origin: Zone::Battlefield,
            owner,
            destination: Zone::Graveyard,
            controller: None,
            discard_actor: None,
        };
        assert_eq!(
            resolve_zone_destination(&die, false, false, false, false, false, false, false),
            Zone::Graveyard
        );
        assert_eq!(
            resolve_zone_destination(&die, false, true, false, false, false, false, false),
            Zone::Exile
        );
        assert_eq!(
            resolve_zone_destination(&die, true, true, false, false, false, false, false),
            Zone::Command
        );
        assert_eq!(
            resolve_zone_destination(&die, false, false, true, false, false, false, false),
            Zone::Exile
        );
        assert_eq!(
            resolve_zone_destination(&die, false, false, false, true, false, false, false),
            Zone::Exile
        );
        assert_eq!(
            resolve_zone_destination(&die, true, false, false, true, false, false, false),
            Zone::Command
        );
        assert_eq!(
            resolve_zone_destination(&die, false, false, false, false, false, true, false),
            Zone::Exile
        );
        // CR 903.9a: command zone choice still wins over graveyard-exile replacement.
        assert_eq!(
            resolve_zone_destination(&die, true, false, false, false, false, true, false),
            Zone::Command
        );

        let bounce = ZoneProposal {
            destination: Zone::Hand,
            ..die
        };
        assert_eq!(
            resolve_zone_destination(&bounce, false, false, true, false, false, false, false),
            Zone::Exile
        );
        // Death-exile mark only replaces battlefield-to-graveyard moves, not bounces.
        assert_eq!(
            resolve_zone_destination(&bounce, false, false, false, true, false, false, false),
            Zone::Hand
        );

        let discard = ZoneProposal {
            origin: Zone::Hand,
            discard_actor: Some(SeatId(1)),
            ..die
        };
        assert_eq!(
            resolve_zone_destination(&discard, false, false, false, false, false, false, false),
            Zone::Graveyard
        );
        assert_eq!(
            resolve_zone_destination(&discard, false, false, false, false, true, false, false),
            Zone::Exile
        );
        // Finality only applies from the battlefield, not from hand discards.
        assert_eq!(
            resolve_zone_destination(&discard, false, true, false, false, false, false, false),
            Zone::Graveyard
        );
        // Death-exile mark only applies from the battlefield, not from hand discards.
        assert_eq!(
            resolve_zone_destination(&discard, false, false, false, true, false, false, false),
            Zone::Graveyard
        );
        // Graveyard-exile replacement applies from non-graveyard origins such as hand.
        assert_eq!(
            resolve_zone_destination(&discard, false, false, false, false, false, true, false),
            Zone::Exile
        );

        let reanimate = ZoneProposal {
            origin: Zone::Graveyard,
            destination: Zone::Battlefield,
            controller: Some(owner),
            ..die
        };
        assert_eq!(
            resolve_zone_destination(&reanimate, false, false, false, false, false, false, true),
            Zone::Exile
        );
        let cast_entry = ZoneProposal {
            origin: Zone::Stack,
            destination: Zone::Battlefield,
            controller: Some(owner),
            ..die
        };
        assert_eq!(
            resolve_zone_destination(&cast_entry, false, false, false, false, false, false, true),
            Zone::Battlefield
        );
    }

    #[test]
    fn ceases_outside_legal_zone_and_commander_choice_match_cr_rules() {
        use crate::game::state::ObjectKind;

        assert!(!ceases_outside_legal_zone(ObjectKind::Card, false, Zone::Graveyard));
        assert!(!ceases_outside_legal_zone(ObjectKind::Token, false, Zone::Battlefield));
        assert!(ceases_outside_legal_zone(ObjectKind::Token, false, Zone::Graveyard));
        assert!(ceases_outside_legal_zone(ObjectKind::Token, false, Zone::Stack));
        assert!(!ceases_outside_legal_zone(ObjectKind::Token, true, Zone::Battlefield));
        assert!(!ceases_outside_legal_zone(ObjectKind::Token, true, Zone::Stack));
        assert!(ceases_outside_legal_zone(ObjectKind::Token, true, Zone::Graveyard));
        assert!(ceases_outside_legal_zone(ObjectKind::Token, true, Zone::Exile));

        let commander_departure = ZoneDeparture {
            object: ObjectRef {
                id: ObjectId(2),
                incarnation: 1,
            },
            origin: Zone::Battlefield,
            definition: "cmdr".into(),
            owner: SeatId(0),
            controller: SeatId(0),
            physical: Some(PhysicalCardId(2)),
            commander: Some(CommanderDesignationId(PhysicalCardId(2))),
            discard_actor: None,
        };
        assert!(requires_commander_zone_choice(&commander_departure, Zone::Hand));
        assert!(requires_commander_zone_choice(&commander_departure, Zone::Library));
        assert!(!requires_commander_zone_choice(&commander_departure, Zone::Graveyard));
        assert!(!requires_commander_zone_choice(&commander_departure, Zone::Exile));
        let non_commander = ZoneDeparture {
            commander: None,
            ..commander_departure
        };
        assert!(!requires_commander_zone_choice(&non_commander, Zone::Hand));
    }

    #[test]
    fn library_positions_roundtrip_and_resolve_with_commander_redirect() {
        use crate::game::state::LibraryPosition;

        let obj = ObjectRef {
            id: ObjectId(4),
            incarnation: 1,
        };
        let options = ZoneOptions {
            library_positions: vec![LibraryPlacement {
                object: obj,
                position: LibraryPosition::FromTop(2),
            }],
            ..ZoneOptions::default()
        };
        assert!(!options.is_empty());
        let json = serde_json::to_value(&options).unwrap();
        assert_eq!(json["library_positions"][0]["position"]["from_top"], 2);
        let decoded: ZoneOptions = serde_json::from_value(json).unwrap();
        assert_eq!(decoded, options);

        let default_json = serde_json::to_value(ZoneOptions::default()).unwrap();
        assert!(default_json.get("library_positions").is_none());

        let owner = SeatId(0);
        let proposal = ZoneProposal {
            object: obj,
            origin: Zone::Battlefield,
            owner,
            destination: Zone::Library,
            controller: None,
            discard_actor: None,
        };
        let basis = ZoneBasis {
            prior: vec![ZoneDeparture {
                object: obj,
                origin: Zone::Battlefield,
                definition: "card".into(),
                owner,
                controller: owner,
                physical: Some(PhysicalCardId(4)),
                commander: None,
                discard_actor: None,
            }],
            apnap: vec![owner, SeatId(1)],
            entries: Vec::new(),
            land_sacrifice: None,
            finality_exile: Vec::new(),
            unearth_exile: Vec::new(),
            death_exile: Vec::new(),
            death_library: Vec::new(),
            madness_redirects: Vec::new(),
            graveyard_exile: Vec::new(),
            self_shuffle: Vec::new(),
            noncast_entry_exile: Vec::new(),
        };
        let ZoneProgress::Complete(draft) =
            progress(vec![proposal], basis, options, Vec::new()).unwrap()
        else {
            panic!("expected completed draft");
        };
        assert_eq!(
            draft.resolved.movements()[0].library_position(),
            LibraryPosition::FromTop(2)
        );
    }

    #[test]
    fn entry_optional_riot_and_tribute_choice_acceptance() {
        use crate::game::artifacts::{CounterKind, Keyword};

        let optional = ZoneChoiceKind::EntryOptionalCounters {
            counter: CounterKind::PlusOnePlusOne,
            amount: 1,
        };
        assert!(optional.accepts(&ZoneSelection::EnterWithCounters));
        assert!(optional.accepts(&ZoneSelection::DeclineEntryCounters));
        assert!(!optional.accepts(&ZoneSelection::EnterWithKeyword {
            keyword: Keyword::Haste
        }));

        let riot = ZoneChoiceKind::EntryRiot { amount: 1, provider: None };
        assert!(riot.accepts(&ZoneSelection::EnterWithCounters));
        assert!(riot.accepts(&ZoneSelection::EnterWithKeyword {
            keyword: Keyword::Haste
        }));
        assert!(!riot.accepts(&ZoneSelection::EnterWithKeyword {
            keyword: Keyword::Flying
        }));
        assert!(!riot.accepts(&ZoneSelection::DeclineEntryCounters));

        let tribute = ZoneChoiceKind::EntryTribute { amount: 2 };
        assert!(tribute.accepts(&ZoneSelection::EnterWithCounters));
        assert!(tribute.accepts(&ZoneSelection::DeclineEntryCounters));
        assert!(!tribute.accepts(&ZoneSelection::EnterTapped));

        let read_ahead = ZoneChoiceKind::EntryReadAhead {
            chapters: vec![1, 2, 3],
        };
        assert!(read_ahead.accepts(&ZoneSelection::ChooseReadAheadChapter { chapter: 1 }));
        assert!(read_ahead.accepts(&ZoneSelection::ChooseReadAheadChapter { chapter: 3 }));
        assert!(!read_ahead.accepts(&ZoneSelection::ChooseReadAheadChapter { chapter: 0 }));
        assert!(!read_ahead.accepts(&ZoneSelection::ChooseReadAheadChapter { chapter: 4 }));
        assert!(!read_ahead.accepts(&ZoneSelection::EnterWithCounters));
    }

    #[test]
    fn entry_color_choice_validates_wubrg_subsets_and_serde_compat() {
        let five = ZoneChoiceKind::EntryColor {
            colors: vec![
                ManaColor::White,
                ManaColor::Blue,
                ManaColor::Black,
                ManaColor::Red,
                ManaColor::Green,
            ],
        };
        assert!(five.accepts(&ZoneSelection::ChooseColor {
            color: ManaColor::Blue,
        }));
        assert!(!five.accepts(&ZoneSelection::ChooseColor {
            color: ManaColor::Colorless,
        }));

        // Legacy 5-color serialized shape remains byte-for-byte compatible.
        let legacy_json = serde_json::json!({
            "entry_color": {
                "colors": ["white", "blue", "black", "red", "green"]
            }
        });
        let decoded: ZoneChoiceKind = serde_json::from_value(legacy_json.clone()).unwrap();
        assert_eq!(decoded, five);
        assert_eq!(serde_json::to_value(&five).unwrap(), legacy_json);

        // 4-color Thriving-land subset excluding Blue.
        let four = ZoneChoiceKind::EntryColor {
            colors: vec![
                ManaColor::White,
                ManaColor::Black,
                ManaColor::Red,
                ManaColor::Green,
            ],
        };
        assert!(four.accepts(&ZoneSelection::ChooseColor {
            color: ManaColor::White,
        }));
        assert!(!four.accepts(&ZoneSelection::ChooseColor {
            color: ManaColor::Blue,
        }));
        assert!(!four.accepts(&ZoneSelection::ChooseColor {
            color: ManaColor::Colorless,
        }));

        // Empty, duplicate, >5, and colorless-containing lists fail closed.
        for invalid in [
            vec![],
            vec![ManaColor::White, ManaColor::White],
            vec![ManaColor::White, ManaColor::Colorless],
            vec![
                ManaColor::White,
                ManaColor::Blue,
                ManaColor::Black,
                ManaColor::Red,
                ManaColor::Green,
                ManaColor::White,
            ],
        ] {
            let kind = ZoneChoiceKind::EntryColor { colors: invalid };
            assert!(!kind.accepts(&ZoneSelection::ChooseColor {
                color: ManaColor::White,
            }));
        }
    }

    #[test]
    fn is_sacrificed_departure_matches_only_paid_sacrifice_kinds() {
        use super::super::departures::PaidDepartureKind;

        let seat = SeatId(0);
        let paid_sac = DepartureCause::PaidCost {
            payer: seat,
            ability: "ab".into(),
            cost_slot: crate::game::artifacts::cost::CostSlotId(0),
            operation: PaidDepartureKind::Sacrifice,
        };
        let selected_sac = DepartureCause::SelectedPaidCost {
            payer: seat,
            ability: "ab".into(),
            cost_slot: crate::game::artifacts::cost::CostSlotId(0),
            occurrence: 0,
            operation: PaidDepartureKind::Sacrifice,
        };
        let paid_discard = DepartureCause::PaidCost {
            payer: seat,
            ability: "ab".into(),
            cost_slot: crate::game::artifacts::cost::CostSlotId(0),
            operation: PaidDepartureKind::Discard,
        };
        let is_sac = |cause: &DepartureCause| {
            matches!(
                cause,
                DepartureCause::PaidCost {
                    operation: PaidDepartureKind::Sacrifice,
                    ..
                } | DepartureCause::SelectedPaidCost {
                    operation: PaidDepartureKind::Sacrifice,
                    ..
                }
            )
        };
        assert!(is_sac(&paid_sac));
        assert!(is_sac(&selected_sac));
        assert!(!is_sac(&paid_discard));
        assert!(!is_sac(&DepartureCause::Move));
    }

    #[test]
    fn departure_requests_wraps_demands_as_move_cause() {
        let obj = ObjectRef {
            id: crate::game::state::ObjectId(11),
            incarnation: 3,
        };
        let demand = DepartureDemand {
            effective: true,
            counters: true,
            ..DepartureDemand::default()
        };
        let requests = departure_requests(BTreeMap::from([(obj, demand.clone())]));
        assert_eq!(requests.len(), 1);
        assert_eq!(requests.get(&obj), Some(&(DepartureCause::Move, demand)));
        assert!(departure_requests(BTreeMap::new()).is_empty());
    }

    #[test]
    fn death_library_placement_only_replaces_battlefield_departures() {
        use crate::game::artifacts::{CardType, fixture_card_provenance, fixture_catalog_v6};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
        let id = "00000000-0000-0000-0000-000000000415";
        for bottom in [true,false] {
            let mut card = card_with_abilities(id,vec![
                ability(&format!("{id}:spell"), AbilityKind::Spell),
                ability(&format!("{id}:replacement"), AbilityKind::Entry {
                    rule: EntryRule::SelfDeathToLibrary { bottom },
                }),
            ]);
            card.card_types = vec![CardType::Creature];
            card.power = Some(2);
            card.toughness = Some(2);
            card.mana_cost = Some(ManaCost { generic: 2, colored: [0; 6] });
            card.source = fixture_card_provenance();
            let catalog = fixture_catalog_v6(vec![card]).unwrap();
            let owner = SeatId(0);
            let make = |zone, controller| FixtureCard {
                definition: id.into(), owner, controller, zone, tapped: false, commander: false,
            };
            let mut state = State::from_fixture(&catalog, Fixture {
                game_id: "death-library-position".into(), seed: 1, first_player: owner,
                config: GameConfig::default(),
                players: vec![FixturePlayer { label:"A".into(),life:40 },FixturePlayer { label:"B".into(),life:40 }],
                cards: vec![make(Zone::Library,owner),make(Zone::Battlefield,SeatId(1)),make(Zone::Exile,owner)],
            }).unwrap();
            let object = state.battlefield().next().unwrap().reference();
            let proposal = ZoneProposal::for_object(&state,object,Zone::Graveyard,None).unwrap();
            let arrival = move_zone(&mut state,&catalog,proposal).unwrap();
            assert_eq!(arrival.destination,Zone::Library);
            assert_eq!(state.objects_in(owner,Zone::Library)[usize::from(!bottom)], object.id);
            let other = state.card(state.objects_in(owner,Zone::Exile)[0]).unwrap().reference();
            let proposal = ZoneProposal::for_object(&state,other,Zone::Graveyard,None).unwrap();
            assert_eq!(move_zone(&mut state,&catalog,proposal).unwrap().destination,Zone::Graveyard);
        }
    }

    #[test]
    fn death_exile_basis_redirects_battlefield_to_graveyard_and_omits_when_empty() {
        let obj = ObjectRef {
            id: ObjectId(12),
            incarnation: 2,
        };
        let owner = SeatId(0);
        let proposal = ZoneProposal {
            object: obj,
            origin: Zone::Battlefield,
            owner,
            destination: Zone::Graveyard,
            controller: Some(owner),
            discard_actor: None,
        };
        let departure = ZoneDeparture {
            object: obj,
            origin: Zone::Battlefield,
            definition: "creature".into(),
            owner,
            controller: owner,
            physical: Some(PhysicalCardId(12)),
            commander: None,
            discard_actor: None,
        };
        let empty_basis = ZoneBasis {
            prior: vec![departure.clone()],
            apnap: vec![owner, SeatId(1)],
            entries: Vec::new(),
            land_sacrifice: None,
            finality_exile: Vec::new(),
            unearth_exile: Vec::new(),
            death_exile: Vec::new(),
            death_library: Vec::new(),
            madness_redirects: Vec::new(),
            graveyard_exile: Vec::new(),
            self_shuffle: Vec::new(),
            noncast_entry_exile: Vec::new(),
        };
        let empty_json = serde_json::to_value(&empty_basis).unwrap();
        assert!(empty_json.get("death_exile").is_none());

        let marked_basis = ZoneBasis {
            death_exile: vec![obj],
            ..empty_basis
        };
        let ZoneProgress::Complete(draft) =
            progress(vec![proposal], marked_basis, ZoneOptions::default(), Vec::new()).unwrap()
        else {
            panic!("expected completed draft");
        };
        let movement = &draft.resolved.movements()[0];
        assert_eq!(movement.destination(), Zone::Exile);
        assert_eq!(movement.controller(), None);
    }

    #[test]
    fn self_graveyard_shuffle_reveals_only_replaced_cards_and_does_not_mill_them() {
        use crate::game::artifacts::{CardType, fixture_card_provenance, fixture_catalog_v6};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
        let id = "00000000-0000-0000-0000-000000000301";
        let mut def = card_with_abilities(id, vec![
            ability(&format!("{id}:spell"), AbilityKind::Spell),
            ability(&format!("{id}:replacement"), AbilityKind::Entry {
                rule: EntryRule::SelfGraveyardShuffle,
            }),
        ]);
        def.card_types = vec![CardType::Creature];
        def.power = Some(2);
        def.toughness = Some(2);
        def.mana_cost = Some(ManaCost { generic: 2, colored: [0; 6] });
        def.source = fixture_card_provenance();
        let catalog = fixture_catalog_v6(vec![def]).unwrap();
        let owner = SeatId(0);
        let card = |zone| FixtureCard {
            definition: id.into(), owner, controller: owner, zone, tapped: false, commander: false,
        };
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "self-shuffle".into(), seed: 1, first_player: owner,
            config: GameConfig::default(),
            players: vec![FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 }],
            cards: vec![card(Zone::Library),card(Zone::Library),card(Zone::Battlefield)],
        }).unwrap();
        let milled = state.card(state.objects_in(owner, Zone::Library)[0]).unwrap().reference();
        let dying = state.card(state.objects_in(owner, Zone::Battlefield)[0]).unwrap().reference();
        let proposals = [milled, dying].map(|object|
            ZoneProposal::for_object(&state, object, Zone::Graveyard, None).unwrap());
        let ZoneProgress::Complete(draft) = prepare_zone_change(&state, &catalog, proposals.to_vec()).unwrap()
        else { panic!("unexpected choice") };
        let before = super::super::journal(&state).len();
        let arrivals = commit_zone_change(&mut state, &catalog, draft).unwrap();
        assert_eq!(arrivals.len(), 1);
        assert_eq!(arrivals[0].previous, dying);
        assert_eq!(arrivals[0].destination, Zone::Library);
        assert!(state.objects_in(owner, Zone::Graveyard).is_empty());
        assert_eq!(state.objects_in(owner, Zone::Library).len(), 3);
        assert_eq!(super::super::journal(&state)[before..].iter().filter(|row|
            matches!(&row.kind, EventKind::LibraryShuffled { owner: seat } if *seat == owner)
        ).count(), 1);
        assert!(super::super::journal(&state).iter().any(|row| matches!(
            &row.kind, EventKind::SelectedLibraryRevealed { owner: seat, contents }
                if *seat == owner && contents.len() == 2 && contents[0].object == milled
                && contents[1].object == arrivals[0].object
        )));
    }

    #[test]
    fn damage_source_graveyard_exile_and_noncast_entry_exile_match_cr_rules() {
        use crate::game::artifacts::entry::{EntryRule, GraveyardExileScope};
        use crate::game::artifacts::{
            AbilityKind, CardDefinition, CardType, ManaCost, fixture_ability,
            fixture_card_provenance, fixture_catalog_v6,
        };
        use crate::game::state::{
            AttachmentTarget, Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectKind,
        };

        let spell = |id: &str| {
            fixture_ability(format!("{id}:spell"), AbilityKind::Spell, Vec::new(), Vec::new())
        };
        let creature = |id: &str, name: &str, extra: Vec<_>| CardDefinition {
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec!["human".into()],
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            colors: vec![ManaColor::Red],
            color_identity: vec![ManaColor::Red],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: std::iter::once(spell(id)).chain(extra).collect(),
            source: fixture_card_provenance(),
            saga_final_chapter: None,
            layout: Default::default(),
            secondary_face: None,
        };
        let kumano_id = "00000000-0000-0000-0000-000000000101";
        let priest_id = "00000000-0000-0000-0000-000000000102";
        let blessing_id = "00000000-0000-0000-0000-000000000103";
        let victim_id = "00000000-0000-0000-0000-000000000104";
        let kumano_def = creature(
            kumano_id,
            "Kumano",
            vec![fixture_ability(
                format!("{kumano_id}:exile_damaged"),
                AbilityKind::Entry {
                    rule: EntryRule::GraveyardExileReplacement {
                        scope: GraveyardExileScope::DamagedBySelfThisTurn,
                    },
                },
                Vec::new(),
                Vec::new(),
            )],
        );
        let priest_def = creature(
            priest_id,
            "Containment Priest",
            vec![fixture_ability(
                format!("{priest_id}:noncast_exile"),
                AbilityKind::Entry {
                    rule: EntryRule::NoncastCreatureEntryExile {
                        nontoken_only: true,
                    },
                },
                Vec::new(),
                Vec::new(),
            )],
        );
        let blessing_def = CardDefinition {
            id: blessing_id.into(),
            name: "Kumano's Blessing".into(),
            card_types: vec![CardType::Enchantment],
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            abilities: vec![
                spell(blessing_id),
                fixture_ability(
                    format!("{blessing_id}:aura_exile_damaged"),
                    AbilityKind::Entry {
                        rule: EntryRule::GraveyardExileReplacement {
                            scope: GraveyardExileScope::DamagedByEnchantedCreatureThisTurn,
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
            ..kumano_def.clone()
        };
        let victim_def = creature(victim_id, "Victim", Vec::new());
        let catalog =
            fixture_catalog_v6(vec![kumano_def, priest_def, blessing_def, victim_def]).unwrap();

        let players = || {
            vec![
                FixturePlayer {
                    label: "P0".into(),
                    life: 40,
                },
                FixturePlayer {
                    label: "P1".into(),
                    life: 40,
                },
            ]
        };
        let card = |def: &str, seat: SeatId, zone: Zone| FixtureCard {
            definition: def.into(),
            owner: seat,
            controller: seat,
            zone,
            tapped: false,
            commander: false,
        };

        // A turn grant redirects only its owner's cards. The narrower
        // legendary grant freezes current graveyard incarnations, not future ones.
        let actor = SeatId(0);
        let mut legendary = creature(victim_id, "Legendary fixture", Vec::new());
        legendary.legendary = true;
        let grant_catalog = fixture_catalog_v6(vec![
            legendary, creature(kumano_id, "Other", Vec::new())
        ]).unwrap();
        let mut grants = State::from_fixture(&grant_catalog, Fixture {
            game_id: "graveyard-play".into(), seed: 1, first_player: actor,
            config: GameConfig::default(), players: players(),
            cards: vec![card(victim_id, actor, Zone::Graveyard),
                card(kumano_id, actor, Zone::Graveyard),
                card(victim_id, actor, Zone::Hand), card(victim_id, SeatId(1), Zone::Hand)],
        }).unwrap();
        grants.scheduler.turn.number = 1;
        grants.scheduler.turn.active = actor;
        grants.scheduler.turn.step = crate::game::scheduler::Step::PrecombatMain;
        let victim = grant_catalog.card(victim_id).unwrap();
        assert!(grants.grant_current_legendary_graveyard_cards(&grant_catalog, actor).unwrap());
        let old = grants.cards().find(|c| c.zone == Zone::Graveyard && c.definition == victim_id)
            .unwrap().reference();
        let other = grants.cards().find(|c| c.definition == kumano_id).unwrap().reference();
        assert!(grants.can_play_from_graveyard_this_turn(actor, old, victim));
        assert!(!grants.can_play_from_graveyard_this_turn(SeatId(1), old, victim));
        assert!(!grants.can_play_from_graveyard_this_turn(actor, other, grant_catalog.card(kumano_id).unwrap()));
        let exile = ZoneProposal::for_object(&grants, old, Zone::Exile, None).unwrap();
        let exiled = move_zone(&mut grants, &grant_catalog, exile).unwrap().object;
        let back = ZoneProposal::for_object(&grants, exiled, Zone::Graveyard, None).unwrap();
        let returned = move_zone(&mut grants, &grant_catalog, back).unwrap().object;
        assert!(!grants.can_play_from_graveyard_this_turn(actor, returned, victim));
        grants.grant_graveyard_play_with_exile(actor).unwrap();
        assert!(grants.can_play_from_graveyard_this_turn(actor, returned, victim));
        for (owner, expected) in [(actor, Zone::Exile), (SeatId(1), Zone::Graveyard)] {
            let subject = grants.card(grants.objects_in(owner, Zone::Hand)[0]).unwrap().reference();
            let proposal = ZoneProposal::for_object(&grants, subject, Zone::Graveyard, None).unwrap();
            assert_eq!(move_zone(&mut grants, &grant_catalog, proposal).unwrap().destination, expected);
        }
        grants.expire_play_permissions_at_cleanup(actor, 1);
        assert!(!grants.can_play_from_graveyard_this_turn(actor, returned, victim));

        // Self damage-dealer scope
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w7-016-damage-self".into(),
                seed: 1,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: players(),
                cards: vec![
                    card(kumano_id, SeatId(0), Zone::Battlefield),
                    card(victim_id, SeatId(1), Zone::Battlefield),
                ],
            },
        )
        .unwrap();
        let kumano = state
            .card(state.objects_in(SeatId(0), Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let victim = state
            .card(state.objects_in(SeatId(1), Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let before = ZoneDeparture::from_card(state.object(victim).unwrap(), None);
        let die = ZoneProposal::for_object(&state, victim, Zone::Graveyard, None).unwrap();
        assert!(!matches_graveyard_exile_replacement(&state, &catalog, &before, &die).unwrap());
        state.record_damage_pair(kumano, victim);
        assert!(matches_graveyard_exile_replacement(&state, &catalog, &before, &die).unwrap());

        // Enchanted creature scope
        let mut state2 = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w7-016-damage-aura".into(),
                seed: 2,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: players(),
                cards: vec![
                    card(victim_id, SeatId(0), Zone::Battlefield),
                    card(blessing_id, SeatId(0), Zone::Battlefield),
                    card(victim_id, SeatId(1), Zone::Battlefield),
                ],
            },
        )
        .unwrap();
        let p0_bf = state2.objects_in(SeatId(0), Zone::Battlefield);
        let dealer = state2.card(p0_bf[0]).unwrap().reference();
        let aura = state2.card(p0_bf[1]).unwrap().reference();
        let victim2 = state2
            .card(state2.objects_in(SeatId(1), Zone::Battlefield)[0])
            .unwrap()
            .reference();
        state2.object_mut(aura).unwrap().attached_to = Some(AttachmentTarget::Object(dealer));
        let before2 = ZoneDeparture::from_card(state2.object(victim2).unwrap(), None);
        let die2 = ZoneProposal::for_object(&state2, victim2, Zone::Graveyard, None).unwrap();
        assert!(!matches_graveyard_exile_replacement(&state2, &catalog, &before2, &die2).unwrap());
        state2.record_damage_pair(dealer, victim2);
        assert!(matches_graveyard_exile_replacement(&state2, &catalog, &before2, &die2).unwrap());

        // Containment Priest: non-cast nontoken creature exiled; cast creature and token allowed.
        let mut state3 = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w7-016-noncast-entry".into(),
                seed: 3,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: players(),
                cards: vec![
                    card(priest_id, SeatId(0), Zone::Battlefield),
                    card(blessing_id, SeatId(1), Zone::Library),
                    card(victim_id, SeatId(1), Zone::Graveyard),
                    card(victim_id, SeatId(1), Zone::Graveyard),
                    card(victim_id, SeatId(1), Zone::Hand),
                ],
            },
        )
        .unwrap();
        // The prospective face-down creature is replaced even though the
        // hidden physical card is an Aura. No manifest receipt can be issued.
        let top = state3.top_of_library(SeatId(1)).unwrap();
        let redirected = enter_face_down(
            &mut state3, &catalog, SeatId(1), top,
            crate::game::state::FaceDownForm::Manifest, None,
        ).unwrap();
        assert_eq!(redirected.arrival.destination, Zone::Exile);
        assert!(redirected.manifest_event.is_none());
        assert!(!state3.object(redirected.arrival.object).unwrap().face_down);
        let p1_gy = state3.objects_in(SeatId(1), Zone::Graveyard);
        let gy_creature = state3.card(p1_gy[0]).unwrap().reference();
        let token_entry = state3.card(p1_gy[1]).unwrap().reference();
        state3.object_mut(token_entry).unwrap().kind = ObjectKind::Token;
        let hand_creature = state3
            .card(state3.objects_in(SeatId(1), Zone::Hand)[0])
            .unwrap()
            .reference();
        let stack_creature = state3
            .move_object(hand_creature, Zone::Stack, Some(SeatId(1)))
            .unwrap();
        assert!(matches_noncast_creature_entry_exile(
            &state3,
            &catalog,
            &ZoneProposal::for_object(&state3, gy_creature, Zone::Battlefield, Some(SeatId(1))).unwrap(),
        ).unwrap());
        assert!(!matches_noncast_creature_entry_exile(
            &state3,
            &catalog,
            &ZoneProposal::for_object(&state3, stack_creature, Zone::Battlefield, Some(SeatId(1))).unwrap(),
        ).unwrap());
        assert!(!matches_noncast_creature_entry_exile(
            &state3,
            &catalog,
            &ZoneProposal::for_object(&state3, token_entry, Zone::Battlefield, Some(SeatId(1))).unwrap(),
        ).unwrap());
    }
}
