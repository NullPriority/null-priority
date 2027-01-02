//! Thin shim forwarding to `np_rules_host_events::facades::zone`.

use super::host_zones::RuntimeEventsZonesHost as H;
use super::{DepartureCause, DepartureDemand, EventError, EventId};
use crate::game::artifacts::attachment::AuraEnchant;
use crate::game::artifacts::Catalog;
use crate::game::attachments::PreparedAuraAttachment;
use crate::game::state::{LibraryPosition, ObjectRef, SeatId, State, Zone};
use np_rules_events_zones::events::zone::FaceDownArrival;
use np_rules_host_events::facades::zone as f;
use std::collections::BTreeMap;

pub use np_rules_events_zones::events::zone::{
    EventKindExt, ResolvedZoneMove, ResolvedZoneMoves, ZoneBasisExt, ZoneChoiceKindExt,
    ZoneContinuationExt, ZoneDepartureZoneExt, ZoneDetailsZoneExt, ZoneDraft, ZoneOptionsExt,
    ZoneProgress, ZoneProposalExt, ceases_outside_legal_zone, is_permanent_card_departure,
    madness_discard_redirect, redirect_madness_discard, requires_commander_zone_choice,
};
pub use np_rules_state_data::events::zone::{
    AttackingHandEntry, ConditionalEntryCounter, DecisionReceipt, LandSacrifice, LibraryPlacement,
    MadnessRedirect, ZoneArrival, ZoneBasis, ZoneChoice, ZoneChoiceKind, ZoneContinuation,
    ZoneDeparture, ZoneOptions, ZoneProposal, ZoneSelection,
};

pub fn prepare_zone_change(state: &State, catalog: &Catalog, proposals: Vec<ZoneProposal>) -> Result<ZoneProgress, EventError> { f::prepare_zone_change(&H, state, catalog, proposals) }
pub fn enter_face_down(state: &mut State, catalog: &Catalog, actor: SeatId, object: ObjectRef, form: crate::game::state::FaceDownForm, cause: Option<EventId>) -> Result<FaceDownArrival, EventError> { f::enter_face_down(&H, state, catalog, actor, object, form, cause) }
pub fn prepare_zone_with_options(state: &State, catalog: &Catalog, proposals: Vec<ZoneProposal>, options: ZoneOptions) -> Result<ZoneProgress, EventError> { f::prepare_zone_with_options(&H, state, catalog, proposals, options) }
pub fn validate_zone_continuation(state: &State, catalog: &Catalog, continuation: &ZoneContinuation) -> Result<(), EventError> { f::validate_zone_continuation(&H, state, catalog, continuation) }
pub fn resume_zone_change(state: &State, catalog: &Catalog, continuation: ZoneContinuation, selection: ZoneSelection) -> Result<ZoneProgress, EventError> { f::resume_zone_change(&H, state, catalog, continuation, selection) }
pub fn commit_zone_change(state: &mut State, catalog: &Catalog, draft: ZoneDraft) -> Result<Vec<ZoneArrival>, EventError> { f::commit_zone_change(&H, state, catalog, draft) }
pub fn commit_permitted_zone_change(state: &mut State, catalog: &Catalog, draft: ZoneDraft, permission: crate::game::state::ConsumedPlayPermission) -> Result<Vec<ZoneArrival>, EventError> { f::commit_permitted_zone_change(&H, state, catalog, draft, permission) }
pub fn validate_permitted_zone_arrival(state: &State, permission: &crate::game::state::ConsumedPlayPermission, arrival: EventId, successor: ObjectRef) -> Result<(), EventError> { f::validate_permitted_zone_arrival(&H, state, permission, arrival, successor) }
pub fn commit_zone_change_with_demands(state: &mut State, catalog: &Catalog, draft: ZoneDraft, demands: BTreeMap<ObjectRef, DepartureDemand>) -> Result<Vec<ZoneArrival>, EventError> { f::commit_zone_change_with_demands(&H, state, catalog, draft, demands) }
pub fn commit_effect_sacrifices(state: &mut State, catalog: &Catalog, draft: ZoneDraft, demands: BTreeMap<ObjectRef, DepartureDemand>) -> Result<Vec<ZoneArrival>, EventError> { f::commit_effect_sacrifices(&H, state, catalog, draft, demands) }
pub fn commit_zone_change_before_publication(state: &mut State, catalog: &Catalog, draft: ZoneDraft, together: impl FnOnce(&mut State) -> Result<(), EventError>) -> Result<Vec<ZoneArrival>, EventError> { f::commit_zone_change_before_publication(&H, state, catalog, draft, together) }
pub fn commit_zone_change_before_publication_with_demands(state: &mut State, catalog: &Catalog, draft: ZoneDraft, demands: BTreeMap<ObjectRef, DepartureDemand>, together: impl FnOnce(&mut State) -> Result<(), EventError>) -> Result<Vec<ZoneArrival>, EventError> { f::commit_zone_change_before_publication_with_demands(&H, state, catalog, draft, demands, together) }
pub fn commit_zone_change_attached(state: &mut State, catalog: &Catalog, draft: ZoneDraft, enchant: &AuraEnchant, prepared: PreparedAuraAttachment) -> Result<ZoneArrival, EventError> { f::commit_zone_change_attached(&H, state, catalog, draft, enchant, prepared) }
pub fn commit_bestowed_spell_to_stack(state: &mut State, catalog: &Catalog, draft: ZoneDraft, source: ObjectRef) -> Result<ZoneArrival, EventError> { f::commit_bestowed_spell_to_stack(&H, state, catalog, draft, source) }
pub fn move_zone_attached(state: &mut State, catalog: &Catalog, proposal: ZoneProposal, enchant: &AuraEnchant, prepared: PreparedAuraAttachment) -> Result<ZoneArrival, EventError> { f::move_zone_attached(&H, state, catalog, proposal, enchant, prepared) }
pub fn move_zone_for_cost(state: &mut State, catalog: &Catalog, proposal: ZoneProposal, cause: DepartureCause, demand: DepartureDemand) -> Result<ZoneArrival, EventError> { f::move_zone_for_cost(&H, state, catalog, proposal, cause, demand) }
pub fn move_zones_for_cost(state: &mut State, catalog: &Catalog, costs: Vec<(ZoneProposal, DepartureCause, DepartureDemand)>) -> Result<Vec<ZoneArrival>, EventError> { f::move_zones_for_cost(&H, state, catalog, costs) }
pub fn move_zone_with_entry(state: &mut State, catalog: &Catalog, proposal: ZoneProposal, entry: super::EntryRequirement) -> Result<ZoneArrival, EventError> { f::move_zone_with_entry(&H, state, catalog, proposal, entry) }
pub fn move_zones(state: &mut State, catalog: &Catalog, proposals: Vec<ZoneProposal>) -> Result<Vec<ZoneArrival>, EventError> { f::move_zones(&H, state, catalog, proposals) }
pub fn commit_hand_special_exile(state: &mut State, catalog: &Catalog, actor: SeatId, source: ObjectRef, kind: crate::game::state::ExileDesignationKind) -> Result<ZoneArrival, EventError> { f::commit_hand_special_exile(&H, state, catalog, actor, source, kind) }
pub fn place_disguised_spell(state: &mut State, catalog: &Catalog, proposal: ZoneProposal) -> Result<ZoneArrival, EventError> { f::place_disguised_spell(&H, state, catalog, proposal) }
pub fn resolve_disguised_spell(state: &mut State, catalog: &Catalog, entry: &crate::game::scheduler::StackEntry, proposal: ZoneProposal) -> Result<ZoneArrival, EventError> { f::resolve_disguised_spell(&H, state, catalog, entry, proposal) }
pub fn move_zone(state: &mut State, catalog: &Catalog, proposal: ZoneProposal) -> Result<ZoneArrival, EventError> { f::move_zone(&H, state, catalog, proposal) }
pub fn move_stack_spell_zone(state: &mut State, catalog: &Catalog, entry: &crate::game::scheduler::StackEntry, proposal: ZoneProposal) -> Result<ZoneArrival, EventError> { f::move_stack_spell_zone(&H, state, catalog, entry, proposal) }
pub fn move_stack_spell_zone_positioned(state: &mut State, catalog: &Catalog, entry: &crate::game::scheduler::StackEntry, proposal: ZoneProposal, position: Option<LibraryPosition>) -> Result<ZoneArrival, EventError> { f::move_stack_spell_zone_positioned(&H, state, catalog, entry, proposal, position) }
pub fn commit_stack_spell_zone(state: &mut State, catalog: &Catalog, entry: &crate::game::scheduler::StackEntry, draft: ZoneDraft) -> Result<Vec<ZoneArrival>, EventError> { f::commit_stack_spell_zone(&H, state, catalog, entry, draft) }
pub fn commit_stack_spell_zone_with_attachment(state: &mut State, catalog: &Catalog, entry: &crate::game::scheduler::StackEntry, draft: ZoneDraft, attachment: Option<(&AuraEnchant, PreparedAuraAttachment)>) -> Result<Vec<ZoneArrival>, EventError> { f::commit_stack_spell_zone_with_attachment(&H, state, catalog, entry, draft, attachment) }
pub fn publish_zone_change(state: &mut State, catalog: &Catalog, from: ObjectRef, origin: Zone, to: ObjectRef) -> Result<EventId, EventError> { f::publish_zone_change(&H, state, catalog, from, origin, to) }
pub fn publish_token_entry(state: &mut State, catalog: &Catalog, to: ObjectRef) -> Result<EventId, EventError> { f::publish_token_entry(&H, state, catalog, to) }
pub fn publish_token_entries(state: &mut State, catalog: &Catalog, arrivals: &[ObjectRef]) -> Result<Vec<EventId>, EventError> { f::publish_token_entries(&H, state, catalog, arrivals) }
pub fn publish_created_token_entries(state: &mut State, catalog: &Catalog, creator: SeatId, arrivals: &[ObjectRef]) -> Result<Vec<EventId>, EventError> { f::publish_created_token_entries(&H, state, catalog, creator, arrivals) }
pub fn publish_distributed_token_entries(state: &mut State, catalog: &Catalog, arrivals: &[ObjectRef]) -> Result<Vec<EventId>, EventError> { f::publish_distributed_token_entries(&H, state, catalog, arrivals) }
pub fn authorize_resolving_exile_cast(draft: &mut ZoneDraft, state: &State, catalog: &Catalog, quote: &crate::game::scheduler::child_cast::ChildQuote) -> Result<(), EventError> { f::authorize_resolving_exile_cast(&H, draft, state, catalog, quote) }

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use super::super::EventKind;
    use crate::game::artifacts::cast_permissions::CastPermission;
    use crate::game::artifacts::entry::EntryRule;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, ManaColor, ManaCost,
    };
    use crate::game::state::{CommanderDesignationId, ObjectId, PhysicalCardId};
    use np_rules_events_zones::events::zone::{
        departure_requests, resolve_zone_destination,
    };
    fn progress(
        proposals: Vec<ZoneProposal>,
        basis: ZoneBasis,
        options: ZoneOptions,
        accepted: Vec<super::DecisionReceipt>,
    ) -> Result<ZoneProgress, EventError> {
        np_rules_events_zones::events::zone::progress(
            &super::super::host_zones::RuntimeEventsZonesHost,
            proposals,
            basis,
            options,
            accepted,
        )
    }
    fn matches_graveyard_exile_replacement(
        state: &State,
        catalog: &Catalog,
        before: &ZoneDeparture,
        proposal: &ZoneProposal,
    ) -> Result<bool, EventError> {
        np_rules_events_zones::events::zone::matches_graveyard_exile_replacement(
            &super::super::host_zones::RuntimeEventsZonesHost,
            state,
            catalog,
            before,
            proposal,
        )
    }
    fn matches_noncast_creature_entry_exile(
        state: &State,
        catalog: &Catalog,
        proposal: &ZoneProposal,
    ) -> Result<bool, EventError> {
        np_rules_events_zones::events::zone::matches_noncast_creature_entry_exile(
            &super::super::host_zones::RuntimeEventsZonesHost,
            state,
            catalog,
            proposal,
        )
    }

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
        use np_rules_host_events::facades::zone::to_z_demand;
        let obj = ObjectRef {
            id: crate::game::state::ObjectId(11),
            incarnation: 3,
        };
        let demand = DepartureDemand {
            effective: true,
            counters: true,
            ..DepartureDemand::default()
        };
        let requests = departure_requests(BTreeMap::from([(obj, to_z_demand(demand.clone()))]));
        assert_eq!(requests.len(), 1);
        assert_eq!(requests.get(&obj), Some(&(DepartureCause::Move, to_z_demand(demand))));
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
