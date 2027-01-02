//! Thin runtime shim re-exporting canonical attachment logic from `np-rules-combat`.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub use np_rules_combat::attachments::{
    AttachedCombatObserver, AttachmentLink, AttachmentPurpose, AuraEntry, AuraEntryChoice,
    AuraEntryFailure, AuraEntryProgress, AuraPlacement, PreparedAuraAttachment,
    PreparedControlledAttachment, PreparedEquipmentAttachment, UmbraLink, bestowed_enchant,
    current_object_attachment, prepare_reconfigure_detach,
};

use std::collections::BTreeMap;

use super::artifacts::attachment::AuraEnchant;
use super::artifacts::Catalog;
use super::combat::runtime_host::RuntimeCombatHost;
use super::layers::{CharacteristicFacts, CharacteristicRead};
use super::state::{AttachmentTarget, ObjectRef, SeatId, State};
use super::wire::Error;

pub fn prepare_aura_entry(
    state: &State,
    catalog: &Catalog,
    spec: &AuraEnchant,
    source: ObjectRef,
    controller: SeatId,
    entry: AuraEntry,
) -> Result<AuraEntryProgress, Error> {
    np_rules_combat::attachments::prepare_aura_entry(
        &RuntimeCombatHost,
        state,
        catalog,
        spec,
        source,
        controller,
        entry,
    )
}

pub fn resume_aura_entry(
    state: &State,
    catalog: &Catalog,
    spec: &AuraEnchant,
    choice: &AuraEntryChoice,
    selected: ObjectRef,
) -> Result<PreparedAuraAttachment, Error> {
    np_rules_combat::attachments::resume_aura_entry(
        &RuntimeCombatHost,
        state,
        catalog,
        spec,
        choice,
        selected,
    )
}

pub fn resume_aura_entry_at(
    state: &State,
    catalog: &Catalog,
    spec: &AuraEnchant,
    choice: &AuraEntryChoice,
    selected: AttachmentTarget,
) -> Result<PreparedAuraAttachment, Error> {
    np_rules_combat::attachments::resume_aura_entry_at(
        &RuntimeCombatHost,
        state,
        catalog,
        spec,
        choice,
        selected,
    )
}

pub fn validate_prepared_aura_attachment(
    state: &State,
    catalog: &Catalog,
    spec: &AuraEnchant,
    prepared: &PreparedAuraAttachment,
) -> Result<(), Error> {
    np_rules_combat::attachments::validate_prepared_aura_attachment(
        &RuntimeCombatHost,
        state,
        catalog,
        spec,
        prepared,
    )
}

pub(crate) fn current_equipment_observer(
    read: &CharacteristicRead<'_>,
    equipment: ObjectRef,
) -> Result<Option<AttachedCombatObserver>, Error> {
    let cread = np_rules_combat::host::CharacteristicRead::new(
        read.state(),
        read.catalog(),
        &RuntimeCombatHost,
    );
    np_rules_combat::attachments::current_equipment_observer(&cread, equipment)
}

pub(crate) fn current_umbra_sources(
    read: &CharacteristicRead<'_>,
    wearer: ObjectRef,
) -> Result<Vec<UmbraLink>, Error> {
    let cread = np_rules_combat::host::CharacteristicRead::new(
        read.state(),
        read.catalog(),
        &RuntimeCombatHost,
    );
    np_rules_combat::attachments::current_umbra_sources(&cread, wearer)
}

pub(crate) fn ongoing_attachment_is_legal_in(
    characteristics: &CharacteristicRead<'_>,
    facts: &CharacteristicFacts,
) -> Result<bool, Error> {
    let cread = np_rules_combat::host::CharacteristicRead::new(
        characteristics.state(),
        characteristics.catalog(),
        &RuntimeCombatHost,
    );
    np_rules_combat::attachments::ongoing_attachment_is_legal_in(&cread, facts)
}

pub(crate) fn prepare_controlled_attachments(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    recipient: AttachmentTarget,
) -> Result<BTreeMap<ObjectRef, PreparedControlledAttachment>, Error> {
    np_rules_combat::attachments::prepare_controlled_attachments(
        &RuntimeCombatHost,
        state,
        catalog,
        actor,
        recipient,
    )
}

pub(crate) fn prepare_controlled_attachment(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    recipient: AttachmentTarget,
) -> Result<Option<PreparedControlledAttachment>, Error> {
    np_rules_combat::attachments::prepare_controlled_attachment(
        &RuntimeCombatHost,
        state,
        catalog,
        actor,
        source,
        recipient,
    )
}

pub fn prepare_equipment_attachment(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    recipient: ObjectRef,
    purpose: AttachmentPurpose<'_>,
) -> Result<Option<PreparedEquipmentAttachment>, Error> {
    np_rules_combat::attachments::prepare_equipment_attachment(
        &RuntimeCombatHost,
        state,
        catalog,
        source,
        recipient,
        purpose,
    )
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use np_rules_combat::attachments::validate_equip_requirement;
    use crate::game::artifacts::attachment::creature_predicate;
    use crate::game::artifacts::{
        AbilityId, AbilityKind, CardDefinition, CardProvenance, CardType, ControllerRelation,
        ObjectPredicate, TargetRequirement, fixture_catalog_v6,
    };
    use crate::game::state::{FaceDownForm, Fixture, FixtureCard, FixturePlayer, GameConfig, Zone};
    use crate::game::wire::Target;

    fn card_def(
        id: &str,
        name: &str,
        card_types: Vec<CardType>,
        subtypes: Vec<&str>,
        aura_enchant: Option<AuraEnchant>,
    ) -> CardDefinition {
        let targets = aura_enchant
            .as_ref()
            .map(|spec| vec![spec.target_requirement()])
            .unwrap_or_default();
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types,
            legendary: false,
            world: false,
            basic: false,
            snow: false,
            token: false,
            subtypes: subtypes.into_iter().map(Into::into).collect(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(crate::game::artifacts::ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant,
            abilities: vec![crate::game::artifacts::AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets,
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: CardProvenance {
                oracle_source_hash: "0".repeat(64),
                rulings_source_hash: "0".repeat(64),
                card_program_fingerprint: "0".repeat(64),
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    #[test]
    fn equip_requirement_accepts_v6_controlled_variants_and_rejects_foreign_targets() {
        let catalog = fixture_catalog_v6(Vec::new()).unwrap();
        let ordinary = TargetRequirement::Object {
            predicate: creature_predicate(ControllerRelation::ContextController, false),
        };
        let other = TargetRequirement::Object {
            predicate: creature_predicate(ControllerRelation::ContextController, true),
        };
        let legendary = TargetRequirement::Object {
            predicate: ObjectPredicate {
                legendary: Some(true),
                ..creature_predicate(ControllerRelation::ContextController, false)
            },
        };
        let artifact_creature = TargetRequirement::Object {
            predicate: ObjectPredicate {
                types_all: vec![CardType::Creature, CardType::Artifact],
                ..creature_predicate(ControllerRelation::ContextController, false)
            },
        };
        let any_creature = TargetRequirement::Object {
            predicate: creature_predicate(ControllerRelation::Any, false),
        };
        assert!(validate_equip_requirement(&catalog, &ordinary).is_ok());
        assert!(validate_equip_requirement(&catalog, &other).is_ok());
        assert!(validate_equip_requirement(&catalog, &legendary).is_ok());
        assert!(validate_equip_requirement(&catalog, &artifact_creature).is_ok());
        assert!(validate_equip_requirement(&catalog, &any_creature).is_err());
    }

    #[test]
    fn chosen_color_exception_excludes_only_its_own_aura_across_restore() {
        use crate::game::artifacts::{EntryRule, ManaColor, fixture_ability};
        use crate::game::artifacts::continuous::{ContinuousModifier, QualifiedContinuousModifier, RecipientBinding};
        use crate::game::artifacts::protection::ProtectionQuality;
        use crate::game::layers::Modifier;
        let aura_id = "60000000-0000-4000-8000-000000000063";
        let host_id = "60000000-0000-4000-8000-000000000064";
        let owner = SeatId(0);
        let mut aura = card_def(aura_id, "Color Aura", vec![CardType::Enchantment],
            vec!["aura"], Some(AuraEnchant {
                ability: format!("{aura_id}:static:front:n1"),
                predicate: Some(creature_predicate(ControllerRelation::Any, true)), player: None,
            }));
        aura.colors = vec![ManaColor::White];
        aura.color_identity = aura.colors.clone();
        aura.mana_cost.as_mut().unwrap().colored[ManaColor::White.index()] = 1;
        let modifier = QualifiedContinuousModifier {
            base: ContinuousModifier {
                recipients: RecipientBinding::AttachedObject {
                    predicate: creature_predicate(ControllerRelation::Any, false),
                },
                modifier: Modifier {
                    power: 0, toughness: 0, keywords: vec![], remove_keywords: vec![],
                    protection: vec![], granted_abilities: vec![],
                },
            },
            protection: vec![ProtectionQuality::AttachedSourceChosenColor],
            condition: None, quantity: None, exclude_recipient_from_quantity: false,
            recipient_quantity: None, declaration_rules: vec![], form: None, form_changes: vec![],
            hexproof_from: vec![], hexproof_from_qualities: vec![], granted_abilities: vec![],
            all_creature_types: false, leveler_bands: None, station_symbols: None, control_change: None,
        };
        assert_eq!(serde_json::from_slice::<QualifiedContinuousModifier>(
            &serde_json::to_vec(&modifier).unwrap()).unwrap(), modifier);
        aura.abilities.push(fixture_ability(format!("{aura_id}:static:front:n3"),
            AbilityKind::QualifiedContinuous { modifier }, vec![], vec![]));
        let mut host = card_def(host_id, "Host", vec![CardType::Creature], vec!["bear"], None);
        host.power = Some(2);
        host.toughness = Some(2);
        assert!(fixture_catalog_v6(vec![host.clone(), aura.clone()]).is_err());
        aura.abilities.push(fixture_ability(format!("{aura_id}:static:front:n2"),
            AbilityKind::Entry { rule: EntryRule::ChooseColor }, vec![], vec![]));
        let catalog = fixture_catalog_v6(vec![host, aura]).unwrap();
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id:"attachment-exception".into(), seed: 37, first_player: owner,
            config: GameConfig::default(),
            players: ["A", "B"].into_iter().map(|label| FixturePlayer { label: label.into(), life:40 }).collect(),
            cards: [(host_id, Zone::Battlefield), (aura_id, Zone::Hand), (aura_id, Zone::Hand)]
                .into_iter().map(|(id, zone)| FixtureCard {
                    definition:id.into(), owner, controller:owner, zone, tapped:false, commander:false
                }).collect(),
        }).unwrap();
        let creature = state.battlefield().next().unwrap().reference();
        let attach = |state: &mut State| {
            let hand = state.card(state.objects_in(owner, Zone::Hand)[0]).unwrap().reference();
            let source = state.move_object(hand, Zone::Battlefield, Some(owner)).unwrap();
            state.install_entry_color(source, ManaColor::White).unwrap();
            state.attach_to_object(source, creature).unwrap();
            source
        };
        let first = attach(&mut state);
        let check = |state: &State| {
            let read = CharacteristicRead::new(state, &catalog);
            let facts = read.current(first).unwrap().unwrap();
            let protected = read.current(creature).unwrap().unwrap();
            assert_eq!(protected.protection, [ProtectionQuality::Color(ManaColor::White)]);
            ongoing_attachment_is_legal_in(&read, &facts).unwrap()
        };
        assert!(check(&state));
        let mut restored: State = serde_json::from_slice(&serde_json::to_vec(&state).unwrap()).unwrap();
        assert!(check(&restored));
        // Model two simultaneous grants. Deduplicated color alone must not
        // suppress the second Aura's independent protection.
        attach(&mut restored);
        assert!(!check(&restored));
    }

    #[test]
    fn aura_unspecified_and_effect_entry_agree_on_public_face_down_creatures_and_equipment_effects() {
        let aura_id = "60000000-0000-4000-8000-000000000050";
        let equip_id = "60000000-0000-4000-8000-000000000051";
        let morph_id = "60000000-0000-4000-8000-000000000052";
        let spec = AuraEnchant {
            ability: format!("{aura_id}:static:front:n1"),
            predicate: Some(creature_predicate(ControllerRelation::ContextController, true)),
            player: None,
        };
        let mut morph_def = card_def(morph_id, "Face Down Bear", vec![CardType::Creature], vec!["bear"], None);
        morph_def.power = Some(2);
        morph_def.toughness = Some(2);
        let catalog = fixture_catalog_v6(vec![
            card_def(aura_id, "Fixture Aura", vec![CardType::Enchantment], vec!["aura"], Some(spec.clone())),
            card_def(equip_id, "Fixture Equipment", vec![CardType::Artifact], vec!["equipment"], None),
            morph_def,
        ])
        .unwrap();
        let owner = SeatId(0);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "attachment-legality".into(),
                seed: 23,
                first_player: owner,
                config: GameConfig::default(),
                players: ["A", "B"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: vec![
                    FixtureCard {
                        definition: aura_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: equip_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: morph_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let refs: Vec<ObjectRef> = state.cards().map(|card| card.reference()).collect();
        let aura = refs[0];
        let equip = refs[1];
        let morph = state
            .move_object(refs[2], Zone::Battlefield, Some(owner))
            .unwrap();
        state
            .install_face_down_form(
                &catalog,
                morph,
                FaceDownForm::Morph,
                Some(crate::game::artifacts::ManaCost {
                    generic: 2,
                    colored: [0; 6],
                }),
            )
            .unwrap();

        let progress = prepare_aura_entry(&state, &catalog, &spec, aura, owner, AuraEntry::Unspecified).unwrap();
        let AuraEntryProgress::Choose(choice) = progress else {
            panic!("expected face-down creature aura choice");
        };
        assert_eq!(choice.candidates, vec![morph]);
        let prepared = resume_aura_entry(&state, &catalog, &spec, &choice, morph).unwrap();
        assert!(validate_prepared_aura_attachment(&state, &catalog, &spec, &prepared).is_ok());

        let equip_prepared =
            prepare_equipment_attachment(&state, &catalog, equip, morph, AttachmentPurpose::Effect)
                .unwrap()
                .expect("equipment effect can attach to public face-down creature");
        let opponent = TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::Opponent,
            types_any: vec![CardType::Creature],
            ..Default::default()
        }};
        assert!(validate_equip_requirement(&catalog, &opponent).is_err());
        let purpose = |activator| AttachmentPurpose::OpponentCreature {
            activator, requirement: &opponent,
        };
        assert!(prepare_equipment_attachment(&state, &catalog, equip, morph, purpose(owner))
            .unwrap().is_none());
        assert!(prepare_equipment_attachment(&state, &catalog, equip, morph, purpose(SeatId(1)))
            .unwrap().is_some());
        assert_eq!(equip_prepared.recipient, morph);
    }
}
