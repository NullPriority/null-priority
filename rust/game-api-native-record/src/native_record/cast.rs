//! Game Record v3 materialization of a committed ordinary hand cast.
//!
//! This writer never selects a target, prices, or performs a spell. It checks
//! the narrow supported wire shape against actual Game transition receipts.

#[allow(unused_imports)] use _np_rules_native::game::state::{CardExt, CardLegacyExt, StateExt, StateManaExt, GameConfigExt, StateGoadExt, StateLinksExt, StatePureExt, StateGoadPureExt, StateLinksPureExt, StateManaPureExt };
use std::io;

use _np_rules_native::game::{
    artifacts::{CardType, CastMethod, CastPermission, Catalog, cost::PaidCostReceipt},
    events::{EventId, EventKind},
    scheduler::stack as native_stack,
    state::{ObjectRef, SeatId, State, Zone},
    wire::{Action, ChoiceSlot, ChoiceValue, Offer, Target, Transition},
};
use serde_json::{Map, Value, json};

use super::{
    bump_stat_counter, dialect::LegacyDialect, legacy_ref, malformed, mana_symbol, money_map,
    raw_member, read_player_row_mut, require_live_seat_label, require_not_eliminated_label,
    unsupported, verify_card_row_occurrence, verify_ordinary_card_invariants,
};
use crate::{
    CheckpointDraft, VerifiedCheckpoint,
    native_record_state::{
        bump_u64, logical_object_id, mana_total, phase_step, player_label, public_event_visibility,
        strip_offer_envelope,
    },
};

/// Closed classification of printed and alternate cast routes recognized at the
/// legacy v3 boundary. The ordinary hand writer only commits `Printed` casts;
/// alternate routes are identified explicitly so none can silently downgrade
/// to `normal` or bypass origin/destination/cost receipts.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum CastPath {
    Printed,
    Flashback,
    GrantedFlashback,
    Escape,
    Overload,
    Cleave,
    Awaken,
    Evoke,
    Bestow,
    Madness,
    Spectacle,
    Foretell,
    Plot,
    Disguise,
    Warp,
    AlternativeFixedMana,
    WebSlinging,
    GraveyardDiscard,
    GraveyardPaid,
    JumpStart,
    Aftermath,
    Harmonize,
    Offering,
    Sneak,
    WithoutManaCost,
    LibraryTopLife,
}

impl CastPath {
    pub(super) fn from_cast_method(method: CastMethod) -> Self {
        match method {
            CastMethod::Printed => Self::Printed,
            CastMethod::Flashback => Self::Flashback,
            CastMethod::GrantedFlashback => Self::GrantedFlashback,
            CastMethod::Escape => Self::Escape,
            CastMethod::Overload => Self::Overload,
            CastMethod::Cleave => Self::Cleave,
            CastMethod::Awaken => Self::Awaken,
            CastMethod::Evoke => Self::Evoke,
            CastMethod::Bestow => Self::Bestow,
            CastMethod::Madness => Self::Madness,
            CastMethod::Spectacle => Self::Spectacle,
            CastMethod::Foretell => Self::Foretell,
            CastMethod::Plot => Self::Plot,
            CastMethod::Disguise => Self::Disguise,
            CastMethod::Warp => Self::Warp,
            CastMethod::AlternativeFixedMana => Self::AlternativeFixedMana,
            CastMethod::WebSlinging => Self::WebSlinging,
            CastMethod::GraveyardDiscard => Self::GraveyardDiscard,
            CastMethod::GraveyardPaid => Self::GraveyardPaid,
            CastMethod::JumpStart => Self::JumpStart,
            CastMethod::Aftermath => Self::Aftermath,
            CastMethod::Harmonize => Self::Harmonize,
            CastMethod::Offering => Self::Offering,
            CastMethod::Sneak => Self::Sneak,
            CastMethod::WithoutManaCost => Self::WithoutManaCost,
            CastMethod::LibraryTopLife => Self::LibraryTopLife,
        }
    }

    pub(super) fn from_wire_option(option: &str) -> Option<Self> {
        match option {
            "normal" | "printed" => Some(Self::Printed),
            "flashback" => Some(Self::Flashback),
            "granted_flashback" => Some(Self::GrantedFlashback),
            "escape" => Some(Self::Escape),
            "overload" => Some(Self::Overload),
            "cleave" => Some(Self::Cleave),
            "awaken" => Some(Self::Awaken),
            "evoke" => Some(Self::Evoke),
            "bestow" => Some(Self::Bestow),
            "madness" => Some(Self::Madness),
            "spectacle" => Some(Self::Spectacle),
            "foretell" => Some(Self::Foretell),
            "plot" => Some(Self::Plot),
            "disguise" => Some(Self::Disguise),
            "warp" => Some(Self::Warp),
            "alternative_fixed_mana" => Some(Self::AlternativeFixedMana),
            "web_slinging" => Some(Self::WebSlinging),
            "graveyard_discard" => Some(Self::GraveyardDiscard),
            "graveyard_paid" => Some(Self::GraveyardPaid),
            "jump_start" => Some(Self::JumpStart),
            "aftermath" => Some(Self::Aftermath),
            "harmonize" => Some(Self::Harmonize),
            "offering" => Some(Self::Offering),
            "sneak" => Some(Self::Sneak),
            "without_mana_cost" => Some(Self::WithoutManaCost),
            "library_top_life" => Some(Self::LibraryTopLife),
            _ => None,
        }
    }

    pub(super) const fn wire_name(self) -> &'static str {
        match self {
            Self::Printed => "normal",
            Self::Flashback => "flashback",
            Self::GrantedFlashback => "granted_flashback",
            Self::Escape => "escape",
            Self::Overload => "overload",
            Self::Cleave => "cleave",
            Self::Awaken => "awaken",
            Self::Evoke => "evoke",
            Self::Bestow => "bestow",
            Self::Madness => "madness",
            Self::Spectacle => "spectacle",
            Self::Foretell => "foretell",
            Self::Plot => "plot",
            Self::Disguise => "disguise",
            Self::Warp => "warp",
            Self::AlternativeFixedMana => "alternative_fixed_mana",
            Self::WebSlinging => "web_slinging",
            Self::GraveyardDiscard => "graveyard_discard",
            Self::GraveyardPaid => "graveyard_paid",
            Self::JumpStart => "jump_start",
            Self::Aftermath => "aftermath",
            Self::Harmonize => "harmonize",
            Self::Offering => "offering",
            Self::Sneak => "sneak",
            Self::WithoutManaCost => "without_mana_cost",
            Self::LibraryTopLife => "library_top_life",
        }
    }

    pub(super) const fn expected_origin(self) -> Option<Zone> {
        match self {
            Self::LibraryTopLife => Some(Zone::Library),
            Self::WebSlinging | Self::Offering | Self::Disguise | Self::Sneak => Some(Zone::Hand),
            Self::GraveyardDiscard | Self::GraveyardPaid | Self::JumpStart | Self::Aftermath | Self::Harmonize => Some(Zone::Graveyard),
            Self::GrantedFlashback | Self::Flashback | Self::Escape => Some(Zone::Graveyard),
            Self::Madness | Self::Foretell | Self::Plot => Some(Zone::Exile),
            Self::Printed
            | Self::Overload
            | Self::Cleave
            | Self::Awaken
            | Self::Evoke
            | Self::Bestow
            | Self::Spectacle
            | Self::Warp
            | Self::AlternativeFixedMana
            | Self::WithoutManaCost => None,
        }
    }

    pub(super) const fn requires_exile_other_cost(self) -> bool {
        matches!(self, Self::Escape)
    }

    pub(super) const fn requires_play_permission(self) -> bool {
        matches!(self, Self::WithoutManaCost)
    }

    pub(super) const fn requires_exile_designation(self) -> bool {
        matches!(self, Self::Madness | Self::Foretell | Self::Plot)
    }

    pub(super) const fn is_turn_scoped_exile(self) -> bool {
        matches!(self, Self::Warp)
    }
}

/// Exhaustive wire classification for printed `CastPermission` variants so
/// `Madness`/`Warp`/`Plot`/`Foretell` and every other alternate-cast route fail
/// closed with an explicit label instead of collapsing into a generic error.
pub(super) const fn classify_cast_permission(permission: &CastPermission) -> &'static str {
    match permission {
        CastPermission::PrintedFlash => "flash",
        CastPermission::FlashWithCondition { .. } => "flash_with_condition",
        CastPermission::CannotBeCountered => "cannot_be_countered",
        CastPermission::Flashback { .. } | CastPermission::CommanderFlashback { .. } => "flashback",
        CastPermission::Escape { .. } => "escape",
        CastPermission::Evoke { .. } => "evoke",
        CastPermission::Bestow { .. } => "bestow",
        CastPermission::Madness { .. } => "madness",
        CastPermission::Spectacle { .. } => "spectacle",
        CastPermission::Foretell { .. } => "foretell",
        CastPermission::Plot { .. } => "plot",
        CastPermission::Warp { .. } => "warp",
        CastPermission::Suspend { .. } => "suspend",
        CastPermission::Miracle { .. } => "miracle",
        CastPermission::Buyback { .. } => "buyback",
        CastPermission::Dash { .. } => "dash",
        CastPermission::Blitz { .. } => "blitz",
        CastPermission::Retrace => "retrace",
        CastPermission::JumpStart => "jump_start",
        CastPermission::Rebound => "rebound",
        CastPermission::Aftermath => "aftermath",
        CastPermission::Mayhem { .. } => "mayhem",
        CastPermission::Convoke => "convoke",
        CastPermission::Delve => "delve",
        CastPermission::Improvise => "improvise",
        CastPermission::Assist => "assist",
        CastPermission::Affinity { .. } => "affinity",
        CastPermission::Emerge { .. } => "emerge",
        CastPermission::Morph { .. } => "morph",
        CastPermission::Megamorph { .. } => "megamorph",
        CastPermission::Disguise { .. } => "disguise",
        CastPermission::Cloak { .. } => "cloak",
        CastPermission::PlayFromTopOfLibrary { .. } => "play_from_top_of_library",
        CastPermission::CastFromExile { .. } => "cast_from_exile",
        CastPermission::AlternativeFixedMana { .. } | CastPermission::AlternativeFixedPayment { .. } =>
            "alternative_fixed_mana",
        CastPermission::AlternateCostWithObjectCost { .. } => "alternate_cost_with_object_cost",
        CastPermission::FlashIf { .. } => "conditional_flash",
        CastPermission::GraveyardIf { .. } => "conditional_graveyard",
        CastPermission::GraveyardAfterDifferentNameDeath => "graveyard_after_different_name_death",
        CastPermission::GraveyardDiscard { .. } => "graveyard_discard",
        CastPermission::GraveyardPaid { .. } => "graveyard_paid",
        CastPermission::PrintedPublicZones { .. } => "printed_public_zones",
        CastPermission::RestrictedWindow { .. } => "restricted_window",
        CastPermission::Sneak { .. } => "sneak",
        CastPermission::Prototype { .. } => "prototype",
        CastPermission::Mutate { .. } => "mutate",
        CastPermission::BeamMeUp { .. } => "beam_me_up",
        CastPermission::Harmonize { .. } => "harmonize",
        CastPermission::Offering { .. } => "offering",
        CastPermission::Disturb { .. } => "disturb",
        CastPermission::Impending { .. } => "impending",
        CastPermission::EvokeHandExile { .. } => "evoke_hand_exile",
        CastPermission::SourceOnceOwnTurn { .. } => "source_once_own_turn",
        CastPermission::BattlefieldAltCostGrant { .. } => "battlefield_alt_cost_grant",
        CastPermission::ClassicFlashCleanup => "classic_flash_cleanup",
        CastPermission::ManaSurchargeFlash { .. } => "mana_surcharge_flash",
        CastPermission::TapPermanentsFlash { .. } => "tap_permanents_flash",
        CastPermission::CommanderTargetFlash => "commander_target_flash",
    }
}

/// Alternate cost-reduction / funding keywords recognized at the v3 cast wire
/// boundary so none are silently ignored on a `normal` cast record.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum CastFundingKeyword {
    Convoke,
    Delve,
    Improvise,
}

impl CastFundingKeyword {
    pub(super) fn from_wire_option(option: &str) -> Option<Self> {
        match option {
            "convoke" => Some(Self::Convoke),
            "delve" => Some(Self::Delve),
            "improvise" => Some(Self::Improvise),
            _ => None,
        }
    }

    pub(super) const fn wire_name(self) -> &'static str {
        match self {
            Self::Convoke => "convoke",
            Self::Delve => "delve",
            Self::Improvise => "improvise",
        }
    }
}

/// Reject alternate cast methods, modal multi-selection, allocated damage
/// shares, or extra object payments at the single-target ordinary hand cast
/// boundary with exact, auditable diagnostics.
pub(super) fn validate_ordinary_paid_receipt(
    paid: &PaidCostReceipt,
    origin: Zone,
) -> io::Result<()> {
    let decl = &paid.declaration;
    let path = CastPath::from_cast_method(decl.cast_method);
    if path != CastPath::Printed {
        return Err(unsupported(&format!(
            "legacy ordinary cast writer does not admit cast_method {}",
            path.wire_name()
        )));
    }
    if origin != Zone::Hand {
        return Err(unsupported("legacy ordinary cast requires hand origin"));
    }
    if paid.default_destination == Some(Zone::Hand) {
        return Err(unsupported("legacy ordinary cast does not admit paid Buyback"));
    }
    if decl.play_permission.is_some() {
        return Err(unsupported("legacy ordinary cast does not admit play_permission"));
    }
    if !decl.splice_paid.is_empty() {
        return Err(unsupported("legacy ordinary cast does not admit splice payments"));
    }
    if decl.kicker_paid || !decl.addons.is_empty() || decl.announced_x.is_some() {
        return Err(unsupported("legacy ordinary cast does not admit kicker, X, or addons"));
    }
    if decl.mode.is_some() || decl.declared_modes.len() > 1 || !decl.declared_modes.is_empty() {
        return Err(unsupported("legacy ordinary cast does not admit modal selection"));
    }
    if !decl.damage_shares.is_empty() {
        return Err(unsupported("legacy ordinary cast does not admit allocated damage shares"));
    }
    if !decl.objects.is_empty() || !paid.objects.is_empty() || paid.source_payment.is_some() {
        return Err(unsupported("legacy ordinary cast does not admit additional object costs"));
    }
    Ok(())
}

/// Returns true for dual-role permanent card types that may be targeted/attacked
/// alongside players (Planeswalkers and Battles).
pub(super) fn is_dual_role_target_type(types: &[CardType]) -> bool {
    types
        .iter()
        .any(|card_type| matches!(card_type, CardType::Planeswalker | CardType::Battle))
}

pub(super) fn dual_role_type_label(types: &[CardType]) -> Option<&'static str> {
    if types.contains(&CardType::Planeswalker) {
        Some("planeswalker")
    } else if types.contains(&CardType::Battle) {
        Some("battle")
    } else {
        None
    }
}

pub(super) struct CommittedCast {
    cards: Map<String, Value>,
    turn_history: Value,
    name_ledger: Value,
    pub(super) stack: Vec<Value>,
    pub(super) event_row: Value,
    pub(super) previous_source: String,
    pub(super) targets: Vec<String>,
    pub(super) announcement_candidates: u64,
    pub(super) new_stack_counter: u64,
    pub(super) payload: Value,
}

impl CommittedCast {
    pub(super) fn apply(&self, draft: &mut CheckpointDraft<'_>) -> io::Result<()> {
        draft.set("cards", &self.cards)?;
        draft.set("stack", &self.stack)?;
        draft.set(
            "timestamp_sequence",
            &self.event_row["details"]["wire_timestamp"],
        )?;
        draft.set("turn_history", &self.turn_history)?;
        draft.set("spell_resolution_name_ledger", &self.name_ledger)?;
        Ok(())
    }

    pub(super) fn trace_event(&self) -> Value {
        let mut event = self.event_row.clone();
        event["details"]
            .as_object_mut()
            .expect("cast details object")
            .remove("wire_timestamp");
        event
    }
}

pub(super) fn chosen_target(slot: &ChoiceSlot, seat: SeatId) -> io::Result<ChoiceValue> {
    let value = ChoiceValue::Target {
        target: Target::Player { seat },
    };
    if slot.id != "target_0" || slot.min != 1 || slot.max != 1 || !slot.accepts(&value) {
        return Err(malformed(
            "legacy chosen player is outside the actual native offer",
        ));
    }
    Ok(value)
}

pub(super) struct CastBoundary<'a> {
    pub verified: &'a VerifiedCheckpoint,
    pub catalog: &'a Catalog,
    pub state: &'a State,
    pub transition: &'a Transition,
    pub acting_seat: SeatId,
    pub offer: &'a Offer,
    pub offered_wire: &'a Value,
    pub dialect: &'a LegacyDialect,
    pub event_sequence: u64,
    pub prior_stack: &'a [Value],
}

impl CastBoundary<'_> {
    pub(super) fn encode(self, players: &mut Map<String, Value>) -> io::Result<CommittedCast> {
        let CastBoundary {
            verified,
            catalog,
            state,
            transition,
            acting_seat,
            offer,
            offered_wire,
            dialect,
            event_sequence,
            prior_stack,
        } = self;
        let Action::Cast {
            source: original,
            ability,
        } = &offer.action
        else {
            return Err(malformed("cast boundary was not an authorized spell"));
        };
        let [slot] = offer
            .choices
            .iter()
            .filter(|slot| slot.id.starts_with("target_"))
            .collect::<Vec<_>>()
            .try_into()
            .map_err(|_| unsupported("legacy ordinary cast target form"))?;
        let announced = slot
            .options
            .iter()
            .map(|choice| match choice {
                ChoiceValue::Target { target } => Ok(*target),
                _ => Err(unsupported("legacy ordinary cast option operand")),
            })
            .collect::<io::Result<Vec<_>>>()?;
        let [(_, post_source, spent, target)] = transition
            .events
            .iter()
            .filter_map(|event| match &event.kind {
                EventKind::SpellCast {
                    seat,
                    source,
                    origin: Zone::Hand,
                    ability: committed,
                    targets,
                    spent,
                    ..
                } if *seat == acting_seat && committed == ability => {
                    let [Target::Player { seat: target }] = targets.as_slice() else {
                        return None;
                    };
                    Some((event.id, *source, *spent, *target))
                }
                _ => None,
            })
            .collect::<Vec<(EventId, ObjectRef, [u32; 6], SeatId)>>()
            .try_into()
            .map_err(|_| {
                unsupported("legacy cast needs one committed ordinary player-target spell")
            })?;
        if original.id != post_source.id || target == acting_seat {
            return Err(unsupported(
                "legacy cast does not have the witnessed opponent target form",
            ));
        }
        let [before @ .., entry] = native_stack(state) else {
            return Err(malformed("committed spell has no native stack membership"));
        };
        if before.len() != prior_stack.len() || entry.object.source != Some(post_source) {
            return Err(unsupported(
                "legacy cast emitted new stack work outside the ordinary writer",
            ));
        }
        if let Some(paid) = entry.paid_cost.as_ref() {
            validate_ordinary_paid_receipt(paid, Zone::Hand)?;
        }
        verify_ordinary_card_invariants(state, post_source, "ordinary cast stack object")?;
        let mut stack = prior_stack.to_vec();
        let game_id = state.game_id();
        let row = super::stack::project_committed_damage_spell(
            game_id,
            state,
            catalog,
            entry,
            *original,
            &transition.events,
            &announced,
            &dialect.ordinary_cast()?,
        )?;
        let projected = serde_json::to_value(row).map_err(io::Error::other)?;
        stack.push(projected.clone());
        let stack_id = projected["stack_id"]
            .as_str()
            .ok_or_else(|| malformed("cast stack id"))?;
        let stack_ref = projected["ref"]
            .as_str()
            .ok_or_else(|| malformed("cast stack ref"))?;
        let card = state.object(post_source).map_err(io::Error::other)?;
        let wire = card
            .legacy_identity()
            .ok_or_else(|| malformed("historical cast physical card"))?;
        let source_name = &wire.public_ref;
        let actor = require_live_seat_label(state, acting_seat, "cast actor is eliminated")?;
        let target = require_live_seat_label(state, target, "cast target is eliminated")?;
        require_not_eliminated_label(verified, actor, "cast actor listed in eliminated_players")?;
        require_not_eliminated_label(verified, target, "cast target listed in eliminated_players")?;
        let definition = catalog
            .card(&card.definition)
            .ok_or_else(|| malformed("cast definition"))?;
        if definition.world {
            return Err(unsupported("legacy ordinary cast does not admit World supertype"));
        }
        if definition.subtypes.iter().any(|subtype| subtype == "Saga") {
            return Err(unsupported("legacy ordinary cast does not admit Saga spells"));
        }
        let mut cards: Map<String, Value> = raw_member(verified, "cards")?;
        let old_card = cards
            .get_mut(&wire.object_id)
            .ok_or_else(|| malformed("previous physical card"))?;
        verify_card_row_occurrence(
            old_card,
            "hand",
            original.incarnation,
            Some(source_name.as_str()),
            "cast origin identity changed",
        )?;
        old_card["zone"] = json!("stack");
        old_card["zone_change_counter"] = json!(post_source.incarnation);
        old_card["zone_timestamp"] = json!(card.timestamp);

        let player = read_player_row_mut(players, actor, "cast player")?;
        let hand = player["zones"]["hand"]
            .as_array_mut()
            .ok_or_else(|| malformed("cast hand"))?;
        let position = hand
            .iter()
            .position(|id| id == &wire.object_id)
            .ok_or_else(|| malformed("cast card not in legacy hand"))?;
        hand.remove(position);
        if transition.events.iter().any(|event| {
            matches!(
                event.kind,
                EventKind::ManaAdded { .. } | EventKind::ManaProduced { .. }
            )
        }) {
            return Err(unsupported(
                "legacy cast requires the exact already-pooled payment lane",
            ));
        }
        let live_player = state.player(acting_seat).map_err(io::Error::other)?;
        if !state
            .mana_source_lots(acting_seat)
            .map_err(io::Error::other)?
            .is_empty()
        {
            return Err(unsupported(
                "legacy cast left active mana attribution outside this writer's scope",
            ));
        }
        player["mana_pool"] = json!(money_map(live_player.mana, true));
        let stats = player["stats"]
            .as_object_mut()
            .ok_or_else(|| malformed("legacy player stats"))?;
        stats.remove("mana_provenance_v1");
        stats.remove("reversible_mana_activations");
        // Stock validates the announced target domain during proposal and
        // its later live authorization. The ordinary form has one slot.
        let additions = (announced.len() as u64)
            .checked_mul(2)
            .ok_or_else(|| malformed("legacy target work exhausted"))?;
        let diag = stats
            .get_mut("decision_optimization")
            .and_then(Value::as_object_mut)
            .ok_or_else(|| malformed("target diagnostics"))?;
        bump_stat_counter(
            diag,
            "target_candidates_generated",
            additions,
            "legacy target work exhausted",
        )?;

        let mut turn_history: Value = raw_member(verified, "turn_history")?;
        let history = turn_history["events"]
            .as_array_mut()
            .ok_or_else(|| malformed("legacy turn history"))?;
        let total = mana_total(spent);
        let colors: Vec<&str> = crate::native_record::ManaColor::ALL
            .into_iter()
            .take(5)
            .filter(|color| spent[color.index()] > 0)
            .map(mana_symbol)
            .collect();
        let types = cast_types(definition.card_types.as_slice())?;
        let generation = logical_object_id(&wire.object_id, post_source.incarnation);
        history.push(json!({"actor":actor,"amount":total,"kind":"spell_mana_spent",
            "object_incarnation":null,"target":null,"target_kind":null,"target_object_incarnation":null,"types":[]}));
        history.push(json!({"actor":actor,"amount":1,"kind":"spell_cast","object_incarnation":generation,
            "target":null,"target_kind":null,"target_object_incarnation":null,"types":types,"origin":"hand","spell_colors":colors}));
        // This v3 history projection is confined to the witnessed shape:
        // an actual cast whose sole committed target is another live player.
        history.push(json!({"actor":actor,"amount":1,"kind":"crime_committed","object_incarnation":null,
            "target":stack_id,"target_kind":"stack_object","target_object_incarnation":null,"types":[]}));
        let mut name_ledger: Value = raw_member(verified, "spell_resolution_name_ledger")?;
        let casters = name_ledger["cast_history"]["counts_by_caster"]
            .as_object_mut()
            .ok_or_else(|| malformed("legacy spell cast name ledger"))?;
        let spells = casters.entry(actor.to_owned()).or_insert_with(|| json!({}));
        let prior = spells[&definition.name].as_u64().unwrap_or(0);
        spells[&definition.name] = json!(bump_u64(prior, 1, "legacy cast count exhausted")?);

        let viewers = public_event_visibility(state);
        let active = player_label(state, state.active_player())?;
        let requirements = offered_wire["cost_options"]
            .as_array()
            .and_then(|options| match options.as_slice() {
                [one] => Some(one["requirements"].clone()),
                _ => None,
            })
            .filter(Value::is_object)
            .ok_or_else(|| unsupported("ordinary historical price encoding"))?;
        let (phase, step) = phase_step(verified)?;
        let empty_own_main = active == actor && prior_stack.is_empty() && step == "main";
        let event_row = json!({
            "id":event_sequence,"revision":transition.revision,"turn":state.turn_sequence(),
            "phase":phase,"step":step,"actor":actor,"active_player":active,
            "code":"stack.cast","summary":format!("{actor} cast {stack_ref} {}.",definition.name),
            "visibility":viewers,"importance":2,"changed_objects":[wire.object_id],"changed_players":[actor],
            "details":{"action_window":{"empty_own_main":empty_own_main,"has_priority":true,"schema_version":1},
                "additional_cost_objects":[],"colors":colors,"commander_tax":0,"cost_option":"normal",
                "exiled_for_cost":null,"from":"hand","mana_sources":[],"modes":[],"object":source_name,
                "payment":money_map(spent,false),"requirements":requirements,"stack":stack_ref,
                "tap_cost_objects":[],"targets":[target],"x":null,"wire_timestamp":card.timestamp},
        });
        let mut payload = strip_offer_envelope(offered_wire.clone(), "authorized wire cast")?;
        let body = payload
            .as_object_mut()
            .ok_or_else(|| malformed("authorized wire cast"))?;
        body.insert("targets".into(), json!([target]));
        body.insert("pay".into(), json!("auto"));

        Ok(CommittedCast {
            cards,
            turn_history,
            name_ledger,
            stack,
            event_row,
            previous_source: legacy_ref(state, post_source)?.to_owned(),
            targets: vec![target.to_owned()],
            announcement_candidates: announced.len() as u64,
            new_stack_counter: entry.id.0,
            payload,
        })
    }
}

pub(super) fn cast_types(types: &[CardType]) -> io::Result<Vec<&'static str>> {
    if types.contains(&CardType::Kindred) {
        return Err(unsupported("legacy ordinary cast does not admit CardType::Kindred"));
    }
    match types {
        [CardType::Instant] => Ok(vec!["instant"]),
        [CardType::Sorcery] => Ok(vec!["sorcery"]),
        _ => Err(unsupported("legacy ordinary cast type")),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::artifacts::{
        action_targets::{DamageShare, TargetGroupId},
        cost::{CostDeclaration, ModeId},
    };

    #[test]
    fn cast_path_covers_all_alternate_and_funding_routes() {
        let cases = [
            (CastMethod::Printed, "normal", None),
            (CastMethod::Flashback, "flashback", Some(Zone::Graveyard)),
            (CastMethod::Escape, "escape", Some(Zone::Graveyard)),
            (CastMethod::Overload, "overload", None),
            (CastMethod::Cleave, "cleave", None),
            (CastMethod::Awaken, "awaken", None),
            (CastMethod::Evoke, "evoke", None),
            (CastMethod::Bestow, "bestow", None),
            (CastMethod::Madness, "madness", Some(Zone::Exile)),
            (CastMethod::Spectacle, "spectacle", None),
            (CastMethod::Foretell, "foretell", Some(Zone::Exile)),
            (CastMethod::Plot, "plot", Some(Zone::Exile)),
            (CastMethod::Warp, "warp", None),
            (CastMethod::AlternativeFixedMana, "alternative_fixed_mana", None),
            (CastMethod::WebSlinging, "web_slinging", Some(Zone::Hand)),
            (CastMethod::GraveyardDiscard, "graveyard_discard", Some(Zone::Graveyard)),
            (CastMethod::GraveyardPaid, "graveyard_paid", Some(Zone::Graveyard)),
            (CastMethod::JumpStart, "jump_start", Some(Zone::Graveyard)),
            (CastMethod::Aftermath, "aftermath", Some(Zone::Graveyard)),
            (CastMethod::Harmonize, "harmonize", Some(Zone::Graveyard)),
            (CastMethod::WithoutManaCost, "without_mana_cost", None),
        ];
        for (method, wire, origin) in cases {
            let path = CastPath::from_cast_method(method);
            assert_eq!(path.wire_name(), wire);
            assert_eq!(CastPath::from_wire_option(wire), Some(path));
            assert_eq!(path.expected_origin(), origin);
        }
        assert!(CastPath::Escape.requires_exile_other_cost());
        assert!(!CastPath::Flashback.requires_exile_other_cost());
        assert!(CastPath::WithoutManaCost.requires_play_permission());
        assert!(!CastPath::Printed.requires_play_permission());
        assert!(CastPath::Madness.requires_exile_designation());
        assert!(CastPath::Foretell.requires_exile_designation());
        assert!(CastPath::Plot.requires_exile_designation());
        assert!(!CastPath::Warp.requires_exile_designation());
        assert!(CastPath::Warp.is_turn_scoped_exile());
        assert_eq!(CastPath::from_wire_option("unknown_cost"), None);

        let zero_mana = _np_rules_native::game::artifacts::ManaCost {
            generic: 0,
            colored: [0; 6],
        };
        assert_eq!(
            classify_cast_permission(&CastPermission::Madness { mana: zero_mana }),
            "madness"
        );
        assert_eq!(
            classify_cast_permission(&CastPermission::Warp { mana: zero_mana }),
            "warp"
        );
        assert_eq!(
            classify_cast_permission(&CastPermission::Plot { mana: zero_mana }),
            "plot"
        );
        assert_eq!(
            classify_cast_permission(&CastPermission::Foretell { mana: zero_mana }),
            "foretell"
        );

        for (keyword, wire) in [
            (CastFundingKeyword::Convoke, "convoke"),
            (CastFundingKeyword::Delve, "delve"),
            (CastFundingKeyword::Improvise, "improvise"),
        ] {
            assert_eq!(CastFundingKeyword::from_wire_option(wire), Some(keyword));
            assert_eq!(keyword.wire_name(), wire);
        }
    }

    #[test]
    fn ordinary_paid_receipt_rejects_alternate_modal_and_allocated_shapes() {
        let base_receipt = |declaration: CostDeclaration| -> PaidCostReceipt {
            serde_json::from_value(json!({
                "payer": 0,
                "announced_source": {"id": 1, "incarnation": 1},
                "ability": "card:spell",
                "declaration": declaration,
                "mana_spent": [0, 0, 0, 1, 0, 0],
                "default_destination": "graveyard",
                "objects": [],
            }))
            .expect("valid test PaidCostReceipt")
        };
        assert!(validate_ordinary_paid_receipt(&base_receipt(CostDeclaration::default()), Zone::Hand).is_ok());
        assert_eq!(
            validate_ordinary_paid_receipt(&base_receipt(CostDeclaration::default()), Zone::Graveyard)
                .unwrap_err()
                .kind(),
            io::ErrorKind::Unsupported
        );

        let splice_decl = CostDeclaration {
            splice_paid: vec![serde_json::from_value(json!({
                "source": {"id": 2, "incarnation": 1},
                "card": "card:splice"
            }))
            .expect("valid splice payment")],
            ..CostDeclaration::default()
        };
        assert_eq!(
            validate_ordinary_paid_receipt(&base_receipt(splice_decl), Zone::Hand)
                .unwrap_err()
                .kind(),
            io::ErrorKind::Unsupported
        );

        let escape_decl = CostDeclaration {
            cast_method: CastMethod::Escape,
            ..CostDeclaration::default()
        };
        assert_eq!(
            validate_ordinary_paid_receipt(&base_receipt(escape_decl), Zone::Hand)
                .unwrap_err()
                .kind(),
            io::ErrorKind::Unsupported
        );

        let modal_decl = CostDeclaration {
            declared_modes: vec![ModeId(0), ModeId(1)],
            ..CostDeclaration::default()
        };
        assert_eq!(
            validate_ordinary_paid_receipt(&base_receipt(modal_decl), Zone::Hand)
                .unwrap_err()
                .kind(),
            io::ErrorKind::Unsupported
        );

        let allocated_decl = CostDeclaration {
            damage_shares: vec![DamageShare {
                group: TargetGroupId(0),
                occurrence: 0,
                amount: 2,
            }],
            ..CostDeclaration::default()
        };
        assert_eq!(
            validate_ordinary_paid_receipt(&base_receipt(allocated_decl), Zone::Hand)
                .unwrap_err()
                .kind(),
            io::ErrorKind::Unsupported
        );
    }

    #[test]
    fn dual_role_target_types_and_cast_types_match_contract() {
        assert!(is_dual_role_target_type(&[CardType::Planeswalker]));
        assert!(is_dual_role_target_type(&[CardType::Battle]));
        assert!(!is_dual_role_target_type(&[CardType::Creature]));
        assert_eq!(dual_role_type_label(&[CardType::Planeswalker]), Some("planeswalker"));
        assert_eq!(dual_role_type_label(&[CardType::Battle]), Some("battle"));
        assert_eq!(dual_role_type_label(&[CardType::Instant]), None);
        assert_eq!(cast_types(&[CardType::Instant]).unwrap(), vec!["instant"]);
        assert_eq!(cast_types(&[CardType::Sorcery]).unwrap(), vec!["sorcery"]);
        assert_eq!(
            cast_types(&[CardType::Planeswalker]).unwrap_err().kind(),
            io::ErrorKind::Unsupported
        );
        assert_eq!(
            cast_types(&[CardType::Kindred, CardType::Instant])
                .unwrap_err()
                .kind(),
            io::ErrorKind::Unsupported
        );
    }
}
