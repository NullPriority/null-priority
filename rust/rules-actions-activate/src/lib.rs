#![forbid(unsafe_code)]
#![allow(missing_docs, unused_imports, dead_code, unreachable_pub)]
//! Battlefield and non-battlefield activation admission, pricing, offers,
//! stack commit, mana production, and undo, together with the shared host
//! boundary trait ([`host::ActionsCastingHost`]) and data extension traits
//! ([`data_ext`]).
//!
//! Extracted from `np-rules-actions-casting` to keep casting crates well
//! inside size budgets while preserving a strictly cycle-free
//! `np-rules-actions-casting -> np-rules-actions-activate` dependency edge.

#[cfg(feature = "native-game")]
pub use crate::actions::activation;
#[cfg(feature = "native-game")]
pub mod data_ext;
#[cfg(feature = "native-game")]
pub mod host;

#[cfg(feature = "native-game")]
pub use host::{
    ActionOutcome, ActionsCastingHost, ActiveAbilities, CastPath, CharacteristicRead,
    CommittedLibraryAction, CommittedPaymentReceipt, CounterDirection, DepartureDemand,
    EffectiveCreature, EnteringAttack, EntryAim, EventTimePhase, EventTimeStamp, FundingGroup,
    FundingStep, HarmonizeChoice, MatchContext, NinjutsuReturnCandidate, OfferedCastRoute,
    OriginAuthority, PaidCounterRemoval, PaidUnblockedDeparture, PaymentPlan, PaymentQuote,
    PaymentWindow, PendingLandPlay, Price, PriorityContext, ProvisionalCast, QuoteDomainUpdate,
    QuotedSlotDomain, ReadStage, ResolvedCounterLeg, SpendScope, StaticCastRule,
    StaticPermissionSource, TargetContext, ZoneDraft, ZoneProgress, offered_cast_route,
};

#[cfg(feature = "native-game")]
pub(crate) use np_rules_state_data::{attachments, combat, rules_profile, sba, state, wire};

#[cfg(feature = "native-game")]
pub mod effects {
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
        pub use crate::host::StaticPermissionSource;
        pub use np_card_program::permission_spec::static_permissions::*;
    }
    pub mod siege_defeat {
        pub use np_card_program::vocabulary::siege::back_spell;
    }
}

#[cfg(feature = "native-game")]
pub mod artifacts {
    pub use crate::data_ext::CardDefinitionExt;
    pub use np_rules_state_data::artifacts::*;
}

#[cfg(feature = "native-game")]
pub mod events {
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
pub mod scheduler {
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
pub mod layers {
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
pub mod actions {
    #[path = "activation/mod.rs"]
    pub mod activation;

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
    pub use crate::host::Price;

    pub const GIFT_PROMISE: &str = "gift_recipient";
    pub fn gift_options(
        actor: SeatId,
        seats: impl Iterator<Item = SeatId>,
    ) -> Vec<(SeatId, ChoiceValue)> {
        seats
            .filter(|seat| *seat != actor)
            .map(|seat| {
                (
                    seat,
                    ChoiceValue::Option {
                        id: format!("opponent_{}", seat.0),
                    },
                )
            })
            .collect()
    }
    pub fn spell_payment<'a>(
        host: &'a dyn ActionsCastingHost,
        state: &'a State,
        player: &'a Player,
        catalog: &'a Catalog,
        price: Price,
        scope: SpendScope,
        sources: &'a [funding::FundingGroup],
    ) -> Result<payment::PaymentWindow<'a>, Error> {
        payment::PaymentWindow::for_player(
            host,
            state,
            player,
            catalog,
            scope,
            price,
            sources,
            None,
            catalog.schema_version() == 1,
        )
    }
    pub mod cast_costs {
        pub use crate::host::{BuybackPrice, CastQuote};
    }
    pub mod declaration {
        pub const X_SLOT: &str = "x";
        pub const KICKER_SLOT: &str = "kicker";
        pub const BUYBACK_SLOT: &str = "buyback";
        pub const BARGAIN_SLOT: &str = "bargain";
        pub use crate::host::DeclarationTerms as Terms;
        pub fn buyback_slot() -> crate::wire::ChoiceSlot {
            crate::wire::ChoiceSlot {
                id: BUYBACK_SLOT.into(),
                min: 0,
                max: 1,
                options: ["base", "pay"]
                    .map(|id| crate::wire::ChoiceValue::Option { id: id.into() })
                    .to_vec(),
            }
        }
        pub fn numeric_slot(id: String, maximum: u32) -> crate::wire::ChoiceSlot {
            super::payment::number_range_slot(id, 0, 0, maximum, None)
        }
        pub fn merge_payment_slots(
            all: &mut Vec<crate::wire::ChoiceSlot>,
            alternative: Vec<crate::wire::ChoiceSlot>,
        ) {
            for slot in alternative {
                if !all.iter().any(|existing| existing.id == slot.id) {
                    all.push(slot);
                }
            }
        }
    }
    pub mod grouped_targets {
        pub use crate::host::DeclarationSlot;
        pub fn target_slot(group: crate::artifacts::action_targets::TargetGroupId) -> String {
            format!("target_group_{}", group.0)
        }
    }
    pub mod colored_life {
        pub fn is_slot(id: &str) -> bool {
            id.starts_with("colored_life_")
        }
    }
    pub mod printed_symbol {
        pub const SLOT: &str = "printed_mana_symbol";
        pub fn slot(
            payment: crate::artifacts::cost::PrintedSymbolPayment,
        ) -> crate::wire::ChoiceSlot {
            let value = match payment {
                crate::artifacts::cost::PrintedSymbolPayment::Mana { color } => {
                    crate::wire::ChoiceValue::Number {
                        value: color.index() as u32,
                    }
                }
                crate::artifacts::cost::PrintedSymbolPayment::Life => {
                    crate::wire::ChoiceValue::Option {
                        id: "pay_life".into(),
                    }
                }
                crate::artifacts::cost::PrintedSymbolPayment::Aggregate {
                    generic,
                    colored: [w, u, b, r, g, c],
                    snow,
                    life,
                } => crate::wire::ChoiceValue::Option {
                    id: format!("aggregate:{generic}:{w},{u},{b},{r},{g},{c}:{snow}:{life}"),
                },
            };
            crate::wire::ChoiceSlot {
                id: SLOT.into(),
                min: 0,
                max: 1,
                options: vec![value],
            }
        }
        pub fn matches_offer(
            offer: &crate::wire::Offer,
            payment: Option<crate::artifacts::cost::PrintedSymbolPayment>,
        ) -> bool {
            let mut offered = offer.choices.iter().filter(|choice| choice.id == SLOT);
            offered.next() == payment.map(slot).as_ref() && offered.next().is_none()
        }
    }
    pub mod activation_requirements {
        pub use crate::artifacts::activation_requirements::{
            ActivationSourcePayment, ManaAftermath, PaidCounterCost, PayerCostReceipt,
        };
    }
    pub mod funding {
        pub use crate::host::{FundingGroup, FundingStep};
        pub const MAX_ORDERED_VISITS: usize = 200_000;
    }
    pub mod payment {
        pub use crate::host::{
            PaymentPlan, PaymentQuote, PaymentWindow, Price, QuoteDomainUpdate, QuotedSlotDomain,
        };
        pub fn number_range_slot(
            id: String,
            min: u16,
            minimum: u32,
            maximum: u32,
            suggested: Option<u32>,
        ) -> crate::wire::ChoiceSlot {
            crate::wire::ChoiceSlot {
                id,
                min,
                max: 1,
                options: vec![crate::wire::ChoiceValue::NumberRange {
                    minimum,
                    maximum,
                    suggested,
                }],
            }
        }
    }
    pub mod resources {
        pub use crate::host::{SpendContext, SpendScope};
    }
    pub mod object_payment {
        use crate::artifacts::cost::CostSlotId;
        pub use crate::host::LifeCostOrigin;
        const PREFIX: &str = "cost_";
        pub fn slot_name(slot: CostSlotId) -> String {
            format!("{PREFIX}{}", slot.0)
        }
    }
    pub mod offering {
        use crate::artifacts::cost::CostSlotId;
        use crate::state::ObjectRef;
        use crate::wire::{ChoiceValue, Offer};

        pub fn matches_offer(offer: &Offer, subject: ObjectRef) -> bool {
            let slot_id = super::object_payment::slot_name(CostSlotId(0));
            offer.choices.iter().any(|slot| {
                slot.id == slot_id
                    && slot.min == 1
                    && slot.max == 1
                    && slot.options == [ChoiceValue::CostObject { object: subject }]
            })
        }
    }

    pub const NOTE_SLOT: &str = "note";

    pub fn reject(message: &str) -> Error {
        Error::new(ErrorCode::IllegalAction, message)
    }

    pub fn definition<'a>(catalog: &'a Catalog, card: &Card) -> Result<&'a CardDefinition, Error> {
        catalog.card(&card.definition).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidArtifact,
                format!("Missing native definition for {}", card.definition),
            )
        })
    }

    pub fn live_player(state: &State, seat: SeatId) -> Result<&Player, Error> {
        state
            .player(seat)
            .ok()
            .filter(|player| player.in_game)
            .ok_or_else(|| reject("The acting seat is no longer in the game"))
    }

    pub fn add_offer(
        offers: &mut Vec<Offer>,
        action: Action,
        choices: Vec<ChoiceSlot>,
    ) -> Result<(), Error> {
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

    pub fn choice_values<'a>(selection: &'a Selection, slot: &str) -> &'a [ChoiceValue] {
        selection
            .choices
            .iter()
            .find(|entry| entry.slot == slot)
            .map_or(&[], |entry| entry.values.as_slice())
    }

    pub fn stack_note_slot(state: &State) -> Option<ChoiceSlot> {
        (state.rules_profile().edition()
            == crate::rules_profile::RulesEdition::StateAuthority)
            .then(|| ChoiceSlot {
                id: NOTE_SLOT.into(),
                min: 0,
                max: 1,
                options: vec![ChoiceValue::NonEmptyText],
            })
    }

    pub fn submitted_stack_note(
        state: &State,
        author: SeatId,
        selection: &Selection,
    ) -> Result<Option<StackNote>, Error> {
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

    pub fn uses_native_mana_receipts(host: &dyn ActionsCastingHost, state: &State) -> bool {
        state.rules_profile().edition() == crate::rules_profile::RulesEdition::StateAuthority
            && host.has_event_time(state)
    }

    pub fn uses_native_prepayment_placement(host: &dyn ActionsCastingHost, state: &State) -> bool {
        use crate::data_ext::ActionRuleModesExt as _;
        uses_native_mana_receipts(host, state)
            && state.rules_profile().action_modes().cast_source_placement()
                == CastSourcePlacement::BeforePayment
    }
}
