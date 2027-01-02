//! Assemble lowered faces into checked card definitions and reconcile their printed evidence.

use crate::card_header::{
    ParsedHeader, lower_ordinary_printed_stats, lower_spacecraft_printed_stats,
    secondary_header_view,
};
use crate::printed_mana;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::cost::{BargainCostSpec, CasualtyCostSpec, ConspireCostSpec};
use np_card_program::artifacts::{
    AbilityDefinition, AbilityKind, ActivationAccess, AuraEnchant, CardDefinition,
    CardFaceDefinition, CardLayout, CardProvenance, CardType, CostSpec, Keyword, ModeDefinition,
    Operation, TokenDefinition, TriggerEvent,
};
use np_game_types::object::Zone;
use np_lower_cast_perms::cast_permissions::{
    char_slice, source_span, without_parenthetical_reminder,
};
use np_lower_continuous::printed_keywords::decayed::reconcile_phase6_keywords;
use np_lower_inst_control::ControlHooks;
use np_lower_inst_control::control_stack_turns::reconcile_tempting_offer_keyword;
use np_lower_inst_lib_search::manifest::reconcile_dread_keywords;
use np_lower_keywords::keyword_dispatch;
use np_lower_keywords::keyword_evidence::{
    collect_lowered_keyword_evidence, merge_keyword_evidence, oracle_has_ability_word_label,
    reconcile_power_up_learn_vanishing_keywords, reconcile_reinforce_and_provoke_keywords,
    reconcile_wave4b_keywords, reconcile_wave5a_keywords, reconcile_wave7a_keywords,
};
use np_lower_keywords::printed_heading::{
    heading_face_oracle_text, reconcile_modal_heading_keywords, reconcile_printed_heading_keywords,
};
use np_lower_layouts::{battles_vehicles, layouts_extra, saga, transform_layouts};
use np_lower_triggers_core::entry_and_zone::death_return::reconcile_persist_undying_keywords;
use np_lower_triggers_core::entry_and_zone::haunt::proves_printed_haunt;
use np_lowering_input::context::{self, LoweringContext, LoweringError, LoweringResult};
use np_lowering_input::input::{CardProgram, CardRecord};
use serde_json::Value;
use std::collections::BTreeSet;

/// Focused callbacks for remaining unextracted `np-lowering` orchestration.
pub struct FinalizationHooks<'a> {
    pub keyword_dispatch_hooks: &'a np_lower_keywords::KeywordDispatchHooks,
    pub control_hooks: &'a ControlHooks,
    pub nonfunctional_ability_words: &'a [&'a str],
    pub enlist_has_compiled_pair: fn(&[AbilityDefinition]) -> bool,
}

#[derive(Default)]
pub struct LoweredFaceOutputs {
    pub abilities: Vec<AbilityDefinition>,
    pub printed_keywords: Vec<Keyword>,
    pub pseudo_keywords: BTreeSet<String>,
    pub qualified_keyword_tags: BTreeSet<String>,
    pub aura_enchant: Option<AuraEnchant>,
    pub implicit_spell_cost: Option<CostSpec>,
    pub bargain: Vec<BargainCostSpec>,
    pub casualty: Vec<CasualtyCostSpec>,
    pub conspire_specs: Vec<ConspireCostSpec>,
}

fn make_ability(
    id: String,
    kind: AbilityKind,
    targets: Vec<TargetRequirement>,
    instructions: Vec<Operation>,
    costs: Option<CostSpec>,
    modes: Vec<ModeDefinition>,
    mode_count: Option<u16>,
) -> AbilityDefinition {
    AbilityDefinition {
        id,
        kind,
        targets,
        instructions,
        costs,
        modes,
        mode_count,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    }
}

fn is_basic_landwalk(keyword: Keyword) -> bool {
    matches!(
        keyword,
        Keyword::Plainswalk
            | Keyword::Islandwalk
            | Keyword::Swampwalk
            | Keyword::Mountainwalk
            | Keyword::Forestwalk
    )
}

pub fn attach_bargain_costs(
    abilities: &mut [AbilityDefinition],
    bargain: Vec<BargainCostSpec>,
    face_label: &str,
) -> LoweringResult<()> {
    if bargain.is_empty() {
        return Ok(());
    }
    if bargain.len() > 1 {
        return Err(LoweringError::native(format!(
            "{face_label}Multiple Bargain costs on one face are not supported"
        )));
    }
    let Some(spell) = abilities
        .iter_mut()
        .find(|a| matches!(a.kind, AbilityKind::Spell))
    else {
        return Err(LoweringError::native(format!(
            "{face_label}Bargain cost requires an owning Spell ability"
        )));
    };
    let cost = spell.costs.get_or_insert_with(CostSpec::default);
    if cost.bargain.is_some() {
        return Err(LoweringError::native(format!(
            "{face_label}Duplicate Bargain cost on owning Spell ability"
        )));
    }
    let spec = bargain.into_iter().next().expect("bargain len checked == 1");
    spec.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    cost.bargain = Some(spec);
    cost.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(())
}

pub fn attach_casualty_costs(
    abilities: &mut [AbilityDefinition],
    casualty: Vec<CasualtyCostSpec>,
    face_label: &str,
) -> LoweringResult<()> {
    if casualty.is_empty() {
        return Ok(());
    }
    let Some(spell) = abilities
        .iter_mut()
        .find(|a| matches!(a.kind, AbilityKind::Spell))
    else {
        return Err(LoweringError::native(format!(
            "{face_label}Casualty cost requires an owning Spell ability"
        )));
    };
    let mut seen = BTreeSet::new();
    let cost = spell.costs.get_or_insert_with(CostSpec::default);
    for existing in &cost.casualty {
        seen.insert(existing.instance_id.clone());
    }
    for spec in casualty {
        if !seen.insert(spec.instance_id.clone()) {
            return Err(LoweringError::native(format!(
                "{face_label}Duplicate Casualty instance_id: {}",
                spec.instance_id
            )));
        }
        cost.casualty.push(spec);
    }
    cost.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(())
}

fn finalize_secondary_face(
    record: &CardRecord,
    header: &ParsedHeader,
    schema_version: u16,
    mut sec_face: CardFaceDefinition,
    mut sec_out: LoweredFaceOutputs,
) -> LoweringResult<(CardFaceDefinition, BTreeSet<String>, BTreeSet<String>)> {
    let sec_header = secondary_header_view(header, &sec_face);

    if !sec_header.is_creature {
        let allowed_noncreature = if schema_version >= 6 {
            sec_out.printed_keywords.iter().copied().all(|kw| {
                is_v6_non_creature_keyword_allowed(&sec_header.card_types, &sec_header.subtypes, kw)
            })
        } else {
            schema_version >= 4
                && sec_header.card_types.contains(&CardType::Artifact)
                && sec_out.printed_keywords.len() == 1
                && sec_out.printed_keywords.contains(&Keyword::Indestructible)
        };
        if !sec_out.printed_keywords.is_empty() && !allowed_noncreature {
            return Err(LoweringError::native(
                "secondary face printed keywords on noncreature require creature or artifact indestructible",
            ));
        }
    }
    if schema_version < 4 && sec_out.printed_keywords.contains(&Keyword::Shroud) {
        return Err(LoweringError::native("shroud requires schema-v4"));
    }
    if schema_version < 6 && sec_out.printed_keywords.iter().any(|k| k.requires_v6()) {
        return Err(LoweringError::native("keyword requires schema-v6"));
    }

    if !sec_header.is_land
        && !sec_header.is_spell_form
        && !sec_out
            .abilities
            .iter()
            .any(|a| matches!(a.kind, AbilityKind::Spell))
    {
        let permanent_x_units =
            printed_mana::face_x_units(schema_version, &sec_header.complex_symbols)?;
        if permanent_x_units > 0 {
            if let Some(existing) = sec_out.implicit_spell_cost.as_mut() {
                if existing.has_kicker() || existing.x_units > 0 || !existing.addons.is_empty()
                {
                    return Err(LoweringError::native(
                        "The native price admits one fixed kicker, one repeatable addon, or one printed X",
                    ));
                }
                existing.x_units = permanent_x_units;
            } else {
                sec_out.implicit_spell_cost = Some(CostSpec {
                    objects: vec![],
                    x_units: permanent_x_units,
                    kicker: None,
                    addons: vec![],
                    payment_modifiers: vec![],
                    extended_mana: None,
                    ..Default::default()
                });
            }
        }
    }
    let expected_x = sec_header
        .complex_symbols
        .iter()
        .filter(|sym| sym.as_str() == "X")
        .count();
    if expected_x > 0
        && !sec_out
            .implicit_spell_cost
            .as_ref()
            .is_some_and(|c| usize::from(c.x_units) == expected_x)
        && !sec_out.abilities.iter().any(|ability| {
            ability
                .costs
                .as_ref()
                .is_some_and(|c| usize::from(c.x_units) == expected_x)
        })
    {
        return Err(LoweringError::native(
            "secondary face printed X lacks its exact native cost declaration",
        ));
    }

    let sec_is_aura = sec_header.subtypes.iter().any(|s| s == "aura");
    if sec_is_aura != sec_out.aura_enchant.is_some() {
        return Err(LoweringError::native(
            "secondary face Aura card requires a complete versioned Enchant declaration",
        ));
    }
    let sec_spell_count = sec_out
        .abilities
        .iter()
        .filter(|a| matches!(a.kind, AbilityKind::Spell))
        .count();
    let sec_aura_targets = sec_out
        .aura_enchant
        .as_ref()
        .map(|enchant| vec![enchant.target_requirement()]);

    if sec_out.implicit_spell_cost.is_some()
        && (sec_header.is_land || sec_header.is_spell_form || sec_spell_count > 0)
    {
        return Err(LoweringError::native(
            "secondary face authored permanent price does not bind the ordinary synthesized spell",
        ));
    }
    if sec_spell_count > 1 || (sec_header.is_spell_form && sec_spell_count != 1) {
        return Err(LoweringError::native(
            "secondary face unsupported or incomplete casting program inventory",
        ));
    }
    let castable_secondary = matches!(
        header.layout,
        CardLayout::ModalDfc | CardLayout::Split | CardLayout::Adventure
    );
    if !sec_header.is_land
        && sec_spell_count == 0
        && (castable_secondary
            || sec_out.implicit_spell_cost.is_some()
            || sec_aura_targets.is_some())
    {
        sec_out.abilities.insert(
            0,
            make_ability(
                format!("{}:spell:{}", record.oracle_id, sec_face.face_id),
                AbilityKind::Spell,
                sec_aura_targets.unwrap_or_default(),
                vec![],
                sec_out.implicit_spell_cost.take(),
                vec![],
                None,
            ),
        );
    } else if let Some(expected_targets) = sec_aura_targets {
        if let Some(spell) = sec_out
            .abilities
            .iter_mut()
            .find(|a| matches!(a.kind, AbilityKind::Spell))
        {
            if spell.targets.is_empty() {
                spell.targets = expected_targets;
            } else if spell.targets != expected_targets {
                return Err(LoweringError::native(
                    "secondary face Aura spell and Enchant declaration require identical typed targets",
                ));
            }
        }
    }

    attach_bargain_costs(
        &mut sec_out.abilities,
        sec_out.bargain,
        "secondary face ",
    )?;
    attach_casualty_costs(
        &mut sec_out.abilities,
        sec_out.casualty,
        "secondary face ",
    )?;
    attach_conspire_specs(&mut sec_out.abilities, sec_out.conspire_specs)?;
    printed_mana::retain_face_special_price(
        schema_version,
        &sec_header.complex_symbols,
        &mut sec_out.abilities,
    )?;

    if (sec_header.card_types.contains(&CardType::Planeswalker)
        || sec_header.card_types.contains(&CardType::Battle))
        && !sec_out
            .abilities
            .iter()
            .any(|ability| !matches!(ability.kind, AbilityKind::Spell))
    {
        return Err(LoweringError::native(
            "secondary face planeswalker or battle requires closed authored non-spell abilities",
        ));
    }

    let sec_saga_final_chapter =
        saga::validate_saga_definition(sec_header.is_saga, &sec_out.abilities, schema_version)?;

    for kw in sec_out.printed_keywords {
        if matches!(kw, Keyword::Cascade | Keyword::Storm) || !sec_face.keywords.contains(&kw) {
            sec_face.keywords.push(kw);
        }
    }
    sec_face.keywords.sort();
    sec_face.aura_enchant = sec_out.aura_enchant;
    sec_face.saga_final_chapter = sec_saga_final_chapter;
    if let Some(printed) = &header.secondary_variable_stats {
        (sec_face.power, sec_face.toughness) =
            transform_layouts::resolve_face_stats(printed, &sec_out.abilities)?;
    }
    sec_face.abilities = sec_out.abilities;

    Ok((
        sec_face,
        sec_out.pseudo_keywords,
        sec_out.qualified_keyword_tags,
    ))
}

#[allow(clippy::too_many_arguments)]
pub fn finalize_card_definition(
    record: &CardRecord,
    program: &CardProgram,
    header: &ParsedHeader,
    schema_version: u16,
    abilities: Vec<AbilityDefinition>,
    printed_keywords: Vec<Keyword>,
    pseudo_keywords: BTreeSet<String>,
    qualified_keyword_tags: BTreeSet<String>,
    aura_enchant: Option<AuraEnchant>,
    implicit_spell_cost: Option<CostSpec>,
    derivatives: &[TokenDefinition],
    hooks: &FinalizationHooks<'_>,
) -> LoweringResult<CardDefinition> {
    finalize_card_definition_with_secondary(
        record,
        program,
        header,
        schema_version,
        LoweredFaceOutputs {
            abilities,
            printed_keywords,
            pseudo_keywords,
            qualified_keyword_tags,
            aura_enchant,
            implicit_spell_cost,
            bargain: Vec::new(),
            casualty: Vec::new(),
            conspire_specs: Vec::new(),
        },
        LoweredFaceOutputs::default(),
        derivatives,
        hooks,
    )
}

fn attach_conspire_specs(
    abilities: &mut [AbilityDefinition],
    conspire_specs: Vec<ConspireCostSpec>,
) -> LoweringResult<()> {
    if conspire_specs.is_empty() {
        return Ok(());
    }
    let spell = abilities
        .iter_mut()
        .find(|a| matches!(a.kind, AbilityKind::Spell))
        .ok_or_else(|| {
            LoweringError::native("Conspire cost requires an owning spell ability")
        })?;
    let cost = spell.costs.get_or_insert_with(CostSpec::default);
    for spec in conspire_specs {
        spec.validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        if cost
            .conspire
            .iter()
            .any(|existing| existing.instance_id == spec.instance_id)
        {
            return Err(LoweringError::native(format!(
                "Duplicate ConspireCostSpec instance_id {:?}",
                spec.instance_id
            )));
        }
        cost.conspire.push(spec);
    }
    Ok(())
}

/// The compact keyword inventory sometimes reports only "landwalk", or no
/// keyword at all. Recover the exact printed qualification before performing
/// the ordinary comparison against the executable keyword inventory.
pub fn printed_qualified_landwalks(text: &str) -> impl Iterator<Item = String> + '_ {
    text.lines().filter_map(|line| {
        let heading = line
            .trim()
            .split_once(" (")
            .map_or(line.trim(), |(heading, _)| heading);
        let keyword = context::keyword_from_name(heading)?;
        (keyword.is_qualified_landwalk() && heading.eq_ignore_ascii_case(keyword.label()))
            .then(|| keyword.label().to_ascii_lowercase())
    })
}

#[allow(clippy::too_many_arguments)]
pub fn finalize_card_definition_with_secondary(
    record: &CardRecord,
    program: &CardProgram,
    header: &ParsedHeader,
    schema_version: u16,
    primary_out: LoweredFaceOutputs,
    secondary_out: LoweredFaceOutputs,
    derivatives: &[TokenDefinition],
    hooks: &FinalizationHooks<'_>,
) -> LoweringResult<CardDefinition> {
    let LoweredFaceOutputs {
        mut abilities,
        mut printed_keywords,
        pseudo_keywords,
        qualified_keyword_tags,
        aura_enchant,
        mut implicit_spell_cost,
        bargain,
        casualty,
        mut conspire_specs,
    } = primary_out;
    let (mut secondary_face, sec_pseudo_keywords, sec_qualified_tags) = match header
        .secondary_face
        .clone()
    {
        Some(sec) => {
            let (finalized_sec, sec_pseudo, sec_qual) =
                finalize_secondary_face(record, header, schema_version, sec, secondary_out)?;
            (Some(finalized_sec), sec_pseudo, sec_qual)
        }
        None => (None, BTreeSet::new(), BTreeSet::new()),
    };
    let siege_defeat = schema_version == 6
        && header.layout == CardLayout::Transform
        && battles_vehicles::is_siege_battle(&header.card_types, &header.subtypes)
        && abilities.iter().any(|ability| matches!(
            &ability.kind,
            AbilityKind::Entry { rule: np_card_program::artifacts::entry::EntryRule::IntrinsicCounter {
                counter: np_card_program::artifacts::CounterKind::Defense,
                required_type: Some(np_card_program::artifacts::entry::IntrinsicCounterType::Battle),
                amount,
            }} if *amount > 0
        ))
        && secondary_face.as_ref().is_some_and(|back| {
            back.face_id != header.primary_face_id
                && back.mana_cost.is_none()
                && back.aura_enchant.is_none()
                && !back.card_types.iter().any(|kind| matches!(
                    kind, CardType::Land | CardType::Instant | CardType::Sorcery | CardType::Battle
                ))
                && !back.abilities.iter().any(|ability| matches!(ability.kind, AbilityKind::Spell))
        });
    if siege_defeat {
        use np_card_program::artifacts::ObjectPredicate;
        use np_card_program::event_spec::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing};
        let back = secondary_face.as_mut().expect("Siege has its verified second face");
        back.abilities.insert(0, make_ability(
            format!("{}:spell:{}", record.oracle_id, back.face_id),
            AbilityKind::Spell, vec![], vec![], None, vec![], None,
        ));
        abilities.push(make_ability(
            format!("{}:trigger:{}:intrinsic-siege-defeat", record.oracle_id, header.primary_face_id),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::CounterRemoved {
                    owner_only: false,
                    subject: SubjectRelation::Source,
                    predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                    counter: Some("defense".into()),
                    last_only: true,
                    exile_source: false,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }) },
            vec![], vec![Operation::SiegeDefeatCast], None, vec![], None,
        ));
    }
    let sec_abilities_slice: &[AbilityDefinition] = secondary_face
        .as_ref()
        .map_or(&[], |sec| sec.abilities.as_slice());

    let mut expected_keywords: BTreeSet<String> = record
        .keywords
        .iter()
        .map(|k| k.to_ascii_lowercase())
        .collect();
    if header.is_saga
        || secondary_face
            .as_ref()
            .is_some_and(|sec| sec.subtypes.iter().any(|s| s == "saga"))
    {
        // Sagas carry lore counters as an intrinsic rule rather than a printed keyword flag.
        expected_keywords.remove("saga");
    }

    // The stock keyword inventory may omit a variable combat keyword whose
    // exact standalone source fully authors the dispatch and its native body.
    if schema_version == 6 && qualified_keyword_tags.contains("bushido")
        && program.abilities.iter().any(|source|
            source.resolved_face_id() == Some(header.primary_face_id.as_str())
            && source.template_id() == Some("attacking-creature-count-bushido-v1")
            && abilities.iter().any(|ability|
                ability.id == format!("{}:bushido", source.key)
                && matches!(ability.instructions.as_slice(), [Operation::ModifySourceDynamic { .. }])))
    {
        expected_keywords.insert("bushido".into());
    }
    let mut actual_keywords: BTreeSet<String> = printed_keywords
        .iter()
        .map(|k| k.label().to_ascii_lowercase())
        .collect();
    actual_keywords.extend(pseudo_keywords.iter().cloned());
    actual_keywords.extend(qualified_keyword_tags.iter().cloned());
    if siege_defeat && expected_keywords.contains("transform") {
        actual_keywords.insert("transform".into());
    }
    if let Some(ref sec) = secondary_face {
        actual_keywords.extend(sec.keywords.iter().map(|k| k.label().to_ascii_lowercase()));
        actual_keywords.extend(sec_pseudo_keywords.iter().cloned());
        actual_keywords.extend(sec_qualified_tags.iter().cloned());
    }

    // Scryfall emits the umbrella tag "landwalk" alongside specific basic *walk keywords.
    // Match `quorune/landwalk.py` and `#390`: accept "landwalk" when at least one basic
    // landwalk keyword is present in either `printed_keywords` or `actual_keywords`.
    const BASIC_LANDWALK_LABELS: &[&str] = &[
        "plainswalk",
        "islandwalk",
        "swampwalk",
        "mountainwalk",
        "forestwalk",
    ];
    if schema_version >= 6 && record.faces.is_empty() {
        expected_keywords.extend(printed_qualified_landwalks(&record.oracle_text));
    }
    if expected_keywords.contains("landwalk")
        && (printed_keywords.iter().any(|k| k.is_qualified_landwalk() || is_basic_landwalk(*k))
            || BASIC_LANDWALK_LABELS
                .iter()
                .any(|label| actual_keywords.contains(*label)))
    {
        actual_keywords.insert("landwalk".to_string());
    }

    // Reconcile non-static keyword actions only when the exact corresponding lowered
    // instruction or predefined token derivative is present.
    let mut evidence = collect_lowered_keyword_evidence(&abilities, derivatives)?;
    if !sec_abilities_slice.is_empty() {
        let sec_evidence = collect_lowered_keyword_evidence(sec_abilities_slice, derivatives)?;
        merge_keyword_evidence(&mut evidence, sec_evidence);
    }
    if expected_keywords.contains("scry") && evidence.has_scry {
        actual_keywords.insert("scry".to_string());
    }
    if expected_keywords.contains("surveil") && evidence.has_surveil {
        actual_keywords.insert("surveil".to_string());
    }
    if expected_keywords.contains("mill") && evidence.has_mill {
        actual_keywords.insert("mill".to_string());
    }
    if expected_keywords.contains("explore")
        && (evidence.has_explore || evidence.created_token_subtypes.contains("map"))
    {
        actual_keywords.insert("explore".to_string());
    }
    if expected_keywords.contains("parley") && evidence.has_parley {
        actual_keywords.insert("parley".to_string());
    }
    if expected_keywords.contains("fight") && evidence.has_fight {
        actual_keywords.insert("fight".to_string());
    }
    if expected_keywords.contains("regenerate") && evidence.has_regenerate {
        actual_keywords.insert("regenerate".to_string());
    }
    if expected_keywords.contains("proliferate") && evidence.has_proliferate {
        actual_keywords.insert("proliferate".to_string());
    }
    if expected_keywords.contains("time travel") && evidence.has_time_travel {
        actual_keywords.insert("time travel".to_string());
    }
    if expected_keywords.contains("bolster") && evidence.has_bolster {
        actual_keywords.insert("bolster".to_string());
    }
    if expected_keywords.contains("cumulative upkeep") && evidence.has_cumulative_upkeep {
        actual_keywords.insert("cumulative upkeep".to_string());
    }
    if expected_keywords.contains("blight") && evidence.has_blight {
        actual_keywords.insert("blight".to_string());
    }
    if expected_keywords.contains("adapt") && evidence.has_adapt {
        actual_keywords.insert("adapt".to_string());
    }
    if expected_keywords.contains("modular") && evidence.has_modular {
        actual_keywords.insert("modular".to_string());
    }
    if expected_keywords.contains("myriad") && evidence.has_myriad {
        actual_keywords.insert("myriad".to_string());
    }
    if expected_keywords.contains("extort") && evidence.has_extort {
        actual_keywords.insert("extort".to_string());
    }
    if expected_keywords.contains("bloodthirst")
        && abilities
            .iter()
            .chain(sec_abilities_slice.iter())
            .any(|ability| {
                matches!(
                    ability.kind,
                    AbilityKind::Entry {
                        rule:
                            np_card_program::artifacts::entry::EntryRule::Bloodthirst { .. }
                    }
                )
            })
    {
        actual_keywords.insert("bloodthirst".to_string());
    }
    if expected_keywords.contains("sunburst")
        && abilities
            .iter()
            .chain(sec_abilities_slice.iter())
            .any(|ability| {
                matches!(
                    ability.kind,
                    AbilityKind::Entry {
                        rule: np_card_program::artifacts::entry::EntryRule::Sunburst { .. }
                    }
                )
            })
    {
        actual_keywords.insert("sunburst".to_string());
    }
    if expected_keywords.contains("riot")
        && abilities
            .iter()
            .chain(sec_abilities_slice.iter())
            .any(|ability| {
                matches!(
                    ability.kind,
                    AbilityKind::Entry {
                        rule: np_card_program::artifacts::entry::EntryRule::Riot { .. }
                    }
                )
            })
    {
        actual_keywords.insert("riot".to_string());
    }
    if expected_keywords.contains("devour")
        && abilities
            .iter()
            .chain(sec_abilities_slice.iter())
            .any(|ability| {
                matches!(
                    ability.kind,
                    AbilityKind::Entry {
                        rule: np_card_program::artifacts::entry::EntryRule::Devour { .. }
                    }
                )
            })
    {
        actual_keywords.insert("devour".to_string());
    }
    if expected_keywords.contains("amplify")
        && abilities
            .iter()
            .chain(sec_abilities_slice.iter())
            .any(|ability| {
                matches!(
                    ability.kind,
                    AbilityKind::Entry {
                        rule: np_card_program::artifacts::entry::EntryRule::Amplify { .. }
                    }
                )
            })
    {
        actual_keywords.insert("amplify".to_string());
    }
    if expected_keywords.contains("firebending")
        && abilities
            .iter()
            .chain(sec_abilities_slice.iter())
            .any(|ability| {
                matches!(
                    ability.kind,
                    AbilityKind::Triggered {
                        event: TriggerEvent::SelfAttacked
                    }
                ) && ability.instructions.iter().any(|op| {
                    matches!(
                        op,
                        Operation::AddMana {
                            retain_until:
                                np_card_program::artifacts::ManaRetention::EndOfCombat,
                            ..
                        }
                    )
                })
            })
    {
        actual_keywords.insert("firebending".to_string());
    }
    if expected_keywords.contains("annihilator")
        && abilities
            .iter()
            .chain(sec_abilities_slice.iter())
            .any(|ability| {
                if !matches!(
                    ability.kind,
                    AbilityKind::Triggered {
                        event: TriggerEvent::SelfAttacked
                    }
                ) {
                    return false;
                }
                let mut found = false;
                for body in ability.all_instruction_bodies() {
                    let _ = np_card_program::artifacts::instruction_path::visit_instruction_paths(
                        body,
                        |_, operation| {
                            if matches!(
                                operation,
                                Operation::ChooseCardsApnap { selection }
                                    if selection.players
                                        == np_card_program::artifacts::RecipientRef::DeclaredAttack
                                        && selection.zone
                                            == np_card_program::artifacts::ApnapZone::Battlefield
                                        && selection.action
                                            == np_card_program::artifacts::ApnapAction::Sacrifice
                                        && selection.count > 0
                            ) {
                                found = true;
                            }
                        },
                    );
                    if found {
                        return true;
                    }
                }
                false
            })
    {
        actual_keywords.insert("annihilator".to_string());
    }
    if expected_keywords.contains("level up")
        && abilities
            .iter()
            .chain(sec_abilities_slice.iter())
            .any(|ability| {
                matches!(ability.kind, AbilityKind::Activated { .. })
                    && ability.instructions.iter().any(|op| {
                        matches!(
                            op,
                            Operation::AddSourceCounters {
                                kind: np_card_program::artifacts::CounterKind::Level,
                                count: 1,
                            }
                        )
                    })
            })
    {
        actual_keywords.insert("level up".to_string());
    }
    if expected_keywords.contains("heal")
        && expected_keywords.contains("regenerate")
        && actual_keywords.contains("regenerate")
    {
        actual_keywords.insert("heal".to_string());
    }
    if expected_keywords.contains("channel")
        && abilities
            .iter()
            .chain(sec_abilities_slice.iter())
            .any(|ability| {
                matches!(
                    &ability.kind,
                    AbilityKind::Activated { activation }
                        if activation.access == ActivationAccess::HandOwner
                )
            })
    {
        actual_keywords.insert("channel".to_string());
    }
    if expected_keywords.contains("double")
        && abilities
            .iter()
            .chain(sec_abilities_slice.iter())
            .any(|ability| {
                matches!(
                    &ability.kind,
                    AbilityKind::DamageRule {
                        rule: np_card_program::artifacts::DamageRule::Multiply {
                            factor: 2,
                            ..
                        } | np_card_program::artifacts::DamageRule::DoubleControlledChosenTypeDamage
                    }
                )
            })
    {
        actual_keywords.insert("double".to_string());
    }
    if expected_keywords.contains("triple")
        && abilities
            .iter()
            .chain(sec_abilities_slice.iter())
            .any(|ability| {
                matches!(
                    &ability.kind,
                    AbilityKind::DamageRule {
                        rule: np_card_program::artifacts::DamageRule::Multiply {
                            factor: 3,
                            ..
                        }
                    }
                )
            })
    {
        actual_keywords.insert("triple".to_string());
    }
    // Scryfall emits the umbrella tag "partner" for tagged partner variants
    // (e.g. "partner—character select", "partner—survivors"). Preserve the exact
    // CommanderPairingKind in the lowered ability while reconciling keyword closure.
    const TAGGED_PARTNER_LABELS: &[&str] = &[
        "partner—character select",
        "partner—father & son",
        "partner—friends forever",
        "partner—survivors",
    ];
    if expected_keywords.contains("partner") && !actual_keywords.contains("partner") {
        let matched_tagged = TAGGED_PARTNER_LABELS
            .iter()
            .copied()
            .find(|label| !expected_keywords.contains(*label) && actual_keywords.contains(*label));
        if let Some(label) = matched_tagged {
            actual_keywords.remove(label);
            actual_keywords.insert("partner".to_string());
        }
    }
    if expected_keywords.contains("treasure")
        && evidence.created_token_subtypes.contains("treasure")
    {
        actual_keywords.insert("treasure".to_string());
    }
    if expected_keywords.contains("food") && evidence.created_token_subtypes.contains("food") {
        actual_keywords.insert("food".to_string());
    }
    if expected_keywords.contains("investigate") && evidence.created_token_subtypes.contains("clue")
    {
        actual_keywords.insert("investigate".to_string());
    }

    if expected_keywords.contains("history teacher") && oracle_has_ability_word_label(record, "history teacher")
        && abilities.iter().any(|ability| matches!(&ability.kind, AbilityKind::QualifiedContinuous { modifier }
            if modifier.granted_abilities == [np_card_program::artifacts::continuous::GrantedAbility::SagaReadAhead]))
    {
        actual_keywords.insert("history teacher".into());
    }

    // Reconcile nonfunctional CR 207.2c ability words only when the printed oracle text
    // carries the `<word> [N] — ` ability-word label AND a corresponding ability lowered
    // (any non-spell ability, or the lowered `Spell` itself for instant/sorcery spell forms).
    let has_ability_word_host = abilities.iter().any(|ability| {
        !matches!(ability.kind, AbilityKind::Spell)
            || (header.is_spell_form && matches!(ability.kind, AbilityKind::Spell))
    }) || secondary_face.as_ref().is_some_and(|sec| {
        let sec_is_spell = sec.card_types.contains(&CardType::Instant)
            || sec.card_types.contains(&CardType::Sorcery);
        sec.abilities.iter().any(|ability| {
            !matches!(ability.kind, AbilityKind::Spell)
                || (sec_is_spell && matches!(ability.kind, AbilityKind::Spell))
        })
    });
    if has_ability_word_host {
        for &word in hooks.nonfunctional_ability_words {
            if expected_keywords.contains(word) && oracle_has_ability_word_label(record, word) {
                actual_keywords.insert(word.to_string());
            }
        }
    }

    // Scryfall emits prefix-split tokens alongside hyphenated/multi-word tags:
    // "jump" with "jump-start" (excluding standalone FF "Jump"), and "seek" with "seek out"
    // (excluding standalone Alchemy "Seek").
    if expected_keywords.contains("jump")
        && expected_keywords.contains("jump-start")
        && actual_keywords.contains("jump-start")
    {
        actual_keywords.insert("jump".to_string());
    }
    if expected_keywords.contains("seek")
        && expected_keywords.contains("seek out")
        && actual_keywords.contains("seek out")
    {
        actual_keywords.insert("seek".to_string());
    }

    if schema_version >= 6 && expected_keywords.contains("haunt") {
        if proves_printed_haunt(
            record,
            program,
            &header.primary_face_id,
            &abilities,
            heading_face_oracle_text,
        ) {
            actual_keywords.insert("haunt".into());
        }
    }
    reconcile_persist_undying_keywords(&expected_keywords, &abilities, &mut actual_keywords);
    reconcile_phase6_keywords(
        &expected_keywords,
        &record.oracle_text,
        header.is_spell_form,
        &abilities,
        derivatives,
        &mut actual_keywords,
        hooks.enlist_has_compiled_pair,
    );
    if let Some(ref sec) = secondary_face {
        let sec_is_spell = sec.card_types.contains(&CardType::Instant)
            || sec.card_types.contains(&CardType::Sorcery);
        reconcile_persist_undying_keywords(
            &expected_keywords,
            &sec.abilities,
            &mut actual_keywords,
        );
        reconcile_phase6_keywords(
            &expected_keywords,
            &record.oracle_text,
            sec_is_spell,
            &sec.abilities,
            derivatives,
            &mut actual_keywords,
            hooks.enlist_has_compiled_pair,
        );
    }

    reconcile_dread_keywords(
        schema_version,
        &expected_keywords,
        &program.abilities,
        std::iter::once((header.primary_face_id.as_str(), abilities.as_slice()))
            .chain(secondary_face.iter().map(|face| (face.face_id.as_str(), face.abilities.as_slice()))),
        &mut actual_keywords,
    );
    reconcile_tempting_offer_keyword(
        record,
        program,
        schema_version,
        &header.primary_face_id,
        &abilities,
        derivatives,
        &expected_keywords,
        &mut actual_keywords,
        hooks.control_hooks,
    );
    reconcile_power_up_learn_vanishing_keywords(
        schema_version,
        &expected_keywords,
        &program.abilities,
        &abilities,
        sec_abilities_slice,
        &mut actual_keywords,
    );
    if schema_version >= 6 {
        reconcile_reinforce_and_provoke_keywords(
            record,
            program,
            &header.primary_face_id,
            &expected_keywords,
            &abilities,
            sec_abilities_slice,
            &mut actual_keywords,
        );
        reconcile_modal_heading_keywords(
            record,
            program,
            &header.primary_face_id,
            &expected_keywords,
            &abilities,
            sec_abilities_slice,
            &mut actual_keywords,
        );
        reconcile_wave4b_keywords(
            record,
            program,
            &header.primary_face_id,
            &expected_keywords,
            &abilities,
            sec_abilities_slice,
            &mut actual_keywords,
        );
        if !conspire_specs.is_empty()
            && !header.is_land
            && abilities
                .iter()
                .any(|a| matches!(a.kind, AbilityKind::Spell))
        {
            attach_conspire_specs(&mut abilities, std::mem::take(&mut conspire_specs))?;
        }
        reconcile_wave5a_keywords(
            record,
            program,
            &header.primary_face_id,
            &expected_keywords,
            &abilities,
            sec_abilities_slice,
            derivatives,
            &mut actual_keywords,
        );
        if header.is_saga && record.layout == saga::SAGA_LAYOUT
            && expected_keywords.contains(saga::READ_AHEAD_KEYWORD)
            && program.abilities.iter().any(|ab| ab.has_capability(saga::SAGA_LORE_CAPABILITY)
                && ab.has_capability(saga::SAGA_FINAL_CHAPTER_CAPABILITY)
                && ab.handlers.iter().any(|handler|
                    handler.get("handler_id").and_then(Value::as_str) == Some(saga::READ_AHEAD_HANDLER_ID)))
        {
            saga::ensure_read_ahead_lore(&mut abilities);
            if saga::has_complete_read_ahead(&abilities) {
                actual_keywords.insert(saga::READ_AHEAD_KEYWORD.to_owned());
            }
        }
        reconcile_wave7a_keywords(
            &expected_keywords,
            &abilities,
            sec_abilities_slice,
            &mut actual_keywords,
        );
        if expected_keywords.contains("transform") && !actual_keywords.contains("transform")
            && header.layout == CardLayout::Transform
            && aura_enchant.is_some()
            && let Some(reverse) = &secondary_face
            && keyword_dispatch::vacant_reverse_attachment_transform(
                record, program, &header.primary_face_id, &abilities, reverse,
            )
        {
            actual_keywords.insert("transform".into());
        }
    }
    reconcile_printed_heading_keywords(
        record,
        program,
        &header.primary_face_id,
        &expected_keywords,
        &abilities,
        sec_abilities_slice,
        &mut actual_keywords,
    );

    if schema_version >= 6 {
        keyword_dispatch::reconcile_leveler_keywords(
            record, program, &header.primary_face_id, &abilities, &expected_keywords, &mut actual_keywords,
        );
        keyword_dispatch::reconcile(
            record,
            program,
            &header.primary_face_id,
            &header.primary_face_id,
            &abilities,
            derivatives,
            &expected_keywords,
            &mut actual_keywords,
            hooks.keyword_dispatch_hooks,
        );
        if let Some(sec) = &secondary_face {
            keyword_dispatch::reconcile(
                record,
                program,
                &header.primary_face_id,
                &sec.face_id,
                &sec.abilities,
                derivatives,
                &expected_keywords,
                &mut actual_keywords,
                hooks.keyword_dispatch_hooks,
            );
        }
    }

    if expected_keywords.contains("prepared") && !actual_keywords.contains("prepared")
        && let Some(inset) = &secondary_face
        && layouts_extra::preparation::has_source_result(
            &LoweringContext::new(record, program, schema_version),
            &header.primary_face_id,
            &abilities,
            inset,
            exact_conditional_creation_clause,
        )
    {
        actual_keywords.insert("prepared".to_owned());
    }
    if schema_version >= 6
        && expected_keywords.contains("gift") && !actual_keywords.contains("gift")
        && keyword_dispatch::permanent_token_gift(
            record, program, &header.primary_face_id, &abilities, derivatives, implicit_spell_cost.as_ref(),
        )
    {
        actual_keywords.insert("gift".into());
    }
    if schema_version == 6 && expected_keywords.contains("discover")
        && program.abilities.iter().any(|source| {
            use np_card_program::artifacts::quantity::{AmountExpr, EffectiveStat, ObjectRead};
            source.resolved_face_id() == Some(header.primary_face_id.as_str())
                && source.event == "creature.dies.self"
                && source.has_capability("library.discover.controller")
                && matches!(source.effects.as_slice(), [effect] if effect["op"] == "offer_optional_effect"
                    && effect["player"] == "$controller"
                    && effect["effects"].as_array().is_some_and(|effects|
                        matches!(effects.as_slice(), [discover] if discover["op"] == "discover")))
                && abilities.iter().any(|ability| ability.id == source.key
                    && matches!(ability.instructions.as_slice(), [Operation::OptionalControlled { optional }]
                        if optional.actor == np_card_program::artifacts::RecipientRef::Controller
                            && matches!(optional.body.as_slice(), [Operation::Discover {
                                amount: AmountExpr::SourceStat { characteristic: EffectiveStat::Toughness,
                                    read: ObjectRead::CurrentOrDeparture },
                                tapped_treasure_difference: None,
                            }])))
        })
    {
        actual_keywords.insert("discover".into());
    }
    if actual_keywords != expected_keywords {
        return Err(LoweringError::native(format!(
            "printed keywords {:?} do not match compiled keyword closure {:?}",
            expected_keywords, actual_keywords
        )));
    }

    if !header.is_creature {
        let allowed_noncreature = if schema_version >= 6 {
            printed_keywords.iter().copied().all(|kw| {
                is_v6_non_creature_keyword_allowed(&header.card_types, &header.subtypes, kw)
                    || np_card_program::artifacts::allows_dormant_combat(kw, &header.card_types, &abilities)
            })
        } else {
            schema_version >= 4
                && header.card_types.contains(&CardType::Artifact)
                && printed_keywords.len() == 1
                && printed_keywords.contains(&Keyword::Indestructible)
        };
        if !printed_keywords.is_empty() && !allowed_noncreature {
            return Err(LoweringError::native(
                "printed keywords on noncreature require creature or artifact indestructible",
            ));
        }
    }
    if schema_version < 4 && printed_keywords.contains(&Keyword::Shroud) {
        return Err(LoweringError::native("shroud requires schema-v4"));
    }
    if schema_version < 6 && printed_keywords.iter().any(|k| k.requires_v6()) {
        return Err(LoweringError::native("keyword requires schema-v6"));
    }
    if !header.is_land
        && !header.is_spell_form
        && !abilities
            .iter()
            .any(|a| matches!(a.kind, AbilityKind::Spell))
    {
        let permanent_x_units =
            printed_mana::face_x_units(schema_version, &header.complex_symbols)?;
        if permanent_x_units > 0 {
            if let Some(existing) = implicit_spell_cost.as_mut() {
                if existing.has_kicker() || existing.x_units > 0 || !existing.addons.is_empty()
                {
                    return Err(LoweringError::native(
                        "The native price admits one fixed kicker, one repeatable addon, or one printed X",
                    ));
                }
                existing.x_units = permanent_x_units;
            } else {
                implicit_spell_cost = Some(CostSpec {
                    objects: vec![],
                    x_units: permanent_x_units,
                    kicker: None,
                    addons: vec![],
                    payment_modifiers: vec![],
                    extended_mana: None,
                    ..Default::default()
                });
            }
        }
    }
    let expected_x = header
        .complex_symbols
        .iter()
        .filter(|sym| sym.as_str() == "X")
        .count();
    if expected_x > 0
        && !implicit_spell_cost
            .as_ref()
            .is_some_and(|c| usize::from(c.x_units) == expected_x)
        && !abilities.iter().any(|ability| {
            ability
                .costs
                .as_ref()
                .is_some_and(|c| usize::from(c.x_units) == expected_x)
        })
    {
        return Err(LoweringError::native(
            "printed X lacks its exact native cost declaration",
        ));
    }

    // CR 722: a Spacecraft's printed P/T is the value at its creature-form
    // Station threshold. Require the lowered component that owns that threshold.
    let spacecraft = schema_version >= 6
        && !header.is_creature
        && battles_vehicles::is_spacecraft_card(&header.card_types, &header.subtypes);
    let (power, toughness) = if spacecraft && (header.power.is_some() || header.toughness.is_some()) {
        lower_spacecraft_printed_stats(header, &abilities)?
    } else {
        lower_ordinary_printed_stats(header, schema_version, &abilities)?
    };

    // Aura Enchant declaration alignment.
    let is_aura = header.subtypes.iter().any(|s| s == "aura");
    if is_aura != aura_enchant.is_some() {
        return Err(LoweringError::native(
            "Aura card requires a complete versioned Enchant declaration",
        ));
    }
    let spell_count = abilities
        .iter()
        .filter(|a| matches!(a.kind, AbilityKind::Spell))
        .count();
    let aura_targets = aura_enchant
        .as_ref()
        .map(|enchant| vec![enchant.target_requirement()]);

    if implicit_spell_cost.is_some() && (header.is_land || header.is_spell_form || spell_count > 0)
    {
        return Err(LoweringError::native(
            "authored permanent price does not bind the ordinary synthesized spell",
        ));
    }
    if spell_count > 1 || (header.is_spell_form && spell_count != 1) {
        return Err(LoweringError::native(
            "unsupported or incomplete casting program inventory",
        ));
    }
    if !header.is_land && spell_count == 0 {
        abilities.insert(
            0,
            make_ability(
                format!("{}:spell:{}", record.oracle_id, header.primary_face_id),
                AbilityKind::Spell,
                aura_targets.unwrap_or_default(),
                vec![],
                implicit_spell_cost,
                vec![],
                None,
            ),
        );
    } else if let Some(expected_targets) = aura_targets {
        if let Some(spell) = abilities
            .iter_mut()
            .find(|a| matches!(a.kind, AbilityKind::Spell))
        {
            if spell.targets.is_empty() {
                spell.targets = expected_targets;
            } else if spell.targets != expected_targets {
                return Err(LoweringError::native(
                    "Aura spell and Enchant declaration require identical typed targets",
                ));
            }
        }
    }

    attach_bargain_costs(&mut abilities, bargain, "")?;
    attach_casualty_costs(&mut abilities, casualty, "")?;
    attach_conspire_specs(&mut abilities, conspire_specs)?;
    printed_mana::retain_face_special_price(schema_version, &header.complex_symbols, &mut abilities)?;

    // Planeswalkers and battles must carry at least one non-spell authored ability under v6.
    if (header.card_types.contains(&CardType::Planeswalker)
        || header.card_types.contains(&CardType::Battle))
        && !abilities
            .iter()
            .any(|ability| !matches!(ability.kind, AbilityKind::Spell))
    {
        return Err(LoweringError::native(
            "planeswalker or battle requires closed authored non-spell abilities",
        ));
    }

    let saga_final_chapter =
        saga::validate_saga_definition(header.is_saga, &abilities, schema_version)?;

    printed_keywords.sort();

    Ok(CardDefinition {
        id: record.oracle_id.clone(),
        name: record.name.clone(),
        layout: header.layout,
        secondary_face,
        card_types: header.card_types.clone(),
        legendary: header.legendary,
        basic: header.basic,
        snow: header.snow,
        world: header.world,
        token: false,
        subtypes: header.subtypes.clone(),
        power,
        toughness,
        keywords: printed_keywords,
        colors: header.colors.clone(),
        color_identity: header.color_identity.clone(),
        mana_cost: header.mana_cost,
        aura_enchant,
        saga_final_chapter,
        abilities,
        source: CardProvenance {
            oracle_source_hash: program.oracle_source_hash.clone(),
            rulings_source_hash: program.rulings_source_hash.clone(),
            card_program_fingerprint: program.fingerprint.clone(),
            commander_legal: record.commander_legal,
        },
    })
}

/// Parity mirror of `artifacts::validation::is_v6_non_creature_keyword_allowed`.
/// Kept wildcard-safe so new keywords default to rejected on non-creatures.
fn is_v6_non_creature_keyword_allowed(
    card_types: &[CardType],
    subtypes: &[String],
    keyword: Keyword,
) -> bool {
    let instant_or_sorcery =
        card_types.contains(&CardType::Instant) || card_types.contains(&CardType::Sorcery);
    let vehicle =
        card_types.contains(&CardType::Artifact) && subtypes.iter().any(|s| s == "vehicle");
    match keyword {
        Keyword::Flash
        | Keyword::SplitSecond
        | Keyword::Cascade
        | Keyword::Storm
        | Keyword::Rebound
        | Keyword::Changeling
        | Keyword::Devoid
        | Keyword::Extort
        | Keyword::Prowess
        | Keyword::Convoke
        | Keyword::Delve
        | Keyword::Protection
        | Keyword::Ward
        | Keyword::Hexproof
        | Keyword::Shroud
        | Keyword::Indestructible
        | Keyword::Phasing
        | Keyword::Banding
        | Keyword::Modular
        | Keyword::Sunburst
        | Keyword::Persist
        | Keyword::Undying => true,
        // CR 702.80a: spells may have wither (e.g. Puncture Blast).
        // CR 301.7b: non-creature Artifact Vehicles may carry combat keywords and wither.
        Keyword::Wither if instant_or_sorcery => true,
        other if vehicle => battles_vehicles::is_v6_vehicle_keyword_allowed(other),
        _ => false,
    }
}

fn exact_conditional_creation_clause(
    ctx: &LoweringContext<'_>,
    front: &str,
    source: &np_lowering_input::input::AbilityIR,
) -> bool {
    if source.key != format!("{}:{}", ctx.record.oracle_id, source.ability_id) {
        return false;
    }
    let Some(text) = heading_face_oracle_text(ctx.record, front, front) else {
        return false;
    };
    let Some((start, end, line)) = source_span(source) else {
        return false;
    };
    let Some(clause) = char_slice(text, start, end) else {
        return false;
    };
    usize::try_from(line)
        .ok()
        .and_then(|line| line.checked_sub(1))
        .and_then(|line| text.lines().nth(line))
        == Some(clause)
        && without_parenthetical_reminder(clause).ends_with(
            ". Then if an opponent controls more creatures than you, this creature becomes prepared.",
        )
}
