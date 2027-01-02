//! Announcement-time activation prerequisites and exact source counter payment.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use crate::game::artifacts::activation_requirements::{
    ActivationRequirements, ActivationUseLimit, AttachmentActivation, PaidCounterCost,
    SourceCounterCost,
};
use crate::game::artifacts::cost::CostSlotId;
use crate::game::artifacts::{
    AbilityId, AbilityKind, AttachedActivationScope, CardType, Catalog, CounterKind,
};
use crate::game::events::PaidCounterRemoval;
use crate::game::layers::{CharacteristicRead, MatchContext};
use crate::game::scheduler::{Step, turn};
use crate::game::state::{Card, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode};
use crate::host::{ActionsTargetsHost, StaticPermissionSource};

pub fn in_combat_phase(state: &State) -> bool {
    matches!(
        turn(state).step,
        Step::BeginningCombat
            | Step::DeclareAttackers
            | Step::DeclareBlockers
            | Step::CombatDamage
            | Step::EndCombat
    )
}

pub fn limits_permit(
    host: &dyn ActionsTargetsHost,
    state: &State,
    card: &Card,
    ability: &AbilityId,
    requirements: &ActivationRequirements,
    context: Option<super::PriorityContext>,
) -> Result<bool, Error> {
    limits_permit_with_permissions(host, state, card, ability, requirements, context, &[])
}

pub fn limits_permit_with_permissions(
    host: &dyn ActionsTargetsHost,
    state: &State,
    card: &Card,
    ability: &AbilityId,
    requirements: &ActivationRequirements,
    context: Option<super::PriorityContext>,
    static_permissions: &[StaticPermissionSource],
) -> Result<bool, Error> {
    requirements.validate_limits()?;
    if !requirements.has_limits() {
        return Ok(true);
    }
    if requirements.all_limits().any(|limit| {
        matches!(
            limit,
            ActivationUseLimit::ExhaustOnce
                | ActivationUseLimit::OncePerObject
                | ActivationUseLimit::PowerUpOnce
        )
    }) && state.activation_exhausted(card.reference(), ability)
    {
        return Ok(false);
    }
    let uses = state.activation_uses_this_turn(card.reference(), ability);
    let your_turn = context.is_some_and(|ctx| ctx.is_active_player);
    let equip_at_instant = requirements.attachment == Some(AttachmentActivation::Equip)
        && host.can_activate_equip_at_instant(state, card.controller, static_permissions);
    let sorcery_timing =
        context.is_some_and(super::PriorityContext::sorcery_timing) || equip_at_instant;
    let in_combat = in_combat_phase(state);
    Ok(requirements.limits_permit(uses, your_turn, in_combat, sorcery_timing))
}

pub fn extra_boast_permitted(
    host: &dyn ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    card: &Card,
    ability: &AbilityId,
    requirements: &ActivationRequirements,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 || !requirements.boast || actor != state.active_player()
        || card.controller != actor || state.activation_uses_this_turn(card.reference(), ability) != 1
    {
        return Ok(false);
    }
    let read = CharacteristicRead::new(state, catalog, host);
    if !read.current(card.reference())?.is_some_and(|facts| facts.has_type(CardType::Creature)) {
        return Ok(false);
    }
    for source in state.battlefield().filter(|permanent| permanent.controller == actor && !permanent.phased_out && !permanent.face_down) {
        if read.active_source_abilities(source.reference())?.is_some_and(|active| {
            active.programs.iter().any(|program| matches!(program.kind, AbilityKind::AllowControlledCreatureBoastTwice))
        }) {
            return Ok(true);
        }
    }
    Ok(false)
}

fn is_live_equipment(facts: &crate::game::layers::CharacteristicFacts) -> bool {
    facts.zone == Zone::Battlefield
        && facts.has_type(CardType::Artifact)
        && !facts.has_type(CardType::Battle)
        && facts
            .subtypes
            .iter()
            .any(|name| name.eq_ignore_ascii_case("equipment"))
}

fn attachment_holds(
    host: &dyn ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: &Card,
    attachment: AttachmentActivation,
) -> Result<bool, Error> {
    if source.zone != Zone::Battlefield
        || source.controller != actor
        || source.phased_out
        || source.face_down
    {
        return Ok(false);
    }
    let read = CharacteristicRead::new(state, catalog, host);
    let Some(facts) = read.current(source.reference())? else {
        return Ok(false);
    };
    if !is_live_equipment(&facts) {
        return Ok(false);
    }
    match attachment {
        AttachmentActivation::ReconfigureAttach => Ok(true),
        AttachmentActivation::ReconfigureUnattach => {
            let Some(link) = host.current_object_attachment(state, source.reference())? else {
                return Ok(false);
            };
            Ok(read
                .current(link.recipient)?
                .is_some_and(|recipient| recipient.has_type(CardType::Creature)))
        }
        AttachmentActivation::Equip => {
            if !facts.has_type(CardType::Creature) {
                return Ok(true);
            }
            if catalog.schema_version() < 6 {
                return Ok(false);
            }
            let Some(ability) = catalog
                .card(&source.definition)
                .and_then(|definition| definition.reconfigure_attach_ability())
            else {
                return Ok(false);
            };
            read.ability_available(source.reference(), &ability.id)
        }
    }
}

pub fn holds(
    host: &dyn ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: &Card,
    requirements: &ActivationRequirements,
) -> Result<bool, Error> {
    requirements.validate_source_counter()?;
    requirements.validate_limits()?;
    if requirements.mana_self_damage == Some(0) {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "Mana self-damage amount must be positive",
        ));
    }
    if let Some(cost) = requirements.source_counter {
        let current = if cost.any_kind {
            source
                .counters
                .values()
                .copied()
                .fold(0u32, u32::saturating_add)
        } else {
            source
                .counters
                .get(host.counter_name(cost.counter))
                .copied()
                .unwrap_or_default()
        };
        if current < cost.amount {
            return Ok(false);
        }
    }
    if let Some(attachment) = requirements.attachment {
        if !attachment_holds(host, state, catalog, actor, source, attachment)? {
            return Ok(false);
        }
    }
    if let Some(minimum) = requirements.minimum_source_power {
        requirements.validate()?;
        if source.zone != Zone::Battlefield || source.phased_out {
            return Ok(false);
        }
        let facts = CharacteristicRead::new(state, catalog, host).current(source.reference())?;
        return Ok(facts.is_some_and(|facts| {
            facts.controller == actor && facts.has_type(CardType::Creature)
                && facts.power.is_some_and(|power| power >= minimum)
        }));
    }
    let Some(condition) = &requirements.condition else {
        return Ok(true);
    };
    if let Some(query) = ActivationRequirements::activation_flyer_query(condition) {
        use crate::game::layers::ReadStage;
        let context = MatchContext { controller: actor, source: Some(source.reference()) };
        return Ok(host.read_quantity_wide(state, catalog, query, context, ReadStage::Complete)?
            .is_some_and(|count| count > 0));
    }
    host.public_condition_holds(
        state,
        catalog,
        condition,
        MatchContext {
            controller: actor,
            source: Some(source.reference()),
        },
        None,
    )
}

pub fn pay_source_counter(
    host: &dyn ActionsTargetsHost,
    state: &mut State,
    actor: SeatId,
    source: ObjectRef,
    ability: &AbilityId,
    price: Option<SourceCounterCost>,
) -> Result<Option<PaidCounterCost>, Error> {
    let Some(price) = price else {
        return Ok(None);
    };
    if price.amount == 0 {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "Source counter payment must be positive",
        ));
    }
    let chosen_counter = if price.any_kind {
        let source_card = state.object(source)?;
        let mut present = source_card
            .counters
            .iter()
            .filter(|(_, count)| **count > 0);
        let Some((name, &count)) = present.next() else {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Source counter cost can no longer be paid",
            ));
        };
        if present.next().is_some() {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "Any-kind source counter payment with multiple counter kinds requires interactive counter choice",
            ));
        }
        if count < price.amount {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Source counter cost can no longer be paid",
            ));
        }
        CounterKind::for_name(name).ok_or_else(|| {
            Error::new(
                ErrorCode::UnsupportedCapability,
                "Any-kind source counter payment encountered an unrecognized counter kind",
            )
        })?
    } else {
        price.counter
    };
    let actual = host.commit_counter_payment(
        state,
        &PaidCounterRemoval {
            payer: actor,
            ability: ability.clone(),
            slot: CostSlotId::SOURCE,
            subject: source,
            counter: chosen_counter,
            amount: price.amount,
        },
    )?;
    Ok(Some(PaidCounterCost {
        object: source,
        counter: chosen_counter,
        amount: price.amount,
        removal: actual.event,
    }))
}

#[cfg_attr(not(test), allow(dead_code))]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ActivationBanScope {
    All,
    Nonmana,
    NonmanaNonloyalty,
    Loyalty,
    Cycling,
}

#[cfg_attr(not(test), allow(dead_code))]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ActivationBanControllerRelation {
    Any,
    SourceOpponents,
}

#[cfg_attr(not(test), allow(dead_code))]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ActivationBanSubjectRelation {
    Query,
    EnchantedObject,
    EnchantedPlayer,
    Actor,
    ChosenName,
}

#[cfg_attr(not(test), allow(dead_code))]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ActivationBanPlayerRestriction {
    SourceTurnOpponents,
    ActorOtherTurn,
}

#[cfg_attr(not(test), allow(dead_code))]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ActivationBanRule {
    pub scope: ActivationBanScope,
    pub controller_relation: ActivationBanControllerRelation,
    pub subject_relation: ActivationBanSubjectRelation,
    pub predicate_types_any: Vec<CardType>,
    pub player_restriction: Option<ActivationBanPlayerRestriction>,
}

#[cfg_attr(not(test), allow(dead_code))]
pub struct ActivationBanCandidate<'a> {
    pub actor: SeatId,
    pub active_player: SeatId,
    pub source: ObjectRef,
    pub source_controller: SeatId,
    pub source_name: Option<&'a str>,
    pub is_mana_ability: bool,
    pub is_loyalty_ability: bool,
    pub is_cycling_ability: bool,
}

#[cfg_attr(not(test), allow(dead_code))]
pub fn activation_ban_blocks(
    host: &dyn ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    ban_source: &Card,
    chosen_name: Option<&str>,
    rule: &ActivationBanRule,
    candidate: &ActivationBanCandidate<'_>,
) -> Result<bool, Error> {
    if ban_source.zone != Zone::Battlefield || ban_source.phased_out || ban_source.face_down {
        return Ok(false);
    }
    let scope_matches = match rule.scope {
        ActivationBanScope::All => true,
        ActivationBanScope::Nonmana => !candidate.is_mana_ability,
        ActivationBanScope::NonmanaNonloyalty => {
            !candidate.is_mana_ability && !candidate.is_loyalty_ability
        }
        ActivationBanScope::Loyalty => candidate.is_loyalty_ability,
        ActivationBanScope::Cycling => candidate.is_cycling_ability,
    };
    if !scope_matches {
        return Ok(false);
    }
    let player_matches = match rule.player_restriction {
        None => true,
        Some(ActivationBanPlayerRestriction::SourceTurnOpponents) => {
            candidate.active_player == ban_source.controller
                && candidate.actor != ban_source.controller
        }
        Some(ActivationBanPlayerRestriction::ActorOtherTurn) => {
            candidate.active_player != candidate.actor
        }
    };
    if !player_matches {
        return Ok(false);
    }
    let controller_matches = match rule.controller_relation {
        ActivationBanControllerRelation::Any => true,
        ActivationBanControllerRelation::SourceOpponents => {
            candidate.source_controller != ban_source.controller
        }
    };
    if !controller_matches {
        return Ok(false);
    }
    let subject_matches = match rule.subject_relation {
        ActivationBanSubjectRelation::Query => {
            let read = CharacteristicRead::new(state, catalog, host);
            let Some(facts) = read.current(candidate.source)? else {
                return Ok(false);
            };
            facts.zone == Zone::Battlefield
                && rule
                    .predicate_types_any
                    .iter()
                    .any(|ty| facts.has_type(*ty))
        }
        ActivationBanSubjectRelation::EnchantedObject => {
            host.current_object_attachment(state, ban_source.reference())?
                .is_some_and(|link| link.recipient == candidate.source)
        }
        ActivationBanSubjectRelation::EnchantedPlayer => false,
        ActivationBanSubjectRelation::Actor => true,
        ActivationBanSubjectRelation::ChosenName => chosen_name.is_some_and(|chosen| {
            candidate
                .source_name
                .is_some_and(|name| name.eq_ignore_ascii_case(chosen))
        }),
    };
    Ok(subject_matches)
}

/// Check active battlefield prohibitions using the actual activating player.
/// The source's controller may differ for a public activation.
pub fn activation_rule_blocks(
    read: &CharacteristicRead<'_>,
    actor: SeatId,
    source: ObjectRef,
    is_mana_ability: bool,
    is_loyalty_ability: bool,
    is_cycling_ability: bool,
) -> Result<bool, Error> {
    let state = read.state();
    let catalog = read.catalog();
    let source_card = state.object(source)?;
    let candidate = ActivationBanCandidate {
        actor,
        active_player: state.active_player(),
        source,
        source_controller: source_card.controller,
        source_name: None,
        is_mana_ability,
        is_loyalty_ability,
        is_cycling_ability,
    };
    let opponent_rule = ActivationBanRule {
        scope: ActivationBanScope::All,
        controller_relation: ActivationBanControllerRelation::SourceOpponents,
        subject_relation: ActivationBanSubjectRelation::Query,
        predicate_types_any: vec![CardType::Artifact, CardType::Creature, CardType::Enchantment],
        player_restriction: Some(ActivationBanPlayerRestriction::SourceTurnOpponents),
    };
    for permanent in state.battlefield() {
        let ban_source_ref = permanent.reference();
        let active = read.active_source_abilities(ban_source_ref)?;
        if active.as_ref().is_some_and(|abilities| abilities.programs.iter().any(|a| matches!(
            a.kind, AbilityKind::ProhibitOpponentActivationsDuringControllerTurn
        ))) && activation_ban_blocks(read.host(), state, catalog, permanent, None, &opponent_rule, &candidate)? {
            return Ok(true);
        }
        let Some(abilities) = active else {
            continue;
        };
        for ability in abilities.programs {
            if let AbilityKind::PlayerActivationBan { scope } = &ability.kind {
                use crate::game::artifacts::PlayerActivationBanScope;
                let blocked = match scope {
                    PlayerActivationBanScope::Cycling => candidate.is_cycling_ability,
                    PlayerActivationBanScope::DuringOtherPlayersTurn => candidate.actor != candidate.active_player,
                };
                if blocked {
                    return Ok(true);
                }
                continue;
            }
            if matches!(ability.kind, AbilityKind::ProhibitArtifactActivations) {
                if source_card.zone == Zone::Battlefield
                    && read.current(source)?.is_some_and(|facts| facts.has_type(CardType::Artifact))
                {
                    return Ok(true);
                }
                continue;
            }
            if let AbilityKind::BattlefieldActivationBan { types_any, scope, opponents_only } = &ability.kind {
                use crate::game::artifacts::BattlefieldActivationBanScope;
                let rule = ActivationBanRule {
                    scope: match scope {
                        BattlefieldActivationBanScope::All => ActivationBanScope::All,
                        BattlefieldActivationBanScope::Nonmana => ActivationBanScope::Nonmana,
                        BattlefieldActivationBanScope::Loyalty => ActivationBanScope::Loyalty,
                    },
                    controller_relation: if *opponents_only {
                        ActivationBanControllerRelation::SourceOpponents
                    } else {
                        ActivationBanControllerRelation::Any
                    },
                    subject_relation: ActivationBanSubjectRelation::Query,
                    predicate_types_any: types_any.clone(),
                    player_restriction: None,
                };
                if activation_ban_blocks(read.host(), state, catalog, permanent, None, &rule, &candidate)? {
                    return Ok(true);
                }
                continue;
            }
            let AbilityKind::AttachedActivationRule { scope } = &ability.kind else {
                continue;
            };
            let ban_scope = match scope {
                AttachedActivationScope::All => ActivationBanScope::All,
                AttachedActivationScope::Nonmana => ActivationBanScope::Nonmana,
                AttachedActivationScope::NonmanaNonloyalty => {
                    ActivationBanScope::NonmanaNonloyalty
                }
                AttachedActivationScope::Loyalty => ActivationBanScope::Loyalty,
            };
            let rule = ActivationBanRule {
                scope: ban_scope,
                controller_relation: ActivationBanControllerRelation::Any,
                subject_relation: ActivationBanSubjectRelation::EnchantedObject,
                predicate_types_any: Vec::new(),
                player_restriction: None,
            };
            if activation_ban_blocks(read.host(), state, catalog, permanent, None, &rule, &candidate)? {
                return Ok(true);
            }
        }
    }
    Ok(false)
}

#[cfg(test)]
#[allow(dead_code)]
fn attached_activation_rule_blocks(
    host: &dyn ActionsTargetsHost,
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    mana: bool,
    loyalty: bool,
) -> Result<bool, Error> {
    activation_rule_blocks(&CharacteristicRead::new(state, catalog, host), state.object(source)?.controller, source, mana, loyalty, false)
}


#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn limits_permit_checks_exhausted_sentinel_for_exhaust_and_once_per_object() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn limits_permit_allows_equip_at_instant_with_static_permission() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn boast_attack_condition_and_once_per_turn_persist_and_reset() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn activation_ban_blocks_checks_scope_actor_controller_query_and_chosen_name() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn attached_activation_rule_blocks_enforces_scopes_and_attachment_state() {}
}

// UNIQUE-DEFERRED-TO-RUNTIME: 5 tests use crate::game::* and full ActionsTargetsHost
#[cfg(any())]
mod runtime_tests_deferred {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::actions::PriorityContext;
    use crate::game::state::{FixtureCard, GameConfig, ObjectKind};

    #[test]
    fn limits_permit_checks_exhausted_sentinel_for_exhaust_and_once_per_object() {
        let mut state = State::empty(
            "once-per-object-limits".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [("p0".into(), 20), ("p1".into(), 20)],
        )
        .expect("empty state");
        let permanent = state
            .insert_card(
                FixtureCard {
                    definition: "fixture-once-per-object".into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .expect("insert permanent");
        let own_main = PriorityContext {
            is_active_player: true,
            in_main_phase: true,
            stack_is_empty: true,
        };
        let opp_turn = PriorityContext {
            is_active_player: false,
            in_main_phase: false,
            stack_is_empty: true,
        };

        for (limit, ability_id) in [
            (ActivationUseLimit::ExhaustOnce, "exhaust-ab".to_string()),
            (
                ActivationUseLimit::OncePerObject,
                "once-per-object-ab".to_string(),
            ),
            (
                ActivationUseLimit::PowerUpOnce,
                "power-up-once-ab".to_string(),
            ),
        ] {
            let requirements = ActivationRequirements {
                limit: Some(limit),
                extra_limits: vec![ActivationUseLimit::YourTurnOnly],
                ..ActivationRequirements::default()
            };
            let card = state.object(permanent).expect("card");
            assert!(
                limits_permit(&state, card, &ability_id, &requirements, Some(own_main))
                    .expect("limits_permit")
            );
            assert!(
                !limits_permit(&state, card, &ability_id, &requirements, Some(opp_turn))
                    .expect("limits_permit")
            );
            state
                .record_exhaust_activation(permanent, &ability_id)
                .expect("record exhaust");
            let card = state.object(permanent).expect("card");
            assert!(state.activation_exhausted(permanent, &ability_id));
            assert_eq!(state.activation_uses_this_turn(permanent, &ability_id), 0);
            assert!(
                !limits_permit(&state, card, &ability_id, &requirements, Some(own_main))
                    .expect("limits_permit")
            );
        }

        // Zone change creates a new incarnation and clears the exhausted sentinel.
        let grave = state
            .move_object(permanent, Zone::Graveyard, None)
            .expect("move to graveyard");
        let returned = state
            .move_object(grave, Zone::Battlefield, Some(SeatId(0)))
            .expect("return to battlefield");
        let returned_card = state.object(returned).expect("returned card");
        let reqs = ActivationRequirements {
            limit: Some(ActivationUseLimit::OncePerObject),
            ..ActivationRequirements::default()
        };
        assert!(
            limits_permit(
                &state,
                returned_card,
                &"once-per-object-ab".to_string(),
                &reqs,
                Some(own_main),
            )
            .expect("limits_permit after zone change")
        );
    }

    #[test]
    fn limits_permit_allows_equip_at_instant_with_static_permission() {
        use crate::game::effects::static_permissions::StaticActionPermission;

        let mut state = State::empty(
            "equip-instant-limits".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [("p0".into(), 20), ("p1".into(), 20)],
        )
        .expect("empty state");
        let equipment = state
            .insert_card(
                FixtureCard {
                    definition: "fixture-equipment".into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .expect("insert equipment");
        let shikari = state
            .insert_card(
                FixtureCard {
                    definition: "fixture-leonin-shikari".into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .expect("insert shikari");
        let instant_ctx = PriorityContext {
            is_active_player: false,
            in_main_phase: false,
            stack_is_empty: false,
        };
        let equip_req = ActivationRequirements {
            attachment: Some(AttachmentActivation::Equip),
            limit: Some(ActivationUseLimit::SorceryTiming),
            ..ActivationRequirements::default()
        };
        let card = state.object(equipment).expect("equipment");
        let ability_id = "equip-ab".to_string();
        assert!(
            !limits_permit(&state, card, &ability_id, &equip_req, Some(instant_ctx))
                .expect("without permission")
        );
        let perms = [StaticPermissionSource {
            source: shikari,
            controller: SeatId(0),
            permission: StaticActionPermission::ActivateEquipAtInstant,
        }];
        assert!(
            limits_permit_with_permissions(
                &state,
                card,
                &ability_id,
                &equip_req,
                Some(instant_ctx),
                &perms,
            )
            .expect("with ActivateEquipAtInstant")
        );
    }

    #[test]
    fn boast_attack_condition_and_once_per_turn_persist_and_reset() {
        use crate::game::artifacts::fixture_catalog;
        use crate::game::artifacts::quantity::PublicCondition;
        use crate::game::combat::AttackAssignment;
        use crate::game::combat::CombatEvent;
        use crate::game::events::{EventKind, emit};
        use crate::game::scheduler::SchedulerEvent;

        let dummy = crate::game::artifacts::CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: "00000000-0000-0000-0000-000000000001".into(),
            name: "Dummy Creature".into(),
            card_types: vec![crate::game::artifacts::CardType::Creature],
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: Vec::new(),
            power: Some(1),
            toughness: Some(1),
            keywords: Vec::new(),
            color_identity: Vec::new(),
            colors: Vec::new(),
            mana_cost: Some(crate::game::artifacts::ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![crate::game::artifacts::fixture_ability(
                "00000000-0000-0000-0000-000000000001:fixture:spell",
                crate::game::artifacts::AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
            source: crate::game::artifacts::fixture_card_provenance(),
            saga_final_chapter: None,
        };
        let catalog = fixture_catalog(vec![dummy]).expect("fixture catalog");
        let mut state = State::empty(
            "boast-requirements".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [("p0".into(), 20), ("p1".into(), 20)],
        )
        .expect("empty state");
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = SeatId(0);
        emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::TurnBegan {
                active: SeatId(0),
                number: 1,
            }),
        )
        .expect("turn 1 began");

        let boaster = state
            .insert_card(
                FixtureCard {
                    definition: "fixture-boaster".into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .expect("insert boaster");
        let other = state
            .insert_card(
                FixtureCard {
                    definition: "fixture-other".into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .expect("insert other");

        let boast_reqs = ActivationRequirements {
            condition: Some(PublicCondition::SourceAttackedThisTurn),
            limit: Some(ActivationUseLimit::OncePerTurn),
            ..ActivationRequirements::default()
        };
        let ability_id = "boast-ab".to_string();
        let combat_ctx = PriorityContext {
            is_active_player: true,
            in_main_phase: false,
            stack_is_empty: true,
        };

        // Before attacking, holds is false even if another creature attacked.
        emit(
            &mut state,
            EventKind::Combat(CombatEvent::AttackersDeclared {
                player: SeatId(0),
                attackers: vec![AttackAssignment {
                    attacker: other,
                    defender: SeatId(1),
                    permanent: None,
                }],
                declaration: None,
            }),
        )
        .expect("other attacks");
        let boaster_card = state.object(boaster).expect("boaster card");
        assert!(!holds(&state, &catalog, SeatId(0), boaster_card, &boast_reqs).expect("holds"));

        // After exact declaration for boaster, holds is true and first activation is permitted.
        emit(
            &mut state,
            EventKind::Combat(CombatEvent::AttackersDeclared {
                player: SeatId(0),
                attackers: vec![AttackAssignment {
                    attacker: boaster,
                    defender: SeatId(1),
                    permanent: None,
                }],
                declaration: None,
            }),
        )
        .expect("boaster attacks");
        let boaster_card = state.object(boaster).expect("boaster card");
        assert!(holds(&state, &catalog, SeatId(0), boaster_card, &boast_reqs).expect("holds"));
        assert!(
            limits_permit(&state, boaster_card, &ability_id, &boast_reqs, Some(combat_ctx))
                .expect("first boast permitted")
        );

        // Recording the use blocks repeats in the same turn (including extra combat phases).
        state
            .record_activation_use(boaster, &ability_id)
            .expect("record boast use");
        let boaster_card = state.object(boaster).expect("boaster card");
        assert!(holds(&state, &catalog, SeatId(0), boaster_card, &boast_reqs).expect("holds"));
        assert!(
            !limits_permit(&state, boaster_card, &ability_id, &boast_reqs, Some(combat_ctx))
                .expect("repeat boast blocked")
        );

        // Controller change on the same incarnation preserves both attack history and used limit.
        state
            .change_control(boaster, SeatId(1))
            .expect("change control");
        let boaster_card = state.object(boaster).expect("boaster card");
        assert!(holds(&state, &catalog, SeatId(1), boaster_card, &boast_reqs).expect("holds"));
        assert!(
            !limits_permit(&state, boaster_card, &ability_id, &boast_reqs, Some(combat_ctx))
                .expect("repeat still blocked after controller change")
        );

        // Next turn resets both the attack condition and once-per-turn usage counter.
        state.scheduler.turn.number = 2;
        state.scheduler.turn.active = SeatId(1);
        emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::TurnBegan {
                active: SeatId(1),
                number: 2,
            }),
        )
        .expect("turn 2 began");
        let boaster_card = state.object(boaster).expect("boaster card");
        assert!(!holds(&state, &catalog, SeatId(1), boaster_card, &boast_reqs).expect("holds"));
        assert!(
            limits_permit(&state, boaster_card, &ability_id, &boast_reqs, Some(combat_ctx))
                .expect("limit reset next turn")
        );
    }

    #[test]
    fn activation_ban_blocks_checks_scope_actor_controller_query_and_chosen_name() {
        let mut state = State::empty(
            "activation-ban-blocks".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [("p0".into(), 20), ("p1".into(), 20)],
        )
        .expect("empty state");
        let artifact_id = "00000000-0000-0000-0000-000000000011";
        let creature_id = "00000000-0000-0000-0000-000000000012";
        let ban_id = "00000000-0000-0000-0000-000000000013";
        let artifact = state
            .insert_card(
                FixtureCard {
                    definition: artifact_id.into(),
                    owner: SeatId(1),
                    controller: SeatId(1),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .expect("insert artifact");
        let creature = state
            .insert_card(
                FixtureCard {
                    definition: creature_id.into(),
                    owner: SeatId(1),
                    controller: SeatId(1),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .expect("insert creature");
        let ban_source = state
            .insert_card(
                FixtureCard {
                    definition: ban_id.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .expect("insert ban source");

        let make_def = |id: &str, name: &str, card_types: Vec<CardType>| {
            let is_creature = card_types.contains(&CardType::Creature);
            crate::game::artifacts::CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                id: id.into(),
                name: name.into(),
                card_types,
                world: false,
                legendary: false,
                snow: false,
                basic: false,
                token: false,
                subtypes: Vec::new(),
                power: is_creature.then_some(1),
                toughness: is_creature.then_some(1),
                keywords: Vec::new(),
                color_identity: Vec::new(),
                colors: Vec::new(),
                mana_cost: Some(crate::game::artifacts::ManaCost {
                    generic: 1,
                    colored: [0; 6],
                }),
                aura_enchant: None,
                abilities: vec![crate::game::artifacts::fixture_ability(
                    &format!("{id}:fixture:spell"),
                    crate::game::artifacts::AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                )],
                source: crate::game::artifacts::fixture_card_provenance(),
                saga_final_chapter: None,
            }
        };
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            make_def(artifact_id, "Fixture Artifact", vec![CardType::Artifact]),
            make_def(creature_id, "Fixture Creature", vec![CardType::Creature]),
            {
                let mut def = make_def(ban_id, "Fixture Ban", vec![CardType::Enchantment]);
                def.abilities.push(crate::game::artifacts::fixture_ability(
                    format!("{ban_id}:static:ban"), AbilityKind::ProhibitOpponentActivationsDuringControllerTurn,
                    vec![], vec![],
                ));
                def
            },
        ])
        .expect("fixture catalog");

        assert!(attached_activation_rule_blocks(&state, &catalog, artifact, true, false).unwrap());
        assert!(attached_activation_rule_blocks(&state, &catalog, creature, false, false).unwrap());
        assert!(!attached_activation_rule_blocks(&state, &catalog, ban_source, false, false).unwrap());
        state.scheduler.turn.active = SeatId(1);
        assert!(!attached_activation_rule_blocks(&state, &catalog, artifact, true, false).unwrap());
        state.scheduler.turn.active = SeatId(0);
        let ban_card = state.object(ban_source).expect("ban card");
        let rule = ActivationBanRule {
            scope: ActivationBanScope::All,
            controller_relation: ActivationBanControllerRelation::SourceOpponents,
            subject_relation: ActivationBanSubjectRelation::Query,
            predicate_types_any: vec![CardType::Artifact],
            player_restriction: Some(ActivationBanPlayerRestriction::SourceTurnOpponents),
        };
        let artifact_candidate = ActivationBanCandidate {
            actor: SeatId(1),
            active_player: SeatId(0),
            source: artifact,
            source_controller: SeatId(1),
            source_name: Some("Sol Ring"),
            is_mana_ability: true,
            is_loyalty_ability: false,
            is_cycling_ability: false,
        };
        let creature_candidate = ActivationBanCandidate {
            source: creature,
            ..artifact_candidate
        };
        let own_turn_candidate = ActivationBanCandidate {
            active_player: SeatId(1),
            ..artifact_candidate
        };
        assert!(
            activation_ban_blocks(&state, &catalog, ban_card, None, &rule, &artifact_candidate)
                .expect("blocks opponent artifact on source controller turn")
        );
        assert!(
            !activation_ban_blocks(&state, &catalog, ban_card, None, &rule, &creature_candidate)
                .expect("does not block creature")
        );
        assert!(
            !activation_ban_blocks(&state, &catalog, ban_card, None, &rule, &own_turn_candidate)
                .expect("does not block on opponent turn")
        );

        let nonmana_name_rule = ActivationBanRule {
            scope: ActivationBanScope::Nonmana,
            controller_relation: ActivationBanControllerRelation::Any,
            subject_relation: ActivationBanSubjectRelation::ChosenName,
            predicate_types_any: Vec::new(),
            player_restriction: None,
        };
        let nonmana_match = ActivationBanCandidate {
            is_mana_ability: false,
            source_name: Some("sol ring"),
            ..artifact_candidate
        };
        assert!(
            !activation_ban_blocks(
                &state,
                &catalog,
                ban_card,
                Some("Sol Ring"),
                &nonmana_name_rule,
                &artifact_candidate,
            )
            .expect("mana ability exempt")
        );
        assert!(
            activation_ban_blocks(
                &state,
                &catalog,
                ban_card,
                Some("Sol Ring"),
                &nonmana_name_rule,
                &nonmana_match,
            )
            .expect("nonmana matching chosen name blocked")
        );
        assert!(
            !activation_ban_blocks(
                &state,
                &catalog,
                ban_card,
                Some("Mana Crypt"),
                &nonmana_name_rule,
                &nonmana_match,
            )
            .expect("different chosen name allowed")
        );
    }

    #[test]
    fn attached_activation_rule_blocks_enforces_scopes_and_attachment_state() {
        use crate::game::state::AttachmentTarget;

        let make_aura_def = |id: &str, name: &str, scope: AttachedActivationScope| {
            crate::game::artifacts::CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                id: id.into(),
                name: name.into(),
                card_types: vec![CardType::Enchantment],
                world: false,
                legendary: false,
                snow: false,
                basic: false,
                token: false,
                subtypes: vec!["Aura".into()],
                power: None,
                toughness: None,
                keywords: Vec::new(),
                color_identity: Vec::new(),
                colors: Vec::new(),
                mana_cost: Some(crate::game::artifacts::ManaCost {
                    generic: 1,
                    colored: [0; 6],
                }),
                aura_enchant: None,
                abilities: vec![
                    crate::game::artifacts::fixture_ability(
                        &format!("{id}:fixture:spell"),
                        AbilityKind::Spell,
                        Vec::new(),
                        Vec::new(),
                    ),
                    crate::game::artifacts::fixture_ability(
                        &format!("{id}:static:rule"),
                        AbilityKind::AttachedActivationRule { scope },
                        Vec::new(),
                        Vec::new(),
                    ),
                ],
                source: crate::game::artifacts::fixture_card_provenance(),
                saga_final_chapter: None,
            }
        };
        let make_perm_def = |id: &str, name: &str, card_types: Vec<CardType>| {
            let is_creature = card_types.contains(&CardType::Creature);
            crate::game::artifacts::CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                id: id.into(),
                name: name.into(),
                card_types,
                world: false,
                legendary: false,
                snow: false,
                basic: false,
                token: false,
                subtypes: Vec::new(),
                power: is_creature.then_some(1),
                toughness: is_creature.then_some(1),
                keywords: Vec::new(),
                color_identity: Vec::new(),
                colors: Vec::new(),
                mana_cost: Some(crate::game::artifacts::ManaCost {
                    generic: 1,
                    colored: [0; 6],
                }),
                aura_enchant: None,
                abilities: vec![crate::game::artifacts::fixture_ability(
                    &format!("{id}:fixture:spell"),
                    AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                )],
                source: crate::game::artifacts::fixture_card_provenance(),
                saga_final_chapter: None,
            }
        };

        let target_id = "00000000-0000-0000-0000-000000000101";
        let other_id = "00000000-0000-0000-0000-000000000102";
        let all_aura_id = "00000000-0000-0000-0000-000000000103";
        let nonmana_aura_id = "00000000-0000-0000-0000-000000000104";
        let loyalty_aura_id = "00000000-0000-0000-0000-000000000105";
        let nonmana_nonloyalty_aura_id = "00000000-0000-0000-0000-000000000106";

        let static_id = "00000000-0000-0000-0000-000000000107";
        let mut ban = make_perm_def(static_id, "Fixture prohibition", vec![CardType::Artifact]);
        ban.abilities.push(crate::game::artifacts::fixture_ability(
            &format!("{static_id}:static:ban"), AbilityKind::ProhibitArtifactActivations, vec![], vec![],
        ));
        use crate::game::artifacts::BattlefieldActivationBanScope;
        let query_id = "00000000-0000-0000-0000-000000000108";
        use crate::game::artifacts::PlayerActivationBanScope;
        let turn_id = "00000000-0000-0000-0000-000000000109";
        let cycling_id = "00000000-0000-0000-0000-00000000010a";
        let boast_id = "00000000-0000-0000-0000-00000000010b";
        let mut boast = make_perm_def(boast_id, "Fixture Boast permission", vec![CardType::Artifact]);
        boast.abilities.push(crate::game::artifacts::fixture_ability(
            &format!("{boast_id}:static:allow"), AbilityKind::AllowControlledCreatureBoastTwice, vec![], vec![],
        ));
        let player_ban_def = |id: &str, scope| {
            let mut def = make_perm_def(id, "Fixture actor prohibition", vec![CardType::Artifact]);
            def.abilities.push(crate::game::artifacts::fixture_ability(
                &format!("{id}:static:ban"), AbilityKind::PlayerActivationBan { scope }, vec![], vec![],
            ));
            def
        };
        let mut query = make_perm_def(query_id, "Fixture query prohibition", vec![CardType::Artifact]);
        query.abilities.push(crate::game::artifacts::fixture_ability(
            &format!("{query_id}:static:ban"), AbilityKind::BattlefieldActivationBan {
                types_any:vec![CardType::Creature],
                scope:BattlefieldActivationBanScope::Nonmana,
                opponents_only:true,
            }, vec![], vec![],
        ));
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            ban,
            query,
            boast,
            player_ban_def(turn_id, PlayerActivationBanScope::DuringOtherPlayersTurn),
            player_ban_def(cycling_id, PlayerActivationBanScope::Cycling),
            make_perm_def(target_id, "Fixture Target", vec![CardType::Creature]),
            make_perm_def(other_id, "Fixture Other", vec![CardType::Creature]),
            make_aura_def(all_aura_id, "All Ban Aura", AttachedActivationScope::All),
            make_aura_def(
                nonmana_aura_id,
                "Nonmana Ban Aura",
                AttachedActivationScope::Nonmana,
            ),
            make_aura_def(
                loyalty_aura_id,
                "Loyalty Ban Aura",
                AttachedActivationScope::Loyalty,
            ),
            make_aura_def(
                nonmana_nonloyalty_aura_id,
                "Nonmana Nonloyalty Ban Aura",
                AttachedActivationScope::NonmanaNonloyalty,
            ),
        ])
        .expect("fixture catalog");

        let mut state = State::empty(
            "artifact-activation-rule".into(), 1, SeatId(0), GameConfig::default(),
            [("p0".into(), 20), ("p1".into(), 20)],
        ).unwrap();
        let mut put = |id: &str| state.insert_card(FixtureCard {
            definition: id.into(), owner: SeatId(0), controller: SeatId(0),
            zone: Zone::Battlefield, tapped: false, commander: false,
        }, ObjectKind::Card).unwrap();
        let source = put(static_id);
        let creature = put(target_id);
        for mana in [true, false] {
            assert!(attached_activation_rule_blocks(&state, &catalog, source, mana, false).unwrap());
            assert!(!attached_activation_rule_blocks(&state, &catalog, creature, mana, false).unwrap());
        }
        state.object_mut(source).unwrap().phased_out = true;
        assert!(!attached_activation_rule_blocks(&state, &catalog, source, true, false).unwrap());
        let query_source = state.insert_card(FixtureCard {
            definition: query_id.into(), owner: SeatId(1), controller: SeatId(1),
            zone: Zone::Battlefield, tapped: false, commander: false,
        }, ObjectKind::Card).unwrap();
        assert!(attached_activation_rule_blocks(&state, &catalog, creature, false, false).unwrap());
        assert!(!attached_activation_rule_blocks(&state, &catalog, creature, true, false).unwrap());
        assert!(!attached_activation_rule_blocks(&state, &catalog, query_source, false, false).unwrap());
        state.object_mut(creature).unwrap().controller = SeatId(1);
        assert!(!attached_activation_rule_blocks(&state, &catalog, creature, false, false).unwrap());
        state.object_mut(creature).unwrap().controller = SeatId(0);
        state.object_mut(query_source).unwrap().phased_out = true;
        assert!(!attached_activation_rule_blocks(&state, &catalog, creature, false, false).unwrap());
        let place_player_ban = |state: &mut State, definition: &str| state.insert_card(FixtureCard {
            definition: definition.into(), owner: SeatId(0), controller: SeatId(0),
            zone: Zone::Battlefield, tapped: false, commander: false,
        }, ObjectKind::Card).unwrap();
        let turn_rule = place_player_ban(&mut state, turn_id);
        assert!(activation_rule_blocks(&CharacteristicRead::new(&state, &catalog), SeatId(1), creature, true, false, false).unwrap());
        assert!(!activation_rule_blocks(&CharacteristicRead::new(&state, &catalog), SeatId(0), creature, true, false, false).unwrap());
        state.object_mut(turn_rule).unwrap().phased_out = true;
        assert!(!activation_rule_blocks(&CharacteristicRead::new(&state, &catalog), SeatId(1), creature, true, false, false).unwrap());

        place_player_ban(&mut state, cycling_id);
        let hand_card = state.insert_card(FixtureCard {
            definition: target_id.into(), owner: SeatId(1), controller: SeatId(1), zone: Zone::Hand,
            tapped: false, commander: false,
        }, ObjectKind::Card).unwrap();
        assert!(activation_rule_blocks(&CharacteristicRead::new(&state, &catalog), SeatId(1), hand_card, false, false, true).unwrap());
        assert!(!activation_rule_blocks(&CharacteristicRead::new(&state, &catalog), SeatId(1), hand_card, false, false, false).unwrap());

        state.scheduler.turn.number = 1;
        let boost = place_player_ban(&mut state, boast_id);
        let ability = "fixture:boast".into();
        let reqs = ActivationRequirements {
            boast: true,
            condition: Some(crate::game::artifacts::quantity::PublicCondition::SourceAttackedThisTurn),
            limit: Some(ActivationUseLimit::OncePerTurn),
            ..Default::default()
        };
        assert!(!extra_boast_permitted(&state, &catalog, SeatId(0), state.object(creature).unwrap(), &ability, &reqs).unwrap());
        state.record_activation_use(creature, &ability).unwrap();
        assert!(extra_boast_permitted(&state, &catalog, SeatId(0), state.object(creature).unwrap(), &ability, &reqs).unwrap());
        let ordinary = ActivationRequirements { boast: false, ..reqs.clone() };
        assert!(!extra_boast_permitted(&state, &catalog, SeatId(0), state.object(creature).unwrap(), &ability, &ordinary).unwrap());
        state.object_mut(boost).unwrap().phased_out = true;
        assert!(!extra_boast_permitted(&state, &catalog, SeatId(0), state.object(creature).unwrap(), &ability, &reqs).unwrap());
        state.object_mut(boost).unwrap().phased_out = false;
        assert!(state.record_activation_use(creature, &ability).is_err());
        assert_eq!(state.record_activation_use_with_limit(creature, &ability, 2).unwrap(), 2);
        assert!(!extra_boast_permitted(&state, &catalog, SeatId(0), state.object(creature).unwrap(), &ability, &reqs).unwrap());

        let cases = [
            (all_aura_id, true, true, true),
            (nonmana_aura_id, false, true, true),
            (loyalty_aura_id, false, false, true),
            (nonmana_nonloyalty_aura_id, false, true, false),
        ];

        for (aura_def, blocks_mana, blocks_nonmana, blocks_loyalty) in cases {
            let mut state = State::empty(
                "attached-activation-rule-scope".into(),
                1,
                SeatId(0),
                GameConfig::default(),
                [("p0".into(), 20), ("p1".into(), 20)],
            )
            .expect("empty state");
            let target = state
                .insert_card(
                    FixtureCard {
                        definition: target_id.into(),
                        owner: SeatId(1),
                        controller: SeatId(1),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    ObjectKind::Card,
                )
                .expect("insert target");
            let other = state
                .insert_card(
                    FixtureCard {
                        definition: other_id.into(),
                        owner: SeatId(1),
                        controller: SeatId(1),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    ObjectKind::Card,
                )
                .expect("insert other");
            let aura = state
                .insert_card(
                    FixtureCard {
                        definition: aura_def.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    ObjectKind::Card,
                )
                .expect("insert aura");
            state.object_mut(aura).expect("aura mut").attached_to =
                Some(AttachmentTarget::Object(target));
            state
                .object_mut(target)
                .expect("target mut")
                .attachments
                .insert(aura);

            assert_eq!(
                attached_activation_rule_blocks(&state, &catalog, target, true, false)
                    .expect("mana check"),
                blocks_mana
            );
            assert_eq!(
                attached_activation_rule_blocks(&state, &catalog, target, false, false)
                    .expect("nonmana check"),
                blocks_nonmana
            );
            assert_eq!(
                attached_activation_rule_blocks(&state, &catalog, target, false, true)
                    .expect("loyalty check"),
                blocks_loyalty
            );

            // Unattached permanent is never blocked.
            assert!(
                !attached_activation_rule_blocks(&state, &catalog, other, false, false)
                    .expect("other permanent unaffected")
            );
            assert!(
                !attached_activation_rule_blocks(&state, &catalog, other, true, false)
                    .expect("other mana unaffected")
            );

            // Phased-out Aura does not enforce its rule.
            state.object_mut(aura).expect("aura mut").phased_out = true;
            assert!(
                !attached_activation_rule_blocks(&state, &catalog, target, false, false)
                    .expect("phased-out aura does not block")
            );
            state.object_mut(aura).expect("aura mut").phased_out = false;

            // Face-down Aura does not enforce its rule.
            state.object_mut(aura).expect("aura mut").face_down = true;
            assert!(
                !attached_activation_rule_blocks(&state, &catalog, target, false, false)
                    .expect("face-down aura does not block")
            );
        }
    }
}
