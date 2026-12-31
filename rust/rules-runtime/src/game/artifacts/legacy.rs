//! Frozen schema-v1 digest verification and conversion to current programs.

use super::action_targets::TargetRequirement;
use super::activation::ActivationSpec;
use super::program::{AbilityDefinition, AbilityKind};
use super::trigger::TriggerEvent;
use super::{
    ArtifactError, CardDefinition, CardId, CardProvenance, CardType, DeckDefinition, Keyword,
    ManaColor, ManaCost, Operation, Pack, PackProvenance, verify_fingerprint,
};
use crate::game::layers::{Modifier, StaticModifier};
use serde::{Deserialize, Serialize};

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct V1Pack {
    schema_version: u16,
    fingerprint: String,
    provenance: V1Provenance,
    cards: Vec<V1Card>,
    decks: Vec<DeckDefinition>,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct V1Provenance {
    source_revision: String,
    compiler_version: String,
    card_program_schema_version: u16,
    profile: String,
    rules_source_sha256: String,
    oracle_source_sha256: String,
    rulings_source_sha256: String,
    capability_registry_fingerprint: String,
    capability_evidence_fingerprint: String,
}

impl From<V1Provenance> for PackProvenance {
    fn from(value: V1Provenance) -> Self {
        Self {
            source_revision: value.source_revision,
            compiler_version: value.compiler_version,
            card_program_schema_version: value.card_program_schema_version,
            profile: value.profile,
            rules_source_sha256: value.rules_source_sha256,
            oracle_source_sha256: value.oracle_source_sha256,
            rulings_source_sha256: value.rulings_source_sha256,
            capability_registry_fingerprint: value.capability_registry_fingerprint,
            capability_evidence_fingerprint: value.capability_evidence_fingerprint,
            authoring_inputs_sha256: None,
            producer_extension_sha256: None,
            profile_receipt: None,
        }
    }
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct V1Card {
    id: CardId,
    name: String,
    card_types: Vec<CardType>,
    legendary: bool,
    basic: bool,
    token: bool,
    subtypes: Vec<String>,
    power: Option<i32>,
    toughness: Option<i32>,
    keywords: Vec<Keyword>,
    color_identity: Vec<ManaColor>,
    mana_cost: Option<ManaCost>,
    abilities: Vec<V1Ability>,
    static_modifiers: Vec<StaticModifier>,
    source: CardProvenance,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct V1Ability {
    id: String,
    kind: V1Kind,
    targets: Vec<V1Target>,
    instructions: Vec<V1Instruction>,
}

#[derive(Deserialize, Serialize)]
#[serde(untagged)]
enum V1Instruction {
    TargetedModifier(V1TargetModifier),
    Common(Operation),
}

#[derive(Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
enum V1ModifierOperation {
    TargetedTemporaryModifier,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct V1TargetModifier {
    op: V1ModifierOperation,
    target: u8,
    power: i32,
    toughness: i32,
    keywords: Vec<Keyword>,
}

#[derive(Clone, Copy, Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
enum V1Kind {
    Spell,
    Mana { output: ManaColor },
    Triggered { event: V1TriggerEvent },
    Static,
}

#[derive(Clone, Copy, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
enum V1TriggerEvent {
    SelfEnteredBattlefield,
}

#[derive(Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
enum V1Target {
    AnyTarget,
    Creature,
    Player,
}

fn convert_instruction(
    instruction: V1Instruction,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<Operation, ArtifactError> {
    match instruction {
        V1Instruction::Common(operation) if v1_operation(&operation) => Ok(operation),
        V1Instruction::Common(_) => Err(invalid("unknown schema-v1 operation")),
        V1Instruction::TargetedModifier(modifier) => Ok(Operation::ModifyTarget {
            target: modifier.target,
            condition: None,
            modifier: Modifier {
                granted_abilities: Vec::new(),
                power: modifier.power,
                toughness: modifier.toughness,
                keywords: modifier.keywords,
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
        }),
    }
}

fn convert_target(requirement: V1Target) -> TargetRequirement {
    match requirement {
        V1Target::AnyTarget => TargetRequirement::AnyTarget,
        V1Target::Creature => TargetRequirement::Creature,
        V1Target::Player => TargetRequirement::Player,
    }
}

fn convert_ability_kind(
    kind: V1Kind,
    statics: &mut impl Iterator<Item = StaticModifier>,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<AbilityKind, ArtifactError> {
    match kind {
        V1Kind::Spell => Ok(AbilityKind::Spell),
        V1Kind::Mana { output } => Ok(AbilityKind::Activated {
            activation: ActivationSpec::from_v1(output),
        }),
        V1Kind::Triggered {
            event: V1TriggerEvent::SelfEnteredBattlefield,
        } => Ok(AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        }),
        V1Kind::Static => Ok(AbilityKind::Continuous {
            modifier: statics
                .next()
                .ok_or_else(|| invalid("missing historical static modifier"))?
                .into(),
        }),
    }
}

fn convert_card(card: V1Card) -> Result<CardDefinition, ArtifactError> {
    let invalid = |reason: &str| {
        ArtifactError::new(format!("Legacy card {} ({}): {reason}", card.name, card.id))
    };
    if card.token
        || card
            .abilities
            .iter()
            .filter(|ability| matches!(ability.kind, V1Kind::Mana { .. }))
            .count()
            > 1
    {
        return Err(invalid(
            "unsupported token or multiple historical mana activations",
        ));
    }
    let mut statics = card.static_modifiers.into_iter();
    let mut abilities = Vec::with_capacity(card.abilities.len());
    for ability in card.abilities {
        if matches!(ability.kind, V1Kind::Triggered { .. }) && !ability.targets.is_empty() {
            return Err(invalid("schema-v1 does not admit targeted triggers"));
        }
        let instructions = ability
            .instructions
            .into_iter()
            .map(|instruction| convert_instruction(instruction, &invalid))
            .collect::<Result<Vec<_>, _>>()?;
        let kind = convert_ability_kind(ability.kind, &mut statics, &invalid)?;
        let targets = ability.targets.into_iter().map(convert_target).collect();
        abilities.push(AbilityDefinition {
            id: ability.id,
            kind,
            targets,
            instructions,
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
    }
    if statics.next().is_some() {
        return Err(invalid(
            "historical static modifiers must have exact source abilities",
        ));
    }
    Ok(CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: card.id,
        name: card.name,
        card_types: card.card_types,
        legendary: card.legendary,
        basic: card.basic,
        snow: false,
        world: false,
        token: false,
        subtypes: card.subtypes,
        power: card.power,
        toughness: card.toughness,
        keywords: card.keywords,
        colors: Vec::new(),
        color_identity: card.color_identity,
        mana_cost: card.mana_cost,
        aura_enchant: None,
        abilities,
        source: card.source,
        saga_final_chapter: None,
    })
}

fn v1_operation(operation: &Operation) -> bool {
    matches!(
        operation,
        Operation::Damage { .. }
            | Operation::Draw { .. }
            | Operation::GainLife { .. }
            | Operation::ReturnToHand { .. }
            | Operation::Destroy { .. }
            | Operation::Exile { .. }
            | Operation::AddCounters { .. }
    )
}

pub(super) fn load_v1(bytes: &[u8]) -> Result<Pack, ArtifactError> {
    let legacy: V1Pack = serde_json::from_slice(bytes).map_err(|error| {
        ArtifactError::new(format!("Invalid schema-v1 native card pack: {error}"))
    })?;
    verify_fingerprint(&legacy, &legacy.fingerprint)?;
    Ok(Pack {
        schema_version: legacy.schema_version,
        fingerprint: legacy.fingerprint,
        provenance: legacy.provenance.into(),
        cards: legacy
            .cards
            .into_iter()
            .map(convert_card)
            .collect::<Result<_, _>>()?,
        decks: legacy.decks,
        token_definitions: Vec::new(),
        emblems: Vec::new(),
        source_slots: None,
        registered_decks: Vec::new(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use super::super::fingerprint;
    use crate::game::layers::RecipientSelector;

    fn sample_provenance() -> V1Provenance {
        V1Provenance {
            source_revision: "a".repeat(40),
            compiler_version: "oracle-ir-v1".into(),
            card_program_schema_version: 2,
            profile: "commander_review".into(),
            rules_source_sha256: "0".repeat(64),
            oracle_source_sha256: "0".repeat(64),
            rulings_source_sha256: "0".repeat(64),
            capability_registry_fingerprint: "0".repeat(64),
            capability_evidence_fingerprint: "0".repeat(64),
        }
    }

    fn sample_card(token: bool, abilities: Vec<V1Ability>, static_modifiers: Vec<StaticModifier>) -> V1Card {
        V1Card {
            id: "card-1".into(),
            name: "Legacy Test".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token,
            subtypes: vec!["human".into()],
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            abilities,
            static_modifiers,
            source: CardProvenance {
                oracle_source_hash: "0".repeat(64),
                rulings_source_hash: "0".repeat(64),
                card_program_fingerprint: "0".repeat(64),
                commander_legal: true,
            },
        }
    }

    #[test]
    fn load_v1_converts_targeted_modifier_and_defaults_new_fields() {
        let mut pack = V1Pack {
            schema_version: 1,
            fingerprint: String::new(),
            provenance: sample_provenance(),
            cards: vec![sample_card(
                false,
                vec![V1Ability {
                    id: "card-1:spell".into(),
                    kind: V1Kind::Spell,
                    targets: vec![V1Target::Creature],
                    instructions: vec![V1Instruction::TargetedModifier(V1TargetModifier {
                        op: V1ModifierOperation::TargetedTemporaryModifier,
                        target: 0,
                        power: 2,
                        toughness: 2,
                        keywords: vec![Keyword::Flying],
                    })],
                }],
                Vec::new(),
            )],
            decks: Vec::new(),
        };
        pack.fingerprint = fingerprint(&pack, "fingerprint").unwrap();
        let bytes = serde_json::to_vec(&pack).unwrap();
        let loaded = load_v1(&bytes).unwrap();
        assert_eq!(loaded.schema_version, 1);
        assert!(loaded.token_definitions.is_empty());
        assert!(loaded.source_slots.is_none());
        assert!(loaded.registered_decks.is_empty());
        let card = &loaded.cards[0];
        assert!(!card.snow && !card.world && !card.token && card.aura_enchant.is_none());
        assert!(card.colors.is_empty());
        assert_eq!(card.abilities[0].targets, vec![TargetRequirement::Creature]);
        assert!(matches!(
            &card.abilities[0].instructions[0],
            Operation::ModifyTarget { target: 0, condition: None, modifier }
                if modifier.power == 2 && modifier.toughness == 2 && modifier.keywords == [Keyword::Flying]
        ));
    }

    #[test]
    fn convert_card_rejects_tokens_targeted_triggers_and_static_mismatch() {
        assert!(convert_card(sample_card(true, Vec::new(), Vec::new())).is_err());

        let targeted_trigger = sample_card(
            false,
            vec![V1Ability {
                id: "card-1:etb".into(),
                kind: V1Kind::Triggered {
                    event: V1TriggerEvent::SelfEnteredBattlefield,
                },
                targets: vec![V1Target::Player],
                instructions: Vec::new(),
            }],
            Vec::new(),
        );
        assert!(convert_card(targeted_trigger).is_err());

        let extra_static = sample_card(
            false,
            Vec::new(),
            vec![StaticModifier {
                selector: RecipientSelector::AllCreatures,
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power: 1,
                    toughness: 1,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
            }],
        );
        assert!(convert_card(extra_static).is_err());
    }
}
