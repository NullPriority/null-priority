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
        let mut instructions = Vec::with_capacity(ability.instructions.len());
        for instruction in ability.instructions {
            match instruction {
                V1Instruction::Common(operation) if v1_operation(&operation) => {
                    instructions.push(operation)
                }
                V1Instruction::Common(_) => return Err(invalid("unknown schema-v1 operation")),
                V1Instruction::TargetedModifier(modifier) => {
                    instructions.push(Operation::ModifyTarget {
                        target: modifier.target,
                        condition: None,
                        modifier: Modifier {
                            power: modifier.power,
                            toughness: modifier.toughness,
                            keywords: modifier.keywords,
                        },
                    })
                }
            }
        }
        let kind = match ability.kind {
            V1Kind::Spell => AbilityKind::Spell,
            V1Kind::Mana { output } => AbilityKind::Activated {
                activation: ActivationSpec::from_v1(output),
            },
            V1Kind::Triggered {
                event: V1TriggerEvent::SelfEnteredBattlefield,
            } => AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            V1Kind::Static => AbilityKind::Continuous {
                modifier: statics
                    .next()
                    .ok_or_else(|| invalid("missing historical static modifier"))?
                    .into(),
            },
        };
        let targets = ability
            .targets
            .into_iter()
            .map(|requirement| match requirement {
                V1Target::AnyTarget => TargetRequirement::AnyTarget,
                V1Target::Creature => TargetRequirement::Creature,
                V1Target::Player => TargetRequirement::Player,
            })
            .collect();
        abilities.push(AbilityDefinition {
            id: ability.id,
            kind,
            targets,
            instructions,
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            target_groups: Vec::new(),
        });
    }
    if statics.next().is_some() {
        return Err(invalid(
            "historical static modifiers must have exact source abilities",
        ));
    }
    Ok(CardDefinition {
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
        source_slots: None,
        registered_decks: Vec::new(),
    })
}
