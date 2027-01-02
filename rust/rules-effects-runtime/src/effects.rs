//! Extracted effects orchestration parameterized over [`EffectsRuntimeCallbacks`].
#![allow(unused_imports, unused_variables, dead_code, clippy::all)]

use np_card_program::artifacts::cost::ModeId;
use np_card_program::artifacts::effect_operands::CanonicalEffect;
use np_card_program::artifacts::instruction::*;
use np_card_program::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use np_card_program::artifacts::library::LibraryInstruction;
use np_card_program::artifacts::quantity::AmountExpr;
use np_rules_state_data::artifacts::Catalog;
use np_card_program::artifacts::{
    AbilityDefinition, AbilityId, AbilityKind, CardId, CardType, CounterKind,
    Keyword, ManaColor, ManaCost, ObjectPredicate, Operation, RecipientRef, TargetRequirement,
};
use np_rules_effects_dispatch::targets::SpliceStep;
use np_rules_effects_private::private_selection::{AuthorizedPrivatePrompt, PrivateOperand};
use np_rules_effects_library::library::AuthorizedLibraryPrompt;
use np_rules_effects_rules::host::ResolutionPaymentAnswer as RResolutionPaymentAnswer;
use np_rules_state_data::actions::ResolutionManaRequest;
use np_rules_state_data::artifacts::cost::ModeId as _ModeId;
use np_rules_combat::attachments::PreparedAuraAttachment;
use np_rules_state_data::effects::{ApprovedOptional, ChooseDamageSourceRequest, EffectContinuation, InstructionFrame, PendingInstruction};
use np_rules_state_data::events::{self as ev_data, EventError, EventId, EventKind, ZoneArrival, ZoneChoice, ZoneOptions, ZoneProposal};
use np_rules_state_data::scheduler::{NativeDecisionReceipt, StackEntry};
use np_rules_state_data::state::{ObjectRef, PrivateZoneScope, SeatId, StackId, State, Zone};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Offer, Selection, Target};
use np_rules_events_domains::counters::{CounterDirection, ResolvedCounterLeg};
use np_rules_events_domains::damage::DamageProgress;
use np_rules_events_core::subscriptions::DrawMode;
use np_rules_events_domains::draw_progress::DrawResult;
use np_rules_events_domains::life::{LifeBatch, LifeGainPlan};
use np_rules_events_departures::events::destruction_regeneration::DestructionProgress;
use np_rules_events_zones::events::zone::ZoneProgress;

use crate::callbacks::EffectsRuntimeCallbacks;
use crate::events_shim as events;
use crate::layers_shim as layers;
use crate::shims::*;
use crate::shims::basic_land_type::RequestExt;
use crate::shims::bounded_hand_cast::BoundedHandCastRequestExt;
use crate::shims::cast_targeted_graveyard::CastTargetedGraveyardRequestExt;
use crate::shims::champion::ChampionRequestExt;
use crate::shims::choose_graveyard_return::ChooseOpponentRequestExt;
use crate::shims::choose_graveyard_return::ChooseGraveyardReturnRequestExt;
use crate::shims::choose_mana::ChooseManaRequestExt;
use crate::shims::choose_option::ChooseOptionRequestExt;
use crate::shims::choose_untap_lands::ChooseUntapLandsChoiceExt;
use crate::shims::cipher::EncodeRequestExt;
use crate::shims::cipher::EncodeMoveExt;
use crate::shims::cipher::CopyRequestExt;
use crate::shims::clash::RequestExt2;
use crate::shims::committed_sacrifice::SacrificeChoiceExt;
use crate::shims::committed_sacrifice::CommittedSacrificePendingExt;
use crate::shims::controlled_attachment_set::ControlledAttachmentChoiceExt;
use crate::shims::copy_retarget::CopyRetargetRequestExt;
use crate::shims::counter_kind_choice::RuleExt;
use crate::shims::counter_kind_choice::CounterKindChoiceExt;
use crate::shims::counter_placement::CounterRemovalChoiceExt;
use crate::shims::creature_type::RequestExt3;
use crate::shims::cumulative_upkeep::RequestExt4;
use crate::shims::cumulative_upkeep::ObjectRequestExt;
use crate::shims::cumulative_upkeep::LifeRequestExt;
use crate::shims::cumulative_upkeep::ManaRequestExt;
use crate::shims::death_returns::AuraReturnExt;
use crate::shims::delayed::DelayClockExt;
use crate::shims::delayed::DelayedCleanupKindExt;
use crate::shims::delayed::RegistrationExt;
use crate::shims::delayed::DelayedTriggerExt;
use crate::shims::designations::DayNightDesignationExt;
use crate::shims::designations::DesignationStateExt;
use crate::shims::discard_draw_up_to::DiscardDrawUpToChoiceExt;
use crate::shims::discard_hands::RequestExt5;
use crate::shims::discard_hands::DiscardHandsMoveExt;
use crate::shims::discover::DiscoverRequestExt;
use crate::shims::discover::DiscoverMoveExt;
use crate::shims::draws::DrawHoldExt;
use crate::shims::dungeon::RequestExt6;
use crate::shims::dungeon::DungeonVisitExt;
use crate::shims::dungeon::DungeonJourneyExt;
use crate::shims::dungeon::DungeonStateExt;
use crate::shims::dungeon::VentureRoomRequestExt;
use crate::shims::exile_top_choose::ChooseExiledForPlayRequestExt;
use crate::shims::exploit::ExploitRequestExt;
use crate::shims::gain_control::ControlEffectExt;
use crate::shims::library::LibraryRequestExt;
use crate::shims::library_piles::RoundExt;
use crate::shims::library_piles::WindowExt;
use crate::shims::library_piles::PileRequestExt;
use crate::shims::optional::OptionalManaRequestExt;
use crate::shims::optional::OptionalRequestExt;
use crate::shims::optional::OptionalBranchExt;
use crate::shims::optional_payment::OptionalPaymentRequestExt;
use crate::shims::own_commander::ReturnOwnCommanderRequestExt;
use crate::shims::own_commander::OwnedCommanderManaValueRequestExt;
use crate::shims::private_selection::RevealedHandExt;
use crate::shims::private_selection::HandInspectionRequestExt;
use crate::shims::private_selection::HandInspectionMoveExt;
use crate::shims::private_selection::TargetLibraryInspectionRequestExt;
use crate::shims::private_selection::TargetLibraryInspectionMoveExt;
use crate::shims::private_selection::PrivateOperandExt;
use crate::shims::private_selection::PrivateChoiceExt;
use crate::shims::private_selection::PrivateChoiceExt2;
use crate::shims::private_selection::PrivateMoveExt;
use crate::shims::private_selection::ApnapChoiceExt;
use crate::shims::private_selection::ApnapMoveExt;
use crate::shims::proliferate::ProliferateChoiceExt;
use crate::shims::put_graveyard_targets_in_library::PutGraveyardTargetsInLibraryChoiceExt;
use crate::shims::reanimation_riders::ArrivalKeywordChoiceExt;
use crate::shims::reveal_colored_hand::RevealColoredHandChoiceExt;
use crate::shims::search_departed_name::RequestExt7;
use crate::shims::search_named::SearchNamedRequestExt;
use crate::shims::search_partition::PresentationExt;
use crate::shims::search_partition::RequestExt8;
use crate::shims::soulbond::SoulbondRequestExt;
use crate::shims::spell_names::ResolvingSpellNamesExt;
use crate::shims::spell_names::SpellNameLedgerExt;
use crate::shims::tempt::RingStateExt;
use crate::shims::tempt::RingBearerRequestExt;
use crate::shims::throne::ThroneRequestExt;
use crate::shims::time_travel::TimeTravelChoiceExt;
use crate::shims::tokens::AttackingTokenRequestExt;
use crate::shims::tomb::TombRequestExt;
use crate::shims::venture_wizard::WizardOfferExt;
use crate::types::cause;
use np_rules_state::{StateCountersExt, StateCountersExt2, StateEntryDesignationExt, StateExileLinksExt, StateGoadExt, CardLegacyExt, StateLegacyExt, LegacyPriorityAuthorityExt, StateLibraryExt, StateLibraryDisclosureExt, StateLinksExt, StateManaExt, StateObjectFormsExt, CardObjectsExt, StateObjectsExt, PlayPermissionDurationExt, ExileDesignationKindExt, GraveyardCastKindExt, TemporaryCastTimingGrantExt, ConsumedPlayPermissionExt, StatePlayPermissionsExt, PlayerCountersExt, StatePlayerCountersExt, StatePreparationExt, StatePrivateDomainsExt, StateRegistrationExt, GameConfigRegistrationExt, StateRngExt, StateTransactionExt, PlayerUpkeepClockExt, StateUpkeepClockExt, CardExt, PlayerExt, GameConfigExt, StateExt, StatePureExt, StateExileLinksPureExt, StateGoadPureExt, StateLibraryPureExt, StateLibraryDisclosurePureExt, StateLinksPureExt, StateManaPureExt, StateObjectFormsPureExt, StateObjectsPureExt, StatePlayPermissionsPureExt, StateRegistrationPureExt };
use np_rules_events_zones::{ZoneProposalExt, ZoneChoiceKindExt, ZoneDepartureZoneExt, ZoneBasisExt, ZoneContinuationExt, ZoneOptionsExt, EventKindExt, ZoneDetailsZoneExt, EventStateExt, PaidEntryHasteExt, EntryPlanExt};
use np_rules_layers::{SourceContinuityHistoryExt, CharacteristicFactsExt, CopyValuesExt, TimedModifierExt, PhasingLifecycleExt, PhaseReturnExt, PhasingRecordExt, SoulbondPairExt, PermanentStatusesExt};
use crate::types::{
    self, EffectDecision, EffectProgress, InstructionFrameExt, InstructionOutcome,
    ChooseDamageSourceRequestExt, PendingInstructionExt,
    completed, core_to_rt_progress, d_to_rt_progress, effect_error, invalid_state,
    match_context, pending_effect, perm_to_rt_progress, to_core_outcome,
};

pub fn continuation_bounded_hand_cast_request(effect: &EffectContinuation) -> Option<&bounded_hand_cast::BoundedHandCastRequest> {
        match &effect.pending {
            PendingInstruction::BoundedHandCast { request } => Some(request),
            _ => None,
        }
    }
pub fn continuation_optional_effect_body<'a, C: EffectsRuntimeCallbacks>(
        cb: &C,
        effect: &EffectContinuation,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Option<&'a [Operation]> {
        let PendingInstruction::Optional { request } = &effect.pending else {
            return None;
        };
        if effect.branch.is_some() || !effect.frame.matches_entry(entry) {
            return None;
        }
        let parent = if let Some(path) = &effect.instruction_path {
            let Operation::OptionalControlled { optional } =
                path::operation_at(cb, catalog, entry, path).ok()?
            else {
                return None;
            };
            optional
        } else {
            optional_parent(cb, catalog, entry).ok()?
        };
        request.validate(entry, parent).ok()?;
        Some(&parent.body)
    }
pub fn continuation_pending_child_cast_offers<C: EffectsRuntimeCallbacks>(cb: &C,
        effect: &EffectContinuation, state: &State, catalog: &Catalog, entry: &StackEntry,
    ) -> Result<Vec<Offer>, Error> {
        match &effect.pending {
            PendingInstruction::Discover { request } => request.declared_offers(&crate::flow_adapter(cb), state, catalog, entry),
            PendingInstruction::WizardCast { request } => request.declared_offers(&crate::flow_adapter(cb), state, catalog, entry),
            PendingInstruction::CipherCopy { request } => Ok(request.offer(&crate::flow_adapter(cb), state, catalog, entry)?.into_iter().collect()),
            _ => Ok(Vec::new()),
        }
    }
pub fn continuation_quote_pending_child_cast<C: EffectsRuntimeCallbacks>(cb: &C,
        effect: &EffectContinuation, state: &State, catalog: &Catalog, entry: &StackEntry,
        offer: &Offer, prefix: &Selection,
    ) -> Result<np_rules_effects_dispatch::host::OpaqueValue, Error> {
        validate_continuation_binding(cb, state, catalog, entry, effect)?;
        match &effect.pending {
            PendingInstruction::Discover { request } => request.quote_declared(&crate::flow_adapter(cb), state, catalog, entry, offer, prefix)
                .map(|q| np_rules_effects_dispatch::host::OpaqueValue(q.0)),
            PendingInstruction::WizardCast { request } => {
                if !request.declared_offers(&crate::flow_adapter(cb), state, catalog, entry)?.contains(offer) {
                    return Err(invalid_state("Mad Wizard cast is outside its saved declaration"));
                }
                let child_req = <np_rules_effects_rules::venture_wizard::WizardOffer as np_rules_effects_rules::WizardOfferExt>::request_for(state, catalog, &offer.action)?;
                let child_req = np_rules_effects_rules::host::ChildRequest {
                    source: child_req.source,
                    origin: child_req.origin,
                    limit: child_req.limit,
                    authority: child_req.authority,
                };
                cb.scheduler_child_cast_quote_declared_opaque(state, catalog, entry, child_req, prefix)
            }
            PendingInstruction::CipherCopy { request } => {
                let mut projection = state.clone();
                let child_req = request.prepare(&crate::flow_adapter(cb), &mut projection)?;
                let child_req = np_rules_effects_rules::host::ChildRequest {
                    source: child_req.source,
                    origin: child_req.origin,
                    limit: child_req.limit,
                    authority: child_req.authority,
                };
                cb.scheduler_child_cast_quote_declared_opaque(&projection, catalog, entry, child_req, prefix)
            }
            _ => Err(invalid_state("Expected a pending copy or Discover cast")),
        }
    }
pub fn continuation_miracle_reveal_source(effect: &EffectContinuation) -> Option<ObjectRef> {
        let PendingInstruction::Draw { request } = &effect.pending else { return None };
        request.miracle_reveal_source()
    }
pub fn continuation_choice_slots<C: EffectsRuntimeCallbacks>(cb: &C,
        effect: &EffectContinuation,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        let scoped = modal_occurrence::frame(cb, catalog, entry)?;
        let entry = scoped.as_ref().unwrap_or(entry);
        Ok(vec![match &effect.pending {
            PendingInstruction::Damage { continuation }
            | PendingInstruction::DamageThenReanimate { continuation, .. } => {
                cb.scheduler_damage_replacement_slot(&continuation.choice)
            }
            PendingInstruction::Zone { continuation }
            | PendingInstruction::ChampionMove { continuation, .. }
            | PendingInstruction::RevealedEntry { continuation, .. } => {
                cb.scheduler_zone_choice_slot(&continuation.choice)?
            }
            PendingInstruction::RecycleGraveyards { request } => {
                cb.scheduler_zone_choice_slot(&request.continuation.choice)?
            }
            PendingInstruction::PrivateMove { request } => {
                cb.scheduler_zone_choice_slot(request.choice())?
            }
            PendingInstruction::ApnapMove { request } => {
                cb.scheduler_zone_choice_slot(request.choice())?
            }
            PendingInstruction::Draw { request } => request.slot(&crate::flow_adapter(cb), state, catalog)?,
            PendingInstruction::SeatDrawOffer { seat } => seat_draw_offer::slot(cb, state, catalog, entry, *seat)?,
            PendingInstruction::Private { request } => {
                let cards = request.slot(&crate::board_adapter(cb), state, catalog, entry)?;
                let placement = if cards.options.is_empty() { None } else {
                    request.placement_slot(&crate::board_adapter(cb), state, catalog)?
                };
                let order = request.bottom_order_slot(&cards)?;
                return Ok(std::iter::once(cards).chain(placement).chain(order).collect());
            }
            PendingInstruction::Apnap { request } => return request.slots(&crate::board_adapter(cb), state, catalog, entry),
            PendingInstruction::Tomb { request } => request.slot(&crate::board_adapter(cb), state, catalog, entry)?,
            PendingInstruction::Throne { request } => request.slot(&crate::flow_adapter(cb), state, catalog, entry)?,
            PendingInstruction::CommittedSacrifice { request } => request.slot(&crate::board_adapter(cb), state, catalog, entry)?,
            PendingInstruction::AuraReturn { request } => request.slot(&crate::board_adapter(cb))?,
            PendingInstruction::RevealedAura { choice, .. } => target_reveal::aura_slot(choice),
            PendingInstruction::Soulbond { request } => {
                request.validate(&crate::board_adapter(cb), state, catalog, entry)?;
                request.slot()
            }
            PendingInstruction::CipherEncode { request } => request.slot(),
            PendingInstruction::CipherCopy { .. } => cipher::decline_slot(),
            PendingInstruction::CipherMove { request } => cb.scheduler_zone_choice_slot(&request.continuation.choice)?,
            PendingInstruction::Champion { request } => {
                let Operation::ChooseChampionExile { predicate, .. } = continuation_operation(
                    cb, catalog, entry, effect.instruction_path.as_ref(), effect.branch,
                )? else {
                    return Err(invalid_state("champion offer lost its authored effect"));
                };
                request.validate(&crate::board_adapter(cb), state, catalog, entry, predicate)?;
                request.slot()
            }
            PendingInstruction::ChooseAttackingTokenDestinations { request } => {
                let operation = continuation_operation(
                    cb, catalog,
                    entry,
                    effect.instruction_path.as_ref(),
                    effect.branch,
                )?;
                request.validate(&crate::board_adapter(cb), state, catalog, entry, operation)?;
                return Ok(request.choice_slots(&crate::board_adapter(cb)));
            }
            PendingInstruction::Echo { request }
            | PendingInstruction::CounterPayment { request }
            | PendingInstruction::CumulativeUpkeep { request }
            | PendingInstruction::Extort { request } => {
                return cb.actions_resolution_mana_slots(state, catalog, request);
            }
            PendingInstruction::CumulativeUpkeepLife { request } => request.slot(state, catalog, entry)?,
            PendingInstruction::CumulativeUpkeepAddMana { request } => request.slot(),
            PendingInstruction::CumulativeUpkeepUnits { request } => {
                return request.slots(&crate::flow_adapter(cb), state, catalog, entry);
            }
            PendingInstruction::CumulativeUpkeepObjects { request } => {
                return request.slots(&crate::flow_adapter(cb), state, catalog, entry);
            }
            PendingInstruction::OptionalMana { request } => {
                request.validate_operation(&crate::board_adapter(cb), state, catalog, entry)?;
                return cb.actions_resolution_mana_slots(state, catalog, request.mana_request());
            }
            PendingInstruction::OptionalPayment { request } => {
                let Operation::OfferOptionalPayment { payer, cost, .. } =
                    path::operation_at(cb, catalog, entry, request.path())?
                else {
                    return Err(invalid_state(
                        "optional payment continuation lost its authored parent",
                    ));
                };
                return request.slots(&crate::board_adapter(cb), state, catalog, entry, payer, cost);
            }
            PendingInstruction::RemoveCounters { request } => request.slot(),
            PendingInstruction::ChooseMana { request } => request.slot()?,
            PendingInstruction::ChooseOption { request } => request.slot(&crate::board_adapter(cb), state, catalog, entry)?,
            PendingInstruction::PublicLibraryPiles { request } => request.slot(&crate::flow_adapter(cb), state, catalog, entry)?,
            PendingInstruction::CopyRetarget { request } => {
                return request.slots(&crate::board_adapter(cb), state, catalog, entry);
            }
            // Multi-seat APNAP requires a public choice event journal in events.rs;
            // passing &[] fails closed on any non-empty answered vector during restore.
            PendingInstruction::CreatureType { request } => {
                request.slot(&crate::board_adapter(cb), state, catalog, entry, &[])?
            }
            PendingInstruction::BasicLandType { request } => {
                request.slot(&crate::board_adapter(cb), state, catalog, entry)?
            }
            PendingInstruction::OptionalHandRedraw { request } => {
                request.validate(&crate::flow_adapter(cb), state, catalog, entry)?;
                request.slot()
            }
            PendingInstruction::DiscardHandsMove { request } => {
                cb.scheduler_zone_choice_slot(request.choice())?
            }
            PendingInstruction::DiscardDrawUpTo { request } => {
                request.slot(state, entry)?
            }
            PendingInstruction::HandInspection { request } => {
                request.slot(&crate::board_adapter(cb), state, catalog, entry)?
            }
            PendingInstruction::HandInspectionMove { request } => {
                cb.scheduler_zone_choice_slot(request.choice())?
            }
            PendingInstruction::TargetLibraryInspection { request } => {
                request.slot(&crate::board_adapter(cb), state, catalog, entry)?
            }
            PendingInstruction::TargetLibraryInspectionMove { request } => {
                cb.scheduler_zone_choice_slot(request.choice())?
            }
            PendingInstruction::Exploit { request } => {
                request.validate(&crate::board_adapter(cb), state, catalog, entry)?;
                request.slot()
            }
            PendingInstruction::ExploitZone { continuation, .. }
            | PendingInstruction::GraveyardReturnZone { continuation }
            | PendingInstruction::GraveyardReturnDrawZone { continuation, .. } => {
                cb.scheduler_zone_choice_slot(&continuation.choice)?
            }
            PendingInstruction::ChooseGraveyardOpponent { request } => {
                request.validate(state, entry)?;
                request.slot()
            }
            PendingInstruction::ChooseGraveyardReturn { request } => {
                request.validate(&crate::board_adapter(cb), state, catalog, entry)?;
                request.slot()
            }
            PendingInstruction::Proliferate { request } => request.slot(&crate::board_adapter(cb), state, entry)?,
            PendingInstruction::ReturnKeywordCounterChoice { request } => {
                request.validate(&crate::board_adapter(cb), state, entry)?;
                request.slot()
            }
            PendingInstruction::AdjustTargetCounterKinds { request } => {
                let operation = continuation_operation(
                    cb, catalog, entry, effect.instruction_path.as_ref(), effect.branch,
                )?;
                if !matches!(operation, Operation::AdjustTargetCounterKinds | Operation::AdjustOneTargetCounter { .. }) {
                    return Err(invalid_state("counter choice lost its instruction"));
                }
                request.validate(&crate::board_adapter(cb), state, catalog, entry, counter_kind_choice::Rule::for_operation(operation))?;
                request.slot()?
            }
            PendingInstruction::TimeTravel { request } => return request.slots(&crate::board_adapter(cb), state, entry),
            PendingInstruction::ChooseUntapLands { request } => {
                request.slot(&crate::board_adapter(cb), state, catalog, entry)?
            }
            PendingInstruction::DungeonCreatureUntap { request } => request.slot(&crate::flow_adapter(cb), state, catalog, entry)?,
            PendingInstruction::RevealColoredHand { request } => {
                request.slot(&crate::board_adapter(cb), state, catalog, entry)?
            }
            PendingInstruction::SearchNamed { request } => request.slot(&crate::board_adapter(cb), state, catalog, entry)?,
            PendingInstruction::SearchDepartedName { request } => request.slot(&crate::board_adapter(cb), state, catalog, entry)?,
            PendingInstruction::SearchPartition { request } => request.slot(&crate::board_adapter(cb), state, catalog, entry)?,
            PendingInstruction::Clash { request } => request.slot(&crate::flow_adapter(cb), state, catalog, entry)?,
            PendingInstruction::RingBearerChoice { request } => {
                request.validate(&crate::flow_adapter(cb), state, catalog, entry.object.controller)?;
                request.slot()
            }
            PendingInstruction::VentureRoomChoice { request } => {
                let dungeon_state = state.dungeon_state.as_ref().cloned().unwrap_or_default();
                request.validate(state, &dungeon_state, request.actor())?;
                request.slot()
            }
            PendingInstruction::ControlledAttachmentSet { request } => request.slot(&crate::board_adapter(cb), state, catalog, entry)?,
            PendingInstruction::PutGraveyardTargetsInLibrary { request } => request.slot(&crate::board_adapter(cb), state, entry)?,
            PendingInstruction::Connive {
                actor,
                count,
                domain,
                ..
            } => {
                if domain.actor() != *actor
                    || domain.owner() != *actor
                    || domain.scope() != PrivateZoneScope::Hand
                {
                    return Err(invalid_state(
                        "connive discard lost its authorized hand scope",
                    ));
                }
                let offered = domain.subjects();
                let exact = offered.len().min(*count as usize);
                let bound = u16::try_from(exact)
                    .map_err(|_| invalid_state("connive discard count exceeds wire bound"))?;
                ChoiceSlot {
                    id: cb.scheduler_reply_selection_cards_slot_id().into(),
                    min: bound,
                    max: bound,
                    options: offered
                        .iter()
                        .copied()
                        .map(|object| ChoiceValue::Target {
                            target: Target::Object { object },
                        })
                        .collect(),
                }
            }
            PendingInstruction::FaceDownChoice { actor,domain,.. } => {
                if domain.owner()!=*actor || domain.actor()!=*actor || *actor!=entry.object.controller
                    || domain.subjects().is_empty() { return Err(invalid_state("foreign face-down prompt")); }
                state.validate_private_selection(domain,&[])?;
                let count = match domain.scope() {
                    PrivateZoneScope::Hand => 1,
                    PrivateZoneScope::LibraryTop { requested:5 } => domain.subjects().len().min(2) as u16,
                    _ => return Err(invalid_state("unknown face-down domain")),
                };
                ChoiceSlot {
                    id:cb.scheduler_reply_selection_cards_slot_id().into(), min:count, max:count,
                    options:domain.subjects().iter().copied().map(|object|
                        ChoiceValue::Target { target:Target::Object { object } }).collect(),
                }
            }
            PendingInstruction::ManifestDread { actor, domain, .. } => {
                if domain.actor() != *actor
                    || domain.owner() != *actor
                    || domain.scope() != (PrivateZoneScope::LibraryTop { requested: 2 })
                    || domain.subjects().len() != 2
                {
                    return Err(invalid_state(
                        "manifest dread lost its authorized top-2 library scope",
                    ));
                }
                ChoiceSlot {
                    id: cb.scheduler_reply_selection_cards_slot_id().into(),
                    min: 1,
                    max: 1,
                    options: domain
                        .subjects()
                        .iter()
                        .copied()
                        .map(|object| ChoiceValue::Target {
                            target: Target::Object { object },
                        })
                        .collect(),
                }
            }
            PendingInstruction::AmassArmy { candidates, .. }
            | PendingInstruction::BolsterTie { candidates, .. }
            | PendingInstruction::PopulateChoice { candidates, .. } => ChoiceSlot {
                id: cb.scheduler_reply_selection_cards_slot_id().into(),
                min: 1, max: 1,
                options: candidates.iter().map(|&object| ChoiceValue::Target {
                    target: Target::Object { object },
                }).collect(),
            },
            PendingInstruction::ChooseDamageSource { request } => {
                cb.scheduler_damage_source_choice_slot(&request.candidates)?
            }
            PendingInstruction::ChooseExiledForPlay { request } => {
                request.validate(state, entry)?;
                request.slot()?
            }
            PendingInstruction::DestroyAllReplacement { continuation, .. } => {
                cb.scheduler_destruction_replacement_slot(&continuation.choice)
            }
            PendingInstruction::MadnessCast { .. } => cb.scheduler_madness_cast_slot(),
            PendingInstruction::WizardCast { request } => request.slot(&crate::flow_adapter(cb), state, catalog, entry)?,
            PendingInstruction::BoundedHandCast { request } => request.decline_slot(),
            PendingInstruction::CastTargetedGraveyard { request } => request.choice_slot(),
            PendingInstruction::Discover { request } => request.slot(&crate::flow_adapter(cb), state, catalog, entry)?,
            PendingInstruction::DiscoverMove { request } => cb.scheduler_zone_choice_slot(&request.zone.choice)?,
            PendingInstruction::ReturnOwnCommanderToHand { request } => request.choice_slot(),
            PendingInstruction::OwnedCommanderManaValue { request } => request.choice_slot(),
            PendingInstruction::EffectMana => effect_mana_slot(),
            PendingInstruction::Optional { .. }
            | PendingInstruction::ModularTransfer { .. }
            | PendingInstruction::GraftTransfer { .. } => cb.scheduler_optional_effect_slot(),
            PendingInstruction::Library { request } => return request.slots(&crate::flow_adapter(cb), state, catalog, entry),
        }])
    }
pub fn continuation_authorized_library_prompt<'a, C: EffectsRuntimeCallbacks>(cb: &C,
        effect: &'a EffectContinuation,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<Option<AuthorizedLibraryPrompt<'a>>, Error> {
        if !effect.frame.matches_entry(entry) {
            return Err(invalid_state(
                "library inspection no longer belongs to the active frame",
            ));
        }
        let scoped = modal_occurrence::frame(cb, catalog, entry)?;
        let entry = scoped.as_ref().unwrap_or(entry);
        match &effect.pending {
            PendingInstruction::Library { request } => request
                .authorized_prompt(&crate::flow_adapter(cb), state, catalog, entry, viewer)
                .map(Some),
            _ => Ok(None),
        }
    }
pub fn continuation_authorized_private_prompt<C: EffectsRuntimeCallbacks>(cb: &C,
        effect: &EffectContinuation,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<Option<AuthorizedPrivatePrompt>, Error> {
        if !effect.frame.matches_entry(entry) {
            return Err(invalid_state(
                "private inspection no longer belongs to the active frame",
            ));
        }
        let scoped = modal_occurrence::frame(cb, catalog, entry)?;
        let entry = scoped.as_ref().unwrap_or(entry);
        match &effect.pending {
            PendingInstruction::SearchPartition { request } => request.prompt(&crate::board_adapter(cb), state, catalog, entry, viewer),
            PendingInstruction::SearchDepartedName { request } => request.prompt(&crate::board_adapter(cb), state, catalog, entry, viewer),
            PendingInstruction::Private { request } => {
                request.prompt(&crate::board_adapter(cb), state, catalog, entry, viewer).map(Some)
            }
            PendingInstruction::Connive {
                actor,
                count,
                domain,
                ..
            } => {
                if viewer != *actor {
                    return Err(Error::new(
                        ErrorCode::ForeignPilot,
                        "only the conniving player may inspect their hand",
                    ));
                }
                let current = state
                    .inspect_private_domain(*actor, *actor, PrivateZoneScope::Hand)
                    .map_err(|error| effect_error(entry, error))?;
                if &current != domain {
                    return Err(invalid_state("connive private hand domain has changed"));
                }
                let discard_count = u16::try_from((*count as usize).min(domain.subjects().len()))
                    .map_err(|_| invalid_state("connive discard count exceeds wire bound"))?;
                Ok(Some(AuthorizedPrivatePrompt {
                    owner: *actor,
                    operand: PrivateOperand::Hand(
                        np_card_program::artifacts::private_selection::HandSelection::Discard {
                            count: discard_count,
                        },
                    ),
                    ordered: false,
                    observed: domain.subjects().to_vec(),
                }))
            }
            _ => Ok(None),
        }
    }
pub fn continuation_tomb_prompt(effect: &EffectContinuation) -> Option<tomb::TombPrompt> {
        match &effect.pending {
            PendingInstruction::Tomb { request } => request.prompt(),
            _ => None,
        }
    }
pub fn continuation_held_zone_choice(effect: &EffectContinuation) -> Option<&ZoneChoice> {
        match &effect.pending {
            PendingInstruction::Zone { continuation }
            | PendingInstruction::RevealedEntry { continuation, .. }
            | PendingInstruction::ExploitZone { continuation, .. }
            | PendingInstruction::GraveyardReturnZone { continuation }
            | PendingInstruction::GraveyardReturnDrawZone { continuation, .. }
            | PendingInstruction::ChampionMove { continuation, .. } => Some(&continuation.choice),
            PendingInstruction::DiscoverMove { request } => Some(&request.zone.choice),
            PendingInstruction::RecycleGraveyards { request } => Some(&request.continuation.choice),
            PendingInstruction::PrivateMove { request } => Some(request.choice()),
            PendingInstruction::SearchPartition { request } => request.zone_choice(),
            PendingInstruction::SearchDepartedName { request } => request.zone_choice(),
            PendingInstruction::AuraReturn { request } => request.zone_choice(),
            PendingInstruction::ApnapMove { request } => Some(request.choice()),
            PendingInstruction::Tomb { request } => request.held_zone_choice(),
            PendingInstruction::Throne { request } => request.held_zone_choice(),
            PendingInstruction::PublicLibraryPiles { request } => request.held_zone_choice(),
            PendingInstruction::CommittedSacrifice { request } => request.held_zone_choice(),
            PendingInstruction::DiscardHandsMove { request } => Some(request.choice()),
            PendingInstruction::HandInspectionMove { request } => Some(request.choice()),
            PendingInstruction::TargetLibraryInspectionMove { request } => Some(request.choice()),
            PendingInstruction::Draw { request } => request.choice(),
            _ => None,
        }
    }
pub fn continuation_resolution_mana_request(effect: &EffectContinuation) -> Option<&ResolutionManaRequest> {
        match &effect.pending {
            PendingInstruction::Echo { request }
            | PendingInstruction::CounterPayment { request }
            | PendingInstruction::CumulativeUpkeep { request }
            | PendingInstruction::Extort { request } => Some(request),
            PendingInstruction::Apnap { request } => request.mana_request(),
            PendingInstruction::OptionalMana { request } => Some(request.mana_request()),
            _ => None,
        }
    }
pub fn continuation_actor(effect: &EffectContinuation) -> SeatId {
        match &effect.pending {
            PendingInstruction::Damage { continuation }
            | PendingInstruction::DamageThenReanimate { continuation, .. } => {
                continuation.choice.actor
            }
            PendingInstruction::Zone { continuation }
            | PendingInstruction::RevealedEntry { continuation, .. }
            | PendingInstruction::ExploitZone { continuation, .. }
            | PendingInstruction::GraveyardReturnZone { continuation }
            | PendingInstruction::GraveyardReturnDrawZone { continuation, .. }
            | PendingInstruction::ChampionMove { continuation, .. } => continuation.choice.actor,
            PendingInstruction::RecycleGraveyards { request } => request.continuation.choice.actor,
            PendingInstruction::Private { request } => request.actor(),
            PendingInstruction::PrivateMove { request } => request.choice().actor,
            PendingInstruction::Apnap { request } => request.actor(),
            PendingInstruction::ApnapMove { request } => request.actor(),
            PendingInstruction::Tomb { request } => request.actor(),
            PendingInstruction::Throne { request } => request.actor(),
            PendingInstruction::CommittedSacrifice { request } => request.actor(),
            PendingInstruction::DiscardHandsMove { request } => request.actor(),
            PendingInstruction::OptionalHandRedraw { request } => request.actor(),
            PendingInstruction::DiscardDrawUpTo { request } => request.actor(),
            PendingInstruction::HandInspection { request } => request.actor(),
            PendingInstruction::HandInspectionMove { request } => request.actor(),
            PendingInstruction::TargetLibraryInspection { request } => request.actor(),
            PendingInstruction::TargetLibraryInspectionMove { request } => request.actor(),
            PendingInstruction::Draw { request } => request.actor(),
            PendingInstruction::SeatDrawOffer { seat } => *seat,
            PendingInstruction::Echo { request }
            | PendingInstruction::CounterPayment { request }
            | PendingInstruction::CumulativeUpkeep { request }
            | PendingInstruction::Extort { request } => request.payer,
            PendingInstruction::ModularTransfer { actor, .. }
            | PendingInstruction::GraftTransfer { actor, .. } => *actor,
            PendingInstruction::CumulativeUpkeepLife { request } => request.actor(),
            PendingInstruction::CumulativeUpkeepAddMana { request } => request.actor(),
            PendingInstruction::CumulativeUpkeepUnits { request } => request.actor(),
            PendingInstruction::CumulativeUpkeepObjects { request } => request.actor(),
            PendingInstruction::OptionalMana { request } => request.actor(),
            PendingInstruction::OptionalPayment { request } => request.actor(),
            PendingInstruction::ChooseMana { request } => request.actor(),
            PendingInstruction::ChooseOption { request } => request.actor(),
            PendingInstruction::PublicLibraryPiles { request } => request.actor(),
            PendingInstruction::CopyRetarget { request } => request.actor(),
            PendingInstruction::CreatureType { request } => request.actor(),
            PendingInstruction::BasicLandType { request } => request.actor(),
            PendingInstruction::Exploit { request } => request.actor(),
            PendingInstruction::ChooseGraveyardOpponent { request } => request.actor(),
            PendingInstruction::ChooseGraveyardReturn { request } => request.actor(),
            PendingInstruction::Proliferate { request } => request.actor(),
            PendingInstruction::ReturnKeywordCounterChoice { request } => request.actor,
            PendingInstruction::AdjustTargetCounterKinds { request } => request.actor,
            PendingInstruction::TimeTravel { request } => request.actor(),
            PendingInstruction::RemoveCounters { request } => request.actor(),
            PendingInstruction::ChooseUntapLands { request } => request.actor(),
            PendingInstruction::DungeonCreatureUntap { request } => request.actor(),
            PendingInstruction::RevealColoredHand { request } => request.actor(),
            PendingInstruction::SearchNamed { request } => request.actor(),
            PendingInstruction::SearchDepartedName { request } => request.actor(),
            PendingInstruction::SearchPartition { request } => request.actor(),
            PendingInstruction::Clash { request } => request.actor(),
            PendingInstruction::RingBearerChoice { request } => request.actor(),
            PendingInstruction::VentureRoomChoice { request } => request.actor(),
            PendingInstruction::Connive { actor, .. } => *actor,
            PendingInstruction::FaceDownChoice { actor, .. } | PendingInstruction::ManifestDread { actor, .. } => *actor,
            PendingInstruction::AmassArmy { actor, .. }
            | PendingInstruction::BolsterTie { actor, .. }
            | PendingInstruction::PopulateChoice { actor, .. } => *actor,
            PendingInstruction::ChooseDamageSource { request } => request.actor(),
            PendingInstruction::ChooseExiledForPlay { request } => request.actor(),
            PendingInstruction::DestroyAllReplacement { continuation, .. } => {
                continuation.choice.actor
            }
            PendingInstruction::MadnessCast { .. } => effect.frame.controller,
            PendingInstruction::WizardCast { .. } => effect.frame.controller,
            PendingInstruction::BoundedHandCast { request } => request.actor(),
            PendingInstruction::CastTargetedGraveyard { request } => request.actor(),
            PendingInstruction::DiscoverMove { request } => request.zone.choice.actor,
            PendingInstruction::Discover { request } => request.actor(),
            PendingInstruction::ReturnOwnCommanderToHand { request } => request.actor(),
            PendingInstruction::OwnedCommanderManaValue { request } => request.actor(),
            PendingInstruction::EffectMana => effect.frame.controller,
            PendingInstruction::Soulbond { request } => request.actor(),
            PendingInstruction::Champion { request } => request.actor(),
            PendingInstruction::CipherEncode { request } => request.actor,
            PendingInstruction::CipherCopy { request } => request.actor,
            PendingInstruction::CipherMove { request } => request.continuation.choice.actor,
            PendingInstruction::ChooseAttackingTokenDestinations { request } => request.actor(),
            PendingInstruction::ControlledAttachmentSet { request } => request.actor(),
            PendingInstruction::PutGraveyardTargetsInLibrary { request } => request.actor(),
            PendingInstruction::AuraReturn { request } => request.actor(),
            PendingInstruction::RevealedAura { choice, .. } => choice.controller,
            PendingInstruction::Optional { request } => request.actor(),
            PendingInstruction::Library { request } => request.actor(),
        }
    }

pub fn resolve_next_instruction<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    np_rules_effects_dispatch::resolve_next_instruction(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
    )
    .map(d_to_rt_progress)
}

pub fn validate_resolution_targets<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, Error> {
    np_rules_effects_dispatch::validate_resolution_targets(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
    )
}

pub fn resolution_target_count<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    index: usize,
) -> Result<usize, Error> {
    np_rules_effects_dispatch::resolution_target_count(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
        index,
    )
}

pub fn public_group_destruction<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<ObjectRef>, Error> {
    np_rules_effects_dispatch::public_group_destruction(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
    )
}

pub fn execute_v4_path<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
) -> Result<EffectProgress, Error> {
    np_rules_effects_dispatch::dispatch::execute_v4_path(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
        path,
    )
    .map(d_to_rt_progress)
}

pub fn enqueue_reflexive_operation<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
) -> Result<bool, Error> {
    np_rules_effects_dispatch::dispatch::enqueue_reflexive_operation(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
        operation,
    )
}

pub fn enqueue_reflexive_after<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    committed_cause: Option<EventId>,
) -> Result<bool, Error> {
    np_rules_effects_dispatch::dispatch::enqueue_reflexive_after(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
        operation,
        committed_cause,
    )
}

pub fn granted_definition<'a>(
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Option<&'a AbilityDefinition> {
    np_rules_effects_dispatch::targets::granted_definition(catalog, entry)
}

pub fn resolution_ability<'a, C: EffectsRuntimeCallbacks>(cb: &C,
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<Option<&'a AbilityDefinition>, Error> {
    if cb.actions_disguise_is_program(entry.object.program.ability.as_deref()) {
        return Ok(Some(cb.actions_disguise_spell_program()));
    }
    np_rules_effects_dispatch::targets::resolution_ability(
        &crate::flow_adapter(cb),
        catalog,
        entry,
    )
}

pub fn current_instruction<'a, C: EffectsRuntimeCallbacks>(cb: &C,
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<Option<np_rules_effects_dispatch::host::AdmittedInstruction<'a>>, Error> {
    np_rules_effects_dispatch::targets::current_instruction(
        &crate::flow_adapter(cb),
        catalog,
        entry,
    )
}

pub fn next_operation<'a, C: EffectsRuntimeCallbacks>(cb: &C,
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<Option<&'a Operation>, Error> {
    np_rules_effects_dispatch::targets::next_operation(
        &crate::flow_adapter(cb),
        catalog,
        entry,
    )
}

pub fn reflexive_operation_at<'a>(
    entry: &'a StackEntry,
    path: &InstructionPath,
) -> Result<&'a Operation, Error> {
    np_rules_effects_dispatch::targets::reflexive_operation_at(entry, path)
}

pub fn target_bindings<'a, C: EffectsRuntimeCallbacks>(cb: &C,
    catalog: &'a Catalog,
    ability: Option<&'a AbilityDefinition>,
    entry: &'a StackEntry,
) -> Result<Vec<&'a TargetRequirement>, Error> {
    np_rules_effects_dispatch::targets::target_bindings(
        &crate::flow_adapter(cb),
        catalog,
        ability,
        entry,
    )
}

pub fn instruction_target_bindings<'a, C: EffectsRuntimeCallbacks>(cb: &C,
    catalog: &'a Catalog,
    ability: Option<&'a AbilityDefinition>,
    entry: &'a StackEntry,
) -> Result<Vec<&'a TargetRequirement>, Error> {
    np_rules_effects_dispatch::targets::instruction_target_bindings(
        &crate::flow_adapter(cb),
        catalog,
        ability,
        entry,
    )
}

pub fn single_declared_target_group_len<C: EffectsRuntimeCallbacks>(cb: &C, entry: &StackEntry) -> Result<Option<usize>, Error> {
    np_rules_effects_dispatch::targets::single_declared_target_group_len(&crate::flow_adapter(cb), entry)
}

pub fn declared_mode_roster(entry: &StackEntry) -> &[np_card_program::artifacts::cost::ModeId] {
    np_rules_effects_dispatch::targets::declared_mode_roster(entry)
}

pub fn object_operand(target: Option<Target>) -> Result<ObjectRef, Error> {
    np_rules_effects_dispatch::targets::object_operand(target)
}

pub fn split_two_counter_share(original_count: usize, optional: bool) -> Result<u32, Error> {
    np_rules_effects_dispatch::targets::split_two_counter_share(original_count, optional)
}

pub fn resolve_live_event_object<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &State,
    entry: &StackEntry,
    reference: np_card_program::artifacts::instruction::EventObjectRef,
    purpose: &str,
) -> Result<Option<ObjectRef>, Error> {
    np_rules_effects_dispatch::targets::resolve_live_event_object(
        &crate::flow_adapter(cb),
        state,
        entry,
        reference,
        purpose,
    )
}

pub fn bolster_options<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
) -> Result<(u32, Vec<ObjectRef>), Error> {
    np_rules_effects_dispatch::targets::bolster_options(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
        operation,
    )
}

pub fn choose_damage_source_candidates<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    predicate: &np_card_program::artifacts::instruction::ChooseDamageSourcePredicate,
) -> Result<Vec<ObjectRef>, Error> {
    np_rules_effects_dispatch::targets::choose_damage_source_candidates(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
        predicate,
    )
}


pub fn splice_step_frame<C: EffectsRuntimeCallbacks>(cb: &C,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Option<SpliceStep>, Error> {
    np_rules_effects_dispatch::targets::splice_step_frame(
        &crate::flow_adapter(cb),
        catalog,
        entry,
    )
}

pub fn rebind_pending_frame(mut progress: EffectProgress, entry: &StackEntry) -> EffectProgress {
    if let EffectProgress::Pending(ref mut d) = progress {
        d.continuation.frame = entry.into();
    }
    progress
}

pub fn finish_damage<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    progress: DamageProgress,
) -> Result<EffectProgress, Error> {
    let dp = match progress {
        DamageProgress::Complete(d) => np_rules_effects_dispatch::host::DamageProgress::Complete(
            np_rules_effects_dispatch::host::DamageDraft(std::sync::Arc::new(d)),
        ),
        DamageProgress::Awaiting(c) => np_rules_effects_dispatch::host::DamageProgress::Awaiting(c),
    };
    np_rules_effects_dispatch::helpers::finish_damage(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
        dp,
    )
    .map(d_to_rt_progress)
}

pub fn finish_zone_change<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: Option<&InstructionPath>,
    progress: ZoneProgress,
) -> Result<EffectProgress, Error> {
    finish_zone_change_with_attachment(cb, state, catalog, entry, path, progress, None)
}

pub fn finish_zone_change_with_attachment<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: Option<&InstructionPath>,
    progress: ZoneProgress,
    attachment: Option<&PreparedAuraAttachment>,
) -> Result<EffectProgress, Error> {
    let zp = match progress {
        ZoneProgress::Complete(d) => np_rules_effects_dispatch::host::ZoneProgress::Complete(
            np_rules_effects_dispatch::host::ZoneDraft(std::sync::Arc::new(d)),
        ),
        ZoneProgress::Awaiting(c) => np_rules_effects_dispatch::host::ZoneProgress::Awaiting(c),
    };
    let att = attachment.map(|a| np_rules_effects_dispatch::host::OpaqueValue(std::sync::Arc::new(*a)));
    np_rules_effects_dispatch::helpers::finish_zone_change_with_attachment(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
        path,
        zp,
        att,
    )
    .map(d_to_rt_progress)
}

pub fn finish_sweep_destruction<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    progress: np_rules_effects_dispatch::host::DestructionProgress,
) -> Result<EffectProgress, Error> {
    let dp = progress;
    np_rules_effects_dispatch::helpers::finish_sweep_destruction(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
        path,
        dp,
    )
    .map(d_to_rt_progress)
}

pub fn start_zone_change<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    target: Option<Target>,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    np_rules_effects_dispatch::helpers::start_zone_change(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
        operation,
        target,
        path,
    )
    .map(d_to_rt_progress)
}

pub fn movement_proposals<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    target: Option<Target>,
) -> Result<Vec<ZoneProposal>, Error> {
    np_rules_effects_dispatch::helpers::movement_proposals(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
        operation,
        target,
    )
}

pub fn ordinary_zone_options<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    proposals: &[ZoneProposal],
) -> Result<ZoneOptions, Error> {
    np_rules_effects_dispatch::helpers::ordinary_zone_options(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
        operation,
        proposals,
    )
}

pub fn publish_draws_to<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    seat: SeatId,
    amount: u32,
) -> Result<(), Error> {
    np_rules_effects_dispatch::helpers::publish_draws_to(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
        seat,
        amount,
    )
}

pub fn commit_counter_legs<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    legs: Vec<ResolvedCounterLeg>,
) -> Result<bool, Error> {
    let d_legs = legs
        .into_iter()
        .map(|l| np_rules_effects_dispatch::host::ResolvedCounterLeg {
            object: l.object,
            counter: l.counter,
            direction: match l.direction {
                CounterDirection::Place => np_rules_effects_dispatch::host::CounterDirection::Place,
                CounterDirection::Remove => np_rules_effects_dispatch::host::CounterDirection::Remove,
                CounterDirection::PayRemoval => np_rules_effects_dispatch::host::CounterDirection::PayRemoval,
            },
            amount: l.amount,
            cause: l.cause,
        })
        .collect();
    np_rules_effects_dispatch::helpers::commit_counter_legs(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
        d_legs,
    )
}

pub fn place_counters<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: ObjectRef,
    counter: CounterKind,
    amount: u32,
) -> Result<EffectProgress, Error> {
    np_rules_effects_dispatch::helpers::place_counters(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
        target,
        counter,
        amount,
    )
    .map(|()| completed(amount > 0))
}

pub fn create_token_for<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    token: &CardId,
    count: u32,
    recipient: Option<&RecipientRef>,
    tapped: bool,
    attacking: bool,
    cleanup: Option<np_card_program::artifacts::instruction::TokenCleanup>,
) -> Result<EffectProgress, Error> {
    np_rules_effects_dispatch::helpers::create_token_for(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
        token,
        count,
        recipient,
        tapped,
        attacking,
        cleanup,
    )
    .map(d_to_rt_progress)
}

pub fn paid_verse_limit<C: EffectsRuntimeCallbacks>(cb: &C, state: &State, entry: &StackEntry) -> Result<u16, Error> {
    np_rules_effects_dispatch::helpers::paid_verse_limit(
        &crate::flow_adapter(cb),
        state,
        entry,
    )
}

pub fn source_sacrifice_search_payload<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, Error> {
    np_rules_effects_dispatch::helpers::source_sacrifice_search_payload(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
    )
}

pub fn has_terminal_source_move(tail: &[Operation]) -> bool {
    np_rules_effects_dispatch::helpers::has_terminal_source_move(tail)
}

pub fn terminal_source_arrival<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Option<ZoneArrival>, Error> {
    np_rules_effects_dispatch::helpers::terminal_source_arrival(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
    )
}

pub fn entry_stats<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &State,
    catalog: &Catalog,
    object: ObjectRef,
) -> Result<(i32, i32), Error> {
    np_rules_effects_dispatch::helpers::entry_stats(
        &crate::flow_adapter(cb),
        state,
        catalog,
        object,
    )
}

pub fn entrant_power_subject<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &State,
    entry: &StackEntry,
) -> Result<ObjectRef, Error> {
    np_rules_effects_dispatch::helpers::entrant_power_subject(
        &crate::flow_adapter(cb),
        state,
        entry,
    )
}

pub fn source_death_counter_amount<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &State,
    entry: &StackEntry,
    counter: CounterKind,
) -> Result<u32, Error> {
    np_rules_effects_dispatch::helpers::source_death_counter_amount(
        &crate::flow_adapter(cb),
        state,
        entry,
        counter,
    )
}

pub fn is_live_battlefield_object(state: &State, object: ObjectRef) -> bool {
    np_rules_effects_dispatch::helpers::is_live_battlefield_object(state, object)
}

pub fn is_live_battlefield_artifact_creature<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    object: ObjectRef,
) -> Result<bool, Error> {
    np_rules_effects_dispatch::helpers::is_live_battlefield_artifact_creature(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
        object,
    )
}

pub fn live_graft_source_has_plus_one_counter(state: &State, source: ObjectRef) -> bool {
    np_rules_effects_dispatch::helpers::live_graft_source_has_plus_one_counter(state, source)
}

pub fn modular_source_plus_one_counters<C: EffectsRuntimeCallbacks>(cb: &C, state: &State, source: ObjectRef) -> u32 {
    np_rules_effects_dispatch::helpers::modular_source_plus_one_counters(&crate::flow_adapter(cb), state, source)
}

pub fn place_source_death_counters<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    destination: ObjectRef,
    death_only: bool,
) -> Result<EffectProgress, Error> {
    np_rules_effects_dispatch::helpers::place_source_death_counters(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
        destination,
        death_only,
    )
    .map(d_to_rt_progress)
}

pub fn apply_public_zone_followup<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    selection: &np_card_program::artifacts::instruction::PublicZoneSelection,
    followup: &np_card_program::artifacts::instruction::PublicZoneFollowup,
    arrivals: &[ZoneArrival],
) -> Result<EffectProgress, Error> {
    np_rules_effects_dispatch::helpers::apply_public_zone_followup(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
        selection,
        followup,
        arrivals,
    )
    .map(d_to_rt_progress)
}

pub fn ensure_supported_destroy_all_followup(
    catalog: &Catalog,
    followup: &np_card_program::artifacts::instruction::DestroyAllFollowup,
) -> Result<(), Error> {
    np_rules_effects_dispatch::helpers::ensure_supported_destroy_all_followup(catalog, followup)
}

pub fn scoped_destroy_all_subjects<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    proposals: &[ev_data::destruction_regeneration::DestructionProposal],
    scope: &ObjectPredicate,
) -> Result<Vec<ObjectRef>, Error> {
    np_rules_effects_dispatch::helpers::scoped_destroy_all_subjects(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
        proposals,
        scope,
    )
}

pub fn sweep_proposals<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
) -> Result<Vec<ev_data::destruction_regeneration::DestructionProposal>, Error> {
    np_rules_effects_dispatch::helpers::sweep_proposals(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
        operation,
    )
}

pub fn finish_destroy_all_with_followup<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    proposals: Vec<ev_data::destruction_regeneration::DestructionProposal>,
    scoped: Vec<ObjectRef>,
    followup: &np_card_program::artifacts::instruction::DestroyAllFollowup,
    progress: np_rules_effects_dispatch::host::DestructionProgress,
) -> Result<EffectProgress, Error> {
    let dp = progress;
    np_rules_effects_dispatch::helpers::finish_destroy_all_with_followup(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
        path,
        proposals,
        scoped,
        followup,
        dp,
    )
    .map(d_to_rt_progress)
}

pub fn adapt_hand_inspection_progress<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    progress: np_rules_effects_dispatch::host::HandInspectionProgress,
) -> Result<EffectProgress, Error> {
    np_rules_effects_dispatch::helpers::adapt_hand_inspection_progress(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
        progress,
    )
    .map(d_to_rt_progress)
}

pub fn adapt_target_library_inspection_progress(
    entry: &StackEntry,
    progress: np_rules_effects_dispatch::host::TargetLibraryInspectionProgress,
) -> Result<EffectProgress, Error> {
    np_rules_effects_dispatch::helpers::adapt_target_library_inspection_progress(
        entry,
        progress,
    )
    .map(d_to_rt_progress)
}

pub fn evaluate_set_life_total_value<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    seat: SeatId,
    value: np_card_program::artifacts::instruction::SetLifeTotalValue,
) -> Result<i64, Error> {
    np_rules_effects_dispatch::exec::evaluate_set_life_total_value(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
        seat,
        value,
    )
}

pub fn execute_instruction<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    np_rules_effects_dispatch::exec::execute_instruction(
        &crate::flow_adapter(cb),
        state,
        catalog,
        entry,
        operation,
        path,
    )
    .map(d_to_rt_progress)
}

// --- Preserved `effects.rs` lines 12,617–19,843 ---
/// Validate a restored decision against its exact active stack frame and event draft.
pub fn validate_continuation<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    effect: &EffectContinuation,
) -> Result<(), Error> {
    validate_continuation_binding(cb, state, catalog, entry, effect)?;
    match &effect.pending {
        PendingInstruction::Damage { continuation }
        | PendingInstruction::DamageThenReanimate { continuation, .. } => {
            events::validate_damage_continuation_with_catalog(cb, state, catalog, continuation)
                .map_err(|error| effect_error(entry, error))
        }
        PendingInstruction::Zone { continuation }
        | PendingInstruction::RevealedEntry { continuation, .. }
        | PendingInstruction::ExploitZone { continuation, .. }
        | PendingInstruction::GraveyardReturnZone { continuation }
        | PendingInstruction::GraveyardReturnDrawZone { continuation, .. } => {
            events::validate_zone_continuation(cb, state, catalog, continuation)
                .map_err(|error| effect_error(entry, error))
        }
        PendingInstruction::RecycleGraveyards { request } => {
            zone_results::validate_recycle_graveyards_continuation(cb, state, catalog, entry, request)
        }
        PendingInstruction::DestroyAllReplacement { continuation, .. } => {
            events::validate_destruction_continuation(cb, state, catalog, continuation)
                .map_err(|error| effect_error(entry, error))
        }
        _ => Ok(()),
    }
}

pub fn optional_parent<'a, C: EffectsRuntimeCallbacks>(cb: &C,
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<&'a np_card_program::artifacts::recipient::OptionalControlled, Error> {
    match next_operation(cb, catalog, entry)? {
        Some(Operation::OptionalControlled { optional }) => Ok(optional),
        _ => Err(invalid_state(
            "optional continuation lost its parent instruction",
        )),
    }
}

pub fn continue_optional<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    branch: optional::OptionalBranch,
    progress: EffectProgress,
) -> Result<EffectProgress, Error> {
    let parent = optional_parent(cb, catalog, entry)?;
    if state.result().is_some() {
        return Ok(progress);
    }
    match progress {
        EffectProgress::CompleteWithReceipt { .. } => Err(invalid_state(
            "legacy optional cannot carry a new effect receipt",
        )),
        EffectProgress::Pending(mut decision) => {
            decision.continuation.branch = Some(branch);
            Ok(EffectProgress::Pending(decision))
        }
        EffectProgress::Complete(outcome) => {
            let Some(next) = branch.committed_child(entry, parent, to_core_outcome(outcome)?)? else {
                return Ok(EffectProgress::Complete(outcome));
            };
            let child = legacy_optional_child_path(entry)?;
            let progress = execute_instruction(cb, 
                state,
                catalog,
                entry,
                next.instruction(entry, parent)?,
                &child,
            )?;
            continue_optional(cb, state, catalog, entry, next, progress)
        }
    }
}

pub fn continuation_operation<'a, C: EffectsRuntimeCallbacks>(cb: &C,
    catalog: &'a Catalog,
    entry: &'a StackEntry,
    instruction_path: Option<&InstructionPath>,
    branch: Option<optional::OptionalBranch>,
) -> Result<&'a Operation, Error> {
    let active_path = if let Some(path) = instruction_path {
        path.clone()
    } else if let Some(branch) = branch {
        branch.instruction(entry, optional_parent(cb, catalog, entry)?)?;
        legacy_optional_child_path(entry)?
    } else {
        InstructionPath::flat(entry.instruction)
            .ok_or_else(|| invalid_state("effect instruction has no stable root path"))?
    };
    if !entry.reflexive_body.is_empty() {
        reflexive_operation_at(entry, &active_path)
    } else {
        path::operation_at(cb, catalog, entry, &active_path)
    }
}

pub fn legacy_optional_child_path(entry: &StackEntry) -> Result<InstructionPath, Error> {
    // Original V3 admission allowed exactly one fixed child.
    InstructionPath::flat(entry.instruction)
        .and_then(|parent| parent.child(InstructionBranch::Optional, 0))
        .ok_or_else(|| invalid_state("legacy optional branch has no stable authored child"))
}

pub fn validate_continuation_binding<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    effect: &EffectContinuation,
) -> Result<(), Error> {
    if !entry.targets_checked || !effect.frame.matches_entry(entry) {
        return Err(invalid_state(
            "effect continuation no longer belongs to the active instruction",
        ));
    }
    let scoped = match splice_step_frame(cb, catalog, entry)? {
        Some(SpliceStep::Frame(frame)) => Some(frame),
        Some(SpliceStep::Exhausted) => {
            return Err(invalid_state(
                "effect continuation lies past the end of spliced instructions",
            ));
        }
        None => modal_occurrence::frame(cb, catalog, entry)?,
    };
    let entry = scoped.as_ref().unwrap_or(entry);
    let active_path = if let Some(owned_path) = effect.pending.owned_path() {
        if effect.branch.is_some() || effect.instruction_path.is_some() {
            return Err(invalid_state(
                "library continuation carries a duplicate active path",
            ));
        }
        owned_path.clone()
    } else if let Some(path) = &effect.instruction_path {
        if effect.branch.is_some() || catalog.schema_version() < 4 {
            return Err(invalid_state(
                "checked instruction has two incompatible cursor forms",
            ));
        }
        path.clone()
    } else if let Some(branch) = effect.branch {
        branch.instruction(entry, optional_parent(cb, catalog, entry)?)?;
        legacy_optional_child_path(entry)?
    } else {
        InstructionPath::flat(entry.instruction)
            .ok_or_else(|| invalid_state("effect instruction has no stable root path"))?
    };
    let operation = if !entry.reflexive_body.is_empty() {
        reflexive_operation_at(entry, &active_path)?
    } else {
        validate_approved_branch(cb, state, catalog, entry, effect, &active_path)?;
        path::validate_held_conditions(cb, state, catalog, entry, &active_path)?;
        path::operation_at(cb, catalog, entry, &active_path)?
    };
    let target = if let Some(slot) = operation.target_slot().filter(|_| {
        // The keyword choice starts after the target has already moved.
        // Its request validates the exact prior target and committed arrival.
        !matches!((&effect.pending, operation),
            (PendingInstruction::ReturnKeywordCounterChoice { .. },
                Operation::ReanimateOwnCreatureWithRider {
                    rider: np_card_program::artifacts::instruction::ReanimateCreatureRider::LegendaryKeywordChoice,
                }))
            && operation.target_controller_slot().is_none()
            && !matches!(operation, Operation::ManifestForTargetController { .. })
            && !matches!(operation, Operation::OptionalControlled { optional }
                if optional.is_counter_controller_draw())
            && !matches!(
                operation,
                Operation::DrawFor { recipient: RecipientRef::TargetController { .. }, .. }
                    | Operation::RevealLibraryTopFor { .. }
                    | Operation::ReanimateTargets { .. }
                    | Operation::ReturnToHandTargets { .. }
                    | Operation::ReturnContextCardLkiToOwnerHand { .. }
                    | Operation::ExileTargets { .. }
                    | Operation::ExileSourceWithAttacker
                    | Operation::OfferOptionalManaPayment { .. }
                    | Operation::OfferFlexibleManaPayment { .. }
                    | Operation::OfferOptionalPayment { .. }
                    | Operation::ChooseCardsApnap { .. }
                    | Operation::CommittedSacrifice { .. }
                    | Operation::LinkedExileSetup { .. }
                    | Operation::SetPublicTapState { .. }
                    | Operation::TapTargetPlayerLandsAndEmptyMana { .. }
                    | Operation::TapPublicSetAndProhibitUntap { .. }
                    | Operation::ScheduleExtraCombat { .. }
                    | Operation::DiscardHands { .. }
                    | Operation::DiscardHandsThenDraw { .. }
                    | Operation::DiscardDrawUpTo { .. }
                    | Operation::InspectHandAndAct { .. }
                    | Operation::InspectTargetLibrary { .. }
                    | Operation::CounterStackFollowup { .. }
                    | Operation::GainControl { .. }
                    | Operation::ExchangePermanentControl { .. }
                    | Operation::GiveControl { .. }
                    | Operation::ChooseOption { .. }
                    | Operation::ChooseGraveyardCardToZone { .. }
                    | Operation::CreateDamagePreventionShield { .. }
                    | Operation::CreateDamageRedirection { .. }
                    | Operation::ChooseDamageSource { .. }
                    | Operation::Connive { .. }
                    | Operation::CreaturePowerDamageBy { .. }
                    | Operation::ChooseCreatureType { .. }
                    | Operation::ChooseBasicLandType { .. }
                    | Operation::ChooseAttackingTokenDestinations { .. }
                    | Operation::BoundedHandCast { .. }
                    | Operation::Discover { .. }
                    | Operation::ExileDeathArrivalsThenReturnTargetToHand { .. }
                    | Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { .. }
                    | Operation::ReturnOwnCommanderToHand
                    | Operation::DrawAndLoseLifeByOwnedCommanderManaValue
            )
    }) {
        Some(
            bindings::current_bound_target(state, entry, slot)?
                .ok_or_else(|| invalid_state("suspended operation lost its announced target"))?,
        )
    } else {
        None
    };
    match (&effect.pending, operation) {
        (PendingInstruction::Damage { continuation }, Operation::OptionalWholeHandRedraw { plan }) => {
            let expected = discard_hands::optional::damage_proposals(cb, state, catalog, entry, &active_path, *plan)?;
            if expected.is_empty() || &continuation.proposals != expected.as_slice() {
                return Err(invalid_state("Held redraw damage lost its committed discarding opponents"));
            }
        }
        (PendingInstruction::Damage { continuation }, Operation::ReflexiveOwnDeathPowerDamage { .. }) => {
            let expected = death_combat::own_death_damage_proposals(cb, state, catalog, entry)?;
            if expected.is_empty() || &continuation.proposals != expected.as_slice() {
                return Err(invalid_state("held reflexive damage changed its death power or target"));
            }
        }
        (PendingInstruction::Damage { continuation }, Operation::CollectiveSourceDamage { .. }) => {
            let expected = choose_option::collective_proposals(cb, state, catalog, entry, &active_path)?;
            if expected.as_slice() != &continuation.proposals {
                return Err(invalid_state("Collective replacement differs from accepted damage"));
            }
        }
        (
            PendingInstruction::Damage { continuation },
            Operation::AllocatedDamage { .. }
            | Operation::DamageFromOccurrence { .. }
            | Operation::DamageFromBlockedAttacker { .. }
            | Operation::GoadedAttackerDamagesItsController
            | Operation::DamageAttackedPlayerOrPlaneswalker
            | Operation::EquippedAttackerDealsPowerToAttackedPlayerOrPlaneswalker
            | Operation::DamageOpponentsByArrivalCount
            | Operation::DrawIfAnotherCreatureDiedAttacking { .. }
            | Operation::DamageNonbasicDestroyTargetController { .. }
            | Operation::RepeatCombatDamageToOtherOpponents | Operation::AttackerDamageEachOpponent { .. }
        | Operation::TappedCreatureDamageEachOpponent { .. }
            | Operation::DamageBlockCounterpart { .. }
            | Operation::DamageEntryObject { .. }
        | Operation::DamageEntrantWithDinosaurPower
        | Operation::DamageCombatParticipant { .. }
            | Operation::DamageSourceAttachment { .. }
        | Operation::DamageSourceAttachmentController { .. }
        | Operation::DamageToCommittedTarget { .. }
            | Operation::DamageToDamagedCreatureController { .. }
            | Operation::DamageEachPlayerHalfLife
        | Operation::TargetedDamageWithExcessPowerAndTrample { .. }
        | Operation::DamageByPlayerCount { .. }
            | Operation::UnpreventableDamage { .. }
            | Operation::Damage { .. }
            | Operation::DamageTo { .. }
            | Operation::DamageToAmount { .. }
            | Operation::DamageAmount { .. }
            | Operation::TargetedDamageWithLifeGain { .. }
        | Operation::TargetedDamageWithExcessLifeGain { .. }
        | Operation::DamagePlayerAndCreatures { .. }
        | Operation::TargetedDamageWithExcessTreasure { .. }
            | Operation::DamageBatch { .. }
            | Operation::DamageBatchWithFollowup { .. }
            | Operation::AnnouncedXCreatureCohortDamage { .. }
            | Operation::CreaturePowerDamage { .. },
        ) => {
            let Some(batch::canonical::PreparedCanonicalEffect::Damage(expected)) =
                normalized::prepare(cb, state, catalog, entry, &active_path)?
            else {
                return Err(invalid_state(
                    "suspended damage lost its normalized operand",
                ));
            };
            if expected.is_empty() || &continuation.proposals != expected.as_slice() {
                return Err(invalid_state(
                    "damage continuation changed the original proposal",
                ));
            }
        }
        (
            PendingInstruction::Damage { continuation },
            Operation::FightWithEnchantedCreature { target },
        ) => {
            let proposals = attached_permanent::prepare_enchanted_fight(cb, state, catalog, entry, *target)?;
            if proposals.is_empty() || &continuation.proposals != proposals.as_slice() {
                return Err(invalid_state("enchanted fight changed its suspended damage proposals"));
            }
            events::validate_damage_continuation_with_catalog(cb, state, catalog, continuation)
                .map_err(|error| effect_error(entry, error))?;
        }
        (
            PendingInstruction::Damage { continuation },
            Operation::TargetPowerToOtherCreaturesAndOpponents { .. }
            | Operation::CreatureCohortDamageToControllers { .. },
        ) => {
            let proposals = batch::canonical::prepare_creature_cohort(cb, state, catalog, entry, operation)?;
            if proposals.is_empty() || &continuation.proposals != proposals.as_slice() {
                return Err(invalid_state("creature cohort changed its suspended damage proposals"));
            }
            events::validate_damage_continuation_with_catalog(cb, state, catalog, continuation)
                .map_err(|error| effect_error(entry, error))?;
        }
        (
            PendingInstruction::Damage { continuation },
            Operation::CreaturePowerDamageBy {
                source,
                recipient,
                mode,
            },
        ) => {
            let effect = CanonicalEffect::CreaturePowerDamage {
                source: (*source).into(),
                recipient: (*recipient).into(),
                mode: *mode,
            };
            let Some(batch::canonical::PreparedCanonicalEffect::Damage(expected)) =
                batch::canonical::prepare(cb, state, catalog, entry, &effect, cause(entry))?
            else {
                return Err(invalid_state(
                    "suspended creature_power_damage_by lost its damage proposals",
                ));
            };
            if expected.is_empty() || &continuation.proposals != expected.as_slice() {
                return Err(invalid_state(
                    "damage continuation changed the original proposal",
                ));
            }
        }
        (
            PendingInstruction::Damage { continuation },
            Operation::RevealColoredHandThenEffect {
                color: Some(color),
                followup: np_card_program::artifacts::ColoredHandFollowup::DealDamage { target, coefficient },
            },
        ) => {
            let factor = u32::try_from(*coefficient)
                .map_err(|_| invalid_state("invalid revealed-card damage coefficient"))?;
            let amount = reveal_colored_hand::scaled_disclosure_amount(
                state, catalog, entry, *color, factor,
            )?;
            let expected = reveal_colored_hand::damage_proposal(cb, state, catalog, entry, *target, amount)?
                .ok_or_else(|| invalid_state("held revealed-card damage lost its target"))?;
            if continuation.proposals.as_slice() != [expected] {
                return Err(invalid_state("held damage differs from the committed disclosure"));
            }
        }
        (
            PendingInstruction::Damage { continuation },
            Operation::CreateTokenFightOpponents { .. },
        ) => {
            if continuation.proposals.is_empty()
                || continuation.proposals.iter().any(|proposal| {
                    proposal.combat
                        || proposal.source.object.is_none()
                        || !matches!(proposal.target, np_rules_events_domains::damage::DamageTarget::Object(_))
                })
            {
                return Err(invalid_state(
                    "fight-cohort damage continuation lost its creature-only proposals",
                ));
            }
        }
        (PendingInstruction::Zone { continuation }, operation) => {
            let expected = movement_proposals(cb, state, catalog, entry, operation, target)?;
            if death_returns::needs_aura_entry(state, catalog, operation, &expected) {
                return Err(invalid_state("held Aura zone return lacks its authorized recipient"));
            }
            let options = ordinary_zone_options(cb, state, catalog, entry, operation, &expected)?;
            if expected.is_empty()
                || &continuation.proposals != expected.as_slice()
                || &continuation.options != &options
            {
                return Err(invalid_state(
                    "zone continuation changed the original proposal or cause",
                ));
            }
        }
        (
            PendingInstruction::RecycleGraveyards { request },
            Operation::RecycleGraveyardsIntoLibraries { .. },
        ) => {
            zone_results::validate_recycle_graveyards_continuation(cb, state, catalog, entry, request)?;
        }
        (PendingInstruction::Library { request }, Operation::Library { .. } | Operation::Explore) => {
            request.validate(&crate::flow_adapter(cb), state, catalog, entry)?;
        }
        (
            PendingInstruction::Private { request },
            Operation::SelectFromHand { .. }
            | Operation::Library {
                instruction:
                    LibraryInstruction::LookCreatureToHandOrDraw | LibraryInstruction::Selection { .. }
                    | LibraryInstruction::VariableSelection { .. }
                    | LibraryInstruction::RevealedLegendaryWindowWithGraveyardTreasure { .. }
                    | LibraryInstruction::SearchTargetControllerBasic { .. }
                    | LibraryInstruction::SearchTargetControllerLandWithBasicType { .. },
            },
        ) => request.validate(&crate::board_adapter(cb), state, catalog, entry)?,
        (
            PendingInstruction::PrivateMove { request },
            Operation::SelectFromHand { .. }
            | Operation::Library {
                instruction:
                    LibraryInstruction::LookCreatureToHandOrDraw | LibraryInstruction::Selection { .. }
                    | LibraryInstruction::VariableSelection { .. }
                    | LibraryInstruction::RevealedLegendaryWindowWithGraveyardTreasure { .. }
                    | LibraryInstruction::SearchTargetControllerBasic { .. }
                    | LibraryInstruction::SearchTargetControllerLandWithBasicType { .. },
            },
        ) => request.validate(&crate::board_adapter(cb), state, catalog, entry)?,
        (PendingInstruction::Throne { request }, Operation::DungeonThroneOfTheDeadThree) => {
            request.validate(&crate::flow_adapter(cb), state, catalog, entry)?;
        }
        (PendingInstruction::Tomb { request }, Operation::TombChoice { .. }) => {
            request.validate(&crate::board_adapter(cb), state, catalog, entry)?;
        }
        (PendingInstruction::SeatDrawOffer { seat }, Operation::OfferSeatDraw { .. }) => {
            seat_draw_offer::slot(cb, state, catalog, entry, *seat)?;
        }
        (PendingInstruction::Apnap { request }, Operation::ChooseCardsApnap { .. }) => {
            request.validate(&crate::board_adapter(cb), state, catalog, entry)?;
        }
        (PendingInstruction::ApnapMove { request }, Operation::ChooseCardsApnap { .. }) => {
            request.validate(&crate::board_adapter(cb), state, catalog, entry)?;
        }
        (
            PendingInstruction::CommittedSacrifice { request },
            Operation::CommittedSacrifice { .. },
        ) => {
            request.validate(&crate::board_adapter(cb), state, catalog, entry)?;
        }
        (PendingInstruction::AuraReturn { request }, operation) => {
            request.validate(&crate::board_adapter(cb), state, catalog, entry, operation, &active_path)?;
        }
        (
            PendingInstruction::RevealedAura { receipt, choice },
            Operation::RevealLibraryTopFor { .. }
            | Operation::Library {
                instruction: LibraryInstruction::RevealLandOrHand
                    | LibraryInstruction::RevealCreatureOrGraveyard
                    | LibraryInstruction::RevealCreatureOtherwiseMayBottom,
            },
        ) => {
            target_reveal::validate_aura_choice(cb, 
                state,
                catalog,
                entry,
                &active_path,
                receipt,
                choice,
            )?;
        }
        (
            PendingInstruction::RevealedEntry {
                receipt,
                continuation,
                attachment,
            },
            Operation::RevealLibraryTopFor { .. }
            | Operation::Library {
                instruction: LibraryInstruction::RevealLandOrHand
                    | LibraryInstruction::RevealCreatureOrGraveyard
                    | LibraryInstruction::RevealCreatureOtherwiseMayBottom
                    | LibraryInstruction::RevealLandTappedOtherwiseDraw
                    | LibraryInstruction::RevealTopToHandLoseManaValue
                    | LibraryInstruction::RevealTopToHandLife { .. }
                    | LibraryInstruction::RevealDefendingTopLandToHand,
            },
        ) => {
            target_reveal::validate_revealed_entry(cb, 
                state,
                catalog,
                entry,
                &active_path,
                receipt,
                continuation,
            )?;
            if let Some(host) = attachment {
                target_reveal::validate_aura_host(cb, 
                    state,
                    catalog,
                    entry,
                    &active_path,
                    receipt,
                    host,
                )?;
            }
        }
        (PendingInstruction::Draw { request }, Operation::DrawByPublicCount { .. }) => {
            request.validate(&crate::flow_adapter(cb), state, catalog, entry, &active_path)?;
        }
        (PendingInstruction::Draw { request }, Operation::DrawAmount { amount })
            if amounts::uses_target_player_battlefield_count(amount) =>
        {
            request.validate(&crate::flow_adapter(cb), state, catalog, entry, &active_path)?;
        }
        (PendingInstruction::Draw { request }, Operation::ChooseCardsApnap { selection })
            if selection.action == np_card_program::artifacts::ApnapAction::DiscardDrawCount =>
        {
            request.validate(&crate::flow_adapter(cb), state, catalog, entry, &active_path)?;
        }
        (
            PendingInstruction::Draw { request },
            Operation::DungeonMadWizardLair
            | Operation::Library { instruction: LibraryInstruction::RevealTopDrawIfCreature
                | LibraryInstruction::LookCreatureToHandOrDraw }
            | Operation::Library { instruction: LibraryInstruction::RevealLandTappedOtherwiseDraw }
            | Operation::Library { instruction: LibraryInstruction::Parley { .. } }
            | Operation::DiscardHandsDrawGreatest
            | Operation::OptionalWholeHandRedraw { .. }
            | Operation::DrawOpponentHandSurplus | Operation::DrawTargetOpponentHandSurplus
            | Operation::DrawRevealDiscardNonland | Operation::Draw { .. }
            | Operation::OfferSeatDraw { .. }
            | Operation::ApplyCreatureModifierPlan {
                plan: np_card_program::artifacts::instruction::CreatureModifierPlan::GrowAndDrawIfToxic,
            }
            | Operation::DrawFor { .. }
            | Operation::DrawForSourceDeathCounter { .. }
            | Operation::PlaceCountersThenFollowup {
                followup: np_card_program::artifacts::instruction::CounterSetFollowup::EnteredCreaturesDrawAtTwo,
            }
            | Operation::EntrantPower { effect: np_card_program::artifacts::instruction::EntrantPowerEffect::DrawAtLeastThreeOtherwiseCounters }
            | Operation::DrawIfAnotherCreatureDiedAttacking { .. }
            | Operation::DrawForAttackAvoidingController
            | Operation::DrawFromResult { .. }
            | Operation::DrawAmount {
                amount: AmountExpr::Captured(np_card_program::artifacts::quantity::BoundAmountRef::PaidObject { .. }
                    | np_card_program::artifacts::quantity::BoundAmountRef::CastManaColorCount
                    | np_card_program::artifacts::quantity::BoundAmountRef::CounterTargetManaValue
                    | np_card_program::artifacts::quantity::BoundAmountRef::PaidAddonCount { .. }
                    | np_card_program::artifacts::quantity::BoundAmountRef::TargetPlayerHandCount { slot: 0 }),
            }
            | Operation::DrawForAmount { .. }
            | Operation::DrawBySelfCombatD20
            | Operation::DrawControllerAndOpponents { .. }
            | Operation::ReturnLinkedWithSubtypeDraw { .. }
            | Operation::SelectFromHand {
                instruction: np_card_program::artifacts::HandSelection::BottomThenDraw { .. }
                    | np_card_program::artifacts::HandSelection::ShuffleSelectedThenDraw
            },
        ) => {
            request.validate(&crate::flow_adapter(cb), state, catalog, entry, &active_path)?;
        }
        (
            PendingInstruction::CounterPayment { request },
            Operation::CounterUnlessPaid { target, price },
        ) => {
            conditional_counter::validate(state, entry, request, usize::from(*target), price)?;
        }
        (
            PendingInstruction::CounterPayment { request },
            Operation::CounterUnlessPaidAmount { target, amount, result },
        ) => {
            let generic = conditional_counter::dynamic_amount(cb, state, catalog, entry, usize::from(*target), amount)?;
            if result.is_some() {
                let price = conditional_counter::generic_price(generic)?;
                conditional_counter::validate(state, entry, request, usize::from(*target), &price)?;
            } else {
                conditional_counter::validate_dynamic(state, entry, request, usize::from(*target), generic)?;
            }
        }
        (
            PendingInstruction::OptionalMana { request },
            Operation::OfferOptionalManaPayment { .. } | Operation::OfferFlexibleManaPayment { .. },
        ) => {
            request.validate_operation(&crate::board_adapter(cb), state, catalog, entry)?;
        }
        (PendingInstruction::ControlledAttachmentSet { request }, Operation::ControlledAttachmentSet { target: 0 }) => {
            request.validate(&crate::board_adapter(cb), state, catalog, entry)?;
        }
        (
            PendingInstruction::PutGraveyardTargetsInLibrary { request },
            Operation::PutGraveyardTargetsInLibrary { .. },
        ) => {
            request.validate(&crate::board_adapter(cb), state, entry)?;
        }
        (
            PendingInstruction::MadnessCast {
                exiled_object,
                path,
            },
            Operation::MadnessCastChoice { .. },
        ) => {
            if entry.object.source != Some(*exiled_object) {
                return Err(invalid_state(
                    "madness cast choice lost its bound exiled card",
                ));
            }
            state
                .validate_madness_exiled_card(entry.object.controller, *exiled_object)
                .map_err(|error| effect_error(entry, error))?;
            zone_results::validate_madness_cast_choice(cb, 
                state,
                catalog,
                entry,
                path,
                *exiled_object,
                false,
            )?;
        }
        (
            PendingInstruction::Discover { request },
            Operation::Discover { .. }
            | Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { .. },
        ) => {
            request.validate(&crate::flow_adapter(cb), state, catalog, entry)?;
        }
        (
            PendingInstruction::DiscoverMove { request },
            Operation::Discover { .. }
            | Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { .. },
        ) => {
            request.validate(&crate::flow_adapter(cb), state, catalog, entry)?;
        }
        (
            PendingInstruction::DamageThenReanimate { continuation, .. },
            Operation::ReanimateGraveyardTargetsWithSelfDamage,
        ) => {
            events::validate_damage_continuation_with_catalog(cb, state, catalog, continuation)
                .map_err(|error| effect_error(entry, error))?;
        }
        (
            PendingInstruction::ReturnOwnCommanderToHand { request },
            Operation::ReturnOwnCommanderToHand,
        ) => {
            request.validate(state, entry)?;
        }
        (
            PendingInstruction::OwnedCommanderManaValue { request },
            Operation::DrawAndLoseLifeByOwnedCommanderManaValue,
        ) => {
            request.validate(state, entry)?;
        }
        (PendingInstruction::EffectMana, Operation::AddOneMana) => {}
        (PendingInstruction::WizardCast { request }, Operation::DungeonMadWizardLair) => {
            request.validate(&crate::flow_adapter(cb), state, catalog, entry)?;
        }
        (
            PendingInstruction::BoundedHandCast { request },
            Operation::BoundedHandCast { .. },
        ) => {
            request.validate_authored(&crate::flow_adapter(cb), state, catalog, entry)?;
        }
        (
            PendingInstruction::CastTargetedGraveyard { request },
            Operation::CastTargetedGraveyardSpell { .. },
        ) => {
            request.validate(state, entry)?;
        }
        (PendingInstruction::Soulbond { request }, Operation::SoulbondChoice) => {
            request.validate(&crate::board_adapter(cb), state, catalog, entry)?;
        }
        (PendingInstruction::CipherEncode { request }, Operation::EncodeCipher) => {
            request.validate(&crate::flow_adapter(cb), state, catalog, entry)?;
        }
        (PendingInstruction::CipherMove { request }, Operation::EncodeCipher) => {
            request.validate(&crate::flow_adapter(cb), state, catalog, entry)?;
        }
        (PendingInstruction::CipherCopy { request }, Operation::CastEncodedCopy) => {
            request.validate_copy(&crate::flow_adapter(cb), state, catalog, entry)?;
        }
        (PendingInstruction::Champion { request }, Operation::ChooseChampionExile { predicate, .. }) => {
            request.validate(&crate::board_adapter(cb), state, catalog, entry, predicate)?;
        }
        (PendingInstruction::ChampionMove { selected, continuation }, Operation::ChooseChampionExile { predicate, .. }) => {
            champion::validate_move(cb, state, catalog, entry, predicate, *selected, continuation)?;
        }
        (
            PendingInstruction::ChooseAttackingTokenDestinations { request },
            Operation::ChooseAttackingTokenDestinations { .. },
        ) => {
            request.validate(&crate::board_adapter(cb), state, catalog, entry, operation)?;
        }
        (PendingInstruction::Echo { request }, Operation::Echo { price }) => {
            echo::validate(state, catalog, entry, request, price)?
        }
        (
            PendingInstruction::ChooseMana { request },
            Operation::ChooseManaAmount { amount, combination, colors, .. },
        ) => {
            let count = amounts::magnitude(cb, state, catalog, entry, amount)?;
            choose_mana::validate(state, catalog, entry, request, count, *combination, *colors)?;
        }
        (PendingInstruction::ChooseMana { request }, Operation::ChooseTurnMana { amount }) => {
            let count = amounts::magnitude(cb, state, catalog, entry, amount)?;
            choose_mana::validate(state, catalog, entry, request, count, false, [true; 5])?;
        }
        (PendingInstruction::ChooseMana { request }, Operation::OfferManaForOpponentsIslands) => {
            if choose_mana::optional_islands_request(cb, state, catalog, entry)?.as_ref() != Some(request) {
                return Err(invalid_state("held mana differs from the live opponent land count"));
            }
        }
        (
            PendingInstruction::ChooseMana { request },
            Operation::ChooseMana {
                amount,
                combination,
                colors,
            },
        ) => {
            choose_mana::validate(state, catalog, entry, request, *amount, *combination, *colors)?;
        }
        (PendingInstruction::PublicLibraryPiles { request }, Operation::PublicLibraryPiles { .. }) => {
            request.validate(&crate::flow_adapter(cb), state, catalog, entry)?;
        }
        (PendingInstruction::ChooseOption { request }, Operation::ChooseOption { .. } | Operation::CollectiveSourceDamage { .. }
            | Operation::ReanimateAfterMill | Operation::BounceForPowerCounters | Operation::ReanimateAttacking | Operation::OfferLifeToCounterCast { .. }
            | Operation::MoveCounters { from:Some(0),to:Some(1),kind:None,count:Some(1),optional:false }
            | Operation::DrawOpponentHandSurplus | Operation::ChooseControlRecipient { .. }
            | Operation::SpareBeforeDestruction { .. } | Operation::ChoosePublicObject { .. }) => {
            request.validate(&crate::board_adapter(cb), state, catalog, entry)?;
        }
        (
            PendingInstruction::CopyRetarget { request },
            Operation::ChangeSingleSpellTarget | Operation::ChangeSingleStackTarget
            | Operation::RedirectStackTargetToSource { .. } | Operation::ChooseNewStackTargets | Operation::CopyStackItem {
                target_mode: StackCopyTargetMode::Retarget,
                ..
            },
        ) => {
            if !request.matches_operation(&crate::board_adapter(cb), state, entry, operation)? {
                return Err(invalid_state("Retarget request changed its operation"));
            }
            request.validate(&crate::board_adapter(cb), state, catalog, entry)?;
        }
        (
            PendingInstruction::BasicLandType { request },
            Operation::ChooseBasicLandType { .. },
        ) => {
            let _ = request.slot(&crate::board_adapter(cb), state, catalog, entry)?;
        }
        (
            PendingInstruction::CreatureType { request },
            Operation::ChooseCreatureType {
                effect: np_card_program::artifacts::CreatureTypeChoiceEffect::SetSubtypes { .. }
                    | np_card_program::artifacts::CreatureTypeChoiceEffect::TreasureForControlledCreatures { .. },
                ..
            },
        ) => {
            // Validates anchor, schema, target/actor liveness, exclusion, and empty prior
            // public answers until events.rs carries a creature-type choice event.
            let _ = request.slot(&crate::board_adapter(cb), state, catalog, entry, &[])?;
        }
        (PendingInstruction::OptionalHandRedraw { request }, Operation::OptionalWholeHandRedraw { .. }) => {
            request.validate(&crate::flow_adapter(cb), state, catalog, entry)?;
        }
        (
            PendingInstruction::DiscardHandsMove { request },
            Operation::DiscardRandomAmount { .. } | Operation::DiscardHands { .. } | Operation::DiscardHandsThenDraw { .. }
            | Operation::DiscardHandsDrawGreatest | Operation::ShuffleHandThenDraw { .. }
            | Operation::OptionalWholeHandRedraw { .. }
            | Operation::DrawRevealDiscardNonland,
        ) => {
            request.validate(&crate::flow_adapter(cb), state, catalog, entry)?;
        }
        (
            PendingInstruction::DiscardDrawUpTo { request },
            Operation::DiscardDrawUpTo { .. },
        ) => {
            request.validate(state, entry)?;
        }
        (PendingInstruction::HandInspection { request }, Operation::InspectHandAndAct { action, .. })
            if request.action() == *action => {
            request.validate_authored(&crate::board_adapter(cb), state, catalog, entry)?;
        }
        (
            PendingInstruction::HandInspectionMove { request },
            Operation::InspectHandAndAct { action, .. },
        ) if request.action() == *action => {
            request.validate_authored(&crate::board_adapter(cb), state, catalog, entry)?;
        }
        (
            PendingInstruction::TargetLibraryInspection { request },
            Operation::InspectTargetLibrary { .. },
        ) => {
            request.validate(&crate::board_adapter(cb), state, catalog, entry)?;
        }
        (
            PendingInstruction::TargetLibraryInspectionMove { request },
            Operation::InspectTargetLibrary { .. },
        ) => {
            request.validate(&crate::board_adapter(cb), state, catalog, entry)?;
        }
        (PendingInstruction::Exploit { request }, Operation::Exploit) => {
            request.validate(&crate::board_adapter(cb), state, catalog, entry)?;
        }
        (
            PendingInstruction::ChooseGraveyardOpponent { request },
            Operation::ChooseGraveyardCardToZone { .. },
        ) => {
            request.validate(state, entry)?;
        }
        (
            PendingInstruction::ChooseGraveyardReturn { request },
            Operation::ChooseGraveyardCardToZone { spec },
        ) => {
            request.validate_spec(&crate::board_adapter(cb), state, entry, spec)?;
            request.validate(&crate::board_adapter(cb), state, catalog, entry)?;
        }
        (
            PendingInstruction::GraveyardReturnZone { continuation },
            Operation::ChooseGraveyardCardToZone { spec },
        ) => {
            choose_graveyard_return::validate_exile_choice_zone(cb, state, entry, spec, continuation)?;
            events::validate_zone_continuation(cb, state, catalog, continuation)
                .map_err(|error| effect_error(entry, error))?;
        }
        (
            PendingInstruction::GraveyardReturnDrawZone { seat, continuation },
            Operation::ChooseGraveyardCardToZone { .. },
        ) => {
            events::validate_draw_continuation(cb, state, catalog, *seat, cause(entry), continuation)
                .map_err(|error| effect_error(entry, error))?;
        }
        (
            PendingInstruction::ExploitZone {
                sacrificed,
                controller,
                continuation,
                ..
            },
            Operation::Exploit,
        ) => {
            if *controller != entry.object.controller {
                return Err(invalid_state(
                    "exploit zone continuation belongs to a different controller",
                ));
            }
            let expected = ZoneProposal::for_object(state, *sacrificed, Zone::Graveyard, None)
                .map_err(|error| effect_error(entry, error))?;
            let options = ZoneOptions {
                cause: cause(entry),
                ..ZoneOptions::default()
            };
            if expected.origin != Zone::Battlefield
                || continuation.proposals.as_slice() != [expected]
                || &continuation.options != &options
            {
                return Err(invalid_state(
                    "exploit zone continuation changed its original proposal or cause",
                ));
            }
        }
        (
            PendingInstruction::OptionalPayment { request },
            Operation::OfferOptionalPayment { .. },
        ) => {
            request.validate_operation(&crate::board_adapter(cb), state, catalog, entry)?;
        }
        (PendingInstruction::RemoveCounters { request },
            Operation::RemoveChosenCounters { up_to_three, .. }) => {
            let subject = object_operand(target)?;
            if counter_placement::CounterRemovalChoice::prepare(state, entry, subject, *up_to_three)?
                .as_ref() != Some(request)
            {
                return Err(invalid_state("counter removal continuation changed"));
            }
        }
        (PendingInstruction::TimeTravel { request }, Operation::TimeTravel) => {
            request.validate(&crate::board_adapter(cb), state, entry)?;
        }
        (PendingInstruction::ReturnKeywordCounterChoice { request },
            Operation::ReanimateOwnCreatureWithRider {
                rider: np_card_program::artifacts::instruction::ReanimateCreatureRider::LegendaryKeywordChoice,
            }) => {
            request.validate(&crate::board_adapter(cb), state, entry)?;
        }
        (PendingInstruction::AdjustTargetCounterKinds { request },
            op @ (Operation::AdjustTargetCounterKinds | Operation::AdjustOneTargetCounter { .. })) => {
            request.validate(&crate::board_adapter(cb), state,catalog,entry,counter_kind_choice::Rule::for_operation(op))?;
        }
        (PendingInstruction::Proliferate { request }, Operation::ProliferateForCreatureArrivals) => {
            if proliferate::remaining_for_creature_arrivals(cb, state, catalog, entry)?.1 == 0 {
                return Err(invalid_state("Repeated proliferate no longer has a remaining choice"));
            }
            request.validate_stage(&crate::board_adapter(cb), state, entry, false)?;
            request.validate(&crate::board_adapter(cb), state, entry)?;
        }
        (PendingInstruction::Proliferate { request }, Operation::Proliferate | Operation::ProliferateThenPhaseOut) => {
            request.validate_stage(&crate::board_adapter(cb), state, entry, matches!(operation, Operation::ProliferateThenPhaseOut))?;
            request.validate(&crate::board_adapter(cb), state, entry)?;
        }
        (PendingInstruction::DungeonCreatureUntap { request }, Operation::UntapControlledCreaturesAfterDungeon) => {
            request.validate(&crate::flow_adapter(cb), state, catalog, entry)?;
        }
        (
            PendingInstruction::ChooseUntapLands { request },
            Operation::ChooseUntapLands {
                maximum,
                controller_scope,
            },
        ) => {
            if request.maximum() != *maximum || request.controller_scope() != *controller_scope {
                return Err(invalid_state(
                    "choose_untap_lands continuation differs from its active instruction",
                ));
            }
            request.validate(&crate::board_adapter(cb), state, catalog, entry)?;
        }
        (
            PendingInstruction::RevealColoredHand { request },
            Operation::RevealColoredHandThenEffect { color, followup },
        ) => {
            if request.color() != *color || request.followup() != followup {
                return Err(invalid_state(
                    "reveal_colored_hand continuation differs from its active instruction",
                ));
            }
            request.validate(&crate::board_adapter(cb), state, catalog, entry)?;
        }
        (
            PendingInstruction::CounterPayment { request },
            Operation::RevealColoredHandThenEffect {
                color: Some(color),
                followup:
                    np_card_program::artifacts::ColoredHandFollowup::CounterUnlessPay {
                        target,
                        generic_coefficient,
                    },
            },
        ) => {
            let generic = reveal_colored_hand::scaled_disclosure_amount(
                state, catalog, entry, *color, *generic_coefficient,
            )?;
            conditional_counter::validate_dynamic(
                state,
                entry,
                request,
                usize::from(*target),
                generic,
            )?;
        }
        (PendingInstruction::SearchDepartedName { request }, Operation::SearchDepartedNameAcrossZones { .. }) => {
            request.validate(&crate::board_adapter(cb), state, catalog, entry)?;
        }
        (
            PendingInstruction::SearchNamed { request },
            Operation::SearchNamedLibraryOrGraveyard { .. }
            | Operation::SearchTargetNamedLibrary { .. },
        ) => {
            request.validate(&crate::board_adapter(cb), state, catalog, entry)?;
        }
        (
            PendingInstruction::SearchPartition { request },
            Operation::Library { instruction: LibraryInstruction::SearchAndPartition { .. } },
        ) => request.validate(&crate::board_adapter(cb), state, catalog, entry)?,
        (PendingInstruction::Clash { request },
            Operation::Library { instruction: LibraryInstruction::Clash { .. } }) =>
            request.validate(&crate::flow_adapter(cb), state, catalog, entry)?,
        (PendingInstruction::CumulativeUpkeep { request }, Operation::CumulativeUpkeepHybrid { colors }) =>
            cumulative_upkeep::validate_hybrid(state, entry, request, *colors)?,
        (
            PendingInstruction::CumulativeUpkeep { request },
            Operation::CumulativeUpkeep { cost_per_counter },
        ) => {
            cumulative_upkeep::validate(state, catalog, entry, request, cost_per_counter)?;
        }
        (
            PendingInstruction::CumulativeUpkeepLife { request },
            Operation::CumulativeUpkeepLife { life_per_counter },
        ) => request.validate(state, entry, *life_per_counter)?,
        (PendingInstruction::CumulativeUpkeepUnits { request }, Operation::CumulativeUpkeepUnits { cost }) =>
            request.validate(state, entry, *cost)?,
        (PendingInstruction::CumulativeUpkeepAddMana {request},Operation::CumulativeUpkeepAddMana {color}) =>
            request.validate(state,entry,*color)?,
        (
            PendingInstruction::CumulativeUpkeepObjects { request },
            Operation::CumulativeUpkeepObjects { .. },
        ) => request.validate(state, catalog, entry)?,
        (PendingInstruction::Extort { request }, Operation::Extort) => {
            optional::validate_optional_hybrid_wb_mana(
                entry,
                request,
                entry.object.controller,
                &ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
                "extort payment lost its exact anchor, controller, or {W/B} price",
            )?;
        }
        (
            PendingInstruction::ModularTransfer {
                actor,
                source,
                target,
                count,
            },
            Operation::OfferModularCounterTransfer { target: op_target },
        ) => {
            if *actor != entry.object.controller
                || entry.object.source != Some(*source)
                || target != op_target
                || *count == 0
                || modular_source_plus_one_counters(cb, state, *source) != *count
            {
                return Err(invalid_state(
                    "modular counter transfer continuation lost its source, target, actor, or +1/+1 counter count",
                ));
            }
        }
        (
            PendingInstruction::GraftTransfer {
                actor,
                source,
                destination,
            },
            Operation::OfferGraftCounterMovement,
        ) => {
            let event_object = resolve_live_event_object(cb, 
                state,
                entry,
                EventObjectRef::EntryObject,
                "offer_graft_counter_movement",
            )?;
            if *actor != entry.object.controller
                || entry.object.source != Some(*source)
                || event_object != Some(*destination)
                || *source == *destination
                || !live_graft_source_has_plus_one_counter(state, *source)
                || !is_live_battlefield_object(state, *destination)
            {
                return Err(invalid_state(
                    "graft counter transfer continuation lost its source, entering permanent, actor, or +1/+1 counter",
                ));
            }
        }
        (PendingInstruction::RingBearerChoice { request }, Operation::TemptWithTheRing) => {
            request.validate(&crate::flow_adapter(cb), state, catalog, entry.object.controller)?;
        }
        (
            PendingInstruction::VentureRoomChoice { request },
            Operation::VentureIntoDungeon | Operation::VentureIntoUndercity,
        ) => {
            let (mode, actor) = if matches!(operation, Operation::VentureIntoUndercity) {
                (dungeon::VentureMode::Undercity, events::initiative_beneficiary(cb, state, catalog, entry)?)
            } else {
                (dungeon::VentureMode::Ordinary, entry.object.controller)
            };
            if request.mode() != mode {
                return Err(invalid_state("dungeon continuation changed its venture mode"));
            }
            dungeon::rooms::validate_choice(&crate::flow_adapter(cb), catalog, state, request, actor)?;
        }
        (
            PendingInstruction::Connive {
                actor,
                permanent,
                count,
                path: _,
                domain,
            },
            Operation::Connive {
                card,
                player,
                count: op_count,
            },
        ) => {
            let expected = if *card == ConniveCardRef::EquippedCombatDealer {
                connive::equipped_subject(state, entry)?.1
            } else { *op_count };
            if *count == 0 || *count != expected {
                return Err(invalid_state("connive continuation lost its committed count"));
            }
            if !state.player(*actor).is_ok_and(|seat| seat.in_game)
                || domain.actor() != *actor
                || domain.owner() != *actor
                || domain.scope() != PrivateZoneScope::Hand
                || domain.subjects().is_empty()
            {
                return Err(invalid_state(
                    "connive continuation lost its authorized hand domain",
                ));
            }
            let current = state.inspect_private_domain(*actor, *actor, PrivateZoneScope::Hand)
                .map_err(|error| effect_error(entry, error))?;
            if current != *domain {
                return Err(invalid_state("Connive continuation changed the committed hand domain"));
            }
            match card {
                ConniveCardRef::Source => {
                    if entry.object.source != Some(*permanent) {
                        return Err(invalid_state(
                            "connive continuation lost its source permanent",
                        ));
                    }
                }
                ConniveCardRef::EquippedCombatDealer => {
                    if connive::equipped_subject(state, entry)?.0 != *permanent {
                        return Err(invalid_state("Connive continuation changed the original wearer"));
                    }
                }
                ConniveCardRef::Target { slot } => {
                    if entry.object.targets.get(usize::from(*slot))
                        != Some(&Target::Object { object: *permanent })
                    {
                        return Err(invalid_state("connive continuation lost its original target permanent"));
                    }
                }
            }
            match player {
                ConnivePlayerRef::SourceConniveController => {
                    if bindings::bound_object_controller(cb, state, entry, *permanent)? != Some(*actor) {
                        return Err(invalid_state(
                            "connive continuation changed its controlling seat",
                        ));
                    }
                }
                ConnivePlayerRef::TargetCurrentController { slot } => {
                    let object = object_operand(entry.object.targets.get(usize::from(*slot)).copied())?;
                    if bindings::bound_object_controller(cb, state, entry, object)? != Some(*actor) {
                        return Err(invalid_state("connive continuation changed its target controller"));
                    }
                }
            }
            state
                .validate_private_selection(domain, &[])
                .map_err(|error| effect_error(entry, error))?;
        }
        (PendingInstruction::FaceDownChoice {actor,domain,..}, Operation::ManifestHand | Operation::CloakTopFiveChooseTwo) => {
            let allowed = match operation {
                Operation::ManifestHand => domain.scope() == PrivateZoneScope::Hand,
                _ => domain.scope() == (PrivateZoneScope::LibraryTop { requested:5 })
                    && domain.subjects().iter().all(|&object| state.library_known_to(*actor,object)),
            };
            if !allowed || *actor != entry.object.controller || domain.owner()!=*actor || domain.actor()!=*actor
                || domain.subjects().is_empty() || !state.player(*actor)?.in_game
            { return Err(invalid_state("face-down selection lacks its bound controller or private domain")); }
            state.validate_private_selection(domain,&[])?;
        }
        (
            PendingInstruction::ManifestDread {
                actor,
                path: _,
                domain,
            },
            op @ (Operation::ManifestDread | Operation::ManifestDreadAttachSource
                | Operation::ManifestDreadWithCounters { .. } | Operation::ManifestForTargetController { dread: true }),
        ) => {
            let expected = if matches!(op, Operation::ManifestForTargetController { .. }) {
                manifest::target_controller(cb, state, catalog, entry)?
            } else { Some(entry.object.controller) };
            if Some(*actor) != expected
                || !state.player(*actor).is_ok_and(|seat| seat.in_game)
                || domain.actor() != *actor
                || domain.owner() != *actor
                || domain.scope() != (PrivateZoneScope::LibraryTop { requested: 2 })
                || domain.subjects().len() != 2
            {
                return Err(invalid_state(
                    "manifest dread continuation lost its authorized top-2 library domain",
                ));
            }
            if !domain
                .subjects()
                .iter()
                .all(|&reference| state.library_known_to(*actor, reference))
            {
                return Err(invalid_state(
                    "manifest dread continuation lost its private look knowledge",
                ));
            }
            state
                .validate_private_selection(domain, &[])
                .map_err(|error| effect_error(entry, error))?;
        }
        (PendingInstruction::AmassArmy { actor, candidates, .. }, Operation::Amass { amount, .. }) => {
            let expected = tokens::amass_options(cb, state, catalog, entry.object.controller)?;
            if *actor != entry.object.controller || expected.len() < 2 || *candidates != expected {
                return Err(invalid_state("amass lost its exact controlled Army cohort"));
            }
            amounts::magnitude(cb, state, catalog, entry, amount)?;
        }
        (
            PendingInstruction::PopulateChoice { actor, candidates, .. },
            Operation::Populate | Operation::PopulateWithHasteAndCleanup,
        ) => {
            let expected = tokens::populate_candidates(cb, state, catalog, entry.object.controller)?;
            if *actor != entry.object.controller || expected.len() < 2 || *candidates != expected {
                return Err(invalid_state("populate continuation lost its exact controlled creature tokens"));
            }
        }
        (
            PendingInstruction::BolsterTie { actor, candidates, amount, .. },
            op @ (Operation::Bolster { .. }
            | Operation::BolsterArtifactTokenNames
            | Operation::BolsterTappedCreatures),
        ) => {
            let (count, expected) = bolster_options(cb, state, catalog, entry, op)?;
            if *actor != entry.object.controller || count == 0 || *amount != count
                || expected.len() < 2 || *candidates != expected
            {
                return Err(invalid_state("bolster tie lost its minimum toughness cohort"));
            }
        }
        (
            PendingInstruction::ChooseDamageSource { request },
            Operation::ChooseDamageSource {
                source_predicate, ..
            },
        ) => {
            if request.actor != entry.object.controller {
                return Err(invalid_state(
                    "choose_damage_source continuation belongs to a different controller",
                ));
            }
            if request.candidates.is_empty() {
                return Err(invalid_state(
                    "choose_damage_source continuation has no offered candidates",
                ));
            }
            let distinct: std::collections::BTreeSet<_> =
                request.candidates.iter().copied().collect();
            if distinct.len() != request.candidates.len() {
                return Err(invalid_state(
                    "choose_damage_source continuation repeats a candidate incarnation",
                ));
            }
            let expected =
                choose_damage_source_candidates(cb, state, catalog, entry, source_predicate)?;
            if expected != request.candidates {
                return Err(invalid_state(
                    "choose_damage_source candidate set changed before selection",
                ));
            }
        }
        (
            PendingInstruction::ChooseExiledForPlay { request },
            Operation::ExileTopAndChooseForPlay { duration, .. },
        ) => {
            if request.duration != *duration {
                return Err(invalid_state(
                    "exile-top chosen-play continuation lost its authored duration",
                ));
            }
            request.validate(state, entry)?;
        }
        (
            PendingInstruction::DestroyAllReplacement { continuation, .. },
            op @ (Operation::DestroyForControllerTokens { .. } | Operation::DestroyTargets { .. } | Operation::DestroyAttachedSet { .. } | Operation::DestroyByManaValue { .. } | Operation::DestroyCreatureIf { .. } | Operation::SpareBeforeDestruction { .. } | Operation::DestroyEventObject { .. } | Operation::ChoosePublicObject { choice: np_card_program::artifacts::instruction::PublicObjectChoice::GreatestPowerDestroyEachOpponent | np_card_program::artifacts::instruction::PublicObjectChoice::LeastPowerDestroy }),
        ) => {
            let expected = sweep_proposals(cb, state, catalog, entry, op)?;
            if expected.is_empty() || &continuation.proposals != expected.as_slice()
                || !&continuation.companions.is_empty()
            {
                return Err(invalid_state("destruction changed its original proposals"));
            }
            events::validate_destruction_continuation(cb, state, catalog, continuation)
                .map_err(|error| effect_error(entry, error))?;
        }
        (
            PendingInstruction::DestroyAllReplacement { continuation, .. },
            Operation::DestroyAllWithFollowup {
                batch,
                scope: _,
                followup,
            },
        ) => {
            followup.validate()?;
            ensure_supported_destroy_all_followup(catalog, followup)?;
            let expected =
                batch::destruction_event_proposals(cb, state, catalog, entry, batch, cause(entry))?;
            if expected.is_empty()
                || &continuation.proposals != expected.as_slice()
                || !&continuation.companions.is_empty()
            {
                return Err(invalid_state(
                    "destroy-all replacement continuation changed its original proposals",
                ));
            }
            events::validate_destruction_continuation(cb, state, catalog, continuation)
                .map_err(|error| effect_error(entry, error))?;
        }
        (PendingInstruction::Optional { request }, Operation::OptionalControlled { optional })
            if effect.branch.is_none() =>
        {
            request.validate(entry, optional)?;
            if !optional::result_available(cb, state, catalog, entry)? {
                return Err(invalid_state("optional reply was already consumed this turn"));
            }
            let actor = if optional.is_optional_declared_attacker_token() {
                np_rules_effects_permanents::tokens::declared_attack::actor(
                    &crate::board_adapter(cb),
                    state,
                    entry,
                )?
            } else {
                batch::bound_player(cb, state, catalog, entry, &optional.actor)?
            };
            if actor != Some(request.actor()) {
                return Err(invalid_state(
                    "optional reply belongs to a different affected player",
                ));
            }
        }
        _ => {
            return Err(invalid_state(
                "effect continuation does not match the active operation",
            ));
        }
    }
    Ok(())
}

pub fn creature_type_set_subtypes_recipients<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    targets: np_card_program::artifacts::CreatureTypeTargetSet,
) -> Result<Vec<ObjectRef>, Error> {
    use np_card_program::artifacts::CreatureTypeTargetSet;
    match targets {
        CreatureTypeTargetSet::SourceZoneObject => {
            let Some(source) = entry.object.source else {
                return Ok(Vec::new());
            };
            let Ok(card) = state.object(source) else {
                return Ok(Vec::new());
            };
            if card.zone == Zone::Battlefield && !card.phased_out {
                Ok(vec![source])
            } else {
                Ok(Vec::new())
            }
        }
        CreatureTypeTargetSet::Target0 => {
            let Some(Target::Object { object }) = bindings::current_bound_target(state, entry, 0)?
            else {
                return Ok(Vec::new());
            };
            let Ok(card) = state.object(object) else {
                return Ok(Vec::new());
            };
            if card.zone != Zone::Battlefield || card.phased_out {
                return Ok(Vec::new());
            }
            let Some(facts) = layers::current_characteristics(cb, state, catalog, object)? else {
                return Ok(Vec::new());
            };
            if facts.has_type(CardType::Creature) {
                Ok(vec![object])
            } else {
                Ok(Vec::new())
            }
        }
        CreatureTypeTargetSet::SourceEnchantedPermanent => {
            let Some(source) = entry.object.source else {
                return Ok(Vec::new());
            };
            // Note: Aura LKI after source departure (CR 608.2h) is a known remaining gap.
            Ok(attached_permanent::resolve_attached_permanent(cb, 
                state,
                catalog,
                source,
                &[CardType::Creature],
                None,
            )?
            .into_iter()
            .collect())
        }
        CreatureTypeTargetSet::BattlefieldCreatures { controller_only } => {
            let predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: if controller_only {
                    np_card_program::artifacts::ControllerRelation::ContextController
                } else {
                    np_card_program::artifacts::ControllerRelation::Any
                },
                types_any: vec![CardType::Creature],
                ..Default::default()
            };
            layers::select_battlefield(cb, state, catalog, &predicate, match_context(entry))
        }
    }
}

pub fn resume_instruction<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    effect: EffectContinuation,
    selection: &Selection,
    grant: NativeDecisionReceipt,
) -> Result<EffectProgress, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = ();
    validate_continuation_binding(cb, state, catalog, entry, &effect)?;
    let scoped = match splice_step_frame(cb, catalog, entry)? {
        Some(SpliceStep::Frame(frame)) => Some(frame),
        Some(SpliceStep::Exhausted) => {
            return Err(invalid_state(
                "effect continuation lies past the end of spliced instructions",
            ));
        }
        None => modal_occurrence::frame(cb, catalog, entry)?,
    };
    if let Some(scoped_entry) = scoped.as_ref() {
        let mut inner = effect;
        inner.frame = InstructionFrame::from(scoped_entry);
        let progress = resume_instruction_inner(cb, state, catalog, scoped_entry, inner, selection, grant)?;
        return Ok(rebind_pending_frame(progress, entry));
    }
    resume_instruction_inner(cb, state, catalog, entry, effect, selection, grant)
}

pub fn resume_instruction_inner<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    effect: EffectContinuation,
    selection: &Selection,
    grant: NativeDecisionReceipt,
) -> Result<EffectProgress, Error> {
    let ordered = effect
        .pending
        .owned_path()
        .cloned()
        .or_else(|| effect.instruction_path.clone());
    let approved = effect.approved;
    let branch = effect.branch;
    let progress = match effect.pending {
        PendingInstruction::Damage { continuation } => {
            let selected = cb.scheduler_decode_damage_replacement(&continuation.choice, selection)?;
            let progress =
                events::resume_damage_with_catalog(cb, state, catalog, continuation, selected)
                    .map_err(|error| effect_error(entry, error))?;
            if let Some(path) = ordered.as_ref()
                && entry.reflexive_body.is_empty()
                && matches!(path::operation_at(cb, catalog, entry, path)?, Operation::CollectiveSourceDamage { .. })
            {
                return choose_option::finish_collective(cb, 
                    state, catalog, entry, path,
                    match progress {
                        DamageProgress::Complete(d) => np_rules_effects_zones::host::DamageProgress::Complete(np_rules_effects_zones::host::DamageDraft::new(d)),
                        DamageProgress::Awaiting(c) => np_rules_effects_zones::host::DamageProgress::Awaiting(c),
                    },
                );
            }
            if let Some(path) = ordered.as_ref() && entry.reflexive_body.is_empty() {
                let operation = path::operation_at(cb, catalog, entry, path)?;
                normalized::finish_damage_for_operation(cb, 
                    state, catalog, entry,
                    match progress {
                        DamageProgress::Complete(d) => {
                            let original_rows = d.original_rows_snapshot();
                            let originally_proposed = d.originally_proposed_objects();
                            let original_damaged_creatures = d.original_damaged_creatures();
                            np_rules_effects_core::host::DamageProgress::Complete(np_rules_effects_core::host::DamageDraft {
                                handle: std::sync::Arc::new(d),
                                original_rows,
                                originally_proposed,
                                original_damaged_creatures,
                            })
                        }
                        DamageProgress::Awaiting(c) => np_rules_effects_core::host::DamageProgress::Awaiting(c),
                    },
                    operation,
                ).map(core_to_rt_progress)
            } else {
                finish_damage(cb, state, catalog, entry, progress)
            }
        }
        PendingInstruction::Throne { request } => request.resume(&crate::flow_adapter(cb), state, catalog, entry, selection).and_then(types::r_to_rt_effect_progress),
        PendingInstruction::Zone { continuation } => {
            let recovered;
            let zone_path = if ordered.is_none()
                && reanimation::is_followup_return(continuation_operation(cb, catalog, entry, None, branch)?)
            {
                recovered = match branch {
                    Some(_) => legacy_optional_child_path(entry)?,
                    None => InstructionPath::flat(entry.instruction)
                        .ok_or_else(|| invalid_state("reanimation has no stable root path"))?,
                };
                Some(&recovered)
            } else {
                ordered.as_ref()
            };
            let selected = cb.scheduler_decode_zone_choice(&continuation.choice, selection)?;
            let progress = events::resume_zone_change(cb, state, catalog, continuation, selected)
                .map_err(|error| effect_error(entry, error))?;
            finish_zone_change(cb, state, catalog, entry, zone_path, progress)
        }
        PendingInstruction::RecycleGraveyards { request } => {
            let selected = cb.scheduler_decode_zone_choice(&request.continuation.choice, selection)?;
            match zone_results::resume_recycle_graveyards_into_libraries(cb, 
                state, catalog, entry, request, selected,
            )? {
                zone_results::RecycleGraveyardsStep::Complete(effect) => Ok(types::zones_to_rt_progress(cb, effect)),
                zone_results::RecycleGraveyardsStep::Awaiting(request) => Ok(pending_effect(
                    entry,
                    PendingInstruction::RecycleGraveyards { request },
                )),
            }
        }
        PendingInstruction::Library { request } if request.prefix_kind().is_some() => {
            request.resume_prefix(&crate::flow_adapter(cb), state, catalog, entry, selection, grant).map(types::l_to_rt_effect_progress)
        }
        PendingInstruction::Library { request } => {
            request.resume(&crate::flow_adapter(cb), state, catalog, entry, selection)?;
            Ok(completed(true))
        }
        PendingInstruction::Private { request } => {
            request.commit_reply(&crate::board_adapter(cb), state, catalog, entry, selection, grant).map(|p| types::priv_to_rt_progress(cb, p))
        }
        PendingInstruction::PrivateMove { request } => {
            let answer = cb.scheduler_decode_zone_choice(request.choice(), selection)?;
            request.resume(&crate::board_adapter(cb), state, catalog, entry, answer).map(|p| types::priv_to_rt_progress(cb, p))
        }
        PendingInstruction::Apnap { request } => {
            match request.commit_reply(&crate::board_adapter(cb), state, catalog, entry, selection, grant)? {
                private_selection::ApnapStep::Draw(progress) => Ok(types::priv_to_rt_progress(cb, *progress)),
                private_selection::ApnapStep::Complete(applied) => Ok(completed(applied)),
                private_selection::ApnapStep::AwaitingSeat(next) => {
                    Ok(pending_effect(entry, PendingInstruction::Apnap { request: next }))
                }
                private_selection::ApnapStep::AwaitingMove(next) => {
                    Ok(pending_effect(
                        entry,
                        PendingInstruction::ApnapMove { request: next },
                    ))
                }
            }
        }
        PendingInstruction::ApnapMove { request } => {
            let answer = cb.scheduler_decode_zone_choice(request.choice(), selection)?;
            match request.resume(&crate::board_adapter(cb), state, catalog, entry, answer)? {
                private_selection::ApnapStep::Draw(progress) => Ok(types::priv_to_rt_progress(cb, *progress)),
                private_selection::ApnapStep::Complete(applied) => Ok(completed(applied)),
                private_selection::ApnapStep::AwaitingSeat(next) => {
                    Ok(pending_effect(entry, PendingInstruction::Apnap { request: next }))
                }
                private_selection::ApnapStep::AwaitingMove(next) => {
                    Ok(pending_effect(
                        entry,
                        PendingInstruction::ApnapMove { request: next },
                    ))
                }
            }
        }
        PendingInstruction::Tomb { request } => request.resume(&crate::board_adapter(cb), state, catalog, entry, selection, grant).map(|p| types::zones_to_rt_progress(cb, p)),
        PendingInstruction::CommittedSacrifice { request } => {
            match request.resume(&crate::board_adapter(cb), state, catalog, entry, selection, grant)? {
                committed_sacrifice::SacrificeStep::Complete(applied) => Ok(completed(applied)),
                committed_sacrifice::SacrificeStep::Pending(next) => Ok(pending_effect(
                    entry,
                    PendingInstruction::CommittedSacrifice { request: next },
                )),
            }
        }
        PendingInstruction::Draw { request } => {
            request.resume(&crate::flow_adapter(cb), state, catalog, entry, selection, grant.actor).map(types::l_to_rt_effect_progress)
        }
        PendingInstruction::SeatDrawOffer { seat } => {
            seat_draw_offer::resume(cb, state, catalog, entry, seat, grant.actor, selection)
        }
        PendingInstruction::AuraReturn { request } => {
            let path = ordered.as_ref().ok_or_else(|| invalid_state("Aura return has no authored path"))?;
            request.resume(&crate::board_adapter(cb), state, catalog, entry, path, selection, grant).map(|p| types::zones_to_rt_progress(cb, p))
        }
        PendingInstruction::RevealedAura { receipt, choice } => {
            let selected =
                cb.scheduler_decode_selection_cards(selection, &choice.candidates, 1, 1)?;
            let authored = ordered
                .as_ref()
                .ok_or_else(|| invalid_state("Aura host reply has no authored path"))?;
            target_reveal::accepted_aura_host(cb, 
                state,
                catalog,
                entry,
                receipt,
                choice,
                selected[0],
                authored,
                grant,
            ).map(core_to_rt_progress)
        }
        PendingInstruction::RevealedEntry {
            receipt,
            continuation,
            attachment,
        } => {
            let answer = cb.scheduler_decode_zone_choice(&continuation.choice, selection)?;
            let progress = events::resume_zone_change(cb, state, catalog, continuation, answer)
                .map_err(|error| effect_error(entry, error))?;
            target_reveal::finish_revealed_entry(cb, 
                state, catalog, entry, receipt, attachment,
                match progress {
                    ZoneProgress::Complete(d) => np_rules_effects_core::host::ZoneProgress::Complete(np_rules_effects_core::host::ZoneDraft(std::sync::Arc::new(d))),
                    ZoneProgress::Awaiting(c) => np_rules_effects_core::host::ZoneProgress::Awaiting(c),
                },
            ).map(core_to_rt_progress)
        }
        PendingInstruction::CounterPayment { request } => {
            if let Operation::CounterUnlessPaidAmount { result: Some(result), .. } =
                continuation_operation(cb, catalog, entry, ordered.as_ref(), branch)?
            {
                return conditional_counter::resume_result(cb, state, catalog, entry, request, selection, result);
            }
            conditional_counter::resume(cb, state, catalog, entry, request, selection)
        }
        PendingInstruction::OptionalMana { request } => {
            let mut progress = core_to_rt_progress(request.resume(&crate::board_adapter(cb), state, catalog, entry, selection)?);
            if let EffectProgress::Pending(decision) = &mut progress {
                decision.continuation.approved = approved;
            }
            return Ok(progress);
        }
        PendingInstruction::Soulbond { request } => {
            let paired = request.resume(&crate::board_adapter(cb), state, catalog, entry, selection, grant.actor)?;
            Ok(completed(paired))
        }
        PendingInstruction::CipherEncode { request } => {
            request.resume(&crate::flow_adapter(cb), state, catalog, entry, selection, grant).and_then(types::r_to_rt_effect_progress)
        }
        PendingInstruction::CipherMove { request } => request.resume(&crate::flow_adapter(cb), state, catalog, entry, selection).and_then(types::r_to_rt_effect_progress),
        PendingInstruction::CipherCopy { request } => request.resume_copy(&crate::flow_adapter(cb), state, catalog, entry, selection, &grant).and_then(types::r_to_rt_effect_progress),
        PendingInstruction::Champion { request } => {
            let Operation::ChooseChampionExile { pair, .. } =
                continuation_operation(cb, catalog, entry, ordered.as_ref(), branch)?
            else { return Err(invalid_state("champion choice lost its authored effect")); };
            let selected = request.selected(selection, grant.actor)?;
            champion::start_move(cb, state, catalog, entry, *pair, &request, selected)
        }
        PendingInstruction::ChampionMove { selected, continuation } => {
            let Operation::ChooseChampionExile { pair, .. } =
                continuation_operation(cb, catalog, entry, ordered.as_ref(), branch)?
            else { return Err(invalid_state("champion movement lost its authored effect")); };
            np_rules_effects_zones::champion::resume_move(&mut crate::board_adapter(cb), state, catalog, entry, *pair, selected, continuation, selection).map(|p| types::zones_to_rt_progress(cb, p))
        }
        PendingInstruction::ChooseAttackingTokenDestinations { request } => {
            let operation = continuation_operation(cb, catalog, entry, ordered.as_ref(), branch)?;
            let applied = request.resume(&crate::board_adapter(cb), state, catalog, entry, operation, selection, grant.actor)?;
            Ok(completed(applied))
        }
        PendingInstruction::ControlledAttachmentSet { request } => request.resolve(&crate::board_adapter(cb), state, catalog, entry, selection).map(perm_to_rt_progress),
        PendingInstruction::PutGraveyardTargetsInLibrary { request } => {
            request.resolve(&crate::board_adapter(cb), state, catalog, entry, selection, grant.actor, ordered.as_ref()).map(|p| types::zones_to_rt_progress(cb, p))
        }
        PendingInstruction::WizardCast { request } => {
            request.resume(&crate::flow_adapter(cb), state, catalog, entry, &grant, selection).and_then(types::r_to_rt_effect_progress)
        }
        PendingInstruction::BoundedHandCast { request } => {
            request.resume(&crate::flow_adapter(cb), state, catalog, entry, selection, &grant).and_then(crate::shims::p_to_rt_effect_progress)
        }
        PendingInstruction::CastTargetedGraveyard { request } => {
            cast_targeted_graveyard::resume_cast_targeted_graveyard(
                &crate::flow_adapter(cb),
                state, catalog, entry, request, selection,
            ).and_then(crate::shims::p_to_rt_effect_progress)
        }
        PendingInstruction::MadnessCast {
            exiled_object,
            path,
        } => {
            let cast_instead = cb.scheduler_decode_binary_choice(
                selection,
                cb.scheduler_reply_madness_cast_slot_id(),
                "cast",
                "decline",
            )?;
            let redirect = zone_results::validate_madness_cast_choice(cb, 
                state,
                catalog,
                entry,
                &path,
                exiled_object,
                cast_instead,
            )?;
            if redirect.is_some() {
                if !state.has_live_madness(entry.object.controller, exiled_object) {
                    return Err(invalid_state(
                        "madness cast selection lost its live exile designation",
                    ));
                }
                Ok(completed(true))
            } else {
                let proposal =
                    zone_results::decline_madness_to_graveyard(cb, state, entry, exiled_object)?;
                let options = ZoneOptions {
                    cause: cause(entry),
                    ..ZoneOptions::default()
                };
                let progress =
                    events::prepare_zone_with_options(cb, state, catalog, vec![proposal], options)
                        .map_err(|error| effect_error(entry, error))?;
                let ZoneProgress::Complete(draft) = progress else {
                    return Err(effect_error(
                        entry,
                        EventError::Unsupported(
                            "madness decline encountered an unresolved zone replacement choice",
                        ),
                    ));
                };
                let arrivals = events::commit_zone_change_with_demands(cb, 
                    state,
                    catalog,
                    draft,
                    std::collections::BTreeMap::new(),
                )
                .map_err(|error| effect_error(entry, error))?;
                Ok(completed(!arrivals.is_empty()))
            }
        }
        PendingInstruction::DiscoverMove { request } => {
            if request.zone.choice.actor != grant.actor {
                return Err(invalid_state("Discover replacement changed owner"));
            }
            request.resume(&crate::flow_adapter(cb), state, catalog, entry, selection).map(types::l_to_rt_effect_progress)
        }
        PendingInstruction::Discover { request } => {
            if request.actor() != grant.actor {
                return Err(invalid_state("Discover changed chooser"));
            }
            request.resume_declared(&crate::flow_adapter(cb), state, catalog, entry, selection, &grant).map(types::l_to_rt_effect_progress)
        }
        PendingInstruction::DamageThenReanimate {
            continuation,
            targets,
            path,
        } => {
            let selected = cb.scheduler_decode_damage_replacement(&continuation.choice, selection)?;
            let progress =
                events::resume_damage_with_catalog(cb, state, catalog, continuation, selected)
                    .map_err(|error| effect_error(entry, error))?;
            conditional_zone_moves::finish_reanimate_damage(cb, 
                state, catalog, entry,
                match progress {
                    DamageProgress::Complete(d) => np_rules_effects_zones::host::DamageProgress::Complete(np_rules_effects_zones::host::DamageDraft::new(d)),
                    DamageProgress::Awaiting(c) => np_rules_effects_zones::host::DamageProgress::Awaiting(c),
                },
                targets, path,
            )
        }
        PendingInstruction::ReturnOwnCommanderToHand { request } => {
            own_commander::resume_return_own_commander_to_hand(cb, 
                state, catalog, entry, request, selection,
            )
        }
        PendingInstruction::OwnedCommanderManaValue { request } => {
            own_commander::resume_owned_commander_mv_draw_lose_life(cb, 
                state, catalog, entry, request, selection,
            )
        }
        PendingInstruction::EffectMana => {
            let bundle = effect_mana_selection(selection)?;
            events::produce_effect_mana(cb, state, catalog, entry, bundle)
                .map_err(|error| effect_error(entry, error))?;
            Ok(completed(true))
        }
        PendingInstruction::Echo { request } => {
            echo::resume(cb, state, catalog, entry, request, selection)
        }
        PendingInstruction::ChooseMana { request } => {
            if let Operation::ChooseManaAmount { restriction: Some(restriction), .. } =
                continuation_operation(cb, catalog, entry, ordered.as_ref(), branch)?
            {
                let bundle = request.decode_selection(selection)?;
                events::produce_fixed_effect_mana(cb, 
                    state, catalog, entry, entry.object.controller, bundle,
                    np_card_program::artifacts::ManaRetention::EndOfStep, Some(restriction.clone()),
                ).map_err(|error| effect_error(entry, error))?;
                Ok(completed(true))
            } else {
                choose_mana::resume(cb, state, catalog, entry, request, selection)
            }
        }
        PendingInstruction::PublicLibraryPiles { request } => {
            return Ok(types::l_to_rt_effect_progress(request.resume(&crate::flow_adapter(cb), state, catalog, entry, selection, grant.actor)?));
        }
        PendingInstruction::ChooseOption { request } => {
            let mut progress = types::zones_to_rt_progress(cb, request.resume(&crate::board_adapter(cb), state, catalog, entry, selection, grant.actor)?);
            if let EffectProgress::Pending(decision) = &mut progress {
                decision.continuation.approved = approved;
            }
            return Ok(progress);
        }
        PendingInstruction::CopyRetarget { request } => {
            let copied = request.resume(&crate::board_adapter(cb), state, catalog, entry, selection, grant.actor)?;
            Ok(completed(copied))
        }
        PendingInstruction::BasicLandType { request } => {
            let active_path = ordered
                .as_ref()
                .ok_or_else(|| invalid_state("basic land type reply lost its authored path"))?;
            let chosen = request.answer(&crate::board_adapter(cb), state, catalog, entry, grant.actor, selection)?;
            let Operation::ChooseBasicLandType { targets, .. } =
                path::operation_at(cb, catalog, entry, active_path)?
            else {
                return Err(invalid_state(
                    "basic land type reply lost its authored parent",
                ));
            };
            let recipients = match targets {
                np_card_program::artifacts::instruction::BasicLandTypeTargetSet::Target0 => {
                    match bindings::current_bound_target(state, entry, 0)? {
                        Some(Target::Object { object }) => vec![object],
                        _ => return Ok(completed(false)),
                    }
                }
                np_card_program::artifacts::instruction::BasicLandTypeTargetSet::ControlledLands => {
                    let controller = entry.object.controller;
                    let mut out = Vec::new();
                    for card in state.battlefield() {
                        if card.controller != controller || card.phased_out {
                            continue;
                        }
                        if layers::current_characteristics(cb, state, catalog, card.reference())?
                            .is_some_and(|facts| facts.has_type(CardType::Land))
                        {
                            out.push(card.reference());
                        }
                    }
                    out
                }
            };
            let applied = layers::set_basic_land_type_until_end_of_turn(cb, 
                state, catalog, &recipients, chosen,
            )?;
            Ok(completed(applied))
        }
        PendingInstruction::CreatureType { request } => {
            let active_path = ordered
                .as_ref()
                .ok_or_else(|| invalid_state("creature type reply lost its authored path"))?;
            match request.answer(&crate::board_adapter(cb), state, catalog, entry, &[], grant.actor, selection)? {
                np_rules_state_data::effects::creature_type::Step::Next(_) => Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "multi-seat creature type choice requires public choice event journal in events.rs",
                )),
                np_rules_state_data::effects::creature_type::Step::Apply(answers) => {
                    let [(_, chosen)] = answers.as_slice() else {
                        return Err(invalid_state(
                            "single-seat creature type reply must contain one answer",
                        ));
                    };
                    let Operation::ChooseCreatureType { effect, .. } =
                        path::operation_at(cb, catalog, entry, active_path)?
                    else {
                        return Err(invalid_state(
                            "creature type reply lost its authored parent",
                        ));
                    };
                    if let np_card_program::artifacts::CreatureTypeChoiceEffect::TreasureForControlledCreatures { token } = effect {
                        let actor = entry.object.controller;
                        let count = creature_type::controlled_creatures_of_type(cb, state,catalog,actor,chosen)?;
                        events::emit_caused(cb, state,cause(entry).ok_or_else(|| invalid_state("Creature type choice lost its announcement"))?,EventKind::Scheduler(
                            np_rules_state_data::scheduler::SchedulerEvent::CreatureSubtypeChosen {
                                actor, stack:entry.id, path:active_path.clone(), subtype:chosen.clone(),
                            },
                        )).map_err(|error| effect_error(entry,error))?;
                        return create_token_for(cb, state,catalog,entry,token,count,None,false,false,None);
                    }
                    let np_card_program::artifacts::CreatureTypeChoiceEffect::SetSubtypes { targets } =
                        effect
                    else {
                        return Err(Error::new(
                            ErrorCode::UnsupportedCapability,
                            "creature type payload requires dedicated executor and secondary continuation",
                        ));
                    };
                    let recipients = creature_type_set_subtypes_recipients(cb, 
                        state, catalog, entry, *targets,
                    )?;
                    // TODO(events): publish authoritative public choice event once events.rs
                    // adds a creature-type choice occurrence.
                    let applied = layers::set_creature_type_until_end_of_turn(cb, 
                        state,
                        catalog,
                        &recipients,
                        chosen.clone(),
                    )?;
                    Ok(completed(applied))
                }
            }
        }
        PendingInstruction::OptionalHandRedraw { request } => {
            request.resume(&crate::flow_adapter(cb), state, catalog, entry, grant.actor, selection).map(types::l_to_rt_effect_progress)
        }
        PendingInstruction::DiscardHandsMove { request } => {
            let answer = cb.scheduler_decode_zone_choice(request.choice(), selection)?;
            request.resume(&crate::flow_adapter(cb), state, catalog, entry, answer).map(types::l_to_rt_effect_progress)
        }
        PendingInstruction::DiscardDrawUpTo { request } => {
            request.resolve(&crate::flow_adapter(cb), state, catalog, entry, selection, grant.actor).map(types::l_to_rt_effect_progress)
        }
        PendingInstruction::HandInspection { request } => {
            let progress = request.resume_step(&crate::board_adapter(cb), state, catalog, entry, grant.actor, selection)?;
            adapt_hand_inspection_progress(cb, state, catalog, entry, crate::host_dispatch::to_d_hand_inspection_progress(progress))
        }
        PendingInstruction::HandInspectionMove { request } => {
            let answer = cb.scheduler_decode_zone_choice(request.choice(), selection)?;
            let progress = request.resume_step(&crate::board_adapter(cb), state, catalog, entry, answer)?;
            adapt_hand_inspection_progress(cb, state, catalog, entry, crate::host_dispatch::to_d_hand_inspection_progress(progress))
        }
        PendingInstruction::TargetLibraryInspection { request } => {
            let progress = request.resume_step(&crate::board_adapter(cb), state, catalog, entry, grant.actor, selection)?;
            adapt_target_library_inspection_progress(entry, crate::host_dispatch::to_d_target_library_progress(progress))
        }
        PendingInstruction::TargetLibraryInspectionMove { request } => {
            let answer = cb.scheduler_decode_zone_choice(request.choice(), selection)?;
            let progress = request.resume_step(&crate::board_adapter(cb), state, catalog, entry, answer)?;
            adapt_target_library_inspection_progress(entry, crate::host_dispatch::to_d_target_library_progress(progress))
        }
        PendingInstruction::ChooseGraveyardOpponent { request } => {
            request.resume(&crate::board_adapter(cb), state, catalog, entry, selection, grant.actor).map(|p| types::zones_to_rt_progress(cb, p))
        }
        PendingInstruction::ChooseGraveyardReturn { request } => {
            match request.resume(&crate::board_adapter(cb), state, catalog, entry, selection, grant.actor)? {
                choose_graveyard_return::ChooseGraveyardReturnStep::Complete { applied } => {
                    Ok(completed(applied))
                }
                choose_graveyard_return::ChooseGraveyardReturnStep::AwaitingZone {
                    continuation,
                } => Ok(pending_effect(
                    entry,
                    PendingInstruction::GraveyardReturnZone { continuation },
                )),
            }
        }
        PendingInstruction::GraveyardReturnZone { continuation } => {
            let Operation::ChooseGraveyardCardToZone { spec } =
                continuation_operation(cb, catalog, entry, ordered.as_ref(), branch)?
            else { return Err(invalid_state("graveyard zone continuation lost its instruction")) };
            let exile_subject = choose_graveyard_return::validate_exile_choice_zone(cb, 
                state, entry, spec, &continuation,
            )?;
            let selected = cb.scheduler_decode_zone_choice(&continuation.choice, selection)?;
            match events::resume_zone_change(cb, state, catalog, continuation, selected)
                .map_err(|error| effect_error(entry, error))?
            {
                ZoneProgress::Complete(draft) => {
                    Ok(completed(choose_graveyard_return::commit_selected_zone(cb, 
                        state, catalog, entry, spec,
                        np_rules_effects_zones::host::ZoneDraft::new(draft),
                        exile_subject,
                    )?))
                }
                ZoneProgress::Awaiting(continuation) => Ok(pending_effect(
                    entry,
                    PendingInstruction::GraveyardReturnZone { continuation },
                )),
            }
        }
        PendingInstruction::GraveyardReturnDrawZone { seat, continuation } => {
            let selected = cb.scheduler_decode_zone_choice(&continuation.choice, selection)?;
            match events::resume_zone_change(cb, state, catalog, continuation, selected)
                .map_err(|error| effect_error(entry, error))?
            {
                ZoneProgress::Complete(draft) => {
                    let result = events::commit_draw_one(cb, 
                        state,
                        catalog,
                        seat,
                        DrawMode::DuringPlay,
                        Some(draft),
                    )
                    .map_err(|error| effect_error(entry, error))?;
                    Ok(completed(!matches!(result, DrawResult::Empty | DrawResult::Prohibited)))
                }
                ZoneProgress::Awaiting(continuation) => Ok(pending_effect(
                    entry,
                    PendingInstruction::GraveyardReturnDrawZone { seat, continuation },
                )),
            }
        }
        PendingInstruction::Exploit { request } => {
            match request.resume(&crate::board_adapter(cb), state, catalog, entry, selection, grant.actor)? {
                exploit::ExploitStep::Complete(outcome) => {
                    exploit::publish_outcome(cb, state, catalog, entry, &outcome)?;
                    Ok(completed(outcome.applied()))
                }
                exploit::ExploitStep::AwaitingZone {
                    source,
                    sacrificed,
                    controller,
                    continuation,
                } => Ok(pending_effect(
                    entry,
                    PendingInstruction::ExploitZone {
                        source,
                        sacrificed,
                        controller,
                        continuation,
                    },
                )),
            }
        }
        PendingInstruction::ExploitZone {
            source,
            sacrificed,
            controller,
            continuation,
        } => {
            let selected = cb.scheduler_decode_zone_choice(&continuation.choice, selection)?;
            match events::resume_zone_change(cb, state, catalog, continuation, selected)
                .map_err(|error| effect_error(entry, error))?
            {
                ZoneProgress::Complete(draft) => {
                    let arrivals = events::commit_zone_change_with_demands(cb, 
                        state,
                        catalog,
                        draft,
                        std::collections::BTreeMap::new(),
                    )
                    .map_err(|error| effect_error(entry, error))?;
                    let outcome =
                        exploit::finish_sacrifice(source, sacrificed, controller, &arrivals);
                    exploit::publish_outcome(cb, state, catalog, entry, &outcome)?;
                    Ok(completed(outcome.applied()))
                }
                ZoneProgress::Awaiting(continuation) => Ok(pending_effect(
                    entry,
                    PendingInstruction::ExploitZone {
                        source,
                        sacrificed,
                        controller,
                        continuation,
                    },
                )),
            }
        }
        PendingInstruction::OptionalPayment { request } => {
            let mut progress = core_to_rt_progress(request.resume(&crate::board_adapter(cb), state, catalog, entry, grant.actor, selection)?);
            if let EffectProgress::Pending(decision) = &mut progress {
                decision.continuation.approved = approved;
            }
            return Ok(progress);
        }
        PendingInstruction::RemoveCounters { request } => {
            request.resolve(&crate::board_adapter(cb), state, catalog, entry, selection, grant.actor).map(perm_to_rt_progress)
        }
        PendingInstruction::TimeTravel { request } => {
            request.resolve(&crate::board_adapter(cb), state, catalog, entry, selection, grant.actor).map(perm_to_rt_progress)
        }
        PendingInstruction::ReturnKeywordCounterChoice { request } => {
            request.commit(&crate::board_adapter(cb), state, catalog, entry, grant.actor, selection).map(|p| types::zones_to_rt_progress(cb, p))
        }
        PendingInstruction::AdjustTargetCounterKinds { request } => {
            request.resolve(&crate::board_adapter(cb), state, catalog, entry, grant.actor, selection).map(perm_to_rt_progress)
        }
        PendingInstruction::Proliferate { request } => {
            let operation = continuation_operation(cb, catalog, entry, ordered.as_ref(), branch)?;
            if matches!(operation, Operation::ProliferateForCreatureArrivals) {
                let (path, remaining) = proliferate::remaining_for_creature_arrivals(cb, state, catalog, entry)?;
                if remaining == 0 {
                    return Err(invalid_state("Repeated proliferate already finished"));
                }
                let slot = request.slot(&crate::board_adapter(cb), state, entry)?;
                cb.scheduler_receipt_seal_repeated_effect_choice(&grant, state, entry, &path, slot, selection)?;
                let progress = perm_to_rt_progress(request.resolve_stage(&crate::board_adapter(cb), state, catalog, entry, selection, grant.actor, false)?);
                if remaining > 1 && let Some(request) = proliferate::ProliferateChoice::prepare(&crate::board_adapter(cb), state, entry)? {
                    return Ok(pending_effect(entry, PendingInstruction::Proliferate { request }));
                }
                return Ok(progress);
            }
            request.resolve_stage(&crate::board_adapter(cb), state, catalog, entry, selection, grant.actor,
                matches!(operation, Operation::ProliferateThenPhaseOut)).map(perm_to_rt_progress)
        }
        PendingInstruction::ChooseUntapLands { request } => {
            request.resolve(&crate::board_adapter(cb), state, catalog, entry, selection, grant.actor).map(perm_to_rt_progress)
        }
        PendingInstruction::DungeonCreatureUntap { request } => {
            request.resume(&crate::flow_adapter(cb), state, catalog, entry, selection, grant.actor).and_then(types::r_to_rt_effect_progress)
        }
        PendingInstruction::RevealColoredHand { request } => {
            request.resolve(&crate::board_adapter(cb), state, catalog, entry, selection, grant.actor).map(|p| types::priv_to_rt_progress(cb, p))
        }
        PendingInstruction::SearchDepartedName { request } => {
            return Ok(types::priv_to_rt_progress(cb, request.resume(&crate::board_adapter(cb), state, catalog, entry, selection, grant)?));
        }
        PendingInstruction::SearchNamed { request } => {
            let applied = request.resume(&crate::board_adapter(cb), state, catalog, entry, selection)?;
            Ok(completed(applied))
        }
        PendingInstruction::SearchPartition { request } => {
            request.resume(&crate::board_adapter(cb), state, catalog, entry, selection, grant).map(|p| types::priv_to_rt_progress(cb, p))
        }
        PendingInstruction::Clash { request } => {
            request.resume(&crate::flow_adapter(cb), state, catalog, entry, selection, grant).map(types::l_to_rt_effect_progress)
        }
        PendingInstruction::CumulativeUpkeepUnits { request } => {
            let path = ordered.as_ref().ok_or_else(|| invalid_state("Unit upkeep lost its authored path"))?;
            request.resume(&crate::flow_adapter(cb), state, catalog, entry, path, selection).and_then(types::r_to_rt_effect_progress)
        }
        PendingInstruction::CumulativeUpkeepAddMana {request} => {
            let path=ordered.as_ref().ok_or_else(|| invalid_state("mana upkeep lost its authored path"))?;
            request.resume(&crate::flow_adapter(cb), state,catalog,entry,path,selection).and_then(types::r_to_rt_effect_progress)
        }
        PendingInstruction::CumulativeUpkeepLife { request } => {
            let path = ordered.as_ref().ok_or_else(|| invalid_state("life upkeep lost its instruction path"))?;
            request.resume(&crate::flow_adapter(cb), state, catalog, entry, path, selection).and_then(types::r_to_rt_effect_progress)
        }
        PendingInstruction::CumulativeUpkeepObjects { request } => {
            request.resume(&crate::flow_adapter(cb), state, catalog, entry, selection, grant.actor).and_then(types::r_to_rt_effect_progress)
        }
        PendingInstruction::CumulativeUpkeep { request } => {
            cumulative_upkeep::resume(cb, state, catalog, entry, request, selection)
        }
        PendingInstruction::Extort { request } => {
            if request.resolving != entry.id || request.payer != entry.object.controller {
                return Err(invalid_state(
                    "extort reply does not match the active frame or controller",
                ));
            }
            let price = ManaCost {
                generic: 1,
                colored: [0; 6],
            };
            optional::validate_optional_hybrid_wb_mana(
                entry,
                &request,
                entry.object.controller,
                &price,
                "extort payment lost its exact anchor, controller, or {W/B} price",
            )?;
            match cb.actions_commit_resolution_mana(state, catalog, &request, selection)? {
                RResolutionPaymentAnswer::Paid(spent) => {
                    let white = spent[ManaColor::White.index()];
                    let black = spent[ManaColor::Black.index()];
                    let total_spent: u64 = spent.iter().map(|&amount| u64::from(amount)).sum();
                    if total_spent != 1
                        || !((white == 1 && black == 0) || (white == 0 && black == 1))
                    {
                        return Err(invalid_state(
                            "extort payment must spend exactly one white or black mana",
                        ));
                    }
                    events::publish_resolution_mana_paid_with_catalog(cb, 
                        state,
                        catalog,
                        entry.id,
                        request.payer,
                        spent,
                        cause(entry),
                        None,
                    )
                    .map_err(|error| effect_error(entry, error))?;
                    let controller = entry.object.controller;
                    let losses: Vec<(SeatId, u32)> = state
                        .live_seats()
                        .filter(|&seat| seat != controller)
                        .map(|seat| (seat, 1u32))
                        .collect();
                    if !losses.is_empty() {
                        let source = bindings::source_facts(cb, state, catalog, entry)?;
                        events::apply_life_batch(cb, 
                            state,
                            catalog,
                            LifeBatch {
                                losses,
                                gain: LifeGainPlan::ActualLossSum { seat: controller },
                                source,
                                cause: cause(entry),
                            },
                        )
                        .map_err(|error| effect_error(entry, error))?;
                    }
                    Ok(completed(true))
                }
                RResolutionPaymentAnswer::Declined => Ok(completed(false)),
            }
        }
        PendingInstruction::ModularTransfer {
            actor,
            source: _,
            target,
            count,
        } => {
            if grant.actor != actor || actor != entry.object.controller {
                return Err(invalid_state(
                    "modular counter transfer reply actor differs from controller",
                ));
            }
            let reply = cb.scheduler_decode_optional_effect(selection)?;
            if !reply {
                return Ok(completed(false));
            }
            let Some(bound) = bindings::current_bound_target(state, entry, usize::from(target))?
            else {
                return Ok(completed(false));
            };
            let destination = object_operand(Some(bound))?;
            if !is_live_battlefield_artifact_creature(cb, state, catalog, entry, destination)? {
                return Ok(completed(false));
            }
            let prepared = events::prepare_resolved_counters_with_actor(cb, 
                state,
                vec![ResolvedCounterLeg {
                    object: destination,
                    counter: CounterKind::PlusOnePlusOne,
                    direction: CounterDirection::Place,
                    amount: count,
                    cause: cause(entry),
                }],
                Some(entry.object.controller),
            )
            .map_err(|error| effect_error(entry, error))?;
            let receipts = events::commit_counters_with_catalog(cb, state, catalog, prepared)
                .map_err(|error| effect_error(entry, error))?;
            Ok(completed(!receipts.is_empty()))
        }
        PendingInstruction::GraftTransfer {
            actor,
            source,
            destination,
        } => {
            if grant.actor != actor || actor != entry.object.controller {
                return Err(invalid_state(
                    "graft counter transfer reply actor differs from controller",
                ));
            }
            let reply = cb.scheduler_decode_optional_effect(selection)?;
            if !reply {
                return Ok(completed(false));
            }
            if source == destination
                || !live_graft_source_has_plus_one_counter(state, source)
                || !is_live_battlefield_object(state, destination)
            {
                return Ok(completed(false));
            }
            let op_cause = cause(entry);
            let prepared = events::prepare_resolved_counters_with_actor(cb, 
                state,
                vec![
                    ResolvedCounterLeg {
                        object: source,
                        counter: CounterKind::PlusOnePlusOne,
                        direction: CounterDirection::Remove,
                        amount: 1,
                        cause: op_cause,
                    },
                    ResolvedCounterLeg {
                        object: destination,
                        counter: CounterKind::PlusOnePlusOne,
                        direction: CounterDirection::Place,
                        amount: 1,
                        cause: op_cause,
                    },
                ],
                Some(entry.object.controller),
            )
            .map_err(|error| effect_error(entry, error))?;
            let receipts = events::commit_counters_with_catalog(cb, state, catalog, prepared)
                .map_err(|error| effect_error(entry, error))?;
            Ok(completed(!receipts.is_empty()))
        }
        PendingInstruction::RingBearerChoice { request } => {
            let actor = grant.actor;
            let mut ring_state = state.take_ring_state(actor);
            let result = request.resume(&crate::flow_adapter(cb), &mut ring_state, state, catalog, selection, actor);
            state.set_ring_state(actor, ring_state);
            let _outcome = result?;
            Ok(completed(true))
        }
        PendingInstruction::VentureRoomChoice { request } => {
            let actor = grant.actor;
            let authority = if request.mode() == dungeon::VentureMode::Undercity {
                Some(events::initiative_venture_cause(cb, state, catalog, entry)?)
            } else {
                None
            };
            dungeon::rooms::resume_with_authority(&crate::flow_adapter(cb), catalog, state, request, selection, actor, authority)?;
            Ok(completed(true))
        }
        PendingInstruction::Connive {
            actor,
            permanent,
            count,
            path: _,
            domain,
        } => {
            if grant.actor != actor {
                return Err(Error::new(
                    ErrorCode::ForeignPilot,
                    "connive discard reply belongs to another pilot",
                ));
            }
            let offered = domain.subjects();
            let required = offered.len().min(count as usize);
            let selected =
                cb.scheduler_decode_selection_cards(selection, offered, required, required)?;
            state
                .validate_private_selection(&domain, &selected)
                .map_err(|error| effect_error(entry, error))?;
            let mut nonland_by_id = std::collections::BTreeSet::new();
            let mut proposals = Vec::with_capacity(selected.len());
            let op_cause = cause(entry);
            for &chosen in &selected {
                let is_land = state
                    .object(chosen)
                    .ok()
                    .and_then(|card| catalog.card(&card.definition))
                    .is_some_and(|def| def.has_type(CardType::Land));
                if !is_land {
                    nonland_by_id.insert(chosen.id);
                }
                let proposal = ZoneProposal::for_object(state, chosen, Zone::Graveyard, None)
                    .map_err(|error| effect_error(entry, error))?
                    .with_discard_actor(actor)
                    .map_err(|error| effect_error(entry, error))?;
                proposals.push(proposal);
            }
            let mut nonland_discarded = 0u32;
            if !proposals.is_empty() {
                let draft = match events::prepare_zone_with_options(cb, 
                    state,
                    catalog,
                    proposals,
                    ZoneOptions {
                        cause: op_cause,
                        ..ZoneOptions::default()
                    },
                )
                .map_err(|error| effect_error(entry, error))?
                {
                    ZoneProgress::Complete(draft) => draft,
                    ZoneProgress::Awaiting(_) => {
                        return Err(invalid_state(
                            "connive discard requires a pending replacement choice",
                        ));
                    }
                };
                let arrivals = events::commit_zone_change(cb, state, catalog, draft)
                    .map_err(|error| effect_error(entry, error))?;
                events::publish_effect_discard(cb, state, catalog, actor, actor, &arrivals, op_cause)
                    .map_err(|error| effect_error(entry, error))?;
                nonland_discarded = arrivals
                    .iter()
                    .filter(|arrival| nonland_by_id.contains(&arrival.object.id))
                    .count() as u32;
            }
            if nonland_discarded > 0
                && state
                    .object(permanent)
                    .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                let prepared = events::prepare_resolved_counters_with_actor(cb, 
                    state,
                    vec![ResolvedCounterLeg {
                        object: permanent,
                        counter: CounterKind::PlusOnePlusOne,
                        direction: CounterDirection::Place,
                        amount: nonland_discarded,
                        cause: op_cause,
                    }],
                    Some(actor),
                )
                .map_err(|error| effect_error(entry, error))?;
                events::commit_counters_with_catalog(cb, state, catalog, prepared)
                    .map_err(|error| effect_error(entry, error))?;
            }
            connive::publish(cb, state, catalog, entry, permanent, actor)?;
            Ok(completed(true))
        }
        PendingInstruction::FaceDownChoice {actor,domain,..} => {
            if grant.actor!=actor || entry.object.controller!=actor {
                return Err(Error::new(ErrorCode::ForeignPilot,"foreign face-down reply"));
            }
            let count=if domain.scope()==PrivateZoneScope::Hand {1} else {domain.subjects().len().min(2)};
            let selected=cb.scheduler_decode_selection_cards(selection,domain.subjects(),count,count)?;
            manifest::put_private_cards_face_down(cb, state,catalog,actor,&domain,&selected,cause(entry))?;
            Ok(completed(true))
        }
        PendingInstruction::ManifestDread {
            actor,
            path,
            domain,
        } => {
            if grant.actor != actor || actor != domain.actor() {
                return Err(Error::new(
                    ErrorCode::ForeignPilot,
                    "manifest dread reply belongs to another pilot",
                ));
            }
            let offered = domain.subjects();
            if offered.len() != 2 {
                return Err(invalid_state(
                    "manifest dread continuation lost its top-2 library domain",
                ));
            }
            let selected =
                cb.scheduler_decode_selection_cards(selection, offered, 1, 1)?;
            let res = manifest::execute_manifest_dread(cb, 
                state, catalog, actor, &domain, Some(selected[0]), cause(entry),
            )?;
            let operation = path::operation_at(cb, catalog, entry, &path)?;
            if let (Operation::ManifestDreadWithCounters { count }, Some(result)) = (operation, res.manifested) {
                manifest::place_manifest_result_counters(cb, state, catalog, actor, result, *count)?;
            }
            if matches!(operation, Operation::ManifestDreadAttachSource)
                && let Some(result) = res.manifested
                && bindings::live_battlefield_source(state, entry).is_some()
            {
                modifiers::attach_source(cb, state, catalog, entry, result.arrival)?;
            }
            Ok(completed(res.manifested.is_some()))
        }
        PendingInstruction::AmassArmy { actor, candidates, path } => {
            if grant.actor != actor {
                return Err(Error::new(ErrorCode::ForeignPilot, "only the controller chooses for amass"));
            }
            let selected = cb.scheduler_decode_selection_cards(selection, &candidates, 1, 1)?;
            let operation = if !entry.reflexive_body.is_empty() {
                reflexive_operation_at(entry, &path)?
            } else {
                path::operation_at(cb, catalog, entry, &path)?
            };
            let Operation::Amass { amount, subtype } = operation else {
                return Err(invalid_state("amass choice lost its authored operation"));
            };
            let count = amounts::magnitude(cb, state, catalog, entry, amount)?;
            tokens::apply_amass_to_army(cb, state, catalog, entry, selected[0], count, subtype).map(perm_to_rt_progress)
        }
        PendingInstruction::PopulateChoice { actor, candidates, path } => {
            if grant.actor != actor {
                return Err(Error::new(ErrorCode::ForeignPilot, "only the controller chooses for populate"));
            }
            let selected = cb.scheduler_decode_selection_cards(selection, &candidates, 1, 1)?;
            let operation = if entry.reflexive_body.is_empty() {
                path::operation_at(cb, catalog, entry, &path)?
            } else {
                reflexive_operation_at(entry, &path)?
            };
            tokens::copy_populate_choice(cb, state, catalog, entry, operation, selected[0]).map(perm_to_rt_progress)
        }
        PendingInstruction::BolsterTie { actor, candidates, amount, .. } => {
            if grant.actor != actor {
                return Err(Error::new(ErrorCode::ForeignPilot, "only the controller chooses for bolster"));
            }
            let selected = cb.scheduler_decode_selection_cards(selection, &candidates, 1, 1)?;
            place_counters(cb, state, catalog, entry, selected[0], CounterKind::PlusOnePlusOne, amount)?;
            Ok(completed(true))
        }
        PendingInstruction::ChooseDamageSource { request } => {
            if grant.actor != request.actor() {
                return Err(Error::new(
                    ErrorCode::ForeignPilot,
                    "choose_damage_source reply belongs to another pilot",
                ));
            }
            let chosen_source =
                cb.scheduler_decode_damage_source_choice(&request.candidates, selection)?;
            let operation = if !entry.reflexive_body.is_empty() {
                reflexive_operation_at(entry, request.path())?
            } else {
                path::operation_at(cb, catalog, entry, request.path())?
            };
            let Operation::ChooseDamageSource { outcome, .. } = operation else {
                return Err(invalid_state(
                    "choose_damage_source continuation lost its authored operation",
                ));
            };
            let registered = match outcome {
                ChooseDamageSourceOutcome::ReflectNextToSourceController =>
                    prevention::apply_chosen_source_controller_reflection(cb, state, catalog, entry, chosen_source)?,
                ChooseDamageSourceOutcome::Shield {
                    subject,
                    mode,
                    duration,
                } => prevention::apply_chosen_source_shield(cb, 
                    state,
                    catalog,
                    entry,
                    chosen_source,
                    subject,
                    mode,
                    *duration,
                )?,
                ChooseDamageSourceOutcome::Redirection {
                    subject,
                    destination,
                    duration,
                    chosen_source_redirection_version,
                } => prevention::apply_chosen_source_redirection(cb, 
                    state,
                    catalog,
                    entry,
                    chosen_source,
                    subject,
                    destination,
                    *duration,
                    *chosen_source_redirection_version,
                )?,
            };
            Ok(completed(registered))
        }
        PendingInstruction::ChooseExiledForPlay { request } => {
            exile_top_choose::resume_exile_top_and_choose_for_play(cb, 
                state,
                catalog,
                entry,
                request,
                selection,
                grant.actor,
            )
        }
        PendingInstruction::DestroyAllReplacement { continuation, path } => {
            let selected =
                cb.scheduler_decode_destruction_replacement(&continuation.choice, selection)?;
            let operation = if !entry.reflexive_body.is_empty() {
                reflexive_operation_at(entry, &path)?
            } else {
                path::operation_at(cb, catalog, entry, &path)?
            };
            if matches!(operation, Operation::SpareBeforeDestruction { .. } | Operation::DestroyForControllerTokens { .. } | Operation::DestroyTargets { .. } | Operation::DestroyAttachedSet { .. } | Operation::DestroyByManaValue { .. } | Operation::DestroyCreatureIf { .. } | Operation::DestroyEventObject { .. } | Operation::ChoosePublicObject { choice: np_card_program::artifacts::instruction::PublicObjectChoice::GreatestPowerDestroyEachOpponent | np_card_program::artifacts::instruction::PublicObjectChoice::LeastPowerDestroy }) {
                let progress = events::resume_destruction(cb, state, catalog, continuation, selected)
                    .map_err(|error| effect_error(entry, error))?;
                finish_sweep_destruction(cb, state, catalog, entry, &path, progress)
            } else {
            let Operation::DestroyAllWithFollowup {
                batch,
                scope,
                followup,
            } = operation
            else {
                return Err(invalid_state(
                    "destroy-all replacement continuation lost its parent instruction",
                ));
            };
            followup.validate()?;
            ensure_supported_destroy_all_followup(catalog, followup)?;
            let proposals =
                batch::destruction_event_proposals(cb, state, catalog, entry, batch, cause(entry))?;
            let scoped = scoped_destroy_all_subjects(cb, state, catalog, entry, &proposals, scope)?;
            let progress = events::resume_destruction(cb, state, catalog, continuation, selected)
                .map_err(|error| effect_error(entry, error))?;
            finish_destroy_all_with_followup(cb, 
                state, catalog, entry, &path, proposals, scoped, followup, progress,
            )
            }
        }
        PendingInstruction::Optional { request } => {
            if let Some(active_path) = &ordered {
                let actual = path::operation_at(cb, catalog, entry, active_path)?;
                let Operation::OptionalControlled { optional } = actual else {
                    return Err(invalid_state("optional reply lost its authored parent"));
                };
                let reply = cb.scheduler_decode_optional_effect(selection)?;
                if request.choose(entry, optional, if reply { optional::OptionalAnswer::Apply } else { optional::OptionalAnswer::Decline })?.is_some() {
                    optional::commit_result(cb, state, catalog, entry)?;
                    let child =
                        path::enter_branch(actual, active_path, InstructionBranch::Optional)?
                            .ok_or_else(|| invalid_state("accepted optional body has no child"))?;
                    // The Discover scan issues cast offers synchronously. Its
                    // optional authority must exist before that scan begins.
                    let terminal_discover = resolution_ability(cb, catalog, entry)?
                        .and_then(|ability| ability.terminal_optional_death_discover(active_path.root()))
                        .is_some() && active_path.children().is_empty();
                    let preapproved = if terminal_discover {
                        if grant.actor != request.actor() {
                            return Err(invalid_state("optional Discover actor differs from bound offer"));
                        }
                        Some(cb.scheduler_receipt_seal_optional_effect(&grant, state, entry, active_path)?)
                    } else { None };
                    let mut progress = execute_v4_path(cb, state, catalog, entry, child)?;
                    if let EffectProgress::Pending(decision) = &mut progress {
                        if grant.actor != request.actor() {
                            return Err(invalid_state(
                                "optional reply actor differs from bound offer",
                            ));
                        }
                        let grant = match preapproved {
                            Some(receipt) => receipt,
                            None => cb.scheduler_receipt_seal_optional_effect(&grant, state, entry, active_path)?,
                        };
                        decision.continuation.approved = Some(ApprovedOptional {
                            parent: active_path.clone(),
                            grant,
                        });
                    }
                    return Ok(progress);
                }
                if let Some(next) = path::after_child_commit(cb, catalog, entry, active_path)? {
                    return execute_v4_path(cb, state, catalog, entry, next);
                }
                return Ok(completed(false));
            }
            let parent = optional_parent(cb, catalog, entry)?;
            let reply = cb.scheduler_decode_optional_effect(selection)?;
            let Some(branch) = request.choose(entry, parent, if reply { optional::OptionalAnswer::Apply } else { optional::OptionalAnswer::Decline })? else {
                return Ok(completed(false));
            };
            optional::commit_result(cb, state, catalog, entry)?;
            let child = legacy_optional_child_path(entry)?;
            let progress = execute_instruction(cb, 
                state,
                catalog,
                entry,
                branch.instruction(entry, parent)?,
                &child,
            )?;
            return continue_optional(cb, state, catalog, entry, branch, progress);
        }
    }?;
    if state.result().is_some() {
        return Ok(progress);
    }
    if let Some(active_path) = ordered {
        match progress {
            EffectProgress::Pending(mut decision) => {
                if decision.continuation.pending.owned_path().is_none() {
                    decision.continuation.instruction_path = Some(active_path);
                }
                decision.continuation.approved = approved;
                return Ok(EffectProgress::Pending(decision));
            }
            progress @ EffectProgress::CompleteWithReceipt { .. } => return Ok(progress),
            EffectProgress::Complete(outcome) => {
                if !entry.reflexive_body.is_empty() {
                    return Ok(EffectProgress::Complete(outcome));
                }
                if let Some(next) = path::after_child_commit(cb, catalog, entry, &active_path)? {
                    let mut progress = execute_v4_path(cb, state, catalog, entry, next)?;
                    if let EffectProgress::Pending(decision) = &mut progress {
                        decision.continuation.approved = approved;
                    }
                    return Ok(progress);
                }
                return Ok(EffectProgress::Complete(outcome));
            }
        }
    }
    if let Some(branch) = effect.branch {
        continue_optional(cb, state, catalog, entry, branch, progress)
    } else {
        Ok(progress)
    }
}

pub fn validate_approved_branch<C: EffectsRuntimeCallbacks>(cb: &C,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    effect: &EffectContinuation,
    active: &InstructionPath,
) -> Result<(), Error> {
    let first = active
        .children()
        .iter()
        .position(|child| child.branch == InstructionBranch::Optional);
    if effect.branch.is_some() {
        return if effect.approved.is_none() {
            Ok(())
        } else {
            Err(invalid_state("legacy optional has a new approval receipt"))
        };
    }
    match (&effect.approved, first) {
        (None, None) => Ok(()),
        (Some(approval), Some(index))
            if approval.parent.root() == active.root()
                && approval.parent.children() == &active.children()[..index] =>
        {
            let Operation::OptionalControlled { optional } =
                path::operation_at(cb, catalog, entry, &approval.parent)?
            else {
                return Err(invalid_state(
                    "private acceptance no longer identifies a real may",
                ));
            };
            if batch::bound_player(cb, state, catalog, entry, &optional.actor)?
                != Some(approval.grant.actor)
            {
                return Err(invalid_state(
                    "private acceptance changed its exact chooser",
                ));
            }
            cb.scheduler_receipt_validate_optional_effect(&approval.grant, state, entry, &approval.parent)
        }
        _ => Err(invalid_state(
            "held optional child lacks its exact accepted parent grant",
        )),
    }
}

const EFFECT_MANA_COLORS: [&str; 5] = ["W", "U", "B", "R", "G"];

pub fn effect_mana_slot() -> ChoiceSlot {
    ChoiceSlot {
        id: "effect_mana_color".into(),
        min: 1,
        max: 1,
        options: EFFECT_MANA_COLORS
            .iter()
            .map(|id| np_rules_state_data::wire::ChoiceValue::Option { id: (*id).into() })
            .collect(),
    }
}

pub fn effect_mana_selection(selection: &Selection) -> Result<[u32; 6], Error> {
    let error = || {
        Error::new(
            ErrorCode::InvalidSelection,
            "Select one offered color of mana",
        )
    };
    let [choice] = selection.choices.as_slice() else {
        return Err(error());
    };
    let [np_rules_state_data::wire::ChoiceValue::Option { id }] = choice.values.as_slice() else {
        return Err(error());
    };
    if choice.slot != "effect_mana_color" {
        return Err(error());
    }
    let color = EFFECT_MANA_COLORS
        .iter()
        .position(|symbol| *symbol == id)
        .ok_or_else(error)?;
    let mut bundle = [0; 6];
    bundle[color] = 1;
    Ok(bundle)
}

/// Matches `cb.scheduler_cb.scheduler_madness_cast_slot()` (`scheduler::choices` is
/// currently private to `scheduler`).
pub fn madness_cast_slot<C: EffectsRuntimeCallbacks>(cb: &C) -> ChoiceSlot {
    ChoiceSlot {
        id: cb.scheduler_reply_madness_cast_slot_id().into(),
        min: 1,
        max: 1,
        options: vec![
            np_rules_state_data::wire::ChoiceValue::Option { id: "cast".into() },
            np_rules_state_data::wire::ChoiceValue::Option {
                id: "decline".into(),
            },
        ],
    }
}

