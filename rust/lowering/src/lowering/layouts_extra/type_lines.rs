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
//! //    - Reuse `crate::lowering::layouts_extra::type_lines::validate_kindred_type_line` and
//! //      `crate::lowering::layouts_extra::type_lines::validate_world_supertype_line` alongside the existing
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
//! //    - `sba/pass.rs:172,282`: CR 704.5k `_np_rules_native::state_based::world_rule_removals`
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

//! // 6. `phase6_wave6_mega_3_final\full\results.jsonl` delta vs `np_project_v6_wave7_final`:
//! //    - Kindred (of the 37 wave7 `blocked_native` specs): **9 lowered**, **28 blocked_native**
//! //      (26 `solo_native`, 2 `shared_native`).
//! //      Newly lowered (9): *Eldritch Immunity*, *Fodder Launch*, *Eldrazi Conscription*,
//! //        *Bound in Silence*, *Crib Swap*, *Prowess of the Fair*, *Militia's Pride*,
//! //        *Firdoch Core*, *Echoes of Eternity*.
//! //      Exact remaining 28 `kindred_blocked_native` blockers by count:
//! //        - 5: `source modifier requires string \`card\` binding`
//! //             (*Blades of Velis Vel*, *Ego Erasure*, *Nameless Inversion*,
//! //              *Shields of Velis Vel*, *Wings of Velis Vel*)
//! //        - 5: `unexpected instruction fields: ... entry_attachment_version` on `attach`
//! //             (*Cloak and Dagger*, *Diviner's Wand*, *Obsidian Battle-Axe*,
//! //              *Thornbite Staff*, *Veteran's Armaments*)
//! //        - 2: `spell-side activated ability has no admitted source scope`
//! //             (*Skittering Invasion*, *Summon the School*)
//! //        - 2: `selection modifier does not accept targets`
//! //             (*Sygg's Command*, *Trystan's Command*)
//! //        - 1: `source modifier has unsupported \`card\` binding \`$event.permanent_object\``
//! //             (*Altar of the Goyf*)
//! //        - 1: `power must be a string` (*Formless Genesis*)
//! //        - 1: `damage_fixed_set \`permanents\` group (controller_relation=target_player, target_controller=Some("$target.0"))`
//! //             (*Ashling's Command*)
//! //        - 1: `controller create_token does not accept targets` (*Brigid's Command*)
//! //        - 1: `unsupported target schema field \`announced_mana_value_limit\`` (*Kozilek's Command*)
//! //        - 1: `choose_cards_apnap has unsupported field \`all_colored_permanent_sacrifice\`` (*All Is Dust*)
//! //        - 1: `unsupported attached type operation (subtypes, set_types)` (*Lignify*)
//! //        - 1: `Alternative cast cost condition Some("prowl") is outside AlternativeCastCondition` (*Thieves' Fortune*)
//! //        - 1: `only fixed ordinary Cycling from the payer's hand is supported` (*Hunting Triad*)
//! //        - 1: `unsupported permanent.enter trigger envelope (active_zone="graveyard")` (*Reach of Branches*; 14 corpus cards)
//! //        - 1: `unsupported spell.cast trigger envelope (active_zone="battlefield")` (*Eyes of the Wisent*; 58 corpus cards)
//! //        - 1: `unrepresented counter kind \`hoofprint\`` (*Hoofprints of the Stag*)
//! //        - 1: `public condition \`controller_more_life_than_opponent\` ... lacks runtime variant` (*Feudkiller's Verdict*)
//! //        - 1: `w8_target_predicates: missing runtime TargetRequirement variant for stack predicate StackTargetsControlledPermanentV1` (*Not of This World*)
//! //    - World (30 total): **8 lowered**, **19 blocked_upstream**, **3 blocked_native**
//! //      Newly lowered (3): *Chaosphere*, *Koskun Falls*, *Serra Aviary*.
//! //      Remaining `blocked_native` (3): *Caverns of Despair*, *Revelation*, *Storm World*.
//! //    - Cross-corpus `corpus_enriched_jsonl` audit:
//! //      - `ability.static.trigger-participation.v2`: 28/28 instances covered by `lower_trigger_participation_v2_handler` (0 blocked on this handler).
//! //      - `choose_cards_apnap`: 6 remaining `blocked_native` cards are all non-lossless (`$targets`, `$context.controller` on `creature.enter`, `$target_group.*`, `damage_dealer_controller_information` v2).
//! //      - `permanent.enter@graveyard` (14 blocked_native) & `spell.cast@battlefield` (58 blocked_native):
//! //        lossless `types_any`, `min_mana_value`, `nontoken_only`, and `active_player_opponent` clauses added to `lower_kindred_trigger_envelope`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::Value;

use _np_rules_native::game::artifacts::{
    CardType, RecipientRef, TriggerMultiplierFaction, TriggerMultiplierPredicateV2,
    TriggerMultiplierRuleV2,
};
use _np_rules_native::game::events::{SourceRoster, SubjectRelation, ZoneTiming};

use crate::lowering::context::{CardStatus, LoweringError, LoweringResult, is_kindred_type_name};

// ---------------------------------------------------------------------------
// Constants (exact corpus counts from wave7_final + corpus_enriched_jsonl)
// ---------------------------------------------------------------------------

pub(crate) const MIN_KINDRED_SCHEMA_VERSION: u16 = 6;

pub(crate) const KINDRED_TOTAL_CORPUS: usize = 82;
pub(crate) const KINDRED_LOWERED_CORPUS: usize = 20;
pub(crate) const KINDRED_BLOCKED_UPSTREAM_CORPUS: usize = 25;
pub(crate) const KINDRED_BLOCKED_NATIVE_CORPUS: usize = 37;

pub(crate) const WORLD_TOTAL_CORPUS: usize = 30;
pub(crate) const WORLD_LOWERED_CORPUS: usize = 5;
pub(crate) const WORLD_BLOCKED_UPSTREAM_CORPUS: usize = 19;
pub(crate) const WORLD_BLOCKED_NATIVE_CORPUS: usize = 6;

// `phase6_wave6_mega_3_final\full\results.jsonl` progression constants.
pub(crate) const KINDRED_MEGA3_LOWERED_FROM_BLOCKED: usize = 9;
pub(crate) const KINDRED_MEGA3_BLOCKED_NATIVE_CORPUS: usize = 28;
pub(crate) const WORLD_MEGA3_LOWERED_CORPUS: usize = 8;
pub(crate) const WORLD_MEGA3_BLOCKED_UPSTREAM_CORPUS: usize = 19;
pub(crate) const WORLD_MEGA3_BLOCKED_NATIVE_CORPUS: usize = 3;

/// Exact remaining `kindred_blocked_native` blocker counts in
/// `phase6_wave6_mega_3_final\full\results.jsonl` (sum == 28).
pub(crate) const KINDRED_MEGA3_REMAINING_BLOCKERS: &[(&str, usize)] = &[
    ("source modifier requires string `card` binding", 5),
    ("unexpected instruction field `entry_attachment_version` on `attach`", 5),
    ("spell-side activated ability has no admitted source scope", 2),
    ("selection modifier does not accept targets", 2),
    ("source modifier has unsupported `card` binding `$event.permanent_object`", 1),
    ("power must be a string", 1),
    ("damage_fixed_set `permanents` target_player controller relation", 1),
    ("controller create_token does not accept targets", 1),
    ("unsupported target schema field `announced_mana_value_limit`", 1),
    ("choose_cards_apnap unsupported field `all_colored_permanent_sacrifice`", 1),
    ("unsupported attached type operation (subtypes, set_types)", 1),
    ("Alternative cast cost condition Some(\"prowl\") outside AlternativeCastCondition", 1),
    ("only fixed ordinary Cycling from the payer's hand is supported", 1),
    ("unsupported permanent.enter trigger envelope (active_zone=\"graveyard\")", 1),
    ("unsupported spell.cast trigger envelope (active_zone=\"battlefield\")", 1),
    ("unrepresented counter kind `hoofprint`", 1),
    ("public condition `controller_more_life_than_opponent` lacks runtime variant", 1),
    ("missing runtime TargetRequirement for StackTargetsControlledPermanentV1", 1),
];

/// Oracle IDs of the 9 wave7 `kindred_blocked_native` specs lowered in `phase6_wave6_mega_3_final`.
pub(crate) const KINDRED_MEGA3_NEWLY_LOWERED_IDS: &[&str] = &[
    "7dce1e8c-5cfd-4626-9f23-7bb3f1b10c1e", // Eldritch Immunity
    "bec0127a-ab3c-4923-93c2-c43ba8998091", // Fodder Launch
    "3635e4e5-e655-45f4-a444-39756f55129a", // Eldrazi Conscription
    "b8cee34a-710d-4c09-b475-0e4754eccd66", // Bound in Silence
    "2987c385-011a-4032-a516-a46d1e9dc9e8", // Crib Swap
    "31324235-8a2b-4ce4-b0d4-6d947489b930", // Prowess of the Fair
    "d311154b-4742-49e5-9b65-4de2d3e0d50b", // Militia's Pride
    "126c75c0-414b-4e55-8747-2b5566ce716f", // Firdoch Core
    "23a79523-4be0-4d17-80aa-5ea024cb3463", // Echoes of Eternity
];

// ---------------------------------------------------------------------------
// Typed specifications for Kindred (CR 205.3m / CR 308) & World (CR 205.4f / 704.5k)
// ---------------------------------------------------------------------------

/// Companion card type paired with `CardType::Kindred` (CR 308.1: Kindred always
/// appears alongside another card type; bare `Kindred` is invalid).
#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub(crate) enum KindredCompanionType {
    Artifact,
    Enchantment,
    Instant,
    Sorcery,
}

impl KindredCompanionType {
    pub(crate) fn as_card_type(self) -> CardType {
        match self {
            Self::Artifact => CardType::Artifact,
            Self::Enchantment => CardType::Enchantment,
            Self::Instant => CardType::Instant,
            Self::Sorcery => CardType::Sorcery,
        }
    }

    pub(crate) fn from_card_type(card_type: CardType) -> Option<Self> {
        match card_type {
            CardType::Artifact => Some(Self::Artifact),
            CardType::Enchantment => Some(Self::Enchantment),
            CardType::Instant => Some(Self::Instant),
            CardType::Sorcery => Some(Self::Sorcery),
            _ => None,
        }
    }

    pub(crate) fn is_spell_type(self) -> bool {
        matches!(self, Self::Instant | Self::Sorcery)
    }

    pub(crate) fn is_permanent_type(self) -> bool {
        matches!(self, Self::Artifact | Self::Enchantment)
    }
}

/// Blocker cluster taxonomy partitioning all 37 `kindred_blocked_native` cards.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub(crate) enum KindredBlockerCluster {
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
pub(crate) enum WorldBlockerCluster {
    CombatDeclarationRestriction,
    CompletedCharacteristicsRecipient,
    OptionalPaymentSourceField,
    HandVisibilityPermission,
    TargetedDamageSlotBinding,
}

/// Static catalog entry for a `blocked_native` Kindred card.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct KindredBlockedCardSpec {
    pub(crate) oracle_id: &'static str,
    pub(crate) name: &'static str,
    pub(crate) companion: KindredCompanionType,
    pub(crate) subtype: &'static str,
    pub(crate) legendary: bool,
    pub(crate) cluster: KindredBlockerCluster,
    pub(crate) issue_summary: &'static str,
}

/// Static catalog entry for a corpus `World` card (all 30 are `World Enchantment`).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct WorldCardSpec {
    pub(crate) oracle_id: &'static str,
    pub(crate) name: &'static str,
    pub(crate) status: CardStatus,
    pub(crate) blocker_cluster: Option<WorldBlockerCluster>,
    pub(crate) issue_summary: Option<&'static str>,
}

/// Validated typed header for a `Kindred` card face (CR 205.3m / CR 308).
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub(crate) struct KindredFaceSpec {
    pub(crate) schema_version: u16,
    pub(crate) companion: KindredCompanionType,
    pub(crate) legendary: bool,
    pub(crate) subtypes: Vec<String>,
    pub(crate) legacy_tribal_alias: bool,
}

/// Validated typed header for a `World` card face (CR 205.4f / CR 704.5k).
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub(crate) struct WorldFaceSpec {
    pub(crate) schema_version: u16,
    pub(crate) card_types: Vec<CardType>,
    pub(crate) world_rule_applies: bool,
}

// ---------------------------------------------------------------------------
// Complete registry of all 37 `kindred_blocked_native` cards
// ---------------------------------------------------------------------------

pub(crate) const KINDRED_BLOCKED_NATIVE_SPECS: &[KindredBlockedCardSpec] = &[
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

pub(crate) const WORLD_CARD_SPECS: &[WorldCardSpec] = &[
    // 5 lowered
    WorldCardSpec {
        oracle_id: "ff01b408-6d17-40a3-9efd-a1b341ec1307",
        name: "Concordant Crossroads",
        status: CardStatus::Lowered,
        blocker_cluster: None,
        issue_summary: None,
    },
    WorldCardSpec {
        oracle_id: "6dcc62f8-2fd9-473b-9e6a-2dd7e610f855",
        name: "Field of Dreams",
        status: CardStatus::Lowered,
        blocker_cluster: None,
        issue_summary: None,
    },
    WorldCardSpec {
        oracle_id: "8ddf93fe-980b-4dc4-b56f-6a2ee50100a6",
        name: "Gravity Sphere",
        status: CardStatus::Lowered,
        blocker_cluster: None,
        issue_summary: None,
    },
    WorldCardSpec {
        oracle_id: "30e99293-3212-4e3f-b543-b1c7c416575d",
        name: "Living Plane",
        status: CardStatus::Lowered,
        blocker_cluster: None,
        issue_summary: None,
    },
    WorldCardSpec {
        oracle_id: "06eb8b90-aad8-41c1-bbc5-85ded2fe76bc",
        name: "Mystic Decree",
        status: CardStatus::Lowered,
        blocker_cluster: None,
        issue_summary: None,
    },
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
        issue_summary: Some(
            "live continuous recipients cannot depend on completed characteristics",
        ),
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
        issue_summary: Some(
            "live continuous recipients cannot depend on completed characteristics",
        ),
    },
    WorldCardSpec {
        oracle_id: "868f4ab2-a846-4ad0-8720-95fd234dd36b",
        name: "Storm World",
        status: CardStatus::BlockedNative,
        blocker_cluster: Some(WorldBlockerCluster::TargetedDamageSlotBinding),
        issue_summary: Some("targeted damage requires `$target.0` and one target slot"),
    },
    // 19 blocked_upstream
    WorldCardSpec {
        oracle_id: "69c8ec4d-d720-4607-abce-9d241ad3b00a",
        name: "Alberix, the Trade Planet",
        status: CardStatus::BlockedUpstream,
        blocker_cluster: None,
        issue_summary: Some("4 uncompiled upstream residuals"),
    },
    WorldCardSpec {
        oracle_id: "acb3e93c-a1d3-458f-b8c3-c426cd359fa4",
        name: "Arboria",
        status: CardStatus::BlockedUpstream,
        blocker_cluster: None,
        issue_summary: Some("1 uncompiled upstream residual"),
    },
    WorldCardSpec {
        oracle_id: "7fca65b8-01fe-4858-97c6-f97ae82cd801",
        name: "Bazaar of Wonders",
        status: CardStatus::BlockedUpstream,
        blocker_cluster: None,
        issue_summary: Some("1 uncompiled upstream residual"),
    },
    WorldCardSpec {
        oracle_id: "b3488947-7142-4e6c-9c92-2728469b3ad9",
        name: "Elkin Lair",
        status: CardStatus::BlockedUpstream,
        blocker_cluster: None,
        issue_summary: Some("1 uncompiled upstream residual"),
    },
    WorldCardSpec {
        oracle_id: "e13edf92-cdba-4c24-b81b-088b1554fde6",
        name: "Eye of Singularity",
        status: CardStatus::BlockedUpstream,
        blocker_cluster: None,
        issue_summary: Some("2 uncompiled upstream residuals"),
    },
    WorldCardSpec {
        oracle_id: "b9e61e68-9dc8-4295-95dc-dd66a0907c8c",
        name: "Forsaken Wastes",
        status: CardStatus::BlockedUpstream,
        blocker_cluster: None,
        issue_summary: Some("1 uncompiled upstream residual"),
    },
    WorldCardSpec {
        oracle_id: "3da9fecc-064a-44e6-b88e-4b10194e367e",
        name: "Hall of Gemstone",
        status: CardStatus::BlockedUpstream,
        blocker_cluster: None,
        issue_summary: Some("1 uncompiled upstream residual"),
    },
    WorldCardSpec {
        oracle_id: "6a0da9f3-cb06-42b1-ae73-b142c0eedaff",
        name: "In the Eye of Chaos",
        status: CardStatus::BlockedUpstream,
        blocker_cluster: None,
        issue_summary: Some("1 uncompiled upstream residual"),
    },
    WorldCardSpec {
        oracle_id: "82d58f2d-66a4-4154-9826-01ca8e8d32d0",
        name: "Land's Edge",
        status: CardStatus::BlockedUpstream,
        blocker_cluster: None,
        issue_summary: Some("1 uncompiled upstream residual"),
    },
    WorldCardSpec {
        oracle_id: "f796b090-bec1-4486-ae78-56ce72cf66c1",
        name: "Mana Abundance",
        status: CardStatus::BlockedUpstream,
        blocker_cluster: None,
        issue_summary: Some("1 uncompiled upstream residual"),
    },
    WorldCardSpec {
        oracle_id: "53bab610-1d27-4897-a4ad-cfecca82b811",
        name: "Nether Void",
        status: CardStatus::BlockedUpstream,
        blocker_cluster: None,
        issue_summary: Some("1 uncompiled upstream residual"),
    },
    WorldCardSpec {
        oracle_id: "cb75aca6-dfc7-460d-b90c-80b7988f39a8",
        name: "Null Chamber",
        status: CardStatus::BlockedUpstream,
        blocker_cluster: None,
        issue_summary: Some("2 uncompiled upstream residuals"),
    },
    WorldCardSpec {
        oracle_id: "b8cdf79f-b247-4346-8122-9a2d7d23b3c3",
        name: "Pillar Tombs of Aku",
        status: CardStatus::BlockedUpstream,
        blocker_cluster: None,
        issue_summary: Some("1 uncompiled upstream residual"),
    },
    WorldCardSpec {
        oracle_id: "dc8a9f48-bf08-4bc4-8e24-1fe409827967",
        name: "Problematic Volcano",
        status: CardStatus::BlockedUpstream,
        blocker_cluster: None,
        issue_summary: Some("2 uncompiled upstream residuals"),
    },
    WorldCardSpec {
        oracle_id: "9851d934-2e07-49c8-b08b-15f96d0f3f0c",
        name: "Teferi's Realm",
        status: CardStatus::BlockedUpstream,
        blocker_cluster: None,
        issue_summary: Some("1 uncompiled upstream residual"),
    },
    WorldCardSpec {
        oracle_id: "a02a7816-c967-4503-bb08-f8db44915250",
        name: "The Abyss",
        status: CardStatus::BlockedUpstream,
        blocker_cluster: None,
        issue_summary: Some("1 uncompiled upstream residual"),
    },
    WorldCardSpec {
        oracle_id: "9aaf1149-eccb-434a-a1a7-14b93fa50141",
        name: "Tombstone Stairwell",
        status: CardStatus::BlockedUpstream,
        blocker_cluster: None,
        issue_summary: Some("2 uncompiled upstream residuals"),
    },
    WorldCardSpec {
        oracle_id: "61a9c81b-654d-422a-948a-0547ea2f0a0d",
        name: "Welcome to Australia",
        status: CardStatus::BlockedUpstream,
        blocker_cluster: None,
        issue_summary: Some("2 uncompiled upstream residuals"),
    },
    WorldCardSpec {
        oracle_id: "e4f73802-b639-47ab-a6c6-f761afa4e00e",
        name: "Winter's Night",
        status: CardStatus::BlockedUpstream,
        blocker_cluster: None,
        issue_summary: Some("1 uncompiled upstream residual"),
    },
];

// ---------------------------------------------------------------------------
// Strict validators (CR 205.3m, CR 308, CR 205.4f, CR 704.5k)
// ---------------------------------------------------------------------------

/// Validate a `Kindred` (or legacy `Tribal`) card type line under schema-v6 gating.
///
/// Enforces CR 308.1: `Kindred` must be paired with exactly one admitted companion
/// card type (`Artifact`, `Enchantment`, `Instant`, or `Sorcery`). Bare `Kindred`
/// and `Kindred Creature` are rejected.
pub(crate) fn validate_kindred_type_line(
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
        LoweringError::native(
            "bare Kindred without a companion card type is invalid (CR 308.1)".to_string(),
        )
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
pub(crate) fn validate_world_supertype_line(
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
pub(crate) fn lookup_kindred_blocked_spec(oracle_id: &str) -> Option<&'static KindredBlockedCardSpec> {
    KINDRED_BLOCKED_NATIVE_SPECS
        .iter()
        .find(|spec| spec.oracle_id == oracle_id)
}

/// Look up a corpus `World` card spec by `oracle_id`.
pub(crate) fn lookup_world_spec(oracle_id: &str) -> Option<&'static WorldCardSpec> {
    WORLD_CARD_SPECS
        .iter()
        .find(|spec| spec.oracle_id == oracle_id)
}

/// Count how many `kindred_blocked_native` specs belong to `cluster`.
pub(crate) fn count_kindred_cluster(cluster: KindredBlockerCluster) -> usize {
    KINDRED_BLOCKED_NATIVE_SPECS
        .iter()
        .filter(|spec| spec.cluster == cluster)
        .count()
}

// ---------------------------------------------------------------------------
// Phase 6 Tier A/B audited trigger & static envelope lowerers
// ---------------------------------------------------------------------------

/// Lowered typed envelope for Phase 6 trigger shapes audited under `w8_kindred_ext`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) enum KindredTriggerEnvelope {
    /// `permanent.enter` with `active_zone == "graveyard"` (e.g., *Reach of Branches*;
    /// 14 blocked_native cards in `phase6_wave6_mega_3_final`). Maps directly to existing
    /// `SourceRoster::Graveyard` + `ZoneTiming::Enter`.
    GraveyardEnter {
        source: SourceRoster,
        transition: ZoneTiming,
        owner_relative: bool,
        subtypes_any: Vec<String>,
        types_any: Vec<String>,
        min_mana_value: Option<u32>,
        nontoken_only: bool,
    },
    /// `permanent.graveyard` with `active_zone == "battlefield"` (e.g., *Prowess of the Fair*;
    /// 34 findings in Phase 2). Maps directly to existing `SourceRoster::Battlefield` +
    /// `ZoneTiming::PutIntoGraveyard`.
    GraveyardObserver {
        source: SourceRoster,
        transition: ZoneTiming,
        subject: SubjectRelation,
        owner_matches_controller: bool,
        nontoken_only: bool,
        subtypes_any: Vec<String>,
    },
    /// `spell.cast` with `active_zone == "battlefield"` (e.g., *Eyes of the Wisent*;
    /// 58 blocked_native cards in `phase6_wave6_mega_3_final`).
    SpellCastBattlefield {
        source: SourceRoster,
        opponent_only: bool,
        controller_only: bool,
        active_player_controller: bool,
        active_player_opponent: bool,
        colors_any: Vec<String>,
        types_any: Vec<String>,
        from_zone: Option<String>,
    },
}

/// Typed parse of `choose_fixed_attacking_token_destinations` (31 findings in Phase 2,
/// e.g., *Militia's Pride*). Base token creation maps to `Operation::CreateToken { attacking: true }`;
/// interactive defending-player/planeswalker/battle destination selection requires a new engine op.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct AttackingTokenDestinationSpec {
    pub(crate) name: String,
    pub(crate) player: String,
    pub(crate) quantity: u32,
    pub(crate) tapped: bool,
    pub(crate) token_entry_version: u16,
    pub(crate) requires_destination_choice_op: bool,
}

fn parse_string_list_clause(value: &Value, field: &str) -> LoweringResult<Vec<String>> {
    let arr = value.as_array().ok_or_else(|| {
        LoweringError::native(format!("{field} contains_any value must be an array"))
    })?;
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let s = item.as_str().ok_or_else(|| {
            LoweringError::native(format!("{field} contains_any entry must be a string"))
        })?;
        let trimmed = s.trim();
        if trimmed.is_empty() {
            return Err(LoweringError::native(format!(
                "{field} contains_any entry must be non-empty"
            )));
        }
        out.push(trimmed.to_string());
    }
    if out.is_empty() {
        return Err(LoweringError::native(format!(
            "{field} contains_any list must be non-empty"
        )));
    }
    Ok(out)
}

/// Strictly lower the audited `permanent.enter@graveyard`, `permanent.graveyard@battlefield`,
/// and `spell.cast@battlefield` trigger envelopes fail-closed.
pub(crate) fn lower_kindred_trigger_envelope(
    event: &str,
    active_zone: &str,
    condition: &Value,
    schema_version: u16,
) -> LoweringResult<KindredTriggerEnvelope> {
    if schema_version < MIN_KINDRED_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "kindred trigger envelope `{event}` requires schema_version >= {MIN_KINDRED_SCHEMA_VERSION} (got {schema_version})"
        )));
    }
    if event == "permanent.graveyard" && active_zone == "exile" {
        return Err(LoweringError::native(
            "permanent.graveyard trigger in exile requires missing engine variant SourceRoster::Exile"
                .to_string(),
        ));
    }

    let clauses = condition
        .get("all")
        .and_then(Value::as_array)
        .ok_or_else(|| {
            LoweringError::native(format!(
                "{event}@{active_zone} trigger condition must be an `all` conjunction array"
            ))
        })?;
    if clauses.is_empty() {
        return Err(LoweringError::native(format!(
            "{event}@{active_zone} trigger condition `all` array must be non-empty"
        )));
    }

    match (event, active_zone) {
        ("permanent.enter", "graveyard") => {
            let mut owner_relative = false;
            let mut subtypes_any = Vec::new();
            let mut types_any = Vec::new();
            let mut min_mana_value = None;
            let mut nontoken_only = false;
            for clause in clauses {
                let field = clause.get("field").and_then(Value::as_str).unwrap_or("");
                let op = clause.get("op").and_then(Value::as_str).unwrap_or("");
                let val = clause.get("value").unwrap_or(&Value::Null);
                match (field, op, val.as_str()) {
                    ("controller", "eq", Some("$source.owner")) => owner_relative = true,
                    ("subtypes", "contains_any", _) => {
                        subtypes_any = parse_string_list_clause(val, "subtypes")?;
                    }
                    ("types", "contains_any", _) => {
                        types_any = parse_string_list_clause(val, "types")?;
                    }
                    ("mana_value", "gte", None) => {
                        let mv = val
                            .as_u64()
                            .and_then(|n| u32::try_from(n).ok())
                            .ok_or_else(|| {
                                LoweringError::native(
                                    "permanent.enter@graveyard `mana_value` gte value must be a non-negative u32"
                                        .to_string(),
                                )
                            })?;
                        if min_mana_value.replace(mv).is_some() {
                            return Err(LoweringError::native(
                                "duplicate `mana_value` gte clause in permanent.enter@graveyard"
                                    .to_string(),
                            ));
                        }
                    }
                    ("token", "eq", None) if val.as_bool() == Some(false) => {
                        nontoken_only = true;
                    }
                    _ => {
                        return Err(LoweringError::native(format!(
                            "unsupported permanent.enter@graveyard clause field=`{field}` op=`{op}`"
                        )));
                    }
                }
            }
            if !owner_relative || (subtypes_any.is_empty() && types_any.is_empty()) {
                return Err(LoweringError::native(
                    "permanent.enter@graveyard requires controller==$source.owner and a subtypes or types filter"
                        .to_string(),
                ));
            }
            Ok(KindredTriggerEnvelope::GraveyardEnter {
                source: SourceRoster::Graveyard,
                transition: ZoneTiming::Enter,
                owner_relative,
                subtypes_any,
                types_any,
                min_mana_value,
                nontoken_only,
            })
        }
        ("permanent.graveyard", "battlefield") => {
            let mut subject = SubjectRelation::Any;
            let mut owner_matches_controller = false;
            let mut nontoken_only = false;
            let mut subtypes_any = Vec::new();
            for clause in clauses {
                let field = clause.get("field").and_then(Value::as_str).unwrap_or("");
                let op = clause.get("op").and_then(Value::as_str).unwrap_or("");
                let val = clause.get("value").unwrap_or(&Value::Null);
                match (field, op, val.as_str()) {
                    ("subtypes", "contains_any", _) => {
                        subtypes_any = parse_string_list_clause(val, "subtypes")?;
                    }
                    ("owner", "eq", Some("$source.controller")) => owner_matches_controller = true,
                    ("token", "falsy", _) if val.as_bool() == Some(true) => nontoken_only = true,
                    ("card", "ne", Some("$source.ref")) => subject = SubjectRelation::Other,
                    _ => {
                        return Err(LoweringError::native(format!(
                            "unsupported permanent.graveyard@battlefield clause field=`{field}` op=`{op}`"
                        )));
                    }
                }
            }
            Ok(KindredTriggerEnvelope::GraveyardObserver {
                source: SourceRoster::Battlefield,
                transition: ZoneTiming::PutIntoGraveyard,
                subject,
                owner_matches_controller,
                nontoken_only,
                subtypes_any,
            })
        }
        ("spell.cast", "battlefield") => {
            let mut opponent_only = false;
            let mut controller_only = false;
            let mut active_player_controller = false;
            let mut active_player_opponent = false;
            let mut colors_any = Vec::new();
            let mut types_any = Vec::new();
            let mut from_zone = None;
            for clause in clauses {
                let field = clause.get("field").and_then(Value::as_str).unwrap_or("");
                let op = clause.get("op").and_then(Value::as_str).unwrap_or("");
                let val = clause.get("value").unwrap_or(&Value::Null);
                match (field, op, val.as_str()) {
                    ("controller", "ne", Some("$source.controller")) => opponent_only = true,
                    ("controller", "eq", Some("$source.controller")) => controller_only = true,
                    ("active_player", "eq", Some("$source.controller")) => {
                        active_player_controller = true;
                    }
                    ("active_player", "ne", Some("$source.controller")) => {
                        active_player_opponent = true;
                    }
                    ("colors", "contains_any", _) => {
                        colors_any = parse_string_list_clause(val, "colors")?;
                    }
                    ("types", "contains_any", _) => {
                        types_any = parse_string_list_clause(val, "types")?;
                    }
                    ("from", "eq", Some(zone)) if !zone.trim().is_empty() => {
                        from_zone = Some(zone.trim().to_string());
                    }
                    _ => {
                        return Err(LoweringError::native(format!(
                            "unsupported spell.cast@battlefield clause field=`{field}` op=`{op}`"
                        )));
                    }
                }
            }
            if opponent_only && controller_only {
                return Err(LoweringError::native(
                    "spell.cast@battlefield cannot require both opponent and controller".to_string(),
                ));
            }
            if active_player_controller && active_player_opponent {
                return Err(LoweringError::native(
                    "spell.cast@battlefield cannot require both active_player eq and ne $source.controller"
                        .to_string(),
                ));
            }
            Ok(KindredTriggerEnvelope::SpellCastBattlefield {
                source: SourceRoster::Battlefield,
                opponent_only,
                controller_only,
                active_player_controller,
                active_player_opponent,
                colors_any,
                types_any,
                from_zone,
            })
        }
        _ => Err(LoweringError::native(format!(
            "unsupported trigger envelope `{event}` (active_zone=\"{active_zone}\")"
        ))),
    }
}

/// Strictly parse `choose_fixed_attacking_token_destinations` (33 cards / 37 nodes in
/// `phase6_b5b3d_5c_clean`). No runtime `Operation::ChooseAttackingTokenDestinations` variant
/// exists yet (`Operation::ChooseMyriadTokenDestinations` is myriad-only), so this parser
/// preserves `requires_destination_choice_op: true` instead of lossily lowering to
/// `Operation::CreateToken { attacking: true }`.
///
/// Corpus coverage (37 nodes across 33 cards):
/// - `player`: `"$controller"` (36), `"$context.controller"` (1)
/// - `token_entry_version`: 1 (25), 2 (7), 3 (3), 6 (1), 8 (1)
/// - `tapped`: `true` (33), `false` (4)
/// - Remaining non-integer `quantity` gaps (3): `public_query_effect_amount` (2),
///   `controller_experience_counter_count` (1).
/// - Remaining extra-field gaps: `token_cleanup` (8), `opponent_scope` (3),
///   `other_attacker_token_result` (2), `copy_of`/`copy_exception` (1),
///   `equipped_legendary_attack_token_version`/`original_attacker` (1).
pub(crate) fn parse_attacking_token_destination_op(
    op_json: &Value,
    schema_version: u16,
) -> LoweringResult<AttackingTokenDestinationSpec> {
    if schema_version < MIN_KINDRED_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "choose_fixed_attacking_token_destinations requires schema_version >= {MIN_KINDRED_SCHEMA_VERSION} (got {schema_version})"
        )));
    }
    let op = op_json.get("op").and_then(Value::as_str).unwrap_or("");
    if op != "choose_fixed_attacking_token_destinations" {
        return Err(LoweringError::native(format!(
            "expected op `choose_fixed_attacking_token_destinations`, got `{op}`"
        )));
    }
    let name = op_json
        .get("name")
        .and_then(Value::as_str)
        .filter(|s| !s.trim().is_empty())
        .ok_or_else(|| LoweringError::native("attacking token op missing non-empty `name`"))?
        .to_string();
    let player = op_json
        .get("player")
        .and_then(Value::as_str)
        .filter(|s| matches!(*s, "$controller" | "$context.controller"))
        .ok_or_else(|| {
            LoweringError::native(
                "attacking token op requires player in [\"$controller\", \"$context.controller\"]",
            )
        })?
        .to_string();
    let quantity = op_json
        .get("quantity")
        .and_then(Value::as_u64)
        .and_then(|n| u32::try_from(n).ok())
        .filter(|n| *n > 0)
        .ok_or_else(|| {
            LoweringError::native("attacking token op requires positive integer `quantity`")
        })?;
    let tapped = op_json
        .get("tapped")
        .and_then(Value::as_bool)
        .ok_or_else(|| LoweringError::native("attacking token op requires boolean `tapped`"))?;
    let token_entry_version = op_json
        .get("token_entry_version")
        .and_then(Value::as_u64)
        .and_then(|n| u16::try_from(n).ok())
        .filter(|v| *v >= 1)
        .ok_or_else(|| {
            LoweringError::native("attacking token op requires token_entry_version >= 1")
        })?;
    if !op_json.get("characteristics").is_some_and(Value::is_object) {
        return Err(LoweringError::native(
            "attacking token op requires object `characteristics`".to_string(),
        ));
    }

    Ok(AttackingTokenDestinationSpec {
        name,
        player,
        quantity,
        tapped,
        token_entry_version,
        requires_destination_choice_op: true,
    })
}

/// Lossless `choose_cards_apnap` single-player-entry mapping verified against
/// `artifacts/recipient.rs`, `artifacts/instruction.rs::is_player_recipient`, and
/// `effects/admission.rs` (44 cards / 44 findings in `phase6_b5b3d_5c_clean`).
///
/// Maps only entries with exact existing `RecipientRef` semantics for the given event:
/// - `"$context.defending_player"` on `creature.attacks` / `creature.attacks.self`
///   -> `RecipientRef::DeclaredAttack` (21 cards; already handled in `instructions.rs`).
/// - `"$context.player"` on triggered occurrence events (`step.begin`, `spell.cast`, etc.)
///   -> `RecipientRef::ContextPlayer` (12 cards; runtime variant exists, not yet wired in `instructions.rs`).
/// - `"other_players"` -> `RecipientRef::Opponents` (3 cards / 5 findings:
///   *Rampage of the Valkyries*, *Grave Pact*, *Shattergang Brothers*; strictly lossless
///   because the admitted native Commander profile is free-for-all and both
///   `effects/bindings.rs:386-391` and `effects/batch.rs:679-687` implement
///   `RecipientRef::Opponents` as `apnap_order(state).filter(|seat| *seat != actor)`).
/// - `"$context.controller"` on `"spell.cast"` -> `RecipientRef::ContextPlayer`
///   (1 card: *Oppression*; both `effects/bindings.rs:230` and `effects/batch.rs:460`
///   bind `TriggerContext::Cast { caster, .. }` to `*caster`).
/// - `"$target.current_controller.0"` on `resolve` / `activate` with stack/permanent target
///   -> `RecipientRef::TargetController { slot: 0 }` (1 card: *Dismal Failure*; admitted in `admission.rs:2495`).
///
/// Fails closed for:
/// - `"$context.defending_player"` on `creature.becomes_blocked` (3 cards: `TriggerContext::BlockPair => None`)
/// - `"$context.controller"` on non-`spell.cast` events (e.g., *Tainted Aether* on `creature.enter`: `TriggerContext::Entry => None`)
/// - `"$context.previous_controller"` (3 cards: no `RecipientRef::ContextPreviousController`)
/// - `"$target_group.clause_0.0"` / `"$target_group.target_0.0"` (2 cards: caller lacks target-group resolution)
/// - `"$targets"` (2 cards: plural target selector)
/// - `damage_dealer_controller_information` v2 (1 card: *Phyrexian Obliterator*)
pub(crate) fn resolve_apnap_player_entry_lossless(
    entry: &Value,
    event: &str,
    schema_version: u16,
) -> LoweringResult<RecipientRef> {
    if schema_version < MIN_KINDRED_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "choose_cards_apnap player entry requires schema_version >= {MIN_KINDRED_SCHEMA_VERSION} (got {schema_version})"
        )));
    }
    match entry.as_str() {
        Some("other_players") => {
            // Admitted native Commander profile is free-for-all (`effects/batch.rs:681-686`).
            Ok(RecipientRef::Opponents)
        }
        Some("$context.defending_player")
            if matches!(event, "creature.attacks" | "creature.attacks.self" | "creature.unblocked") =>
        {
            Ok(RecipientRef::DeclaredAttack)
        }
        Some("$context.defending_player") => Err(LoweringError::native(format!(
            "choose_cards_apnap `$context.defending_player` requires an attack trigger event (got `{event}`)"
        ))),
        Some("$context.player") if !matches!(event, "resolve" | "activate") => {
            Ok(RecipientRef::ContextPlayer)
        }
        Some("$context.player") => Err(LoweringError::native(format!(
            "choose_cards_apnap `$context.player` requires a triggered occurrence context (got `{event}`)"
        ))),
        Some("$context.controller") if event == "spell.cast" => {
            // `TriggerContext::Cast { caster, .. }` binds `*caster` in `bindings.rs:230` & `batch.rs:460`.
            Ok(RecipientRef::ContextPlayer)
        }
        Some("$target.current_controller.0") => Ok(RecipientRef::TargetController { slot: 0 }),
        Some(other) => Err(LoweringError::native(format!(
            "choose_cards_apnap has unsupported player entry `{other}`"
        ))),
        None => Err(LoweringError::native(
            "choose_cards_apnap has unsupported player entry".to_string(),
        )),
    }
}

/// Lower `ability.static.trigger-participation.v2` (32 findings / 29 solo in Phase 2,
/// e.g., *Echoes of Eternity*, *Katara, the Fearless*) directly into the existing
/// `_np_rules_native::game::artifacts::TriggerMultiplierRuleV2` contract.
pub(crate) fn lower_trigger_participation_v2_handler(
    handler: &Value,
    schema_version: u16,
) -> LoweringResult<TriggerMultiplierRuleV2> {
    if schema_version < MIN_KINDRED_SCHEMA_VERSION {
        return Err(LoweringError::native(format!(
            "trigger-participation.v2 requires schema_version >= {MIN_KINDRED_SCHEMA_VERSION} (got {schema_version})"
        )));
    }
    let h_obj = handler
        .as_object()
        .ok_or_else(|| LoweringError::native("trigger-participation.v2 handler must be an object"))?;
    let expected_h_keys = ["event", "fragment", "handler_id", "schema_version"];
    if h_obj.len() != expected_h_keys.len()
        || !expected_h_keys.iter().all(|k| h_obj.contains_key(*k))
    {
        return Err(LoweringError::native(
            "trigger-participation.v2 handler requires exact keys [event, fragment, handler_id, schema_version]",
        ));
    }
    if h_obj.get("schema_version").and_then(Value::as_u64) != Some(1) {
        return Err(LoweringError::native(
            "trigger-participation.v2 requires handler.schema_version == 1".to_string(),
        ));
    }
    if h_obj.get("event").and_then(Value::as_str) != Some("continuous") {
        return Err(LoweringError::native(
            "trigger-participation.v2 requires event == \"continuous\"".to_string(),
        ));
    }
    if h_obj.get("handler_id").and_then(Value::as_str)
        != Some("ability.static.trigger-participation.v2")
    {
        return Err(LoweringError::native(
            "trigger-participation.v2 requires handler_id == \"ability.static.trigger-participation.v2\""
                .to_string(),
        ));
    }
    let fragment = h_obj
        .get("fragment")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native("trigger-participation.v2 missing `fragment` object")
        })?;
    let expected_f_keys = ["kind", "value"];
    if fragment.len() != expected_f_keys.len()
        || !expected_f_keys.iter().all(|k| fragment.contains_key(*k))
    {
        return Err(LoweringError::native(
            "trigger-participation.v2 fragment requires exact keys [kind, value]",
        ));
    }
    if fragment.get("kind").and_then(Value::as_str) != Some("trigger_multiplier") {
        return Err(LoweringError::native(
            "trigger-participation.v2 requires fragment.kind == \"trigger_multiplier\""
                .to_string(),
        ));
    }
    let value = fragment
        .get("value")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native("trigger-participation.v2 missing `fragment.value` object")
        })?;
    let has_faction = value.contains_key("required_faction");
    let valid_v_keys = if has_faction {
        const FACTION_KEYS: [&str; 5] = [
            "predicate",
            "required_faction",
            "rule",
            "schema_version",
            "subtype",
        ];
        value.len() == FACTION_KEYS.len() && FACTION_KEYS.iter().all(|k| value.contains_key(*k))
    } else {
        const BASE_KEYS: [&str; 4] = ["predicate", "rule", "schema_version", "subtype"];
        value.len() == BASE_KEYS.len() && BASE_KEYS.iter().all(|k| value.contains_key(*k))
    };
    if !valid_v_keys {
        return Err(LoweringError::native(
            "trigger-participation.v2 fragment.value has unexpected or missing keys",
        ));
    }
    if value.get("predicate").and_then(Value::as_str) != Some("typed_source_event") {
        return Err(LoweringError::native(
            "trigger-participation.v2 requires predicate == \"typed_source_event\"".to_string(),
        ));
    }
    if value.get("schema_version").and_then(Value::as_u64) != Some(2) {
        return Err(LoweringError::native(
            "trigger-participation.v2 requires fragment.value.schema_version == 2".to_string(),
        ));
    }
    let raw_rule = value
        .get("rule")
        .and_then(Value::as_str)
        .ok_or_else(|| LoweringError::native("trigger-participation.v2 missing string `rule`"))?;
    let rule = TriggerMultiplierPredicateV2::parse(raw_rule)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    let subtype = match value.get("subtype") {
        None | Some(Value::Null) => None,
        Some(Value::String(s)) => Some(s.trim().to_ascii_lowercase()),
        Some(_) => {
            return Err(LoweringError::native(
                "trigger-participation.v2 `subtype` must be a string or null".to_string(),
            ));
        }
    };
    let required_faction = match value.get("required_faction") {
        None | Some(Value::Null) => None,
        Some(Value::String(s)) if s == "Mardu" => Some(TriggerMultiplierFaction::Mardu),
        Some(other) => {
            return Err(LoweringError::native(format!(
                "unsupported trigger-participation.v2 required_faction {other}"
            )));
        }
    };
    let spec = TriggerMultiplierRuleV2 {
        rule,
        subtype,
        required_faction,
    };
    spec.validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(spec)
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
        assert_eq!(
            KINDRED_BLOCKED_NATIVE_SPECS.len(),
            KINDRED_BLOCKED_NATIVE_CORPUS
        );
        assert_eq!(
            KINDRED_LOWERED_CORPUS
                + KINDRED_BLOCKED_UPSTREAM_CORPUS
                + KINDRED_BLOCKED_NATIVE_CORPUS,
            KINDRED_TOTAL_CORPUS
        );
        let ids: BTreeSet<&str> = KINDRED_BLOCKED_NATIVE_SPECS
            .iter()
            .map(|s| s.oracle_id)
            .collect();
        assert_eq!(ids.len(), KINDRED_BLOCKED_NATIVE_CORPUS);

        assert_eq!(
            count_kindred_cluster(KindredBlockerCluster::ResolveSourceCharacteristics),
            6
        );
        assert_eq!(
            count_kindred_cluster(KindredBlockerCluster::EntryAttachmentVersionEquipment),
            4
        );
        assert_eq!(
            count_kindred_cluster(KindredBlockerCluster::DynamicPowerOrTargetSchema),
            4
        );
        assert_eq!(
            count_kindred_cluster(KindredBlockerCluster::ModalCommandCard),
            5
        );
        assert_eq!(
            count_kindred_cluster(KindredBlockerCluster::SpellSideActivatedAbility),
            2
        );
        assert_eq!(
            count_kindred_cluster(KindredBlockerCluster::ApnapChooseCards),
            2
        );
        assert_eq!(
            count_kindred_cluster(KindredBlockerCluster::AuraOrChangelingStaticForm),
            3
        );
        assert_eq!(
            count_kindred_cluster(KindredBlockerCluster::AlternativeCostOrKeywordActivation),
            2
        );
        assert_eq!(
            count_kindred_cluster(KindredBlockerCluster::TriggerEnvelopeGap),
            4
        );
        assert_eq!(
            count_kindred_cluster(KindredBlockerCluster::SingletonRuntimeGap),
            5
        );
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
            lookup_world_spec("a1034a02-36cf-4586-a001-9dc3fb76e904")
                .unwrap()
                .name,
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
        assert!(
            validate_kindred_type_line(&[], &[s("Kindred"), s("Instant")], &[s("Goblin")], 5)
                .is_err()
        );

        // v6 Kindred Instant — Shapeshifter
        let spec =
            validate_kindred_type_line(&[], &[s("Kindred"), s("Instant")], &[s("Shapeshifter")], 6)
                .expect("valid v6 Kindred Instant");
        assert_eq!(spec.companion, KindredCompanionType::Instant);
        assert!(spec.companion.is_spell_type());
        assert!(!spec.legacy_tribal_alias);
        assert_eq!(spec.subtypes, vec!["Shapeshifter"]);

        // Legacy Tribal alias normalizes cleanly
        let tribal = validate_kindred_type_line(
            &[s("Legendary")],
            &[s("Tribal"), s("Artifact")],
            &[s("Eldrazi")],
            6,
        )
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
        assert!(
            validate_kindred_type_line(&[], &[s("Kindred"), s("Creature")], &[s("Elf")], 6)
                .is_err()
        );
        assert!(
            validate_kindred_type_line(
                &[],
                &[s("Kindred"), s("Artifact"), s("Enchantment")],
                &[],
                6
            )
            .is_err()
        );
        assert!(
            validate_kindred_type_line(&[], &[s("Kindred"), s("Kindred"), s("Sorcery")], &[], 6)
                .is_err()
        );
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

    #[test]
    fn lower_kindred_trigger_envelope_accepts_real_corpus_shapes_and_fails_closed() {
        let reach = serde_json::json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.owner"},
                {"field": "subtypes", "op": "contains_any", "value": ["forest"]}
            ]
        });
        let gy_enter =
            lower_kindred_trigger_envelope("permanent.enter", "graveyard", &reach, 6)
                .expect("Reach of Branches envelope");
        assert_eq!(
            gy_enter,
            KindredTriggerEnvelope::GraveyardEnter {
                source: SourceRoster::Graveyard,
                transition: ZoneTiming::Enter,
                owner_relative: true,
                subtypes_any: vec!["forest".to_string()],
                types_any: Vec::new(),
                min_mana_value: None,
                nontoken_only: false,
            }
        );

        let prowess = serde_json::json!({
            "all": [
                {"field": "subtypes", "op": "contains_any", "value": ["elf"]},
                {"field": "owner", "op": "eq", "value": "$source.controller"},
                {"field": "token", "op": "falsy", "value": true},
                {"field": "card", "op": "ne", "value": "$source.ref"}
            ]
        });
        let gy_obs =
            lower_kindred_trigger_envelope("permanent.graveyard", "battlefield", &prowess, 6)
                .expect("Prowess of the Fair envelope");
        assert_eq!(
            gy_obs,
            KindredTriggerEnvelope::GraveyardObserver {
                source: SourceRoster::Battlefield,
                transition: ZoneTiming::PutIntoGraveyard,
                subject: SubjectRelation::Other,
                owner_matches_controller: true,
                nontoken_only: true,
                subtypes_any: vec!["elf".to_string()],
            }
        );

        let eyes = serde_json::json!({
            "all": [
                {"field": "controller", "op": "ne", "value": "$source.controller"},
                {"field": "colors", "op": "contains_any", "value": ["U"]},
                {"field": "active_player", "op": "eq", "value": "$source.controller"}
            ]
        });
        let spell_cast = lower_kindred_trigger_envelope("spell.cast", "battlefield", &eyes, 6)
            .expect("Eyes of the Wisent envelope");
        assert_eq!(
            spell_cast,
            KindredTriggerEnvelope::SpellCastBattlefield {
                source: SourceRoster::Battlefield,
                opponent_only: true,
                controller_only: false,
                active_player_controller: true,
                active_player_opponent: false,
                colors_any: vec!["U".to_string()],
                types_any: Vec::new(),
                from_zone: None,
            }
        );

        // Exile roster is missing in np-rules-native: must fail closed.
        assert!(
            lower_kindred_trigger_envelope("permanent.graveyard", "exile", &prowess, 6).is_err()
        );
        // Schema < 6 rejected.
        assert!(lower_kindred_trigger_envelope("permanent.enter", "graveyard", &reach, 5).is_err());
    }

    #[test]
    fn parse_attacking_token_destination_and_trigger_participation_v2() {
        let militia = serde_json::json!({
            "characteristics": {
                "colors": ["W"],
                "literal_token_name_version": 1,
                "power": "1",
                "toughness": "1",
                "type_line": "Token Creature — Kithkin Soldier"
            },
            "name": "Kithkin Soldier Token",
            "op": "choose_fixed_attacking_token_destinations",
            "player": "$controller",
            "quantity": 1,
            "tapped": true,
            "token_entry_version": 1
        });
        let spec = parse_attacking_token_destination_op(&militia, 6)
            .expect("Militia's Pride op parses");
        assert_eq!(spec.quantity, 1);
        assert!(spec.tapped);
        assert!(spec.requires_destination_choice_op);
        assert!(parse_attacking_token_destination_op(&militia, 5).is_err());

        let echoes = serde_json::json!({
            "event": "continuous",
            "fragment": {
                "kind": "trigger_multiplier",
                "value": {
                    "predicate": "typed_source_event",
                    "rule": "colorless_spell_or_another_permanent",
                    "schema_version": 2,
                    "subtype": null
                }
            },
            "handler_id": "ability.static.trigger-participation.v2",
            "schema_version": 1
        });
        let parsed = lower_trigger_participation_v2_handler(&echoes, 6)
            .expect("Echoes of Eternity parses into TriggerMultiplierRuleV2");
        assert_eq!(
            parsed.rule,
            TriggerMultiplierPredicateV2::ColorlessSpellOrAnotherPermanent
        );
        assert_eq!(parsed.subtype, None);

        let katara = serde_json::json!({
            "event": "continuous",
            "fragment": {
                "kind": "trigger_multiplier",
                "value": {
                    "predicate": "typed_source_event",
                    "rule": "source_subtype",
                    "schema_version": 2,
                    "subtype": "ally"
                }
            },
            "handler_id": "ability.static.trigger-participation.v2",
            "schema_version": 1
        });
        let parsed_katara = lower_trigger_participation_v2_handler(&katara, 6)
            .expect("Katara parses with subtype");
        assert_eq!(parsed_katara.subtype.as_deref(), Some("ally"));
        assert!(lower_trigger_participation_v2_handler(&katara, 5).is_err());

        let windcrag = serde_json::json!({
            "event": "continuous",
            "fragment": {
                "kind": "trigger_multiplier",
                "value": {
                    "predicate": "typed_source_event",
                    "required_faction": "Mardu",
                    "rule": "creature_attacks",
                    "schema_version": 2,
                    "subtype": null
                }
            },
            "handler_id": "ability.static.trigger-participation.v2",
            "schema_version": 1
        });
        let parsed_windcrag = lower_trigger_participation_v2_handler(&windcrag, 6)
            .expect("Windcrag Siege parses with Mardu faction");
        assert_eq!(
            parsed_windcrag.rule,
            TriggerMultiplierPredicateV2::CreatureAttacks
        );
        assert_eq!(
            parsed_windcrag.required_faction,
            Some(TriggerMultiplierFaction::Mardu)
        );

        let mut bad_sv = echoes.clone();
        bad_sv["schema_version"] = serde_json::json!(2);
        assert!(lower_trigger_participation_v2_handler(&bad_sv, 6).is_err());

        let mut extra_key = echoes;
        extra_key["fragment"]["value"]["extra"] = serde_json::json!(true);
        assert!(lower_trigger_participation_v2_handler(&extra_key, 6).is_err());

        // Widened attacking token destination parser accepts corpus context.controller & v6.
        let najeela = serde_json::json!({
            "characteristics": {
                "colors": ["W"],
                "literal_token_name_version": 1,
                "power": "1",
                "toughness": "1",
                "type_line": "Token Creature — Warrior"
            },
            "name": "Warrior Token",
            "op": "choose_fixed_attacking_token_destinations",
            "player": "$context.controller",
            "quantity": 1,
            "tapped": true,
            "token_entry_version": 6
        });
        let najeela_spec = parse_attacking_token_destination_op(&najeela, 6)
            .expect("Najeela attacking token op parses");
        assert_eq!(najeela_spec.player, "$context.controller");
        assert_eq!(najeela_spec.token_entry_version, 6);
        assert!(najeela_spec.requires_destination_choice_op);
    }

    #[test]
    fn resolve_apnap_player_entry_lossless_mappings_and_rejections() {
        assert_eq!(
            resolve_apnap_player_entry_lossless(
                &serde_json::json!("$context.defending_player"),
                "creature.attacks",
                6
            )
            .unwrap(),
            RecipientRef::DeclaredAttack
        );
        assert!(
            resolve_apnap_player_entry_lossless(
                &serde_json::json!("$context.defending_player"),
                "creature.becomes_blocked",
                6
            )
            .is_err()
        );
        assert_eq!(
            resolve_apnap_player_entry_lossless(
                &serde_json::json!("$context.player"),
                "step.begin",
                6
            )
            .unwrap(),
            RecipientRef::ContextPlayer
        );
        assert_eq!(
            resolve_apnap_player_entry_lossless(
                &serde_json::json!("$context.player"),
                "spell.cast",
                6
            )
            .unwrap(),
            RecipientRef::ContextPlayer
        );
        assert!(
            resolve_apnap_player_entry_lossless(
                &serde_json::json!("$context.player"),
                "resolve",
                6
            )
            .is_err()
        );
        assert_eq!(
            resolve_apnap_player_entry_lossless(
                &serde_json::json!("$target.current_controller.0"),
                "resolve",
                6
            )
            .unwrap(),
            RecipientRef::TargetController { slot: 0 }
        );
        assert_eq!(
            resolve_apnap_player_entry_lossless(
                &serde_json::json!("other_players"),
                "activate",
                6
            )
            .unwrap(),
            RecipientRef::Opponents
        );
        assert_eq!(
            resolve_apnap_player_entry_lossless(
                &serde_json::json!("other_players"),
                "creature.dies",
                6
            )
            .unwrap(),
            RecipientRef::Opponents
        );
        assert_eq!(
            resolve_apnap_player_entry_lossless(
                &serde_json::json!("$context.controller"),
                "spell.cast",
                6
            )
            .unwrap(),
            RecipientRef::ContextPlayer
        );
        assert!(
            resolve_apnap_player_entry_lossless(
                &serde_json::json!("$context.controller"),
                "creature.enter",
                6
            )
            .is_err()
        );
        assert!(
            resolve_apnap_player_entry_lossless(
                &serde_json::json!("$context.previous_controller"),
                "creature.dies",
                6
            )
            .is_err()
        );
        assert!(
            resolve_apnap_player_entry_lossless(
                &serde_json::json!({"kind": "damage_dealer_controller_information", "schema_version": 2}),
                "damage.dealt",
                6
            )
            .is_err()
        );
        assert!(
            resolve_apnap_player_entry_lossless(
                &serde_json::json!("$context.player"),
                "step.begin",
                5
            )
            .is_err()
        );
    }

    #[test]
    fn kindred_mega3_remaining_blockers_sum_to_28_and_partition_37() {
        let blocker_sum: usize = KINDRED_MEGA3_REMAINING_BLOCKERS
            .iter()
            .map(|(_, count)| *count)
            .sum();
        assert_eq!(blocker_sum, KINDRED_MEGA3_BLOCKED_NATIVE_CORPUS);
        assert_eq!(
            KINDRED_MEGA3_NEWLY_LOWERED_IDS.len(),
            KINDRED_MEGA3_LOWERED_FROM_BLOCKED
        );
        assert_eq!(
            KINDRED_MEGA3_LOWERED_FROM_BLOCKED + KINDRED_MEGA3_BLOCKED_NATIVE_CORPUS,
            KINDRED_BLOCKED_NATIVE_CORPUS
        );
        let lowered_ids: BTreeSet<&str> = KINDRED_MEGA3_NEWLY_LOWERED_IDS.iter().copied().collect();
        assert_eq!(lowered_ids.len(), KINDRED_MEGA3_LOWERED_FROM_BLOCKED);
        assert!(
            lowered_ids
                .iter()
                .all(|id| lookup_kindred_blocked_spec(id).is_some())
        );
        assert_eq!(
            WORLD_MEGA3_LOWERED_CORPUS
                + WORLD_MEGA3_BLOCKED_UPSTREAM_CORPUS
                + WORLD_MEGA3_BLOCKED_NATIVE_CORPUS,
            WORLD_TOTAL_CORPUS
        );
    }

    #[test]
    fn lower_kindred_trigger_envelope_accepts_mega3_lossless_clauses_and_fails_closed() {
        let gy_creature_mv = serde_json::json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.owner"},
                {"field": "types", "op": "contains_any", "value": ["creature"]},
                {"field": "mana_value", "op": "gte", "value": 6},
                {"field": "token", "op": "eq", "value": false}
            ]
        });
        assert_eq!(
            lower_kindred_trigger_envelope("permanent.enter", "graveyard", &gy_creature_mv, 6)
                .expect("typed graveyard enter with mana_value and nontoken"),
            KindredTriggerEnvelope::GraveyardEnter {
                source: SourceRoster::Graveyard,
                transition: ZoneTiming::Enter,
                owner_relative: true,
                subtypes_any: Vec::new(),
                types_any: vec!["creature".to_string()],
                min_mana_value: Some(6),
                nontoken_only: true,
            }
        );

        let opp_turn_cast = serde_json::json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "active_player", "op": "ne", "value": "$source.controller"},
                {"field": "from", "op": "eq", "value": "exile"}
            ]
        });
        assert_eq!(
            lower_kindred_trigger_envelope("spell.cast", "battlefield", &opp_turn_cast, 6)
                .expect("opponent-turn spell cast from exile"),
            KindredTriggerEnvelope::SpellCastBattlefield {
                source: SourceRoster::Battlefield,
                opponent_only: false,
                controller_only: true,
                active_player_controller: false,
                active_player_opponent: true,
                colors_any: Vec::new(),
                types_any: Vec::new(),
                from_zone: Some("exile".to_string()),
            }
        );

        // Fail closed on negative mana_value, missing filter, or contradictory active_player.
        let bad_mv = serde_json::json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.owner"},
                {"field": "types", "op": "contains_any", "value": ["creature"]},
                {"field": "mana_value", "op": "gte", "value": -1}
            ]
        });
        assert!(lower_kindred_trigger_envelope("permanent.enter", "graveyard", &bad_mv, 6).is_err());

        let bad_no_filter = serde_json::json!({
            "all": [
                {"field": "controller", "op": "eq", "value": "$source.owner"},
                {"field": "mana_value", "op": "gte", "value": 6}
            ]
        });
        assert!(
            lower_kindred_trigger_envelope("permanent.enter", "graveyard", &bad_no_filter, 6)
                .is_err()
        );

        let bad_active = serde_json::json!({
            "all": [
                {"field": "active_player", "op": "eq", "value": "$source.controller"},
                {"field": "active_player", "op": "ne", "value": "$source.controller"}
            ]
        });
        assert!(lower_kindred_trigger_envelope("spell.cast", "battlefield", &bad_active, 6).is_err());
    }
}
