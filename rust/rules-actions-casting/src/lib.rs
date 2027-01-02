#![forbid(unsafe_code)]
#![allow(missing_docs, unused_imports, dead_code, unreachable_pub)]
//! Casting paths, offers, activations, child casts, sneak,
//! disguise, harmonize, flashback, exile-for-later, prepared casts, and land entry.
//!
//! Extracted from `np-rules-native` (`rules-runtime/src/game/actions/`).
//! Calls into unextracted runtime modules are routed through
//! [`host::ActionsCastingHost`].

#[cfg(feature = "native-game")]
pub use crate::actions::{
    activation, cast_offers, cast_paths, child_cast, commander_flashback, disguise,
    exile_for_later, fixed_alternate, graveyard_flashback, harmonize, land_entry,
    library_top_life, prepared_cast, sneak,
};
#[cfg(feature = "native-game")]
pub mod data_ext;
#[cfg(feature = "native-game")]
pub mod host;

#[cfg(feature = "native-game")]
pub use host::{
    ActionOutcome, ActionsCastingHost, ActiveAbilities, CharacteristicRead,
    CommittedLibraryAction, CommittedPaymentReceipt, CounterDirection, DepartureDemand,
    EffectiveCreature, EnteringAttack, EntryAim, EventTimePhase, EventTimeStamp, FundingGroup,
    FundingStep, MatchContext, NinjutsuReturnCandidate, PaidCounterRemoval,
    PaidUnblockedDeparture, PaymentPlan, PaymentQuote, PaymentWindow, PreparedWard, Price,
    PriorityContext, ProvisionalCast, QuoteDomainUpdate, QuotedSlotDomain, ReadStage,
    ResolvedCounterLeg, SpendScope, StaticCastRule, StaticPermissionSource, TargetContext,
    ZoneDraft, ZoneProgress,
};

#[cfg(feature = "native-game")]
pub(crate) use np_rules_state_data::{attachments, combat, rules_profile, sba, state, wire};

#[cfg(feature = "native-game")]
pub(crate) mod effects {
    pub use np_rules_state_data::effects::*;
    pub mod action_permission_rules {
        pub use np_card_program::permission_spec::action_permission_rules::*;
    }
    pub mod cast_permissions {
        pub use crate::host::{
            CastProhibitionReason, CastRuleWorld, SpellCastHistoryEvent, SpellQueryView,
            StaticCastRule, StaticCastRuleSpecRuntime,
        };
        pub use np_card_program::permission_spec::cast_permissions::*;
    }
    pub mod static_permissions {
        pub use np_card_program::permission_spec::static_permissions::*;
        pub use crate::host::StaticPermissionSource;
    }
    pub mod siege_defeat {
        pub use np_card_program::vocabulary::siege::back_spell;
    }
}

#[cfg(feature = "native-game")]
pub(crate) mod artifacts {
    pub use crate::data_ext::CardDefinitionExt;
    pub use np_rules_state_data::artifacts::*;
}

#[cfg(feature = "native-game")]
pub(crate) mod events {
    pub use crate::host::{
        CommittedLibraryAction, CounterDirection, DepartureDemand, EventTimePhase, EventTimeStamp,
        ManaProductionProposal, PaidCounterRemoval, ResolvedCounterLeg, ZoneDraft, ZoneProgress,
    };
    pub use np_card_program::event_spec::Timing;
    pub use np_rules_state_data::events::departures::DepartureReceipt;
    pub use np_rules_state_data::events::*;

    use crate::artifacts::{CounterKind, ManaBundle, ManaCost};
    use crate::state::{ObjectRef, State};

    #[inline]
    pub fn journal(state: &State) -> &[Event] {
        &state.events.journal
    }

    #[inline]
    pub fn tail(state: &State) -> EventId {
        state.events.journal.last().map_or(EventId(0), |e| e.id)
    }

    #[inline]
    pub fn events_after(state: &State, cursor: EventId) -> &[Event] {
        let events = journal(state);
        &events[events.partition_point(|event| event.id <= cursor)..]
    }

    #[inline]
    pub fn event_at(state: &State, id: EventId) -> Option<&Event> {
        let events = journal(state);
        let idx = events.binary_search_by_key(&id, |event| event.id).ok()?;
        events.get(idx)
    }

    #[inline]
    pub fn departure(state: &State, reference: ObjectRef) -> Option<&DepartureReceipt> {
        use np_rules_state_data::events::departures::DepartureRow;
        state.events.departures.0.iter().rev().find_map(|row| match row {
            DepartureRow::Committed(receipt) if receipt.before.object == reference => {
                Some(receipt)
            }
            _ => None,
        })
    }

    #[inline]
    pub fn counter_name(kind: CounterKind) -> &'static str {
        kind.name()
    }

    pub fn exact_mana_cost_payment(spent: &ManaBundle, price: &ManaCost) -> bool {
        let mut excess = 0u64;
        for index in 0..6 {
            let paid = u64::from(spent[index]);
            let required = u64::from(price.colored[index]);
            if paid < required {
                return false;
            }
            excess = excess.saturating_add(paid - required);
        }
        excess == u64::from(price.generic)
    }
}

#[cfg(feature = "native-game")]
pub(crate) mod scheduler {
    pub use np_rules_state_data::scheduler::*;
    use crate::state::{SeatId, State};

    #[inline]
    pub fn turn(state: &State) -> &TurnState {
        &state.scheduler.turn
    }

    #[inline]
    pub fn stack(state: &State) -> &[StackEntry] {
        &state.scheduler.stack
    }

    #[inline]
    pub fn active_player(state: &State) -> SeatId {
        state.scheduler.turn.active
    }
}

#[cfg(feature = "native-game")]
pub(crate) mod layers {
    pub use crate::host::{
        ActiveAbilities, CastingSubject, CharacteristicRead, EffectiveCreature, MatchContext,
        ReadStage,
    };
    pub use np_rules_state_data::layers::*;

    use crate::artifacts::{AbilityDefinition, AbilityKind, CardDefinition, CardLayout, ManaCost};
    use crate::state::{FaceState, Zone};

    fn face_mana_value(cost: Option<ManaCost>, ordinary_spell: Option<&AbilityDefinition>) -> u32 {
        let Some(base) = cost else { return 0 };
        let extended = ordinary_spell
            .and_then(|ability| ability.costs.as_ref())
            .and_then(|cost| cost.extended_mana.as_ref());
        crate::artifacts::cost::checked_mana_cost_total_value(base, extended).unwrap_or(u32::MAX)
    }

    pub fn printed_mana_value(definition: &CardDefinition) -> u32 {
        face_mana_value(definition.mana_cost, definition.spell_ability())
    }

    pub fn printed_mana_value_for_face(def: &CardDefinition, face: FaceState, zone: Zone) -> u32 {
        let front_mv = printed_mana_value(def);
        let secondary_mv = || {
            def.secondary_face.as_ref().map_or(front_mv, |secondary| {
                let spell = secondary
                    .abilities
                    .iter()
                    .find(|ability| ability.kind == AbilityKind::Spell);
                face_mana_value(secondary.mana_cost, spell)
            })
        };
        match def.layout {
            CardLayout::Transform | CardLayout::Flip => front_mv,
            CardLayout::ModalDfc if face == FaceState::Back => secondary_mv(),
            CardLayout::Adventure | CardLayout::Prepare
                if face == FaceState::Back && zone == Zone::Stack =>
            {
                secondary_mv()
            }
            CardLayout::Split if zone == Zone::Stack && face == FaceState::Back => secondary_mv(),
            CardLayout::Split if zone != Zone::Stack && def.secondary_face.is_some() => {
                front_mv.saturating_add(secondary_mv())
            }
            _ => front_mv,
        }
    }
}

#[cfg(feature = "native-game")]
pub(crate) mod game {
    pub(crate) use crate::{
        actions, artifacts, attachments, combat, effects, events, layers, rules_profile, sba,
        scheduler, state, wire,
    };
    pub(crate) mod ext_prelude {
        pub(crate) use crate::data_ext::{
            ActionRuleModesExt, AttackRecipientExt, CardAccessExt, CardDefinitionExt,
            CharacteristicFactsExt, ChildManaExt, CombatStateExt, ConsumedPlayPermissionExt,
            CostDeclarationExt, DepartureReceiptExt, EventKindExt, PaidCostReceiptExt,
            PlayerAccessExt, StateAccessExt, ZoneDetailsExt, ZoneProposalExt,
        };
        pub(crate) use np_card_program::artifacts::cast_permissions::CastPermissionCardExt;
    }
}

#[cfg(feature = "native-game")]
#[path = "."]
pub(crate) mod actions {
    #[path = "activation.rs"]
    pub mod activation;
    #[path = "cast_offers.rs"]
    pub mod cast_offers;
    #[path = "cast_paths.rs"]
    pub mod cast_paths;
    #[path = "child_cast.rs"]
    pub mod child_cast;
    #[path = "commander_flashback.rs"]
    pub mod commander_flashback;
    #[path = "disguise.rs"]
    pub mod disguise;
    #[path = "exile_for_later.rs"]
    pub mod exile_for_later;
    #[path = "fixed_alternate.rs"]
    pub mod fixed_alternate;
    #[path = "graveyard_flashback.rs"]
    pub mod graveyard_flashback;
    #[path = "harmonize.rs"]
    pub mod harmonize;
    #[path = "land_entry.rs"]
    pub mod land_entry;
    #[path = "library_top_life.rs"]
    pub mod library_top_life;
    #[path = "prepared_cast.rs"]
    pub mod prepared_cast;
    #[path = "sneak.rs"]
    pub mod sneak;

    pub use crate::artifacts::cast_permissions::{CastMethod, CastPermission};
    pub use crate::artifacts::cost::{CostSpec, ObjectCost, PaidCostReceipt};
    pub use crate::artifacts::{AbilityKind, ActivationResult, CardDefinition, Catalog, ManaColor};
    pub use crate::host::{
        ActionOutcome, ActionsCastingHost, CharacteristicRead, EscapeSlotOffer, PaymentQuote,
        PriorityContext, QuoteDomainUpdate, QuotedSlotDomain, SpendScope, TargetContext,
    };
    pub use crate::state::{Card, ManaPool, ObjectRef, Player, SeatId, State, Zone};
    pub use crate::wire::{
        Action, ChoiceSlot, ChoiceValue, Error, ErrorCode, Offer, OfferId, Selection, Target,
    };
    pub use np_rules_state_data::actions::*;
    pub(crate) use crate::host::Price;
    pub(crate) const GIFT_PROMISE: &str = "gift_recipient";
    pub(crate) fn gift_options(actor: SeatId, seats: impl Iterator<Item = SeatId>) -> Vec<(SeatId, ChoiceValue)> {
        seats.filter(|seat| *seat != actor).map(|seat| (seat, ChoiceValue::Option { id: format!("opponent_{}", seat.0) })).collect()
    }
    pub(crate) fn spell_payment<'a>(host: &'a dyn ActionsCastingHost, state: &'a State, player: &'a Player, catalog: &'a Catalog, price: Price, scope: SpendScope, sources: &'a [funding::FundingGroup]) -> Result<payment::PaymentWindow<'a>, Error> {
        payment::PaymentWindow::for_player(host, state, player, catalog, scope, price, sources, None, catalog.schema_version() == 1)
    }
    pub(crate) mod cast_costs { pub use crate::host::{BuybackPrice, CastQuote}; }
    pub(crate) mod declaration {
        pub(crate) const X_SLOT: &str = "x";
        pub(crate) const KICKER_SLOT: &str = "kicker";
        pub(crate) const BUYBACK_SLOT: &str = "buyback";
        pub(crate) const BARGAIN_SLOT: &str = "bargain";
        pub(crate) use crate::host::DeclarationTerms as Terms;
        pub(crate) fn buyback_slot() -> crate::wire::ChoiceSlot {
            crate::wire::ChoiceSlot { id: BUYBACK_SLOT.into(), min: 0, max: 1, options: ["base", "pay"].map(|id| crate::wire::ChoiceValue::Option { id: id.into() }).to_vec() }
        }
        pub(crate) fn numeric_slot(id: String, maximum: u32) -> crate::wire::ChoiceSlot {
            super::payment::number_range_slot(id, 0, 0, maximum, None)
        }
        pub(crate) fn merge_payment_slots(all: &mut Vec<crate::wire::ChoiceSlot>, alternative: Vec<crate::wire::ChoiceSlot>) {
            for slot in alternative {
                if !all.iter().any(|existing| existing.id == slot.id) { all.push(slot); }
            }
        }
    }
    pub(crate) mod grouped_targets {
        pub(crate) use crate::host::DeclarationSlot;
        pub(crate) fn target_slot(group: crate::artifacts::action_targets::TargetGroupId) -> String { format!("target_group_{}", group.0) }
    }
    pub(crate) mod colored_life {
        pub(crate) fn is_slot(id: &str) -> bool { id.starts_with("colored_life_") }
    }
    pub(crate) mod printed_symbol {
        pub(crate) const SLOT: &str = "printed_mana_symbol";
        pub(crate) fn slot(payment: crate::artifacts::cost::PrintedSymbolPayment) -> crate::wire::ChoiceSlot {
            let value = match payment {
                crate::artifacts::cost::PrintedSymbolPayment::Mana { color } => crate::wire::ChoiceValue::Number { value: color.index() as u32 },
                crate::artifacts::cost::PrintedSymbolPayment::Life => crate::wire::ChoiceValue::Option { id: "pay_life".into() },
                crate::artifacts::cost::PrintedSymbolPayment::Aggregate { generic, colored: [w, u, b, r, g, c], snow, life } =>
                    crate::wire::ChoiceValue::Option { id: format!("aggregate:{generic}:{w},{u},{b},{r},{g},{c}:{snow}:{life}") },
            };
            crate::wire::ChoiceSlot { id: SLOT.into(), min: 0, max: 1, options: vec![value] }
        }
        pub(crate) fn matches_offer(offer: &crate::wire::Offer, payment: Option<crate::artifacts::cost::PrintedSymbolPayment>) -> bool {
            let mut offered = offer.choices.iter().filter(|choice| choice.id == SLOT);
            offered.next() == payment.map(slot).as_ref() && offered.next().is_none()
        }
    }
    pub(crate) mod activation_requirements {
        pub(crate) use crate::artifacts::activation_requirements::{ActivationSourcePayment, ManaAftermath, PaidCounterCost, PayerCostReceipt};
    }

    pub(crate) mod funding {
        pub use crate::host::{FundingGroup, FundingStep};
        pub(crate) const MAX_ORDERED_VISITS: usize = 200_000;
    }

    pub(crate) mod payment {
        pub use crate::host::{
            PaymentPlan, PaymentQuote, PaymentWindow, Price, QuoteDomainUpdate, QuotedSlotDomain,
        };
        pub(crate) fn number_range_slot(id: String, min: u16, minimum: u32, maximum: u32, suggested: Option<u32>) -> crate::wire::ChoiceSlot {
            crate::wire::ChoiceSlot { id, min, max: 1, options: vec![crate::wire::ChoiceValue::NumberRange { minimum, maximum, suggested }] }
        }
    }

    pub(crate) mod resources {
        pub use crate::host::{SpendContext, SpendScope};
    }

    pub(crate) mod object_payment {
        use crate::artifacts::cost::CostSlotId;
        pub(crate) use crate::host::LifeCostOrigin;
        const PREFIX: &str = "cost_";
        pub(crate) fn slot_name(slot: CostSlotId) -> String {
            format!("{PREFIX}{}", slot.0)
        }
    }

    pub(crate) mod offering {
        use crate::artifacts::cost::CostSlotId;
        use crate::state::ObjectRef;
        use crate::wire::{ChoiceValue, Offer};

        pub(crate) fn matches_offer(offer: &Offer, subject: ObjectRef) -> bool {
            let slot_id = super::object_payment::slot_name(CostSlotId(0));
            offer.choices.iter().any(|slot| {
                slot.id == slot_id
                    && slot.min == 1
                    && slot.max == 1
                    && slot.options == [ChoiceValue::CostObject { object: subject }]
            })
        }
    }

    pub(crate) const NOTE_SLOT: &str = "note";

    pub(crate) fn reject(message: &str) -> Error {
        Error::new(ErrorCode::IllegalAction, message)
    }

    pub(crate) fn definition<'a>(catalog: &'a Catalog, card: &Card) -> Result<&'a CardDefinition, Error> {
        catalog.card(&card.definition).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidArtifact,
                format!("Missing native definition for {}", card.definition),
            )
        })
    }

    pub(crate) fn live_player(state: &State, seat: SeatId) -> Result<&Player, Error> {
        state
            .player(seat)
            .ok()
            .filter(|player| player.in_game)
            .ok_or_else(|| reject("The acting seat is no longer in the game"))
    }

    pub(crate) fn add_offer(offers: &mut Vec<Offer>, action: Action, choices: Vec<ChoiceSlot>) -> Result<(), Error> {
        let id = u32::try_from(offers.len() + 1)
            .ok()
            .filter(|id| *id < u32::MAX)
            .ok_or_else(|| {
                Error::new(ErrorCode::InvalidState, "Priority offer ID space exhausted")
            })?;
        offers.push(Offer {
            id: OfferId(id),
            action,
            choices,
        });
        Ok(())
    }

    pub(crate) fn choice_values<'a>(selection: &'a Selection, slot: &str) -> &'a [ChoiceValue] {
        selection
            .choices
            .iter()
            .find(|entry| entry.slot == slot)
            .map_or(&[], |entry| entry.values.as_slice())
    }

    pub(crate) fn stack_note_slot(state: &State) -> Option<ChoiceSlot> {
        (state.rules_profile().edition()
            == crate::rules_profile::RulesEdition::StateAuthority)
            .then(|| ChoiceSlot {
                id: NOTE_SLOT.into(),
                min: 0,
                max: 1,
                options: vec![ChoiceValue::NonEmptyText],
            })
    }

    pub(crate) fn submitted_stack_note(state: &State, author: SeatId, selection: &Selection) -> Result<Option<StackNote>, Error> {
        match choice_values(selection, NOTE_SLOT) {
            [] => Ok(None),
            [value @ ChoiceValue::Text { text }]
                if stack_note_slot(state).is_some_and(|slot| slot.accepts(value)) =>
            {
                Ok(Some(StackNote {
                    author,
                    text: text.clone(),
                }))
            }
            _ => Err(Error::new(
                ErrorCode::InvalidSelection,
                "Expected one offered nonblank stack note",
            )),
        }
    }

    pub(crate) fn uses_native_mana_receipts(host: &dyn ActionsCastingHost, state: &State) -> bool {
        state.rules_profile().edition() == crate::rules_profile::RulesEdition::StateAuthority
            && host.has_event_time(state)
    }

    pub(crate) fn uses_native_prepayment_placement(host: &dyn ActionsCastingHost, state: &State) -> bool {
        use crate::data_ext::ActionRuleModesExt as _;
        uses_native_mana_receipts(host, state)
            && state.rules_profile().action_modes().cast_source_placement()
                == CastSourcePlacement::BeforePayment
    }
}
