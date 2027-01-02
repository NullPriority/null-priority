//! Extracted verbatim from `rules-runtime/src/game/effects.rs`.
#[allow(unused_imports)]
use crate::ext_prelude::*;

pub fn uses_trigger_context(ability: &AbilityDefinition) -> bool {
    ability.instructions.iter().any(|instruction| {
        matches!(
            instruction,
            Operation::DamageTo { .. } | Operation::DamageToAmount { .. }
                | Operation::ModifyBoundPowerCostPermanent { .. }
        ) || matches!(ability.kind, AbilityKind::Triggered { .. })
            && instruction.uses_damage_source()
    })
}

/// Current public subjects of fixed, untargeted destruction on a publicly
/// presented stack entry. The rules-owner selection also drives resolution.
pub fn public_group_destruction(host: &dyn EffectsDispatchHost, 
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<ObjectRef>, Error> {
    let Some(ability) = resolution_ability(host, catalog, entry)? else {
        return Ok(Vec::new());
    };
    let mut affected = Vec::new();
    let parts = checked_mode_parts(host, ability, entry)?;
    for part in parts {
        for operation in part.instructions {
            if matches!(operation, Operation::DestroyAttachedSet { .. } | Operation::DestroyByManaValue { .. } | Operation::DestroyCreatureIf { .. } | Operation::SpareBeforeDestruction { .. } | Operation::DestroyEventObject { .. }) {
                affected.extend(sweep_proposals(host, state, catalog, entry, operation)?
                    .into_iter().map(|proposal| proposal.subject));
            }
            if let Operation::DestructionBatch { batch }
            | Operation::DestroyAllWithFollowup { batch, .. } = operation
                && matches!(batch.recipients, RecipientRef::Battlefield { .. })
            {
                affected.extend(
                    host.batch_destruction_proposals(state, catalog, entry, batch)?
                        .into_iter()
                        .map(|proposal| proposal.object),
                );
            }
        }
    }
    affected.sort_unstable();
    affected.dedup();
    Ok(affected)
}

// The recipient does not own the printed ability. Resolve the sealed
// body against its authored grant. Restore separately authenticates the
// occurrence, including its controller, source and discovery event.
pub fn granted_definition<'a>(
    catalog: &'a Catalog, entry: &StackEntry,
) -> Option<&'a AbilityDefinition> {
    use np_card_program::artifacts::continuous::GrantedAbility;
    if entry.object.kind != StackKind::TriggeredAbility || entry.is_copy
        || entry.reflexive_body.is_empty() || entry.trigger_occurrence?.discovery.is_none()
    {
        return None;
    }
    let id = entry.object.program.ability.as_deref()?;
    let (body, targets, groups) = reflexive_trigger_parts(&entry.reflexive_body);
    for card in catalog.cards() {
        for ability in card.all_face_abilities() {
            let AbilityKind::Continuous { modifier } = &ability.kind else { continue };
            for grant in &modifier.modifier.granted_abilities {
                if let GrantedAbility::Triggered { body: Some(def), .. } = grant
                    && def.id == id && def.instructions == body
                    && def.targets == targets && def.target_groups == groups
                {
                    return Some(def.as_ref());
                }
            }
        }
    }
    None
}

pub fn resolution_ability<'a>(host: &dyn EffectsDispatchHost, 
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<Option<&'a AbilityDefinition>, Error> {
    let program = &entry.object.program;
    if program.ability.as_deref() == Some("rules:face_down_disguise") {
        return Ok(Some(host.actions_disguise_spell_program()));
    }
    let card = catalog.card(&program.card).ok_or_else(|| {
        invalid_state(format!(
            "resolving card {} is absent from the catalog",
            program.card
        ))
    })?;
    let Some(ability_id) = &program.ability else {
        if !matches!(entry.object.kind, StackKind::Spell)
            || card.all_face_abilities().any(|ability| matches!(ability.kind, AbilityKind::Spell))
        {
            return Err(invalid_state("resolving entry has no required ability ID"));
        }
        return Ok(None);
    };
    let ability = card
        .all_face_abilities()
        .find(|ability| &ability.id == ability_id)
        .or_else(|| catalog.reanimation_companion(&program.card, ability_id))
        .or_else(|| granted_definition(catalog, entry))
        .or_else(|| {
            if entry.object.kind == StackKind::ActivatedAbility {
                host.temporary_activation_definition(catalog, ability_id)
            } else {
                None
            }
        })
        .ok_or_else(|| {
            invalid_state(format!(
                "resolving ability {ability_id} does not belong to card {}",
                card.id
            ))
        })?;
    if matches!(&ability.kind, AbilityKind::GrantedEquip { .. }) && catalog.schema_version() < 6 {
        return Err(invalid_state(
            "granted Equip ability requires artifact schema 6",
        ));
    }
    if !matches!(
        (&entry.object.kind, &ability.kind),
        (
            StackKind::Spell,
            AbilityKind::Spell
                | AbilityKind::OverloadedSpell { .. }
                | AbilityKind::CleavedSpell { .. }
                | AbilityKind::AwakenedSpell { .. }
        ) | (StackKind::TriggeredAbility, AbilityKind::Triggered { .. })
    ) && !(entry.object.kind == StackKind::ActivatedAbility && stack_activation(&ability.kind))
    {
        return Err(invalid_state(format!(
            "stack entry cannot resolve ability {ability_id} of this kind"
        )));
    }
    let overloaded = entry.paid_cost.as_ref().is_some_and(|paid| {
        paid.declaration.cast_method == np_card_program::artifacts::cast_permissions::CastMethod::Overload
    });
    if overloaded != matches!(ability.kind, AbilityKind::OverloadedSpell { .. }) {
        return Err(invalid_state(
            "spell body contradicts its sealed Overload method",
        ));
    }
    let cleaved = entry.paid_cost.as_ref().is_some_and(|paid| {
        paid.declaration.cast_method == np_card_program::artifacts::cast_permissions::CastMethod::Cleave
    });
    let awakened = entry.paid_cost.as_ref().is_some_and(|paid|
        paid.declaration.cast_method == np_card_program::artifacts::cast_permissions::CastMethod::Awaken);
    let copied_awaken = entry.is_copy && entry.paid_cost.is_none()
        && matches!(ability.kind, AbilityKind::AwakenedSpell { .. });
    if !copied_awaken && awakened != matches!(ability.kind, AbilityKind::AwakenedSpell { .. }) {
        return Err(invalid_state("spell body contradicts its sealed Awaken method"));
    }
    if cleaved != matches!(ability.kind, AbilityKind::CleavedSpell { .. }) {
        return Err(invalid_state(
            "spell body contradicts its sealed Cleave method",
        ));
    }
    Ok(Some(ability))
}

pub fn declared_mode_roster(entry: &StackEntry) -> &[np_card_program::artifacts::cost::ModeId] {
    if !entry.triggered_modes.is_empty() {
        &entry.triggered_modes
    } else {
        entry
            .paid_cost
            .as_ref()
            .map_or(&[], |paid| &paid.declaration.declared_modes)
    }
}

pub fn selected_modes(entry: &StackEntry) -> &[np_card_program::artifacts::cost::ModeId] {
    if !entry.triggered_modes.is_empty() {
        &entry.triggered_modes
    } else {
        entry
            .paid_cost
            .as_ref()
            .map_or(&[], |paid| paid.declaration.modes())
    }
}

pub fn checked_mode_parts<'a>(host: &dyn EffectsDispatchHost, 
    ability: &'a AbilityDefinition,
    entry: &StackEntry,
) -> Result<Vec<BoundAbilityBody<'a>>, Error> {
    if !entry.triggered_modes.is_empty()
        && entry
            .paid_cost
            .as_ref()
            .is_some_and(|paid| !paid.declaration.modes().is_empty())
    {
        return Err(invalid_state(
            "stack carries both triggered and paid modal choices",
        ));
    }
    host.actions_bound_mode_parts_for_entry(ability, entry)
}

/// CR 601.2d. Each original recipient must receive at least one counter.
/// A target becoming illegal never redistributes its announced share.
pub fn split_two_counter_share(original_count: usize, optional: bool) -> Result<u32, Error> {
    match original_count {
        0 if optional => Ok(0),
        1 => Ok(2),
        2 => Ok(1),
        _ => Err(invalid_state("invalid original two-counter distribution")),
    }
}

pub fn single_declared_target_group_len(host: &dyn EffectsDispatchHost, entry: &StackEntry) -> Result<Option<usize>, Error> {
    let declared = host.bindings_declared_target_groups(entry)?;
    let [group] = declared else {
        return Ok(None);
    };
    let bound = host.actions_bound_group(declared, &entry.object.targets, group.group)?;
    Ok(Some(bound.len()))
}

/// Extract `(body, targets, target_groups)` for a stored reflexive trigger.
/// Targeted reflexive triggers carry their single `Operation::ReflexiveTrigger`
/// wrapper inside `reflexive_body` without widening `Trigger` or `StackEntry`.
pub fn reflexive_trigger_parts(
    reflexive_body: &[Operation],
) -> (
    &[Operation],
    &[TargetRequirement],
    &[np_card_program::artifacts::action_targets::TargetGroup],
) {
    match reflexive_body {
        [
            Operation::ReflexiveTrigger {
                targets,
                target_groups,
                body,
                ..
            },
        ] if !targets.is_empty() || !target_groups.is_empty() => {
            (body.as_slice(), targets.as_slice(), target_groups.as_slice())
        }
        other => (other, &[], &[]),
    }
}

pub enum SpliceStep {
    Exhausted,
    Frame(StackEntry),
}

pub fn splice_host_counts(host: &dyn EffectsDispatchHost, 
    ability: Option<&AbilityDefinition>,
    entry: &StackEntry,
) -> Result<(usize, usize), Error> {
    let Some(ability) = ability else {
        return Ok((0, 0));
    };
    let parts = checked_mode_parts(host, ability, entry)?;
    let declared = entry
        .paid_cost
        .as_ref()
        .map_or(entry.triggered_target_groups.as_slice(), |paid| {
            paid.declaration.target_groups.as_slice()
        });
    let mut inst_len = 0usize;
    let mut target_len = 0usize;
    for part in parts {
        inst_len = inst_len.saturating_add(part.instructions.len());
        target_len = target_len.saturating_add(part.targets.len());
        for group in part.target_groups {
            let actual = host.actions_bound_group(declared, &entry.object.targets, group.id)?;
            target_len = target_len.saturating_add(actual.len());
        }
    }
    Ok((inst_len, target_len))
}

pub fn splice_step_frame(host: &dyn EffectsDispatchHost, 
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Option<SpliceStep>, Error> {
    let Some(paid) = entry.paid_cost.as_ref() else {
        return Ok(None);
    };
    if paid.declaration.splice_paid.is_empty() {
        return Ok(None);
    }
    let host_ability = resolution_ability(host, catalog, entry)?;
    let (host_inst_len, host_target_len) = splice_host_counts(host, host_ability, entry)?;
    if entry.instruction < host_inst_len {
        return Ok(None);
    }
    let mut inst_cursor = host_inst_len;
    let mut target_cursor = host_target_len;
    for sp in &paid.declaration.splice_paid {
        let sp_card = catalog
            .card(&sp.card)
            .ok_or_else(|| invalid_state("spliced card definition missing from catalog"))?;
        let sp_ability = sp_card
            .spell_ability()
            .ok_or_else(|| invalid_state("spliced card lacks an authored spell ability"))?;
        let sp_inst_len = sp_ability.instructions.len();
        let sp_target_len = sp_ability.targets.len();
        let target_end = target_cursor
            .checked_add(sp_target_len)
            .filter(|&end| end <= entry.object.targets.len())
            .ok_or_else(|| invalid_state("resolving entry lost its spliced target slots"))?;
        if entry.instruction < inst_cursor.saturating_add(sp_inst_len) {
            let mut scoped = entry.clone();
            scoped.object.program = np_rules_state_data::scheduler::ProgramRef {
                card: sp_card.id.clone(),
                ability: Some(sp_ability.id.clone()),
            };
            scoped.object.targets = entry.object.targets[target_cursor..target_end].to_vec();
            scoped.instruction = entry.instruction - inst_cursor;
            scoped.paid_cost = None;
            return Ok(Some(SpliceStep::Frame(scoped)));
        }
        inst_cursor = inst_cursor.saturating_add(sp_inst_len);
        target_cursor = target_end;
    }
    Ok(Some(SpliceStep::Exhausted))
}

pub fn rebind_pending_frame(mut progress: EffectProgress, entry: &StackEntry) -> EffectProgress {
    if let EffectProgress::Pending(decision) = &mut progress {
        decision.continuation.frame = InstructionFrame::from(entry);
    }
    progress
}

pub fn splice_extra_target_count(
    catalog: &Catalog,
    splice_paid: &[np_rules_state_data::artifacts::cost::SplicePayment],
) -> Result<usize, Error> {
    let mut count = 0usize;
    for sp in splice_paid {
        let sp_card = catalog
            .card(&sp.card)
            .ok_or_else(|| invalid_state("spliced card definition missing from catalog"))?;
        let sp_ability = sp_card
            .spell_ability()
            .ok_or_else(|| invalid_state("spliced card lacks an authored spell ability"))?;
        count = count.saturating_add(sp_ability.targets.len());
    }
    Ok(count)
}

pub fn target_bindings<'a>(host: &dyn EffectsDispatchHost, 
    catalog: &'a Catalog,
    ability: Option<&'a AbilityDefinition>,
    entry: &'a StackEntry,
) -> Result<Vec<&'a TargetRequirement>, Error> {
    if !entry.reflexive_body.is_empty() {
        let (_, r_targets, r_groups) = reflexive_trigger_parts(&entry.reflexive_body);
        let mut requirements = Vec::new();
        if !r_targets.is_empty() {
            requirements.extend(r_targets.iter());
        } else if !r_groups.is_empty() {
            for group in r_groups {
                let actual = host.actions_bound_group(
                    entry.triggered_target_groups.as_slice(),
                    &entry.object.targets,
                    group.id,
                )?;
                requirements.extend(std::iter::repeat_n(&group.requirement, actual.len()));
            }
        }
        if entry.object.targets.len() != requirements.len() {
            return Err(invalid_state(
                "resolving entry lost its announced target slots",
            ));
        }
        return Ok(requirements);
    }
    let mut requirements = Vec::new();
    if let Some(ability) = ability {
        let parts = checked_mode_parts(host, ability, entry)?;
        let declared = entry
            .paid_cost
            .as_ref()
            .map_or(entry.triggered_target_groups.as_slice(), |paid| {
                paid.declaration.target_groups.as_slice()
            });
        for part in parts {
            requirements.extend(part.targets.iter());
            for group in part.target_groups {
                let actual = host.actions_bound_group(declared, &entry.object.targets, group.id)?;
                requirements.extend(std::iter::repeat_n(&group.requirement, actual.len()));
            }
        }
    }
    if let Some(paid) = entry.paid_cost.as_ref() {
        for sp in &paid.declaration.splice_paid {
            let sp_card = catalog
                .card(&sp.card)
                .ok_or_else(|| invalid_state("spliced card definition missing from catalog"))?;
            let sp_ability = sp_card
                .spell_ability()
                .ok_or_else(|| invalid_state("spliced card lacks an authored spell ability"))?;
            requirements.extend(sp_ability.targets.iter());
        }
    }
    if entry.object.targets.len() != requirements.len() {
        return Err(invalid_state(
            "resolving entry lost its announced target slots",
        ));
    }
    Ok(requirements)
}

pub fn instruction_target_bindings<'a>(host: &dyn EffectsDispatchHost, 
    catalog: &'a Catalog, ability: Option<&'a AbilityDefinition>, entry: &'a StackEntry,
) -> Result<Vec<&'a TargetRequirement>, Error> {
    if let Some(ability) = ability
        && let Some(active) = host.modal_occurrence_active(catalog, ability, entry)?
    {
        if entry.object.targets.len() != active.requirements.len() {
            return Err(invalid_state("instruction does not hold its local mode targets"));
        }
        return Ok(active.requirements.iter().collect());
    }
    target_bindings(host, catalog, ability, entry)
}

pub fn bestow_resolution_target(
    host: &dyn EffectsDispatchHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Option<TargetRequirement>, Error> {
    if entry.object.kind != StackKind::Spell {
        return Ok(None);
    }
    let Some(source) = entry.object.source else { return Ok(None) };
    let source = state.object(source)?;
    if !source.is_bestowed() {
        return Ok(None);
    }
    let enchant = host.attachments_bestowed_enchant(catalog, source)
        .ok_or_else(|| invalid_state("Bestow lost its admitted Enchant creature"))?;
    if !matches!(entry.object.targets.as_slice(), [Target::Object { .. }]) {
        return Err(invalid_state("Bestow does not bind exactly one object target"));
    }
    Ok(Some(enchant.target_requirement()))
}

/// Trusted replay diagnostics can count the legal domain of the actual top
/// frame without exposing targets or choosing an action.
pub fn resolution_target_count(host: &dyn EffectsDispatchHost, 
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    index: usize,
) -> Result<usize, Error> {
    if host.scheduler_stack(state).last() != Some(entry) {
        return Err(invalid_state(
            "target count does not name the current stack frame",
        ));
    }
    if let Some(requirement) = bestow_resolution_target(host, state, catalog, entry)? {
        if index != 0 {
            return Err(invalid_state("target count names an undeclared Bestow occurrence"));
        }
        return host.actions_count_legal_targets(
            state, catalog, host.bindings_target_context(entry), &requirement,
        );
    }
    let ability = resolution_ability(host, catalog, entry)?;
    let requirements = target_bindings(host, catalog, ability, entry)?;
    let requirement = requirements
        .get(index)
        .ok_or_else(|| invalid_state("target count names an undeclared occurrence"))?;
    host.actions_count_legal_targets(state, catalog, host.bindings_target_context(entry), requirement)
}

/// Check all announced targets once, before the first instruction may mutate state.
pub fn validate_resolution_targets(host: &dyn EffectsDispatchHost, 
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, Error> {
    if bestow_resolution_target(host, state, catalog, entry)?.is_some() {
        let [Target::Object { object }] = entry.object.targets.as_slice() else {
            return Err(invalid_state("Bestow lost its exact enchanted creature target"));
        };
        let source = entry.object.source.ok_or_else(|| invalid_state("Bestow lost its source"))?;
        return Ok(matches!(host.attachments_prepare_aura_entry(
            state, catalog, source, AuraEntry::SpellTarget(*object),
        )?, AuraEntryProgress::Complete(Some(_))));
    }
    let ability = resolution_ability(host, catalog, entry)?;
    let requirements = target_bindings(host, catalog, ability, entry)?;
    if requirements.is_empty() {
        return Ok(true);
    }
    if entry.reflexive_body.is_empty()
        && let Some(ability) = ability
        && matches!(ability.instructions.first(), Some(Operation::GainControlAnnouncedCreatures))
        && !matches!(ability.instructions.as_slice(),
            [Operation::GainControlAnnouncedCreatures, Operation::CreateAttachedRoleToken { target: 1, .. }])
    {
        return Ok(!host.gain_control_set_announced_creatures(state, catalog, entry, &ability.target_groups)?.is_empty());
    }
    if entry.reflexive_body.is_empty() {
        if let Some(ability) = ability {
            let parts = checked_mode_parts(host, ability, entry)?;
            let declared = entry
                .paid_cost
                .as_ref()
                .map_or(entry.triggered_target_groups.as_slice(), |paid| {
                    paid.declaration.target_groups.as_slice()
                });
            for part in parts {
                if part
                    .target_groups
                    .iter()
                    .any(|group| group.shared_permanent_type_group.is_some())
                    && !host.actions_validate_resolution_shared_types(
                        state,
                        catalog,
                        part.target_groups,
                        declared,
                        &entry.object.targets,
                    )?
                {
                    return Ok(false);
                }
            }
        }
    }
    let context = host.bindings_target_context(entry);
    for (requirement, target) in requirements.into_iter().zip(&entry.object.targets) {
        if host.actions_target_is_legal(state, catalog, context, requirement, target)? {
            return Ok(true);
        }
    }
    Ok(false)
}

pub fn current_instruction<'a>(host: &dyn EffectsDispatchHost, 
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<Option<AdmittedInstruction<'a>>, Error> {
    let Some(ability) = resolution_ability(host, catalog, entry)? else {
        target_bindings(host, catalog, None, entry)?;
        if entry.instruction == 0 {
            return Ok(None);
        }
        return Err(invalid_state("entry has no authored instruction"));
    };
    if entry.paid_cost.as_ref().is_some_and(|paid|
        paid.declaration.cast_method == np_card_program::artifacts::CastMethod::Bestow)
    {
        // The Enchant target is supplied by Bestow, not the permanent spell's
        // empty instruction body. Resolution checks attachment legality separately.
        let valid_shell = catalog.card(&entry.object.program.card).is_some_and(|definition|
            host.card_has_bestow_enchant(definition)
                && definition.spell_ability().is_some_and(|spell| spell.id == ability.id));
        if entry.object.kind != StackKind::Spell
            || !valid_shell || entry.instruction != 0
            || !matches!(entry.object.targets.as_slice(), [Target::Object { .. }])
        {
            return Err(invalid_state("Bestow lost its exact permanent spell shell"));
        }
        return Ok(None);
    }
    if ability.has_mode_shape()
        && entry.triggered_modes.is_empty()
        && entry.paid_cost.is_none()
        && ability.effective_mode_bounds().is_some_and(|(min, _)| min == 0)
    {
        return Ok(None);
    }
    if selected_modes(entry).len() <= 1 && entry.triggered_modes.is_empty() {
        let body = host.actions_bound_ability_body(ability, entry.paid_cost.as_ref())?;
        let splice_target_count = entry
            .paid_cost
            .as_ref()
            .map_or(Ok(0usize), |paid| {
                splice_extra_target_count(catalog, &paid.declaration.splice_paid)
            })?;
        if body.target_groups.is_empty()
            && body.targets.len().saturating_add(splice_target_count) != entry.object.targets.len()
        {
            return Err(invalid_state(
                "resolving entry lost its announced target slots",
            ));
        }
        return host.mode_body_at(
            &[AdmittedModeBody {
                mode: body.mode,
                instructions: body.instructions,
            }],
            entry.instruction,
        );
    }
    let program = checked_mode_parts(host, ability, entry)?;
    let bodies = program
        .iter()
        .map(|part| AdmittedModeBody {
            mode: part.mode,
            instructions: part.instructions,
        })
        .collect::<Vec<_>>();
    if np_card_program::artifacts::target_plan::uses_occurrence_local_modes(ability, catalog.schema_version()) {
        host.mode_body_at_checked_occurrence(&bodies, entry.instruction)
    } else {
        host.mode_body_at(&bodies, entry.instruction)
    }
}

pub fn reflexive_operation_at<'a>(
    entry: &'a StackEntry,
    path: &InstructionPath,
) -> Result<&'a Operation, Error> {
    if path.children().len() > np_card_program::artifacts::instruction_path::MAX_CHILD_DEPTH {
        return Err(invalid_state(
            "reflexive instruction path exceeds maximum child depth",
        ));
    }
    let (body, _, _) = reflexive_trigger_parts(&entry.reflexive_body);
    let mut operation = body
        .get(path.root())
        .ok_or_else(|| invalid_state("reflexive instruction path has no active root"))?;
    for child in path.children() {
        operation = child
            .branch
            .body(operation)
            .and_then(|body| body.get(usize::from(child.slot)))
            .ok_or_else(|| {
                invalid_state("reflexive instruction path names an absent authored child")
            })?;
    }
    Ok(operation)
}

pub fn context_card_lki_ref(host: &dyn EffectsDispatchHost, state: &State, entry: &StackEntry) -> Option<ObjectRef> {
    match &entry.trigger_context {
        np_rules_state_data::events::occurrences::TriggerContext::SubscribedZone { subject, event } => {
            if let Some(EventKind::ZoneChanged {
                from: Some(from),
                to: Some(arrival),
                destination: Zone::Graveyard,
                ..
            }) = host.events_event_at(state, *event).map(|row| &row.kind)
                && *from == *subject
            {
                Some(*arrival)
            } else {
                Some(*subject)
            }
        }
        np_rules_state_data::events::occurrences::TriggerContext::Entry { permanent } => Some(*permanent),
        np_rules_state_data::events::occurrences::TriggerContext::Cast { spell, .. } => Some(*spell),
        np_rules_state_data::events::occurrences::TriggerContext::Attack { attacker, .. } => Some(*attacker),
        np_rules_state_data::events::occurrences::TriggerContext::CounterPlaced { subject, .. }
        | np_rules_state_data::events::occurrences::TriggerContext::CounterRemoved { subject, .. } => Some(*subject),
        np_rules_state_data::events::occurrences::TriggerContext::AttachmentChanged { attachment, .. } => Some(*attachment),
        np_rules_state_data::events::occurrences::TriggerContext::Mutated { permanent, .. }
        | np_rules_state_data::events::occurrences::TriggerContext::TurnedFaceUp { permanent, .. }
        | np_rules_state_data::events::occurrences::TriggerContext::ClassLevelChanged { permanent, .. } => Some(*permanent),
        np_rules_state_data::events::occurrences::TriggerContext::Damage { event } => {
            match host.events_event_at(state, *event).map(|row| &row.kind) {
                Some(EventKind::Damage {
                    target: np_rules_state_data::events::DamageTarget::Object(obj),
                    ..
                }) => Some(*obj),
                _ => None,
            }
        }
        np_rules_state_data::events::occurrences::TriggerContext::Discard { event } => {
            match host.events_event_at(state, *event).map(|row| &row.kind) {
                Some(EventKind::ZoneChanged { to, .. }) => *to,
                _ => None,
            }
        }
        _ => None,
    }
}

pub fn resolve_event_card_arrival(host: &dyn EffectsDispatchHost, 
    state: &State,
    entry: &StackEntry,
) -> Result<Option<(ObjectRef, Zone)>, Error> {
    match &entry.trigger_context {
        np_rules_state_data::events::occurrences::TriggerContext::SubscribedZone { subject, event } => {
            match host.events_event_at(state, *event).map(|row| &row.kind) {
                Some(EventKind::ZoneChanged {
                    from,
                    to,
                    destination,
                    ..
                }) => {
                    if *from != Some(*subject) && *to != Some(*subject) {
                        return Err(invalid_state(
                            "move_event_card_to_owner_zone event does not match its bound subject",
                        ));
                    }
                    Ok(to.map(|arrival| (arrival, *destination)))
                }
                Some(EventKind::ZoneCohort { members }) => {
                    let mut matched = members.iter().filter(|member| member.subject == *subject);
                    let member = matched.next().ok_or_else(|| {
                        invalid_state(
                            "move_event_card_to_owner_zone cohort does not contain its bound subject",
                        )
                    })?;
                    if matched.next().is_some() {
                        return Err(invalid_state(
                            "move_event_card_to_owner_zone cohort repeats its bound subject",
                        ));
                    }
                    match host.events_event_at(state, member.event).map(|row| &row.kind) {
                        Some(EventKind::ZoneChanged {
                            from,
                            to,
                            destination,
                            ..
                        }) => {
                            if *from != Some(*subject) && *to != Some(*subject) {
                                return Err(invalid_state(
                                    "move_event_card_to_owner_zone cohort member does not match its bound subject",
                                ));
                            }
                            Ok(to.map(|arrival| (arrival, *destination)))
                        }
                        _ => Err(invalid_state(
                            "move_event_card_to_owner_zone cohort member lacks a committed zone change",
                        )),
                    }
                }
                _ => Err(invalid_state(
                    "move_event_card_to_owner_zone requires a committed zone-change or cohort event",
                )),
            }
        }
        np_rules_state_data::events::occurrences::TriggerContext::Discard { event } => {
            match host.events_event_at(state, *event).map(|row| &row.kind) {
                Some(EventKind::ZoneChanged {
                    origin: Zone::Hand,
                    destination,
                    to,
                    ..
                }) => Ok(to.map(|arrival| (arrival, *destination))),
                Some(EventKind::EffectDiscarded { members, .. }) => {
                    let Some(receipt) = entry.trigger_occurrence else {
                        return Err(invalid_state("opponent discard return lost its trigger receipt"));
                    };
                    let Some(source) = entry.object.source else {
                        return Err(invalid_state("opponent discard return lost its subject"));
                    };
                    if receipt.cause != *event || !host.events_discard_receipt(state, *event)
                        .is_some_and(|(owner, arrivals)| owner == entry.object.controller && arrivals.contains(&source))
                    {
                        return Err(invalid_state("opponent discard return does not name its exact public arrival"));
                    }
                    let destination = members.iter().find_map(|id| {
                        match &host.events_event_at(state, *id)?.kind {
                            EventKind::ZoneChanged { origin: Zone::Hand, to: Some(to), destination, .. }
                                if *to == source => Some(*destination),
                            _ => None,
                        }
                    }).ok_or_else(|| invalid_state("opponent discard return lacks the original destination"))?;
                    Ok(Some((source, destination)))
                }
                _ => Err(invalid_state(
                    "move_event_card_to_owner_zone discard context lacks a hand zone change",
                )),
            }
        }
        np_rules_state_data::events::occurrences::TriggerContext::Entry { permanent } => Ok(Some((*permanent, Zone::Battlefield))),
        _ => Err(invalid_state(
            "move_event_card_to_owner_zone requires a zone-change trigger context",
        )),
    }
}

pub fn resolve_live_event_object(host: &dyn EffectsDispatchHost, 
    state: &State,
    entry: &StackEntry,
    ref_kind: EventObjectRef,
    op_name: &str,
) -> Result<Option<ObjectRef>, Error> {
    let raw = match ref_kind {
        EventObjectRef::DamagedPermanent => match &entry.trigger_context {
            np_rules_state_data::events::occurrences::TriggerContext::Damage { event } => {
                match host.events_event_at(state, *event).map(|row| &row.kind) {
                    Some(EventKind::Damage {
                        target: np_rules_state_data::events::DamageTarget::Object(obj),
                        ..
                    }) => Some(*obj),
                    _ => None,
                }
            }
            _ => None,
        },
        EventObjectRef::DamageDealer | EventObjectRef::DamageDealerPermanent => {
            match &entry.trigger_context {
                np_rules_state_data::events::occurrences::TriggerContext::Damage { event } => {
                    match host.events_event_at(state, *event).map(|row| &row.kind) {
                        Some(EventKind::Damage { source, .. }) => source.object,
                        _ => None,
                    }
                }
                _ => None,
            }
        }
        EventObjectRef::AttackingSource => {
            if op_name != "prohibit_next_untap_event_object" {
                return Err(invalid_state("attack source requires its untap prohibition"));
            }
            entry.object.source
        }
        EventObjectRef::PermanentObject => {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                format!("{op_name} PermanentObject requires explicit trigger context binding"),
            ));
        }
        EventObjectRef::EntryObject => match &entry.trigger_context {
            np_rules_state_data::events::occurrences::TriggerContext::Entry { permanent } => Some(*permanent),
            np_rules_state_data::events::occurrences::TriggerContext::SubscribedZone { subject, .. } => Some(*subject),
            _ => None,
        },
        EventObjectRef::BlockCounterpart => {
            match (&entry.trigger_context, entry.object.source) {
                (np_rules_state_data::events::occurrences::TriggerContext::BlockPair { event, pair }, Some(self_obj)) => {
                    match host.events_event_at(state, *event).map(|row| &row.kind) {
                        Some(EventKind::Combat(
                            np_rules_state_data::combat::CombatEvent::BlockingPairs { pairs, .. },
                        )) => pairs.get(*pair as usize).and_then(|row| {
                            if row.attacker == self_obj {
                                Some(row.blocker)
                            } else if row.blocker == self_obj {
                                Some(row.attacker)
                            } else {
                                None
                            }
                        }),
                        _ => None,
                    }
                }
                _ => None,
            }
        }
    };
    Ok(raw.filter(|&obj| {
        state
            .object(obj)
            .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
    }))
}

pub fn bolster_options(
    host: &dyn EffectsDispatchHost,
    state: &State, catalog: &Catalog, entry: &StackEntry, operation: &Operation,
) -> Result<(u32, Vec<ObjectRef>), Error> {
    let mut names = std::collections::BTreeSet::new();
    let mut tapped_creatures = 0u32;
    let mut minimum = i32::MAX;
    let mut candidates = Vec::new();
    for card in state.battlefield().filter(|card| {
        card.controller == entry.object.controller && !card.phased_out
    }) {
        let Some(facts) = host.layers_current_characteristics(state, catalog, card.reference())? else { continue };
        if matches!(operation, Operation::BolsterArtifactTokenNames)
            && card.kind == np_rules_state_data::state::ObjectKind::Token
            && facts.has_type(CardType::Artifact) && !facts.name.is_empty()
        {
            names.insert(facts.name.clone());
        }
        if matches!(operation, Operation::BolsterTappedCreatures)
            && card.tapped
            && facts.has_type(CardType::Creature)
        {
            tapped_creatures = tapped_creatures
                .checked_add(1)
                .ok_or_else(|| invalid_state("tapped creature count exceeds the counter range"))?;
        }
        if facts.has_type(CardType::Creature) && let Some(toughness) = facts.toughness {
            if toughness < minimum {
                minimum = toughness;
                candidates.clear();
            }
            if toughness == minimum { candidates.push(card.reference()); }
        }
    }
    let amount = match operation {
        Operation::Bolster { amount } => *amount,
        Operation::BolsterTappedCreatures => tapped_creatures,
        Operation::BolsterArtifactTokenNames => u32::try_from(names.len())
            .map_err(|_| invalid_state("artifact name count exceeds the counter range"))?,
        _ => return Err(invalid_state("bolster choice lost its authored operation")),
    };
    Ok((amount, candidates))
}

pub fn choose_damage_source_candidates(host: &dyn EffectsDispatchHost, 
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    source_predicate: &ChooseDamageSourcePredicate,
) -> Result<Vec<ObjectRef>, Error> {
    let context = MatchContext {
        controller: entry.object.controller,
        source: entry.object.source,
    };
    let mut candidates = Vec::new();
    match source_predicate {
        ChooseDamageSourcePredicate::Object { predicate } => {
            for card in state.cards() {
                if !matches!(card.zone, Zone::Battlefield | Zone::Stack) || card.phased_out {
                    continue;
                }
                let reference = card.reference();
                let Some(facts) = host.layers_current_characteristics(state, catalog, reference)
                    .map_err(|error| effect_error(entry, error))?
                else {
                    continue;
                };
                if host.layers_predicates_matches_with_state(
                    state, catalog, card, &facts, predicate, context,
                ) {
                    candidates.push(reference);
                }
            }
        }
        ChooseDamageSourcePredicate::SourceEntryDesignation { designation } => {
            let Some(source) = entry.object.source else {
                return Ok(Vec::new());
            };
            match designation.as_str() {
                "chosen_color" => {
                    let Some(color) = state.chosen_color(source) else {
                        return Ok(Vec::new());
                    };
                    for card in state.cards() {
                        if !matches!(card.zone, Zone::Battlefield | Zone::Stack) || card.phased_out
                        {
                            continue;
                        }
                        let reference = card.reference();
                        let Some(facts) =
                            host.layers_current_characteristics(state, catalog, reference)
                                .map_err(|error| effect_error(entry, error))?
                        else {
                            continue;
                        };
                        if facts.colors.contains(&color) {
                            candidates.push(reference);
                        }
                    }
                }
                "chosen_creature_type" => {
                    let Some(creature_type) = state.chosen_creature_type(source) else {
                        return Ok(Vec::new());
                    };
                    for card in state.cards() {
                        if !matches!(card.zone, Zone::Battlefield | Zone::Stack) || card.phased_out
                        {
                            continue;
                        }
                        let reference = card.reference();
                        let Some(facts) =
                            host.layers_current_characteristics(state, catalog, reference)
                                .map_err(|error| effect_error(entry, error))?
                        else {
                            continue;
                        };
                        if facts
                            .subtypes
                            .iter()
                            .any(|st| st.eq_ignore_ascii_case(creature_type))
                        {
                            candidates.push(reference);
                        }
                    }
                }
                other => {
                    return Err(Error::new(
                        ErrorCode::UnsupportedCapability,
                        format!(
                            "choose_damage_source does not support source entry designation '{other}'"
                        ),
                    ));
                }
            }
        }
    }
    candidates.sort();
    candidates.dedup();
    Ok(candidates)
}

pub fn next_operation<'a>(host: &dyn EffectsDispatchHost, 
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<Option<&'a Operation>, Error> {
    Ok(current_instruction(host, catalog, entry)?.map(|current| current.operation))
}

pub fn object_operand(target: Option<Target>) -> Result<ObjectRef, Error> {
    match target {
        Some(Target::Object { object }) => Ok(object),
        _ => Err(invalid_state(
            "operation needs an announced object incarnation",
        )),
    }
}

pub fn cause(entry: &StackEntry) -> Option<EventId> {
    entry
        .trigger_occurrence
        .map(|receipt| receipt.discovery.unwrap_or(receipt.cause))
        .or(entry.action_announcement)
}

