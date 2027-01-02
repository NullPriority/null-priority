use super::*;
use super::ability_checks::validate_haunt_token_derivatives;

pub fn materialize_tokens(
    cards: &[CardDefinition],
    tokens: &[TokenDefinition],
    version: u16,
) -> Result<Vec<CardDefinition>, ArtifactError> {
    for card in cards {
        validate_haunt_token_derivatives(card, tokens)?;
    }
    let parent_cards: BTreeMap<_, _> = cards.iter().map(|card| (card.id.as_str(), card)).collect();
    let mut seen = BTreeSet::new();
    let mut rows = Vec::with_capacity(tokens.len());
    for token in tokens {
        let invalid = |reason: &str| ArtifactError::new(format!("Token {}: {reason}", token.id));
        if !token.validate_for_pack(version)
            || !seen.insert(&token.id)
            || parent_cards.contains_key(token.id.as_str())
        {
            return Err(invalid("invalid or duplicate derivative definition"));
        }
        if fingerprint(token, "definition_sha256")? != token.definition_sha256 {
            return Err(invalid("derivative fingerprint mismatch"));
        }
        let parent = parent_cards
            .get(token.parent_card.as_str())
            .ok_or_else(|| invalid("parent Oracle card unavailable"))?;
        let ability = parent
            .abilities
            .iter()
            .find(|ability| ability.id == token.parent_ability)
            .or_else(|| {
                parent.secondary_face.as_ref().and_then(|face| {
                    face.abilities
                        .iter()
                        .find(|ability| ability.id == token.parent_ability)
                })
            })
            .or_else(|| {
                // A single, direct token trigger can itself create a token.
                // Prove that the owner derivative belongs to this same card,
                // has a physical root, and names this exact companion key.
                if version != 6 || !token.parent_ability.starts_with(&format!("{}:trigger:", parent.id))
                    || !token.parent_ability.contains(":granted:token:") {
                    return None;
                }
                let mut owners = tokens.iter().filter(|owner| {
                    owner.parent_card == token.parent_card && owner.id != token.id
                        && parent.abilities.iter().any(|root| root.id == owner.parent_ability)
                }).flat_map(|owner| owner.abilities.iter().filter(move |ability| {
                    ability.id == format!("{}:granted:{}", owner.id, token.parent_ability)
                        && matches!(ability.kind, AbilityKind::Triggered { .. })
                        && ability.targets.is_empty() && ability.target_groups.is_empty()
                        && ability.modes.is_empty() && ability.costs.is_none()
                        && matches!(ability.instructions.as_slice(), [Operation::CreateToken { token: actual, .. }]
                            if actual == &token.id)
                }));
                let owner = owners.next()?;
                owners.next().is_none().then_some(owner)
            })
            .ok_or_else(|| invalid("parent ability unavailable"))?;
        if token.subtypes == ["aura", "role"]
            && crate::source_slots::DerivativeAbilityKind::role_creator_address(ability, &token.id).is_none()
        {
            return Err(invalid("Role derivative requires attached creation"));
        }
        if token.subtypes == ["aura"]
            && !matches!(ability.instructions.as_slice(),
                [Operation::CreateAttachedArmorToken { token:id, target:0 }] if id==&token.id)
        {
            return Err(invalid("armor derivative requires attached creation"));
        }
        let mut matches = false;
        if matches!(
            np_program_mechanics::artifacts::derivative_address::parse_derivative_id(&token.id),
            Some(np_program_mechanics::artifacts::derivative_address::ParsedDerivativeId::ModalV6 { .. })
        ) {
            let mut resolved = None;
            for (mode_index, mode) in ability.modes.iter().enumerate() {
                if let Ok(path) = np_program_mechanics::artifacts::derivative_address::require_derivative_path_for_mode(
                    &token.id,
                    &token.parent_ability,
                    mode_index,
                    version,
                    token.instruction_path.as_ref(),
                ) {
                    resolved = Some((mode, path));
                    break;
                }
            }
            let (mode, path) = resolved
                .ok_or_else(|| invalid("invalid authored parent instruction address"))?;
            np_program_mechanics::artifacts::instruction_path::visit_instruction_paths(
                &mode.instructions,
                |candidate, operation| {
                    if *candidate == path {
                        matches = operation.token_definition() == Some(&token.id);
                    }
                },
            )
            .map_err(invalid)?;
        } else {
            let path = np_program_mechanics::artifacts::derivative_address::require_derivative_path(
                &token.id,
                &token.parent_ability,
                version,
                token.instruction_path.as_ref(),
            )?;
            np_program_mechanics::artifacts::instruction_path::visit_instruction_paths(
                &ability.instructions,
                |candidate, operation| {
                    if *candidate == path {
                        if matches!(operation, Operation::SelectFromHand {
                            instruction: np_program_mechanics::artifacts::HandSelection::RecruitDiscard { .. }
                        }) && (token.name != "Human Soldier Token"
                            || token.card_types != [CardType::Creature] || token.legendary
                            || token.subtypes != ["human","soldier"] || token.colors != [np_program_mechanics::artifacts::ManaColor::White]
                            || token.power != Some(1) || token.toughness != Some(1)
                            || !token.keywords.is_empty() || !token.abilities.is_empty())
                        {
                            return;
                        }
                        matches = operation.token_definition() == Some(&token.id);
                    }
                },
            )
            .map_err(invalid)?;
        }
        if !matches {
            return Err(invalid(
                "parent instruction does not create this exact derivative",
            ));
        }
        let mut source = parent.source.clone();
        source.commander_legal = false;
        rows.push(CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: token.id.clone(),
            name: token.name.clone(),
            card_types: token.card_types.clone(),
            legendary: token.legendary,
            basic: false,
            snow: false,
            world: false,
            token: true,
            subtypes: token.subtypes.clone(),
            power: token.power,
            toughness: token.toughness,
            keywords: token.keywords.clone(),
            colors: token.colors.clone(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant: if token.subtypes == ["aura"] {
                Some(crate::token::armor_enchant(&token.id))
            } else {
                (token.subtypes == ["aura", "role"]).then(|| crate::token::role_enchant(&token.id))
            },
            abilities: token.abilities.clone(),
            source,
            saga_final_chapter: None,
        });
    }
    // Check the reverse edge too. Omitting an entire generated token must
    // fail admission even though no row would visit the forward validation.
    for owner in tokens {
        for ability in &owner.abilities {
            let Some(key) = ability.id.strip_prefix(&format!("{}:granted:", owner.id)) else {
                continue;
            };
            if !matches!(ability.kind, AbilityKind::Triggered { .. }) {
                continue;
            }
            for instruction in &ability.instructions {
                if let Some(child_id) = instruction.token_definition()
                    && !tokens.iter().any(|child| child.id == *child_id
                        && child.parent_ability == key && child.parent_card == owner.parent_card)
                {
                    return Err(ArtifactError::new(format!(
                        "{}: unbound token trigger derivative {child_id}", ability.id
                    )));
                }
            }
        }
    }
    for card in cards {
        for ability in &card.abilities {
            let mut result = Ok(());
            np_program_mechanics::artifacts::instruction_path::visit_instruction_paths(
                &ability.instructions,
                |path, operation| {
                    if result.is_err() {
                        return;
                    }
                    if let Some(token) = operation.token_definition() {
                        result = np_program_mechanics::artifacts::derivative_address::derivative_id(&ability.id, path)
                            .and_then(|expected| {
                                if *token == expected && seen.contains(token) {
                                    Ok(())
                                } else {
                                    Err(ArtifactError::new(format!(
                                        "{}: exact derivative closure missing for {expected}",
                                        ability.id
                                    )))
                                }
                            });
                    }
                },
            )
            .map_err(|reason| ArtifactError::new(format!("{}: {reason}", ability.id)))?;
            result?;
            for (mode_index, mode) in ability.modes.iter().enumerate() {
                let mut mode_result = Ok(());
                np_program_mechanics::artifacts::instruction_path::visit_instruction_paths(
                    &mode.instructions,
                    |path, operation| {
                        if mode_result.is_err() {
                            return;
                        }
                        if let Some(token) = operation.token_definition() {
                            mode_result = if version < 6 {
                                Err(ArtifactError::new(format!(
                                    "{}: modal derivative token requires schema-v6",
                                    ability.id
                                )))
                            } else {
                                np_program_mechanics::artifacts::derivative_address::derivative_id_for_mode(
                                    &ability.id,
                                    mode_index,
                                    path,
                                )
                                .and_then(|expected| {
                                    if *token == expected && seen.contains(token) {
                                        Ok(())
                                    } else {
                                        Err(ArtifactError::new(format!(
                                            "{}: exact derivative closure missing for {expected}",
                                            ability.id
                                        )))
                                    }
                                })
                            };
                        }
                    },
                )
                .map_err(|reason| ArtifactError::new(format!("{}: {reason}", ability.id)))?;
                mode_result?;
            }
        }
    }
    Ok(rows)
}

pub fn visit_issues<C: ValidationCatalog>(
    catalog: &C,
    mut issue: impl FnMut(ArtifactIssue) -> Result<(), ArtifactError>,
    mut normalized: impl FnMut(
        &str,
        Option<np_program_mechanics::artifacts::ModeId>,
        np_program_mechanics::artifacts::InstructionPath,
        np_program_mechanics::artifacts::effect_operands::CanonicalEffect,
    ),
) -> Result<(), ArtifactError> {
    for card in catalog.cards() {
        if let Err(error) = validate_card(card, catalog.schema_version()) {
            issue(ArtifactIssue {
                stage: AdmissionStage::CardDefinition,
                card: Some(card.id.clone()),
                ability: None,
                deck: None,
                code: ErrorCode::InvalidArtifact,
                capability: None,
                instruction_path: None,
                mode: None,
                detail: error.to_string(),
            })?;
        }
    }
    // Catalog::cards() hides supplemental room and inherent programs from
    // public inventory, but their instructions still need full admission.
    for (card_index, card) in catalog.cards().iter().enumerate() {
        let temporary = card
            .all_face_abilities()
            .filter_map(np_program_mechanics::artifacts::temporary_activation::bound_bounce)
            .filter(|child| catalog.schema_version() == 6 && catalog.ability(&child.id).is_none());
        let reanimation = catalog.reanimation_companions().values()
            .filter_map(|(owner, companion)| (*owner == card_index).then_some(companion));
        // Derived abilities need their own admitted instruction addresses.
        for ability in card.all_face_abilities().chain(temporary).chain(reanimation) {
            for body in std::iter::once(None).chain(ability.modes.iter().map(Some)) {
                let mode = body.map(|mode| mode.id);
                match admit_ability_body(catalog, ability, body) {
                    Ok(results) => {
                        for result in results {
                            normalized(&ability.id, mode, result.path, result.operand);
                        }
                    }
                    Err(failures) => {
                        for failure in failures {
                            let error = failure.error;
                            issue(ArtifactIssue {
                                stage: AdmissionStage::Ability,
                                card: Some(card.id.clone()),
                                ability: Some(ability.id.clone()),
                                deck: None,
                                code: error.code,
                                capability: error
                                    .unsupported
                                    .as_ref()
                                    .map(|context| context.capability.clone()),
                                instruction_path: failure.path,
                                mode,
                                detail: format!("{}: {}: {error}", card.name, ability.id),
                            })?;
                        }
                    }
                }
            }
        }
    }
    let mut names = BTreeSet::new();
    for deck in catalog.decks() {
        let problem = if deck.name.trim().is_empty() || !names.insert(&deck.name) {
            Some("empty or repeated deck name".into())
        } else if !unique(
            &deck
                .main
                .iter()
                .map(|entry| &entry.card)
                .collect::<Vec<_>>(),
        ) {
            Some("repeat quantities belong in a single deck entry".into())
        } else {
            validate_deck(
                catalog,
                &deck.commander,
                deck.main
                    .iter()
                    .map(|entry| (entry.card.as_str(), usize::from(entry.quantity))),
            )
            .err()
            .map(|error| error.to_string())
        };
        if let Some(problem) = problem {
            issue(ArtifactIssue {
                stage: AdmissionStage::Deck,
                card: None,
                ability: None,
                deck: Some(deck.name.clone()),
                code: ErrorCode::InvalidArtifact,
                capability: None,
                instruction_path: None,
                mode: None,
                detail: format!("Deck {}: {problem}", deck.name),
            })?;
        }
    }
    let mut registration_ids = BTreeSet::new();
    for deck in catalog.registered_decks() {
        let error = if registration_ids.insert(&deck.id) {
            deck.validate(catalog).err()
        } else {
            Some(ArtifactError::new(format!(
                "Registration {}: duplicate identifier",
                deck.name
            )))
        };
        if let Some(error) = error {
            issue(ArtifactIssue {
                stage: AdmissionStage::Deck,
                card: None,
                ability: None,
                deck: Some(deck.name.clone()),
                code: ErrorCode::InvalidArtifact,
                capability: None,
                instruction_path: None,
                mode: None,
                detail: error.to_string(),
            })?;
        }
    }
    Ok(())
}

pub fn validate_deck<'a, C: RegistrationCatalog + ?Sized>(
    catalog: &C,
    commander_id: &str,
    library: impl IntoIterator<Item = (&'a str, usize)>,
) -> Result<(), ArtifactError> {
    validate_commander_deck(catalog, [commander_id], None, library)
}

pub fn validate_commander_deck<'a, 'b, C: RegistrationCatalog + ?Sized>(
    catalog: &C,
    commanders: impl IntoIterator<Item = &'b str>,
    pairing: Option<np_program_mechanics::artifacts::CommanderPairingKind>,
    library: impl IntoIterator<Item = (&'a str, usize)>,
) -> Result<(), ArtifactError> {
    let commanders = commanders
        .into_iter()
        .map(|id| {
            catalog
                .card(id)
                .filter(|card| !card.token && card.legendary && card.source.commander_legal)
                .ok_or_else(|| {
                    ArtifactError::new(format!(
                        "Unavailable or ineligible legendary commander {id}"
                    ))
                })
        })
        .collect::<Result<Vec<_>, _>>()?;
    match commanders.as_slice() {
        [commander]
            if pairing.is_none()
                && (commander.has_type(CardType::Creature)
                    || crate::registration::commander_permissions(commander).any(
                        |permission| *permission == np_program_mechanics::artifacts::CommanderPermission::MayBeCommander,
                    )) => {}
        [first, second] if first.id != second.id => {
            crate::registration::validate_pair(first, second, pairing)?
        }
        _ => {
            return Err(ArtifactError::new(
                "Invalid original commander designation or pairing",
            ));
        }
    }
    let mut counts = BTreeMap::new();
    for commander in &commanders {
        commander.record_deck_copies(&mut counts, 1, 1);
    }
    let mut count = commanders.len();
    for (id, quantity) in library {
        let card = catalog
            .card(id)
            .ok_or_else(|| ArtifactError::new(format!("Unavailable card {id}")))?;
        if quantity == 0
            || quantity > 99
            || card.token
            || !card.source.commander_legal
        {
            return Err(ArtifactError::new(format!(
                "Unavailable or invalid quantity for card {}",
                card.name
            )));
        }
        if card.color_identity.iter().any(|color| {
            !commanders
                .iter()
                .any(|commander| commander.color_identity.contains(color))
        }) {
            return Err(ArtifactError::new(format!("Off-color card {}", card.name)));
        }
        card.record_deck_copies(&mut counts, quantity, 1);
        if counts.get(&card.name).is_some_and(|(count, limit)| count > limit) {
            return Err(ArtifactError::new(format!(
                "Repeated nonbasic card {}",
                card.name
            )));
        }
        count += quantity;
        if count > 100 {
            return Err(ArtifactError::new(
                "A Commander deck must contain exactly 100 cards",
            ));
        }
    }
    if counts.values().any(|(count, limit)| count > limit) {
        return Err(ArtifactError::new("Repeated nonbasic commander name"));
    }
    if count != 100 {
        return Err(ArtifactError::new(
            "A Commander deck must contain exactly 100 cards",
        ));
    }
    Ok(())
}

pub(super) fn is_library_self_recycle(ability: &np_program_mechanics::artifacts::AbilityDefinition, event: &TriggerEvent) -> bool {
    use np_program_mechanics::artifacts::{ObjectPredicate, RecipientRef};
    use np_program_mechanics::artifacts::instruction::RecycleLibraryPlacement;
    use np_program_mechanics::artifacts::object_predicate::SeatRelation;
    use np_program_mechanics::event_spec::{Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};
    let expected = ObjectPredicate {
        zones: vec![Zone::Graveyard], owner: Some(SeatRelation::SourceOwner), ..Default::default()
    };
    ability.targets.is_empty() && ability.target_groups.is_empty() && !ability.has_mode_shape()
        && ability.costs.is_none()
        && matches!(event, TriggerEvent::Subscription(sub)
            if sub.source == SourceRoster::Graveyard && sub.cardinality == Cardinality::EachMember
                && sub.limit.is_none() && sub.intervening.is_none()
                && matches!(&sub.timing, Timing::ZoneFiltered {
                    transition: ZoneTiming::EnterGraveyard, subject: SubjectRelation::Source,
                    predicate, token: Some(false), mana_value_at_most: None, equipped: None,
                    from_zone: Some(Zone::Library), exclude_from_zone: None, to_zones,
                    active_player_only: false,
                } if *predicate == expected && to_zones.is_empty()))
        && matches!(ability.instructions.as_slice(), [
            Operation::RecycleGraveyardsIntoLibraries {
                players: RecipientRef::OccurrenceOwner, include_hand: false, include_source: false,
                nonland_only: false, return_owned_commanders: false, placement: RecycleLibraryPlacement::Shuffle,
            },
        ])
}

