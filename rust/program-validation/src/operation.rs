//! Operation and EmblemDefinition validation and schema-version envelope checks.

use crate::token::TokenValidateExt;
use np_game_types::counter::PlayerCounterName;
use np_game_types::error::{Error, ErrorCode};
use np_game_types::object::{ExileLinkLifetime, LibraryPosition, Zone};
use np_program_ir::artifacts::action_targets::{
    TargetGroup, TargetRequirement, is_false, validate_battlefield_predicate, validate_positive_u32,
};
use np_program_ir::artifacts::allocated_damage::AllocatedDamage;
use np_program_ir::artifacts::emblem::EmblemDefinition;
use np_program_ir::artifacts::entry::BasicLandType;
use np_program_ir::artifacts::instruction::*;
use np_program_ir::artifacts::instruction_path::EffectCondition;
use np_program_ir::artifacts::library::LibraryInstruction;
use np_program_ir::artifacts::private_selection::{ApnapSelection, HandSelection};
use np_program_ir::artifacts::quantity::{AmountExpr, BoundAmountRef};
use np_program_ir::artifacts::recipient::{
    CompanionGain, DamageBatch, DestructionBatch, LifeBatch, OptionalControlled, RecipientRef,
    RegenerationPolicy,
};
use np_program_ir::artifacts::{
    AbilityId, AbilityKind, CardId, CardType, ControllerRelation, Keyword, ManaColor, ManaCost,
    ManaSpendRestriction, ObjectPredicate,
};
use np_program_ir::combat_spec::{CreatureDamageMode, PowerDamageParticipant};
use np_program_ir::layer_spec::{Duration, Modifier};
use std::collections::BTreeSet;

const MAX_CREATURE_TYPE_LEN: usize = 256;

fn validate_nonempty_id(value: &str, detail: &'static str) -> Result<(), Error> {
    if value.trim().is_empty() {
        Err(invalid_artifact(detail))
    } else {
        Ok(())
    }
}

fn validate_token_recipient_and_flags(
    recipient: Option<&RecipientRef>,
    attacking: bool,
) -> Result<(), Error> {
    if let Some(recipient) = recipient {
        recipient.validate()?;
        if !is_player_recipient(recipient) {
            return Err(invalid_artifact(
                "token creation recipient must be a player recipient",
            ));
        }
        if attacking && *recipient != RecipientRef::Controller {
            return Err(invalid_artifact(
                "attacking token creation requires controller recipient",
            ));
        }
    }
    Ok(())
}

fn validate_unique_colors(colors: &[ManaColor]) -> Result<(), Error> {
    let mut seen = BTreeSet::new();
    for color in colors {
        if *color == ManaColor::Colorless {
            return Err(invalid_artifact(
                "copy_spec exception colors cannot contain colorless",
            ));
        }
        if !seen.insert(*color) {
            return Err(invalid_artifact(
                "copy_spec exception contains duplicate color",
            ));
        }
    }
    Ok(())
}

fn validate_unique_subtypes(subtypes: &[String]) -> Result<(), Error> {
    let mut seen = BTreeSet::new();
    for subtype in subtypes {
        if subtype.trim().is_empty() {
            return Err(invalid_artifact(
                "copy_spec exception contains an empty subtype",
            ));
        }
        let normalized = subtype.trim().to_ascii_lowercase();
        if !seen.insert(normalized) {
            return Err(invalid_artifact(
                "copy_spec exception contains duplicate subtype",
            ));
        }
    }
    Ok(())
}

pub fn requires_v4_recipient(recipient: &RecipientRef) -> bool {
    matches!(recipient, RecipientRef::Battlefield { predicate } if predicate.requires_v4())
}

/// Convenience extension trait mirroring `Operation`'s historical inherent validators.
pub trait OperationValidateExt {
    fn validate(&self) -> Result<(), Error>;
    fn requires_v4(&self) -> bool;
    fn requires_v5(&self) -> bool;
    fn requires_v6(&self) -> bool;
}

impl OperationValidateExt for Operation {
    fn validate(&self) -> Result<(), Error> {
        validate_operation(self)
    }

    fn requires_v4(&self) -> bool {
        operation_requires_v4(self)
    }

    fn requires_v5(&self) -> bool {
        operation_requires_v5(self)
    }

    fn requires_v6(&self) -> bool {
        operation_requires_v6(self)
    }
}

pub fn validate_operation(op: &Operation) -> Result<(), Error> {
    match op {
        Operation::ReanimateSourceWithCounter { counter, .. } => {
            counter.validate()?;
            if !matches!(counter.kind, CounterKind::Finality | CounterKind::PlusOnePlusOne)
                || (counter.kind == CounterKind::Finality && counter.count != 1)
            {
                return Err(invalid_artifact("unsupported self-return entry counter"));
            }
            Ok(())
        }
        Operation::TapSourceAttachment {
            relation: SourceAttachmentRelation::EquippedObject,
            unattach_equipment: true,
        } => Err(invalid_artifact("unattach rider requires enchanted permanent")),
        Operation::EntrantPower { .. } => Ok(()),
        Operation::Haunt { target: 0 } => Ok(()),
        Operation::Haunt { .. } => Err(invalid_artifact("haunt must name the first creature target")),
        Operation::ExileDeathForReflexive { result } => result.trigger().validate(),
        Operation::ExileDistinctControllerTargets | Operation::ReturnDistinctOpponentPermanentsToHand => Ok(()),
        Operation::AllocatedDamage { allocation } => allocation.validate(),
        Operation::CounterUnlessPaid { price, .. } | Operation::Echo { price } => {
            validate_nonzero_mana_cost(*price, "mana payment cost must be non-zero")
        }
        Operation::CounterUnlessPaidAmount { amount, result, .. } => {
            amount.validate()?;
            if let Some(result) = result {
                result.validate_with(amount, validate_operation)?;
            }
            Ok(())
        }
        Operation::RepeatCombatDamageToOtherOpponents => Ok(()),
        Operation::TappedCreatureDamageEachOpponent { amount } |
        Operation::AttackerDamageEachOpponent { amount } |
        Operation::DamageBlockCounterpart { amount }
        | Operation::DamageEntryObject { amount }
        | Operation::DamageCombatParticipant { amount }
        | Operation::DamageSourceAttachment { amount }
        | Operation::DamageSourceAttachmentController { amount, .. }
        | Operation::DamageToCommittedTarget { amount }
        | Operation::UnpreventableDamage { amount, .. }
        | Operation::Damage { amount, .. }
        | Operation::DamageTo { amount, .. } => {
            validate_positive_u32(*amount, "damage amount must be positive")
                .map_err(invalid_artifact)?;
            if let Operation::DamageTo { recipient, .. } = op {
                recipient.validate()?;
            }
            Ok(())
        }
        Operation::DrawForAttackAvoidingController | Operation::DrawFromResult { .. } => Ok(()),
        Operation::DrawRevealDiscardNonland => Ok(()),
        Operation::Draw { amount } | Operation::DrawEachPlayer { amount } => {
            validate_positive_u32(*amount, "draw count must be positive")
                .map_err(invalid_artifact)
        }
        Operation::DrawControllerAndOpponents {
            controller_amount,
            opponent_amount,
        } => {
            validate_positive_u32(*controller_amount, "controller draw count must be positive")
                .map_err(invalid_artifact)?;
            validate_positive_u32(*opponent_amount, "opponent draw count must be positive")
                .map_err(invalid_artifact)
        }
        Operation::ReceivedCombatLife { .. } => Ok(()),
        Operation::DrawForSourceDeathCounter { counter } if matches!(counter,
            CounterKind::Age | CounterKind::PlusOnePlusOne | CounterKind::MinusOneMinusOne | CounterKind::Oil
        ) => Ok(()),
        Operation::LoseLifeForSourceDeathCounter { counter: CounterKind::PlusOnePlusOne } => Ok(()),
        Operation::DrawForSourceDeathCounter { .. } | Operation::LoseLifeForSourceDeathCounter { .. } =>
            Err(invalid_artifact("unsupported counter in a source-death result")),
        Operation::DrawAmount { amount } | Operation::DrawEachPlayerAmount { amount } => {
            validate_positive_amount_expr(amount, "draw count must be positive")
        }
        Operation::DrawByPublicCount { .. } => Ok(()),
        Operation::OfferSeatDraw { offer } => {
            if offer.token().is_some_and(|token| token.trim().is_empty()) {
                return Err(invalid_artifact("seat draw offer requires a token definition"));
            }
            Ok(())
        }
        Operation::DrawForAmount { amount, .. } => {
            if !matches!(amount, AmountExpr::Captured(BoundAmountRef::AnnouncedX)) {
                return Err(invalid_artifact("targeted draw requires the declared X count"));
            }
            amount.validate()
        }
        Operation::DrawFor { amount, recipient } => {
            validate_positive_u32(*amount, "draw count must be positive")
                .map_err(invalid_artifact)?;
            recipient.validate()
        }
        Operation::GainLifeForSliverDamageDealer => Ok(()),
        Operation::GainLife { amount } => {
            validate_positive_u32(*amount, "life gain amount must be positive")
                .map_err(invalid_artifact)
        }
        Operation::DamageNonbasicDestroyTargetController { amount } =>
            validate_positive_u32(*amount, "destruction followup damage must be positive").map_err(invalid_artifact),
        Operation::GainLifeFromDestroyTargetSubtype { subtype } => {
            if subtype.is_empty() || subtype.trim() != subtype || *subtype != subtype.to_ascii_lowercase()
                || subtype.chars().any(char::is_control)
            {
                return Err(invalid_artifact("destruction life result requires a normalized subtype"));
            }
            Ok(())
        }
        Operation::GainLifeAmount { amount, recipient } => {
            validate_positive_amount_expr(amount, "life gain amount must be positive")?;
            recipient.validate()
        }
        Operation::FightWithEnchantedCreature { target } => {
            if target.is_some_and(|slot| slot != 0) {
                return Err(invalid_artifact("enchanted fight must bind one creature role"));
            }
            Ok(())
        }
        Operation::TargetPowerToOtherCreaturesAndOpponents { target } => {
            if *target != 0 {
                return Err(invalid_artifact("power sweep must bind its single creature target"));
            }
            Ok(())
        }
        Operation::CreatureCohortDamageToControllers { amount } => {
            if *amount == 0 || *amount > i32::MAX as u32 {
                return Err(invalid_artifact("creature controller damage needs a positive bounded amount"));
            }
            Ok(())
        }
        Operation::DamageFromBlockedAttacker { target: 0 } | Operation::SuppressOccurrenceCombatDamage
        | Operation::GoadedAttackerDamagesItsController | Operation::DamageAttackedPlayerOrPlaneswalker
        | Operation::EquippedAttackerDealsPowerToAttackedPlayerOrPlaneswalker => Ok(()),
        Operation::DamageFromBlockedAttacker { .. } => Err(invalid_artifact("blocked attacker damage requires target zero")),
        Operation::AnnouncedXCreatureCohortDamage { .. } | Operation::DoubleTargetPowerAnnouncedX => Ok(()),
        Operation::DamagePlayerAndCreatures { player_damage, creature_damage, .. } => {
            validate_positive_u32(*player_damage, "target player damage must be positive").map_err(invalid_artifact)?;
            validate_positive_u32(*creature_damage, "controlled creature damage must be positive").map_err(invalid_artifact)
        }
        Operation::TargetedDamageWithExcessPowerAndTrample { amount, .. } =>
            validate_positive_u32(*amount, "excess damage must be positive").map_err(invalid_artifact),
        Operation::DamageFromOccurrence { amount, .. } | Operation::DamageAmount { amount, .. }
        | Operation::TargetedDamageWithLifeGain { amount, .. }
        | Operation::TargetedDamageWithExcessLifeGain { amount, .. }
        | Operation::TargetedDamageWithExcessTreasure { amount, .. }
        | Operation::DamageToDamagedCreatureController { amount, .. } => {
            validate_positive_amount_expr(amount, "damage amount must be positive")
        }
        Operation::DamageToAmount { amount, recipient } => {
            validate_positive_amount_expr(amount, "damage amount must be positive")?;
            recipient.validate()
        }
        Operation::AddEventPlusOneCounters { .. } => Ok(()),
        Operation::AddCounters { count, .. }
        | Operation::AddSourceCounters { count, .. }
        | Operation::AddEventObjectCounters { count, .. } => {
            validate_positive_u32(*count, "counter count must be positive")
                .map_err(invalid_artifact)
        }
        Operation::Monstrosity { .. } | Operation::MonstrosityFromControlledCreatureCounters
            | Operation::BecomeSaddled => Ok(()),
        Operation::Renown { amount } => {
            validate_positive_u32(*amount, "renown amount must be positive")
                .map_err(invalid_artifact)
        }
        Operation::AddCountersAmount { amount, .. }
        | Operation::AddSourceCountersAmount { amount, .. } => {
            validate_positive_amount_expr(amount, "counter amount must be positive")
        }
        Operation::ReturnToHandTargets { targets } => {
            if targets.is_empty() || targets.len() > 6 {
                return Err(invalid_artifact(
                    "multi-target return to hand requires 1 to 6 target slots",
                ));
            }
            for (index, slot) in targets.iter().enumerate() {
                if targets[..index].contains(slot) {
                    return Err(invalid_artifact(
                        "multi-target return to hand cannot repeat a target slot",
                    ));
                }
            }
            Ok(())
        }
        Operation::ReanimateThenGainToughness => Ok(()),
        Operation::ReanimateWithSubtypeEntryCounter { subtype, count } => {
            if !matches!(count, 1 | 2)
                || np_program_mechanics::vocabulary::CREATURE_SUBTYPES.binary_search(&subtype.as_str()).is_err()
            {
                return Err(invalid_artifact("entry counter requires a canonical creature subtype"));
            }
            Ok(())
        }
        Operation::ReanimateWithForm { target: 0, .. } | Operation::ReanimateOpposingGraveyardCohort
        | Operation::ReanimateObservedDeathWithForm { form: ReanimatedForm::BlackZombie } => Ok(()),
        Operation::ReanimateObservedDeathWithForm { .. } =>
            Err(invalid_artifact("unsupported observed death form")),
        Operation::ReanimateWithForm { .. } => Err(invalid_artifact("reanimation form requires target zero")),
        Operation::Reanimate { entry_counter, .. } => {
            if let Some(entry) = entry_counter {
                entry.validate()?;
            }
            Ok(())
        }
        Operation::ReanimateTargets {
            targets,
            entry_counter,
            ..
        } => {
            if targets.is_empty() {
                return Err(invalid_artifact(
                    "multi-target reanimate requires at least one target slot",
                ));
            }
            for (index, slot) in targets.iter().enumerate() {
                if targets[..index].contains(slot) {
                    return Err(invalid_artifact(
                        "multi-target reanimate cannot repeat a target slot",
                    ));
                }
            }
            if let Some(entry) = entry_counter {
                entry.validate()?;
            }
            Ok(())
        }
        Operation::ChooseChampionExile { pair, predicate } => {
            predicate.validate()?;
            let valid_selector = (predicate.types_all == [CardType::Creature]
                && predicate.subtypes_any.is_empty())
                || (predicate.types_all.is_empty()
                    && (1..=2).contains(&predicate.subtypes_any.len())
                    && predicate.subtypes_any.iter().all(|s| !s.is_empty() && s == s.trim())
                    && (predicate.subtypes_any.len() == 1
                        || predicate.subtypes_any[0] != predicate.subtypes_any[1]));
            if pair.line() == 0 || !valid_selector || *predicate != (ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                exclude_source: true,
                types_all: predicate.types_all.clone(),
                subtypes_any: predicate.subtypes_any.clone(),
                ..Default::default()
            }) {
                return Err(invalid_artifact("invalid champion beneficiary predicate or pair"));
            }
            Ok(())
        }
        Operation::SacrificeAllBattlefieldCreatures
        | Operation::SacrificeOtherBattlefieldCreatures
        | Operation::ReturnGraveyardCreaturesExceptSacrificed => Ok(()),
        Operation::ReturnDelayedLinkedCohort { .. } | Operation::ReturnLinkedWithFirstStrike => Ok(()),
        Operation::ReturnLinkedWithSubtypeDraw { subtypes } => {
            if subtypes.is_empty() || subtypes.iter().any(|name| name.is_empty() || *name != name.to_ascii_lowercase())
                || subtypes.windows(2).any(|pair| pair[0] >= pair[1])
            {
                return Err(invalid_artifact("return draw requires unique normalized creature subtypes"));
            }
            Ok(())
        }
        Operation::ReturnLinkedExiledWithSubtypeCounter { subtype, counter } => {
            if subtype.is_empty() || subtype.trim() != subtype
                || subtype.bytes().any(|byte| !byte.is_ascii_lowercase() && byte != b'-')
            {
                return Err(invalid_artifact("linked subtype counter requires a normalized subtype"));
            }
            counter.validate()
        }
        Operation::ReturnLinkedExiled {
            lifetime,
            destination,
            tapped,
            delayed_next_end_step,
            entry_counters,
            transformed,
        } => {
            if matches!(lifetime, ExileLinkLifetime::Encoded { .. }) {
                return Err(invalid_artifact("encoded cards cannot use ordinary linked returns"));
            }
            if matches!(lifetime, ExileLinkLifetime::Champion { .. })
                && (*destination != LinkedReturnDestination::BattlefieldOwner
                    || *tapped || *delayed_next_end_step
                    || !entry_counters.is_empty() || *transformed)
            {
                return Err(invalid_artifact("champion returns exact exiled cards under their owners' control"));
            }
            if *tapped && *destination == LinkedReturnDestination::Hand {
                return Err(invalid_artifact(
                    "linked exile returned to hand cannot enter tapped",
                ));
            }
            if *delayed_next_end_step
                && (*lifetime == ExileLinkLifetime::ReturnOnSourceDeparture
                    || *destination == LinkedReturnDestination::Hand)
            {
                return Err(invalid_artifact(
                    "delayed next-end-step linked exile return requires linked-source-effect lifetime and battlefield destination",
                ));
            }
            if !entry_counters.is_empty() && *destination == LinkedReturnDestination::Hand {
                return Err(invalid_artifact(
                    "linked exile returned to hand cannot enter with counters",
                ));
            }
            if *transformed {
                if *destination == LinkedReturnDestination::Hand {
                    return Err(invalid_artifact(
                        "linked exile returned to hand cannot enter transformed",
                    ));
                }
                if *lifetime == ExileLinkLifetime::ReturnOnSourceDeparture {
                    return Err(invalid_artifact(
                        "transformed linked exile return requires linked-source-effect lifetime",
                    ));
                }
                if *delayed_next_end_step {
                    return Err(invalid_artifact(
                        "transformed linked exile return requires immediate timing",
                    ));
                }
                if *tapped {
                    return Err(invalid_artifact(
                        "transformed linked exile return cannot enter tapped",
                    ));
                }
                if !entry_counters.is_empty() {
                    return Err(invalid_artifact(
                        "transformed linked exile return cannot carry entry counters",
                    ));
                }
            }
            let mut seen = BTreeSet::new();
            for counter in entry_counters {
                counter.validate()?;
                if !seen.insert(counter.kind.name()) {
                    return Err(invalid_artifact(
                        "linked exile return entry_counters must be unique",
                    ));
                }
            }
            Ok(())
        }
        Operation::CreateToken {
            token,
            count,
            recipient,
            tapped,
            attacking,
            cleanup,
        } => {
            if token.is_empty() {
                return Err(invalid_artifact("token definition id must be non-empty"));
            }
            validate_positive_u32(*count, "token count must be positive")
                .map_err(invalid_artifact)?;
            if let Some(RecipientRef::AllPlayersExceptTarget { slot }) = recipient {
                if *slot != 0 || *count != 1 || *tapped || *attacking || cleanup.is_some() {
                    return Err(invalid_artifact("token recipient exclusion requires one ordinary token and slot 0"));
                }
                return Ok(());
            }
            validate_token_recipient_and_flags(recipient.as_ref(), *attacking)
        }
        Operation::CreateTokenAmount {
            token,
            amount,
            recipient,
            attacking,
            ..
        } => {
            if token.is_empty() {
                return Err(invalid_artifact("token definition id must be non-empty"));
            }
            validate_positive_amount_expr(amount, "token amount must be positive")?;
            validate_token_recipient_and_flags(recipient.as_ref(), *attacking)
        }
        Operation::DrawBySelfCombatD20 | Operation::GrantUnlimitedHandSizeForGame => Ok(()),
        Operation::CreateTokensFromD20 { token, .. } => {
            if token.trim().is_empty() {
                return Err(invalid_artifact("d20 token creation requires a token definition"));
            }
            Ok(())
        }
        Operation::CreateFoodByPaidToughness { token, amount } => {
            use np_program_ir::artifacts::cost::CostSlotId;
            use np_program_ir::artifacts::quantity::{BoundAmountRef, PaidObjectCharacteristic};
            if token.is_empty() || !matches!(amount, AmountExpr::Captured(BoundAmountRef::PaidObject {
                slot: CostSlotId(0), characteristic: PaidObjectCharacteristic::Toughness,
            })) {
                return Err(invalid_artifact("Food result requires the first paid creature toughness"));
            }
            Ok(())
        }
        Operation::CreateTokenDynamicPT {
            token,
            amount,
            power_expr,
            toughness_expr,
            recipient,
            attacking,
            ..
        } => {
            if token.is_empty() {
                return Err(invalid_artifact("token definition id must be non-empty"));
            }
            if power_expr.is_none() && toughness_expr.is_none() {
                return Err(invalid_artifact(
                    "dynamic token P/T requires power_expr or toughness_expr",
                ));
            }
            validate_positive_amount_expr(amount, "token amount must be positive")?;
            if let Some(expr) = power_expr {
                expr.validate()?;
            }
            if let Some(expr) = toughness_expr {
                expr.validate()?;
            }
            validate_token_recipient_and_flags(recipient.as_ref(), *attacking)
        }
        Operation::CreateAttachedArmorToken { token, target } => {
            if token.is_empty() || *target != 0 {
                return Err(invalid_artifact("Armor creation requires token and target zero"));
            }
            Ok(())
        }
        Operation::CreateAttachedRoleToken { token, target } => {
            if token.is_empty() || *target > 1 {
                return Err(invalid_artifact("Role creation requires token and a supported host slot"));
            }
            Ok(())
        }
        Operation::DestroyForControllerTokens { token, .. }
        | Operation::CreateTokenAttackThisCombat { token }
        | Operation::CreateRoleOnSource { token }
        | Operation::CreateTokenThenAttachSource { token }
        | Operation::CreateTreasureForDamagedPlayersArtifacts { token }
        | Operation::CreateTokenFightOpponents { token } => {
            if token.is_empty() {
                return Err(invalid_artifact("token definition id must be non-empty"));
            }
            Ok(())
        }
        Operation::CreateTokenCopyBatch { .. } => Ok(()),
        Operation::CreateTokenCopy {
            amount,
            recipient,
            attacking,
            copy_exception,
            ..
        } => {
            validate_positive_amount_expr(amount, "token copy amount must be positive")?;
            validate_token_recipient_and_flags(recipient.as_ref(), *attacking)?;
            if let Some(exception) = copy_exception {
                exception.validate()?;
            }
            Ok(())
        }
        Operation::RemoveAllOpponentPlayerCounters => Ok(()),
        Operation::RemoveAllCounters { predicate, .. } => {
            validate_battlefield_predicate(predicate).map_err(invalid_artifact)
        }
        Operation::DamageEachPlayerHalfLife => Ok(()),
        Operation::DamageByPlayerCount { predicate, multiplier, .. }
        | Operation::LoseLifeByPlayerCount { predicate, multiplier } => {
            if !matches!(*multiplier, 1 | 2)
                || predicate.zones != [np_game_types::object::Zone::Battlefield]
                || predicate.controller != ControllerRelation::ContextController
                || predicate.controller_seat.is_some()
                || predicate.include_phased_out
                || predicate.known_to_actor.is_some()
                || !matches!(predicate.types_all.as_slice(), [CardType::Land | CardType::Creature])
            {
                return Err(invalid_artifact("effect requires an affected player's public battlefield count"));
            }
            predicate.validate()
        }
        Operation::DamageOpponentsByArrivalCount | Operation::DamageEntrantWithDinosaurPower => Ok(()),
        Operation::ReflexiveOwnDeathPowerDamage { target: 0 } => Ok(()),
        Operation::ReflexiveOwnDeathPowerDamage { .. } => {
            Err(invalid_artifact("reflexive self-death power requires target slot zero"))
        }
        Operation::DrawIfAnotherCreatureDiedAttacking { otherwise_damage } => {
            if *otherwise_damage == 0 {
                return Err(invalid_artifact("death combat branch requires positive opponent damage"));
            }
            Ok(())
        }
        Operation::ProhibitPreventionUntilEndOfTurn | Operation::ProhibitLifeGainUntilEndOfTurn { .. }
        | Operation::LockControllerLifeTotalUntilEndOfTurn => Ok(()),
        Operation::DamageBatchWithFollowup { batch, followup } => {
            if !batch.admits_followup(*followup) {
                return Err(invalid_artifact("damage result rider has an invalid amount or cohort"));
            }
            validate_operation(&Operation::DamageBatch { batch: batch.clone() })
        }
        Operation::DamageBatch { batch } => {
            validate_positive_amount_expr(&batch.amount, "damage batch amount must be positive")?;
            if batch.recipients.is_empty() {
                return Err(invalid_artifact("damage batch requires recipients"));
            }
            for recipient in &batch.recipients {
                recipient.validate()?;
            }
            Ok(())
        }
        Operation::LifeBatch { batch } => {
            validate_positive_amount_expr(&batch.amount, "life batch amount must be positive")?;
            batch.losers.validate()?;
            match &batch.gain {
                CompanionGain::None => Ok(()),
                CompanionGain::Simultaneous { amount, recipient } => {
                    validate_positive_amount_expr(
                        amount,
                        "companion life gain amount must be positive",
                    )?;
                    recipient.validate()
                }
                CompanionGain::CommittedLoss { recipient } => recipient.validate(),
            }
        }
        Operation::DestructionBatch { batch } => batch.recipients.validate(),
        Operation::OptionalControlled { optional } => {
            optional.actor.validate()?;
            for op in &optional.body {
                validate_operation(&op)?;
            }
            Ok(())
        }
        Operation::OfferFlexibleManaPayment { cost, then_body } => {
            cost.validate()?;
            if then_body.len() != 1 {
                return Err(invalid_artifact("Flexible resolution mana payment requires its single paid result"));
            }
            validate_operation(&then_body[0])
        }
        Operation::OfferOptionalManaPayment {
            payer,
            price,
            then_body,
            else_body,
        } => {
            payer.validate()?;
            if !is_player_recipient(payer) {
                return Err(invalid_artifact(
                    "optional mana payment payer must be a player recipient",
                ));
            }
            validate_nonzero_mana_cost(*price, "optional mana payment cost must be non-zero")?;
            if then_body.is_empty() && else_body.is_empty() {
                return Err(invalid_artifact(
                    "optional mana payment requires a non-empty then or else body",
                ));
            }
            for op in then_body.iter().chain(else_body) {
                validate_operation(&op)?;
            }
            Ok(())
        }
        Operation::ExileTopWithTypeRewards { rewards } => {
            if rewards.len() != 2 || !rewards.iter().all(|op| matches!(op, Operation::CreateToken {
                count: 1, recipient: None, tapped: false, attacking: false, cleanup: None, ..
            })) {
                return Err(invalid_artifact("exile rewards require two exact token definitions"));
            }
            for reward in rewards { reward.validate()?; }
            Ok(())
        }
        Operation::AnnouncedXTokenThreshold { minimum, body } => {
            use np_program_ir::artifacts::quantity::{AmountExpr, BoundAmountRef};
            let exact = |operation: &Operation| matches!(operation, Operation::CreateTokenAmount {
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                recipient: None, tapped: false, attacking: false, cleanup: None, ..
            });
            if *minimum == 0 || !matches!(body.as_slice(), [first, second]
                if exact(first) && exact(second) && first.token_definition() != second.token_definition())
            {
                return Err(invalid_artifact("announced-X threshold requires two distinct fixed token groups"));
            }
            for child in body { validate_operation(&child)?; }
            Ok(())
        }
        Operation::EntryXTokenCohort { body } => {
            use np_program_ir::artifacts::quantity::{AmountExpr, BoundAmountRef};
            let entry_x_token = |operation: &Operation| matches!(operation,
                Operation::CreateTokenAmount {
                    amount: AmountExpr::Captured(BoundAmountRef::SourceEntryX),
                    recipient: None, tapped: false, attacking: false, cleanup: None, ..
                });
            if !matches!(body.as_slice(), [first, second] if entry_x_token(first)
                && entry_x_token(second) && first.token_definition() != second.token_definition())
            {
                return Err(invalid_artifact("entry-X cohort requires two distinct, unmodified token groups"));
            }
            for child in body { validate_operation(&child)?; }
            Ok(())
        }
        Operation::Sequence { body } => {
            for op in body {
                validate_operation(&op)?;
            }
            Ok(())
        }
        Operation::Conditional {
            condition,
            then_body,
            else_body,
        } => {
            condition.validate()?;
            for op in then_body.iter().chain(else_body) {
                validate_operation(&op)?;
            }
            Ok(())
        }
        Operation::Library { instruction } => {
            instruction.clone().validate()?;
            match instruction {
                LibraryInstruction::MillAndFollowup { followup, .. }
                | LibraryInstruction::MillAmountAndFollowup { followup, .. } => {
                    followup.validate_with(validate_operation)
                }
                _ => Ok(()),
            }
        },
        Operation::SelectFromHand { instruction } => instruction.validate(),
        Operation::ChooseCardsApnap { selection } => selection.validate(),
        Operation::TombChoice { .. } => Ok(()),
        Operation::CommittedSacrifice { spec } => spec.validate(),
        Operation::RevealLibraryTopFor { recipient }
        | Operation::ExtraTurn { recipient }
        | Operation::SkipNextTurn { recipient } => recipient.validate(),
        Operation::ExtraTurnIfOpponentCastColor { color } if *color != ManaColor::Colorless => Ok(()),
        Operation::ExtraTurnIfOpponentCastColor { .. } =>
            Err(invalid_artifact("cast-color extra turn requires a color")),
        Operation::AdditionalLandPlays { count: 2 | 3 } => Ok(()),
        Operation::AdditionalLandPlays { .. } => Err(invalid_artifact("additional land allowance requires two or three plays")),
        Operation::ScheduleTurnSkip {
            recipient,
            boundary,
            count,
            scope,
        } => {
            if !(1..=10).contains(count) {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "scheduled turn skip count must be in 1..=10",
                ));
            }
            if *boundary != np_game_types::turn::SkippableBoundary::NextTurn
                && *count != 1
            {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "only whole-turn skips may specify count > 1",
                ));
            }
            if *scope != TurnSkipScope::Next
                && *boundary
                    != np_game_types::turn::SkippableBoundary::CombatPhase
            {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "turn-scoped skips require the combat phase boundary",
                ));
            }
            recipient.validate()
        }
        Operation::SetControllerCreatureBasesToHandSize | Operation::ModifyEquippedPowerByPaidX => Ok(()),
        Operation::SetSourceCreatureSubtypeAndLoseKeyword { subtype, .. } => {
            if subtype.is_empty() || subtype.trim() != subtype || subtype.to_ascii_lowercase() != *subtype
                || subtype.chars().any(|c| !(c.is_ascii_lowercase() || c == ' ' || c == '-'))
                || np_program_mechanics::vocabulary::is_non_creature_subtype(subtype)
            {
                return Err(invalid_artifact("replacement requires its normalized creature subtype"));
            }
            Ok(())
        }
        Operation::AddCountersAndCreatureSubtype { target: 0, subtype, placements } => {
            validate_unique_subtypes(std::slice::from_ref(subtype))?;
            if placements[0].0 == placements[1].0 || placements.iter().any(|(_, count)| *count == 0) {
                return Err(invalid_artifact("subtype counter placement requires two distinct positive placements"));
            }
            Ok(())
        }
        Operation::AddCountersAndCreatureSubtype { .. } => Err(invalid_artifact("subtype counter placement requires target zero")),
        Operation::SetCreatureSubtypeSet { recipients, set, delta } => {
            let valid = match recipients {
                SubtypeSetRecipients::OneCreature => delta.is_none() || *set == CreatureSubtypeSet::None,
                SubtypeSetRecipients::UpToTwoCreatures => delta.is_some() && *set == CreatureSubtypeSet::All,
                SubtypeSetRecipients::TargetPlayersCreatures => delta.is_some(),
            };
            if !valid || *delta == Some([0, 0]) {
                return Err(invalid_artifact("invalid creature subtype set composition"));
            }
            Ok(())
        }
        Operation::ModifyTarget { condition, .. } => {
            if let Some(predicate) = condition {
                predicate.validate()?;
            }
            Ok(())
        }
        Operation::SuppressSourceSelfPrevention { ability } => {
            if ability.is_empty() || ability.trim() != ability {
                return Err(invalid_artifact("missing suppressed damage rule"));
            }
            Ok(())
        }
        Operation::ModifyCreatureSelectionWhileSourceTapped { modifier } => {
            if modifier != &(Modifier { power: 2, toughness: 2, ..Modifier::default() }) {
                return Err(invalid_artifact("unsupported source-tapped creature cohort"));
            }
            Ok(())
        }
        Operation::ModifyCreatureWhileSourceTapped { target, modifier } => {
            if *target != 0 || !modifier.is_valid() || !modifier.remove_keywords.is_empty()
                || !modifier.granted_abilities.is_empty() || !modifier.protection.is_empty()
            {
                return Err(invalid_artifact("invalid tapped-source creature modifier"));
            }
            Ok(())
        }
        Operation::ModifyTargetDynamic {
            power,
            toughness,
            keywords,
            up_to,
            condition,
            ..
        } => {
            power.validate()?;
            toughness.validate()?;
            if !np_program_mechanics::vocabulary::keywords_unique(keywords) {
                return Err(invalid_artifact("duplicate keyword in dynamic target modifier"));
            }
            if let Some(limit) = up_to {
                if *limit != 1 {
                    return Err(invalid_artifact(
                        "modify_target_dynamic up_to must be 1",
                    ));
                }
            }
            if let Some(predicate) = condition {
                predicate.validate()?;
            }
            Ok(())
        }
        Operation::ModifySourceDynamic {
            power,
            toughness,
            keywords,
        } => {
            power.validate()?;
            toughness.validate()?;
            if !np_program_mechanics::vocabulary::keywords_unique(keywords) {
                return Err(invalid_artifact("duplicate keyword in dynamic source modifier"));
            }
            Ok(())
        }
        Operation::ModifyBoundAttackerDynamic {
            per,
            power,
            toughness,
            keywords,
        } => {
            power.validate()?;
            toughness.validate()?;
            if let Some(count) = per {
                let expected = match count {
                    AttackerCount::OtherControlledCreatures => 1,
                    AttackerCount::OtherAttackersSharingCreatureType => 0,
                };
                if !keywords.is_empty() || *power != AmountExpr::Fixed(1)
                    || *toughness != AmountExpr::Fixed(expected)
                {
                    return Err(invalid_artifact("unbound attacker count multiplier"));
                }
            }
            if !np_program_mechanics::vocabulary::keywords_unique(keywords) {
                return Err(invalid_artifact(
                    "duplicate keyword in dynamic bound attacker modifier",
                ));
            }
            Ok(())
        }
        Operation::ModifyBoundPowerCostPermanent { modifier } => {
            if !modifier.is_valid() || !modifier.granted_abilities.is_empty()
                || !modifier.protection.is_empty() || !modifier.remove_keywords.is_empty()
            {
                return Err(invalid_artifact("invalid power cost permanent modifier"));
            }
            Ok(())
        }
        Operation::GrantBoundEntrantHasteUntilNextTurn => Ok(()),
        Operation::ModifyBoundEntryObject { modifier } => {
            if !modifier.is_valid() {
                return Err(invalid_artifact("invalid bound entry object modifier"));
            }
            Ok(())
        }
        Operation::ModifyTurnedFaceUpCreature { power: 2, toughness: 2 } => Ok(()),
        Operation::ModifyTurnedFaceUpCreature { .. } =>
            Err(invalid_artifact("unsupported face-up creature modifier")),
        Operation::ModifySourceCharacteristics {
            protection_color,
            persistent,
            base_power,
            base_toughness,
            card_types,
            colors,
            subtypes,
            keywords,
            ..
        } => {
            if base_power.is_some() != base_toughness.is_some() {
                return Err(invalid_artifact(
                    "ModifySourceCharacteristics requires base_power and base_toughness together",
                ));
            }
            if let Some(color) = protection_color
                && (*color == ManaColor::Colorless || !*persistent
                    || base_power.is_none()
                    || card_types.as_deref() != Some(&[CardType::Creature]))
            {
                return Err(invalid_artifact("protection requires a persistent source creature animation"));
            }
            if let Some(types) = card_types {
                let mut seen = BTreeSet::new();
                if types.is_empty() || types.iter().any(|t| !seen.insert(*t)) {
                    return Err(invalid_artifact(
                        "ModifySourceCharacteristics requires non-empty unique card_types",
                    ));
                }
            }
            if let Some(cols) = colors {
                let mut seen = BTreeSet::new();
                if cols.contains(&ManaColor::Colorless)
                    || cols.iter().any(|c| !seen.insert(*c))
                {
                    return Err(invalid_artifact(
                        "ModifySourceCharacteristics requires unique non-colorless colors",
                    ));
                }
            }
            if let Some(subs) = subtypes {
                let mut seen = BTreeSet::new();
                for sub in subs {
                    if sub.is_empty()
                        || sub.trim() != sub
                        || *sub != sub.to_ascii_lowercase()
                        || !seen.insert(sub.as_str())
                    {
                        return Err(invalid_artifact(
                            "ModifySourceCharacteristics requires non-empty unique lowercase subtypes",
                        ));
                    }
                }
            }
            if !np_program_mechanics::vocabulary::keywords_unique(keywords) {
                return Err(invalid_artifact(
                    "duplicate keyword in ModifySourceCharacteristics",
                ));
            }
            Ok(())
        }
        Operation::InspectHandAndAct {
            target,
            visibility,
            chooser,
            action,
            predicate,
            optional_owner_play_tax,
        } => {
            if *action == HandInspectionAction::DiscardUpToVerse
                && (*target != (HandInspectionTarget::TargetSlot { slot: 0 })
                    || *visibility != HandVisibility::Look || *chooser != HandChooser::Controller
                    || predicate.as_ref() != Some(&ObjectPredicate {
                        zones: vec![Zone::Hand], ..Default::default()
                    }) || optional_owner_play_tax.is_some())
            {
                return Err(invalid_artifact("verse discard needs one private unfiltered hand"));
            }
            if let HandInspectionAction::ExileLinked { lifetime } = action {
                if matches!(lifetime, ExileLinkLifetime::Encoded { .. }) {
                    return Err(invalid_artifact("hand inspection cannot encode a spell"));
                }
                let mut expected = ObjectPredicate {
                    zones: vec![Zone::Hand], types_none: vec![CardType::Land],
                    ..ObjectPredicate::default()
                };
                let ordinary = predicate.as_ref() == Some(&expected);
                expected.types_none.push(CardType::Creature);
                if *target != (HandInspectionTarget::TargetSlot { slot: 0 })
                    || *visibility != HandVisibility::Reveal || *chooser != HandChooser::Controller
                    || optional_owner_play_tax.is_some()
                    || matches!(lifetime, ExileLinkLifetime::Champion { .. })
                    || !(ordinary || (*lifetime == ExileLinkLifetime::ReturnOnSourceDeparture
                        && predicate.as_ref() == Some(&expected)))
                {
                    return Err(invalid_artifact("unsupported linked hand exile"));
                }
            }
            if predicate.is_some() != (*action != HandInspectionAction::Observe) {
                return Err(invalid_artifact(
                    "InspectHandAndAct predicate presence must match non-observe action",
                ));
            }
            if let Some(pred) = predicate {
                if pred.zones != [Zone::Hand] {
                    return Err(invalid_artifact(
                        "InspectHandAndAct predicate must target Zone::Hand",
                    ));
                }
                pred.validate()?;
            }
            if let Some(cost) = optional_owner_play_tax
                && (*visibility != HandVisibility::Look
                    || *action != HandInspectionAction::Exile
                    || cost.colored != [0; 6]
                    || cost.generic == 0)
            {
                return Err(invalid_artifact(
                    "InspectHandAndAct optional_owner_play_tax requires look+exile and positive generic mana",
                ));
            }
            if (*chooser == HandChooser::TargetSelectsRevealThenControllerChooses)
                != (*visibility == HandVisibility::RevealSelectedThree)
            {
                return Err(invalid_artifact(
                    "InspectHandAndAct chooser must match RevealSelectedThree visibility",
                ));
            }
            if *visibility == HandVisibility::RevealSelectedThree
                && (*action != HandInspectionAction::Discard
                    || !matches!(target, HandInspectionTarget::TargetSlot { .. }))
            {
                return Err(invalid_artifact(
                    "InspectHandAndAct RevealSelectedThree requires Discard and TargetSlot",
                ));
            }
            if *action == HandInspectionAction::DiscardAll
                && *visibility != HandVisibility::Reveal
            {
                return Err(invalid_artifact(
                    "InspectHandAndAct DiscardAll requires Reveal visibility",
                ));
            }
            if *target == HandInspectionTarget::DefendingPlayer
                && (*visibility != HandVisibility::Look
                    || *action != HandInspectionAction::Observe
                    || predicate.is_some())
            {
                return Err(invalid_artifact(
                    "InspectHandAndAct DefendingPlayer requires Look+Observe without predicate",
                ));
            }
            Ok(())
        }
        Operation::InspectTargetLibrary { count, mode, .. } => {
            if !(1..=3).contains(count) {
                return Err(invalid_artifact(
                    "InspectTargetLibrary count must be within 1..=3",
                ));
            }
            if *mode == TargetLibraryInspectionMode::MayGraveyard && *count != 1 {
                return Err(invalid_artifact(
                    "InspectTargetLibrary may_graveyard requires count=1",
                ));
            }
            Ok(())
        }
        Operation::ModifyTargetSubtypes { subtypes, modifier, .. }
        | Operation::ModifySourceSubtypes { subtypes, modifier } => {
            if subtypes.is_empty() {
                return Err(invalid_artifact(
                    "modify_target_subtypes requires at least one creature subtype",
                ));
            }
            let mut seen = BTreeSet::new();
            for subtype in subtypes {
                if subtype.is_empty()
                    || subtype.trim() != subtype
                    || *subtype != subtype.to_ascii_lowercase()
                {
                    return Err(invalid_artifact(
                        "modify_target_subtypes requires non-empty trimmed lowercase subtypes",
                    ));
                }
                if !seen.insert(subtype.as_str()) {
                    return Err(invalid_artifact(
                        "modify_target_subtypes contains duplicate subtype",
                    ));
                }
            }
            if let Some(modifier) = modifier
                && !modifier.is_valid()
            {
                return Err(invalid_artifact(
                    "modify_target_subtypes modifier must be valid",
                ));
            }
            Ok(())
        }
        Operation::ModifySelection { predicate, .. } => predicate.validate(),
        Operation::ModifyTargetBoundSelection {
            selector,
            modifier,
            ..
        } => {
            match selector {
                TargetBoundSelection::SameNameAsTarget { predicate, .. }
                | TargetBoundSelection::ControlledByTargetPlayer { predicate, .. } => {
                    predicate.validate()?
                }
            }
            if !modifier.is_valid() {
                return Err(invalid_artifact(
                    "invalid target-bound selection modifier",
                ));
            }
            Ok(())
        }
        Operation::ModifyControllerCreaturesThenUntap { power, toughness } => {
            if *power <= 0 || *toughness <= 0 {
                return Err(invalid_artifact("controller stat and untap needs positive deltas"));
            }
            Ok(())
        }
        Operation::AnimateAnnouncedLand { base, subtype, keywords } => {
            use np_program_ir::artifacts::quantity::{EffectiveStat, ObjectRead};
            if *base != (AmountExpr::SourceStat {
                characteristic: EffectiveStat::Power, read: ObjectRead::CurrentOrDeparture,
            })
                || subtype.is_empty() || subtype.trim() != subtype
                || *subtype != subtype.to_lowercase() || subtype.chars().any(char::is_control)
                || !np_program_mechanics::vocabulary::keywords_unique(keywords)
            {
                return Err(invalid_artifact("invalid source-power land animation recipe"));
            }
            Ok(())
        }
        Operation::AnimateSourceLand { color, subtype, keywords, .. } => {
            if *color == ManaColor::Colorless
                || subtype.is_empty()
                || subtype.trim() != subtype
                || *subtype != subtype.to_lowercase()
                || subtype.chars().any(char::is_control)
                || !np_program_mechanics::vocabulary::keywords_unique(keywords)
            {
                return Err(invalid_artifact("invalid source land animation characteristics"));
            }
            Ok(())
        }
        Operation::SetControlledCreatureBaseToX { amount, .. } => {
            if *amount != AmountExpr::Captured(BoundAmountRef::AnnouncedX) {
                return Err(invalid_artifact("creature base setting requires announced X"));
            }
            Ok(())
        }
        Operation::ModifyControllerSubtypesThenUntap { subtypes, power, toughness } => {
            if *power <= 0 || *toughness <= 0 || subtypes.is_empty() {
                return Err(invalid_artifact("subtype stat and untap needs subtypes and positive deltas"));
            }
            ObjectPredicate {
                zones: vec![Zone::Battlefield],
                subtypes_any: subtypes.clone(),
                ..ObjectPredicate::default()
            }.validate()
        }
        Operation::ModifySelectionAsymmetric {
            predicate, power, toughness, ..
        } => {
            use np_program_ir::artifacts::quantity::{AmountArithmetic, EffectiveStat, ObjectRead, QueryDomain, QueryReduction};
            predicate.validate()?;
            power.validate()?;
            toughness.validate()?;
            let negative = AmountArithmetic { multiplier: -1, ..AmountArithmetic::default() };
            match (power, toughness) {
                (AmountExpr::SourceStat {
                    characteristic: EffectiveStat::Power,
                    read: ObjectRead::CurrentOrDeparture,
                }, AmountExpr::Fixed(0)) => Ok(()),
                (AmountExpr::PublicQuery { quantity, read: ObjectRead::Current }, AmountExpr::Fixed(0))
                    if matches!((&quantity.domain, &quantity.reduction),
                        (QueryDomain::Battlefield, QueryReduction::Count | QueryReduction::DistinctPublicNames)
                        | (QueryDomain::OpponentCount, QueryReduction::Count)) => Ok(()),
                (AmountExpr::Adjusted { expr, arithmetic }, AmountExpr::Fixed(0))
                    if *arithmetic == negative
                        && matches!(expr.as_ref(), AmountExpr::Captured(BoundAmountRef::CastManaColorCount)) => Ok(()),
                (AmountExpr::Captured(BoundAmountRef::AnnouncedX), AmountExpr::Adjusted { expr, arithmetic })
                    if *arithmetic == negative && expr.as_ref() == power => Ok(()),
                (AmountExpr::Adjusted { expr, arithmetic }, _)
                    if *arithmetic == negative && power == toughness
                        && matches!(expr.as_ref(), AmountExpr::Captured(BoundAmountRef::AnnouncedX)) => Ok(()),
                _ => Err(invalid_artifact("unsupported asymmetric selection operands")),
            }
        }
        Operation::ModifySelectionDynamic {
            predicate, amount, ..
        } => {
            predicate.validate()?;
            amount.validate()
        }
        Operation::MovePublicZoneSet { selection } => selection.validate(),
        Operation::MovePublicZoneSetWithFollowup {
            selection,
            followup,
        } => {
            selection.validate()?;
            if !followup.matches_selection(selection) {
                return Err(invalid_artifact(
                    "public zone move followup does not match its required filtered move",
                ));
            }
            followup.validate()
        }
        Operation::ModifyBlockedAttacker { modifier }
        | Operation::ModifyBlockCounterpart { modifier } => {
            modifier.validate()?;
            if !modifier.remove_keywords.is_empty() || !modifier.protection.is_empty()
                || !modifier.granted_abilities.is_empty()
            {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "block occurrence modifier requires fixed stats or keyword additions",
                ));
            }
            Ok(())
        }
        Operation::ModifySourcePerExtraBlocker { amount, shrink } => {
            if let Some([power, toughness]) = shrink {
                if *amount != 0 || *power >= 0 || *toughness >= 0 {
                    return Err(invalid_artifact("an extra blocker penalty requires two negative deltas"));
                }
                return Ok(());
            }
            validate_positive_u32(*amount, "extra blocker modifier amount must be positive")
                .map_err(invalid_artifact)
        }
        Operation::OfferOptionalPayment {
            payer,
            cost,
            then_body,
            else_body,
            mandatory,
        } => {
            if matches!(cost, OptionalPaymentCost::DiscardOneAtRandom)
                && (*mandatory || !matches!(payer,RecipientRef::Controller)
                    || !then_body.is_empty() || !matches!(else_body.as_slice(), [Operation::SacrificeSource]))
            {
                return Err(invalid_artifact("invalid random discard payment branches"));
            }
            payer.validate()?;
            if !is_player_recipient(payer) {
                return Err(invalid_artifact(
                    "optional payment payer must be a player recipient",
                ));
            }
            cost.validate()?;
            if then_body.is_empty() && else_body.is_empty() {
                return Err(invalid_artifact(
                    "optional payment requires a non-empty then or else body",
                ));
            }
            for op in then_body.iter().chain(else_body) {
                validate_operation(&op)?;
            }
            Ok(())
        }
        Operation::CounterSpellIf { target, .. } => {
            if *target != 0 {
                return Err(invalid_artifact("conditional counter requires target slot zero"));
            }
            Ok(())
        }
        Operation::CounterSpellIfColor { target, color } => {
            if *target != 0 || *color == ManaColor::Colorless {
                return Err(invalid_artifact("resolution color requires one spell target and a color"));
            }
            Ok(())
        }
        Operation::DestroyCreatureIf { target, condition } => {
            if *target != 0 || matches!(condition,
                CreatureDestructionCondition::ManaValueWithBattlefieldDeparture { maximum, raised_maximum }
                    if maximum >= raised_maximum)
            {
                return Err(invalid_artifact("invalid conditional creature destruction"));
            }
            Ok(())
        }
        Operation::DestroyByManaValue { predicate, .. } => {
            if predicate.zones != [Zone::Battlefield] || predicate.mana_value.is_some() {
                return Err(invalid_artifact("mana value sweep needs a single battlefield predicate"));
            }
            predicate.validate()
        }
        Operation::SacrificeSourceForTokens { token, count } => {
            if token.is_empty() {
                return Err(invalid_artifact("source sacrifice token definition is missing"));
            }
            validate_positive_u32(*count, "source sacrifice token count must be positive")
                .map_err(invalid_artifact)
        }
        Operation::SacrificeSourceForLandSearch { subtypes } => {
            if subtypes.len() != 3
                || subtypes.windows(2).any(|pair| pair[0] >= pair[1])
                || subtypes.iter().any(|subtype| !matches!(
                    subtype.as_str(), "forest" | "island" | "mountain" | "plains" | "swamp"
                ))
            {
                return Err(invalid_artifact("sacrifice search needs exactly three ordered basic land types"));
            }
            Ok(())
        }
        Operation::SacrificeSourceAtAttackerCounterThreshold { minimum } => {
            validate_positive_u32(*minimum, "attacker counter threshold must be positive").map_err(invalid_artifact)
        }
        Operation::SacrificeSourceUnlessEscaped => Ok(()),
        Operation::SacrificeSourceUnlessCastWith { color } => {
            if *color == ManaColor::Colorless {
                return Err(invalid_artifact("entry sacrifice requires a mana color"));
            }
            Ok(())
        }
        Operation::TransformSubtypeSet { subtype } if subtype == "human" => Ok(()),
        Operation::TransformSubtypeSet { .. } => Err(invalid_artifact("unsupported mass transform subtype")),
        Operation::SetPublicTapState { predicate, .. } => predicate.validate(),
        Operation::TapTargetPlayerLandsAndEmptyMana { target: 0 } => Ok(()),
        Operation::TapTargetPlayerLandsAndEmptyMana { .. } => {
            Err(invalid_artifact("tap and empty mana requires the first player target"))
        }
        Operation::TapSelectionWhileSourceRemainsTapped { predicate } => {
            if predicate != &(ObjectPredicate { zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Artifact], exclude_source: true,
                ..ObjectPredicate::default()
            }) {
                return Err(invalid_artifact("tap-lock cohort requires all other artifacts"));
            }
            Ok(())
        }
        Operation::TapPublicSetAndProhibitUntap { predicate, target_player, use_target_player_untap } => {
            if predicate.zones != [Zone::Battlefield]
                || predicate.include_phased_out
                || target_player.is_some_and(|target| target != 0)
                || (*use_target_player_untap && target_player.is_none())
            {
                return Err(invalid_artifact("invalid public tap and untap snapshot"));
            }
            predicate.validate()
        }
        Operation::ScheduleExtraCombat { plan } => plan.validate(),
        Operation::PreventCombatDamageFromTargetPlayersCreatures => Ok(()),
        Operation::CreateDamagePreventionShield {
            subject: DamagePreventionSubject::CurrentCreaturesAndPlayers
                | DamagePreventionSubject::TargetAndCreaturesSharingColor { .. },
            mode,
            damage_kind,
            application_group,
            scope,
            aftermath,
        } => {
            if !matches!(mode, DamagePreventionMode::Amount { amount: AmountExpr::Fixed(_) })
                || *damage_kind != DamagePreventionKind::Any
                || application_group.is_some()
                || scope.is_some()
                || aftermath.is_some()
            {
                return Err(invalid_artifact(
                    "current creature and player shields require an unfiltered fixed amount",
                ));
            }
            let DamagePreventionMode::Amount { amount } = mode else { unreachable!() };
            validate_positive_amount_expr(amount, "damage prevention shield amount must be positive")
        }
        Operation::CreateDamagePreventionShield {
            subject,
            mode,
            damage_kind,
            application_group,
            scope,
            aftermath,
        } => {
            if let Some(scope) = scope {
                scope.validate()?;
            }
            if let Some(aftermath) = aftermath {
                aftermath.validate(*subject)?;
            }
            if application_group
                .as_deref()
                .is_some_and(|group| group.trim().is_empty())
            {
                return Err(invalid_artifact(
                    "damage prevention application group must be non-empty",
                ));
            }
            match mode {
                DamagePreventionMode::All | DamagePreventionMode::NextInstance => Ok(()),
                DamagePreventionMode::Amount { amount } => {
                    let source_pool = amount == &AmountExpr::Fixed(1)
                        && *damage_kind == DamagePreventionKind::Any
                        && application_group.is_none()
                        && aftermath.is_none()
                        && scope.as_ref() == Some(&np_program_ir::artifacts::prevention_scope::DamagePreventionScope::only_source());
                    if *subject == DamagePreventionSubject::Any && !source_pool {
                        return Err(invalid_artifact(
                            "finite damage prevention shield requires a single recipient or its exact source pool",
                        ));
                    }
                    validate_positive_amount_expr(
                        amount,
                        "damage prevention shield amount must be positive",
                    )
                }
            }
        }
        Operation::CreateDamageRedirection {
            scope,
            maximum_damage,
            consume_on_application,
            ..
        } => {
            if *consume_on_application && matches!(maximum_damage, Some(0)) {
                return Err(invalid_artifact(
                    "damage redirection maximum_damage must be positive",
                ));
            }
            if *consume_on_application && maximum_damage.is_none() {
                return Err(invalid_artifact(
                    "consumable damage redirection requires maximum_damage",
                ));
            }
            if !*consume_on_application && maximum_damage.is_some() {
                return Err(invalid_artifact(
                    "non-consumable damage redirection must not set maximum_damage",
                ));
            }
            if matches!(
                scope,
                DamageRedirectionScope::Subject {
                    subject: DamagePreventionSubject::Any
                        | DamagePreventionSubject::CurrentCreaturesAndPlayers
                        | DamagePreventionSubject::TargetAndCreaturesSharingColor { .. }
                }
            ) {
                return Err(invalid_artifact(
                    "damage redirection requires a single recipient",
                ));
            }
            Ok(())
        }
        Operation::MoveToOwnerLibrary { position, .. }
        | Operation::PutGraveyardTargetsInLibrary { position, .. } => {
            if matches!(op, Operation::PutGraveyardTargetsInLibrary {
                scope: GraveyardTargetScope::AnnouncedPlayer, ..
            }) && *position != np_game_types::object::LibraryPosition::Shuffle
            {
                return Err(invalid_artifact("target player graveyard placement requires one shuffle"));
            }
            position.validate().map_err(invalid_artifact)
        }
        Operation::MoveEnchantedCreature { destination, position } => match (destination, position) {
            (Zone::Hand, None)
            | (Zone::Library, Some(LibraryPosition::FromTop(3) | LibraryPosition::Shuffle)) => Ok(()),
            _ => Err(invalid_artifact("invalid enchanted creature move destination")),
        },
        Operation::MoveSourceToOwnerZone {
            destination,
            position,
        } => match (destination, position) {
            (Zone::Hand | Zone::Exile | Zone::Graveyard, None) => Ok(()),
            (Zone::Library, Some(position)) => position.validate().map_err(invalid_artifact),
            _ => Err(invalid_artifact(
                "source owner-zone move requires hand/exile/graveyard without position or library with position",
            )),
        },
        Operation::EncodeCipher | Operation::CastEncodedCopy | Operation::SiegeDefeatCast => Ok(()),
        Operation::LinkedExileSetup { lifetime: ExileLinkLifetime::Encoded { .. }, .. } => {
            Err(invalid_artifact("generic linked exile cannot encode a spell"))
        }
        Operation::LinkedExileSetup { lifetime: ExileLinkLifetime::Champion { .. }, .. } => {
            Err(invalid_artifact("champion links require a champion choice"))
        }
        Operation::LinkedExileSetup { subject, lifetime } => match subject {
            LinkedExileSubject::SourceObject => Ok(()),
            LinkedExileSubject::AnnouncedOpponentNonlands | LinkedExileSubject::AnnouncedNonSagaNonlands => {
                if *lifetime != ExileLinkLifetime::ReturnOnSourceDeparture {
                    return Err(invalid_artifact("announced opponent exile requires its source departure duration"));
                }
                Ok(())
            }
            LinkedExileSubject::GraveyardCreatures => {
                if *lifetime != ExileLinkLifetime::LinkedSourceEffect {
                    return Err(invalid_artifact("graveyard exile cohort requires linked source lifetime"));
                }
                Ok(())
            }
            LinkedExileSubject::ZoneEntrant => {
                if *lifetime != ExileLinkLifetime::ReturnOnSourceDeparture {
                    return Err(invalid_artifact("entrant link requires source departure"));
                }
                Ok(())
            }
            LinkedExileSubject::CombatDamageSource => {
                if *lifetime != np_game_types::object::ExileLinkLifetime::LinkedSourceEffect {
                    return Err(invalid_artifact("combat damage source blink requires linked source lifetime"));
                }
                Ok(())
            }
            LinkedExileSubject::SameNameNonlands { .. } => {
                if *lifetime != np_game_types::object::ExileLinkLifetime::ReturnOnSourceDeparture {
                    return Err(invalid_artifact("same-name linked exile requires a source-departure duration"));
                }
                Ok(())
            }
            LinkedExileSubject::DelayedBlinkSet { .. } => {
                if *lifetime != ExileLinkLifetime::LinkedSourceEffect {
                    return Err(invalid_artifact("delayed blink needs independent source links"));
                }
                Ok(())
            }
            LinkedExileSubject::BattlefieldSet { .. } => {
                if *lifetime != np_game_types::object::ExileLinkLifetime::LinkedSourceEffect {
                    return Err(invalid_artifact("battlefield-set linked exile requires linked source lifetime"));
                }
                Ok(())
            }
            LinkedExileSubject::Targets { slots } => {
                if slots.is_empty() {
                    return Err(invalid_artifact(
                        "linked exile setup requires at least one target slot",
                    ));
                }
                for (index, slot) in slots.iter().enumerate() {
                    if slots[..index].contains(slot) {
                        return Err(invalid_artifact(
                            "linked exile setup cannot repeat a target slot",
                        ));
                    }
                }
                Ok(())
            }
        },
        Operation::ExileSameGraveyardThenDrain | Operation::ExileGraveyardGroupWithLife { .. }
        | Operation::ExileGraveyardGroupForCopies { .. } => Ok(()),
        Operation::ExileGraveyardGroupForClue { token } => {
            if token.trim().is_empty() {
                return Err(invalid_artifact("graveyard exile Clue requires a token definition"));
            }
            Ok(())
        }
        Operation::ExileTargets { targets } => {
            if targets.is_empty() {
                return Err(invalid_artifact(
                    "multi-target exile requires at least one target slot",
                ));
            }
            for (index, slot) in targets.iter().enumerate() {
                if targets[..index].contains(slot) {
                    return Err(invalid_artifact(
                        "multi-target exile cannot repeat a target slot",
                    ));
                }
            }
            Ok(())
        }
        Operation::BolsterArtifactTokenNames | Operation::BolsterTappedCreatures => Ok(()),
        Operation::Bolster { amount } => {
            validate_positive_u32(*amount, "bolster amount must be positive")
                .map_err(invalid_artifact)
        }
        Operation::ChooseTurnMana { amount } => {
            if !matches!(amount, AmountExpr::Fixed(1 | 2)
                | AmountExpr::Captured(BoundAmountRef::CommittedEventAmount))
            {
                return Err(invalid_artifact("unsupported retained mana operand"));
            }
            amount.validate()
        }
        Operation::OfferManaForOpponentsIslands => Ok(()),
        Operation::ChooseManaAmount { amount, combination, colors, restriction } => {
            amount.validate()?;
            let permitted = match (amount, restriction) {
                (AmountExpr::PublicQuery { .. }, None) => !*combination && *colors == [true; 5],
                (AmountExpr::Captured(BoundAmountRef::PaidObject {
                    characteristic: np_program_ir::artifacts::quantity::PaidObjectCharacteristic::ManaValue, ..
                }), None) => *combination && *colors == [false, false, true, true, false],
                (AmountExpr::Fixed(2 | 4), Some(ManaSpendRestriction::SpellSubtypesAny(subtypes))) =>
                    *combination && *colors == [true; 5] && subtypes.len() == 1 && subtypes[0] == "dragon",
                _ => false,
            };
            if !permitted {
                return Err(invalid_artifact("invalid variable or restricted mana choice"));
            }
            Ok(())
        }
        Operation::ChooseMana { amount, colors, .. } => {
            validate_positive_u32(*amount, "chosen mana amount must be positive")
                .map_err(invalid_artifact)?;
            if !colors.iter().any(|allowed| *allowed) {
                return Err(invalid_artifact(
                    "chosen mana must permit at least one color",
                ));
            }
            Ok(())
        }
        Operation::DiscardRandomAmount { amount } => {
            if !matches!(amount, AmountExpr::Captured(BoundAmountRef::AnnouncedX)) {
                return Err(invalid_artifact("random discard needs the declared spell X"));
            }
            amount.validate()
        }
        Operation::DiscardHands {
            players,
            random_count,
        } => {
            players.validate()?;
            if !is_player_recipient(players) {
                return Err(invalid_artifact(
                    "discard hands recipient must be a player recipient",
                ));
            }
            if matches!(random_count, Some(0)) {
                return Err(invalid_artifact("random discard count must be positive"));
            }
            Ok(())
        }
        Operation::DiscardDrawUpTo {
            maximum,
            draw_offset,
        } => {
            if matches!(maximum, Some(0)) {
                return Err(invalid_artifact(
                    "discard_draw_up_to fixed maximum must be positive",
                ));
            }
            if *draw_offset > 1 {
                return Err(invalid_artifact(
                    "discard_draw_up_to draw_offset must be 0 or 1",
                ));
            }
            Ok(())
        }
        Operation::ShuffleHandThenDraw { .. } | Operation::DiscardHandsDrawGreatest => Ok(()),
        Operation::OptionalWholeHandRedraw { plan } => match plan {
            OptionalHandRedrawPlan::Table { draw, damage_to_discarding_opponents }
                if *draw > 0 && *damage_to_discarding_opponents != Some(0) => Ok(()),
            OptionalHandRedrawPlan::ControllerForTargetDamage { target: 0 } => Ok(()),
            _ => Err(invalid_artifact("Optional hand redraw needs a positive fixed draw or its sole opponent target")),
        },
        Operation::DiscardHandsThenDraw { players, .. } => {
            players.validate()?;
            if !is_player_recipient(players) {
                return Err(invalid_artifact(
                    "discard hands then draw recipient must be a player recipient",
                ));
            }
            Ok(())
        }
        Operation::SearchNamedLibraryOrGraveyard { name, .. } => {
            if name.trim().is_empty() {
                return Err(invalid_artifact(
                    "named library or graveyard search requires a non-empty card name",
                ));
            }
            Ok(())
        }
        Operation::SearchTargetNamedLibrary { name, .. } => {
            if name.trim().is_empty() {
                return Err(invalid_artifact(
                    "target named library search requires a non-empty card name",
                ));
            }
            Ok(())
        }
        Operation::ProhibitControllerLandsNextUntap
        | Operation::ProhibitSourceUntapDuringActorsNextUntap
        | Operation::ProhibitUntapSnapshot { .. } => Ok(()),
        Operation::ProhibitNextUntap { steps, .. } => {
            if *steps == 0 {
                return Err(invalid_artifact(
                    "prohibit next untap steps must be positive",
                ));
            }
            Ok(())
        }
        Operation::ProhibitNextUntapEventObject { steps, .. } => {
            if !matches!(steps, 1 | 2) {
                return Err(invalid_artifact(
                    "prohibit next untap event object steps must be 1 or 2",
                ));
            }
            Ok(())
        }
        Operation::AcquireMonarch { recipient } => {
            recipient.validate()?;
            if !is_player_recipient(recipient) {
                return Err(invalid_artifact(
                    "acquire monarch recipient must be a player recipient",
                ));
            }
            Ok(())
        }
        Operation::CumulativeUpkeepObjects { cost_per_counter } => {
            use np_program_ir::artifacts::object_predicate::{ControllerRelation, SeatRelation};
            let exact = match cost_per_counter {
                OptionalPaymentCost::Sacrifice { predicate, .. } => {
                    matches!(predicate.types_all.as_slice(), [CardType::Land | CardType::Creature])
                        && *predicate == ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: predicate.types_all.clone(),
                            controller: ControllerRelation::ContextController,
                            ..ObjectPredicate::default()
                        }
                }
                OptionalPaymentCost::Discard { predicate, .. } => *predicate == ObjectPredicate {
                    zones: vec![Zone::Hand], owner: Some(SeatRelation::ContextController),
                    ..ObjectPredicate::default()
                },
                _ => false,
            };
            if !exact {
                return Err(invalid_artifact("cumulative upkeep needs controlled sacrifice objects or the payer's hand"));
            }
            cost_per_counter.validate()
        }
        Operation::CumulativeUpkeepUnits { .. } => Ok(()),
        Operation::CumulativeUpkeepAddMana { color } => {
            if *color != ManaColor::Red { return Err(invalid_artifact("unsupported cumulative upkeep mana color")); }
            Ok(())
        }
        Operation::CumulativeUpkeepLife { life_per_counter } => {
            if *life_per_counter == 0 {
                return Err(invalid_artifact("cumulative upkeep life price must be positive"));
            }
            Ok(())
        }
        Operation::CumulativeUpkeepHybrid { colors }
            if colors[0] < colors[1] && !colors.contains(&ManaColor::Colorless) => Ok(()),
        Operation::CumulativeUpkeepHybrid { .. } =>
            Err(invalid_artifact("hybrid upkeep requires two distinct colored mana symbols")),
        Operation::CumulativeUpkeep { cost_per_counter } => validate_nonzero_mana_cost(
            *cost_per_counter,
            "cumulative upkeep cost per counter must be non-zero",
        ),
        Operation::UntapControlledCreaturesOnAttack => Ok(()),
        Operation::ScheduleDelayedTrigger { timing, ability_id, .. } => {
            if matches!(timing, DelayedScheduleTiming::SameTurnNextSpellCast {
                scope: NextCastSpellScope::Creature | NextCastSpellScope::Noncreature, ..
            }) {
                return Err(invalid_artifact("creature cast watcher requires repeating same-turn timing"));
            }
            if ability_id.trim().is_empty() {
                return Err(invalid_artifact(
                    "delayed trigger ability id must be non-empty",
                ));
            }
            Ok(())
        }
        Operation::CounterStackFollowup { target, body, destination, follow_if_uncounterable, guard } => {
            use np_program_ir::artifacts::quantity::BoundAmountRef::CounterTargetManaValue;
            let exact_body = match (guard, body.as_slice()) {
                (None, [Operation::DamageTo { amount: 1.., recipient: RecipientRef::TargetController { slot: 0 } }])
                | (None, [Operation::GrantCastPermission {
                    grant: CastPermissionGrant::ProhibitCounterTargetControllerSpellsThisTurn,
                }]) => true,
                (None, [Operation::OptionalControlled { optional }]) => optional.is_counter_controller_draw(),
                (None, [Operation::DrawFor { amount: 1, recipient: RecipientRef::TargetController { slot: 0 } }])
                | (Some(CounterSpellGuard::JacePlaneswalker), [Operation::Library {
                    instruction: np_program_ir::artifacts::library::LibraryInstruction::Scry { count: 2 },
                }])
                | (Some(CounterSpellGuard::LegendaryCreature), [Operation::TemptWithTheRing])
                | (Some(CounterSpellGuard::ManaValueAtMostThree), [Operation::Proliferate])
                | (None, [Operation::DrawAmount { amount: AmountExpr::Captured(CounterTargetManaValue) }])
                | (None, [Operation::GainLifeAmount {
                    recipient: RecipientRef::TargetController { slot: 0 },
                    amount: AmountExpr::Captured(CounterTargetManaValue),
                }])
                | (None, [Operation::AddSourceCountersAmount {
                    kind: CounterKind::PlusOnePlusOne, amount: AmountExpr::Captured(CounterTargetManaValue),
                }])
                | (None, [Operation::CreateTokenAmount {
                    amount: AmountExpr::Captured(CounterTargetManaValue), recipient: None,
                    tapped: false, attacking: false, cleanup: None, ..
                }])
                | (None, [Operation::CreateTokenDynamicPT {
                    amount: AmountExpr::Fixed(1),
                    power_expr: Some(AmountExpr::Captured(CounterTargetManaValue)),
                    toughness_expr: Some(AmountExpr::Captured(CounterTargetManaValue)),
                    recipient: None, tapped: false, attacking: false, cleanup: None, ..
                }]) => true,
                (None, [Operation::PlacePlayerCountersAmount {
                    recipient: RecipientRef::Controller, counter,
                    amount: AmountExpr::Captured(CounterTargetManaValue),
                }]) => *counter == PlayerCounterName::energy(),
                _ => false,
            };
            if guard.is_some() && !*follow_if_uncounterable {
                return Err(invalid_artifact("spell snapshot guard requires a valid targeted spell"));
            }
            if *follow_if_uncounterable
                && (*target != 0 || *destination != CounterTargetDestination::Graveyard || !exact_body)
            {
                return Err(invalid_artifact("unsupported unconditional counter followup"));
            }
            if body.is_empty() {
                return Err(invalid_artifact(
                    "counter stack followup requires a non-empty body",
                ));
            }
            for op in body {
                validate_operation(&op)?;
            }
            Ok(())
        }
        Operation::PlacePlayerCounters {
            recipient, amount, ..
        } => {
            recipient.validate()?;
            if !is_player_recipient(recipient) {
                return Err(invalid_artifact(
                    "player counter recipient must be a player recipient",
                ));
            }
            validate_positive_u32(*amount, "player counter amount must be positive")
                .map_err(invalid_artifact)
        }
        Operation::PlaceCountersOnTargetPlayerSet { predicate, count, .. } => {
            validate_battlefield_predicate(predicate).map_err(invalid_artifact)?;
            if predicate.controller != np_program_ir::artifacts::object_predicate::ControllerRelation::Any
                || predicate.controller_seat.is_some()
            {
                return Err(invalid_artifact("target-player counter set conflicts with controller filter"));
            }
            validate_positive_u32(*count, "counter count must be positive")
                .map_err(invalid_artifact)
        }
        Operation::PlaceCountersThenFollowup { .. } => Ok(()),
        Operation::PlaceCounterGroup { include_source, kind, count } => {
            if matches!((*include_source, *kind, *count),
                (true, CounterKind::MinusOneMinusOne | CounterKind::PlusOnePlusOne, 1)
                | (false, CounterKind::PlusOnePlusOne, 1..=3))
            {
                Ok(())
            } else {
                Err(invalid_artifact("unsupported fixed grouped counter amount or kind"))
            }
        }
        Operation::PlaceScaledCountersOnThreeCreatures => Ok(()),
        Operation::PlaceCounterGroups { placements } => match placements {
            [(CounterKind::PlusOnePlusOne,1),(CounterKind::PlusOnePlusOne,1)]
            | [(CounterKind::PlusOnePlusOne,1),(CounterKind::Charge,2)] => Ok(()),
            _ => Err(invalid_artifact("unsupported paired counter placements")),
        },
        Operation::PlaceCountersOnSet {
            predicate, count, ..
        } => {
            validate_battlefield_predicate(predicate).map_err(invalid_artifact)?;
            validate_positive_u32(*count, "counter count must be positive")
                .map_err(invalid_artifact)
        }
        Operation::CounterOtherCreaturesByToughness
        | Operation::CounterControlledCreaturesByPowerAboveBase
        | Operation::CounterCreaturesThatAttacked
        | Operation::CounterQualifiedAttackers
        | Operation::DoubleEnchantedPlusCounters
        | Operation::CounterEquippedCreatureBySubtype
        | Operation::CounterEnchantedPermanentByEntryX
        | Operation::CounterSourceByArrivalCount => Ok(()),
        Operation::DoubleCountersOnSet { predicate, .. } => {
            validate_battlefield_predicate(predicate).map_err(invalid_artifact)
        }
        Operation::PlacePlayerCountersAmount {
            recipient, amount, ..
        } => {
            recipient.validate()?;
            if !is_player_recipient(recipient) {
                return Err(invalid_artifact(
                    "player counter recipient must be a player recipient",
                ));
            }
            validate_positive_amount_expr(amount, "player counter amount must be positive")
        }
        Operation::PlaceCountersOnSetAmount {
            predicate, amount, ..
        } => {
            validate_battlefield_predicate(predicate).map_err(invalid_artifact)?;
            validate_positive_amount_expr(amount, "counter amount must be positive")
        }
        Operation::AddManaForEntryLandSubtype { subtype, .. } => {
            if subtype != "mountain" {
                return Err(invalid_artifact("unsupported land subtype on entry mana"));
            }
            Ok(())
        }
        Operation::AddMana {
            amount, recipient, ..
        } => {
            validate_positive_amount_expr(amount, "mana amount must be positive")?;
            match recipient {
                None | Some(RecipientRef::Controller | RecipientRef::ContextPlayer) => Ok(()),
                Some(_) => Err(invalid_artifact(
                    "add mana recipient must be controller or context_player",
                )),
            }
        }
        Operation::ReanimateAfterMill | Operation::BounceForPowerCounters |
        Operation::ReanimateAttacking | Operation::OfferLifeToCounterCast { .. }
        | Operation::DrawOpponentHandSurplus | Operation::DrawTargetOpponentHandSurplus
        | Operation::SpareBeforeDestruction { .. }
        | Operation::ChoosePublicObject { .. } => Ok(()),
        Operation::ChooseControlRecipient { target: ControlTarget::Source | ControlTarget::Target { slot: 0 } } => Ok(()),
        Operation::ChooseControlRecipient { .. } => Err(invalid_artifact("control recipient accepts only its single permanent slot")),
        Operation::CollectiveSourceDamage { amount, opponents_only, result } => {
            use np_program_ir::artifacts::library::MillPlayer;
            let valid = match (*opponents_only, *amount, result.as_slice()) {
                (true, 4 | 5, [Operation::SacrificeSource])
                | (false, 5, [Operation::DrawFor {
                    amount: 3, recipient: RecipientRef::AnnouncedTarget { slot: 0 }
                }])
                | (false, 6, [Operation::Library { instruction: LibraryInstruction::Mill {
                    count: 6, player: MillPlayer::Target { slot: 0 },
                }}]) => true,
                (false, 6, [Operation::DestructionBatch { batch: DestructionBatch {
                    recipients: RecipientRef::Battlefield { predicate },
                    regeneration: RegenerationPolicy::Prohibited,
                }}]) => *predicate == (ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                    ..Default::default()
                }),
                _ => false,
            };
            if !valid { return Err(invalid_artifact("Invalid collective damage result")); }
            validate_operation(&result[0])
        }
        Operation::ChooseOption {
            player, options, ..
        } => {
            player.validate()?;
            if !is_player_recipient(player) {
                return Err(invalid_artifact(
                    "choose option player must be a player recipient",
                ));
            }
            if options.is_empty() {
                return Err(invalid_artifact(
                    "choose option requires at least one option",
                ));
            }
            for body in options {
                for op in body {
                    validate_operation(&op)?;
                }
            }
            Ok(())
        }
        Operation::GainControl {
            duration,
            source_bound,
            ..
        } => {
            if *source_bound != duration.source_bound() {
                return Err(invalid_artifact(
                    "gain_control source_bound flag does not match duration",
                ));
            }
            Ok(())
        }
        Operation::ExchangePermanentControl { left, right } => {
            if left == right {
                return Err(invalid_artifact(
                    "exchange_permanent_control requires two distinct permanent references",
                ));
            }
            Ok(())
        }
        Operation::RestoreCreatureControlToOwners | Operation::RestorePermanentControlToOwners
        | Operation::RestoreNontokenPermanentControlToOwners | Operation::GiveOtherControlledPermanents
        | Operation::GainControlAnnouncedCreatures | Operation::GainControlAnnouncedPermanents => Ok(()),
        Operation::GainControlSet {
            predicate,
            duration,
            untap,
            untap_before_control,
            ..
        } => {
            predicate.validate()?;
            if !matches!(duration, Duration::UntilEndOfTurn | Duration::ZoneObject) {
                return Err(invalid_artifact(
                    "gain_control_set duration must be until_end_of_turn or zone_object",
                ));
            }
            if predicate.zones != [Zone::Battlefield] {
                return Err(invalid_artifact(
                    "gain_control_set predicate zones must be [battlefield]",
                ));
            }
            if predicate.include_phased_out {
                return Err(invalid_artifact(
                    "gain_control_set does not admit include_phased_out predicates",
                ));
            }
            if !*untap && *untap_before_control {
                return Err(invalid_artifact(
                    "gain_control_set untap_before_control requires untap=true",
                ));
            }
            Ok(())
        }
        Operation::GiveControl {
            target,
            recipient,
            duration,
        } => {
            if *recipient == RecipientRef::OccurrenceController {
                if *target == ControlTarget::Source && *duration == Duration::ZoneObject {
                    return Ok(());
                }
                return Err(invalid_artifact("occurrence controller must receive the source zone object"));
            }
            if let RecipientRef::UniquePlayerMaximum { metric } = recipient {
                if *target != ControlTarget::Source || *duration != Duration::ZoneObject {
                    return Err(invalid_artifact("unique maximum must control the source zone object"));
                }
                return np_program_ir::artifacts::quantity::PublicCondition::UniquePlayerMaximum {
                    metric: metric.clone(),
                }.validate_stable();
            }
            if !matches!(duration, Duration::UntilEndOfTurn | Duration::ZoneObject) {
                return Err(invalid_artifact(
                    "give_control duration must be until_end_of_turn or zone_object",
                ));
            }
            if !matches!(
                recipient,
                RecipientRef::AnnouncedTarget { .. } | RecipientRef::TargetController { .. }
            ) {
                return Err(invalid_artifact(
                    "give_control recipient must be announced_target or target_controller",
                ));
            }
            Ok(())
        }
        Operation::AddSourceTypesUntilEndOfTurn { types } => {
            if types.is_empty() {
                return Err(invalid_artifact(
                    "add_source_types_until_end_of_turn requires at least one card type",
                ));
            }
            let mut seen = BTreeSet::new();
            for card_type in types {
                if !seen.insert(*card_type) {
                    return Err(invalid_artifact(
                        "add_source_types_until_end_of_turn contains duplicate card type",
                    ));
                }
            }
            Ok(())
        }
        Operation::ReanimateDepartedPermanent => Ok(()),
        Operation::DeathReturnWithCounter { entry_counter } => {
            if !matches!(
                entry_counter,
                CounterKind::PlusOnePlusOne | CounterKind::MinusOneMinusOne
            ) {
                return Err(invalid_artifact(
                    "death_return_with_counter requires +1/+1 or -1/-1 entry counter",
                ));
            }
            Ok(())
        }
        Operation::CreateAttackingOpponentToken { token }
        | Operation::CreateDeclaredAttackerToken { token, .. }
        | Operation::CreateTokenIfCastSpellAllColors { token }
        | Operation::CreateTokensForPlayerTotals { token, .. }
        | Operation::CreateTokensForDepartureCounters { token } => {
            if token.trim().is_empty() {
                return Err(invalid_artifact("departure token creation requires a token definition"));
            }
            Ok(())
        }
        Operation::CreateTokenBySourceCounterThreshold { token, minimum, .. } => {
            if token.trim().is_empty() || *minimum == 0 {
                return Err(invalid_artifact("source counter threshold requires a definition and positive threshold"));
            }
            Ok(())
        }
        Operation::CreatePromisedToken { token } => {
            if token.trim().is_empty() { return Err(invalid_artifact("promised token requires a definition")); }
            Ok(())
        }
        Operation::InvestigateSequential { clue_token, count } => {
            if clue_token.trim().is_empty() {
                return Err(invalid_artifact(
                    "investigate_sequential requires a non-empty clue_token id",
                ));
            }
            if let InvestigateCount::Amount { expr } = count {
                expr.validate()?;
                if matches!(expr, AmountExpr::Fixed(n) if *n <= 0) {
                    return Err(invalid_artifact(
                        "investigate_sequential fixed count must be positive",
                    ));
                }
            }
            Ok(())
        }
        Operation::Amass { amount, subtype } => {
            amount.validate()?;
            if subtype.is_empty() || subtype.trim() != subtype {
                return Err(invalid_artifact(
                    "amass requires a non-empty trimmed creature subtype",
                ));
            }
            Ok(())
        }
        Operation::RevealColoredHandThenEffect { color, followup } => match followup {
            ColoredHandFollowup::GainLife { coefficient } => {
                if color.is_none() {
                    return Err(invalid_artifact(
                        "reveal_colored_hand gain_life requires a reveal color",
                    ));
                }
                if *coefficient <= 0 {
                    return Err(invalid_artifact(
                        "reveal_colored_hand gain_life coefficient must be positive",
                    ));
                }
                Ok(())
            }
            ColoredHandFollowup::DealDamage { coefficient, .. } => {
                if color.is_none() {
                    return Err(invalid_artifact(
                        "reveal_colored_hand deal_damage requires a reveal color",
                    ));
                }
                if *coefficient <= 0 {
                    return Err(invalid_artifact(
                        "reveal_colored_hand deal_damage coefficient must be positive",
                    ));
                }
                Ok(())
            }
            ColoredHandFollowup::CounterUnlessPay {
                generic_coefficient,
                ..
            } => {
                if color.is_none() {
                    return Err(invalid_artifact(
                        "reveal_colored_hand counter_unless_pay requires a reveal color",
                    ));
                }
                if *generic_coefficient == 0 {
                    return Err(invalid_artifact(
                        "reveal_colored_hand counter_unless_pay generic_coefficient must be positive",
                    ));
                }
                Ok(())
            }
            ColoredHandFollowup::ModifyTargetStatsUntilEndOfTurn { .. } => {
                if color.is_none() {
                    return Err(invalid_artifact(
                        "reveal_colored_hand modify_stats requires a reveal color",
                    ));
                }
                Ok(())
            }
            ColoredHandFollowup::MatchingManaValueTreasures {
                maximum,
                treasure_token,
            } => {
                if color.is_some() {
                    return Err(invalid_artifact(
                        "reveal_colored_hand matching_mana_value_treasures must not specify a color",
                    ));
                }
                if *maximum == 0 || *maximum > 5 {
                    return Err(invalid_artifact(
                        "reveal_colored_hand matching_mana_value_treasures maximum must be in 1..=5",
                    ));
                }
                if treasure_token.trim().is_empty() {
                    return Err(invalid_artifact(
                        "reveal_colored_hand matching_mana_value_treasures requires a non-empty treasure_token id",
                    ));
                }
                Ok(())
            }
            ColoredHandFollowup::BeholdSubtypeTreasure {
                subtype,
                treasure_token,
            } => {
                if color.is_some() {
                    return Err(invalid_artifact(
                        "reveal_colored_hand behold_subtype_treasure must not specify a color",
                    ));
                }
                if subtype.is_empty() || subtype.trim() != subtype {
                    return Err(invalid_artifact(
                        "reveal_colored_hand behold_subtype_treasure requires a non-empty trimmed subtype",
                    ));
                }
                if treasure_token.trim().is_empty() {
                    return Err(invalid_artifact(
                        "reveal_colored_hand behold_subtype_treasure requires a non-empty treasure_token id",
                    ));
                }
                Ok(())
            }
        },
        Operation::ManifestDreadWithCounters { count } if *count > 0 => Ok(()),
        Operation::ManifestDreadWithCounters { .. } => Err(invalid_artifact("manifest dread counter count must be positive")),
        Operation::ManifestTopWithCounters { amount } => match amount {
            AmountExpr::Fixed(1 | 2) | AmountExpr::Captured(BoundAmountRef::AnnouncedX) => Ok(()),
            _ => Err(invalid_artifact("unsupported manifest counter amount")),
        },
        Operation::Discover { amount, tapped_treasure_difference } => {
            amount.validate()?;
            if tapped_treasure_difference.as_ref().is_some_and(|token| {
                token.is_empty() || !matches!(amount, AmountExpr::Fixed(1..))
            }) {
                return Err(invalid_artifact("Discover treasure difference requires a fixed ceiling and token"));
            }
            Ok(())
        },
        Operation::ReturnOwnCommanderToHand
        | Operation::DrawAndLoseLifeByOwnedCommanderManaValue => Ok(()),
        Operation::KinshipReveal { followup } => {
            if followup.is_empty() || followup.len() > 3 {
                return Err(invalid_artifact(
                    "kinship reveal requires 1 to 3 followup operations",
                ));
            }
            for op in followup {
                validate_operation(&op)?;
            }
            Ok(())
        }
        Operation::Populate
        | Operation::PopulateWithHasteAndCleanup
        | Operation::LoseLifeForTargetSpellManaValue
        | Operation::ChangeSingleSpellTarget
        | Operation::RedirectStackTargetToSource { .. }
        | Operation::ChangeSingleStackTarget
        | Operation::ChooseNewStackTargets
        | Operation::CopyStackItem { .. }
        | Operation::PhaseOutTargets {}
        | Operation::PhaseOutControlledLands
        | Operation::UntapAndHoldCreaturesWithTimeCounters
        | Operation::PhaseOutTargetWhileSourceControlled
        | Operation::PhaseOutEquippedCreature
        | Operation::PhaseOutPermanent { .. }
        | Operation::Goad { .. }
        | Operation::GoadCreatures { .. }
        | Operation::Detain { .. }
        | Operation::DetainOpponentsNonlands { .. }
        | Operation::Suspect { .. }
        | Operation::ManifestTop
        | Operation::ManifestTopTwo | Operation::ManifestHand | Operation::CloakTop | Operation::CloakTopFiveChooseTwo
        | Operation::ManifestDread
        | Operation::ManifestDreadAttachSource
        | Operation::ManifestForTargetController { .. }
        | Operation::ManifestTopAttachSourceAsAura
        | Operation::DistributeCounters { .. }
        | Operation::PlaceSourceDepartureCounters { .. }
        | Operation::OfferModularCounterTransfer { .. }
        | Operation::OfferGraftCounterMovement
        | Operation::ChooseMyriadTokenDestinations
        | Operation::EncoreTokens
        | Operation::Extort
        | Operation::PrepareSource
        | Operation::PrepareTarget { .. }
        | Operation::SoulbondChoice
        | Operation::UntapTarget { .. }
        | Operation::UntapSource
        | Operation::UntapTappedEntrant
        | Operation::ControllerHexproofUntilEndOfTurn
        | Operation::AdditionalLandPlay
        | Operation::AddOneMana
        | Operation::ReturnToHand { .. }
        | Operation::ReturnElfCardAndGainPowerLife { .. }
        | Operation::ExileCreatureAndLoseToughnessLifeWithoutHuman { .. }
        | Operation::ReturnSpellToHand { .. }
        | Operation::ReturnOpponentSpellOrNonlandToHand
        | Operation::MoveSpellOrPermanent { .. }
        | Operation::Destroy { .. }
        | Operation::Exile { .. }
        | Operation::ExileOwnGraveyardPermanentForPlay
        | Operation::ExileSourceWithAttacker
        | Operation::ExileBelowRevealedManaValue
        | Operation::ExileTargetUpToRevealedPower
        | Operation::AirbendTargets { .. }
        | Operation::ReanimateSourceTapped
        | Operation::DestroyAttachedSet { .. }
        | Operation::UnearthSource
        | Operation::FlipSourcePermanent
        | Operation::SolveCase
        | Operation::Transform { .. }
        | Operation::MadnessCastChoice { .. }
        | Operation::TapTarget { .. }
        | Operation::ApplyCreatureClause { .. }
        | Operation::PlaceCounterKindsOnAnnouncedGroups { .. }
        | Operation::SetAnnouncedTargetsTapped { .. }
        | Operation::TapAnnouncedPermanentsOfTargetPlayer
        | Operation::TapWhileSourceControlled { .. }
        | Operation::ReturnAnnouncedGraveyardTargetsToHand
        | Operation::MoveAnnouncedTargets { .. }
        | Operation::TapTargetWhileSourceRemainsTapped { .. }
        | Operation::TapTargetForManaValue
        | Operation::Regenerate { .. }
        | Operation::RegenerateSource
        | Operation::RegenerateControlledCreatures
        | Operation::GrantDeclarationRestriction { .. }
        | Operation::GrantSelfDeclarationRestriction { .. }
        | Operation::CreaturePowerDamage { .. }
        | Operation::Explore
        | Operation::ShuffleTargetIntoOwnerLibrary { .. }
        | Operation::CounterAbilityAndDestroySource
        | Operation::CounterStackTarget { .. }
        | Operation::ExileAnnouncedSpells
        | Operation::ExileOtherSpellsThenCounterAbilities
        | Operation::CounterOpponentsStackAbilities
        | Operation::AttachSource { .. }
        | Operation::UnattachSource
        | Operation::ControlledAttachmentSet { .. }
        | Operation::ModifySource { .. }
        | Operation::SacrificeSource
        | Operation::SacrificeSourceByCurrentController
        | Operation::ReturnSourceToHand
        | Operation::ModifyBoundAttacker { .. }
        | Operation::GrantMenaceToAttackRecipientGroup
        | Operation::ModifyOtherDeclaredAttackers { .. }
        | Operation::ModifyOtherCreaturesAttackingOpponents { .. }
        | Operation::ModifyAttackersWithArtifactEntryBonus { .. }
        | Operation::ShareCombatKeywords { .. }
        | Operation::GrantZoneObjectKeyword { .. }
        | Operation::ProhibitRegenerationThisTurn { .. }
        | Operation::ModifySourcePerDistinctDefendingPlayer
        | Operation::ModifySourceAttachment { .. }
        | Operation::UntapSourceAttachment { .. }
        | Operation::RegenerateSourceAttachment { .. }
        | Operation::GrantSourceAttachmentDeclarationRestriction { .. }
        | Operation::ExileSourceAttachment { .. }
        | Operation::DestroySourceAttachment { .. }
        | Operation::TapSourceAttachment { .. }
        | Operation::TapEventObject { .. }
        | Operation::PhaseOutSource
        | Operation::ApplyDelayedReferredObject { .. }
        | Operation::ExileDeathArrivals
        | Operation::ExileDeathArrivalsThenReturnTargetToHand { .. }
        | Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { .. }
        | Operation::ReanimateGraveyardTargetsWithSelfDamage
        | Operation::ExileDiscardedCardForPlay { .. }
        | Operation::AttachTargetEquipment { .. }
        | Operation::AttachTargetAuraOrEquipment
        | Operation::AttachSourceAura
        | Operation::AttachTargetToEntry { .. }
        | Operation::AttachSourceToEntry
        | Operation::AttachEntryToTarget { .. }
        | Operation::ReturnCounterlessDeathTapped
        | Operation::ReturnDeathArrivalTappedToOwner
        | Operation::ReanimateDeathArrivalAndAttachEquipment
        | Operation::ReturnControlledDeathWithFlyingCounter
        | Operation::ReanimateSmallGraveyardCreaturesThenCounter
        | Operation::ReanimateSourceUntapped
        | Operation::Exploit
        | Operation::SpellAscend
        | Operation::TemptWithTheRing
        | Operation::VentureIntoDungeon | Operation::VentureIntoUndercity
        | Operation::TakeInitiative
        | Operation::Proliferate | Operation::ProliferateForCreatureArrivals | Operation::ProliferateThenPhaseOut | Operation::TimeTravel
        | Operation::AdjustTargetCounterKinds | Operation::AdjustOneTargetCounter { .. }
        | Operation::UntapControlledCreaturesAfterDungeon => Ok(()),
        Operation::AdjustTargetTimeCountersWithX { .. }
        | Operation::AdjustTimeCountersAcrossZones { amount: 1.., .. } => Ok(()),
        Operation::AdjustTimeCountersAcrossZones { amount: 0, .. } =>
            Err(invalid_artifact("time-counter adjustment must be positive")),
        Operation::ChooseUntapLands { maximum, .. } => {
            if *maximum == 0 || *maximum > 10 {
                return Err(invalid_artifact(
                    "ChooseUntapLands maximum must be in 1..=10",
                ));
            }
            Ok(())
        }
        Operation::CastTargetedGraveyardSpell {
            source,
            subtype,
            ..
        } => {
            if let Some(sub) = subtype
                && sub.trim().is_empty()
            {
                return Err(invalid_artifact(
                    "CastTargetedGraveyardSpell subtype must be non-empty",
                ));
            }
            if let GraveyardSpellSource::ChooseFromGraveyard {
                types_any: choose_types,
                ..
            } = source
                && choose_types.is_empty()
                && subtype.is_none()
            {
                return Err(invalid_artifact(
                    "CastTargetedGraveyardSpell ChooseFromGraveyard requires types_any or subtype",
                ));
            }
            Ok(())
        }
        Operation::CastFromTopLibrary { .. }
        | Operation::DungeonRunestoneCaverns | Operation::DungeonMadWizardLair
        | Operation::DungeonThroneOfTheDeadThree
        | Operation::PublicLibraryPiles { .. }
        | Operation::SearchDepartedNameAcrossZones { .. } => Ok(()),
        Operation::BoundedHandCast { .. } => {
            op.bounded_cast_origin().map(|_| ()).ok_or_else(|| invalid_artifact(
                "bounded casting requires a supported immediate origin and ceiling",
            ))
        }
        Operation::GrantCastPermission { grant } => grant.validate(),
        Operation::ExileTopAndChooseForPlay { count, .. } => {
            if *count == 0 {
                return Err(invalid_artifact(
                    "exile-top chosen-play count must be positive",
                ));
            }
            Ok(())
        }
        Operation::ModifySelectionCharacteristics {
            predicate,
            target_player,
            until_controller_next_turn,
            remove_all_abilities,
            retain_types,
            retain_creature_subtypes,
            base_power,
            base_toughness,
            card_types,
            colors,
            subtypes,
            keywords,
            ..
        } => {
            predicate.validate()?;
            if target_player.is_some() || *until_controller_next_turn {
                let form_matches = if *until_controller_next_turn {
                    !*remove_all_abilities && *base_power == Some(1) && *base_toughness == Some(1)
                        && card_types.is_none() && colors.is_none() && subtypes.is_none()
                } else if subtypes.is_some() {
                    *remove_all_abilities && *base_power == Some(1) && *base_toughness == Some(1)
                        && card_types.is_none()
                        && colors.as_deref() == Some(&[ManaColor::Blue][..])
                        && subtypes.as_ref().is_some_and(|names| names.len() == 1 && names[0] == "frog")
                } else {
                    *remove_all_abilities && *base_power == Some(0) && *base_toughness == Some(2)
                        && card_types.is_none() && colors.is_none() && subtypes.is_none()
                };
                if *target_player != Some(0) || !form_matches
                    || !keywords.is_empty() || *retain_types || *retain_creature_subtypes
                    || predicate != &(ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: np_program_ir::artifacts::object_predicate::ControllerRelation::ContextController,
                        types_all: vec![CardType::Creature],
                        ..Default::default()
                    })
                {
                    return Err(invalid_artifact("invalid targeted creature selection form"));
                }
            }
            if base_power.is_some() != base_toughness.is_some() {
                return Err(invalid_artifact(
                    "ModifySelectionCharacteristics requires base_power and base_toughness together",
                ));
            }
            if let Some(types) = card_types {
                let mut seen = BTreeSet::new();
                if types.is_empty() || types.iter().any(|t| !seen.insert(*t)) {
                    return Err(invalid_artifact(
                        "ModifySelectionCharacteristics requires non-empty unique card_types",
                    ));
                }
            }
            if let Some(cols) = colors {
                let mut seen = BTreeSet::new();
                if cols.contains(&ManaColor::Colorless)
                    || cols.iter().any(|c| !seen.insert(*c))
                {
                    return Err(invalid_artifact(
                        "ModifySelectionCharacteristics requires unique non-colorless colors",
                    ));
                }
            }
            if let Some(subs) = subtypes {
                let mut seen = BTreeSet::new();
                for sub in subs {
                    if sub.is_empty()
                        || sub.trim() != sub
                        || *sub != sub.to_ascii_lowercase()
                        || !seen.insert(sub.as_str())
                    {
                        return Err(invalid_artifact(
                            "ModifySelectionCharacteristics requires non-empty unique lowercase subtypes",
                        ));
                    }
                }
            }
            if !np_program_mechanics::vocabulary::keywords_unique(keywords) {
                return Err(invalid_artifact(
                    "duplicate keyword in ModifySelectionCharacteristics",
                ));
            }
            Ok(())
        }
        Operation::ModifyTargetCharacteristics {
            target,
            until_controller_next_turn,
            persistent,
            retain_types,
            retain_creature_subtypes,
            remove_all_abilities,
            derived_base,
            base_power,
            base_toughness,
            card_types,
            colors,
            subtypes,
            keywords,
            ..
        } => {
            if *until_controller_next_turn && (*target != 0 || *persistent || !*retain_types
                || !*retain_creature_subtypes || *remove_all_abilities || !keywords.is_empty()
                || colors.is_some() || subtypes.is_some()
                || card_types.as_deref() != Some(&[CardType::Artifact, CardType::Creature][..])
                || !matches!(derived_base, Some(AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                    slot: 0, characteristic: np_program_ir::artifacts::quantity::PaidObjectCharacteristic::ManaValue
                }))))
            {
                return Err(invalid_artifact("invalid controller-turn target animation"));
            }
            if let Some(amount) = derived_base {
                use np_program_ir::artifacts::quantity::{
                    AmountArithmetic, ObjectRead, PaidObjectCharacteristic, QueryDomain,
                    QueryReduction,
                };
                amount.validate()?;
                let supported = match amount {
                    AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                        slot, characteristic: PaidObjectCharacteristic::ManaValue,
                    }) => slot == target,
                    AmountExpr::Adjusted { expr, arithmetic } => {
                        (matches!(expr.as_ref(), AmountExpr::Captured(BoundAmountRef::AnnouncedX))
                            && *arithmetic == (AmountArithmetic { offset: 1, ..Default::default() }))
                            || op.is_gate_count_land_animation()
                    }
                    AmountExpr::PublicQuery { quantity, read: ObjectRead::Current } => {
                        quantity.domain == QueryDomain::Battlefield
                            && quantity.reduction == QueryReduction::Count
                            && quantity.predicate == (ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                controller: np_program_ir::artifacts::object_predicate::ControllerRelation::ContextController,
                                types_all: vec![CardType::Enchantment],
                                ..Default::default()
                            })
                    }
                    _ => false,
                };
                if !supported || base_power.is_some() || base_toughness.is_some() {
                    return Err(invalid_artifact("unsupported or ambiguous derived target base"));
                }
            }
            let zero_power_only = *base_power == Some(0) && base_toughness.is_none()
                && *target == 0 && !*until_controller_next_turn && !*persistent
                && derived_base.is_none() && card_types.is_none() && colors.is_none()
                && subtypes.is_none() && keywords.is_empty() && !*retain_types
                && !*retain_creature_subtypes && !*remove_all_abilities;
            if base_power.is_some() != base_toughness.is_some() && !zero_power_only {
                return Err(invalid_artifact(
                    "ModifyTargetCharacteristics requires a paired base or zero power only",
                ));
            }
            if let Some(types) = card_types {
                let mut seen = BTreeSet::new();
                if types.is_empty() || types.iter().any(|t| !seen.insert(*t)) {
                    return Err(invalid_artifact(
                        "ModifyTargetCharacteristics requires non-empty unique card_types",
                    ));
                }
            }
            if let Some(cols) = colors {
                let mut seen = BTreeSet::new();
                if cols.contains(&ManaColor::Colorless)
                    || cols.iter().any(|c| !seen.insert(*c))
                {
                    return Err(invalid_artifact(
                        "ModifyTargetCharacteristics requires unique non-colorless colors",
                    ));
                }
            }
            if let Some(subs) = subtypes {
                let mut seen = BTreeSet::new();
                for sub in subs {
                    if sub.is_empty()
                        || sub.trim() != sub
                        || *sub != sub.to_ascii_lowercase()
                        || !seen.insert(sub.as_str())
                    {
                        return Err(invalid_artifact(
                            "ModifyTargetCharacteristics requires non-empty unique lowercase subtypes",
                        ));
                    }
                }
            }
            if !np_program_mechanics::vocabulary::keywords_unique(keywords) {
                return Err(invalid_artifact(
                    "duplicate keyword in ModifyTargetCharacteristics",
                ));
            }
            Ok(())
        }
        Operation::RecycleGraveyardsIntoLibraries { players, .. } => {
            players.validate()?;
            if matches!(op, Operation::RecycleGraveyardsIntoLibraries {
                placement: RecycleLibraryPlacement::ShuffleGainLifePerArrival, ..
            }) && !matches!(op, Operation::RecycleGraveyardsIntoLibraries {
                players: RecipientRef::Controller, include_hand: false, include_source: false,
                nonland_only: true, return_owned_commanders: false,
                placement: RecycleLibraryPlacement::ShuffleGainLifePerArrival,
            }) {
                return Err(invalid_artifact("arrival life requires the controller's nonland graveyard"));
            }
            let arrival_owner = matches!(op, Operation::RecycleGraveyardsIntoLibraries {
                players: RecipientRef::OccurrenceOwner,
                include_hand: false, include_source: false, nonland_only: false,
                return_owned_commanders: false, placement: RecycleLibraryPlacement::Shuffle,
            });
            if !is_player_recipient(players) && !arrival_owner {
                return Err(invalid_artifact(
                    "recycle graveyards recipient must be a player recipient or an exact arrival owner",
                ));
            }
            Ok(())
        }
        Operation::ReturnRandomGraveyardCards {
            count,
            subject,
            subtype,
            creature_to_battlefield,
        } => {
            match count {
                RandomGraveyardCount::Fixed(0) => {
                    return Err(invalid_artifact(
                        "return random graveyard cards requires count >= 1",
                    ));
                }
                RandomGraveyardCount::CastXEffectAmount { coefficient: 0 } => {
                    return Err(invalid_artifact(
                        "return random graveyard cards cast_x_effect_amount requires coefficient >= 1",
                    ));
                }
                _ => {}
            }
            if let Some(sub) = subtype
                && sub.trim().is_empty()
            {
                return Err(invalid_artifact(
                    "return random graveyard cards subtype must be non-empty",
                ));
            }
            if *creature_to_battlefield && *subject != RandomGraveyardSubject::Card {
                return Err(invalid_artifact(
                    "return random graveyard cards creature_to_battlefield requires subject=card",
                ));
            }
            Ok(())
        }
        Operation::GainClassLevel { level } => {
            if *level < 2 {
                return Err(invalid_artifact("gain class level requires level >= 2"));
            }
            Ok(())
        }
        Operation::Connive {
            card,
            player,
            count,
        } => {
            if *count == 0 {
                return Err(invalid_artifact("connive requires count >= 1"));
            }
            if *card == ConniveCardRef::EquippedCombatDealer
                && (*player != ConnivePlayerRef::SourceConniveController || *count != 1)
            {
                return Err(invalid_artifact("equipped connive uses its dealt amount and wearer controller"));
            }
            if let (
                ConniveCardRef::Target { slot: card_slot },
                ConnivePlayerRef::TargetCurrentController { slot: player_slot },
            ) = (card, player)
                && card_slot != player_slot
            {
                return Err(invalid_artifact(
                    "connive target card slot must match target_current_controller player slot",
                ));
            }
            Ok(())
        }
        Operation::SetTargetBasicLandType { target, duration, .. } => {
            if *target != 0 || !matches!(duration,
                Duration::UntilEndOfTurn | Duration::ZoneObject | Duration::UntilRecipientControllerUntap
                    | Duration::UntilSourceLeaves | Duration::UntilSourceBattlefieldExit)
            {
                return Err(invalid_artifact("invalid target basic land type duration or slot"));
            }
            Ok(())
        }
        Operation::ChooseBasicLandType { choices, .. } => {
            if choices
                .iter()
                .enumerate()
                .any(|(i, c)| choices[..i].contains(c))
            {
                return Err(invalid_artifact(
                    "choose_basic_land_type choices must be unique",
                ));
            }
            Ok(())
        }
        Operation::ChooseCreatureType { excluded, effect } => {
            if let Some(excluded) = excluded {
                if excluded.is_empty()
                    || excluded.trim() != excluded
                    || excluded.chars().count() > MAX_CREATURE_TYPE_LEN
                    || excluded.chars().any(char::is_control)
                {
                    return Err(invalid_artifact(
                        "excluded creature type must be nonempty, trimmed, bounded, and free of control characters",
                    ));
                }
                if !matches!(effect, CreatureTypeChoiceEffect::SetSubtypes { .. }) {
                    return Err(invalid_artifact(
                        "excluded creature type is only valid for set_subtypes",
                    ));
                }
            }
            match effect {
                CreatureTypeChoiceEffect::SetSubtypes { .. }
                | CreatureTypeChoiceEffect::Destroy { .. }
                | CreatureTypeChoiceEffect::ApnapGraveyardReturn => Ok(()),
                CreatureTypeChoiceEffect::TreasureForControlledCreatures { token } =>
                    if token.is_empty() { Err(invalid_artifact("chosen-type Treasure requires a token definition")) }
                    else { Ok(()) },
                CreatureTypeChoiceEffect::ModifyMatching {
                    power, toughness, ..
                } => {
                    if matches!(power, CreatureTypeAmount::CastX { coefficient: 0 })
                        || matches!(toughness, CreatureTypeAmount::CastX { coefficient: 0 })
                    {
                        return Err(invalid_artifact(
                            "choose_creature_type cast_x coefficient must be non-zero",
                        ));
                    }
                    Ok(())
                }
                CreatureTypeChoiceEffect::Result {
                    kind,
                    target_player,
                } => {
                    let needs_target_player =
                        *kind == ChosenCreatureTypeResult::TargetPlayerCreatureDrawAndLoss;
                    match (needs_target_player, target_player) {
                        (true, Some(player)) => {
                            player.validate()?;
                            if !is_player_recipient(player) || player.announced_slot().is_none()
                            {
                                return Err(invalid_artifact(
                                    "target_player_creature_draw_and_loss requires a targeted player recipient",
                                ));
                            }
                            Ok(())
                        }
                        (true, None) => Err(invalid_artifact(
                            "target_player_creature_draw_and_loss requires target_player",
                        )),
                        (false, Some(_)) => Err(invalid_artifact(
                            "target_player is only valid for target_player_creature_draw_and_loss",
                        )),
                        (false, None) => Ok(()),
                    }
                }
            }
        }
        Operation::AddCountersToAttached { target, amount, required_color, .. } => {
            if required_color.is_some()
                && (*target != SourceAttachmentRelation::EquippedObject
                    || *required_color == Some(ManaColor::Colorless))
            {
                return Err(invalid_artifact("colored counter placement requires a chromatic equipped creature"));
            }
            validate_positive_u32(*amount, "add_counters_to_attached amount must be positive")
                .map_err(invalid_artifact)
        }
        Operation::AddCountersToTargets {
            targets,
            count,
            up_to,
            announced_target_count,
            ..
        } => {
            if (!*announced_target_count && targets.is_empty()) || targets.len() > 6 {
                return Err(invalid_artifact(
                    "add_counters_to_targets requires 1 to 6 target slots unless announced_target_count is true",
                ));
            }
            for (index, slot) in targets.iter().enumerate() {
                if targets[..index].contains(slot) {
                    return Err(invalid_artifact(
                        "add_counters_to_targets cannot repeat a target slot",
                    ));
                }
            }
            if let MultiTargetCounterAmount::Fixed(n) = count {
                validate_positive_u32(*n, "add_counters_to_targets fixed count must be positive")
                    .map_err(invalid_artifact)?;
            }
            if let Some(limit) = up_to {
                if *limit == 0
                    || ((!targets.is_empty() || !*announced_target_count)
                        && *limit > targets.len() as u32)
                {
                    return Err(invalid_artifact(
                        "add_counters_to_targets up_to must be in 1..=targets.len()",
                    ));
                }
            }
            Ok(())
        }
        Operation::CounterContextStack { .. }
        | Operation::SuspectSourceAttachment
        | Operation::SuspectSource => Ok(()),
        Operation::ReturnGraveyardAuraAttached { minimum_mana_value } => {
            if *minimum_mana_value == 0 {
                return Err(invalid_artifact("graveyard Aura return requires a positive entry threshold"));
            }
            Ok(())
        }
        Operation::ReanimateAttachmentDeparture { graveyard_scope, timing, transformed } => {
            // Exactly the image of the four admitted source contracts.
            match (*graveyard_scope, *timing, *transformed) {
                (AttachmentReturnGraveyardScope::Controller, AttachmentReturnTiming::Immediate, false)
                | (AttachmentReturnGraveyardScope::Any, AttachmentReturnTiming::Immediate, _)
                | (AttachmentReturnGraveyardScope::Any, AttachmentReturnTiming::NextEndStep, false) => Ok(()),
                _ => Err(invalid_artifact("unsupported attachment departure tuple")),
            }
        }
        Operation::ClearSuspected { predicate } => {
            if let Some(pred) = predicate {
                pred.validate()?;
            }
            Ok(())
        }
        Operation::Endure { amount } => {
            validate_positive_amount_expr(amount, "endure amount must be positive")
        }
        Operation::ReanimateOwnCreatureWithRider { .. } => Ok(()),
        Operation::ReanimateTargetToOwner { target } => {
            if *target != 0 {
                return Err(invalid_artifact(
                    "owner reanimation must reference its only graveyard target",
                ));
            }
            Ok(())
        }
        Operation::ReanimateWithFollowup {
            entry_counter,
            followup,
            ..
        } => {
            if let Some(entry) = entry_counter {
                entry.validate()?;
            }
            followup.validate()
        }
        Operation::ReanimateControllerGraveyardTop { followup, .. } => {
            if let Some(followup) = followup {
                followup.validate()?;
            }
            Ok(())
        }
        Operation::ReanimateContextCardLki { entry_counter, .. } => {
            if let Some(entry) = entry_counter {
                entry.validate()?;
            }
            Ok(())
        }
        Operation::ReturnContextCardLkiToOwnerHand { .. } => Ok(()),
        Operation::ProhibitDamageGroupBlocking => Ok(()),
        Operation::AddTargetColorUntilEndOfTurn { target, color } => {
            if *target != 0 || *color == ManaColor::Colorless {
                return Err(invalid_artifact("color addition requires one permanent and a color"));
            }
            Ok(())
        }
        Operation::SetTargetZoneColor { target, colors } => {
            if *target != 0 || colors.len() > 1 || colors.contains(&ManaColor::Colorless) {
                return Err(invalid_artifact("invalid fixed zone-object color"));
            }
            Ok(())
        }
        Operation::GrantFlyingToAnnouncedAttackers => Ok(()),
        Operation::SetTargetGroupColorUntilEndOfTurn { color } => {
            validate_unique_colors(std::slice::from_ref(color))
        }
        Operation::UntapAndModifyAnnouncedCreatures { power, toughness } => {
            if (*power, *toughness) != (2, 2) {
                return Err(invalid_artifact("unsupported shared creature modifier"));
            }
            Ok(())
        }
        Operation::GrantTemporaryLandMana { .. } => Ok(()),
        Operation::GrantTemporaryBounceActivation { ability } =>
            np_program_mechanics::artifacts::temporary_activation::validate_bounce(ability),
        Operation::ModifyAnnouncedCreatures { modifier } => {
            if !modifier.is_valid() || !modifier.remove_keywords.is_empty()
                || !modifier.protection.is_empty() || !modifier.granted_abilities.is_empty()
            {
                return Err(invalid_artifact("announced modifier requires fixed stats or keyword grants"));
            }
            Ok(())
        }
        Operation::ModifyTargets {
            targets,
            modifier,
            up_to,
            condition,
        } => {
            if targets.is_empty() || targets.len() > 5 {
                return Err(invalid_artifact(
                    "modify_targets requires 1 to 5 target slots",
                ));
            }
            for (index, slot) in targets.iter().enumerate() {
                if targets[..index].contains(slot) {
                    return Err(invalid_artifact(
                        "modify_targets cannot repeat a target slot",
                    ));
                }
            }
            if !modifier.is_valid() {
                return Err(invalid_artifact("modify_targets modifier must be valid"));
            }
            if let Some(limit) = up_to {
                if *limit == 0 || *limit > targets.len() as u32 {
                    return Err(invalid_artifact(
                        "modify_targets up_to must be in 1..=targets.len()",
                    ));
                }
            }
            if let Some(predicate) = condition {
                predicate.validate()?;
            }
            Ok(())
        }
        Operation::ChooseAttackingTokenDestinations { source, amount, .. } => {
            match source {
                AttackingTokenSource::Fixed { token } => {
                    if token.is_empty() {
                        return Err(invalid_artifact(
                            "attacking token definition id must be non-empty",
                        ));
                    }
                }
                AttackingTokenSource::CopyOf { copy_exception, .. } => {
                    if let Some(exc) = copy_exception {
                        exc.validate()?;
                    }
                }
            }
            validate_positive_amount_expr(amount, "attacking token amount must be positive")
        }
        Operation::PutExiledCardInOwnerGraveyard { target: 0 } => Ok(()),
        Operation::PutExiledCardInOwnerGraveyard { .. } =>
            Err(invalid_artifact("exiled card move requires target zero")),
        Operation::MoveEventCardToOwnerZone {
            destination,
            position,
            ..
        } => match (destination, position) {
            (Zone::Hand | Zone::Exile | Zone::Graveyard, None) => Ok(()),
            (Zone::Library, Some(position)) => position.validate().map_err(invalid_artifact),
            _ => Err(invalid_artifact(
                "event card owner-zone move requires hand/exile/graveyard without position or library with position",
            )),
        },
        Operation::GrantSetDeclarationRestriction {
            predicate,
            restriction,
        } => {
            validate_battlefield_predicate(predicate).map_err(invalid_artifact)?;
            restriction.validate(6)
        }
        Operation::DestroyAllWithFollowup { batch, scope, followup } => {
            batch.recipients.validate()?;
            validate_battlefield_predicate(scope).map_err(invalid_artifact)?;
            followup.validate()
        }
        Operation::CreateEmblem(spec) => spec.validate(),
        Operation::DamageWithDeathExile { amount, .. } => validate_positive_amount_expr(
            amount,
            "damage-with-death-exile amount must be positive",
        ),
        Operation::CreaturePowerDamageBy { source, recipient, mode } => {
            if matches!(source, PowerDamageParticipantRef::Itself | PowerDamageParticipantRef::ControllerOfTarget { .. })
                || (matches!(recipient, PowerDamageParticipantRef::ControllerOfTarget { .. })
                    && !matches!((source, recipient, mode),
                        (PowerDamageParticipantRef::Target { slot: a },
                         PowerDamageParticipantRef::ControllerOfTarget { slot: b },
                         CreatureDamageMode::OneSided) if a == b))
                || (*recipient == PowerDamageParticipantRef::Itself
                    && (*source != PowerDamageParticipantRef::EachCreature
                        || *mode != CreatureDamageMode::OneSided))
            {
                return Err(invalid_artifact("invalid paired creature power damage"));
            }
            Ok(())
        }
        Operation::Station => Ok(()),
        Operation::Incubate {
            amount,
            repetitions,
        } => {
            validate_positive_amount_expr(amount, "incubate amount must be positive")?;
            validate_positive_u32(*repetitions, "incubate repetitions must be positive")
                .map_err(invalid_artifact)
        }
        Operation::Earthbend { amount, .. } => {
            validate_positive_amount_expr(amount, "earthbend amount must be positive")
        }
        Operation::CreateTokenThenCounters { token, amount } => {
            if !token.validate_for_pack(6) {
                return Err(invalid_artifact(
                    "create_token_then_counters token definition failed v6 validation",
                ));
            }
            validate_positive_amount_expr(
                amount,
                "create_token_then_counters counter amount must be positive",
            )
        }
        Operation::ChooseDamageSource {
            prompt,
            source_predicate,
            outcome,
        } => {
            if prompt.trim().is_empty() {
                return Err(invalid_artifact(
                    "choose_damage_source prompt must be non-empty",
                ));
            }
            source_predicate.validate()?;
            outcome.validate()
        }
        Operation::RemoveChosenCounters { target, .. } => {
            if *target == 0 { Ok(()) } else { Err(invalid_artifact("chosen counter removal requires target zero")) }
        }
        Operation::RemoveAllSourceCounters { .. } => Ok(()),
        Operation::ClearSourceCountersThenUntap { minimum, .. } =>
            validate_positive_u32(*minimum, "source counter reset threshold must be positive")
                .map_err(invalid_artifact),
        Operation::RemoveAllTargetCounters { counter, .. } => {
            if matches!(counter, None | Some(CounterKind::MinusOneMinusOne)) {
                Ok(())
            } else {
                Err(invalid_artifact("unsupported targeted counter removal kind"))
            }
        }
        Operation::CreateTokenWithTemporaryHaste { token, count, cleanup } => {
            if token.is_empty() || !(1..=2).contains(count)
                || !matches!(cleanup, None | Some(TokenCleanup::SacrificeAtEndStep))
            {
                return Err(invalid_artifact("unsupported temporary haste token batch"));
            }
            Ok(())
        }
        Operation::RemoveCounters { count, .. } => {
            validate_positive_u32(*count, "remove_counters count must be positive")
                .map_err(invalid_artifact)
        }
        Operation::AddDoublePlusCountersAndGainLife { target } => {
            if *target != 0 {
                return Err(invalid_artifact("counter growth requires target slot zero"));
            }
            Ok(())
        }
        Operation::DoubleControllerCounters => Ok(()),
        Operation::IncrementTargetCounterKinds { target } => {
            if *target != 0 {
                return Err(invalid_artifact("counter-kind increment requires target zero"));
            }
            Ok(())
        }
        Operation::DoubleCountersOnTargets {
            targets,
            announced_target_count,
            ..
        } => {
            if !*announced_target_count && targets.is_empty() {
                return Err(invalid_artifact(
                    "double_counters_on_targets requires at least one target slot unless announced_target_count is true",
                ));
            }
            for (index, slot) in targets.iter().enumerate() {
                if targets[..index].contains(slot) {
                    return Err(invalid_artifact(
                        "double_counters_on_targets cannot repeat a target slot",
                    ));
                }
            }
            Ok(())
        }
        Operation::DestroyTargets {
            targets,
            announced_target_count,
            ..
        } => {
            if !*announced_target_count && targets.is_empty() {
                return Err(invalid_artifact(
                    "destroy_targets requires at least one target slot unless announced_target_count is true",
                ));
            }
            for (index, slot) in targets.iter().enumerate() {
                if targets[..index].contains(slot) {
                    return Err(invalid_artifact(
                        "destroy_targets cannot repeat a target slot",
                    ));
                }
            }
            Ok(())
        }
        Operation::MoveCounters {
            from, to, count, ..
        } => {
            if from == to {
                return Err(invalid_artifact(
                    "move_counters requires distinct source and destination",
                ));
            }
            if let Some(n) = count {
                validate_positive_u32(*n, "move_counters count must be positive")
                    .map_err(invalid_artifact)?;
            }
            Ok(())
        }
        Operation::DestroySource | Operation::GoadAttackTargets | Operation::DestroyBlockingPair | Operation::DestroyEventObject { .. } => Ok(()),
        Operation::CopyUntilEndOfTurn { scope, .. } => scope.validate(),
        Operation::GrantNextUncounterable { .. } => Ok(()),
        Operation::GrantCastBenefits { benefits } => validate_cast_benefits(benefits),
        Operation::GrantNextSpellCostReduction { grants } => {
            if grants.is_empty() {
                return Err(invalid_artifact(
                    "grant_next_spell_cost_reduction requires at least one grant",
                ));
            }
            for grant in grants {
                grant.validate()?;
            }
            Ok(())
        }
        Operation::ReflexiveTrigger {
            controller,
            target_schema_present,
            targets,
            target_groups,
            body,
            mechanic_ids,
            ..
        } => {
            controller.validate()?;
            if !is_player_recipient(controller) {
                return Err(invalid_artifact(
                    "reflexive_trigger controller must be a player recipient",
                ));
            }
            if !targets.is_empty() && !target_groups.is_empty() {
                return Err(invalid_artifact(
                    "reflexive_trigger cannot mix flat targets and target_groups",
                ));
            }
            if (!targets.is_empty() || !target_groups.is_empty()) && !*target_schema_present {
                return Err(invalid_artifact(
                    "reflexive_trigger with targets requires target_schema_present",
                ));
            }
            for requirement in targets {
                requirement.validate().map_err(invalid_artifact)?;
            }
            for (index, group) in target_groups.iter().enumerate() {
                if usize::from(group.id.0) != index {
                    return Err(invalid_artifact(
                        "reflexive_trigger target_groups IDs must follow authored order",
                    ));
                }
                group.validate().map_err(invalid_artifact)?;
            }
            if body.is_empty() {
                return Err(invalid_artifact(
                    "reflexive_trigger requires a non-empty body",
                ));
            }
            for op in body {
                validate_operation(&op)?;
            }
            let mut seen = BTreeSet::new();
            for id in mechanic_ids {
                if id.is_empty() || id.trim() != id {
                    return Err(invalid_artifact(
                        "reflexive_trigger mechanic_ids entries must be non-empty and trimmed",
                    ));
                }
                if !seen.insert(id.as_str()) {
                    return Err(invalid_artifact(
                        "reflexive_trigger mechanic_ids must be unique",
                    ));
                }
            }
            Ok(())
        }
        Operation::LoseTargetPlayer | Operation::LoseControllerAtGrantedEndStep => Ok(()),
        Operation::ExtraTurnWithEndStepLoss { ability_id } => {
            if ability_id.trim().is_empty() {
                return Err(invalid_artifact("extra turn loss lacks its delayed companion"));
            }
            Ok(())
        }
        Operation::LoseOnUnpaidUpkeep => Ok(()),
        Operation::WinOnAttackTotals => Ok(()),
        Operation::WinGame { recipient } => {
            recipient.validate()?;
            if !is_player_recipient(recipient) {
                return Err(invalid_artifact(
                    "win_game recipient must be a player recipient",
                ));
            }
            Ok(())
        }
        Operation::SetLifeTotal { recipient, value } => {
            recipient.validate()?;
            if *value == SetLifeTotalValue::ControlledCreatureTotalToughness
                && *recipient != RecipientRef::Controller
            {
                return Err(invalid_artifact("total creature toughness requires the controller"));
            }
            if !is_player_recipient(recipient) {
                return Err(invalid_artifact(
                    "set_life_total recipient must be a player recipient",
                ));
            }
            Ok(())
        }
        Operation::ExchangeLifeTotals { first, second } => {
            first.validate()?;
            second.validate()?;
            let single_player = |r: &RecipientRef| {
                matches!(r, RecipientRef::Controller | RecipientRef::AnnouncedTarget { .. })
            };
            if !single_player(first) || !single_player(second) {
                return Err(invalid_artifact(
                    "exchange_life_totals requires controller or announced player targets",
                ));
            }
            if first == second {
                return Err(invalid_artifact(
                    "exchange_life_totals requires two distinct participants",
                ));
            }
            Ok(())
        }
        Operation::ExchangeLifeAndSourceCharacteristic { recipient, .. } => {
            recipient.validate()?;
            if !matches!(
                recipient,
                RecipientRef::Controller | RecipientRef::AnnouncedTarget { .. }
            ) {
                return Err(invalid_artifact(
                    "exchange_life_and_source_characteristic requires controller or announced player target",
                ));
            }
            Ok(())
        }
        Operation::SwitchAnnouncedCreatureStats => Ok(()),
        Operation::SwitchPowerToughness { target, predicate } => {
            if target.is_some() && predicate.is_some() {
                return Err(invalid_artifact(
                    "switch_power_toughness cannot set both target and predicate",
                ));
            }
            if let Some(predicate) = predicate {
                validate_battlefield_predicate(predicate).map_err(invalid_artifact)?;
            }
            Ok(())
        }
        Operation::MultiplyStats {
            target,
            stat: _,
            factor,
            keywords,
        } => {
            if *factor < 2 {
                return Err(invalid_artifact(
                    "multiply_stats requires factor >= 2",
                ));
            }
            if !np_program_mechanics::vocabulary::keywords_unique(keywords) {
                return Err(invalid_artifact(
                    "duplicate keyword in multiply_stats",
                ));
            }
            match target {
                MultiplyStatsTarget::Predicate { predicate, .. } => {
                    validate_battlefield_predicate(predicate).map_err(invalid_artifact)?;
                }
                MultiplyStatsTarget::SourceAttachment { required_types, .. } => {
                    let mut seen = std::collections::BTreeSet::new();
                    for card_type in required_types {
                        if !seen.insert(*card_type) {
                            return Err(invalid_artifact(
                                "duplicate required_type in multiply_stats source_attachment",
                            ));
                        }
                    }
                }
                MultiplyStatsTarget::Source
                | MultiplyStatsTarget::Target { .. }
                | MultiplyStatsTarget::EventPermanent => {}
            }
            Ok(())
        }
        Operation::ModifyTargetThroughNextTurn { target, modifier } => {
            if target.is_some_and(|slot| slot != 0) || !modifier.is_valid()
                || !modifier.protection.is_empty() || !modifier.granted_abilities.is_empty()
            {
                return Err(invalid_artifact("invalid next-turn targeted modifier"));
            }
            Ok(())
        }
        Operation::ApplyCreatureModifierPlan { plan } => match plan {
            CreatureModifierPlan::ShrinkAndExileOnDeath { amount: 5 | 13 } => Ok(()),
            CreatureModifierPlan::ShrinkAndExileOnDeath { .. } =>
                Err(invalid_artifact("unsupported fixed stat-and-exile effect")),
            CreatureModifierPlan::GrowBySameNameInGraveyard { name }
                if !np_program_ir::artifacts::quantity::is_valid_card_name(name) =>
                Err(invalid_artifact("same-name creature modifier requires a valid card name")),
            _ => Ok(()),
        },
        Operation::ApplyCreatureCohortModifierPlan { .. } | Operation::ProtectCounteredPermanents => Ok(()),
        Operation::ModifySelectionThroughNextTurn { predicate, modifier } => {
            predicate.validate()?;
            if !modifier.is_valid() || !modifier.protection.is_empty() || !modifier.granted_abilities.is_empty() {
                return Err(invalid_artifact("invalid next-turn selection modifier"));
            }
            Ok(())
        }
        Operation::ModifyCreatureUntilControllerNextTurn { target, .. } => {
            if *target == 0 {
                Ok(())
            } else {
                Err(invalid_artifact("next-turn creature change requires target slot zero"))
            }
        }
        Operation::RequireBlockingThisCombat { .. } => Ok(()),
        Operation::NinjutsuEntry => Ok(()),
        Operation::BecomeBlocked { .. } => Ok(()),
        Operation::RemoveFromCombat { subject, untap_before, untap_after } => {
            if *subject == RemoveFromCombatSubject::AttackingSource && (!*untap_before || *untap_after) {
                return Err(invalid_artifact("the attacking source must untap before its removal"));
            }
            if *untap_after && (*untap_before || !matches!(subject, RemoveFromCombatSubject::Target { slot:0 })) {
                return Err(invalid_artifact("conflicting combat removal untap order or subject"));
            }
            Ok(())
        }
        Operation::ChooseGraveyardCardToZone { spec } => spec.validate(),
    }
}

pub fn is_cast_entry_graveyard_exchange(body: &[Operation]) -> bool {
    matches!(body, [Operation::SacrificeOtherBattlefieldCreatures, Operation::ReturnGraveyardCreaturesExceptSacrificed])
}

pub fn operation_requires_v6(op: &Operation) -> bool {
    if op.amount_operands().any(AmountExpr::requires_v6) {
        return true;
    }
    match op {
        Operation::ExtraTurnIfOpponentCastColor { .. }
        | Operation::UnpreventableDamage { .. }
        | Operation::ChooseChampionExile { .. }
        | Operation::EncodeCipher
        | Operation::CastEncodedCopy
        | Operation::SoulbondChoice
        | Operation::ModifyCreatureUntilControllerNextTurn { .. }
        | Operation::TargetPowerToOtherCreaturesAndOpponents { .. }
        | Operation::CreatureCohortDamageToControllers { .. }
        | Operation::FightWithEnchantedCreature { .. }
        | Operation::ModifyTargetThroughNextTurn { .. }
        | Operation::ModifySelectionThroughNextTurn { .. }
        | Operation::ApplyCreatureModifierPlan { .. }
        | Operation::ApplyCreatureCohortModifierPlan { .. }
        | Operation::ProtectCounteredPermanents
        | Operation::SetCreatureSubtypeSet { .. }
        | Operation::AddCountersAndCreatureSubtype { .. }
        | Operation::SetControllerCreatureBasesToHandSize
        | Operation::SetSourceCreatureSubtypeAndLoseKeyword { .. }
        | Operation::ModifyEquippedPowerByPaidX
        | Operation::UnearthSource
        | Operation::AllocatedDamage { .. }
        | Operation::DamageFromOccurrence { .. }
        | Operation::DamageFromBlockedAttacker { .. }
        | Operation::GoadedAttackerDamagesItsController
        | Operation::DamageAttackedPlayerOrPlaneswalker
        | Operation::EquippedAttackerDealsPowerToAttackedPlayerOrPlaneswalker
        | Operation::SuppressOccurrenceCombatDamage
        | Operation::DamageOpponentsByArrivalCount
        | Operation::ReflexiveOwnDeathPowerDamage { .. }
        | Operation::DrawIfAnotherCreatureDiedAttacking { .. }
        | Operation::RepeatCombatDamageToOtherOpponents
        | Operation::AttackerDamageEachOpponent { .. }
        | Operation::TappedCreatureDamageEachOpponent { .. }
        | Operation::DamageBlockCounterpart { .. }
        | Operation::DamageEntryObject { .. }
        | Operation::DamageEntrantWithDinosaurPower
        | Operation::DamageCombatParticipant { .. }
        | Operation::DamageSourceAttachment { .. }
        | Operation::DamageSourceAttachmentController { .. }
        | Operation::DamageToCommittedTarget { .. }
        | Operation::DamageToDamagedCreatureController { .. }
        | Operation::TargetedDamageWithLifeGain { .. }
        | Operation::TargetedDamageWithExcessLifeGain { .. }
        | Operation::TargetedDamageWithExcessPowerAndTrample { .. }
        | Operation::DamagePlayerAndCreatures { .. }
        | Operation::AnnouncedXCreatureCohortDamage { .. }
        | Operation::DoubleTargetPowerAnnouncedX
        | Operation::CreateTreasureForDamagedPlayersArtifacts { .. }
        | Operation::TargetedDamageWithExcessTreasure { .. }
        | Operation::DamageEachPlayerHalfLife
        | Operation::DamageByPlayerCount { .. }
        | Operation::LoseLifeByPlayerCount { .. }
        | Operation::DamageBatchWithFollowup { .. }
        | Operation::DamageToAmount { .. }
        | Operation::CounterUnlessPaid { .. }
        | Operation::CounterUnlessPaidAmount { .. }
        | Operation::UntapTarget { .. }
        | Operation::UntapSource
        | Operation::UntapTappedEntrant
        | Operation::UnattachSource
        | Operation::RegenerateSource
        | Operation::RegenerateControlledCreatures
        | Operation::GrantSelfDeclarationRestriction { .. }
        | Operation::ControllerHexproofUntilEndOfTurn
        | Operation::AdditionalLandPlay
        | Operation::AdditionalLandPlays { .. }
        | Operation::AddOneMana
        | Operation::MovePublicZoneSet { .. }
        | Operation::MovePublicZoneSetWithFollowup { .. }
        | Operation::ControlledAttachmentSet { .. }
        | Operation::CreateAttachedArmorToken { .. }
        | Operation::CreateAttachedRoleToken { .. }
        | Operation::CreateRoleOnSource { .. }
        | Operation::CreateTokenThenAttachSource { .. }
        | Operation::CreateTokenFightOpponents { .. }
        | Operation::CreateTokensFromD20 { .. }
        | Operation::DrawBySelfCombatD20 | Operation::GrantUnlimitedHandSizeForGame
        | Operation::CreateFoodByPaidToughness { .. }
        | Operation::CreateTokenCopyBatch { .. }
        | Operation::CreateTokenCopy { .. }
        | Operation::ChooseCardsApnap { .. }
        | Operation::ExileTopWithTypeRewards { .. }
        | Operation::TombChoice { .. }
        | Operation::CommittedSacrifice { .. }
        | Operation::OfferOptionalManaPayment { .. }
        | Operation::OfferFlexibleManaPayment { .. }
        | Operation::ReturnToHandTargets { .. }
        | Operation::ReturnElfCardAndGainPowerLife { .. }
        | Operation::ExileCreatureAndLoseToughnessLifeWithoutHuman { .. }
        | Operation::GainLifeForSliverDamageDealer
        | Operation::ReturnSpellToHand { .. }
        | Operation::ReturnOpponentSpellOrNonlandToHand
        | Operation::MoveSpellOrPermanent { .. }
        | Operation::ReanimateTargets { .. }
        | Operation::ReanimateTargetToOwner { .. }
        | Operation::ReanimateOwnCreatureWithRider { .. }
        | Operation::ReanimateWithForm { .. }
        | Operation::ReanimateObservedDeathWithForm { .. }
        | Operation::ReanimateOpposingGraveyardCohort
        | Operation::ModifyTargetSubtypes { .. }
        | Operation::ModifySourceSubtypes { .. }
        | Operation::ReturnLinkedExiled { .. }
        | Operation::SacrificeAllBattlefieldCreatures
        | Operation::SacrificeOtherBattlefieldCreatures
        | Operation::ReturnGraveyardCreaturesExceptSacrificed
        | Operation::ReturnLinkedExiledWithSubtypeCounter { .. }
        | Operation::ReturnDelayedLinkedCohort { .. }
        | Operation::ReturnLinkedWithFirstStrike
        | Operation::ReturnLinkedWithSubtypeDraw { .. }
        | Operation::FlipSourcePermanent
        | Operation::SolveCase
        | Operation::Transform { .. }
        | Operation::TransformSubtypeSet { .. }
        | Operation::MadnessCastChoice { .. }
        | Operation::Explore
        | Operation::RemoveChosenCounters { .. }
        | Operation::RemoveAllSourceCounters { .. }
        | Operation::ClearSourceCountersThenUntap { .. }
        | Operation::RemoveAllTargetCounters { .. }
        | Operation::CreateTokenWithTemporaryHaste { .. }
        | Operation::RemoveAllCounters { .. }
        | Operation::RemoveAllOpponentPlayerCounters
        | Operation::DrawAmount { .. }
        | Operation::DrawForSourceDeathCounter { .. }
        | Operation::LoseLifeForSourceDeathCounter { .. }
        | Operation::ReceivedCombatLife { .. }
        | Operation::DrawForAmount { .. }
        | Operation::DrawByPublicCount { .. }
        | Operation::OfferSeatDraw { .. }
        | Operation::DrawEachPlayer { .. }
        | Operation::DrawRevealDiscardNonland
        | Operation::DrawForAttackAvoidingController
        | Operation::DrawFromResult { .. }
        | Operation::DrawEachPlayerAmount { .. }
        | Operation::DrawControllerAndOpponents { .. }
        | Operation::ModifySelectionDynamic { .. }
        | Operation::ModifySelectionAsymmetric { .. }
        | Operation::SacrificeSource
        | Operation::SacrificeSourceByCurrentController
        | Operation::SacrificeSourceUnlessCastWith { .. }
        | Operation::SacrificeSourceUnlessEscaped
        | Operation::SacrificeSourceAtAttackerCounterThreshold { .. }
        | Operation::SacrificeSourceForLandSearch { .. }
        | Operation::SacrificeSourceForTokens { .. }
        | Operation::ReturnSourceToHand
        | Operation::ModifyBoundAttacker { .. }
        | Operation::ModifyBlockedAttacker { .. }
        | Operation::ModifyBlockCounterpart { .. }
        | Operation::GrantMenaceToAttackRecipientGroup
        | Operation::ModifyOtherDeclaredAttackers { .. }
        | Operation::ModifyOtherCreaturesAttackingOpponents { .. }
        | Operation::ModifyAttackersWithArtifactEntryBonus { .. }
        | Operation::ShareCombatKeywords { .. }
        | Operation::ModifySourcePerDistinctDefendingPlayer
        | Operation::ModifySourcePerExtraBlocker { .. }
        | Operation::OfferOptionalPayment { .. }
        | Operation::SetPublicTapState { .. }
        | Operation::TapTargetPlayerLandsAndEmptyMana { .. }
        | Operation::TapPublicSetAndProhibitUntap { .. }
        | Operation::TapSelectionWhileSourceRemainsTapped { .. }
        | Operation::ScheduleExtraCombat { .. }
        | Operation::PreventCombatDamageFromTargetPlayersCreatures
        | Operation::CreateDamagePreventionShield { .. }
        | Operation::CreateDamageRedirection { .. }
        | Operation::MoveToOwnerLibrary { .. }
        | Operation::PutGraveyardTargetsInLibrary { .. }
        | Operation::MoveSourceToOwnerZone { .. }
        | Operation::SiegeDefeatCast
        | Operation::MoveEnchantedCreature { .. }
        | Operation::LinkedExileSetup { .. }
        | Operation::ExileOwnGraveyardPermanentForPlay
        | Operation::ExileTargets { .. }
        | Operation::ExileSameGraveyardThenDrain
        | Operation::ExileGraveyardGroupWithLife { .. }
        | Operation::ExileGraveyardGroupForClue { .. }
        | Operation::ExileGraveyardGroupForCopies { .. }
        | Operation::ExileSourceWithAttacker
        | Operation::ExileBelowRevealedManaValue
        | Operation::ExileTargetUpToRevealedPower
        | Operation::AirbendTargets { .. }
        | Operation::Bolster { .. }
        | Operation::ChooseTurnMana { .. }
        | Operation::OfferManaForOpponentsIslands
        | Operation::BolsterArtifactTokenNames
        | Operation::BolsterTappedCreatures
        | Operation::ChooseMana { .. }
        | Operation::DiscardRandomAmount { .. }
        | Operation::ChooseManaAmount { .. }
        | Operation::DiscardHands { .. }
        | Operation::DiscardDrawUpTo { .. }
        | Operation::ShuffleHandThenDraw { .. }
        | Operation::DiscardHandsDrawGreatest
        | Operation::DiscardHandsThenDraw { .. }
        | Operation::OptionalWholeHandRedraw { .. }
        | Operation::SearchDepartedNameAcrossZones { .. }
        | Operation::SearchNamedLibraryOrGraveyard { .. }
        | Operation::SearchTargetNamedLibrary { .. }
        | Operation::ProhibitNextUntap { .. }
        | Operation::ProhibitControllerLandsNextUntap
        | Operation::ProhibitSourceUntapDuringActorsNextUntap
        | Operation::ProhibitUntapSnapshot { .. }
        | Operation::TapWhileSourceControlled { .. }
        | Operation::TapTargetWhileSourceRemainsTapped { .. }
        | Operation::TapTargetForManaValue
        | Operation::Exploit
        | Operation::TemptWithTheRing
        | Operation::VentureIntoDungeon | Operation::VentureIntoUndercity
        | Operation::TakeInitiative
        | Operation::AcquireMonarch { .. }
        | Operation::CumulativeUpkeepLife { .. }
        | Operation::CumulativeUpkeepAddMana { .. }
        | Operation::CumulativeUpkeepUnits { .. }
        | Operation::CumulativeUpkeepObjects { .. }
        | Operation::CumulativeUpkeep { .. }
        | Operation::CumulativeUpkeepHybrid { .. }
        | Operation::UntapControlledCreaturesOnAttack
        | Operation::ScheduleDelayedTrigger { .. }
        | Operation::CounterStackFollowup { .. }
        | Operation::PlacePlayerCounters { .. }
        | Operation::PlaceCountersOnTargetPlayerSet { .. }
        | Operation::PlaceCountersThenFollowup { .. }
        | Operation::PlaceCounterGroup { .. }
        | Operation::PlaceCounterGroups { .. }
        | Operation::PlaceScaledCountersOnThreeCreatures
        | Operation::PlaceCountersOnSet { .. }
        | Operation::CounterOtherCreaturesByToughness
        | Operation::CounterControlledCreaturesByPowerAboveBase
        | Operation::CounterCreaturesThatAttacked
        | Operation::CounterQualifiedAttackers
        | Operation::DoubleEnchantedPlusCounters
        | Operation::CounterEquippedCreatureBySubtype
        | Operation::CounterEnchantedPermanentByEntryX
        | Operation::CounterSourceByArrivalCount
        | Operation::DoubleCountersOnSet { .. }
        | Operation::AddCountersAmount { .. }
        | Operation::AddSourceCountersAmount { .. }
        | Operation::EntrantPower { .. }
        | Operation::AddEventPlusOneCounters { .. }
        | Operation::AddEventObjectCounters { .. }
        | Operation::PlacePlayerCountersAmount { .. }
        | Operation::PlaceCountersOnSetAmount { .. }
        | Operation::GrantZoneObjectKeyword { .. }
        | Operation::ProhibitRegenerationThisTurn { .. }
        | Operation::ModifyTargetDynamic { .. }
        | Operation::ModifySourceDynamic { .. }
        | Operation::ModifyBoundAttackerDynamic { .. }
        | Operation::ModifyCreatureWhileSourceTapped { .. }
        | Operation::ModifyCreatureSelectionWhileSourceTapped { .. }
        | Operation::SuppressSourceSelfPrevention { .. }
        | Operation::ModifyBoundEntryObject { .. }
        | Operation::GrantBoundEntrantHasteUntilNextTurn
        | Operation::ModifyBoundPowerCostPermanent { .. }
        | Operation::ModifyTurnedFaceUpCreature { .. }
        | Operation::ModifySourceCharacteristics { .. }
        | Operation::ModifySelectionCharacteristics { .. }
        | Operation::ModifyTargetCharacteristics { .. }
        | Operation::ModifySourceAttachment { .. }
        | Operation::UntapSourceAttachment { .. }
        | Operation::RegenerateSourceAttachment { .. }
        | Operation::GrantSourceAttachmentDeclarationRestriction { .. }
        | Operation::ReturnCounterlessDeathTapped
        | Operation::ReturnDeathArrivalTappedToOwner
        | Operation::ReanimateDeathArrivalAndAttachEquipment
        | Operation::ReturnControlledDeathWithFlyingCounter
        | Operation::ReanimateSmallGraveyardCreaturesThenCounter
        | Operation::ReanimateSourceUntapped
        | Operation::ReturnGraveyardAuraAttached { .. }
        | Operation::ReanimateSourceWithCounter { .. }
        | Operation::InspectHandAndAct { .. }
        | Operation::InspectTargetLibrary { .. }
        | Operation::Proliferate
        | Operation::ProliferateForCreatureArrivals
        | Operation::AdjustTargetCounterKinds | Operation::AdjustOneTargetCounter { .. }
        | Operation::ProliferateThenPhaseOut
        | Operation::TimeTravel
        | Operation::AdjustTimeCountersAcrossZones { .. }
        | Operation::AdjustTargetTimeCountersWithX { .. }
        | Operation::ChooseUntapLands { .. }
        | Operation::UntapControlledCreaturesAfterDungeon
        | Operation::GainControl { .. }
        | Operation::ExchangePermanentControl { .. }
        | Operation::RestoreCreatureControlToOwners
        | Operation::GiveOtherControlledPermanents
        | Operation::RestorePermanentControlToOwners
        | Operation::RestoreNontokenPermanentControlToOwners
        | Operation::ReanimateWithSubtypeEntryCounter { .. }
        | Operation::GainControlSet { .. }
        | Operation::GainControlAnnouncedCreatures
        | Operation::GainControlAnnouncedPermanents
        | Operation::GainLifeFromDestroyTargetSubtype { .. }
        | Operation::DamageNonbasicDestroyTargetController { .. }
        | Operation::GiveControl { .. }
        | Operation::AddMana { .. }
        | Operation::AddManaForEntryLandSubtype { .. }
        | Operation::ReanimateAfterMill | Operation::BounceForPowerCounters
        | Operation::ReanimateAttacking
        | Operation::OfferLifeToCounterCast { .. }
        | Operation::DrawOpponentHandSurplus
        | Operation::ChooseControlRecipient { .. }
        | Operation::DrawTargetOpponentHandSurplus
        | Operation::SpareBeforeDestruction { .. }
        | Operation::ChoosePublicObject { .. }
        | Operation::CollectiveSourceDamage { .. }
        | Operation::PublicLibraryPiles { .. }
        | Operation::ChooseOption { .. }
        | Operation::AddSourceTypesUntilEndOfTurn { .. }
        | Operation::ReanimateDepartedPermanent
        | Operation::DeathReturnWithCounter { .. }
        | Operation::Amass { .. }
        | Operation::Populate
        | Operation::PopulateWithHasteAndCleanup
        | Operation::CreatePromisedToken { .. }
        | Operation::InvestigateSequential { .. }
        | Operation::CreateAttackingOpponentToken { .. }
        | Operation::CreateDeclaredAttackerToken { .. }
        | Operation::CreateTokenIfCastSpellAllColors { .. }
        | Operation::CreateTokenBySourceCounterThreshold { .. }
        | Operation::CreateTokensForPlayerTotals { .. }
        | Operation::CreateTokensForDepartureCounters { .. }
        | Operation::Monstrosity { .. } | Operation::MonstrosityFromControlledCreatureCounters
        | Operation::Renown { .. }
        | Operation::SpellAscend
        | Operation::BecomeSaddled
        | Operation::LoseLifeForTargetSpellManaValue
        | Operation::ChangeSingleSpellTarget
        | Operation::RedirectStackTargetToSource { .. }
        | Operation::ChangeSingleStackTarget
        | Operation::ExileAnnouncedSpells
        | Operation::ExileOtherSpellsThenCounterAbilities
        | Operation::CounterOpponentsStackAbilities
        | Operation::ChooseNewStackTargets
        | Operation::CopyStackItem { .. }
        | Operation::PhaseOutTargets {}
        | Operation::PhaseOutControlledLands
        | Operation::UntapAndHoldCreaturesWithTimeCounters
        | Operation::PhaseOutTargetWhileSourceControlled
        | Operation::PhaseOutEquippedCreature
        | Operation::PhaseOutPermanent { .. }
        | Operation::Goad { .. }
        | Operation::GoadCreatures { .. }
        | Operation::Detain { .. }
        | Operation::DetainOpponentsNonlands { .. }
        | Operation::Suspect { .. }
        | Operation::ManifestTopWithCounters { .. }
        | Operation::ManifestDreadWithCounters { .. }
        | Operation::ManifestTop
        | Operation::ManifestTopTwo | Operation::ManifestHand | Operation::CloakTop | Operation::CloakTopFiveChooseTwo
        | Operation::ManifestDread
        | Operation::ManifestDreadAttachSource
        | Operation::ManifestForTargetController { .. }
        | Operation::ManifestTopAttachSourceAsAura
        | Operation::KinshipReveal { .. }
        | Operation::RevealColoredHandThenEffect { .. }
        | Operation::Discover { .. }
        | Operation::ReturnOwnCommanderToHand
        | Operation::DrawAndLoseLifeByOwnedCommanderManaValue
        | Operation::DistributeCounters { .. }
        | Operation::PlaceSourceDepartureCounters { .. }
        | Operation::OfferModularCounterTransfer { .. }
        | Operation::OfferGraftCounterMovement
        | Operation::ChooseMyriadTokenDestinations
        | Operation::EncoreTokens
        | Operation::Extort
        | Operation::RecycleGraveyardsIntoLibraries { .. }
        | Operation::ReturnRandomGraveyardCards { .. }
        | Operation::PrepareSource
        | Operation::PrepareTarget { .. }
        | Operation::GainClassLevel { .. }
        | Operation::Connive { .. }
        | Operation::ChooseCreatureType { .. }
        | Operation::ChooseBasicLandType { .. }
        | Operation::SetTargetBasicLandType { .. }
        | Operation::AddCountersToAttached { .. }
        | Operation::AddCountersToTargets { .. }
        | Operation::CounterContextStack { .. }
        | Operation::SuspectSourceAttachment
        | Operation::SuspectSource
        | Operation::ClearSuspected { .. }
        | Operation::Endure { .. }
        | Operation::ReanimateWithFollowup { .. }
        | Operation::ReanimateThenGainToughness
        | Operation::ReanimateControllerGraveyardTop { .. }
        | Operation::ReanimateContextCardLki { .. }
        | Operation::ReturnContextCardLkiToOwnerHand { .. }
        | Operation::ReanimateAttachmentDeparture { .. }
        | Operation::ModifyTargets { .. }
        | Operation::ModifyAnnouncedCreatures { .. }
        | Operation::GrantTemporaryLandMana { .. }
        | Operation::GrantTemporaryBounceActivation { .. }
        | Operation::ModifyControllerCreaturesThenUntap { .. }
        | Operation::ModifyControllerSubtypesThenUntap { .. }
        | Operation::AnimateSourceLand { .. }
        | Operation::AnimateAnnouncedLand { .. }
        | Operation::SetControlledCreatureBaseToX { .. }
        | Operation::ProhibitDamageGroupBlocking
        | Operation::ProhibitPreventionUntilEndOfTurn
        | Operation::ProhibitLifeGainUntilEndOfTurn { .. }
        | Operation::LockControllerLifeTotalUntilEndOfTurn
        | Operation::SetTargetGroupColorUntilEndOfTurn { .. }
        | Operation::GrantFlyingToAnnouncedAttackers
        | Operation::SetTargetZoneColor { .. }
        | Operation::AddTargetColorUntilEndOfTurn { .. }
        | Operation::ChooseAttackingTokenDestinations { .. }
        | Operation::ExileSourceAttachment { .. }
        | Operation::DestroySourceAttachment { .. }
        | Operation::TapSourceAttachment { .. }
        | Operation::TapEventObject { .. }
        | Operation::ProhibitNextUntapEventObject { .. }
        | Operation::PhaseOutSource
        | Operation::ApplyDelayedReferredObject { .. }
        | Operation::MoveEventCardToOwnerZone { .. }
        | Operation::PutExiledCardInOwnerGraveyard { .. }
        | Operation::ExileDeathArrivals
        | Operation::Haunt { .. }
        | Operation::ExileDeathForReflexive { .. }
        | Operation::ExileDistinctControllerTargets
        | Operation::ReturnDistinctOpponentPermanentsToHand
        | Operation::ExileDeathArrivalsThenReturnTargetToHand { .. }
        | Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { .. }
        | Operation::ReanimateGraveyardTargetsWithSelfDamage
        | Operation::ExileDiscardedCardForPlay { .. }
        | Operation::CastTargetedGraveyardSpell { .. }
        | Operation::CastFromTopLibrary { .. }
        | Operation::DungeonRunestoneCaverns
        | Operation::DungeonMadWizardLair
        | Operation::DungeonThroneOfTheDeadThree
        | Operation::BoundedHandCast { .. }
        | Operation::ExileTopAndChooseForPlay { .. }
        | Operation::GrantCastPermission { .. }
        | Operation::GrantSetDeclarationRestriction { .. }
        | Operation::DestroyAllWithFollowup { .. }
        | Operation::AttachTargetEquipment { .. }
        | Operation::AttachTargetAuraOrEquipment
        | Operation::AttachSourceAura
        | Operation::AttachTargetToEntry { .. }
        | Operation::AttachSourceToEntry
        | Operation::AttachEntryToTarget { .. }
        | Operation::DamageWithDeathExile { .. }
        | Operation::CreaturePowerDamageBy { .. }
        | Operation::Station
        | Operation::Incubate { .. }
        | Operation::Earthbend { .. }
        | Operation::CreateTokenThenCounters { .. }
        | Operation::ChooseDamageSource { .. }
        | Operation::RemoveCounters { .. }
        | Operation::AddDoublePlusCountersAndGainLife { .. }
        | Operation::DoubleControllerCounters
        | Operation::IncrementTargetCounterKinds { .. }
        | Operation::DoubleCountersOnTargets { .. }
        | Operation::DestroyByManaValue { .. }
        | Operation::DestroyCreatureIf { .. }
        | Operation::DestroyAttachedSet { .. }
        | Operation::ApplyCreatureClause { .. }
        | Operation::PlaceCounterKindsOnAnnouncedGroups { .. }
        | Operation::UntapAndModifyAnnouncedCreatures { .. }
        | Operation::SetAnnouncedTargetsTapped { .. }
        | Operation::TapAnnouncedPermanentsOfTargetPlayer
        | Operation::DestroyForControllerTokens { .. }
        | Operation::ReturnAnnouncedGraveyardTargetsToHand
        | Operation::MoveAnnouncedTargets { .. }
        | Operation::DestroyTargets { .. }
        | Operation::MoveCounters { .. }
        | Operation::DestroySource
        | Operation::GoadAttackTargets
        | Operation::DestroyBlockingPair
        | Operation::DestroyEventObject { .. }
        | Operation::CopyUntilEndOfTurn { .. }
        | Operation::GrantNextUncounterable { .. }
        | Operation::GrantNextSpellCostReduction { .. }
        | Operation::GrantCastBenefits { .. }
        | Operation::ReflexiveTrigger { .. }
        | Operation::LoseOnUnpaidUpkeep
        | Operation::LoseTargetPlayer
        | Operation::LoseControllerAtGrantedEndStep
        | Operation::ExtraTurnWithEndStepLoss { .. }
        | Operation::WinGame { .. }
        | Operation::WinOnAttackTotals
        | Operation::SetLifeTotal { .. }
        | Operation::ExchangeLifeTotals { .. }
        | Operation::ExchangeLifeAndSourceCharacteristic { .. }
        | Operation::SwitchAnnouncedCreatureStats
        | Operation::SwitchPowerToughness { .. }
        | Operation::MultiplyStats { .. }
        | Operation::RequireBlockingThisCombat { .. }
        | Operation::NinjutsuEntry
        | Operation::BecomeBlocked { .. }
        | Operation::RemoveFromCombat { .. }
        | Operation::ChooseGraveyardCardToZone { .. }
        | Operation::CreateTokenDynamicPT { .. } => true,
        Operation::CreateEmblem(spec) => spec.requires_v6(),
        Operation::CreateToken {
            recipient,
            tapped,
            attacking,
            cleanup,
            ..
        }
        | Operation::CreateTokenAmount {
            recipient,
            tapped,
            attacking,
            cleanup,
            ..
        } => {
            (TokenCreationOptions {
                tapped: *tapped,
                attacking: *attacking,
                cleanup: *cleanup,
            })
            .requires_v6()
                || recipient.as_ref().is_some_and(RecipientRef::requires_v6)
        }
        Operation::CounterAbilityAndDestroySource
        | Operation::CounterSpellIfColor { .. }
        | Operation::CounterSpellIf { .. } => true,
        Operation::CounterStackTarget { destination, .. } => {
            *destination != CounterTargetDestination::Graveyard
        }
        Operation::AddCounters { kind, .. } | Operation::AddSourceCounters { kind, .. } => {
            np_program_ir::artifacts::quantity::counter_requires_v6(*kind)
        }
        Operation::Reanimate {
            entry_counter: Some(entry),
            ..
        } => np_program_ir::artifacts::quantity::counter_requires_v6(entry.kind),
        Operation::DamageTo { recipient, .. }
        | Operation::DrawFor { recipient, .. }
        | Operation::GainLifeAmount { recipient, .. }
        | Operation::RevealLibraryTopFor { recipient }
        | Operation::ExtraTurn { recipient }
        | Operation::SkipNextTurn { recipient } => recipient.requires_v6(),
        Operation::ScheduleTurnSkip { .. } => true,
        Operation::DamageBatch { batch } => batch.recipients.iter().any(RecipientRef::requires_v6),
        Operation::DestructionBatch { batch } => batch.recipients.requires_v6(),
        Operation::LifeBatch { batch } => {
            matches!(
                batch.losers,
                RecipientRef::Controller
                    | RecipientRef::AnnouncedTarget { .. }
                    | RecipientRef::TargetController { .. }
            ) || batch.losers.requires_v6()
                || match &batch.gain {
                    CompanionGain::None => false,
                    CompanionGain::Simultaneous { recipient, .. }
                    | CompanionGain::CommittedLoss { recipient } => recipient.requires_v6(),
                }
        }
        Operation::SelectFromHand { instruction } => {
            matches!(instruction, HandSelection::PutLandTapped) || instruction.requires_v6()
        }
        Operation::Library { instruction } => instruction.clone().requires_v6(),
        Operation::EntryXTokenCohort { .. } | Operation::AnnouncedXTokenThreshold { .. } => true,
        Operation::Sequence { body } => body.iter().any(operation_requires_v6),
        Operation::Conditional {
            condition,
            then_body,
            else_body,
        } => {
            condition.requires_v6()
                || then_body.iter().chain(else_body).any(operation_requires_v6)
        }
        Operation::OptionalControlled { optional } => {
            optional.has_controller_trigger_body()
                || matches!(optional.actor, RecipientRef::TargetController { .. })
                || optional.actor.requires_v6()
                || optional.body.iter().any(operation_requires_v6)
        }
        Operation::ModifyTarget {
            modifier,
            condition,
            ..
        } => {
            modifier.keywords.iter().copied().any(Keyword::requires_v6)
                || condition.as_ref().is_some_and(ObjectPredicate::requires_v6)
        }
        Operation::ModifySource { modifier } => {
            modifier.keywords.iter().copied().any(Keyword::requires_v6)
        }
        Operation::ModifySelection {
            predicate,
            modifier,
        } => {
            predicate.requires_v6()
                || modifier.keywords.iter().copied().any(Keyword::requires_v6)
        }
        Operation::ModifyTargetBoundSelection {
            selector,
            modifier,
            ..
        } => {
            let predicate = match selector {
                TargetBoundSelection::SameNameAsTarget { predicate, .. }
                | TargetBoundSelection::ControlledByTargetPlayer { predicate, .. } => predicate,
            };
            predicate.requires_v6()
                || modifier.keywords.iter().copied().any(Keyword::requires_v6)
        }
        _ => false,
    }
}
/// Inspect the versioned instruction envelope before executable use.
pub fn operation_requires_v4(op: &Operation) -> bool {
    let has_new_operand = match op {
        Operation::Sequence { .. }
        | Operation::Conditional { .. }
        | Operation::Library { .. }
        | Operation::SelectFromHand { .. }
        | Operation::ShuffleTargetIntoOwnerLibrary { .. }
        | Operation::RevealLibraryTopFor { .. }
        | Operation::ExtraTurn { .. }
        | Operation::SkipNextTurn { .. }
        | Operation::ScheduleTurnSkip { .. }
        | Operation::GainLifeAmount { .. }
        | Operation::Reanimate { .. }
        | Operation::TapTarget { .. }
        | Operation::TapTargetWhileSourceRemainsTapped { .. }
        | Operation::TapTargetForManaValue
        | Operation::CreaturePowerDamage { .. } => true,
        Operation::OptionalControlled { optional } => {
            optional.body.first().and_then(Operation::target_slot).is_some()
        }
        Operation::DamageTo {
            recipient: RecipientRef::Controller,
            ..
        } => true,
        Operation::ModifyTarget {
            modifier,
            condition,
            ..
        } => {
            modifier.keywords.contains(&Keyword::Shroud)
                || condition.as_ref().is_some_and(ObjectPredicate::requires_v4)
        }
        Operation::ModifySource { modifier } => modifier.keywords.contains(&Keyword::Shroud),
        Operation::ModifySelection {
            predicate,
            modifier,
        } => predicate.requires_v4() || modifier.keywords.contains(&Keyword::Shroud),
        Operation::ModifyTargetBoundSelection {
            selector,
            modifier,
            ..
        } => {
            let predicate = match selector {
                TargetBoundSelection::SameNameAsTarget { predicate, .. }
                | TargetBoundSelection::ControlledByTargetPlayer { predicate, .. } => predicate,
            };
            predicate.requires_v4() || modifier.keywords.contains(&Keyword::Shroud)
        }
        Operation::DamageBatch { batch } => batch.recipients.iter().any(requires_v4_recipient),
        Operation::DestructionBatch { batch } => requires_v4_recipient(&batch.recipients),
        _ => false,
    };
    has_new_operand
        || op.amount_operands().any(|amount| {
            amount.requires_v4()
                || matches!(amount, AmountExpr::Captured(BoundAmountRef::AnnouncedX))
        })
}

pub fn operation_requires_v5(op: &Operation) -> bool {
    match op {
        Operation::DrawFor { .. }
        | Operation::SelectFromHand { .. }
        | Operation::ShuffleTargetIntoOwnerLibrary { .. }
        | Operation::RevealLibraryTopFor { .. }
        | Operation::ExtraTurn { .. }
        | Operation::Echo { .. }
        | Operation::Regenerate { .. }
        | Operation::ReanimateSourceTapped
        | Operation::UnearthSource
        | Operation::GrantDeclarationRestriction { .. }
        | Operation::CreateTokenAttackThisCombat { .. } => true,
        Operation::Library { instruction } => matches!(
            instruction,
            LibraryInstruction::Selection { .. }
                | LibraryInstruction::Shuffle
                | LibraryInstruction::PlayAttackerTopWhileExiled
                | LibraryInstruction::PlayOpponentsTopWhileExiled
                | LibraryInstruction::PlayOpponentTopThisTurn
                | LibraryInstruction::PlayOpponentTopThreeNextOwnTurn
                | LibraryInstruction::ShuffleTargetPlayer
                | LibraryInstruction::ExileTopAndPermit { .. }
                | LibraryInstruction::ExileAmountAndPermit { .. }
                | LibraryInstruction::ExileTop { .. }
        ),
        Operation::OptionalControlled { optional } => !optional.has_legacy_closed_body(),
        Operation::Reanimate { entry_counter, .. } => entry_counter.is_some(),
        Operation::AddCounters { kind, .. } | Operation::AddSourceCounters { kind, .. } => {
            *kind == CounterKind::Page
        }
        _ => false,
    }
}

/// Validate structural invariants for a closed emblem catalog entry.
pub fn validate_emblem_definition(emblem: &EmblemDefinition) -> Result<(), Error> {
    validate_nonempty_id(&emblem.id, "emblem definition id must not be empty")?;
    validate_nonempty_id(
        &emblem.parent_card,
        "emblem definition parent_card must not be empty",
    )?;
    validate_nonempty_id(
        &emblem.parent_ability,
        "emblem definition parent_ability must not be empty",
    )?;
    validate_nonempty_id(
        &emblem.definition_sha256,
        "emblem definition_sha256 must not be empty",
    )?;
    validate_nonempty_id(&emblem.name, "emblem definition name must not be empty")?;
    if emblem.ability_ids.is_empty() {
        return Err(invalid_artifact(
            "emblem definition must reference at least one compiled ability",
        ));
    }
    for ability_id in &emblem.ability_ids {
        validate_nonempty_id(
            ability_id,
            "emblem definition ability_id must not be empty",
        )?;
    }
    if !emblem.abilities.is_empty() {
        let mut seen_ids = std::collections::HashSet::with_capacity(emblem.abilities.len());
        for ability in &emblem.abilities {
            validate_nonempty_id(
                &ability.id,
                "emblem definition embedded ability id must not be empty",
            )?;
            if !seen_ids.insert(ability.id.as_str()) {
                return Err(invalid_artifact(
                    "emblem definition contains duplicate embedded ability id",
                ));
            }
            for body in ability.all_instruction_bodies() {
                for op in body {
                    validate_operation(op)?;
                }
            }
            for target in ability.all_targets() {
                target.validate().map_err(invalid_artifact)?;
            }
            if let Some(cost) = &ability.costs {
                let checked = match &ability.kind {
                    AbilityKind::Activated { .. } => cost.validate_for_activation(),
                    _ => cost.validate(),
                };
                checked
                    .map_err(|err| Error::new(ErrorCode::InvalidArtifact, err.to_string()))?;
            }
        }
        for ability_id in &emblem.ability_ids {
            if !seen_ids.contains(ability_id.as_str()) {
                return Err(invalid_artifact(
                    "emblem definition ability_id must exist in embedded abilities",
                ));
            }
        }
    }
    Ok(())
}
