//! Dispatch captured abilities to their existing mechanic owners and assemble modal bodies.

use super::card_header::ParsedHeader;
use super::{
    AbilityIR, LoweringContext, LoweringError, LoweringResult,
    action_permission_rules, activations, attachments, awaken, battles_vehicles, bestow_granted,
    cases, cast_permissions, choose_option, combat_block_rules, combat_restrictions, context,
    continuous, costs, damage_rules, deck_construction, delayed_trigger, entry, first_draw_reveal,
    gain_control, instructions, keyword_dispatch, layouts_extra, life_replacement, linked_exile,
    mana_rider, max_speed, miracle, opening_hand_reveal, printed_x_spells, result_draws, targets,
    tokens, triggers,
};
use super::{
    cast_permission_keyword_for_ability, exact_x_destroy_groups, exact_x_destruction_clause,
    has_modes_key, is_leveler_scoped_keyword_ability, is_opponent_top_reveal,
    is_resolving_kind_for_target_groups, is_split_second_stack_static,
    is_static_descriptor_kind, is_station_scoped_keyword_ability,
    is_structural_activated_ability_catalog_program, lower_fixed_upkeep, lower_game_setup,
    lower_intrinsic_mana, lower_library_action_trigger, lower_mana_conversion,
    lower_mana_step_retention, lower_printed_keywords, lower_stack_spell_cast_keyword,
    lower_toughness_pair, make_ability, record_ability_closure_tags,
    record_equip_token_trigger_keywords, record_self_death_trigger_keywords,
    should_lower_ability_modes, should_lower_target_groups_for_ability, structural_catalog_error,
    try_lower_decayed_static_keyword, untap_and_modify_creatures, untap_and_modify_target_schema,
    validate_modal_ability_branch_exclusivity, verified_cycling_shadow,
};
use _np_rules_native::game::artifacts::cost::ConspireCostSpec;
use _np_rules_native::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationAccess, AuraEnchant, CardLayout, CardType,
    CastPermission, CostSpec, Keyword, ManaCost, ModeDefinition, ModeId, Operation,
    TargetRequirement, TokenDefinition, TriggerEvent,
};
use _np_rules_native::game::state::{LibraryPosition, Zone};
use serde_json::Value;

pub(super) struct AbilityOutcome {
    pub(super) face_id: Option<String>,
    pub(super) ability: Option<AbilityDefinition>,
    pub(super) extra_abilities: Vec<AbilityDefinition>,
    pub(super) keywords: Vec<Keyword>,
    pub(super) pseudo_keywords: Vec<String>,
    pub(super) qualified_tags: Vec<String>,
    pub(super) conspire_specs: Vec<ConspireCostSpec>,
}

impl AbilityOutcome {
    pub(super) fn static_ability(face_id: Option<String>, key: String, kind: AbilityKind) -> Self {
        Self::static_ability_with_pseudo(face_id, key, kind, Vec::new())
    }

    pub(super) fn static_ability_with_pseudo(
        face_id: Option<String>,
        key: String,
        kind: AbilityKind,
        pseudo_keywords: Vec<String>,
    ) -> Self {
        Self {
            face_id,
            ability: Some(make_ability(key, kind, vec![], vec![], None, vec![], None)),
            extra_abilities: vec![],
            keywords: vec![],
            pseudo_keywords,
            qualified_tags: vec![],
            conspire_specs: vec![],
        }
    }

    pub(super) fn keyword_only(
        face_id: Option<String>,
        keywords: Vec<Keyword>,
        pseudo_keywords: Vec<String>,
    ) -> Self {
        Self {
            face_id,
            ability: None,
            extra_abilities: vec![],
            keywords,
            pseudo_keywords,
            qualified_tags: vec![],
            conspire_specs: vec![],
        }
    }

    fn executable(
        face_id: Option<String>,
        ability: AbilityDefinition,
        pseudo_keywords: Vec<String>,
    ) -> Self {
        Self {
            face_id,
            ability: Some(ability),
            extra_abilities: vec![],
            keywords: vec![],
            pseudo_keywords,
            qualified_tags: vec![],
            conspire_specs: vec![],
        }
    }
}

pub(super) fn lower_single_ability<'a>(
    base_ctx: &LoweringContext<'a>,
    ability: &'a AbilityIR,
    header: &ParsedHeader,
    aura_enchant: &mut Option<AuraEnchant>,
    implicit_spell_cost: &mut Option<CostSpec>,
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<AbilityOutcome> {
    let mut outcome = lower_single_ability_body(
        base_ctx, ability, header, aura_enchant, implicit_spell_cost, derivatives,
    )?;
    let ctx = base_ctx.for_ability(ability)?;
    let guarded_kind = (outcome.extra_abilities.is_empty() && outcome.keywords.is_empty())
        .then_some(outcome.ability.as_ref())
        .flatten()
        .map(|ability| &ability.kind);
    if max_speed::verify_child_scope(&ctx, ability, guarded_kind)? {
        outcome.pseudo_keywords.push("max speed".into());
    }
    Ok(outcome)
}

fn lower_single_ability_body<'a>(
    base_ctx: &LoweringContext<'a>,
    ability: &'a AbilityIR,
    header: &ParsedHeader,
    aura_enchant: &mut Option<AuraEnchant>,
    implicit_spell_cost: &mut Option<CostSpec>,
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<AbilityOutcome> {
    let structural_catalog = is_structural_activated_ability_catalog_program(ability);
    if ability.requires_arbiter || (ability.trust_level != "trusted" && !structural_catalog) {
        return Err(LoweringError::upstream(
            "ability lacks current trusted runtime admission",
        ));
    }

    let ctx = base_ctx.for_ability(ability)?;
    let face_id = ctx.face.map(|face| face.face_id.clone());
    let v3 = ctx.schema_version >= 3;
    let v4 = ctx.schema_version >= 4;
    let v5 = ctx.schema_version >= 5;
    let v6 = ctx.schema_version >= 6;

    if let Some(pair) = awaken::verify(&ctx, ability)? && pair.paid {
        if !header.is_spell_form {
            return Err(LoweringError::native("Awaken requires an instant or sorcery"));
        }
        let mut unpriced = None;
        let ordinary = lower_single_ability_body(
            base_ctx, pair.normal, header, aura_enchant, &mut unpriced, derivatives,
        )?;
        if unpriced.is_some() || !ordinary.extra_abilities.is_empty() {
            return Err(LoweringError::native("Awaken ordinary body has independent cost or companion authority"));
        }
        let normal = ordinary.ability.ok_or_else(|| LoweringError::native("Awaken lost the ordinary spell"))?;
        let paid = _np_rules_native::game::artifacts::awaken::paid_program(
            &normal, ability.key.clone(), pair.mana, pair.count,
        ).map_err(|error| LoweringError::native(error.detail))?;
        let mut outcome = AbilityOutcome::executable(face_id, paid, vec![]);
        if let Some(body) = outcome.ability.as_ref() {
            record_ability_closure_tags(body, &mut outcome.keywords, &mut outcome.qualified_tags);
        }
        return Ok(outcome);
    }

    if ctx.record.layout == "case" && cases::has_native_role(ability) {
        let definition = cases::lower(&ctx, ability)?;
        return Ok(AbilityOutcome::executable(face_id, definition, vec![]));
    }

    if matches!(ability.event.as_str(), miracle::REVEAL | miracle::CAST) {
        let price = miracle::validate_pair(&ctx, ability)?;
        let miracle::MiraclePrice::Intrinsic { mana, x_units } = price else {
            return Err(LoweringError::native("Granted Miracle requires an active in-hand price grant"));
        };
        if header.is_land || header.layout != CardLayout::Single {
            return Err(LoweringError::native("Intrinsic Miracle requires a supported single-face spell"));
        }
        if ability.event == miracle::REVEAL {
            return Ok(AbilityOutcome::keyword_only(face_id, vec![], vec![]));
        }
        return Ok(AbilityOutcome::static_ability_with_pseudo(
            face_id, ability.key.clone(),
            AbilityKind::CastPermission {
                permission: CastPermission::Miracle { mana, x_units },
            },
            vec!["miracle".into()],
        ));
    }

    if cast_permissions::cipher::is_grant(ability) {
        cast_permissions::cipher::validate_grant(&ctx, ability)?;
        if header.layout != CardLayout::Single || !header.is_spell_form {
            return Err(LoweringError::native("Cipher grant requires a single instant or sorcery face"));
        }
        let mut outcome = AbilityOutcome::executable(
            face_id, make_ability(ability.key.clone(),
                AbilityKind::Triggered { event: TriggerEvent::EncodedCombatDamage },
                vec![], vec![Operation::CastEncodedCopy], None, vec![], None), vec![],
        );
        outcome.pseudo_keywords.push("cipher".into());
        return Ok(outcome);
    }

    if max_speed::is_scope(ability) {
        return Ok(AbilityOutcome::static_ability(
            face_id, ability.key.clone(), max_speed::lower_scope(&ctx, ability)?,
        ));
    }

    if let Some(definition) = triggers::graveyard_aura::lower(&ctx, ability)? {
        return Ok(AbilityOutcome::executable(face_id, definition, vec![]));
    }
    if let Some(definition) = triggers::conditional_combat_growth::lower(&ctx, ability)? {
        return Ok(AbilityOutcome::executable(face_id, definition, vec![]));
    }
    if ability.event == "upkeep_start" {
        let definition = lower_fixed_upkeep(&ctx, ability, derivatives)?;
        return Ok(AbilityOutcome::executable(face_id, definition, vec![]));
    }

    if v6 && ability.event == "permanent.enter.self"
        && ability.has_capability("keyword.squad.fixed_mana_and_discard")
    {
        use _np_rules_native::game::artifacts::cost::{CostSlotId, PaidEntryCopyCostSpec, PaidEntryCopyKeyword, RepeatableAddon};
        use _np_rules_native::game::artifacts::instruction::CopySpecOrigin;
        use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
        use _np_rules_native::game::events::{Cardinality, SourceRoster, Subscription, Timing};
        // The legacy opcode is a closed versioned wire descriptor. Neither
        // identity nor display text is consulted to infer a price.
        if header.is_land || header.is_spell_form || implicit_spell_cost.is_some()
            || ability.active_zone != "battlefield" || !ability.has_coverage("current_ability_fragment_required")
            || !ability.has_capability("casting.additional.paid_entry_copy")
            || !ability.has_capability("choice.affected_player.fixed_discard")
            || !ability.has_capability("token.creation.fixed_copy")
            || ability.key.is_empty() || !ability.handlers.is_empty() || !ability.modes.is_empty()
            || ability.target_schema.is_some() || ability.cost_schema.is_some()
            || ability.trigger_limit.is_some() || ability.destination.is_some()
            || ability.event_condition != Some(serde_json::json!({"field":"paid_entry_copy_count","op":"gte","value":1}))
            || ability.effects.as_slice() != [serde_json::json!({"op":"p2_b2_35_thrill_kill_squad_etb","p2_b2_35_version":1})]
        {
            return Err(LoweringError::native("squad with discard requires its exact entry and price contract"));
        }
        let slot = CostSlotId(0);
        let price = CostSpec {
            addons: vec![RepeatableAddon { slot, mana: _np_rules_native::game::artifacts::ManaCost {
                generic:1, colored:[0;6],
            }}],
            paid_entry_copy: Some(PaidEntryCopyCostSpec {
                instance_id: ability.key.clone(), keyword:PaidEntryCopyKeyword::SquadWithDiscard, slot,
            }),
            ..Default::default()
        };
        price.validate().map_err(|error| LoweringError::native(error.to_string()))?;
        let subscription = Subscription {
            source:SourceRoster::Battlefield, cardinality:Cardinality::EachMember, limit:None, intervening:None,
            timing:Timing::PaidEntryCopyEntry { instance_id:ability.key.clone() },
        };
        subscription.validate().map_err(|error| LoweringError::native(error.to_string()))?;
        let operation = Operation::CreateTokenCopy {
            target:0, amount:AmountExpr::Captured(BoundAmountRef::PaidEntryCopyCount),
            recipient:None, tapped:false, attacking:false, cleanup:None, origin:CopySpecOrigin::Source,
            copy_exception:None, temporary_keywords:vec![], keyword_duration:None,
        };
        operation.validate().map_err(|error| LoweringError::native(error.to_string()))?;
        *implicit_spell_cost = Some(price);
        return Ok(AbilityOutcome::executable(face_id, make_ability(
            ability.key.clone(), AbilityKind::Triggered {
                event:_np_rules_native::game::artifacts::TriggerEvent::Subscription(subscription),
            }, vec![], vec![operation], None, vec![], None,
        ), vec!["squad".into()]));
    }

    if ability.template_id() == Some("attached-static-untap-restraint-v1")
        && ability.handlers.last().is_some_and(|h| h["fragment"]["value"]["mode"] == "all_untaps")
    {
        let (primary, rule) = continuous::lower_absolute_attached_restraint(&ctx, ability)?;
        let Some(primary) = primary else {
            return Ok(AbilityOutcome::static_ability(face_id, ability.key.clone(), rule));
        };
        let mut outcome = AbilityOutcome::static_ability(face_id, ability.key.clone(), primary);
        outcome.extra_abilities.push(make_ability(
            format!("{}:attached-untap-restraint", ability.key),
            rule, vec![], vec![], None, vec![], None,
        ));
        return Ok(outcome);
    }

    if ability.event == "activation.permission"
        && let Some(kind) = activations::lower_boast_permission(&ctx, ability)?
    {
        return Ok(AbilityOutcome::static_ability(face_id, ability.key.clone(), kind));
    }
    if v6 && ability.event == "activation.permission"
        && ability.handlers.iter().any(|h| h.get("player_restriction").is_some())
        && activations::parse_activation_permission_rule(&ctx, ability)?
            .is_some_and(|spec| spec.bans_opponent_permanent_activations())
    {
        if !ability.effects.is_empty() || !ability.modes.is_empty() || ability.destination.is_some()
            || ability.target_schema.is_some() || ability.cost_schema.is_some()
            || ability.trigger_limit.is_some() || ability.event_condition.is_some()
        {
            return Err(LoweringError::native("unsupported activation restriction operand"));
        }
        return Ok(AbilityOutcome::static_ability(
            face_id, ability.key.clone(), AbilityKind::ProhibitOpponentActivationsDuringControllerTurn,
        ));
    }

    // V6 intrinsic entry counters (planeswalker loyalty, battle defense, saga lore).
    if v6 && ability.event == "intrinsic_entry" {
        if let Some(kind) = entry::lower_intrinsic_entry(&ctx, ability)? {
            if !ability.effects.is_empty() || ability.target_schema.is_some() {
                return Err(LoweringError::native(
                    "intrinsic entry counter cannot erase effects or targets",
                ));
            }
            return Ok(AbilityOutcome::static_ability(
                face_id,
                ability.key.clone(),
                kind,
            ));
        }
    }

    // V6 counter placement quantity replacements.
    if ability.event == "counter.place" {
        if !v6 {
            return Err(LoweringError::native("counter.place requires schema-v6"));
        }
        let kind = entry::lower_counter_replacement(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native("unsupported counter.place replacement envelope")
        })?;
        if !ability.effects.is_empty() || ability.target_schema.is_some() {
            return Err(LoweringError::native(
                "counter replacement cannot erase effects or targets",
            ));
        }
        return Ok(AbilityOutcome::static_ability(
            face_id,
            ability.key.clone(),
            kind,
        ));
    }

    // V6 untap phasing declaration.
    if v6 && ability.event == "untap.phasing" {
        if ability.active_zone != "battlefield"
            || !ability.effects.is_empty()
            || ability.destination.is_some()
            || ability.template_id() != Some("printed-untap-phasing-v1")
        {
            return Err(LoweringError::native(
                "Phasing lacks its exact compiled untap lifecycle declaration",
            ));
        }
        return Ok(AbilityOutcome::keyword_only(
            face_id,
            vec![Keyword::Phasing],
            vec![],
        ));
    }

    // V5+ cast permissions and V6 umbra armor.
    if v5 {
        if v6 {
            if let Some(kind) = attachments::lower_umbra(&ctx, ability)? {
                return Ok(AbilityOutcome::static_ability_with_pseudo(
                    face_id,
                    ability.key.clone(),
                    kind,
                    vec!["umbra armor".to_string()],
                ));
            }
            if let Some((kind, ops)) =
                layouts_extra::lower_class_level_activation(&ctx, ability)?
            {
                return Ok(AbilityOutcome::executable(
                    face_id,
                    make_ability(
                        ability.key.clone(),
                        kind,
                        vec![],
                        ops,
                        None,
                        vec![],
                        None,
                    ),
                    vec![],
                ));
            }
            if ctx.record.layout == "split" && layouts_extra::is_room_shared_type_marker(ability) {
                layouts_extra::validate_room_shared_type_marker(&ctx, ability)?;
                return Ok(AbilityOutcome::keyword_only(face_id, vec![], vec![]));
            }
            if let Some((kind, pseudo_keywords)) =
                layouts_extra::lower_extra_layout_ability(&ctx, ability)?
            {
                return Ok(AbilityOutcome::static_ability_with_pseudo(
                    face_id,
                    ability.key.clone(),
                    kind,
                    pseudo_keywords,
                ));
            }
        }
        if ability.event == "cast.payment.grant" {
            let kind = cast_permissions::lower_static_cast_payment(&ctx, ability)?;
            return Ok(AbilityOutcome::static_ability_with_pseudo(
                face_id, ability.key.clone(), kind, vec![],
            ));
        }
        if let Some(kind) = cast_permissions::lower_cast_permission(&ctx, ability)? {
            let printed = match &kind {
                AbilityKind::CastPermission { permission } => {
                    if matches!(permission, CastPermission::Buyback { .. })
                        && (!v6 || header.is_land || permission.buyback_live_price().is_none()
                            || (!header.is_spell_form && permission.has_nonmana_buyback_cost()))
                    {
                        return Err(LoweringError::native("Buyback requires a supported optional price and resolving cast route"));
                    }
                    cast_permission_keyword_for_ability(ability, permission)
                }
                AbilityKind::StaticActionPermission {
                    permission: _np_rules_native::game::effects::static_permissions::StaticActionPermission::MayhemOwnLand,
                } => Some("mayhem"),
                _ => None,
            };
            let has_evoke_trigger = v6 && matches!(&kind, AbilityKind::CastPermission {
                permission: CastPermission::Evoke { extended_mana: None, .. }
                    | CastPermission::EvokeHandExile { .. },
            });
            let mut outcome = AbilityOutcome::static_ability_with_pseudo(
                face_id,
                ability.key.clone(),
                kind,
                printed.into_iter().map(str::to_string).collect(),
            );
            if has_evoke_trigger {
                outcome.extra_abilities.push(make_ability(
                    format!("{}:evoke-entry", ability.key),
                    AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(
                            _np_rules_native::game::artifacts::cast_permissions::evoke_entry_subscription(),
                        ),
                    },
                    vec![],
                    vec![Operation::SacrificeSourceByCurrentController],
                    None,
                    vec![],
                    None,
                ));
            }
            return Ok(outcome);
        }
    }

    if ability.event == "draw.reveal_as_drawn" {
        let kind = first_draw_reveal::lower_static(&ctx, ability)?;
        return Ok(AbilityOutcome::static_ability_with_pseudo(
            face_id, ability.key.clone(), kind, vec![],
        ));
    }

    // V3+ Aura Enchant declarations and entry rules.
    if v3 {
        if let Some(enchant) = attachments::lower_enchant(&ctx, ability)? {
            if aura_enchant.is_some() {
                return Err(LoweringError::native(
                    "multiple Enchant declarations require explicit supported composition",
                ));
            }
            *aura_enchant = Some(enchant);
            return Ok(AbilityOutcome::keyword_only(
                face_id,
                vec![],
                vec!["enchant".to_string()],
            ));
        }
        if ability.event == "zone.change" {
            if let Some(kinds) = entry::lower_entry_rules(&ctx, ability)? {
                if !ability.effects.is_empty() || ability.target_schema.is_some() {
                    return Err(LoweringError::native(
                        "entry rule cannot erase effects or targets",
                    ));
                }
                let mut iter = kinds.into_iter();
                if let Some(first) = iter.next() {
                    let rest: Vec<AbilityKind> = iter.collect();
                    if rest.is_empty() {
                        let pseudo_keywords = if matches!(
                            &first,
                            AbilityKind::Entry {
                                rule: _np_rules_native::game::artifacts::entry::EntryRule::MadnessDiscard { .. }
                            }
                        ) {
                            vec!["madness".to_string()]
                        } else {
                            Vec::new()
                        };
                        return Ok(AbilityOutcome::static_ability_with_pseudo(
                            face_id,
                            ability.key.clone(),
                            first,
                            pseudo_keywords,
                        ));
                    }
                    let mut extra_abilities = Vec::with_capacity(1 + rest.len());
                    for kind in std::iter::once(first).chain(rest) {
                        let suffix = match &kind {
                            AbilityKind::Entry {
                                rule: _np_rules_native::game::artifacts::entry::EntryRule::Tapped,
                            } => "tapped",
                            AbilityKind::Entry {
                                rule:
                                    _np_rules_native::game::artifacts::entry::EntryRule::Counters {
                                        ..
                                    },
                            } => "counters",
                            _ => "entry",
                        };
                        extra_abilities.push(make_ability(
                            format!("{}:{suffix}", ability.key),
                            kind,
                            vec![],
                            vec![],
                            None,
                            vec![],
                            None,
                        ));
                    }
                    return Ok(AbilityOutcome {
                        face_id,
                        ability: None,
                        extra_abilities,
                        keywords: vec![],
                        pseudo_keywords: vec![],
                        qualified_tags: vec![],
                        conspire_specs: vec![],
                    });
                }
            }
        }
    }

    // V4+ immediate mana riders and closed Cycling structural shadow corroboration.
    if v4 {
        if let Some(kind) = mana_rider::lower_mana_rider(&ctx, ability)? {
            if !ability.effects.is_empty()
                || ability.target_schema.is_some()
                || ability.cost_schema.is_some()
            {
                return Err(LoweringError::native(
                    "static producer would erase executable source operands",
                ));
            }
            return Ok(AbilityOutcome::static_ability(
                face_id,
                ability.key.clone(),
                kind,
            ));
        }
        if structural_catalog && verified_cycling_shadow(&ctx, ability)?.is_some() {
            return Ok(AbilityOutcome::keyword_only(face_id, vec![], vec![]));
        }
    }

    // Printed keyword declarations on `continuous`.
    if ability.event == "continuous" {
        if v6
            && ability.template_id() == Some("devoid-colorless-characteristic-definition-v1")
            && ability.effects.is_empty()
            && ability.target_schema.is_none()
            && ability.cost_schema.is_none()
        {
            return Ok(AbilityOutcome::keyword_only(
                face_id,
                vec![Keyword::Devoid],
                vec![],
            ));
        }
        if let Some(extras) = continuous::lower_power_toughness_definition(&ctx, ability)? {
            let extra_abilities = extras
                .into_iter()
                .map(|(label, kind)| {
                    make_ability(
                        format!("{}:{label}", ability.key),
                        kind,
                        vec![],
                        vec![],
                        None,
                        vec![],
                        None,
                    )
                })
                .collect();
            return Ok(AbilityOutcome {
                face_id,
                ability: None,
                extra_abilities,
                keywords: vec![],
                pseudo_keywords: vec![],
                qualified_tags: vec![],
                conspire_specs: vec![],
            });
        }
        if let Some(extras) = continuous::lower_printed_combat_keyword_triggers(&ctx, ability)? {
            let mut qualified_tags = Vec::new();
            let mut extra_abilities = Vec::with_capacity(extras.len());
            for (suffix, kind, targets, instructions) in extras {
                let base = suffix
                    .rsplit_once('_')
                    .filter(|(_, tail)| {
                        !tail.is_empty() && tail.bytes().all(|b| b.is_ascii_digit())
                    })
                    .map_or(suffix.as_str(), |(head, _)| head);
                let tag = base.replace('_', " ");
                if !qualified_tags.contains(&tag) {
                    qualified_tags.push(tag);
                }
                extra_abilities.push(make_ability(
                    format!("{}:{suffix}", ability.key),
                    kind,
                    targets,
                    instructions,
                    None,
                    vec![],
                    None,
                ));
            }
            let mut keywords = Vec::new();
            for tag in &ability.coverage {
                if tag == "generated_oracle_ir"
                    || tag == "activated_ability"
                    || tag == "runtime_static_handler"
                {
                    continue;
                }
                let normalized = tag.trim().to_ascii_lowercase().replace(['-', '_'], " ");
                if qualified_tags.contains(&normalized) {
                    continue;
                }
                let keyword = context::keyword_from_name(tag).ok_or_else(|| {
                    LoweringError::native(format!("unsupported compiled printed keyword {tag:?}"))
                })?;
                if keyword.requires_v6() && !v6 {
                    return Err(LoweringError::native(format!(
                        "keyword {} requires schema-v6",
                        keyword.label()
                    )));
                }
                if !keywords.contains(&keyword) {
                    keywords.push(keyword);
                }
            }
            keywords.sort();
            return Ok(AbilityOutcome {
                face_id,
                ability: None,
                extra_abilities,
                keywords,
                pseudo_keywords: vec![],
                qualified_tags,
                conspire_specs: vec![],
            });
        }
        if let Some(kind) = continuous::lower_continuous(&ctx, ability)? {
            let mut outcome = AbilityOutcome::static_ability(face_id, ability.key.clone(), kind);
            if let AbilityKind::QualifiedContinuous { ref modifier } =
                outcome.ability.as_ref().unwrap().kind
                && modifier.condition.is_none()
            {
                for kw in &modifier.base.modifier.keywords {
                    outcome.qualified_tags.push(kw.label().to_ascii_lowercase());
                }
                for granted in &modifier.granted_abilities {
                    use _np_rules_native::game::artifacts::GrantedAbility;
                    let tag = match granted {
                        GrantedAbility::Keyword(kw) => Some(kw.label().to_ascii_lowercase()),
                        GrantedAbility::Flash => Some("flash".to_owned()),
                        GrantedAbility::WardGeneric { .. }
                        | GrantedAbility::WardLife { .. }
                        | GrantedAbility::WardCollectEvidence { .. }
                | GrantedAbility::WardDiscardOrGeneric { .. }
                | GrantedAbility::WardDiscardOne | GrantedAbility::WardDiscardRandom
                | GrantedAbility::WardSacrifice { .. }
                | GrantedAbility::WardSacrificePermanent => Some("ward".to_owned()),
                        GrantedAbility::Toxic { .. } => Some("toxic".to_owned()),
                        _ => None,
                    };
                    if let Some(t) = tag
                        && !outcome.qualified_tags.contains(&t)
                    {
                        outcome.qualified_tags.push(t);
                    }
                }
                if v6
                    && modifier.all_creature_types
                    && matches!(
                        modifier.base.recipients,
                        _np_rules_native::game::artifacts::RecipientBinding::SourceAllZones { .. }
                    )
                    && !outcome.qualified_tags.iter().any(|t| t == "changeling")
                {
                    outcome.qualified_tags.push("changeling".to_owned());
                }
                if v6
                    && !modifier.protection.is_empty()
                    && !outcome.qualified_tags.iter().any(|t| t == "protection")
                {
                    outcome.qualified_tags.push("protection".to_owned());
                }
            }
            return Ok(outcome);
        }
        if v6
            && (is_station_scoped_keyword_ability(&ctx, ability)
                || is_leveler_scoped_keyword_ability(&ctx, ability))
        {
            return Ok(AbilityOutcome::keyword_only(face_id, vec![], vec![]));
        }
        if let Some(keywords) = try_lower_decayed_static_keyword(ability, v6)? {
            return Ok(AbilityOutcome::keyword_only(face_id, keywords, vec![]));
        }
        let (keywords, pseudo_keywords) = lower_printed_keywords(ability, v4, v6)?;
        if pseudo_keywords.is_empty()
            && let Some(kind) = continuous::printed_keywords::lower_printed_toxic_sibling(
                &ctx, ability, &keywords,
            )?
        {
            let mut outcome = AbilityOutcome::static_ability(face_id, ability.key.clone(), kind);
            outcome.keywords = keywords;
            outcome.qualified_tags.push("toxic".into());
            return Ok(outcome);
        }
        return Ok(AbilityOutcome::keyword_only(
            face_id,
            keywords,
            pseudo_keywords,
        ));
    }

    // Intrinsic basic land mana abilities.
    if ability.event == "intrinsic_ability" && header.is_land {
        let kind = lower_intrinsic_mana(ability, &header.subtypes)?;
        return Ok(AbilityOutcome::static_ability(
            face_id,
            ability.key.clone(),
            kind,
        ));
    }

    if header.is_spell_form
        && let Some((spell, pseudo_keywords)) = printed_x_spells::lower(&ctx, ability)?
    {
        return Ok(AbilityOutcome::executable(face_id, spell, pseudo_keywords));
    }

    // Domain dispatch for executable / static ability kinds.
    let mut cost: Option<CostSpec> = None;
    let mut modes: Vec<ModeDefinition> = Vec::new();
    let mut mode_count: Option<u16> = None;
    let mut min_modes: Option<u16> = None;
    let mut max_modes: Option<u16> = None;
    let mut allow_repeat_modes = false;
    let mut extra_abilities: Vec<AbilityDefinition> = Vec::new();
    let mut pseudo_keywords = Vec::new();
    let mut terminal_source_move: Option<Operation> = None;

    let kind: AbilityKind = if ability.event == "resolve" && !header.is_land {
        if v4 || (v3 && ability.cost_schema.is_some()) {
            cost = costs::lower_spell_cost(&ctx, ability)?;
        }
        let expected_destination = if header.is_spell_form {
            "graveyard"
        } else {
            "battlefield"
        };
        let destination_ok = if structural_catalog || ability.active_zone != "stack" {
            false
        } else if ability.destination.as_deref() == Some(expected_destination) {
            true
        } else if v6 && header.is_spell_form {
            match ability.destination.as_deref() {
                Some("exile") => {
                    terminal_source_move = Some(Operation::MoveSourceToOwnerZone {
                        destination: Zone::Exile,
                        position: None,
                    });
                    true
                }
                Some("library_bottom") => {
                    terminal_source_move = Some(Operation::MoveSourceToOwnerZone {
                        destination: Zone::Library,
                        position: Some(LibraryPosition::Bottom),
                    });
                    true
                }
                Some("library_shuffle") => {
                    terminal_source_move = Some(Operation::MoveSourceToOwnerZone {
                        destination: Zone::Library,
                        position: Some(LibraryPosition::Shuffle),
                    });
                    true
                }
                Some("library") => {
                    let has_shuffle_cap = ability.has_capability("zone.shuffle.resolving_spell");
                    let has_shuffle_cov = ability.has_coverage("spell-resolution-self-shuffle");
                    let has_bottom_cap = ability.has_capability("zone.library_bottom.resolving_spell");
                    let has_bottom_cov = ability.has_coverage("spell-resolution-self-bottom");
                    match (
                        has_shuffle_cap,
                        has_shuffle_cov,
                        has_bottom_cap,
                        has_bottom_cov,
                    ) {
                        (true, true, false, false) => {
                            terminal_source_move = Some(Operation::MoveSourceToOwnerZone {
                                destination: Zone::Library,
                                position: Some(LibraryPosition::Shuffle),
                            });
                            true
                        }
                        (false, false, true, true) => {
                            terminal_source_move = Some(Operation::MoveSourceToOwnerZone {
                                destination: Zone::Library,
                                position: Some(LibraryPosition::Bottom),
                            });
                            true
                        }
                        _ => false,
                    }
                }
                _ => false,
            }
        } else {
            false
        };
        if !destination_ok {
            return Err(LoweringError::native(
                "unsupported spell body, timing or destination",
            ));
        }
        if v4 && has_modes_key(&ability.target_schema) {
            if !header.is_spell_form || !ability.effects.is_empty() {
                return Err(LoweringError::native(
                    "modal source requires its own complete authored spell branches",
                ));
            }
            if terminal_source_move.is_some() {
                return Err(LoweringError::native(
                    "terminal spell destination is not supported on modal spells",
                ));
            }
            let schema = ability.target_schema.as_ref().expect("checked Some");
            let lowered_modes =
                lower_modes(&ctx, schema, v6, derivatives, &mut extra_abilities)?;
            if lowered_modes.distinct_trigger_modes_this_turn {
                return Err(LoweringError::native(
                    "distinct_trigger_modes_this_turn_version is only supported on triggered abilities",
                ));
            }
            if lowered_modes.min_modes == Some(0) {
                return Err(LoweringError::native(
                    "zero-min optional modes are only supported on triggered abilities",
                ));
            }
            modes = lowered_modes.modes;
            mode_count = lowered_modes.mode_count;
            min_modes = lowered_modes.min_modes;
            max_modes = lowered_modes.max_modes;
            allow_repeat_modes = lowered_modes.allow_repeat_modes;
            if let Some(limit) = lowered_modes.cast_mode_limit {
                if let Some(existing) = cost.as_mut() {
                    if existing.cast_mode_limit.is_some()
                        || existing.entwine.is_some()
                        || existing.escalate.is_some()
                        || existing.repeatable_modes.is_some()
                        || existing.mode_mana_prices.is_some()
                    {
                        return Err(LoweringError::native(
                            "cast_mode_limit cannot be combined with another modal cost rule",
                        ));
                    }
                    existing.cast_mode_limit = Some(limit);
                } else {
                    cost = Some(CostSpec {
                        cast_mode_limit: Some(limit),
                        ..CostSpec::default()
                    });
                }
            }
        }
        if v5 && let Some(mana) = cast_permissions::overload_mana(&ctx, ability)? {
            if !header.is_spell_form || cost.is_some() || !modes.is_empty() {
                return Err(LoweringError::native(
                    "Overload alternate spell requires an ordinary non-modal spell body",
                ));
            }
            AbilityKind::OverloadedSpell { mana }
        } else if v6 && let Some(mana) = cast_permissions::cleave_mana(&ctx, ability)? {
            if !header.is_spell_form || cost.is_some() || !modes.is_empty() {
                return Err(LoweringError::native(
                    "Cleave alternate spell requires an ordinary non-modal spell body",
                ));
            }
            AbilityKind::CleavedSpell { mana }
        } else {
            AbilityKind::Spell
        }
    } else if ability.event == "activate" {
        let spell_zone_admitted = (v4 && ability.active_zone == "hand")
            || (v5 && ability.active_zone == "graveyard")
            || (v6 && matches!(ability.active_zone.as_str(), "exile" | "command"));
        if header.is_spell_form && !spell_zone_admitted {
            return Err(LoweringError::native(
                "spell-side activated ability has no admitted source scope",
            ));
        }
        let kind = match activations::lower_activation(&ctx, ability) {
            Ok(Some(kind)) => kind,
            Ok(None) | Err(_) if structural_catalog => {
                return Err(structural_catalog_error(ability));
            }
            Ok(None) => {
                return Err(LoweringError::native("unsupported activation envelope"));
            }
            Err(error) => return Err(error),
        };
        if header.is_spell_form
            && !matches!(
                &kind,
                AbilityKind::Activated { activation }
                    if (v4 && activation.access == ActivationAccess::CyclingHand)
                        || (v5 && activation.access == ActivationAccess::OwnGraveyard)
                        || (v6
                            && matches!(
                                activation.access,
                                ActivationAccess::GraveyardOwner
                                    | ActivationAccess::ExileOwner
                                    | ActivationAccess::HandOwner
                                    | ActivationAccess::HandOrCommandOwner
                            ))
            )
        {
            return Err(LoweringError::native(
                "spell-side activation is outside the exact native hand Cycling scope",
            ));
        }
        if matches!(
            &kind,
            AbilityKind::Activated { activation }
                if activation.access == ActivationAccess::CyclingHand
        ) {
            pseudo_keywords.push("cycling".to_string());
        }
        if v5
            && !matches!(
                &kind,
                AbilityKind::Activated { activation }
                    if activation.cost.selected_cost.is_some()
            )
        {
            cost = activations::lower_object_costs(&ctx, ability)?;
        }
        kind
    } else if ability.event == "intrinsic_entry" {
        return Err(LoweringError::native(if !v6 {
            "intrinsic_entry requires schema-v6"
        } else {
            "unsupported intrinsic_entry envelope"
        }));
    } else if ability.event == "game.setup" {
        return lower_game_setup(&ctx, ability, header, face_id);
    } else if ability.event == "spell.cast.keyword.grant" {
        cast_permissions::cascade_grants::lower(&ctx, ability)?
            .ok_or_else(|| LoweringError::native("unsupported spell-cast keyword grant"))?
    } else if ability.event == "cast.permission" {
        return Err(LoweringError::native(if !v5 {
            "cast.permission requires schema-v5"
        } else {
            "unsupported cast.permission envelope"
        }));
    } else if ability.event == "zone.change" {
        if let Some(replacement) = entry::lower_battlefield_zone_replacement(&ctx, ability)? {
            replacement
        } else {
            triggers::lower_trigger(&ctx, ability)?.ok_or_else(|| {
                LoweringError::native(format!(
                    "unsupported zone.change envelope (active_zone={:?})",
                    ability.active_zone
                ))
            })?
        }
    } else if ability.event == "cast.cost" {
        if let Some(price) = costs::selected_kicker(&ctx, ability)? {
            if header.is_land {
                return Err(LoweringError::native("selected kicker requires a spell"));
            }
            if !header.is_spell_form
                && !ctx.program.abilities.iter().any(|a| ctx.is_current_face(a) && a.event == "resolve")
            {
                if implicit_spell_cost.is_some() {
                    return Err(LoweringError::native("selected kicker must be the unique synthesized spell price"));
                }
                *implicit_spell_cost = Some(price);
            }
            return Ok(AbilityOutcome::keyword_only(face_id, vec![], vec!["kicker".to_string()]));
        }
        if let Some(amount) = costs::fixed_life_kicker(&ctx, ability)? {
            if !header.is_land && !header.is_spell_form
                && !ctx.program.abilities.iter().any(|a| ctx.is_current_face(a) && a.event == "resolve")
            {
                if implicit_spell_cost.is_some() {
                    return Err(LoweringError::native("life kicker must be the unique synthesized spell price"));
                }
                *implicit_spell_cost = Some(CostSpec { kicker_life: Some(amount), ..Default::default() });
            }
            return Ok(AbilityOutcome::keyword_only(face_id, vec![], vec!["kicker".to_string()]));
        }
        if v4 {
            if let Some(kicker_mana) = costs::ordinary_kicker(&ctx, ability)? {
                if !header.is_land
                    && !header.is_spell_form
                    && !base_ctx
                        .program
                        .abilities
                        .iter()
                        .any(|a| ctx.is_current_face(a) && a.event == "resolve")
                {
                    if let Some(existing) = implicit_spell_cost.as_mut() {
                        if existing.has_kicker()
                            || existing.x_units > 0
                            || !existing.addons.is_empty()
                        {
                            return Err(LoweringError::native(
                                "The native price admits one fixed kicker, one repeatable addon, or one printed X",
                            ));
                        }
                        existing.kicker = Some(kicker_mana);
                    } else {
                        *implicit_spell_cost = Some(CostSpec {
                            objects: vec![],
                            x_units: 0,
                            kicker: Some(kicker_mana),
                            addons: vec![],
                            payment_modifiers: vec![],
                            extended_mana: None,
                            ..Default::default()
                        });
                    }
                }
                return Ok(AbilityOutcome::keyword_only(
                    face_id,
                    vec![],
                    vec!["kicker".to_string()],
                ));
            }
        }
        if v6 && costs::per_target_mana_cost(&ctx, ability)?.is_some() {
            return Ok(AbilityOutcome::keyword_only(face_id, vec![], vec!["strive".to_string()]));
        }
        if v6 && let Some(addon) = costs::repeatable_addon(&ctx, ability)? {
            if !header.is_land && !header.is_spell_form
                && !ctx.program.abilities.iter().any(|a| ctx.is_current_face(a) && a.event == "resolve")
                && ctx.program.abilities.iter().any(|a| ctx.is_current_face(a)
                    && a.event == "permanent.enter.self" && a.has_capability("quantity_expression.multikicker_count"))
            {
                if implicit_spell_cost.is_some() || ctx.record.layout != "normal" || !ctx.record.faces.is_empty() {
                    return Err(LoweringError::native("ambiguous implicit permanent multikicker price"));
                }
                *implicit_spell_cost = Some(CostSpec { addons: vec![addon], ..Default::default() });
            }
            return Ok(AbilityOutcome::keyword_only(
                face_id,
                vec![],
                vec!["multikicker".to_string()],
            ));
        }
        if v6 && costs::replicate_addon(&ctx, ability)?.is_some() {
            return Ok(AbilityOutcome::keyword_only(
                face_id,
                vec![],
                vec!["replicate".to_string()],
            ));
        }
        if v6 {
            if let Some(binding) = costs::paid_entry_copy_binding(&ctx, ability)? {
                if !header.is_land
                    && !header.is_spell_form
                    && !base_ctx
                        .program
                        .abilities
                        .iter()
                        .any(|a| ctx.is_current_face(a) && a.event == "resolve")
                {
                    if let Some(existing) = implicit_spell_cost.as_mut() {
                        if existing.has_kicker()
                            || existing.x_units > 0
                            || !existing.addons.is_empty()
                            || existing.replicate.is_some()
                            || existing.paid_entry_copy.is_some()
                        {
                            return Err(LoweringError::native(
                                "The native price admits one fixed kicker, one repeatable addon, or one printed X",
                            ));
                        }
                        existing.addons.push(binding.addon);
                        existing.paid_entry_copy = Some(binding.spec.clone());
                    } else {
                        *implicit_spell_cost = Some(CostSpec {
                            addons: vec![binding.addon],
                            paid_entry_copy: Some(binding.spec.clone()),
                            ..Default::default()
                        });
                    }
                }
                return Ok(AbilityOutcome::keyword_only(
                    face_id,
                    vec![],
                    vec![binding.spec.keyword.label().to_string()],
                ));
            }
        }
        if v6 {
            if let Some(conspire) = costs::conspire_cost_spec(&ctx, ability)? {
                if ability.handlers.len() != 1 {
                    return Err(LoweringError::native(
                        "Conspire cast.cost ability cannot silently drop additional handlers",
                    ));
                }
                let mut outcome = AbilityOutcome::keyword_only(face_id, vec![], vec![]);
                outcome.conspire_specs.push(conspire);
                return Ok(outcome);
            }
        }
        costs::lower_cost_modifier(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native(if !v4 {
                "cast.cost requires schema-v4"
            } else {
                "unsupported cast.cost envelope"
            })
        })?
    } else if ability.event == "cast.cost.modify" {
        if ability.handlers.iter().any(|handler|
            handler["handler_id"] == "modification.cast-cost.declared-instance.v1")
        {
            costs::bargain_generic_reduction(&ctx, ability)?;
            return Ok(AbilityOutcome::keyword_only(face_id, vec![], vec![]));
        }
        costs::lower_cost_modifier(&ctx, ability)?
            .ok_or_else(|| LoweringError::native("unsupported cast cost modifier envelope"))?
    } else if matches!(ability.event.as_str(), "activation.mana_cost.modify" | "activation.cost.modify") {
        activations::lower_activation_cost_modifier(&ctx, ability)?
            .ok_or_else(|| {
                LoweringError::native(
                    "unsupported ability envelope for event \"activation.mana_cost.modify\"",
                )
            })?
    } else if ability.event == "activation.permission" {
        let spec = activations::parse_activation_permission_rule(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native(
                "unsupported ability envelope for event \"activation.permission\"",
            )
        })?;
        if !ability.effects.is_empty() || !ability.modes.is_empty()
            || ability.destination.is_some() || ability.event_condition.is_some()
            || ability.target_schema.is_some() || ability.cost_schema.is_some()
            || ability.trigger_limit.is_some()
        {
            return Err(LoweringError::native("unexpected activation restriction operands"));
        }
        match activations::lower_fixed_activation_ban(&spec)? {
            AbilityKind::AttachedActivationRule { scope } => {
                use _np_rules_native::game::artifacts::{UntapStepRule, UntapStepRuleKind};
                if !bestow_granted::is_attached_or_bestow_source(&ctx)?
                    || !ctx.program.abilities.iter().any(|other| {
                        ctx.is_current_face(other) && other.handlers.iter().any(|h| matches!(
                            h.get("handler_id").and_then(Value::as_str),
                            Some("ability.static.enchant.v1" | "ability.static.enchant.typed.v2")
                        ))
                    })
                {
                    return Err(LoweringError::native("enchanted activation ban requires an attachment"));
                }
                let mut outcome = AbilityOutcome::static_ability(
                    face_id, ability.key.clone(), AbilityKind::AttachedActivationRule { scope },
                );
                if spec.prevents_untap {
                    outcome.extra_abilities.push(make_ability(
                        format!("{}:attached-untap-restraint", ability.key),
                        AbilityKind::UntapStepRule {
                            rule: UntapStepRule::new(UntapStepRuleKind::ProhibitAttached {
                                filter: None, source_must_be_untapped: false,
                            }),
                        },
                        vec![], vec![], None, vec![], None,
                    ));
                }
                return Ok(outcome);
            }
            other => other,
        }
    } else if ability.event == "characteristics.evaluate" {
        if let Some((modifier, rule)) = lower_toughness_pair(&ctx, ability)? {
            let mut outcome = AbilityOutcome::static_ability(face_id, ability.key.clone(), modifier);
            outcome.extra_abilities.push(make_ability(
                format!("{}:toughness-assignment", ability.key),
                rule, vec![], vec![], None, vec![], None,
            ));
            return Ok(outcome);
        }
        if let Some((player, grants)) = continuous::lower_player_and_permanent_hexproof(&ctx, ability)? {
            let mut outcome = AbilityOutcome::static_ability(face_id, ability.key.clone(), player);
            for (index, grant) in grants.into_iter().enumerate() {
                outcome.extra_abilities.push(make_ability(
                    format!("{}:hexproof-grant:{index}", ability.key),
                    grant, vec![], vec![], None, vec![], None,
                ));
            }
            return Ok(outcome);
        }
        if ability.template_id() == Some("attached-static-untap-restraint-v1") {
            let (modifier, rule) =
                continuous::attachment::lower_attached_untap_pair(&ctx, ability)?;
            let mut outcome =
                AbilityOutcome::static_ability(face_id, ability.key.clone(), modifier);
            outcome.extra_abilities.push(make_ability(
                format!("{}:attached-untap-restraint", ability.key),
                rule,
                vec![],
                vec![],
                None,
                vec![],
                None,
            ));
            return Ok(outcome);
        }
        if v6 && let [primary, prohibition] = ability.handlers.as_slice()
            && primary["handler_id"] == "continuous.attached.fixed-characteristics.v1"
            && prohibition["handler_id"] == "ability.static.target-prohibition.v1"
        {
            let invalid = || LoweringError::native("unsupported paired attached spell prohibition");
            if !ability.modes.is_empty() || !ability.has_coverage("runtime_static_handler")
                || !ability.has_coverage("current_ability_fragment_required")
                || prohibition["restrictions"] != serde_json::json!([{
                    "affected":"attached_creature","controller_relation":"any",
                    "kinds":["spell"],"types_all":[],"colors_any":[],"colors_none":[],
                    "subtypes_all":[],"schema_version":1
                }])
            {
                return Err(invalid());
            }
            let mut grant = ability.clone();
            grant.handlers = vec![primary.clone()];
            let mut restriction = ability.clone();
            restriction.handlers = vec![prohibition.clone()];
            let modifier = continuous::lower_continuous(&ctx, &grant)?.ok_or_else(invalid)?;
            let rule = continuous::lower_continuous(&ctx, &restriction)?.ok_or_else(invalid)?;
            if !matches!(rule, AbilityKind::TargetProhibition { .. }) {
                return Err(invalid());
            }
            let mut outcome = AbilityOutcome::static_ability(face_id, ability.key.clone(), modifier);
            outcome.extra_abilities.push(make_ability(
                format!("{}:attached-target-prohibition", ability.key),
                rule, vec![], vec![], None, vec![], None,
            ));
            return Ok(outcome);
        }
        if v6
            && ability.handlers.len() == 2
            && ability.handlers[1]
                .get("handler_id")
                .and_then(Value::as_str)
                == Some("ability.static.attached-activation-rule.v1")
        {
            let mut primary_ir = ability.clone();
            primary_ir.handlers = vec![ability.handlers[0].clone()];
            let mut rule_ir = ability.clone();
            rule_ir.handlers = vec![ability.handlers[1].clone()];
            if let (Some(primary_kind), Some(rule_kind)) = (
                continuous::lower_continuous(&ctx, &primary_ir)?,
                continuous::lower_continuous(&ctx, &rule_ir)?,
            ) {
                let mut outcome =
                    AbilityOutcome::static_ability(face_id, ability.key.clone(), primary_kind);
                outcome.extra_abilities.push(make_ability(
                    format!("{}:attached-activation-rule", ability.key),
                    rule_kind,
                    vec![],
                    vec![],
                    None,
                    vec![],
                    None,
                ));
                return Ok(outcome);
            }
        }
        if v6
            && ability.event == "characteristics.evaluate"
            && ability.handlers.len() >= 2
            && ability
                .handlers
                .last()
                .and_then(|h| h.get("handler_id"))
                .and_then(Value::as_str)
                == Some(continuous::attachment::goad::HANDLER_ATTACHED_GOAD_V1)
        {
            let mut primary_ir = ability.clone();
            primary_ir.handlers = ability.handlers[..ability.handlers.len() - 1].to_vec();
            let mut goad_ir = ability.clone();
            goad_ir.handlers = vec![ability.handlers.last().expect("len >= 2").clone()];
            if let (Some(primary_kind), Some(goad_kind)) = (
                continuous::lower_continuous(&ctx, &primary_ir)?,
                continuous::lower_continuous(&ctx, &goad_ir)?,
            ) {
                let mut outcome =
                    AbilityOutcome::static_ability(face_id, ability.key.clone(), primary_kind);
                outcome.extra_abilities.push(make_ability(
                    format!("{}:attached-goad", ability.key),
                    goad_kind,
                    vec![],
                    vec![],
                    None,
                    vec![],
                    None,
                ));
                return Ok(outcome);
            }
        }
        continuous::lower_continuous(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native("unsupported continuous characteristics envelope")
        })?
    } else if ability.event == "token.create" {
        continuous::lower_continuous(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native("unsupported ability envelope for event \"token.create\"")
        })?
    } else if matches!(ability.event.as_str(), "damage" | "damage.results")
        || (v4 && ability.event == "damage.permission")
    {
        damage_rules::lower_damage_rule(&ctx, ability)?
            .ok_or_else(|| LoweringError::native("unsupported damage rule envelope"))?
    } else if matches!(ability.event.as_str(), "damage.dealt" | "damage.dealt.self") {
        if let Some(rule_kind) = damage_rules::lower_damage_rule(&ctx, ability)? {
            rule_kind
        } else {
            triggers::lower_trigger(&ctx, ability)?.ok_or_else(|| {
                LoweringError::native(format!(
                    "unsupported {} trigger envelope (active_zone={:?})",
                    ability.event, ability.active_zone
                ))
            })?
        }
    } else if ability.event == "action.permission" {
        if !v6 {
            return Err(LoweringError::native(
                "action.permission requires schema-v6",
            ));
        }
        if let Some(permission) = cast_permissions::lower_static_action_permission(&ctx, ability)? {
            return Ok(AbilityOutcome::static_ability(
                face_id,
                ability.key.clone(),
                AbilityKind::StaticActionPermission { permission },
            ));
        }
        if let Some(kind) = continuous::static_effects::prohibitions::try_lower_w8_static_action_permission(&ctx, ability)? {
            return Ok(AbilityOutcome::static_ability(
                face_id,
                ability.key.clone(),
                kind,
            ));
        }
        if let Some(kind) = action_permission_rules::lower_action_permission_rule(&ctx, ability)? {
            return Ok(AbilityOutcome::static_ability(
                face_id,
                ability.key.clone(),
                kind,
            ));
        }
        if let Some((timing, ops)) = opening_hand_reveal::lower_opening_hand_reveal(&ctx, ability, derivatives)? {
            return Ok(AbilityOutcome {
                face_id,
                ability: Some(make_ability(
                    ability.key.clone(),
                    AbilityKind::OpeningHandReveal { timing },
                    vec![],
                    ops,
                    None,
                    vec![],
                    None,
                )),
                extra_abilities: vec![],
                keywords: vec![],
                pseudo_keywords: vec![],
                qualified_tags: vec![],
                conspire_specs: vec![],
            });
        }
        return Err(LoweringError::native(
            "unsupported ability envelope for event \"action.permission\"",
        ));
    } else if ability.event == "life.change" {
        life_replacement::lower_life_replacement_rule(&ctx, ability)?
            .ok_or_else(|| LoweringError::native("unsupported ability envelope for event \"life.change\""))?
    } else if ability.event == "life.gain.permission" {
        life_replacement::lower_life_gain_permission_rule(&ctx, ability)?
            .ok_or_else(|| LoweringError::native("unsupported ability envelope for event \"life.gain.permission\""))?
    } else if ability.event == "draw.permission"
        && ability.handlers.iter().any(|handler| {
            handler.get("handler_id").and_then(serde_json::Value::as_str)
                == Some("restriction.draw.maximum-per-turn.v1")
        })
    {
        instructions::library_hand::draw::lower_draw_limit(&ctx, ability)?
    } else if ability.event == "draw" {
        if let Some(kind) = instructions::library_hand::draw::try_lower_draw_replacement(&ctx, ability)? {
            return Ok(AbilityOutcome::static_ability(
                face_id,
                ability.key.clone(),
                kind,
            ));
        }
        return Err(LoweringError::native(
            "unsupported ability envelope for event \"draw\"",
        ));
    } else if ability.event == "cast.static.rule" {
        if !v6 {
            return Err(LoweringError::native("cast.static.rule requires schema-v6"));
        }
        if is_split_second_stack_static(ability) {
            return Ok(AbilityOutcome::keyword_only(
                face_id,
                vec![Keyword::SplitSecond],
                vec![],
            ));
        }
        if let Some(rule) = crate::lowering::cast_permissions::static_rules::lower_cast_static_rule(&ctx, ability)? {
            return Ok(AbilityOutcome::static_ability(
                face_id,
                ability.key.clone(),
                AbilityKind::CastStaticRule { rule },
            ));
        }
        return Err(LoweringError::native(
            "unsupported ability envelope for event \"cast.static.rule\"",
        ));
    } else if v6 && ability.event == "permanent.enter.self"
        && ability.has_coverage("gift") && ability.has_capability("casting.additional_cost.gift_card_spell")
    {
        use _np_rules_native::game::artifacts::cost::{GiftCostSpec, GiftKind};
        if header.is_land || header.is_spell_form || implicit_spell_cost.is_some()
            || ability.cost_schema != Some(serde_json::json!({
                "gift_permanent_promise":{"kind":"an Octopus","schema_version":1}
            }))
        {
            return Err(LoweringError::native("permanent gift requires its single authored promise price"));
        }
        // The optional price belongs to the implicit permanent spell.
        // Only the effect and arrival guard belong to the triggered ability.
        let mut trigger = ability.clone();
        trigger.cost_schema = None;
        let kind = triggers::lower_trigger(&ctx, &trigger)?
            .ok_or_else(|| LoweringError::native("permanent gift lacks its exact arrival trigger"))?;
        if !matches!(&kind, AbilityKind::Triggered {
            event: _np_rules_native::game::artifacts::TriggerEvent::Subscription(
                _np_rules_native::game::events::Subscription {
                    intervening: Some(_np_rules_native::game::events::InterveningCondition::SourceGiftPromised), ..
                }
            ),
        }) {
            return Err(LoweringError::native("permanent gift requires a paid arrival condition"));
        }
        *implicit_spell_cost = Some(CostSpec {
            gift: Some(GiftCostSpec { kind: GiftKind::Octopus }), ..Default::default()
        });
        kind
    } else if is_opponent_top_reveal(ability) && ctx.schema_version == 6 {
        use _np_rules_native::game::events::{Cardinality, SourceRoster, Subscription, Timing};
        AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield, timing: Timing::opponent_casts_a_spell(),
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }) }
    } else if matches!(
        ability.event.as_str(),
        "spell.cast"
            | "spell.mana_paid"
            | "step.begin"
            | "creature.attacks"
            | "permanent.enter"
            | "permanent.enter.self"
    ) {
        if v6 && ability.event == "spell.cast" && ability.active_zone == "stack" {
            if let Some(keyword) = lower_stack_spell_cast_keyword(ability) {
                return Ok(AbilityOutcome::keyword_only(face_id, vec![keyword], vec![]));
            }
        }
        triggers::lower_trigger(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native(format!(
                "unsupported {} trigger envelope (active_zone={:?})",
                ability.event, ability.active_zone
            ))
        })?
    } else if ability.event == "combat.declaration" {
        combat_restrictions::lower_combat_restriction(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native("unsupported combat declaration restriction envelope")
        })?
    } else if ability.event == "combat.attack.permission" {
        continuous::lower_attack_permission(&ctx, ability)?
    } else if ability.event == combat_block_rules::COMBAT_BLOCK_EVENT {
        combat_block_rules::lower_combat_block_rule(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native("unsupported ability envelope for event \"combat.block\"")
        })?
    } else if ability.event == crate::lowering::continuous::static_effects::turn_step_skip::TURN_STEP_SKIP_EVENT {
        let rule = crate::lowering::continuous::static_effects::turn_step_skip::lower_turn_step_skip_rule(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native("unsupported ability envelope for event \"turn.step.skip\"")
        })?;
        return Ok(AbilityOutcome::static_ability(
            face_id,
            ability.key.clone(),
            AbilityKind::TurnStepSkipRule { rule },
        ));
    } else if ability.event == crate::lowering::continuous::static_effects::untap::UNTAP_STEP_EVENT {
        let rule = crate::lowering::continuous::static_effects::untap::lower_untap_step_rule(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native("unsupported ability envelope for event \"untap.step\"")
        })?;
        return Ok(AbilityOutcome::static_ability(
            face_id,
            ability.key.clone(),
            AbilityKind::UntapStepRule { rule },
        ));
    } else if ability.event == deck_construction::DECK_CONSTRUCTION_EVENT {
        let rule = deck_construction::lower_deck_construction_rule(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native("unsupported ability envelope for event \"deck.construction\"")
        })?;
        if matches!(
            rule.rule,
            _np_rules_native::game::artifacts::DeckConstructionRuleKind::Designated { .. }
        ) && (header.is_spell_form || !header.legendary)
        {
            return Err(LoweringError::native(
                "designated deck construction permission requires a legendary non-spell source",
            ));
        }
        return Ok(AbilityOutcome::static_ability(
            face_id,
            ability.key.clone(),
            AbilityKind::DeckConstructionRule { rule },
        ));
    } else if ability.event == "mana.step.retention" {
        return Ok(AbilityOutcome::static_ability(
            face_id,
            ability.key.clone(),
            lower_mana_conversion(&ctx, ability)?
                .map(Ok).unwrap_or_else(|| lower_mana_step_retention(ctx.schema_version, ability))?,
        ));
    } else if ability.event == "keyword_action.investigate" {
        keyword_dispatch::lower_investigate_observer(ctx.schema_version, ability)?
    } else if ability.has_capability("trigger.beginning_combat.investigate_per_goaded_then_ungoad") {
        keyword_dispatch::lower_combat_investigation_observer(ctx.schema_version, ability)?
    } else if ability.has_capability("library.top.source_chosen_creature_type") && ctx.schema_version == 6 {
        use _np_rules_native::game::artifacts::trigger::PlayerRelation;
        use _np_rules_native::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
        use _np_rules_native::game::scheduler::Step;
        if ability.event != "step.begin" || ability.active_zone != "battlefield"
            || ability.trust_level != "trusted" || ability.requires_arbiter
            || ability.target_schema.is_some() || ability.cost_schema.is_some()
            || ability.trigger_limit.is_some() || !ability.modes.is_empty() || !ability.handlers.is_empty()
            || !ability.has_coverage("current_ability_fragment_required")
            || !["library.select.fixed_controller", "trigger.effect.fixed_event", "trigger.placement.apnap"]
                .iter().all(|cap| ability.has_capability(cap))
            || ability.event_condition.as_ref() != Some(&serde_json::json!({"all":[
                {"field":"player","op":"eq","value":"$source.controller"},
                {"field":"step","op":"eq","value":"upkeep"},
            ]}))
            || !matches!(ability.effects.as_slice(), [node]
                if node["op"].as_str() == Some("fixed_library_selection")
                    && node["schema_version"].as_u64() == Some(6))
        {
            return Err(LoweringError::native("chosen-creature window requires the exact controller upkeep producer"));
        }
        AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Step { step: Step::Upkeep,
                player: StepPlayer::Controller(PlayerRelation::Controller),
                only_first_postcombat_main: false },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }) }
    } else if matches!(
        ability.event.as_str(),
        "player.scried" | "player.surveilled" | "creature.explores" | "library.searched" | "permanent.connives"
    ) {
        lower_library_action_trigger(ctx.schema_version, ability)?
    } else if ability.event == "zone.change" && ability.active_zone == "battlefield" {
        if let Some(kind) = entry::lower_battlefield_zone_replacement(&ctx, ability)? {
            return Ok(AbilityOutcome::static_ability(
                face_id,
                ability.key.clone(),
                kind,
            ));
        }
        triggers::lower_trigger(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native(format!(
                "unsupported ability envelope for event {:?}",
                ability.event
            ))
        })?
    } else {
        triggers::lower_trigger(&ctx, ability)?.ok_or_else(|| {
            LoweringError::native(format!(
                "unsupported ability envelope for event {:?}",
                ability.event
            ))
        })?
    };

    if structural_catalog {
        if ability.event != "activate"
            || !ability.effects.is_empty()
            || !matches!(kind, AbilityKind::Activated { .. })
        {
            return Err(structural_catalog_error(ability));
        }
        let (attach_targets, attach_ops) =
            activations::equip_payload(&ctx, ability)?.ok_or_else(|| {
                structural_catalog_error(ability)
            })?;
        return Ok(AbilityOutcome::executable(
            face_id,
            make_ability(
                ability.key.clone(),
                kind,
                attach_targets,
                attach_ops,
                cost,
                vec![],
                None,
            ),
            pseudo_keywords,
        ));
    }

    if is_static_descriptor_kind(&kind)
        && (!ability.effects.is_empty() || ability.target_schema.is_some())
    {
        return Err(LoweringError::native(
            "static descriptor cannot erase executable instructions or targets",
        ));
    }

    if should_lower_ability_modes(v6, modes.is_empty(), &kind, &ability.target_schema) {
        let is_triggered = matches!(kind, AbilityKind::Triggered { .. });
        validate_modal_ability_branch_exclusivity(
            is_triggered,
            ability.effects.is_empty(),
            cost.is_some(),
        )?;
        let schema = ability.target_schema.as_ref().expect("checked Some");
        let lowered_modes =
            lower_modes(&ctx, schema, v6, derivatives, &mut extra_abilities)?;
        if lowered_modes.cast_mode_limit.is_some() {
            return Err(LoweringError::native(
                "cast_mode_limit is only supported on spells",
            ));
        }
        if !is_triggered && lowered_modes.distinct_trigger_modes_this_turn {
            return Err(LoweringError::native(
                "distinct_trigger_modes_this_turn_version is only supported on triggered abilities",
            ));
        }
        if !is_triggered && lowered_modes.min_modes == Some(0) {
            return Err(LoweringError::native(
                "zero-min optional modes are only supported on triggered abilities",
            ));
        }
        modes = lowered_modes.modes;
        mode_count = lowered_modes.mode_count;
        min_modes = lowered_modes.min_modes;
        max_modes = lowered_modes.max_modes;
        allow_repeat_modes = lowered_modes.allow_repeat_modes;
    }

    if !modes.is_empty() {
        let mut ability_def = make_ability(
            ability.key.clone(),
            kind,
            vec![],
            vec![],
            cost,
            modes,
            mode_count,
        );
        ability_def.min_modes = min_modes;
        ability_def.max_modes = max_modes;
        ability_def.allow_repeat_modes = allow_repeat_modes;
        return Ok(AbilityOutcome {
            face_id,
            ability: Some(ability_def),
            extra_abilities,
            keywords: vec![],
            pseudo_keywords,
            qualified_tags: vec![],
            conspire_specs: vec![],
        });
    }

    // Verified attachment triggers (Ardenn controlled attachment set, Equipment self-entry
    // attach / attach-and-grant / legendary-restricted attach, Living Weapon, For Mirrodin!,
    // and Job Select). Registers any derived token definitions into `derivatives`.
    if matches!(kind, AbilityKind::Triggered { .. }) {
        if let Some((attach_targets, attach_ops)) =
            attachments::lower_attachment_trigger_with_derivatives(&ctx, ability, derivatives)?
        {
            if !v6
                && matches!(
                    attach_ops.as_slice(),
                    [Operation::CreateTokenThenAttachSource { .. }]
                )
            {
                return Err(LoweringError::native(
                    "create_token_then_attach_source requires schema-v6",
                ));
            }
            if v6 {
                if let AbilityKind::Triggered { event } = &kind {
                    record_equip_token_trigger_keywords(
                        ability,
                        event,
                        &attach_targets,
                        cost.as_ref(),
                        &attach_ops,
                        &mut pseudo_keywords,
                    )?;
                }
            }
            let mut triggered = make_ability(
                ability.key.clone(),
                kind,
                attach_targets,
                attach_ops,
                cost,
                vec![],
                None,
            );
            if let [Operation::AttachTargetEquipment { to_source }] = triggered.instructions.as_slice() {
                triggered.target_groups = Operation::triggered_equipment_groups(
                    *to_source, ability.event == "permanent.enter.self",
                );
            }
            if matches!(triggered.instructions.as_slice(), [Operation::OptionalControlled { optional }]
                if matches!(optional.body.as_slice(), [Operation::AttachTargetEquipment { to_source: false }]))
            {
                triggered.target_groups = Operation::optional_entry_equipment_groups();
            }
            // The attachment recognizer verifies the exact "up to one" group.
            // This fast path returns before the ordinary group lowering below.
            if matches!(
                triggered.instructions.as_slice(),
                [Operation::AttachTargetToEntry { target: 0 }]
            ) {
                use _np_rules_native::game::artifacts::action_targets::{
                    TargetCount, TargetGroup, TargetGroupId,
                };
                let [equipment]: [TargetRequirement; 1] =
                    std::mem::take(&mut triggered.targets).try_into().map_err(|_| {
                        LoweringError::native("expected one entry Equipment target requirement")
                    })?;
                triggered.target_groups.push(TargetGroup::new(
                    TargetGroupId(0),
                    equipment,
                    TargetCount::UpTo(1),
                ));
            }
            return Ok(AbilityOutcome::executable(face_id, triggered, pseudo_keywords));
        }
    }

    let counter_pair = instructions::counters_tokens::counter_group_pair(&ctx, ability);
    use _np_rules_native::game::artifacts::instruction::LinkedExileSubject;
    let delayed_blink = linked_exile::delayed_blink::parse(&ctx, ability)?;
    let exile_cohort = if let Some(group) = linked_exile::cohorts::opponent_nonland_group(&ctx, ability)? {
        Some((group, LinkedExileSubject::AnnouncedOpponentNonlands))
    } else {
        linked_exile::cohorts::nonsaga_nonland_group(&ctx, ability)?
            .map(|group| (group, LinkedExileSubject::AnnouncedNonSagaNonlands))
    };
    let restriction_groups = (v6 && matches!(kind, AbilityKind::Spell))
        .then(|| instructions::permanent_state::group_restrictions::target_groups(ability)).flatten();
    let (target_requirements, target_groups): (
        Vec<TargetRequirement>,
        Vec<_np_rules_native::game::artifacts::action_targets::TargetGroup>,
    ) = match &ability.target_schema {
        _ if restriction_groups.is_some() => (Vec::new(), restriction_groups.unwrap()),
        None if v6 && matches!(kind, AbilityKind::Spell)
            && instructions::give_control::has_paid_x_control_cohort(ability) =>
        {
            (Vec::new(), vec![_np_rules_native::game::artifacts::TargetGroup::paid_x_control_cohort()])
        }
        None if let Some(target) =
            instructions::damage_life::conditional_damage::implicit_target(&ctx) =>
        {
            (vec![target], Vec::new())
        }
        None if v6 && matches!(kind, AbilityKind::Spell)
            && instructions::counters_tokens::counter_growth::has_printed_target(&ctx) => {
            (vec![TargetRequirement::Creature], Vec::new())
        }
        None if v6 && matches!(kind, AbilityKind::Spell)
            && instructions::library_hand::mill::mill_then_graveyard_land_shrink(&ctx) => {
            (vec![TargetRequirement::Creature], Vec::new())
        }
        None if v6 && matches!(kind, AbilityKind::Spell)
            && instructions::damage_life::recipient_sets::attacking_creature_drain_target(&ctx) => {
            (vec![TargetRequirement::OpponentPlayer], Vec::new())
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Spell)
            && choose_option::tap_state::has_distinct_pair(ability) => {
            (Vec::new(), choose_option::tap_state::lower_pair_group(&ctx, schema)?)
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Spell)
            && choose_option::selected_players::uses_announced_players(ability) => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        None if v6 && matches!(kind, AbilityKind::Spell)
            && instructions::counters_tokens::sets::has_three_scaled_creature_roles(&ctx, ability) => {
            (Vec::new(), _np_rules_native::game::artifacts::action_targets::TargetGroup::three_distinct_creature_roles().to_vec())
        }
        Some(_) if v6 && matches!(kind, AbilityKind::Spell)
            && instructions::counters_tokens::sets::has_counter_power_tax(ability) => {
            (Vec::new(), _np_rules_native::game::artifacts::action_targets::TargetGroup::creature_and_optional_counter_spell().to_vec())
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Spell)
            && ability.has_capability("card.return.own_graveyard_per_color") =>
        {
            let groups = targets::lower_target_groups(&ctx, schema)?;
            if !_np_rules_native::game::artifacts::TargetGroup::own_graveyard_per_color(&groups) {
                return Err(LoweringError::native("per-color return requires five disjoint own graveyard roles"));
            }
            (Vec::new(), groups)
        }
        _ if delayed_blink.is_some() => linked_exile::delayed_blink::targets(delayed_blink.unwrap()),
        Some(_) if exile_cohort.is_some() => {
            (Vec::new(), exile_cohort.iter().map(|(group, _)| group.clone()).collect())
        }
        Some(_) if matches!(kind, AbilityKind::Activated { .. })
            && targets::opponent_graveyard_exile_then_explore(&ctx, ability) =>
        {
            (Vec::new(), vec![_np_rules_native::game::artifacts::action_targets::TargetGroup::opposing_graveyard_pair()])
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Activated { .. })
            && schema.get("count_parameter").is_some()
            && ability.effects.iter().any(|effect| effect.get("op").and_then(Value::as_str)
                == Some("verse_counter_sacrifice_resolve")) =>
        {
            let (group, _) = instructions::zone_moves::sacrifice::verse_destruction(ability)?;
            (Vec::new(), vec![group])
        }
        Some(schema)
            if v6
                && is_resolving_kind_for_target_groups(&kind)
                && schema
                    .as_object()
                    .is_some_and(|m| m.contains_key("multikicker_target_cost")) =>
        {
            (
                Vec::new(),
                targets::lower_multikicker_target_group(&ctx, ability, schema)?,
            )
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Triggered { .. })
            && instructions::zone_moves::destruction_destroy_regen::optional_destroy_player_mill_shape(&ability.effects) =>
        {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Triggered { .. })
            && matches!(ability.effects.as_slice(), [exile, life]
                if exile["op"] == "exile_permanent_targets" && life["op"] == "life"
                    && life.get("optional_target_result").is_some()) => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Spell)
            && schema.get("groups").is_some()
            && ability.effects.iter().any(|effect| {
                effect.get("op").and_then(Value::as_str) == Some("place_counters_on_targets")
                    && effect.get("cards").and_then(Value::as_str)
                        .is_some_and(|binding| binding.starts_with("$target_group."))
            }) =>
        {
            let groups = instructions::counters_tokens::sets::counter_clause_groups(&ctx, schema)?;
            (Vec::new(), groups)
        }
        Some(schema)
            if v6 && (matches!(&kind, AbilityKind::Activated { .. })
                || (matches!(&kind, AbilityKind::Spell)
                    && ability.has_capability("casting.additional_cost.announced_creature_sacrifice")
                    && ability.has_capability("target.cardinality.mana_announced_x")
                    && cost.as_ref().is_some_and(|cost| cost.announced_x_objects)))
                && is_resolving_kind_for_target_groups(&kind)
                && ability.effects.iter().any(|effect| {
                    effect.get("op").and_then(Value::as_str) == Some("destroy_targets")
                        && effect.pointer("/maximum_targets/kind").and_then(Value::as_str)
                            == Some("cast_x_effect_amount")
                }) =>
        {
            (Vec::new(), exact_x_destroy_groups(&ctx, schema, &ability.effects, cost.as_ref())?)
        }
        Some(schema)
            if v6 && matches!(kind, AbilityKind::Spell)
                && exact_x_destruction_clause(schema, &ability.effects) =>
        {
            if !ability.has_capability("target.cardinality.mana_announced_x") {
                return Err(LoweringError::native("X destruction requires declared target cardinality"));
            }
            (Vec::new(), exact_x_destroy_groups(
                &ctx, schema, &ability.effects[..1], cost.as_ref(),
            )?)
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Spell)
            && instructions::zone_moves::uses_battlefield_then_own_graveyard_return(&ability.effects) => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Triggered { .. })
            && (schema.get("opponent_graveyard_target_groups").is_some()
                || (schema.get("up_to") == Some(&serde_json::json!(1))
                    && matches!(ability.effects.as_slice(), [node]
                        if node["op"] == "reanimate" && node["schema_version"] == 109))) => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Triggered { .. })
            && instructions::zone_moves::uses_graveyard_reanimation_target_group(schema, ability) => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Triggered { .. })
            && instructions::counters_tokens::has_optional_creature_counter_removal(ability) => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Triggered { .. })
            && instructions::control_stack_turns::skip::has_targeted_untap_skip_and_tap(ability) => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Spell)
            && (instructions::control_stack_turns::extra_turn::has_grouped_turn_and_return(ability)
                || choose_option::dungeon::has_optional_creature_return_and_venture(ability)) => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6 && instructions::zone_moves::graveyard_exile_results::copies(ability).is_some() => {
            let group = instructions::zone_moves::graveyard_exile_results::copy_group(&ctx, ability, schema)?;
            (Vec::new(), vec![group])
        }
        Some(schema) if v6 && instructions::zone_moves::graveyard_exile_results::outcome(ability).is_some() => {
            let group = instructions::zone_moves::graveyard_exile_results::target_group(&ctx, ability, schema)?;
            (Vec::new(), vec![group])
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Activated { .. })
            && (instructions::zone_moves::announced_move::is_activated_creature_return(ability)
                || instructions::zone_moves::has_announced_player_graveyards(ability)) => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Spell)
            && instructions::zone_moves::announced_move::has_announced_target_move(ability) => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6
            && matches!(ability.effects.as_slice(), [node]
                if instructions::modifiers_keywords::stat_changes_modify_multi::has_announced_fixed_modifier(node))
            && (matches!(kind, AbilityKind::Spell)
                || (matches!(kind, AbilityKind::Activated { .. })
                    && activations::verified_hand_channel_x(&ctx)?)) =>
        {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Spell)
            && let Some(group) = instructions::counters_tokens::token_batch::selected_copy_batch_group(
                schema, &ability.effects,
            ) => {
            (Vec::new(), vec![group])
        }
        Some(schema) if v6 && matches!(kind, AbilityKind::Spell)
            && (tokens::roles::has_grouped_wicked_role(ability)
                || tokens::roles::has_optional_wicked_role(ability)) => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6 && cost.as_ref().is_some_and(|spec| spec.per_target_mana.is_some()) => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if counter_pair.is_some() => {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) if v6 && instructions::counters_tokens::sets::is_typed_group_counter_effect(&ability.effects) => {
            (Vec::new(), instructions::counters_tokens::sets::lower_typed_counter_target_groups(&ctx, schema)?)
        }
        Some(_) if v6 && matches!(&kind, AbilityKind::Activated { activation }
            if activation.access == _np_rules_native::game::artifacts::ActivationAccess::HandOwner
                && activation.cost.discard_source)
            && activations::channel::has_discard_source_graveyard_exile(ability) =>
        {
            (Vec::new(), vec![
                _np_rules_native::game::artifacts::action_targets::TargetGroup::discard_source_graveyard_exile()
            ])
        }
        Some(_) if let Some(group) = choose_option::mana_payment::energy_reanimation_group(&ctx, ability) => {
            (Vec::new(), vec![group])
        }
        Some(schema)
            if should_lower_target_groups_for_ability(v6, &kind, schema, &ability.effects) =>
        {
            (Vec::new(), targets::lower_target_groups(&ctx, schema)?)
        }
        Some(schema) => (targets::lower_targets(&ctx, schema)?, Vec::new()),
        None if matches!(kind, AbilityKind::Activated { .. })
            && (instructions::modifiers_keywords::implicit_blocker_filter_target(&ctx, ability)
                || gain_control::implicit_tap_or_control_target(&ctx, ability)) =>
            (vec![TargetRequirement::Creature], Vec::new()),
        None if matches!(kind, AbilityKind::Activated { .. })
            && instructions::counters_tokens::sets::implicit_counter_kind_increment_target(&ctx, ability) =>
            (vec![TargetRequirement::PermanentOrPlayer], Vec::new()),
        None if matches!(kind, AbilityKind::Activated { .. })
            && instructions::damage_life::printed_token_or_planeswalker_damage(&ctx, ability) => (
                vec![TargetRequirement::creature_token_player_or_planeswalker()], Vec::new(),
            ),
        None => (
            instructions::damage_life::implicit_combat_damage_target(&ctx, ability)
                .or_else(|| instructions::creature_modifiers::implicit_creature_modifier_target(&ctx, ability))
                .into_iter().collect(),
            Vec::new(),
        ),
    };
    let is_synthetic_crew = battles_vehicles::is_synthetic_crew_ability(&kind, ability);
    let mut lowered_instructions: Vec<Operation> = Vec::with_capacity(ability.effects.len());
    let destroy_block_pair = v6 && ability.event == "creature.blocks"
        && ability.active_zone == "battlefield"
        && ability.target_schema.is_none() && ability.cost_schema.is_none()
        && ability.handlers.is_empty() && ability.modes.is_empty()
        && ability.has_capability("trigger.event.block_pair_counterpart")
        && ability.has_capability("permanent.destroy.effect")
        && ability.effects == [
            serde_json::json!({"op":"destroy","card":"$source.zone_object"}),
            serde_json::json!({"op":"destroy","card":"$event.block_counterpart"}),
        ]
        && matches!(&kind, AbilityKind::Triggered {
            event: _np_rules_native::game::artifacts::TriggerEvent::Subscription(
                _np_rules_native::game::events::Subscription {
                    timing: _np_rules_native::game::events::Timing::BlockPair { attacker: Some(_) },
                    ..
                }),
        });
    if matches!(&kind, AbilityKind::Activated {activation}
        if activation.access == ActivationAccess::BattlefieldAnyPlayer)
    {
        use _np_rules_native::game::artifacts::ActivationTiming;
        let AbilityKind::Activated { activation } = &kind else { unreachable!() };
        if !target_requirements.is_empty() || !target_groups.is_empty() || !ability.modes.is_empty() {
            return Err(LoweringError::native("public activation cannot declare targets or modes"));
        }
        match activation.timing {
            ActivationTiming::Priority if activation.cost.mana.generic > 0
                && (activations::is_public_power_double_body(&ability.effects)
                    || instructions::zone_moves::destruction_removal_sac::
                        self_prevention_suspension_price(&ctx, ability).is_some()) =>
            {
                lowered_instructions.push(instructions::lower_instruction_with_derivatives(
                    &ctx.for_instruction(0), &ability.effects[0], &[], derivatives,
                )?);
            }
            ActivationTiming::Priority if ability.effects.len() == 2 => {
                lowered_instructions.push(Operation::DestroySource);
                lowered_instructions.push(instructions::lower_instruction_with_derivatives(
                    &ctx.for_instruction(1), &ability.effects[1], &[], derivatives,
                )?);
            }
            ActivationTiming::SourceOpponentsSorcery if ability.effects ==
                [serde_json::json!({"op": "destroy", "card": "$source.zone_object"})] =>
            {
                lowered_instructions.push(Operation::DestroySource);
            }
            ActivationTiming::AnyUpkeep | ActivationTiming::ActivatorsDrawStep if ability.effects.len() == 1 => {
                lowered_instructions.push(instructions::lower_instruction_with_derivatives(
                    &ctx.for_instruction(0), &ability.effects[0], &[], derivatives,
                )?);
            }
            _ => return Err(LoweringError::native("public activation has unsupported effect instructions")),
        }
    } else if let Some(operation) = result_draws::lower(
        &ctx, ability, &kind, &target_requirements, &target_groups,
    )? {
        if !modes.is_empty() {
            return Err(LoweringError::native("draw result cannot occupy a mode"));
        }
        lowered_instructions.push(operation);
    } else if let Some(operation) = instructions::library_hand::lower_entry_clash(&ctx, ability) {
        if !target_requirements.is_empty() || !target_groups.is_empty() || !modes.is_empty() {
            return Err(LoweringError::native("Clash entry gained unrelated targets or modes"));
        }
        lowered_instructions.push(operation);
    } else if destroy_block_pair {
        lowered_instructions.push(Operation::DestroyBlockingPair);
    } else if v6 && matches!(kind, AbilityKind::Spell) && untap_and_modify_creatures(&ability.effects) {
        use _np_rules_native::game::artifacts::action_targets::{TargetCount, TargetGroupId};
        let [group] = target_groups.as_slice() else {
            return Err(LoweringError::native("untap and modify needs one shared creature group"));
        };
        if !ability.target_schema.as_ref().is_some_and(untap_and_modify_target_schema)
            || group.id != TargetGroupId(0)
            || !matches!(group.count, TargetCount::UpTo(2) | TargetCount::Range { minimum: 0 | 1, maximum: 2 })
            || !target_requirements.is_empty()
            || !["permanent.untap.effect", "resolution.target_set.ordered_results",
                "continuous.resolution.fixed_target_characteristic_set",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "resolution.effect.fixed_homogeneous_target_set", "target.revalidate_resolution"]
                .iter().all(|cap| ability.has_capability(cap))
        {
            return Err(LoweringError::native("invalid shared untap and modify target contract"));
        }
        // One announcement and one CR 608.2b legality snapshot cover both instructions.
        lowered_instructions.push(Operation::UntapAndModifyAnnouncedCreatures {
            power: 2, toughness: 2,
        });
    } else if let Some(selection) = delayed_blink {
        let (mut operations, child) = linked_exile::delayed_blink::lower(&ability.key, selection);
        if selection == _np_rules_native::game::artifacts::instruction::LinkedBlinkSubject::AnnouncedNontokenCreature {
            use _np_rules_native::game::artifacts::cost::{GiftCostSpec, GiftKind};
            if cost.as_ref() != Some(&CostSpec {
                gift: Some(GiftCostSpec { kind: GiftKind::Fish }), ..Default::default()
            }) || !matches!(kind, AbilityKind::Spell) {
                return Err(LoweringError::native("Fish Gift blink lost its authored optional price"));
            }
            let fish = tokens::lower_fixed_token(&ctx.for_instruction(0), &serde_json::json!({
                "op":"create_token","controller":"$controller","quantity":1,"name":"Fish Token",
                "characteristics":{"type_line":"Token Creature — Fish","colors":["U"],"power":"1","toughness":"1",
                    "literal_token_name_version":1}
            }))?;
            let token = tokens::register_token(derivatives, fish);
            operations.insert(0, Operation::CreatePromisedToken { token });
            pseudo_keywords.push("gift".into());
        }
        lowered_instructions = operations;
        extra_abilities.push(child);
    } else if let Some((_, subject)) = exile_cohort {
        lowered_instructions.push(Operation::LinkedExileSetup {
            lifetime: _np_rules_native::game::state::ExileLinkLifetime::ReturnOnSourceDeparture,
            subject,
        });
    } else if let Some(operations) = linked_exile::cohorts::graveyard_exchange(&ctx, ability)? {
        lowered_instructions = operations;
    } else if let Some(operations) = linked_exile::lower_immediate_subtype_draw(&ctx, ability, &target_requirements)? {
        lowered_instructions = operations;
    } else if let Some(operations) = linked_exile::lower_immediate_first_strike(&ctx, ability, &target_requirements)? {
        lowered_instructions = operations;
    } else if let Some(operations) =
        linked_exile::lower_post_return_subtype_counter(&ctx, ability, &target_requirements)?
    {
        if !target_groups.is_empty() || !ability.modes.is_empty() {
            return Err(LoweringError::native("post-return subtype counter has an unexpected target or mode group"));
        }
        lowered_instructions = operations;
    } else if let Some(operation) = instructions::zone_moves::reanimation_riders::lower_suspected_return(
        &ctx, &target_requirements, &target_groups, &kind,
    )? {
        lowered_instructions.push(operation);
    } else if v6 && matches!(kind, AbilityKind::Spell)
        && instructions::modifiers_keywords::distinct_creature_modifiers(&ability.effects)
    {
        if !target_requirements.is_empty() {
            return Err(LoweringError::native("distinct creature modifiers must retain group identities"));
        }
        lowered_instructions.extend(instructions::modifiers_keywords::lower_distinct_creature_modifiers(
            &ctx, &ability.effects, &target_groups,
        )?);
    } else if let Some(operation) =
        instructions::modifiers_keywords::lower_draw_hand_modifier(&ctx, &target_requirements, &target_groups)?
    {
        lowered_instructions.push(operation);
    } else if let Some(operation) = instructions::public_count_draw::lower(
        &ctx, &target_requirements, &target_groups,
    )? {
        lowered_instructions.push(operation);
    } else if let Some(operation) = instructions::control_stack_turns::outcome::lower_named_hand_cast_win(&ctx, ability)? {
        lowered_instructions.push(operation);
    } else if let Some((_, operations)) = triggers::cast_results::lower(ctx.schema_version, ability)? {
        lowered_instructions = operations;
    } else if !is_synthetic_crew {
        let role_control = tokens::roles::has_control_then_wicked_role(ability);
        for (index, effect) in ability.effects.iter().enumerate() {
            if role_control && matches!(index, 1 | 2) {
                continue;
            }
            let index = if role_control && index == 3 { 1 } else { index };
            if index > 0
                && linked_exile::is_paired_source_departure_return(
                    &ability.effects[index - 1],
                    effect,
                )
            {
                continue;
            }
            if let Some(pair) = &counter_pair {
                if index == 0 { lowered_instructions.push(pair.clone()); }
                continue;
            }
            let instr_ctx = ctx.for_instruction(index);
            if let Some(sequence) = instructions::library_hand::mill::lower_mill_then_graveyard_land_shrink(
                &instr_ctx, effect, &target_requirements,
            )? {
                lowered_instructions.extend(sequence);
                continue;
            }
            if let Some(sequence) = instructions::zone_moves::destruction_destroy_regen::lower_destroy_then_event_result(
                &instr_ctx, effect, &target_requirements,
            )? {
                lowered_instructions.extend(sequence);
                continue;
            }
            if let Some(sequence) = instructions::zone_moves::destruction_destroy_regen::lower_destroy_then_subtype_life(
                &instr_ctx, effect, &target_requirements,
            )? {
                lowered_instructions.extend(sequence);
                continue;
            }
            if let Some(sequence) = instructions::lower_hand_sequence(&instr_ctx, effect, &target_requirements)? {
                lowered_instructions.extend(sequence);
                continue;
            }
            if let Some(ops) = combat_restrictions::try_lower_ignore_defender_permission(
                &instr_ctx,
                effect,
                &target_requirements,
            )? {
                lowered_instructions.extend(ops);
                continue;
            }
            let op = instructions::lower_instruction_with_groups(
                &instr_ctx,
                effect,
                &target_requirements,
                &target_groups,
                derivatives,
            )?;
            lowered_instructions.push(op);
        }
        extra_abilities = delayed_trigger::collect_delayed_trigger_companions(
            &ctx,
            &ability.effects,
            &target_requirements,
            derivatives,
        )?;
    } else {
        lowered_instructions.push(Operation::AddSourceTypesUntilEndOfTurn {
            types: vec![CardType::Artifact, CardType::Creature],
        });
        if !ability.ability_id.starts_with("ability:granted:") {
            pseudo_keywords.push("crew".to_string());
        }
    }

    if v6 {
        if let AbilityKind::Triggered { event } = &kind {
            if event.soulbond_role().is_some() {
                if !target_requirements.is_empty()
                    || !target_groups.is_empty()
                    || cost.is_some()
                    || lowered_instructions.as_slice() != [Operation::SoulbondChoice]
                {
                    return Err(LoweringError::native(
                        "Soulbond entry role lacks its exact non-targeted native choice",
                    ));
                }
                pseudo_keywords.push("soulbond".to_string());
            }
            record_equip_token_trigger_keywords(
                ability,
                event,
                &target_requirements,
                cost.as_ref(),
                &lowered_instructions,
                &mut pseudo_keywords,
            )?;
            record_self_death_trigger_keywords(
                ability,
                event,
                &lowered_instructions,
                &mut pseudo_keywords,
            );
        }
    }

    if let Some(move_op) = terminal_source_move {
        lowered_instructions.push(move_op);
    }

    let mut ability_def = make_ability(
        ability.key.clone(),
        kind,
        target_requirements,
        lowered_instructions,
        cost,
        vec![],
        None,
    );
    ability_def.target_groups = target_groups;
    cast_permissions::cipher::validate_lowered_body(&ability_def.instructions)?;
    if matches!(ability_def.instructions.as_slice(), [
        Operation::PlaceSourceDepartureCounters { target: 0, death_only: true }
    ]) && let Some(schema) = ability.target_schema.as_ref()
        && schema.get("up_to").is_some()
    {
        let group = targets::lower_target_group(&ctx, schema)?;
        if !optional_departure_counter_count(group.count) {
            return Err(LoweringError::native("inconsistent optional departure-counter target"));
        }
        match (ability_def.targets.as_slice(), ability_def.target_groups.as_slice()) {
            ([requirement], []) if requirement == &group.requirement => {
                ability_def.targets.clear();
                ability_def.target_groups.push(group);
            }
            ([], [existing]) if existing == &group => {}
            _ => return Err(LoweringError::native("inconsistent optional departure-counter target")),
        }
    }
    let mut outcome = AbilityOutcome::executable(face_id, ability_def, pseudo_keywords);
    outcome.extra_abilities = extra_abilities;
    if let Some(def) = outcome.ability.as_ref() {
        record_ability_closure_tags(def, &mut outcome.keywords, &mut outcome.qualified_tags);
    }
    Ok(outcome)
}

pub(super) fn optional_departure_counter_count(
    count: _np_rules_native::game::artifacts::action_targets::TargetCount,
) -> bool {
    use _np_rules_native::game::artifacts::action_targets::TargetCount;
    count == TargetCount::up_to(1) || count == TargetCount::UpTo(1)
}

pub(super) struct LoweredModes {
    pub(super) modes: Vec<ModeDefinition>,
    pub(super) mode_count: Option<u16>,
    pub(super) min_modes: Option<u16>,
    pub(super) max_modes: Option<u16>,
    pub(super) allow_repeat_modes: bool,
    pub(super) distinct_trigger_modes_this_turn: bool,
    pub(super) cast_mode_limit: Option<_np_rules_native::game::artifacts::cost::CastModeLimitSpec>,
}

pub(super) fn lower_modes(
    ctx: &LoweringContext<'_>,
    schema: &Value,
    v6: bool,
    derivatives: &mut Vec<TokenDefinition>,
    extra_abilities: &mut Vec<AbilityDefinition>,
) -> LoweringResult<LoweredModes> {
    let mut mode_schema = targets::lower_mode_schema(ctx, schema)?;
    // The producer lists the paid maximum alongside the printed base count.
    // Keep that extension only on the authenticated Entwine price.
    if v6 && mode_schema.mode_count==1 && mode_schema.min_modes==1
        && mode_schema.max_modes==2 && !mode_schema.allow_repeat_modes
        && mode_schema.cast_mode_limit.is_none() && mode_schema.branches.len()==2
        && mode_schema.branches.iter().all(|branch|
            branch.targets.is_empty() && branch.target_groups.is_empty() && branch.effects.len()==1)
        && mode_schema.branches.iter().any(|branch|
            branch.effects[0].get("additional_land_plays").and_then(Value::as_u64)==Some(2))
        && let Some(ability)=ctx.current_ability
        && ability.has_capability("land.play.additional.turn_duration")
        && ability.has_capability("casting.additional_cost.entwine_fixed_modes")
        && costs::lower_spell_cost(ctx,ability)?.is_some_and(|cost|
            cost.entwine.is_some_and(|price|price.mode_ids.iter().map(|id|id.0)
                .eq(mode_schema.branches.iter().map(|branch|branch.mode_id))))
    {
        mode_schema.max_modes=1;
    }
    let mut modes = Vec::with_capacity(mode_schema.branches.len());
    for branch in mode_schema.branches {
        let mode_id_u8 = u8::try_from(branch.mode_id)
            .map_err(|_| LoweringError::native("mode ordinal exceeds u8 range"))?;
        let mode_ctx = ctx.for_mode(mode_id_u8)?;
        let mut instrs = Vec::with_capacity(branch.effects.len());
        for (index, effect) in branch.effects.iter().enumerate() {
            if index > 0
                && linked_exile::is_paired_source_departure_return(
                    &branch.effects[index - 1],
                    effect,
                )
            {
                continue;
            }
            let op = instructions::lower_instruction_with_groups(
                &mode_ctx.for_instruction(index),
                effect,
                &branch.targets,
                &branch.target_groups,
                derivatives,
            )?;
            instrs.push(op);
        }
        extra_abilities.extend(delayed_trigger::collect_delayed_trigger_companions(
            &mode_ctx,
            &branch.effects,
            &branch.targets,
            derivatives,
        )?);
        modes.push(ModeDefinition {
            id: ModeId(branch.mode_id),
            targets: branch.targets,
            instructions: instrs,
            target_groups: branch.target_groups,
            distinct_this_turn: mode_schema.distinct_trigger_modes_this_turn,
        });
    }
    // Keep exact `mode_count` when `min == max` (omitting `min_modes`/`max_modes`)
    // so `mode_body::select_bodies_for_ability` never sees a conflicting range;
    // emit `min_modes`/`max_modes` with `mode_count: None` for variable bounds.
    let (mode_count, min_modes, max_modes, allow_repeat_modes) = if v6 {
        if mode_schema.min_modes == mode_schema.max_modes {
            (
                (mode_schema.min_modes > 1).then_some(mode_schema.min_modes),
                None,
                None,
                mode_schema.allow_repeat_modes,
            )
        } else {
            (
                None,
                Some(mode_schema.min_modes),
                Some(mode_schema.max_modes),
                mode_schema.allow_repeat_modes,
            )
        }
    } else {
        (None, None, None, false)
    };
    Ok(LoweredModes {
        modes,
        mode_count,
        min_modes,
        max_modes,
        allow_repeat_modes,
        distinct_trigger_modes_this_turn: mode_schema.distinct_trigger_modes_this_turn,
        cast_mode_limit: mode_schema.cast_mode_limit,
    })
}
