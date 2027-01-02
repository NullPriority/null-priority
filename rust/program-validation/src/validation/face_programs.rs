use super::*;
use super::ability_checks::{
    check_quantity_version, check_static_shell, closed_bands_with_other, distinct_intrinsic_mana,
    mana_colors_in_identity, nonmana_search_land_for_version, plain_haunt_token_pair,
    validate_ability_amounts, validate_ability_costs, validate_ability_counters,
    validate_ability_modes, validate_ability_targets, validate_class_level_scopes,
    validate_delayed_trigger_companions, validate_entry_rule, validate_groups,
    validate_immediate_mana_rider, validate_recipient_binding, verified_v6_equip,
};
use super::card_checks::{
    CardTypeFlags, check_schema_min, is_artifact_spacecraft, is_artifact_vehicle, legacy_kind,
    predicate_requires_v5_outside_keywords, validate_card_header, validate_champion_pairs,
    validate_equip_grant, validate_granted_equip, validate_predicate_versions,
};
use super::catalog::is_library_self_recycle;

pub(super) fn validate_face_programs(
    card: &CardDefinition,
    version: u16,
    uncastable_back: bool,
    transform_face_name: Option<&str>,
) -> Result<(), ArtifactError> {
    let invalid =
        |reason: &str| ArtifactError::new(format!("{} ({}): {reason}", card.name, card.id));
    let CardTypeFlags {
        land,
        instant_or_sorcery,
        creature,
        aura,
        equipped_source,
    } = validate_card_header(card, version, &invalid)?;
    validate_champion_pairs(card, version).map_err(invalid)?;
    let reveals = card.abilities.iter().filter(|ability|
        matches!(ability.kind, AbilityKind::Entry { rule: np_program_mechanics::artifacts::EntryRule::RevealFirstDraw })).count();
    let draws = card.abilities.iter().filter(|ability|
        matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::FirstDrawRevealed { .. } }))
        .collect::<Vec<_>>();
    if (reveals != 0 || !draws.is_empty())
        && (version != 6 || reveals != 1 || !matches!(draws.as_slice(), [draw]
            if draw.targets.is_empty() && draw.target_groups.is_empty() && !draw.has_mode_shape()
                && draw.costs.is_none() && draw.instructions == [Operation::Draw { amount: 1 }]))
    {
        return Err(invalid("first-draw reveal needs its exact untargeted paired result"));
    }

    if card.deck_construction_rules().filter(|rule| matches!(
        rule.rule, np_program_mechanics::artifacts::DeckConstructionRuleKind::CopyLimit { .. }
    )).count() > 1 {
        return Err(invalid("duplicate deck copy limit"));
    }
    let linked_stats = |modifier: &np_program_mechanics::artifacts::QualifiedContinuousModifier| {
        modifier.recipient_quantity.as_ref().is_some_and(|q| matches!(q.kind,
            np_program_mechanics::artifacts::continuous::RecipientQuantityKind::LinkedExileStats { .. }))
    };
    if card.abilities.iter().any(|ability| match &ability.kind {
        AbilityKind::LastLinkedCreature => true,
        AbilityKind::QualifiedContinuous { modifier } => linked_stats(modifier),
        AbilityKind::QualifiedContinuousGroup { modifiers } => modifiers.iter().any(linked_stats),
        _ => false,
    }) {
        let mut setups = 0;
        for ability in &card.abilities {
            np_program_mechanics::artifacts::instruction_path::visit_instruction_paths(&ability.instructions, |_, op| {
                if matches!(op, np_program_mechanics::artifacts::Operation::LinkedExileSetup {
                    lifetime: np_game_types::object::ExileLinkLifetime::LinkedSourceEffect, ..
                }) { setups += 1; }
            }).map_err(invalid)?;
        }
        if setups != 1 {
            return Err(invalid("linked stats require one unambiguous linked exile setup"));
        }
    }
    let dungeon = card.has_type(CardType::Dungeon);
    if dungeon && (version < 6 || !np_program_mechanics::artifacts::dungeon::exact_definition(card)) {
        return Err(invalid("invalid pinned dungeon program"));
    }
    let mut spell_count = 0;
    let mut mana_count = 0;
    let mut entry_axes = BTreeSet::new();
    let mut unit_mana_alternatives = true;
    let mut cast_permissions = Vec::new();
    let mut soulbond_slots = [false, false];
    let mut overload_body = false;
    let mut cleave_body = false;
    let mut awaken_body = false;
    let mut referenced_granted_equips = BTreeSet::new();
    let mut defined_granted_equips = BTreeSet::new();
    let reconfigure = (version >= 6).then(|| reconfigure_pair(card)).flatten();
    let has_equip = equipped_source
        && (card.abilities.iter().any(|ability| {
            ordinary_equip_for_version(ability, version) || verified_v6_equip(ability, version)
        }) || reconfigure.is_some());
    let has_color_designation = card.abilities.iter().any(|ability| {
        matches!(
            ability.kind,
            AbilityKind::Entry {
                rule: np_program_mechanics::artifacts::EntryRule::ChooseColor | np_program_mechanics::artifacts::EntryRule::ChooseColorExcluding { .. }
            }
        )
    });
    let has_creature_type_designation = card.abilities.iter().any(|ability| {
        matches!(
            ability.kind,
            AbilityKind::Entry {
                rule: np_program_mechanics::artifacts::EntryRule::ChooseCreatureType { .. }
            }
        )
    });
    let check_cross_zone = |modifier: &np_program_mechanics::artifacts::QualifiedContinuousModifier| {
        use np_program_mechanics::artifacts::continuous::CrossZoneTypeAddition;
        if !has_creature_type_designation && matches!(modifier.cross_zone_addition(),
            Some(CrossZoneTypeAddition::ChosenCreatureType
                | CrossZoneTypeAddition::ChosenTypeOnSliversOrNontokenCreatures
                | CrossZoneTypeAddition::ChosenTypeOnBattlefieldCreatures))
        {
            return Err(invalid("cross-zone chosen type requires its own entry designation"));
        }
        Ok(())
    };
    let has_bestow = version >= 6
        && card.abilities.iter().any(|ability| {
            matches!(
                ability.kind,
                AbilityKind::CastPermission {
                    permission: np_program_mechanics::artifacts::CastPermission::Bestow { .. }
                }
            )
        });
    let manifest_aura = card.has_manifest_aura_entry(version);
    let has_attachment_form = has_equip || aura || has_bestow;
    let attaches_to_creature = version >= 6
        && equipped_source
        && card.abilities.iter().any(opponent_attachment_activation);
    let attachment_form_for = |binding: &RecipientBinding| {
        match binding {
            RecipientBinding::EnchantedPlayerCreatures { .. } => {
                return aura && card.aura_enchant.as_ref().is_some_and(|enchant| enchant.player.is_some());
            }
            RecipientBinding::EnchantedEquipmentBearer { .. } =>
                return aura && card.aura_enchant.as_ref().is_some_and(|enchant| enchant.player.is_none()),
            RecipientBinding::EquippedCombatCounterpart { .. } => return has_equip,
            _ => {}
        }
        has_attachment_form
            || manifest_aura && matches!(binding, RecipientBinding::AttachedObject { .. })
            || (attaches_to_creature && matches!(
            binding,
            RecipientBinding::AttachedObject { predicate } if *predicate == ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            }
        ))
    };
    let haunt_setup = card.abilities.iter().filter(|program| {
        program.instructions.iter().any(|op| matches!(op, Operation::Haunt { .. }))
    }).count();
    let haunted_death = card.abilities.iter().filter(|program| matches!(program.kind,
        AbilityKind::Triggered { event: TriggerEvent::HauntedPermanentDied })).collect::<Vec<_>>();
    if haunt_setup != 0 || !haunted_death.is_empty() {
        let equivalent_entry = |death: &np_program_mechanics::artifacts::AbilityDefinition| card.abilities.iter().any(|entry| {
            matches!(entry.kind, AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield })
                && (entry.instructions == death.instructions
                    || plain_haunt_token_pair(entry, death).is_some())
                && entry.targets == death.targets
                && entry.target_groups == death.target_groups && entry.modes == death.modes
                && entry.mode_count == death.mode_count && entry.min_modes == death.min_modes
                && entry.max_modes == death.max_modes && entry.allow_repeat_modes == death.allow_repeat_modes
        });
        if version < 6 || card.layout != np_program_mechanics::artifacts::CardLayout::Single || card.token
            || haunt_setup != 1 || !matches!(haunted_death.as_slice(), [death] if equivalent_entry(death))
        {
            return Err(invalid("haunt requires one linked death program matching its entry program"));
        }
    }
    let has_kicker = card
        .spell_ability()
        .is_some_and(|spell| spell.costs.as_ref().is_some_and(|cost| cost.has_kicker()));
    for ability in &card.abilities {
        if version < 3 && !legacy_kind(ability) {
            return Err(invalid("ability requires a schema-v3 capability proof"));
        }
        validate_ability_costs(ability, version, &invalid)?;
        if ability.kind == AbilityKind::Spell
            && let Some(extended) = ability.costs.as_ref().and_then(|cost| cost.extended_mana.as_ref())
        {
            let base = card.mana_cost.ok_or_else(|| invalid("extended printed mana requires a base mana cost"))?;
            if version != 6 || extended.symbols.is_empty() || extended.x_count != 0
                || !extended.colors_within_identity(&card.color_identity)
            {
                return Err(invalid("extended printed mana has an invalid symbol, identity or X binding"));
            }
            np_program_mechanics::artifacts::cost::checked_mana_cost_total_value(base, Some(extended))
                .map_err(|error| invalid(&error.detail))?;
        }
        validate_ability_modes(ability, version, instant_or_sorcery, &invalid)?;
        validate_groups(
            version,
            &ability.targets,
            &ability.target_groups,
            ability.costs.as_ref(),
        )
        .map_err(invalid)?;
        for mode in &ability.modes {
            validate_groups(
                version,
                &mode.targets,
                &mode.target_groups,
                ability.costs.as_ref(),
            )
            .map_err(invalid)?;
        }
        // An Awaken alternate has the ordinary program's targets plus one
        // controlled land. Verify the entire pair before accepting that slot.
        let valid_slots = match &ability.kind {
            AbilityKind::AwakenedSpell { normal_ability, .. } => {
                version >= 6 && card.abilities.iter().any(|normal| {
                    normal.id == *normal_ability && np_program_mechanics::artifacts::awaken::validates_pair(normal, ability)
                })
            }
            _ => np_program_mechanics::artifacts::target_plan::target_slots_within_limit(
                &ability.targets,
                &ability.instructions,
                version,
                4,
            ),
        };
        if !ability.has_valid_id_prefix(&card.id) || !valid_slots
        {
            return Err(invalid("invalid ability key or number of target slots"));
        }
        validate_ability_targets(ability, version, &invalid)?;
        validate_ability_counters(ability, version, &invalid)?;
        validate_ability_amounts(ability, version, &invalid)?;
        match &ability.kind {
            AbilityKind::Spell => {
                spell_count += 1;
                if ability.has_empty_body() == instant_or_sorcery {
                    return Err(invalid("spell instruction body differs from its card form"));
                }
            }
            AbilityKind::OverloadedSpell { mana } => {
                if version < 5
                    || !instant_or_sorcery
                    || ability.instructions.is_empty()
                    || !ability.modes.is_empty()
                    || ability.costs.is_some()
                    || std::mem::replace(&mut overload_body, true)
                    || !mana_colors_in_identity(*mana, &card.color_identity)
                {
                    return Err(invalid("invalid exact V5 alternate Overload spell program"));
                }
            }
            AbilityKind::AwakenedSpell { mana, .. } => {
                if !instant_or_sorcery || std::mem::replace(&mut awaken_body, true)
                    || !mana_colors_in_identity(*mana, &card.color_identity)
                {
                    return Err(invalid("invalid source-correlated Awaken spell program"));
                }
            }
            AbilityKind::CleavedSpell { mana } => {
                if version < 6
                    || !instant_or_sorcery
                    || ability.instructions.is_empty()
                    || !ability.modes.is_empty()
                    || ability.costs.is_some()
                    || std::mem::replace(&mut cleave_body, true)
                    || !mana_colors_in_identity(*mana, &card.color_identity)
                {
                    return Err(invalid("invalid exact V6 alternate Cleave spell program"));
                }
            }
            AbilityKind::CastPermission { permission } => {
                check_static_shell(false, ability, &invalid)?;
                let land_face_down_ok = version >= 6 && permission.is_face_down_permission();
                if version < 5 || (land && !land_face_down_ok) || card.token {
                    return Err(invalid(
                        "cast permission requires a V5 printed spell source",
                    ));
                }
                if version < 6 && permission.requires_v6() {
                    return Err(invalid(
                        "intrinsic counter protection, timing window or alternate cast permission requires schema-v6",
                    ));
                }
                permission.validate().map_err(invalid)?;
                if matches!(permission, np_program_mechanics::artifacts::CastPermission::CommanderFlashback { .. })
                    && (!instant_or_sorcery || card.abilities.iter().filter(|carrier| matches!(&carrier.kind,
                        AbilityKind::CastPermission { permission }
                            if permission.cast_method() == Some(np_program_mechanics::artifacts::CastMethod::Flashback))).count() != 1)
                {
                    return Err(invalid("owned commander reduction requires one bound Flashback route"));
                }
                if matches!(permission, np_program_mechanics::artifacts::CastPermission::Harmonize { .. })
                    && card.harmonize_terms().is_none()
                {
                    return Err(invalid("Harmonize requires one exact fixed or single-X instant or sorcery"));
                }
                if matches!(permission, np_program_mechanics::artifacts::CastPermission::JumpStart)
                    && !card.valid_jump_start_source()
                {
                    return Err(invalid("Jump-start requires a single fixed-price instant or sorcery"));
                }
                let kind = std::mem::discriminant(permission);
                if cast_permissions.contains(&kind) {
                    return Err(invalid("duplicate canonically authored cast permission"));
                }
                cast_permissions.push(kind);
            }
            AbilityKind::ConditionalTriggerGrant { ability: key, condition } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "conditional trigger grant requires schema-v6", &invalid)?;
                condition.validate_stable().map_err(|error| invalid(&error.to_string()))?;
                let Some(AbilityKind::Triggered { event }) = card.abilities.iter()
                    .find(|sibling| &sibling.id == key).map(|sibling| &sibling.kind)
                else { return Err(invalid("conditional trigger grant lost its same-card program")); };
                let supported = match event {
                    np_program_mechanics::artifacts::TriggerEvent::SpellCast { .. }
                    | np_program_mechanics::artifacts::TriggerEvent::SpellCastObserved { .. }
                    | np_program_mechanics::artifacts::TriggerEvent::DiesObserverFiltered { .. } => true,
                    np_program_mechanics::artifacts::TriggerEvent::Subscription(sub) =>
                        sub.source == np_program_mechanics::event_spec::SourceRoster::Battlefield
                        && matches!(sub.timing, np_program_mechanics::event_spec::Timing::SpellCast { .. }
                            | np_program_mechanics::event_spec::Timing::Zone {
                                transition: np_program_mechanics::event_spec::ZoneTiming::Dies, ..
                            }
                            | np_program_mechanics::event_spec::Timing::ZoneFiltered {
                                transition: np_program_mechanics::event_spec::ZoneTiming::Dies, ..
                            }),
                    _ => false,
                };
                if !supported || !matches!(condition, np_program_mechanics::artifacts::quantity::PublicCondition::QuantityAtLeast {
                    subject: np_program_mechanics::artifacts::quantity::ConditionSubject::Source, ..
                }) || card.abilities.iter().filter(|sibling| matches!(&sibling.kind,
                    AbilityKind::ConditionalTriggerGrant { ability, .. } if ability == key)).count() != 1
                {
                    return Err(invalid("unsupported conditional trigger authority"));
                }
            }
            AbilityKind::ControlledEnchantmentAnimation => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "enchantment animation requires schema-v6", &invalid)?;
            }
            AbilityKind::LastLinkedCreature => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 || !creature { return Err(invalid("last linked creature requires a v6 creature")); }
            }
            AbilityKind::CascadeGrant { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 || card.token || !rule.validate() {
                    return Err(invalid("invalid battlefield Cascade grant"));
                }
            }
            AbilityKind::ConditionalFlashKeyword { scope, condition } => {
                check_static_shell(false, ability, &invalid)?;
                if version < 6 || land || card.token || card.secondary_face.is_some()
                    || !matches!(scope, Zone::Battlefield | Zone::Stack)
                    || !np_program_mechanics::artifacts::cast_permissions::conditional_flash_keyword_supported(condition)
                    || card.abilities.iter().filter(|other| matches!(&other.kind,
                        AbilityKind::CastPermission { permission: np_program_mechanics::artifacts::CastPermission::FlashIf {
                            condition: other_condition
                        } } if other_condition == condition)).count() != 1
                    || [Zone::Battlefield, Zone::Stack].iter().any(|expected| {
                        card.abilities.iter().filter(|other| matches!(&other.kind,
                            AbilityKind::ConditionalFlashKeyword { scope, condition: other_condition }
                                if scope == expected && other_condition == condition)).count() != 1
                    })
                {
                    return Err(invalid("conditional Flash requires matching timing and exact live scopes"));
                }
            }
            AbilityKind::OwnedCreatureFlash => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "owned creature flash requires schema-v6", &invalid)?;
            }
            AbilityKind::LinkedOpponentHandSize { amount } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 || *amount != 4 || !card.abilities.iter().any(|entry| matches!(
                    entry.kind, AbilityKind::Entry {
                        rule: np_program_mechanics::artifacts::EntryRule::ChooseOpponent {
                            changes_entry_controller: false,
                            counter_per_controlled_creature: None,
                        }
                    }
                )) {
                    return Err(invalid("fixed maximum requires its same-source chosen opponent"));
                }
            }
            AbilityKind::UnlimitedHandSize => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 5 {
                    return Err(invalid("hand-size authority requires schema-v5"));
                }
            }
            AbilityKind::UnlimitedHandSizeAllPlayers => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "all-player hand-size authority requires schema-v6", &invalid)?;
            }
            AbilityKind::FixedHandSize { maximum } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 || !matches!(*maximum, 2 | 8 | 10 | 20) {
                    return Err(invalid("unsupported fixed cleanup hand limit"));
                }
            }
            AbilityKind::HandSizeAdjustment {
                delta,
                player_scope: _,
            } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "hand-size adjustment requires schema-v6",
                    &invalid,
                )?;
                if *delta == 0
                    || !(-MAX_HAND_SIZE_ADJUSTMENT..=MAX_HAND_SIZE_ADJUSTMENT).contains(delta)
                {
                    return Err(invalid(
                        "hand-size adjustment delta must be non-zero and within bounds",
                    ));
                }
            }
            AbilityKind::TriggerMultiplier {
                additional_count,
                exclude_self: _,
                predicate: _,
            } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "trigger multiplier requires schema-v6",
                    &invalid,
                )?;
                if *additional_count < 1 || *additional_count > MAX_TRIGGER_MULTIPLIER_ADDITIONAL {
                    return Err(invalid(
                        "trigger multiplier additional_count must be between 1 and 16",
                    ));
                }
            }
            AbilityKind::TriggerMultiplierV2 { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "trigger multiplier v2 requires schema-v6",
                    &invalid,
                )?;
                rule.validate().map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::TriggerProhibition { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "trigger prohibition requires schema-v6",
                    &invalid,
                )?;
                rule.validate().map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::StaticActionPermission { permission } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if *permission == np_program_mechanics::permission_spec::static_permissions::StaticActionPermission::MayhemOwnLand
                    && (!land || card.token)
                {
                    return Err(invalid("land Mayhem requires a printed land source"));
                }
                check_schema_min(
                    version,
                    6,
                    "static action permission requires schema-v6",
                    &invalid,
                )?;
                np_program_mechanics::permission_spec::static_permissions::validate_static_permission(
                    *permission,
                )
                .map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::CastStaticRule { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "static cast rule requires schema-v6",
                    &invalid,
                )?;
                rule.validate().map_err(|e| invalid(e.message()))?;
            }
            AbilityKind::Activated { activation } => {
                if activation.access == np_program_mechanics::artifacts::ActivationAccess::BattlefieldAnyPlayer {
                    use np_program_mechanics::artifacts::ActivationTiming;
                    let valid_result = match activation.timing {
                        ActivationTiming::Priority => (!activation.cost.costs_mana() && matches!(ability.instructions.as_slice(), [
                            Operation::DestroySource,
                            Operation::ScheduleTurnSkip {
                                recipient: np_program_mechanics::artifacts::RecipientRef::Controller,
                                boundary: np_game_types::turn::SkippableBoundary::NextTurn,
                                count: 1, scope: np_program_mechanics::artifacts::instruction::TurnSkipScope::Next,
                            },
                        ])) || matches!(ability.instructions.as_slice(), [
                            Operation::MultiplyStats {
                                target: np_program_mechanics::artifacts::instruction::MultiplyStatsTarget::Source,
                                stat: np_program_mechanics::artifacts::instruction::MultipliedStat::Power,
                                factor: 2, keywords,
                            }
                        ] if keywords.is_empty()) || matches!(ability.instructions.as_slice(),
                            [Operation::SuppressSourceSelfPrevention { ability: rule }]
                            if matches!(activation.cost.mana.generic, 2 | 3)
                                && card.abilities.iter().any(|candidate|
                                    candidate.id == *rule && matches!(&candidate.kind,
                                        AbilityKind::DamageRule { rule } if rule.is_unconditional_self_prevention()))),
                        ActivationTiming::ActivatorsDrawStep =>
                            ability.instructions == [Operation::Draw { amount: 1 }],
                        ActivationTiming::AnyUpkeep => matches!(ability.instructions.as_slice(), [
                            Operation::RemoveCounters { target: None, count: 1, .. }
                        ]),
                        ActivationTiming::SourceOpponentsSorcery =>
                            ability.instructions == [Operation::DestroySource],
                        _ => false,
                    };
                    if version < 6 || !ability.targets.is_empty() || !ability.target_groups.is_empty()
                        || ability.has_mode_shape() || ability.costs.is_some() || !valid_result
                    {
                        return Err(invalid("public activation does not match its authorized timing and result"));
                    }
                }
                let spell_side_admitted = (version >= 4
                    && activation.access == np_program_mechanics::artifacts::ActivationAccess::CyclingHand)
                    || (version >= 5
                        && activation.access == np_program_mechanics::artifacts::ActivationAccess::OwnGraveyard)
                    || (version >= 6
                        && matches!(
                            activation.access,
                            np_program_mechanics::artifacts::ActivationAccess::GraveyardOwner
                                | np_program_mechanics::artifacts::ActivationAccess::ExileOwner
                                | np_program_mechanics::artifacts::ActivationAccess::HandOwner
                                | np_program_mechanics::artifacts::ActivationAccess::HandOrCommandOwner
                        ));
                if instant_or_sorcery && !spell_side_admitted {
                    return Err(invalid(
                        "spell-side activated ability has no admitted source scope",
                    ));
                }
                activation
                    .validate_for_version(ability.costs.as_ref(), version)
                    .map_err(invalid)?;
                if activation.requirements.mana_life_gain
                    == Some(np_program_mechanics::artifacts::activation_requirements::ManaLifeGain::TwoAfterSourceSacrifice)
                    && (!card.token || !card.subtypes.is_empty()
                        || !crate::token::is_exact_ability_token_for_pack(card, version))
                {
                    return Err(invalid("sacrificial mana life gain requires its exact artifact token source"));
                }
                if activation.requirements.pay_mana_of_source_chosen_color
                    || activation.requirements.source_payment == Some(
                        np_program_mechanics::artifacts::activation_requirements::ActivationSourcePayment::CommanderIdentityLife)
                {
                    let draw_count = if activation.requirements.pay_mana_of_source_chosen_color { 2 } else { 1 };
                    if !ability.targets.is_empty() || !ability.target_groups.is_empty()
                        || ability.has_mode_shape() || ability.instructions != [Operation::Draw { amount: draw_count }]
                        || (draw_count == 2 && !has_color_designation)
                    {
                        return Err(invalid("draw payment requires its exact controller result and designation source"));
                    }
                }
                if activation.requirements.local_mana_adjustment.as_ref()
                    .is_some_and(|adjustment| adjustment.scaling.is_target_creature_power())
                {
                    let mut common = activation.requirements.clone();
                    common.local_mana_adjustment = None;
                    common.attachment = common.attachment.filter(|attachment|
                        *attachment != np_program_mechanics::artifacts::activation_requirements::AttachmentActivation::Equip);
                    let creature = matches!(ability.targets.as_slice(), [TargetRequirement::Creature])
                        || matches!(ability.targets.as_slice(), [TargetRequirement::Object { predicate }]
                            if predicate.zones == [Zone::Battlefield]
                                && (predicate.types_any == [CardType::Creature]
                                    || predicate.types_all.contains(&CardType::Creature)));
                    if !creature || !ability.target_groups.is_empty() || ability.has_mode_shape()
                        || ability.costs.is_some() || !common.is_empty()
                        || activation.access != np_program_mechanics::artifacts::ActivationAccess::BattlefieldController
                        || activation.result != ActivationResult::Stack || activation.spend_restriction.is_some()
                        || activation.cost.has_non_mana_payment()
                        || activation.cost.discard_source || activation.cost.exile_source
                        || activation.cost.untap_source || activation.cost.sacrifice_source
                    {
                        return Err(invalid("target power price requires one independent battlefield creature target and a fixed mana price"));
                    }
                }
                if activation.requirements.source_payment == Some(
                    np_program_mechanics::artifacts::activation_requirements::ActivationSourcePayment::PlaceMinusOneMinusOne,
                ) && (!card.card_types.contains(&CardType::Creature)
                    || !ability.targets.is_empty()
                    || !ability.target_groups.is_empty()
                    || ability.has_mode_shape()
                    || ability.instructions.as_slice() != [Operation::UntapSource])
                {
                    return Err(invalid("source counter placement price requires exactly self untap"));
                }
                if version < 4
                    && (activation.access != np_program_mechanics::artifacts::ActivationAccess::BattlefieldController
                        || activation.spend_restriction.is_some())
                {
                    return Err(invalid(
                        "activation access or spend restriction requires schema-v4",
                    ));
                }
                if version < 5
                    && (!activation.requirements.is_empty()
                        || activation.access == np_program_mechanics::artifacts::ActivationAccess::OwnGraveyard)
                {
                    return Err(invalid(
                        "conditional or graveyard activation requires schema-v5",
                    ));
                }
                if version < 6
                    && (activation.requirements.requires_v6()
                        || activation.cost.requires_v6()
                        || activation.access.is_owner_zone_v6())
                {
                    return Err(invalid(
                        "activation requirement, cost or owner-zone access requires schema-v6",
                    ));
                }
                if activation.cost.loyalty_delta.is_some()
                    && !card.has_type(CardType::Planeswalker)
                {
                    return Err(invalid("loyalty activation requires a planeswalker source"));
                }
                if activation.cost.crew_power.is_some() && !card.has_type(CardType::Artifact) {
                    return Err(invalid("crew activation requires an artifact vehicle source"));
                }
                if matches!(activation.requirements.attachment,
                    Some(np_program_mechanics::artifacts::activation_requirements::AttachmentActivation::ReconfigureAttach
                        | np_program_mechanics::artifacts::activation_requirements::AttachmentActivation::ReconfigureUnattach))
                    && reconfigure.is_none()
                {
                    return Err(invalid("Reconfigure requires a closed attach/unattach pair"));
                }
                match &activation.result {
                    ActivationResult::Mana(output) => {
                        if let np_program_mechanics::artifacts::ManaOutput::Quantity { quantity } = output {
                            if version < 6 {
                                return Err(invalid("dynamic mana output requires schema-v6"));
                            }
                            check_quantity_version(
                                quantity,
                                version,
                                "dynamic mana quantity requires schema-v4 or schema-v5",
                                "dynamic mana quantity requires schema-v6",
                                &invalid,
                            )?;
                        }
                        if let np_program_mechanics::artifacts::ManaOutput::StorageSplit { .. } = output {
                            if version < 6 {
                                return Err(invalid("storage split mana output requires schema-v6"));
                            }
                            output.validate().map_err(&invalid)?;
                        }
                        if let np_program_mechanics::artifacts::ManaOutput::Combination { .. } = output {
                            if version < 6 {
                                return Err(invalid("combination mana output requires schema-v6"));
                            }
                            output.validate().map_err(&invalid)?;
                        }
                        if matches!(
                            output,
                            np_program_mechanics::artifacts::ManaOutput::LandPotential { .. }
                                | np_program_mechanics::artifacts::ManaOutput::LandPlayThisTurn { .. }
                        ) {
                            if version < 6 {
                                return Err(invalid(
                                    "land potential or land-play mana output requires schema-v6",
                                ));
                            }
                            output.validate().map_err(&invalid)?;
                        }
                        if let np_program_mechanics::artifacts::ManaOutput::Scalar { amount, .. } = output {
                            if version < 6 {
                                return Err(invalid("scalar mana output requires schema-v6"));
                            }
                            output.validate().map_err(&invalid)?;
                            match amount {
                                np_program_ir::artifacts::activation::ScalarManaAmount::ControlledDefenderCombination
                                | np_program_ir::artifacts::activation::ScalarManaAmount::SourcePowerCombination => {
                                    if activation.live_allocation().is_none() {
                                        return Err(invalid("live mana amount requires its allocation domain"));
                                    }
                                    activation.validate_for_version(ability.costs.as_ref(), version)
                                        .map_err(invalid)?;
                                }
                                np_program_ir::artifacts::activation::ScalarManaAmount::BasicLandTypeCombination
                                | np_program_ir::artifacts::activation::ScalarManaAmount::PublicBoard(_) => {
                                    if !activation.cost.tap_source || activation.cost.sacrifice_source
                                        || activation.cost.costs_mana() || activation.cost.has_non_mana_payment()
                                        || !activation.requirements.is_empty() || ability.costs.is_some()
                                        || activation.spend_restriction.is_some()
                                    {
                                        return Err(invalid("domain combination requires an unmodified tap"));
                                    }
                                }
                                np_program_ir::artifacts::activation::ScalarManaAmount::Quantity { quantity } => {
                                    check_quantity_version(
                                        quantity,
                                        version,
                                        "scalar mana quantity requires schema-v4 or schema-v5",
                                        "scalar mana quantity requires schema-v6",
                                        &invalid,
                                    )?;
                                }
                                np_program_ir::artifacts::activation::ScalarManaAmount::PaidSacrificeManaValue => {
                                    let sac_count = ability
                                        .costs
                                        .as_ref()
                                        .map(|spec| {
                                            spec.objects
                                                .iter()
                                                .filter(|cost| {
                                                    matches!(
                                                        cost,
                                                        np_program_mechanics::artifacts::cost::ObjectCost::Sacrifice { .. }
                                                    ) || matches!(
                                                        cost,
                                                        np_program_mechanics::artifacts::cost::ObjectCost::Selected { term }
                                                            if term.operation == np_program_mechanics::artifacts::selected_cost::SelectedOperation::Sacrifice
                                                                && term.count == 1
                                                    )
                                                })
                                                .count()
                                        })
                                        .unwrap_or(0);
                                    if sac_count != 1 {
                                        return Err(invalid(
                                            "paid sacrifice mana value requires exactly one single-object sacrifice cost",
                                        ));
                                    }
                                }
                            }
                        }
                        if matches!(output, np_program_mechanics::artifacts::ManaOutput::ChosenColor)
                            && (version < 5 || !has_color_designation)
                        {
                            return Err(invalid(
                                "chosen color mana requires the same source's V5 entry designation",
                            ));
                        }
                        if matches!(output, np_program_mechanics::artifacts::ManaOutput::ChosenColorOption { .. })
                            && (version < 6 || !has_color_designation)
                        {
                            return Err(invalid(
                                "chosen color mana option requires the same source's V6 entry designation",
                            ));
                        }
                        mana_count += 1;
                        unit_mana_alternatives &= output.unit_alternatives();
                        if !ability.targets.is_empty() || !ability.instructions.is_empty() {
                            return Err(invalid(
                                "mana activation contains a nonmana instruction or target",
                            ));
                        }
                    }
                    ActivationResult::Stack
                        if ability.instructions.is_empty()
                            && !(version >= 6 && !ability.modes.is_empty()) =>
                    {
                        return Err(invalid("activated ability has no executable instructions"));
                    }
                    ActivationResult::Stack
                        if !activation.cost.costs_mana()
                            && !activation.cost.reserves_source()
                            && !activation.cost.has_non_mana_payment()
                            && activation.requirements.source_counter.is_none()
                            && activation.requirements.price_options.is_empty()
                            && ability
                                .costs
                                .as_ref()
                                .is_none_or(|cost| cost.objects.is_empty())
                            && !(version >= 4 && has_equip && ordinary_equip(ability))
                            && !(version >= 6 && matches!(activation.access,
                                np_program_mechanics::artifacts::ActivationAccess::BattlefieldController
                                | np_program_mechanics::artifacts::ActivationAccess::BattlefieldAnyPlayer
                            )) =>
                    {
                        return Err(invalid(
                            "zero stack payment requires the exact V4 ordinary Equip result or schema-v6 battlefield activation",
                        ));
                    }
                    ActivationResult::Stack => {}
                }
            }
            AbilityKind::Triggered { event } => {
                if event.subscriptions().iter().any(|sub| matches!(
                    &sub.timing, np_program_mechanics::event_spec::Timing::SourceTransformedInto { name }
                        if Some(name.as_str()) != transform_face_name
                )) {
                    return Err(invalid("source transform trigger names a different face"));
                }
                if ability.all_instruction_bodies().into_iter().flatten().any(|operation|
                    matches!(operation, Operation::RecycleGraveyardsIntoLibraries {
                        players: np_program_mechanics::artifacts::RecipientRef::OccurrenceOwner, ..
                    })) && (version < 6 || !is_library_self_recycle(ability, event))
                {
                    return Err(invalid("arrival-owner recycle requires a library-to-own-graveyard trigger"));
                }
                if dungeon != matches!(event, TriggerEvent::DungeonRoom { .. } | TriggerEvent::Initiative { .. }) {
                    return Err(invalid("dungeon or Initiative trigger outside its catalog owner"));
                }
                if matches!(event, TriggerEvent::ControllerCastTargetingPermanent)
                    && (version != 6 || !creature || ability.costs.is_some() || ability.has_mode_shape()
                        || !ability.targets.is_empty() || !ability.target_groups.is_empty()
                        || ability.instructions != [Operation::Incubate {
                            amount: np_program_mechanics::artifacts::quantity::AmountExpr::Fixed(2), repetitions: 1,
                        }])
                {
                    return Err(invalid("permanent-target cast trigger requires its fixed incubate result"));
                }
                if matches!(event, TriggerEvent::SelfKickedSpellCast)
                    && (version != 6 || !crate::source_slots::cast_payments::has_kicked_cast_land_exile(card))
                {
                    return Err(invalid("kicked cast land exile requires its own fixed mana kicker and target"));
                }
                if matches!(event, TriggerEvent::SelfSpellCastAfterPriorCast) {
                    use np_program_mechanics::artifacts::instruction::{StackCopySource, StackCopyTargetMode};
                    if version != 6 || !creature || !ability.targets.is_empty() || !ability.target_groups.is_empty()
                        || ability.has_mode_shape() || ability.costs.is_some()
                        || !matches!(ability.instructions.as_slice(), [Operation::CopyStackItem {
                            source: StackCopySource::EventSpellCopySource,
                            target_mode: StackCopyTargetMode::RetainTargetsOnly,
                        }])
                        || !card.spell_ability().is_some_and(|spell| spell.targets.is_empty()
                            && !spell.has_mode_shape() && spell.costs.is_none())
                    {
                        return Err(invalid("prior-cast copying requires its own fixed-price creature spell"));
                    }
                }
                if (instant_or_sorcery
                    && !matches!(
                        event,
                        TriggerEvent::DelayedBoundary
                            | TriggerEvent::SelfDiscardedByOpponentEffect
                            | TriggerEvent::SelfCardDiscarded
                            | TriggerEvent::SelfMutated
                            | TriggerEvent::SelfClassLevelChanged { .. }
                            | TriggerEvent::SelfRoomUnlocked { .. }
                    )
                    && !(version >= 6
                        && matches!(event, TriggerEvent::SelfSpellCast)
                        && ability.targets.is_empty()
                        && ability.target_groups.is_empty()
                        && !ability.has_mode_shape()
                        && ability.costs.is_none()
                        && matches!(ability.instructions.as_slice(), [Operation::OfferLifeToCounterCast { .. }]
                            | [Operation::CastFromTopLibrary {
                                plan: np_program_mechanics::artifacts::instruction::TopLibraryCast::RevealFourSharedName,
                            }]))
                    && !matches!(
                        event,
                        TriggerEvent::Subscription(sub)
                            if matches!(sub.timing, np_program_mechanics::event_spec::Timing::Cycled)
                                || (sub.source == np_program_mechanics::event_spec::SourceRoster::Graveyard
                                    && match ability.instructions.as_slice() {
                                        [Operation::ReturnSourceToHand] => true,
                                        [Operation::OptionalControlled { optional }] => {
                                            optional.actor == np_program_mechanics::artifacts::RecipientRef::Controller
                                                && matches!(
                                                    optional.body.as_slice(),
                                                    [Operation::ReturnSourceToHand]
                                                )
                                        }
                                        [Operation::OfferOptionalManaPayment {
                                            payer,
                                            then_body,
                                            else_body,
                                            ..
                                        }] => {
                                            *payer == np_program_mechanics::artifacts::RecipientRef::Controller
                                                && else_body.is_empty()
                                                && matches!(
                                                    then_body.as_slice(),
                                                    [Operation::ReturnSourceToHand]
                                                )
                                        }
                                        _ => false,
                                    })
                    )
                    && !(version >= 6
                        && matches!(event, TriggerEvent::EncodedCombatDamage)
                        && np_program_mechanics::vocabulary::cipher::cipher_trigger(card) == Some(ability))
                    && !(version >= 6 && is_library_self_recycle(ability, event))
                    && !(version >= 6 && ability.targets.is_empty() && ability.target_groups.is_empty()
                        && !ability.has_mode_shape() && ability.costs.is_none()
                        && matches!(event, TriggerEvent::Subscription(sub)
                            if matches!(&sub.timing, np_program_mechanics::event_spec::Timing::CounterRemoved {
                                exile_source: true, owner_only: true, .. }))
                        && card.abilities.iter().any(|a| matches!(&a.kind, AbilityKind::CastPermission {
                            permission: np_program_mechanics::artifacts::cast_permissions::CastPermission::Suspend { .. } }))
                        && matches!(ability.instructions.as_slice(), [Operation::Library {
                            instruction: np_program_mechanics::artifacts::LibraryInstruction::Surveil { count: 1 } }]))
                    && !(version >= 6
                        && ability.is_recover_trigger()
                        && matches!(
                            ability.instructions.as_slice(),
                            [Operation::OfferOptionalManaPayment { .. }]
                        )))
                    || (ability.instructions.is_empty() && ability.modes.is_empty())
                    || !event.is_closed()
                    || (version < 4 && event.requires_v4())
                    || (version < 5 && event.requires_v5())
                    || (version < 6 && event.requires_v6())
                    || (event.requires_equipment() && !equipped_source)
                {
                    return Err(invalid("unsupported triggered ability form"));
                }
                if let Some(role) = event.soulbond_role() {
                    use np_program_mechanics::artifacts::trigger::SoulbondRole;

                    let slot = match role {
                        SoulbondRole::OwnEntry => 0,
                        SoulbondRole::OtherEntry => 1,
                    };
                    if version < 6
                        || !creature
                        || !ability.targets.is_empty()
                        || !ability.target_groups.is_empty()
                        || ability.costs.is_some()
                        || !ability.modes.is_empty()
                        || !matches!(ability.instructions.as_slice(), [Operation::SoulbondChoice])
                        || std::mem::replace(&mut soulbond_slots[slot], true)
                    {
                        return Err(invalid(
                            "Soulbond requires one exact optional choice for each authored entry role",
                        ));
                    }
                }
            }
            AbilityKind::Continuous { modifier } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                modifier
                    .validate()
                    .map_err(|error| invalid(&error.to_string()))?;
                if version < 4 && modifier.requires_v4() {
                    return Err(invalid("continuous modifier requires schema-v4"));
                }
                if version < 5 && modifier.requires_v5() {
                    return Err(invalid("continuous modifier requires schema-v5"));
                }
                if version < 6 && modifier.requires_v6() {
                    return Err(invalid("continuous modifier requires schema-v6"));
                }
                validate_recipient_binding(
                    &modifier.recipients,
                    version,
                    has_color_designation,
                    has_creature_type_designation,
                    attachment_form_for(&modifier.recipients),
                    &invalid,
                )?;
            }
            AbilityKind::StaticCastPaymentGrant { .. } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "Static payment grants require schema-v6", &invalid)?;
            }
            AbilityKind::UntappedSpellManaFloor { minimum } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "Spell mana floor requires schema-v6", &invalid)?;
                if *minimum != 3 || !card.card_types.contains(&CardType::Artifact) {
                    return Err(invalid("Spell mana floor requires the fixed untapped artifact rule"));
                }
            }
            AbilityKind::CastCost { modifier } => {
                check_static_shell(
                    instant_or_sorcery && !modifier.applies_to_self,
                    ability,
                    &invalid,
                )?;
                modifier.validate().map_err(invalid)?;
                if matches!(modifier.rule, Some(np_program_mechanics::artifacts::action_targets::CastPriceRule::ChosenCreatureType { .. }))
                    && !has_creature_type_designation
                {
                    return Err(invalid("chosen creature-type price requires the same source's entry designation"));
                }
                if version < 6 && modifier.requires_v6() {
                    return Err(invalid("cast cost modifier requires schema-v6"));
                }
                use np_program_mechanics::artifacts::object_predicate::{StackItemFilter, TargetPredicateFilter};
                use np_program_mechanics::artifacts::action_targets::CastPriceRule;
                if matches!(modifier.rule, Some(CastPriceRule::AuraOnAttachedObject))
                    && card.aura_enchant.is_none()
                {
                    return Err(invalid("attached-object spell price requires its intrinsic Aura attachment"));
                }
                if (matches!(modifier.rule, Some(CastPriceRule::InstantOrSorceryTargetColors { .. }))
                    || modifier.target_condition.as_ref().is_some_and(|condition| matches!(
                        condition.target_predicate,
                        Some(TargetPredicateFilter::StackItem(StackItemFilter::TargetsControlledCreatureWithPowerAtLeast(_))),
                    ))) && !card.spell_ability().is_some_and(|spell|
                    matches!(spell.targets.as_slice(), [TargetRequirement::StackSpell { .. }
                        | TargetRequirement::StackSpellOrAbility { .. }])
                    && spell.target_groups.is_empty() && !spell.has_mode_shape() && spell.costs.is_none())
                {
                    return Err(invalid("stack target reduction requires an independent fixed-price spell with one stack target"));
                }
                let disallowed_v5_qualifier = if version >= 6 {
                    predicate_requires_v5_outside_keywords(&modifier.predicate)
                } else {
                    modifier.predicate.requires_v5()
                };
                if disallowed_v5_qualifier {
                    return Err(invalid(
                        "cast price qualifier is outside this versioned prospective source scope",
                    ));
                }
                if let Some(quantity) = &modifier.quantity {
                    check_quantity_version(
                        quantity,
                        version,
                        "cast price qualifier is outside this versioned prospective source scope",
                        "cast cost quantity requires schema-v6",
                        &invalid,
                    )?;
                }
                if modifier.predicate.zones != [Zone::Stack] {
                    return Err(invalid(
                        "cast cost predicate requires a prospective stack subject",
                    ));
                }
                validate_predicate_versions(
                    &modifier.predicate,
                    version,
                    "cast cost modifier requires schema-v4",
                    "cast price qualifier is outside this versioned prospective source scope",
                    "cast cost predicate requires schema-v6",
                    &invalid,
                )?;
            }
            AbilityKind::DamageRule { rule } => {
                if matches!(rule, np_program_mechanics::artifacts::DamageRule::DoubleControlledChosenTypeDamage)
                    && !has_creature_type_designation
                {
                    return Err(invalid("chosen type damage needs its own entry designation"));
                }
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                rule.validate_for_version(version)
                    .map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::Entry { rule } => {
                let shell_forbidden = instant_or_sorcery
                    && !matches!(
                        rule,
                        np_program_mechanics::artifacts::EntryRule::MadnessDiscard { .. }
                            | np_program_mechanics::artifacts::EntryRule::SelfGraveyardShuffle
                            | np_program_mechanics::artifacts::EntryRule::DrawReplacement {
                                rule: np_program_mechanics::artifacts::DrawReplacementRule::Dredge { .. }
                            }
                    );
                check_static_shell(shell_forbidden, ability, &invalid)?;
                validate_entry_rule(card, rule, version, has_kicker, &mut entry_axes, &invalid)?;
            }
            AbilityKind::CharacteristicDefinition { definition } => {
                use np_program_mechanics::artifacts::program::CharacteristicDefinition;
                let color_definition = matches!(definition,
                    CharacteristicDefinition::AllColors | CharacteristicDefinition::Colorless);
                let compatible = match definition {
                    CharacteristicDefinition::AllColors | CharacteristicDefinition::Colorless => true,
                    CharacteristicDefinition::AdditionalPartyTypes => creature,
                    CharacteristicDefinition::AllNonbasicLandTypes => land && !card.basic,
                };
                let definitions = card.abilities.iter().filter(|other| matches!(&other.kind,
                    AbilityKind::CharacteristicDefinition { definition: candidate }
                    if candidate == definition || (color_definition && matches!(candidate,
                        CharacteristicDefinition::AllColors | CharacteristicDefinition::Colorless))));
                if version != 6 || card.token || (!color_definition && card.layout != np_program_mechanics::artifacts::CardLayout::Single)
                    || !compatible || !ability.has_no_extras() || ability.has_mode_shape()
                    || !ability.target_groups.is_empty() || definitions.count() != 1
                {
                    return Err(invalid("characteristic definition requires its exact, unique face source"));
                }
            }
            AbilityKind::StatDefinition { definition } => {
                let vehicle_stat_ok =
                    version >= 6 && (is_artifact_vehicle(card) || is_artifact_spacecraft(card));
                check_static_shell(
                    instant_or_sorcery || (!creature && !vehicle_stat_ok),
                    ability,
                    &invalid,
                )?;
                definition
                    .validate()
                    .map_err(|error| invalid(&error.to_string()))?;
                if version < 6 && (definition.offset != 0 || definition.requires_v6()) {
                    return Err(invalid("stat definition offset or option requires schema-v6"));
                }
                check_quantity_version(
                    &definition.quantity,
                    version,
                    "stat definition requires schema-v4 or schema-v5",
                    "stat quantity requires schema-v6",
                    &invalid,
                )?;
            }
            AbilityKind::QualifiedContinuous { modifier } => {
                use np_program_mechanics::artifacts::protection::ProtectionQuality;
                if modifier.protection.iter().any(ProtectionQuality::is_attachment_exception)
                    && (!aura || !card.aura_enchant.as_ref().is_some_and(|restriction| {
                        restriction.predicate.as_ref() == Some(&np_program_mechanics::artifacts::attachment::creature_predicate(
                            np_program_mechanics::artifacts::ControllerRelation::Any, true,
                        ))
                    }))
                {
                    return Err(invalid("protection exception requires Enchant creature"));
                }
                if modifier.protection.iter().any(|quality| matches!(quality,
                    ProtectionQuality::AttachedSourceChosenColor
                    | ProtectionQuality::AttachedSourceChosenColorRetainExisting))
                    && !card.abilities.iter().any(|candidate| matches!(
                        candidate.kind, AbilityKind::Entry { rule: np_program_mechanics::artifacts::EntryRule::ChooseColor }
                    ))
                {
                    return Err(invalid("chosen color protection requires a color entry choice"));
                }
                let kindred_changeling_ok = version >= 6
                    && card.has_type(CardType::Kindred)
                    && matches!(
                        modifier.base.recipients,
                        np_program_mechanics::artifacts::continuous::RecipientBinding::SourceAllZones { .. }
                    )
                    && modifier.all_creature_types
                    && modifier.condition.is_none()
                    && modifier.granted_abilities.is_empty();
                check_static_shell(
                    instant_or_sorcery && !kindred_changeling_ok,
                    ability,
                    &invalid,
                )?;
                modifier
                    .validate(version)
                    .map_err(|error| invalid(&error.to_string()))?;
                check_cross_zone(modifier)?;
                if modifier.protection.contains(&np_program_mechanics::artifacts::protection::ProtectionQuality::SourceEntryColor)
                    && (!creature || !card.abilities.iter().any(|a| matches!(
                        a.kind, AbilityKind::Entry { rule:np_program_mechanics::artifacts::EntryRule::ChooseColor }
                    )))
                {
                    return Err(invalid("source protection lacks its creature entry color choice"));
                }
                if modifier.protection.contains(&ProtectionQuality::SourceEntryPlayer)
                    && (!creature || !card.abilities.iter().any(|candidate| matches!(candidate.kind,
                        AbilityKind::Entry { rule: np_program_mechanics::artifacts::EntryRule::ChoosePlayer { count: 1 } })))
                {
                    return Err(invalid("chosen player protection requires its own single player entry choice"));
                }
                if version < 4 && modifier.requires_v4() {
                    return Err(invalid("qualified modifier requires schema-v4"));
                }
                if version < 5 && modifier.requires_v5() {
                    return Err(invalid("qualified modifier requires schema-v5"));
                }
                validate_recipient_binding(
                    &modifier.base.recipients,
                    version,
                    has_color_designation,
                    has_creature_type_designation,
                    attachment_form_for(&modifier.base.recipients),
                    &invalid,
                )?;
            }
            AbilityKind::ImmediateManaRider { rider } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                validate_immediate_mana_rider(
                    card,
                    rider,
                    version,
                    has_color_designation,
                    &invalid,
                )?;
            }
            AbilityKind::BlockerRestriction { restriction } => {
                let vehicle_ok = version >= 6 && is_artifact_vehicle(card);
                check_static_shell(
                    instant_or_sorcery || (!creature && !vehicle_ok),
                    ability,
                    &invalid,
                )?;
                restriction
                    .validate(version)
                    .map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::AttackTax {
                scope: _,
                generic_per_attacker,
                enchantment_count,
            } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 {
                    return Err(invalid("attack tax requires schema-v6"));
                }
                if (*generic_per_attacker, *enchantment_count) == (None, false) {
                    return Err(invalid(
                        "attack tax requires a fixed generic cost or enchantment scaling",
                    ));
                }
            }
            AbilityKind::UntapStepRule { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 {
                    return Err(invalid("untap step rule requires schema-v6"));
                }
                if matches!(rule.rule, np_program_mechanics::artifacts::UntapStepRuleKind::ProhibitAttachedCreatureAlways)
                    && (!aura || !card.aura_enchant.as_ref().is_some_and(|enchant|
                        enchant.predicate.as_ref().is_some_and(|p| p.types_all == [CardType::Creature])))
                {
                    return Err(invalid("absolute attached untap restraint requires enchant creature"));
                }
                rule.validate()
                    .map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::ProhibitOpponentActivationsDuringControllerTurn => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 {
                    return Err(invalid("opponent activation restriction requires schema-v6"));
                }
            }
            AbilityKind::ConvertControllerManaLoss { color } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "Mana loss conversion requires schema-v6", &invalid)?;
                if !matches!(color, np_program_mechanics::artifacts::ManaColor::Colorless | np_program_mechanics::artifacts::ManaColor::Red) {
                    return Err(invalid("Mana loss conversion requires an authored color"));
                }
            }
            AbilityKind::RetainAllPlayersMana | AbilityKind::RetainControllerMana { .. } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 {
                    return Err(invalid("mana step retention requires schema-v6"));
                }
            }
            AbilityKind::TurnStepSkipRule { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 {
                    return Err(invalid("turn step skip rule requires schema-v6"));
                }
                rule.validate().map_err(invalid)?;
            }
            AbilityKind::DeckConstructionRule { rule } => {
                let allow_spell = matches!(
                    rule.rule,
                    np_program_mechanics::artifacts::DeckConstructionRuleKind::CopyLimit { .. }
                );
                check_static_shell(instant_or_sorcery && !allow_spell, ability, &invalid)?;
                if version < 6 {
                    return Err(invalid("deck construction rule requires schema-v6"));
                }
                rule.validate_for(card).map_err(invalid)?;
            }
            AbilityKind::GraveyardContinuous { modifier } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "graveyard-active continuous grant requires schema-v6",
                    &invalid,
                )?;
                modifier
                    .validate(version)
                    .map_err(|error| invalid(&error.to_string()))?;
                if !matches!(
                    modifier.base.recipients,
                    np_program_mechanics::artifacts::continuous::RecipientBinding::Battlefield { .. }
                ) {
                    return Err(invalid(
                        "graveyard continuous grant requires a battlefield recipient query",
                    ));
                }
                if modifier.base.modifier.power != 0 || modifier.base.modifier.toughness != 0 {
                    return Err(invalid(
                        "graveyard continuous grant does not admit power or toughness deltas",
                    ));
                }
                if modifier.form.is_some()
                    || !modifier.form_changes.is_empty()
                    || modifier.quantity.is_some()
                    || modifier.recipient_quantity.is_some()
                    || modifier.leveler_bands.is_some()
                    || modifier.station_symbols.is_some()
                    || modifier.control_change.is_some()
                {
                    return Err(invalid(
                        "graveyard continuous grant carries unsupported qualifiers",
                    ));
                }
                validate_recipient_binding(
                    &modifier.base.recipients,
                    version,
                    has_color_designation,
                    has_creature_type_designation,
                    attachment_form_for(&modifier.base.recipients),
                    &invalid,
                )?;
            }
            AbilityKind::QualifiedContinuousGroup { modifiers } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 || modifiers.len() < 2 {
                    return Err(invalid(
                        "ordered multiple continuous clauses require schema-v6",
                    ));
                }
                np_program_mechanics::artifacts::QualifiedContinuousModifier::validate_group(modifiers, version)
                    .map_err(|error| invalid(&error.to_string()))?;
                for modifier in modifiers {
                    check_cross_zone(modifier)?;
                    if matches!(modifier.base.recipients, RecipientBinding::SourceControlledAuraRecipient { .. }) {
                        return Err(invalid("controlled Aura setting requires a single static descriptor"));
                    }
                    validate_recipient_binding(
                        &modifier.base.recipients,
                        version,
                        has_color_designation,
                        has_creature_type_designation,
                        attachment_form_for(&modifier.base.recipients),
                        &invalid,
                    )?;
                }
            }
            AbilityKind::UmbraArmor => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 || !aura {
                    return Err(invalid("Umbra armor requires its exact V6 Aura"));
                }
            }
            AbilityKind::EquipGrant { grant } => {
                validate_equip_grant(
                    card,
                    ability,
                    grant,
                    instant_or_sorcery,
                    version,
                    &mut referenced_granted_equips,
                    &invalid,
                )?;
            }
            AbilityKind::GrantedEquip { activation } => {
                validate_granted_equip(
                    card,
                    ability,
                    activation,
                    instant_or_sorcery,
                    version,
                    &mut defined_granted_equips,
                    &invalid,
                )?;
            }
            AbilityKind::CommanderPermission { permission } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 || !crate::registration::commander_permission_valid_for(permission, card) {
                    return Err(invalid(
                        "commander permission requires a verified V6 legendary source",
                    ));
                }
            }
            AbilityKind::BandsWithOther {
                recipients,
                quality,
            } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                if version < 6 || !closed_bands_with_other(recipients, quality) {
                    return Err(invalid(
                        "qualified banding requires its exact authored V6 recipient scope",
                    ));
                }
            }
            AbilityKind::Ascend => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "ascend", &invalid)?;
            }
            AbilityKind::AddChosenCreatureTypeToSource => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "chosen self creature type requires schema V6", &invalid)?;
                if !card.has_type(np_program_mechanics::artifacts::CardType::Creature)
                    || card.abilities.iter().filter(|sibling| matches!(&sibling.kind,
                        AbilityKind::Entry { rule: np_program_mechanics::artifacts::EntryRule::ChooseCreatureType {
                            options, counter_per_controlled: None,
                        }} if options.is_empty())).count() != 1
                {
                    return Err(invalid("chosen self creature type needs one unrestricted type choice on its creature face"));
                }
            }
            AbilityKind::StartYourEngines => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "Start your engines!", &invalid)?;
            }
            AbilityKind::Daybound => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "daybound", &invalid)?;
            }
            AbilityKind::Nightbound => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "nightbound", &invalid)?;
            }
            AbilityKind::LegendRuleExemption { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "legend rule exemption requires schema-v6",
                    &invalid,
                )?;
                rule.validate().map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::ActivationCost { modifier } => {
                if version < 6 {
                    return Err(invalid("activation cost modifier requires schema-v6"));
                }
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                modifier.validate().map_err(invalid)?;
            }
            AbilityKind::CounterProhibition { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "counter prohibition requires schema-v6",
                    &invalid,
                )?;
                rule.validate().map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::ToughnessAssignment { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "toughness assignment requires schema-v6",
                    &invalid,
                )?;
                rule.validate().map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::AssignCombatDamageAsUnblocked => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "as-unblocked combat damage assignment requires schema-v6",
                    &invalid,
                )?;
            }
            AbilityKind::BattlefieldActivationBan { types_any, scope, opponents_only } => {
                use np_program_mechanics::artifacts::program::BattlefieldActivationBanScope;
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "battlefield activation ban requires schema-v6", &invalid)?;
                if types_any.is_empty()
                    || !types_any.windows(2).all(|pair| pair[0] < pair[1])
                    || types_any.iter().any(|ty| !matches!(ty, CardType::Artifact | CardType::Creature | CardType::Planeswalker))
                    || (*scope == BattlefieldActivationBanScope::Loyalty
                        && (types_any.as_slice() != [CardType::Planeswalker] || *opponents_only))
                {
                    return Err(invalid("battlefield activation ban lacks its exact source types or scope"));
                }
            }
            AbilityKind::ProhibitArtifactActivations
            | AbilityKind::PlayerActivationBan { .. }
            | AbilityKind::AllowControlledCreatureBoastTwice
            | AbilityKind::ControllerCannotLose
            | AbilityKind::ControllerCannotWin => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "static prohibition requires schema-v6", &invalid)?;
            }
            AbilityKind::AttachedActivationRule { .. } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "attached activation rule requires schema-v6",
                    &invalid,
                )?;
            }
            AbilityKind::AttachedGoad { .. } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "attached goad requires schema-v6",
                    &invalid,
                )?;
            }
            AbilityKind::EnlistAsAttacks { linked_program } => {
                use np_program_mechanics::event_spec::Timing;
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "Enlist requires schema-v6", &invalid)?;
                let companions = card.abilities.iter().filter(|candidate| {
                    candidate.id == *linked_program && matches!(&candidate.kind,
                        AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
                            if matches!(sub.timing, Timing::SelfEnlisted { reflexive: true }))
                }).count();
                let owners = card.abilities.iter().filter(|candidate| matches!(&candidate.kind,
                    AbilityKind::EnlistAsAttacks { linked_program: link } if link == linked_program)).count();
                if linked_program.is_empty() || linked_program.trim() != linked_program
                    || companions != 1 || owners != 1
                {
                    return Err(invalid("Enlist requires a unique linked reflexive program on this face"));
                }
            }
            AbilityKind::ExertAsAttacks { spec } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "exert-as-attacks requires schema-v6",
                    &invalid,
                )?;
                spec.validate().map_err(|error| invalid(error))?;
            }
            AbilityKind::TargetProhibition { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "target prohibition requires schema-v6",
                    &invalid,
                )?;
                rule.validate().map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::OpponentVentureLimit => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "venture limit requires schema-v6", &invalid)?;
            }
            AbilityKind::ControllerPlayerTargetProtection { .. } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "controller player target protection requires schema-v6",
                    &invalid,
                )?;
            }
            AbilityKind::Splice { spec } => {
                check_static_shell(false, ability, &invalid)?;
                if !instant_or_sorcery {
                    return Err(invalid("splice requires an instant or sorcery card"));
                }
                check_schema_min(version, 6, "splice requires schema-v6", &invalid)?;
                spec.validate().map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::TokenCreationReplacement { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "token creation replacement requires schema-v6",
                    &invalid,
                )?;
                rule.validate().map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::LifeReplacement { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "life replacement requires schema-v6",
                    &invalid,
                )?;
                rule.validate().map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::ActionPermissionRule { rule } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "action permission rule requires schema-v6",
                    &invalid,
                )?;
                rule.validate().map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::OpeningHandReveal { timing } => {
                if instant_or_sorcery
                    || !ability.targets.is_empty()
                    || ability.costs.is_some()
                    || !ability.modes.is_empty()
                    || ability.mode_count.is_some()
                    || ability.instructions.is_empty()
                {
                    return Err(invalid(
                        "opening-hand reveal requires non-empty scheduled instructions and no targets, costs, or modes",
                    ));
                }
                check_schema_min(
                    version,
                    6,
                    "opening-hand reveal requires schema-v6",
                    &invalid,
                )?;
                timing.validate().map_err(|error| invalid(&error.to_string()))?;
            }
            AbilityKind::MaxSpeedScope { child_ability_id } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(version, 6, "Max Speed scope requires schema-v6", &invalid)?;
                let parents = card.abilities.iter().filter(|sibling| {
                    matches!(&sibling.kind, AbilityKind::MaxSpeedScope { child_ability_id: id } if id == child_ability_id)
                }).count();
                let mut children = card.abilities.iter().filter(|sibling| &sibling.id == child_ability_id);
                let supported = children.next().is_some_and(|sibling| match &sibling.kind {
                    AbilityKind::Activated { activation } =>
                        activation.requirements.condition == Some(np_program_mechanics::artifacts::quantity::PublicCondition::ControllerMaxSpeed),
                    AbilityKind::Triggered { .. } | AbilityKind::CastCost { .. } | AbilityKind::DamageRule { .. }
                    | AbilityKind::CastPermission {
                        permission: np_program_mechanics::artifacts::CastPermission::PrintedPublicZones { requires_max_speed: true, .. },
                    } => true,
                    AbilityKind::Entry { rule: np_program_mechanics::artifacts::EntryRule::DrawReplacement {
                        rule: np_program_mechanics::artifacts::DrawReplacementRule::MultiplyDraws { .. },
                    } } => true,
                    _ => false,
                });
                if !supported || children.next().is_some() || parents != 1 {
                    return Err(invalid("Max Speed must name one supported sibling bound by one scope"));
                }
            }
            AbilityKind::ClassLevelScope {
                minimum_level,
                child_ability_ids,
            } => {
                check_static_shell(instant_or_sorcery, ability, &invalid)?;
                check_schema_min(
                    version,
                    6,
                    "class level scope requires schema-v6",
                    &invalid,
                )?;
                if !matches!(minimum_level, 2 | 3) {
                    return Err(invalid("class level scope minimum_level must be 2 or 3"));
                }
                if child_ability_ids.is_empty() {
                    return Err(invalid("class level scope child_ability_ids cannot be empty"));
                }
                let mut seen = std::collections::BTreeSet::new();
                for child_id in child_ability_ids {
                    let valid_prefix = child_id.strip_prefix(&card.id).is_some_and(|suffix| {
                        suffix.starts_with(':')
                            && suffix.len() > 1
                            && !suffix.contains(char::is_control)
                    });
                    if child_id.trim().is_empty()
                        || !valid_prefix
                        || child_id == &ability.id
                        || !seen.insert(child_id.as_str())
                    {
                        return Err(invalid(
                            "class level scope child_ability_ids must be unique valid sibling ability IDs",
                        ));
                    }
                }
            }
        }
        if ability
            .instructions
            .iter()
            .any(|instruction| matches!(instruction, Operation::AttachSource { .. }))
            && !(version >= 6 && matches!(&ability.kind, AbilityKind::GrantedEquip { .. }))
            && !(version >= 6 && equipped_source && opponent_attachment_activation(ability))
            && (!has_equip
                || !(matches!(&ability.kind, AbilityKind::Activated { activation }
                if activation.timing == ActivationTiming::Sorcery)
                    || version >= 3
                        && matches!(
                            &ability.kind,
                            AbilityKind::Triggered {
                                event: TriggerEvent::SelfEnteredBattlefield
                            }
                        )
                    || version >= 6
                        && matches!(
                            &ability.kind,
                            AbilityKind::Activated { .. } | AbilityKind::Triggered { .. }
                        )))
        {
            return Err(invalid(
                "Equip instruction requires an admitted Equipment activation",
            ));
        }
    }
    if defined_granted_equips != referenced_granted_equips {
        return Err(invalid(
            "granted Equip ability definitions must exactly match EquipGrant bindings",
        ));
    }
    if soulbond_slots[0] != soulbond_slots[1] {
        return Err(invalid(
            "Soulbond lacks an authenticated sibling entry role",
        ));
    }
    let nonmana_land = land
        && !card.basic
        && ((version >= 4
            && matches!(card.abilities.as_slice(), [ability] if nonmana_search_land_for_version(ability, version)))
            || (version >= 6
                && !card.abilities.is_empty()
                && card.abilities.iter().all(|ability| {
                    matches!(
                        ability.kind,
                        AbilityKind::Activated { .. }
                            | AbilityKind::Triggered { .. }
                            | AbilityKind::Continuous { .. }
                            | AbilityKind::QualifiedContinuous { .. }
                            | AbilityKind::QualifiedContinuousGroup { .. }
                            | AbilityKind::BandsWithOther { .. }
                            | AbilityKind::GraveyardContinuous { .. }
                            | AbilityKind::DamageRule { .. }
                            | AbilityKind::Entry { .. }
                            | AbilityKind::CastCost { .. }
                            | AbilityKind::ActivationCost { .. }
                            | AbilityKind::AttackTax { .. }
                            | AbilityKind::UntapStepRule { .. }
                            | AbilityKind::ProhibitOpponentActivationsDuringControllerTurn
                            | AbilityKind::ConvertControllerManaLoss { .. }
                            | AbilityKind::RetainAllPlayersMana
                            | AbilityKind::RetainControllerMana { .. }
                            | AbilityKind::TurnStepSkipRule { .. }
                            | AbilityKind::DeckConstructionRule { .. }
                            | AbilityKind::StaticActionPermission { .. }
                            | AbilityKind::CastStaticRule { .. }
                            | AbilityKind::UnlimitedHandSize
                            | AbilityKind::UnlimitedHandSizeAllPlayers
                            | AbilityKind::FixedHandSize { .. }
                            | AbilityKind::ConditionalTriggerGrant { .. } | AbilityKind::ControlledEnchantmentAnimation | AbilityKind::LastLinkedCreature | AbilityKind::OwnedCreatureFlash | AbilityKind::CascadeGrant { .. } | AbilityKind::LinkedOpponentHandSize { .. } | AbilityKind::HandSizeAdjustment { .. }
                            | AbilityKind::ConditionalFlashKeyword { .. }
                            | AbilityKind::TriggerMultiplier { .. }
                            | AbilityKind::TriggerMultiplierV2 { .. }
                            | AbilityKind::TriggerProhibition { .. }
                            | AbilityKind::LegendRuleExemption { .. }
                            | AbilityKind::CounterProhibition { .. }
                            | AbilityKind::ToughnessAssignment { .. }
                            | AbilityKind::AssignCombatDamageAsUnblocked
                            | AbilityKind::ProhibitArtifactActivations
                            | AbilityKind::BattlefieldActivationBan { .. }
                            | AbilityKind::PlayerActivationBan { .. }
                            | AbilityKind::AllowControlledCreatureBoastTwice
                            | AbilityKind::ControllerCannotLose
                            | AbilityKind::ControllerCannotWin
                            | AbilityKind::AttachedActivationRule { .. }
                            | AbilityKind::AttachedGoad { .. }
                            | AbilityKind::ExertAsAttacks { .. }
                            | AbilityKind::EnlistAsAttacks { .. }
                            | AbilityKind::TargetProhibition { .. }
                            | AbilityKind::OpponentVentureLimit
                            | AbilityKind::ControllerPlayerTargetProtection { .. }
                            | AbilityKind::TokenCreationReplacement { .. }
                            | AbilityKind::LifeReplacement { .. }
                            | AbilityKind::ActionPermissionRule { .. }
                            | AbilityKind::OpeningHandReveal { .. }
                    )
                })));
    if version >= 5 && land && !distinct_intrinsic_mana(card, mana_count) {
        return Err(invalid(
            "multiple basic land subtypes require exact distinct intrinsic mana abilities",
        ));
    }
    if spell_count != usize::from(!land && !card.token && !uncastable_back && !dungeon)
        || (land && mana_count == 0 && !nonmana_land)
        || (version < 6 && mana_count > 1 && !unit_mana_alternatives)
        || (overload_body && spell_count != 1)
        || (cleave_body && spell_count != 1)
    {
        return Err(invalid("missing or duplicated card-form semantics"));
    }
    if let Some(cost) = card.mana_cost {
        if !mana_colors_in_identity(cost, &card.color_identity) {
            return Err(invalid(
                "printed mana cost is inconsistent with its color identity",
            ));
        }
    }
    validate_delayed_trigger_companions(card, version, &invalid)?;
    validate_class_level_scopes(card, version, &invalid)?;
    Ok(())
}

