//! W8_HOOKLIST:
//! // Wave 8F (`w8_kindred_ext`) — additive zero-compile submodule covering CR 205.3m / CR 308
//! // `Kindred` (formerly `Tribal`) and CR 205.4f / CR 704.5k `World` card-type/supertype
//! // classifications, typed blocker-cluster specifications, strict schema-v6 validators, and
//! // focused unit tests mined from `np_project_v6_wave7_final/results.jsonl` +
//! // `corpus_enriched_jsonl`:
//! //   - Kindred total: 82 (20 lowered, 25 blocked_upstream, 37 blocked_native)
//! //   - World total:   30 (5 lowered, 19 blocked_upstream, 6 blocked_native)
//! //
//! // 1. `lowering/mod.rs`:
//! //      mod w8_kindred_ext;
//! //    - Reuse `super::w8_kindred_ext::validate_kindred_type_line` and
//! //      `super::w8_kindred_ext::validate_world_supertype_line` alongside the existing
//! //      schema-v6 `CardType::Kindred` gate at `lowering/mod.rs:540-547`.
//! //
//! // 2. `lowering/context.rs`:
//! //    - `is_kindred_type_name` (line ~307) and `parse_card_types` (line ~325) already
//! //      normalize `"kindred" | "tribal" => CardType::Kindred` under `schema_version >= 6`.
//! //    - No duplicate parser needed; this module calls `is_kindred_type_name` directly.
//! //
//! // 3. `lowering/attachments.rs` & `lowering/continuous.rs`:
//! //    - Route the 4 `entry_attachment_version` Kindred Equipment cards (*Cloak and Dagger*,
//! //      *Diviner's Wand*, *Obsidian Battle-Axe*, *Thornbite Staff*) through the additive
//! //      `entry_attachment_version` field check once `w8_source_attachment` is wired.
//! //    - Route the 6 `apply_source_characteristics_until_end_of_turn` resolve-spell cards
//! //      (5 `temporary-creature-subtype-set-result-v1` + *Eldritch Immunity*) and *Lignify*
//! //      (`continuous.attached.fixed-characteristics.v1`) via their respective typed specs.
//! //
//! // 4. Existing runtime foundations reused (read-only here):
//! //    - `artifacts.rs:155`: `CardType::Kindred` (non-land card type; shares creature subtypes)
//! //    - `artifacts.rs:353`: `world: bool` on permanent/object characteristics
//! //    - `sba/pass.rs:172,282`: CR 704.5k `crate::state_based::world_rule_removals`
//! //    - `combat/protection.rs:48`: `SUPERTYPE_WORLD` bitmask
//! //    - `layers/forms.rs:388,734,2206,2293`: CR 205.3m creature/kindred subtype rules
//! //
//! // 5. Cross-module unlocks required for the 37 kindred + 6 world `blocked_native` cards:
//! //    - Resolve-spell subtype/protection modifiers (6 kindred)
//! //    - `entry_attachment_version` on `attach` instruction (4 kindred)
//! //    - Dynamic `power` / `target` field schemas (4 kindred)
//! //    - Modal Command cards (`Brigid's`, `Ashling's`, `Kozilek's`, `Sygg's`, `Trystan's`) (5 kindred)
//! //    - Spell-side / graveyard activated abilities (*Skittering Invasion*, *Summon the School*) (2 kindred)
//! //    - `choose_cards_apnap` extensions (*All Is Dust*, *Eldrazi Conscription*) (2 kindred)
//! //    - Kindred Aura/Changeling static forms (*Bound in Silence*, *Crib Swap*, *Lignify*) (3 kindred)
//! //    - Alternative cast `prowl` & `reinforce` (*Thieves' Fortune*, *Hunting Triad*) (2 kindred)
//! //    - Trigger envelopes (*Prowess of the Fair*, *Reach of Branches*, *Eyes of the Wisent*, *Militia's Pride*) (4 kindred)
//! //    - Singletons (*Firdoch Core*, *Hoofprints of the Stag*, *Feudkiller's Verdict*, *Echoes of Eternity*, *Not of This World*) (5 kindred)
//! //    - World native blockers (*Caverns of Despair*, *Chaosphere*, *Koskun Falls*, *Revelation*, *Serra Aviary*, *Storm World*) (6 world)

use serde::{Deserialize, Serialize};

use crate::game::artifacts::CardType;

use super::context::{CardStatus, LoweringError, LoweringResult, is_kindred_type_name};

// ---------------------------------------------------------------------------
// Constants (exact corpus counts from wave7_final + corpus_enriched_jsonl)
// ---------------------------------------------------------------------------

pub const MIN_KINDRED_SCHEMA_VERSION: u16 = 6;

pub const KINDRED_TOTAL_CORPUS: usize = 82;
pub const KINDRED_LOWERED_CORPUS: usize = 20;
pub const KINDRED_BLOCKED_UPSTREAM_CORPUS: usize = 25;
pub const KINDRED_BLOCKED_NATIVE_CORPUS: usize = 37;

pub const WORLD_TOTAL_CORPUS: usize = 30;
pub const WORLD_LOWERED_CORPUS: usize = 5;
pub const WORLD_BLOCKED_UPSTREAM_CORPUS: usize = 19;
pub const WORLD_BLOCKED_NATIVE_CORPUS: usize = 6;

// ---------------------------------------------------------------------------
// Typed specifications for Kindred (CR 205.3m / CR 308) & World (CR 205.4f / 704.5k)
// ---------------------------------------------------------------------------

/// Companion card type paired with `CardType::Kindred` (CR 308.1: Kindred always
/// appears alongside another card type; bare `Kindred` is invalid).
#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub enum KindredCompanionType {
    Artifact,
    Enchantment,
    Instant,
    Sorcery,
}

impl KindredCompanionType {
    pub fn as_card_type(self) -> CardType {
        match self {
            Self::Artifact => CardType::Artifact,
            Self::Enchantment => CardType::Enchantment,
            Self::Instant => CardType::Instant,
            Self::Sorcery => CardType::Sorcery,
        }
    }

    pub fn from_card_type(card_type: CardType) -> Option<Self> {
        match card_type {
            CardType::Artifact => Some(Self::Artifact),
            CardType::Enchantment => Some(Self::Enchantment),
            CardType::Instant => Some(Self::Instant),
            CardType::Sorcery => Some(Self::Sorcery),
            _ => None,
        }
    }

    pub fn is_spell_type(self) -> bool {
        matches!(self, Self::Instant | Self::Sorcery)
    }

    pub fn is_permanent_type(self) -> bool {
        matches!(self, Self::Artifact | Self::Enchantment)
    }
}

/// Blocker cluster taxonomy partitioning all 37 `kindred_blocked_native` cards.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub enum KindredBlockerCluster {
    /// 6 cards: `apply_source_characteristics_until_end_of_turn` on resolve spells.
    ResolveSourceCharacteristics,
    /// 4 cards: `entry_attachment_version` extra field on `attach` in `offer_optional_effect`.
    EntryAttachmentVersionEquipment,
    /// 4 cards: dynamic `power` or `target` schema fields on stats/token/damage ops.
    DynamicPowerOrTargetSchema,
    /// 5 cards: Lorwyn/Eldrazi modal Command cards (`Brigid's`, `Ashling's`, `Kozilek's`, `Sygg's`, `Trystan's`).
    ModalCommandCard,
    /// 2 cards: activated abilities originating from spell-side token or graveyard.
    SpellSideActivatedAbility,
    /// 2 cards: `choose_cards_apnap` unsupported field or player entry.
    ApnapChooseCards,
    /// 3 cards: Aura / Changeling static forms (`Bound in Silence`, `Crib Swap`, `Lignify`).
    AuraOrChangelingStaticForm,
    /// 2 cards: `prowl` alternative cast cost & `reinforce` keyword activation.
    AlternativeCostOrKeywordActivation,
    /// 4 cards: trigger envelope gaps (`permanent.graveyard`, gy `permanent.enter`, bf `spell.cast`, attacking token dest).
    TriggerEnvelopeGap,
    /// 5 cards: distinct singletons (`Firdoch Core`, `Hoofprints`, `Feudkiller's Verdict`, `Echoes of Eternity`, `Not of This World`).
    SingletonRuntimeGap,
}

/// Blocker cluster taxonomy partitioning all 6 `world` `blocked_native` cards.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub enum WorldBlockerCluster {
    CombatDeclarationRestriction,
    CompletedCharacteristicsRecipient,
    OptionalPaymentSourceField,
    HandVisibilityPermission,
    TargetedDamageSlotBinding,
}

/// Static catalog entry for a `blocked_native` Kindred card.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct KindredBlockedCardSpec {
    pub oracle_id: &'static str,
    pub name: &'static str,
    pub companion: KindredCompanionType,
    pub subtype: &'static str,
    pub legendary: bool,
    pub cluster: KindredBlockerCluster,
    pub issue_summary: &'static str,
}

/// Static catalog entry for a corpus `World` card (all 30 are `World Enchantment`).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct WorldCardSpec {
    pub oracle_id: &'static str,
    pub name: &'static str,
    pub status: CardStatus,
    pub blocker_cluster: Option<WorldBlockerCluster>,
    pub issue_summary: Option<&'static str>,
}

/// Validated typed header for a `Kindred` card face (CR 205.3m / CR 308).
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub struct KindredFaceSpec {
    pub schema_version: u16,
    pub companion: KindredCompanionType,
    pub legendary: bool,
    pub subtypes: Vec<String>,
    pub legacy_tribal_alias: bool,
}

/// Validated typed header for a `World` card face (CR 205.4f / CR 704.5k).
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub struct WorldFaceSpec {
    pub schema_version: u16,
    pub card_types: Vec<CardType>,
    pub world_rule_applies: bool,
}

// ---------------------------------------------------------------------------
// Complete registry of all 37 `kindred_blocked_native` cards
// ---------------------------------------------------------------------------

pub const KINDRED_BLOCKED_NATIVE_SPECS: &[KindredBlockedCardSpec] = &[
    // Cluster 1: ResolveSourceCharacteristics (6)
    KindredBlockedCardSpec {
        oracle_id: "9955885b-fad7-4ee6-bd62-48d8a7731044",
        name: "Blades of Velis Vel",
        companion: KindredCompanionType::Instant,
        subtype: "Shapeshifter",
        legendary: false,
        cluster: KindredBlockerCluster::ResolveSourceCharacteristics,
        issue_summary: "source characteristics modifier requires battlefield non-resolve or V6 activation",
    },
    KindredBlockedCardSpec {
        oracle_id: "a7a47969-b29a-4f99-9500-29c59af43c48",
        name: "Ego Erasure",
        companion: KindredCompanionType::Instant,
        subtype: "Shapeshifter",
        legendary: false,
        cluster: KindredBlockerCluster::ResolveSourceCharacteristics,
        issue_summary: "source characteristics modifier requires battlefield non-resolve or V6 activation",
    },
    KindredBlockedCardSpec {
        oracle_id: "7dce1e8c-5cfd-4626-9f23-7bb3f1b10c1e",
        name: "Eldritch Immunity",
        companion: KindredCompanionType::Instant,
        subtype: "Eldrazi",
        legendary: false,
        cluster: KindredBlockerCluster::ResolveSourceCharacteristics,
        issue_summary: "temporary-each-color-protection-v1 on resolve spell (normal + overload)",
    },
    KindredBlockedCardSpec {
        oracle_id: "d6911456-42cb-4b23-a560-dc98784530f5",
        name: "Nameless Inversion",
        companion: KindredCompanionType::Instant,
        subtype: "Shapeshifter",
        legendary: false,
        cluster: KindredBlockerCluster::ResolveSourceCharacteristics,
        issue_summary: "source characteristics modifier requires battlefield non-resolve or V6 activation",
    },
    KindredBlockedCardSpec {
        oracle_id: "7ad6be4e-5c3c-4633-a641-beb06e4129b9",
        name: "Shields of Velis Vel",
        companion: KindredCompanionType::Instant,
        subtype: "Shapeshifter",
        legendary: false,
        cluster: KindredBlockerCluster::ResolveSourceCharacteristics,
        issue_summary: "source characteristics modifier requires battlefield non-resolve or V6 activation",
    },
    KindredBlockedCardSpec {
        oracle_id: "0bb2b3cc-d3e6-40e9-a5da-d589e8e8f0bd",
        name: "Wings of Velis Vel",
        companion: KindredCompanionType::Instant,
        subtype: "Shapeshifter",
        legendary: false,
        cluster: KindredBlockerCluster::ResolveSourceCharacteristics,
        issue_summary: "source characteristics modifier requires battlefield non-resolve or V6 activation",
    },
    // Cluster 2: EntryAttachmentVersionEquipment (4)
    KindredBlockedCardSpec {
        oracle_id: "73ca14bb-0586-4716-8d4c-738a93950ed5",
        name: "Cloak and Dagger",
        companion: KindredCompanionType::Artifact,
        subtype: "Rogue Equipment",
        legendary: false,
        cluster: KindredBlockerCluster::EntryAttachmentVersionEquipment,
        issue_summary: "unexpected instruction field entry_attachment_version on attach op",
    },
    KindredBlockedCardSpec {
        oracle_id: "c08ce0ec-e3fc-4fc3-a7b0-ce8e8fd079c0",
        name: "Diviner's Wand",
        companion: KindredCompanionType::Artifact,
        subtype: "Wizard Equipment",
        legendary: false,
        cluster: KindredBlockerCluster::EntryAttachmentVersionEquipment,
        issue_summary: "unexpected instruction field entry_attachment_version on attach op",
    },
    KindredBlockedCardSpec {
        oracle_id: "e015ea73-8260-4dd7-9531-7d5cbff9a1e7",
        name: "Obsidian Battle-Axe",
        companion: KindredCompanionType::Artifact,
        subtype: "Warrior Equipment",
        legendary: false,
        cluster: KindredBlockerCluster::EntryAttachmentVersionEquipment,
        issue_summary: "unexpected instruction field entry_attachment_version on attach op",
    },
    KindredBlockedCardSpec {
        oracle_id: "dae4815e-9025-4993-ab46-52a3f1a7219e",
        name: "Thornbite Staff",
        companion: KindredCompanionType::Artifact,
        subtype: "Shaman Equipment",
        legendary: false,
        cluster: KindredBlockerCluster::EntryAttachmentVersionEquipment,
        issue_summary: "unexpected instruction field entry_attachment_version on attach op",
    },
    // Cluster 3: DynamicPowerOrTargetSchema (4)
    KindredBlockedCardSpec {
        oracle_id: "51d7bd70-0874-41d4-94bc-c3e14c968668",
        name: "Altar of the Goyf",
        companion: KindredCompanionType::Artifact,
        subtype: "Lhurgoyf",
        legendary: false,
        cluster: KindredBlockerCluster::DynamicPowerOrTargetSchema,
        issue_summary: "field `power` must be an i32 integer",
    },
    KindredBlockedCardSpec {
        oracle_id: "a671f8ca-1177-4511-9d51-ca4ff12a5104",
        name: "Veteran's Armaments",
        companion: KindredCompanionType::Artifact,
        subtype: "Soldier Equipment",
        legendary: false,
        cluster: KindredBlockerCluster::DynamicPowerOrTargetSchema,
        issue_summary: "field `power` must be an i32 integer (plus entry_attachment_version trigger)",
    },
    KindredBlockedCardSpec {
        oracle_id: "b978bdfe-a73e-4e99-90d7-4f99182c45ee",
        name: "Formless Genesis",
        companion: KindredCompanionType::Sorcery,
        subtype: "Shapeshifter",
        legendary: false,
        cluster: KindredBlockerCluster::DynamicPowerOrTargetSchema,
        issue_summary: "power must be a string on create-fixed-creature-token-v2",
    },
    KindredBlockedCardSpec {
        oracle_id: "bec0127a-ab3c-4923-93c2-c43ba8998091",
        name: "Fodder Launch",
        companion: KindredCompanionType::Sorcery,
        subtype: "Goblin",
        legendary: false,
        cluster: KindredBlockerCluster::DynamicPowerOrTargetSchema,
        issue_summary: "field `target` must be a string on bound-effect-program-v1",
    },
    // Cluster 4: ModalCommandCard (5)
    KindredBlockedCardSpec {
        oracle_id: "9651d197-a408-4665-a292-58d5471f4ffc",
        name: "Ashling's Command",
        companion: KindredCompanionType::Instant,
        subtype: "Elemental",
        legendary: false,
        cluster: KindredBlockerCluster::ModalCommandCard,
        issue_summary: "scoped damage lacks its checked source or has extra targets",
    },
    KindredBlockedCardSpec {
        oracle_id: "6487fc1b-5c83-4d09-94d3-175725bcb922",
        name: "Brigid's Command",
        companion: KindredCompanionType::Sorcery,
        subtype: "Kithkin",
        legendary: false,
        cluster: KindredBlockerCluster::ModalCommandCard,
        issue_summary: "controller create_token does not accept targets",
    },
    KindredBlockedCardSpec {
        oracle_id: "2f2c549d-0293-4b9d-b9a8-ff392800f3a5",
        name: "Kozilek's Command",
        companion: KindredCompanionType::Instant,
        subtype: "Eldrazi",
        legendary: false,
        cluster: KindredBlockerCluster::ModalCommandCard,
        issue_summary: "unsupported target schema field `announced_mana_value_limit`",
    },
    KindredBlockedCardSpec {
        oracle_id: "7fe5baab-b182-4cd9-bea5-912ce9b1464a",
        name: "Sygg's Command",
        companion: KindredCompanionType::Sorcery,
        subtype: "Merfolk",
        legendary: false,
        cluster: KindredBlockerCluster::ModalCommandCard,
        issue_summary: "selection modifier does not accept targets",
    },
    KindredBlockedCardSpec {
        oracle_id: "ecc4e230-a546-4cb4-987c-87300060bbe2",
        name: "Trystan's Command",
        companion: KindredCompanionType::Sorcery,
        subtype: "Elf",
        legendary: false,
        cluster: KindredBlockerCluster::ModalCommandCard,
        issue_summary: "selection modifier does not accept targets",
    },
    // Cluster 5: SpellSideActivatedAbility (2)
    KindredBlockedCardSpec {
        oracle_id: "cf890abd-b282-4dbb-ac86-9e7caec1c1b8",
        name: "Skittering Invasion",
        companion: KindredCompanionType::Sorcery,
        subtype: "Eldrazi",
        legendary: false,
        cluster: KindredBlockerCluster::SpellSideActivatedAbility,
        issue_summary: "spell-side activated ability has no admitted source scope",
    },
    KindredBlockedCardSpec {
        oracle_id: "00909d51-3da8-41eb-a535-0c325fedc59f",
        name: "Summon the School",
        companion: KindredCompanionType::Sorcery,
        subtype: "Merfolk",
        legendary: false,
        cluster: KindredBlockerCluster::SpellSideActivatedAbility,
        issue_summary: "spell-side activated ability has no admitted source scope",
    },
    // Cluster 6: ApnapChooseCards (2)
    KindredBlockedCardSpec {
        oracle_id: "14693689-d087-43b6-9c3f-63ab0648fc20",
        name: "All Is Dust",
        companion: KindredCompanionType::Sorcery,
        subtype: "Eldrazi",
        legendary: false,
        cluster: KindredBlockerCluster::ApnapChooseCards,
        issue_summary: "choose_cards_apnap has unsupported field `all_colored_permanent_sacrifice`",
    },
    KindredBlockedCardSpec {
        oracle_id: "3635e4e5-e655-45f4-a444-39756f55129a",
        name: "Eldrazi Conscription",
        companion: KindredCompanionType::Enchantment,
        subtype: "Eldrazi Aura",
        legendary: false,
        cluster: KindredBlockerCluster::ApnapChooseCards,
        issue_summary: "choose_cards_apnap has unsupported player entry (annihilator)",
    },
    // Cluster 7: AuraOrChangelingStaticForm (3)
    KindredBlockedCardSpec {
        oracle_id: "b8cee34a-710d-4c09-b475-0e4754eccd66",
        name: "Bound in Silence",
        companion: KindredCompanionType::Enchantment,
        subtype: "Rebel Aura",
        legendary: false,
        cluster: KindredBlockerCluster::AuraOrChangelingStaticForm,
        issue_summary: "unsupported mixed Aura source form",
    },
    KindredBlockedCardSpec {
        oracle_id: "2987c385-011a-4032-a516-a46d1e9dc9e8",
        name: "Crib Swap",
        companion: KindredCompanionType::Instant,
        subtype: "Shapeshifter",
        legendary: false,
        cluster: KindredBlockerCluster::AuraOrChangelingStaticForm,
        issue_summary: "unsupported static ability form (changeling)",
    },
    KindredBlockedCardSpec {
        oracle_id: "63625b26-3a19-4c3c-b18a-91247bb2a40c",
        name: "Lignify",
        companion: KindredCompanionType::Enchantment,
        subtype: "Treefolk Aura",
        legendary: false,
        cluster: KindredBlockerCluster::AuraOrChangelingStaticForm,
        issue_summary: "unsupported attached type operation (subtypes, set_types)",
    },
    // Cluster 8: AlternativeCostOrKeywordActivation (2)
    KindredBlockedCardSpec {
        oracle_id: "e0bffcf3-8d34-461b-a1e4-ae47c1e7b19e",
        name: "Thieves' Fortune",
        companion: KindredCompanionType::Instant,
        subtype: "Rogue",
        legendary: false,
        cluster: KindredBlockerCluster::AlternativeCostOrKeywordActivation,
        issue_summary: "Alternative cast cost condition Some(\"prowl\") outside AlternativeCastCondition",
    },
    KindredBlockedCardSpec {
        oracle_id: "66bf0c4b-0c36-4d63-a929-5a7427a07279",
        name: "Hunting Triad",
        companion: KindredCompanionType::Sorcery,
        subtype: "Elf",
        legendary: false,
        cluster: KindredBlockerCluster::AlternativeCostOrKeywordActivation,
        issue_summary: "only fixed ordinary Cycling from the payer's hand is supported (reinforce)",
    },
    // Cluster 9: TriggerEnvelopeGap (4)
    KindredBlockedCardSpec {
        oracle_id: "31324235-8a2b-4ce4-b0d4-6d947489b930",
        name: "Prowess of the Fair",
        companion: KindredCompanionType::Enchantment,
        subtype: "Elf",
        legendary: false,
        cluster: KindredBlockerCluster::TriggerEnvelopeGap,
        issue_summary: "unsupported ability envelope for event \"permanent.graveyard\"",
    },
    KindredBlockedCardSpec {
        oracle_id: "951b59c5-6d5a-4fca-b3ae-e783814e7e7a",
        name: "Reach of Branches",
        companion: KindredCompanionType::Instant,
        subtype: "Treefolk",
        legendary: false,
        cluster: KindredBlockerCluster::TriggerEnvelopeGap,
        issue_summary: "unsupported permanent.enter trigger envelope (active_zone=\"graveyard\")",
    },
    KindredBlockedCardSpec {
        oracle_id: "3c59ab03-8744-4148-be06-eb1b0147f2cc",
        name: "Eyes of the Wisent",
        companion: KindredCompanionType::Enchantment,
        subtype: "Elemental",
        legendary: false,
        cluster: KindredBlockerCluster::TriggerEnvelopeGap,
        issue_summary: "unsupported spell.cast trigger envelope (active_zone=\"battlefield\")",
    },
    KindredBlockedCardSpec {
        oracle_id: "d311154b-4742-49e5-9b65-4de2d3e0d50b",
        name: "Militia's Pride",
        companion: KindredCompanionType::Enchantment,
        subtype: "Kithkin",
        legendary: false,
        cluster: KindredBlockerCluster::TriggerEnvelopeGap,
        issue_summary: "unsupported effect instruction opcode `choose_fixed_attacking_token_destinations`",
    },
    // Cluster 10: SingletonRuntimeGap (5)
    KindredBlockedCardSpec {
        oracle_id: "126c75c0-414b-4e55-8747-2b5566ce716f",
        name: "Firdoch Core",
        companion: KindredCompanionType::Artifact,
        subtype: "Shapeshifter",
        legendary: false,
        cluster: KindredBlockerCluster::SingletonRuntimeGap,
        issue_summary: "source modifier field `base_power` requires extended Modifier override primitive",
    },
    KindredBlockedCardSpec {
        oracle_id: "17739f55-486b-46ea-8785-70cc2bd2d872",
        name: "Hoofprints of the Stag",
        companion: KindredCompanionType::Enchantment,
        subtype: "Elemental",
        legendary: false,
        cluster: KindredBlockerCluster::SingletonRuntimeGap,
        issue_summary: "unrepresented counter kind `hoofprint`",
    },
    KindredBlockedCardSpec {
        oracle_id: "4dacd89b-5983-4905-9f6c-43aa6a12149d",
        name: "Feudkiller's Verdict",
        companion: KindredCompanionType::Sorcery,
        subtype: "Giant",
        legendary: false,
        cluster: KindredBlockerCluster::SingletonRuntimeGap,
        issue_summary: "unrepresented public condition envelope",
    },
    KindredBlockedCardSpec {
        oracle_id: "23a79523-4be0-4d17-80aa-5ea024cb3463",
        name: "Echoes of Eternity",
        companion: KindredCompanionType::Enchantment,
        subtype: "Eldrazi",
        legendary: false,
        cluster: KindredBlockerCluster::SingletonRuntimeGap,
        issue_summary: "unsupported empty static or keyword ability (trigger-participation.v2)",
    },
    KindredBlockedCardSpec {
        oracle_id: "5da5d8a3-009e-4d8a-977e-6ebc73ba2682",
        name: "Not of This World",
        companion: KindredCompanionType::Instant,
        subtype: "Eldrazi",
        legendary: false,
        cluster: KindredBlockerCluster::SingletonRuntimeGap,
        issue_summary: "target domain outside admitted independent object groups",
    },
];

// ---------------------------------------------------------------------------
// Complete registry of all 30 `World` cards (all `World Enchantment`)
// ---------------------------------------------------------------------------

pub const WORLD_CARD_SPECS: &[WorldCardSpec] = &[
    // 5 lowered
    WorldCardSpec { oracle_id: "ff01b408-6d17-40a3-9efd-a1b341ec1307", name: "Concordant Crossroads", status: CardStatus::Lowered, blocker_cluster: None, issue_summary: None },
    WorldCardSpec { oracle_id: "6dcc62f8-2fd9-473b-9e6a-2dd7e610f855", name: "Field of Dreams", status: CardStatus::Lowered, blocker_cluster: None, issue_summary: None },
    WorldCardSpec { oracle_id: "8ddf93fe-980b-4dc4-b56f-6a2ee50100a6", name: "Gravity Sphere", status: CardStatus::Lowered, blocker_cluster: None, issue_summary: None },
    WorldCardSpec { oracle_id: "30e99293-3212-4e3f-b543-b1c7c416575d", name: "Living Plane", status: CardStatus::Lowered, blocker_cluster: None, issue_summary: None },
    WorldCardSpec { oracle_id: "06eb8b90-aad8-41c1-bbc5-85ded2fe76bc", name: "Mystic Decree", status: CardStatus::Lowered, blocker_cluster: None, issue_summary: None },
    // 6 blocked_native
    WorldCardSpec {
        oracle_id: "a1034a02-36cf-4586-a001-9dc3fb76e904",
        name: "Caverns of Despair",
        status: CardStatus::BlockedNative,
        blocker_cluster: Some(WorldBlockerCluster::CombatDeclarationRestriction),
        issue_summary: Some("unsupported source-bound combat declaration restriction"),
    },
    WorldCardSpec {
        oracle_id: "ed01d5d7-8f34-47b3-9ca8-d82c242d38b4",
        name: "Chaosphere",
        status: CardStatus::BlockedNative,
        blocker_cluster: Some(WorldBlockerCluster::CompletedCharacteristicsRecipient),
        issue_summary: Some("live continuous recipients cannot depend on completed characteristics"),
    },
    WorldCardSpec {
        oracle_id: "a9b9e798-debc-4f2c-9770-e16f670082f7",
        name: "Koskun Falls",
        status: CardStatus::BlockedNative,
        blocker_cluster: Some(WorldBlockerCluster::OptionalPaymentSourceField),
        issue_summary: Some("offer_optional_payment has unsupported field `source`"),
    },
    WorldCardSpec {
        oracle_id: "251ff4e4-3be4-424e-8dd7-eb4ede7b415c",
        name: "Revelation",
        status: CardStatus::BlockedNative,
        blocker_cluster: Some(WorldBlockerCluster::HandVisibilityPermission),
        issue_summary: Some("unsupported ability envelope for event \"action.permission\""),
    },
    WorldCardSpec {
        oracle_id: "7a06483b-e71c-4d11-86ea-3b48e2a9cdaf",
        name: "Serra Aviary",
        status: CardStatus::BlockedNative,
        blocker_cluster: Some(WorldBlockerCluster::CompletedCharacteristicsRecipient),
        issue_summary: Some("live continuous recipients cannot depend on completed characteristics"),
    },
    WorldCardSpec {
        oracle_id: "868f4ab2-a846-4ad0-8720-95fd234dd36b",
        name: "Storm World",
        status: CardStatus::BlockedNative,
        blocker_cluster: Some(WorldBlockerCluster::TargetedDamageSlotBinding),
        issue_summary: Some("targeted damage requires `$target.0` and one target slot"),
    },
    // 19 blocked_upstream
    WorldCardSpec { oracle_id: "69c8ec4d-d720-4607-abce-9d241ad3b00a", name: "Alberix, the Trade Planet", status: CardStatus::BlockedUpstream, blocker_cluster: None, issue_summary: Some("4 uncompiled upstream residuals") },
    WorldCardSpec { oracle_id: "acb3e93c-a1d3-458f-b8c3-c426cd359fa4", name: "Arboria", status: CardStatus::BlockedUpstream, blocker_cluster: None, issue_summary: Some("1 uncompiled upstream residual") },
    WorldCardSpec { oracle_id: "7fca65b8-01fe-4858-97c6-f97ae82cd801", name: "Bazaar of Wonders", status: CardStatus::BlockedUpstream, blocker_cluster: None, issue_summary: Some("1 uncompiled upstream residual") },
    WorldCardSpec { oracle_id: "b3488947-7142-4e6c-9c92-2728469b3ad9", name: "Elkin Lair", status: CardStatus::BlockedUpstream, blocker_cluster: None, issue_summary: Some("1 uncompiled upstream residual") },
    WorldCardSpec { oracle_id: "e13edf92-cdba-4c24-b81b-088b1554fde6", name: "Eye of Singularity", status: CardStatus::BlockedUpstream, blocker_cluster: None, issue_summary: Some("2 uncompiled upstream residuals") },
    WorldCardSpec { oracle_id: "b9e61e68-9dc8-4295-95dc-dd66a0907c8c", name: "Forsaken Wastes", status: CardStatus::BlockedUpstream, blocker_cluster: None, issue_summary: Some("1 uncompiled upstream residual") },
    WorldCardSpec { oracle_id: "3da9fecc-064a-44e6-b88e-4b10194e367e", name: "Hall of Gemstone", status: CardStatus::BlockedUpstream, blocker_cluster: None, issue_summary: Some("1 uncompiled upstream residual") },
    WorldCardSpec { oracle_id: "6a0da9f3-cb06-42b1-ae73-b142c0eedaff", name: "In the Eye of Chaos", status: CardStatus::BlockedUpstream, blocker_cluster: None, issue_summary: Some("1 uncompiled upstream residual") },
    WorldCardSpec { oracle_id: "82d58f2d-66a4-4154-9826-01ca8e8d32d0", name: "Land's Edge", status: CardStatus::BlockedUpstream, blocker_cluster: None, issue_summary: Some("1 uncompiled upstream residual") },
    WorldCardSpec { oracle_id: "f796b090-bec1-4486-ae78-56ce72cf66c1", name: "Mana Abundance", status: CardStatus::BlockedUpstream, blocker_cluster: None, issue_summary: Some("1 uncompiled upstream residual") },
    WorldCardSpec { oracle_id: "53bab610-1d27-4897-a4ad-cfecca82b811", name: "Nether Void", status: CardStatus::BlockedUpstream, blocker_cluster: None, issue_summary: Some("1 uncompiled upstream residual") },
    WorldCardSpec { oracle_id: "cb75aca6-dfc7-460d-b90c-80b7988f39a8", name: "Null Chamber", status: CardStatus::BlockedUpstream, blocker_cluster: None, issue_summary: Some("2 uncompiled upstream residuals") },
    WorldCardSpec { oracle_id: "b8cdf79f-b247-4346-8122-9a2d7d23b3c3", name: "Pillar Tombs of Aku", status: CardStatus::BlockedUpstream, blocker_cluster: None, issue_summary: Some("1 uncompiled upstream residual") },
    WorldCardSpec { oracle_id: "dc8a9f48-bf08-4bc4-8e24-1fe409827967", name: "Problematic Volcano", status: CardStatus::BlockedUpstream, blocker_cluster: None, issue_summary: Some("2 uncompiled upstream residuals") },
    WorldCardSpec { oracle_id: "9851d934-2e07-49c8-b08b-15f96d0f3f0c", name: "Teferi's Realm", status: CardStatus::BlockedUpstream, blocker_cluster: None, issue_summary: Some("1 uncompiled upstream residual") },
    WorldCardSpec { oracle_id: "a02a7816-c967-4503-bb08-f8db44915250", name: "The Abyss", status: CardStatus::BlockedUpstream, blocker_cluster: None, issue_summary: Some("1 uncompiled upstream residual") },
    WorldCardSpec { oracle_id: "9aaf1149-eccb-434a-a1a7-14b93fa50141", name: "Tombstone Stairwell", status: CardStatus::BlockedUpstream, blocker_cluster: None, issue_summary: Some("2 uncompiled upstream residuals") },
    WorldCardSpec { oracle_id: "61a9c81b-654d-422a-948a-0547ea2f0a0d", name: "Welcome to Australia", status: CardStatus::BlockedUpstream, blocker_cluster: None, issue_summary: Some("2 uncompiled upstream residuals") },
    WorldCardSpec { oracle_id: "e4f73802-b639-47ab-a6c6-f761afa4e00e", name: "Winter's Night", status: CardStatus::BlockedUpstream, blocker_cluster: None, issue_summary: Some("1 uncompiled upstream residual") },
];

// ---------------------------------------------------------------------------
// Strict validators (CR 205.3m, CR 308, CR 205.4f, CR 704.5k)
// ---------------------------------------------------------------------------

/// Validate a `Kindred` (or legacy `Tribal`) card type line under schema-v6 gating.
///
/// Enforces CR 308.1: `Kindred` must be paired with exactly one admitted companion
/// card type (`Artifact`, `Enchantment`, `Instant`, or `Sorcery`). Bare `Kindred`
/// and `Kindred Creature` are rejected.
pub fn validate_kindred_type_line(
    raw_supertypes: &[String],
    raw_card_types: &[String],
    raw_subtypes: &[String],
    schema_version: u16,
) -> LoweringResult<KindredFaceSpec> {
    if schema_version < MIN_KINDRED_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "Kindred card type requires schema_version >= {MIN_KINDRED_SCHEMA_VERSION} (got {schema_version})"
        )));
    }

    let mut has_kindred = false;
    let mut legacy_tribal_alias = false;
    let mut companion: Option<KindredCompanionType> = None;

    for raw in raw_card_types {
        let lower = raw.trim().to_ascii_lowercase();
        if is_kindred_type_name(&lower) {
            if has_kindred {
                return Err(LoweringError::native(
                    "duplicate Kindred/Tribal card type on face".to_string(),
                ));
            }
            has_kindred = true;
            if lower == "tribal" {
                legacy_tribal_alias = true;
            }
            continue;
        }
        let parsed = match lower.as_str() {
            "artifact" => KindredCompanionType::Artifact,
            "enchantment" => KindredCompanionType::Enchantment,
            "instant" => KindredCompanionType::Instant,
            "sorcery" => KindredCompanionType::Sorcery,
            other => {
                return Err(LoweringError::native(format!(
                    "unsupported Kindred companion card type `{other}`"
                )));
            }
        };
        if companion.replace(parsed).is_some() {
            return Err(LoweringError::native(
                "Kindred face must pair with exactly one companion card type".to_string(),
            ));
        }
    }

    if !has_kindred {
        return Err(LoweringError::native(
            "expected Kindred or Tribal card type".to_string(),
        ));
    }

    let companion = companion.ok_or_else(|| {
        LoweringError::native("bare Kindred without a companion card type is invalid (CR 308.1)".to_string())
    })?;

    let mut legendary = false;
    for raw in raw_supertypes {
        match raw.trim().to_ascii_lowercase().as_str() {
            "legendary" => legendary = true,
            other => {
                return Err(LoweringError::native(format!(
                    "unsupported supertype `{other}` on Kindred face"
                )));
            }
        }
    }

    let subtypes: Vec<String> = raw_subtypes
        .iter()
        .map(|s| s.trim().to_string())
        .filter(|s| !s.is_empty())
        .collect();

    Ok(KindredFaceSpec {
        schema_version,
        companion,
        legendary,
        subtypes,
        legacy_tribal_alias,
    })
}

/// Validate a `World` supertype face (CR 205.4f / CR 704.5k).
///
/// Only permanent types may carry the `World` supertype in practice (all 30 corpus
/// cards are `World Enchantment`). Non-permanent `World` faces are rejected fail-closed.
pub fn validate_world_supertype_line(
    raw_supertypes: &[String],
    card_types: &[CardType],
    schema_version: u16,
) -> LoweringResult<WorldFaceSpec> {
    if schema_version == 0 {
        return Err(LoweringError::native(
            "World supertype validation requires schema_version >= 1".to_string(),
        ));
    }

    let has_world = raw_supertypes
        .iter()
        .any(|s| s.trim().eq_ignore_ascii_case("world"));
    if !has_world {
        return Err(LoweringError::native(
            "expected World supertype on face".to_string(),
        ));
    }
    if card_types.is_empty() {
        return Err(LoweringError::native(
            "World face must declare at least one card type".to_string(),
        ));
    }
    if card_types
        .iter()
        .any(|ct| matches!(ct, CardType::Instant | CardType::Sorcery))
    {
        return Err(LoweringError::native(
            "World supertype cannot appear on Instant or Sorcery faces".to_string(),
        ));
    }

    Ok(WorldFaceSpec {
        schema_version,
        card_types: card_types.to_vec(),
        world_rule_applies: true,
    })
}

/// Look up a `blocked_native` Kindred card spec by `oracle_id`.
pub fn lookup_kindred_blocked_spec(oracle_id: &str) -> Option<&'static KindredBlockedCardSpec> {
    KINDRED_BLOCKED_NATIVE_SPECS
        .iter()
        .find(|spec| spec.oracle_id == oracle_id)
}

/// Look up a corpus `World` card spec by `oracle_id`.
pub fn lookup_world_spec(oracle_id: &str) -> Option<&'static WorldCardSpec> {
    WORLD_CARD_SPECS
        .iter()
        .find(|spec| spec.oracle_id == oracle_id)
}

/// Count how many `kindred_blocked_native` specs belong to `cluster`.
pub fn count_kindred_cluster(cluster: KindredBlockerCluster) -> usize {
    KINDRED_BLOCKED_NATIVE_SPECS
        .iter()
        .filter(|spec| spec.cluster == cluster)
        .count()
}

// ---------------------------------------------------------------------------
// Focused unit tests (5 tests)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeSet;

    #[test]
    fn kindred_blocked_native_registry_matches_corpus_counts_and_has_unique_ids() {
        assert_eq!(KINDRED_BLOCKED_NATIVE_SPECS.len(), KINDRED_BLOCKED_NATIVE_CORPUS);
        assert_eq!(
            KINDRED_LOWERED_CORPUS + KINDRED_BLOCKED_UPSTREAM_CORPUS + KINDRED_BLOCKED_NATIVE_CORPUS,
            KINDRED_TOTAL_CORPUS
        );
        let ids: BTreeSet<&str> = KINDRED_BLOCKED_NATIVE_SPECS
            .iter()
            .map(|s| s.oracle_id)
            .collect();
        assert_eq!(ids.len(), KINDRED_BLOCKED_NATIVE_CORPUS);

        assert_eq!(count_kindred_cluster(KindredBlockerCluster::ResolveSourceCharacteristics), 6);
        assert_eq!(count_kindred_cluster(KindredBlockerCluster::EntryAttachmentVersionEquipment), 4);
        assert_eq!(count_kindred_cluster(KindredBlockerCluster::DynamicPowerOrTargetSchema), 4);
        assert_eq!(count_kindred_cluster(KindredBlockerCluster::ModalCommandCard), 5);
        assert_eq!(count_kindred_cluster(KindredBlockerCluster::SpellSideActivatedAbility), 2);
        assert_eq!(count_kindred_cluster(KindredBlockerCluster::ApnapChooseCards), 2);
        assert_eq!(count_kindred_cluster(KindredBlockerCluster::AuraOrChangelingStaticForm), 3);
        assert_eq!(count_kindred_cluster(KindredBlockerCluster::AlternativeCostOrKeywordActivation), 2);
        assert_eq!(count_kindred_cluster(KindredBlockerCluster::TriggerEnvelopeGap), 4);
        assert_eq!(count_kindred_cluster(KindredBlockerCluster::SingletonRuntimeGap), 5);
    }

    #[test]
    fn world_registry_matches_all_30_corpus_cards_and_statuses() {
        assert_eq!(WORLD_CARD_SPECS.len(), WORLD_TOTAL_CORPUS);
        assert_eq!(
            WORLD_LOWERED_CORPUS + WORLD_BLOCKED_UPSTREAM_CORPUS + WORLD_BLOCKED_NATIVE_CORPUS,
            WORLD_TOTAL_CORPUS
        );
        let ids: BTreeSet<&str> = WORLD_CARD_SPECS.iter().map(|s| s.oracle_id).collect();
        assert_eq!(ids.len(), WORLD_TOTAL_CORPUS);

        let lowered = WORLD_CARD_SPECS
            .iter()
            .filter(|s| s.status == CardStatus::Lowered)
            .count();
        let blocked_native = WORLD_CARD_SPECS
            .iter()
            .filter(|s| s.status == CardStatus::BlockedNative)
            .count();
        let blocked_upstream = WORLD_CARD_SPECS
            .iter()
            .filter(|s| s.status == CardStatus::BlockedUpstream)
            .count();
        assert_eq!(lowered, WORLD_LOWERED_CORPUS);
        assert_eq!(blocked_native, WORLD_BLOCKED_NATIVE_CORPUS);
        assert_eq!(blocked_upstream, WORLD_BLOCKED_UPSTREAM_CORPUS);

        assert_eq!(
            lookup_world_spec("a1034a02-36cf-4586-a001-9dc3fb76e904").unwrap().name,
            "Caverns of Despair"
        );
        assert!(
            WORLD_CARD_SPECS
                .iter()
                .filter(|s| s.status == CardStatus::BlockedNative)
                .all(|s| s.blocker_cluster.is_some())
        );
    }

    #[test]
    fn validate_kindred_type_line_gates_v6_and_accepts_tribal_alias() {
        let s = |v: &str| v.to_string();

        // v5 rejected fail-closed
        assert!(validate_kindred_type_line(&[], &[s("Kindred"), s("Instant")], &[s("Goblin")], 5).is_err());

        // v6 Kindred Instant — Shapeshifter
        let spec = validate_kindred_type_line(&[], &[s("Kindred"), s("Instant")], &[s("Shapeshifter")], 6)
            .expect("valid v6 Kindred Instant");
        assert_eq!(spec.companion, KindredCompanionType::Instant);
        assert!(spec.companion.is_spell_type());
        assert!(!spec.legacy_tribal_alias);
        assert_eq!(spec.subtypes, vec!["Shapeshifter"]);

        // Legacy Tribal alias normalizes cleanly
        let tribal = validate_kindred_type_line(&[s("Legendary")], &[s("Tribal"), s("Artifact")], &[s("Eldrazi")], 6)
            .expect("valid v6 Tribal Artifact");
        assert_eq!(tribal.companion, KindredCompanionType::Artifact);
        assert!(tribal.companion.is_permanent_type());
        assert!(tribal.legendary);
        assert!(tribal.legacy_tribal_alias);
    }

    #[test]
    fn validate_kindred_type_line_rejects_bare_and_creature_pairings() {
        let s = |v: &str| v.to_string();
        assert!(validate_kindred_type_line(&[], &[s("Kindred")], &[], 6).is_err());
        assert!(validate_kindred_type_line(&[], &[s("Kindred"), s("Creature")], &[s("Elf")], 6).is_err());
        assert!(
            validate_kindred_type_line(&[], &[s("Kindred"), s("Artifact"), s("Enchantment")], &[], 6).is_err()
        );
        assert!(validate_kindred_type_line(&[], &[s("Kindred"), s("Kindred"), s("Sorcery")], &[], 6).is_err());
    }

    #[test]
    fn validate_world_supertype_line_enforces_permanent_only_and_world_flag() {
        let s = |v: &str| v.to_string();
        let ok = validate_world_supertype_line(&[s("World")], &[CardType::Enchantment], 2)
            .expect("World Enchantment valid");
        assert!(ok.world_rule_applies);
        assert_eq!(ok.card_types, vec![CardType::Enchantment]);

        assert!(validate_world_supertype_line(&[], &[CardType::Enchantment], 2).is_err());
        assert!(validate_world_supertype_line(&[s("World")], &[], 2).is_err());
        assert!(validate_world_supertype_line(&[s("World")], &[CardType::Instant], 2).is_err());
        assert!(validate_world_supertype_line(&[s("World")], &[CardType::Sorcery], 2).is_err());
        assert!(validate_world_supertype_line(&[s("World")], &[CardType::Enchantment], 0).is_err());
    }
}
