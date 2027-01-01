//! W8_HOOKLIST:
//!   In `lowering/mod.rs`:
//!     pub mod w8_inst_copy_event;
//!   In `lowering/instructions.rs` (inside `create_token` / `copy_spec` lowering path):
//!     if let Some(copy_spec) = map.get("copy_spec") {
//!         if crate::lowering::w8_inst_copy_event::is_copy_event_spec(copy_spec) {
//!             let _parsed = crate::lowering::w8_inst_copy_event::parse_copy_event_from_instruction(ctx, map)?;
//!             // Wire into `Operation::CreateTokenCopy` once `CopySpecOrigin` gains
//!             // `EventObject`, `SourceAttachment`, `EventSpell`, and `TokenCopyException`
//!             // gains `remove_mana_cost` / `add_ability_fragments`.
//!         }
//!     }
//!
//! Wave 8E additive zero-compile submodule for extended `copy_spec` shapes mined from
//! `np_project_v6_wave7_final/results.jsonl` and `corpus_enriched_jsonl`:
//! - `origin: "event_object"` (`schema_version: 1`, 21 cards / 23 occurrences; e.g.
//!   *Minion Reflector*, *Flameshadow Conjuring*, *Miirym, Sentinel Wyrm*, *Molten Echoes*,
//!   *Cadric, Soul Kindler*, *Ratadrabik of Urborg*, *Preston, the Vanisher*, *Vaultborn Tyrant*)
//! - `origin: "source_attachment"` (`schema_version` in `{3, 7, 10}`, 6 cards / 6 occurrences; e.g.
//!   *Endless Evil*, *Followed Footsteps*, *Mirrorhall Mimic // Ghastly Mimicry*,
//!   *Springheart Nantuko*, *Helm of the Host*, *Mechanized Production*)
//! - `origin: "event_spell"` (`schema_version: 4`, 1 card / 1 occurrence;
//!   *Osgood, Operation Double*)
//! - `origin: "source"` with `schema_version: 2` and `creation_origin: "embalm"`
//!   (15 cards / 15 occurrences; e.g. *Angel of Sanctions*, *Vizier of Many Faces*,
//!   *Heart-Piercer Manticore*, *Honored Hydra*, *Temmet, Vizier of Naktamun*)
//!
//! Reuses `_np_rules_native::game::artifacts::instruction::{TokenCleanup, TokenCopyException,
//! TokenKeywordDuration}` and `_np_rules_native::game::artifacts::{CardType, Keyword, ManaColor}` directly.
//! Zero shortcuts, zero `todo!()`/`unimplemented!()`, zero card-name dispatch,
//! zero silent fallbacks. Does NOT modify any existing file.

#![allow(dead_code)]

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::instruction::{
    TokenCleanup, TokenCopyException, TokenKeywordDuration,
};
use _np_rules_native::game::artifacts::{CardType, Keyword, ManaColor};

use crate::lowering::context::{
    LoweringContext, LoweringResult, allow_keys, card_type_from_name, exact_bool,
    exact_i32, exact_nonempty_str, exact_str_list, exact_u16, has_exact_keys, keyword_from_name,
    mana_color_from_symbol,
    err,
};

/// Minimum card-program `schema_version` required for Wave 8E copy-event specs.
pub(crate) const MIN_COPY_EVENT_SCHEMA_VERSION: u16 = 6;

/// Supported `copy_spec.schema_version` values for `origin == "event_object"`.
pub(crate) const EVENT_OBJECT_SCHEMA_VERSIONS: &[u16] = &[1];

/// Supported `copy_spec.schema_version` values for `origin == "source_attachment"`.
pub(crate) const SOURCE_ATTACHMENT_SCHEMA_VERSIONS: &[u16] = &[3, 7, 10];

/// Supported `copy_spec.schema_version` values for `origin == "event_spell"`.
pub(crate) const EVENT_SPELL_SCHEMA_VERSIONS: &[u16] = &[4];

/// Supported `copy_spec.schema_version` values for `origin == "source"` Embalm specs.
pub(crate) const EMBALM_SOURCE_SCHEMA_VERSIONS: &[u16] = &[2];

/// Supported `copy_spec.attachment_reference.schema_version` values.
pub(crate) const ATTACHMENT_REF_SCHEMA_VERSIONS: &[u16] = &[2];

/// Supported `copy_spec.exception.schema_version` values.
pub(crate) const COPY_EVENT_EXCEPTION_SCHEMA_VERSIONS: &[u16] = &[1, 2, 10];

/// Supported `granted_triggered` fragment `schema_version` values.
pub(crate) const GRANTED_TRIGGERED_FRAGMENT_SCHEMA_VERSIONS: &[u16] = &[1];

const COPY_SPEC_BASE_KEYS: &[&str] = &[
    "cleanup",
    "exception",
    "keyword_duration",
    "origin",
    "schema_version",
    "temporary_keywords",
];

const COPY_SPEC_ATTACHMENT_KEYS: &[&str] = &[
    "attachment_kind",
    "attachment_reference",
    "cleanup",
    "exception",
    "keyword_duration",
    "origin",
    "schema_version",
    "temporary_keywords",
];

const COPY_SPEC_EMBALM_KEYS: &[&str] = &[
    "cleanup",
    "creation_origin",
    "exception",
    "keyword_duration",
    "origin",
    "schema_version",
    "temporary_keywords",
];

const ATTACHMENT_REF_KEYS: &[&str] = &["kind", "relation", "required_card_type", "schema_version"];

const EXCEPTION_ALLOWED_KEYS: &[&str] = &[
    "add_ability_fragments",
    "add_card_types",
    "add_colors",
    "add_keywords",
    "add_subtypes",
    "add_supertypes",
    "colors",
    "creature_subtypes",
    "name",
    "power",
    "remove_legendary",
    "remove_mana_cost",
    "schema_version",
    "toughness",
];

const ABILITY_FRAGMENT_KEYS: &[&str] = &["kind", "value"];

const GRANTED_TRIGGERED_VALUE_KEYS: &[&str] = &[
    "ability_id",
    "event",
    "label",
    "schema_version",
    "semantic_key",
];

const ATTACHMENT_KIND_VALUE_SOURCE: &str = "source_attachment";

/// Attachment slot descriptor used by `origin: "source_attachment"` copy specs.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum CopyAttachmentKind {
    Enchanted,
    Equipped,
}

impl CopyAttachmentKind {
    pub(crate) const fn expected_relation(self) -> &'static str {
        match self {
            Self::Enchanted => "enchanted_object",
            Self::Equipped => "equipped_object",
        }
    }
}

/// Strict typed descriptor for `copy_spec.attachment_reference`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct CopyAttachmentRef {
    pub(crate) attachment_kind: CopyAttachmentKind,
    pub(crate) required_card_type: CardType,
    pub(crate) schema_version: u16,
}

impl CopyAttachmentRef {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if !ATTACHMENT_REF_SCHEMA_VERSIONS.contains(&self.schema_version) {
            return Err(err(format!(
                "copy_spec.attachment_reference schema_version {} is unsupported (expected one of {:?})",
                self.schema_version, ATTACHMENT_REF_SCHEMA_VERSIONS
            )));
        }
        if !matches!(
            self.required_card_type,
            CardType::Creature | CardType::Artifact
        ) {
            return Err(err(format!(
                "copy_spec.attachment_reference required_card_type {:?} is outside closed domain {{Creature, Artifact}}",
                self.required_card_type
            )));
        }
        Ok(())
    }
}

/// Creation-origin marker carried by `sv=2` Embalm copy specs.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum CopyCreationOrigin {
    Embalm,
}

/// Origin discriminator for Wave 8E `copy_spec` payloads.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "origin", rename_all = "snake_case")]
pub(crate) enum CopyEventOrigin {
    EventObject,
    SourceAttachment(CopyAttachmentRef),
    EventSpell,
    SourceEmbalm,
}

/// Granted triggered-ability fragment carried by `exception.add_ability_fragments`
/// (e.g. *Minion Reflector*'s delayed end-step sacrifice trigger).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct GrantedTriggeredFragment {
    pub(crate) ability_id: String,
    pub(crate) event: String,
    pub(crate) label: String,
    pub(crate) schema_version: u16,
    pub(crate) semantic_key: String,
}

impl GrantedTriggeredFragment {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if !GRANTED_TRIGGERED_FRAGMENT_SCHEMA_VERSIONS.contains(&self.schema_version) {
            return Err(err(format!(
                "granted_triggered fragment schema_version {} is unsupported (expected one of {:?})",
                self.schema_version, GRANTED_TRIGGERED_FRAGMENT_SCHEMA_VERSIONS
            )));
        }
        for (field, value) in [
            ("ability_id", self.ability_id.as_str()),
            ("event", self.event.as_str()),
            ("label", self.label.as_str()),
            ("semantic_key", self.semantic_key.as_str()),
        ] {
            if value.trim().is_empty() {
                return Err(err(format!(
                    "granted_triggered fragment `{field}` must be non-empty"
                )));
            }
        }
        Ok(())
    }
}

/// Closed union of `copy_spec.exception.add_ability_fragments` entries.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", content = "value", rename_all = "snake_case")]
pub(crate) enum GrantedAbilityFragment {
    GrantedTriggered(GrantedTriggeredFragment),
}

impl GrantedAbilityFragment {
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        match self {
            Self::GrantedTriggered(inner) => inner.validate(),
        }
    }
}

/// Extended CR 707.9 copy-exception overlay reusing [`TokenCopyException`] directly
/// and adding the mined Wave 8E fields not yet represented on `TokenCopyException`.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ExtendedCopyException {
    pub(crate) schema_version: u16,
    pub(crate) base: TokenCopyException,
    #[serde(default)]
    pub(crate) remove_mana_cost: bool,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) add_ability_fragments: Vec<GrantedAbilityFragment>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) add_supertypes: Vec<String>,
}

impl ExtendedCopyException {
    pub(crate) fn is_empty(&self) -> bool {
        self.base.is_empty()
            && !self.remove_mana_cost
            && self.add_ability_fragments.is_empty()
            && self.add_supertypes.is_empty()
    }

    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if !COPY_EVENT_EXCEPTION_SCHEMA_VERSIONS.contains(&self.schema_version) {
            return Err(err(format!(
                "copy_spec.exception schema_version {} is unsupported (expected one of {:?})",
                self.schema_version, COPY_EVENT_EXCEPTION_SCHEMA_VERSIONS
            )));
        }
        self.base.validate().map_err(|e| err(e.to_string()))?;
        validate_unique_keywords(&self.base.add_keywords, "copy_spec.exception.add_keywords")?;
        validate_unique_card_types(
            &self.base.add_card_types,
            "copy_spec.exception.add_card_types",
        )?;
        validate_unique_colors(&self.base.add_colors, "copy_spec.exception.add_colors")?;
        if let Some(colors) = &self.base.set_colors {
            validate_unique_colors(colors, "copy_spec.exception.colors")?;
        }
        validate_unique_strings(&self.base.add_subtypes, "copy_spec.exception.add_subtypes")?;
        if let Some(subtypes) = &self.base.set_creature_subtypes {
            validate_unique_strings(subtypes, "copy_spec.exception.creature_subtypes")?;
        }
        validate_unique_strings(&self.add_supertypes, "copy_spec.exception.add_supertypes")?;
        for fragment in &self.add_ability_fragments {
            fragment.validate()?;
        }
        Ok(())
    }
}

/// Fully validated Wave 8E `copy_spec` descriptor for event/attachment/spell/embalm shapes.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct CopyEventSpec {
    pub(crate) schema_version: u16,
    pub(crate) origin: CopyEventOrigin,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) creation_origin: Option<CopyCreationOrigin>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) cleanup: Option<TokenCleanup>,
    pub(crate) keyword_duration: TokenKeywordDuration,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) temporary_keywords: Vec<Keyword>,
    pub(crate) exception: ExtendedCopyException,
}

impl CopyEventSpec {
    /// Returns the base [`TokenCopyException`] if non-empty and free of extended-only fields.
    pub(crate) fn pure_base_exception(&self) -> Option<&TokenCopyException> {
        if !self.exception.remove_mana_cost
            && self.exception.add_ability_fragments.is_empty()
            && self.exception.add_supertypes.is_empty()
            && !self.exception.base.is_empty()
        {
            Some(&self.exception.base)
        } else {
            None
        }
    }

    pub(crate) fn effective_keyword_duration(&self) -> Option<TokenKeywordDuration> {
        (!self.temporary_keywords.is_empty()).then_some(self.keyword_duration)
    }

    pub(crate) fn validate(&self) -> LoweringResult<()> {
        validate_copy_event_spec(self)
    }
}

/// Optional sibling instruction metadata mined from the corpus alongside `copy_spec`.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct CopyEventInstructionMeta {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) occurrence_copy_recipient_version: Option<u16>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) animate_noncreature_entrant_copy: Option<u16>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) copy_membership: Option<String>,
    #[serde(default)]
    pub(crate) has_fallback_token: bool,
}

/// Parsed instruction wrapper combining a validated [`CopyEventSpec`] and sibling metadata.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ParsedCopyEventInstruction {
    pub(crate) spec: CopyEventSpec,
    pub(crate) meta: CopyEventInstructionMeta,
}

/// Fast non-allocating predicate identifying `copy_spec` payloads owned by this module.
pub(crate) fn is_copy_event_spec(raw: &Value) -> bool {
    let Some(obj) = raw.as_object() else {
        return false;
    };
    let origin = obj.get("origin").and_then(Value::as_str);
    let sv = obj.get("schema_version").and_then(Value::as_u64);
    matches!(
        origin,
        Some("event_object" | "source_attachment" | "event_spell")
    ) || (origin == Some("source") && sv == Some(2))
}

/// Validate all cross-field invariants on a constructed [`CopyEventSpec`].
pub(crate) fn validate_copy_event_spec(spec: &CopyEventSpec) -> LoweringResult<()> {
    match &spec.origin {
        CopyEventOrigin::EventObject => {
            if !EVENT_OBJECT_SCHEMA_VERSIONS.contains(&spec.schema_version) {
                return Err(err(format!(
                    "event_object copy_spec schema_version {} is unsupported (expected one of {:?})",
                    spec.schema_version, EVENT_OBJECT_SCHEMA_VERSIONS
                )));
            }
            if spec.creation_origin.is_some() {
                return Err(err(
                    "event_object copy_spec must not carry `creation_origin`",
                ));
            }
            if spec.exception.remove_mana_cost {
                return Err(err(
                    "event_object copy_spec exception must not set `remove_mana_cost`",
                ));
            }
        }
        CopyEventOrigin::SourceAttachment(attachment) => {
            if !SOURCE_ATTACHMENT_SCHEMA_VERSIONS.contains(&spec.schema_version) {
                return Err(err(format!(
                    "source_attachment copy_spec schema_version {} is unsupported (expected one of {:?})",
                    spec.schema_version, SOURCE_ATTACHMENT_SCHEMA_VERSIONS
                )));
            }
            attachment.validate()?;
            if spec.creation_origin.is_some() {
                return Err(err(
                    "source_attachment copy_spec must not carry `creation_origin`",
                ));
            }
            if spec.exception.remove_mana_cost {
                return Err(err(
                    "source_attachment copy_spec exception must not set `remove_mana_cost`",
                ));
            }
        }
        CopyEventOrigin::EventSpell => {
            if !EVENT_SPELL_SCHEMA_VERSIONS.contains(&spec.schema_version) {
                return Err(err(format!(
                    "event_spell copy_spec schema_version {} is unsupported (expected one of {:?})",
                    spec.schema_version, EVENT_SPELL_SCHEMA_VERSIONS
                )));
            }
            if spec.creation_origin.is_some() {
                return Err(err(
                    "event_spell copy_spec must not carry `creation_origin`",
                ));
            }
            if spec.exception.remove_mana_cost {
                return Err(err(
                    "event_spell copy_spec exception must not set `remove_mana_cost`",
                ));
            }
        }
        CopyEventOrigin::SourceEmbalm => {
            if !EMBALM_SOURCE_SCHEMA_VERSIONS.contains(&spec.schema_version) {
                return Err(err(format!(
                    "source embalm copy_spec schema_version {} is unsupported (expected one of {:?})",
                    spec.schema_version, EMBALM_SOURCE_SCHEMA_VERSIONS
                )));
            }
            if spec.creation_origin != Some(CopyCreationOrigin::Embalm) {
                return Err(err(
                    "source sv=2 copy_spec requires `creation_origin: \"embalm\"`",
                ));
            }
            if spec.exception.schema_version != 2 {
                return Err(err(format!(
                    "source embalm copy_spec requires exception.schema_version == 2, got {}",
                    spec.exception.schema_version
                )));
            }
            if !spec.exception.remove_mana_cost {
                return Err(err(
                    "source embalm copy_spec requires exception.remove_mana_cost == true",
                ));
            }
            if spec.cleanup.is_some() {
                return Err(err("source embalm copy_spec must use cleanup == \"none\""));
            }
        }
    }

    validate_unique_keywords(&spec.temporary_keywords, "copy_spec.temporary_keywords")?;
    spec.exception.validate()?;
    Ok(())
}

/// Strictly parse and validate a Wave 8E `copy_spec` payload with schema-v6 gating.
pub(crate) fn parse_copy_event_spec(
    ctx: &LoweringContext<'_>,
    raw: &Value,
) -> LoweringResult<CopyEventSpec> {
    if ctx.schema_version < MIN_COPY_EVENT_SCHEMA_VERSION {
        return Err(err(format!(
            "Wave 8E copy_spec event/attachment/spell/embalm shapes require schema-v{MIN_COPY_EVENT_SCHEMA_VERSION} or newer (got v{})",
            ctx.schema_version
        )));
    }
    parse_copy_event_spec_unchecked(raw)
}

/// Parse a `copy_spec` plus any mined sibling metadata from a `create_token` /
/// `offer_temporary_occurrence_copy` / `result` instruction map, gated at schema-v6.
pub(crate) fn parse_copy_event_from_instruction(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<ParsedCopyEventInstruction> {
    let raw_spec = map
        .get("copy_spec")
        .ok_or_else(|| err("instruction is missing required key \"copy_spec\""))?;
    let spec = parse_copy_event_spec(ctx, raw_spec)?;

    let occurrence_copy_recipient_version = match map.get("occurrence_copy_recipient_version") {
        None => None,
        Some(value) => Some(exact_u16(value, "occurrence_copy_recipient_version")?),
    };
    let animate_noncreature_entrant_copy = match map.get("animate_noncreature_entrant_copy") {
        None => None,
        Some(value) => Some(exact_u16(value, "animate_noncreature_entrant_copy")?),
    };
    let copy_membership = match map.get("copy_membership") {
        None => None,
        Some(value) => Some(exact_nonempty_str(value, "copy_membership")?.to_string()),
    };
    let has_fallback_token = map.contains_key("fallback_if_no_copy_created");

    Ok(ParsedCopyEventInstruction {
        spec,
        meta: CopyEventInstructionMeta {
            occurrence_copy_recipient_version,
            animate_noncreature_entrant_copy,
            copy_membership,
            has_fallback_token,
        },
    })
}

fn parse_copy_event_spec_unchecked(raw: &Value) -> LoweringResult<CopyEventSpec> {
    let raw_obj = raw
        .as_object()
        .ok_or_else(|| err("copy_spec must be a JSON object"))?;

    let origin_str = exact_nonempty_str(
        raw_obj
            .get("origin")
            .ok_or_else(|| err("copy_spec is missing required key \"origin\""))?,
        "copy_spec.origin",
    )?;
    let schema_version = exact_u16(
        raw_obj
            .get("schema_version")
            .ok_or_else(|| err("copy_spec is missing required key \"schema_version\""))?,
        "copy_spec.schema_version",
    )?;

    let (spec_map, origin, creation_origin) = match origin_str {
        "event_object" => {
            let map = has_exact_keys(raw, COPY_SPEC_BASE_KEYS, "copy_spec[event_object]")?;
            (map, CopyEventOrigin::EventObject, None)
        }
        "source_attachment" => {
            let map = has_exact_keys(
                raw,
                COPY_SPEC_ATTACHMENT_KEYS,
                "copy_spec[source_attachment]",
            )?;
            let attachment = parse_attachment_ref(map)?;
            (map, CopyEventOrigin::SourceAttachment(attachment), None)
        }
        "event_spell" => {
            let map = has_exact_keys(raw, COPY_SPEC_BASE_KEYS, "copy_spec[event_spell]")?;
            (map, CopyEventOrigin::EventSpell, None)
        }
        "source" if schema_version == 2 => {
            let map = has_exact_keys(raw, COPY_SPEC_EMBALM_KEYS, "copy_spec[source_embalm]")?;
            let creation_origin =
                match exact_nonempty_str(&map["creation_origin"], "copy_spec.creation_origin")? {
                    "embalm" => CopyCreationOrigin::Embalm,
                    other => {
                        return Err(err(format!(
                            "source sv=2 copy_spec has unsupported creation_origin `{other}`"
                        )));
                    }
                };
            (map, CopyEventOrigin::SourceEmbalm, Some(creation_origin))
        }
        other => {
            return Err(err(format!(
                "copy_spec origin `{other}` (schema_version {schema_version}) is not owned by w8_inst_copy_event"
            )));
        }
    };

    let cleanup = match exact_nonempty_str(&spec_map["cleanup"], "copy_spec.cleanup")? {
        "none" => None,
        "sacrifice_next_end_step" => Some(TokenCleanup::SacrificeAtEndStep),
        "exile_next_end_step" => Some(TokenCleanup::ExileAtEndStep),
        other => {
            return Err(err(format!(
                "copy_spec has unsupported cleanup directive `{other}`"
            )));
        }
    };

    let keyword_duration =
        match exact_nonempty_str(&spec_map["keyword_duration"], "copy_spec.keyword_duration")? {
            "zone_object" => TokenKeywordDuration::ZoneObject,
            "until_end_of_turn" => TokenKeywordDuration::UntilEndOfTurn,
            other => {
                return Err(err(format!(
                    "copy_spec has unsupported keyword_duration `{other}`"
                )));
            }
        };

    let temporary_keywords = parse_keyword_list(
        &spec_map["temporary_keywords"],
        "copy_spec.temporary_keywords",
    )?;

    let exception = parse_extended_exception(&spec_map["exception"])?;

    let spec = CopyEventSpec {
        schema_version,
        origin,
        creation_origin,
        cleanup,
        keyword_duration,
        temporary_keywords,
        exception,
    };
    validate_copy_event_spec(&spec)?;
    Ok(spec)
}

fn parse_attachment_ref(spec_map: &Map<String, Value>) -> LoweringResult<CopyAttachmentRef> {
    let attachment_kind = match exact_nonempty_str(
        &spec_map["attachment_kind"],
        "copy_spec.attachment_kind",
    )? {
        "enchanted" => CopyAttachmentKind::Enchanted,
        "equipped" => CopyAttachmentKind::Equipped,
        other => {
            return Err(err(format!(
                "copy_spec.attachment_kind `{other}` is unsupported (expected `enchanted` or `equipped`)"
            )));
        }
    };

    let ref_map = has_exact_keys(
        &spec_map["attachment_reference"],
        ATTACHMENT_REF_KEYS,
        "copy_spec.attachment_reference",
    )?;
    let kind = exact_nonempty_str(&ref_map["kind"], "copy_spec.attachment_reference.kind")?;
    if kind != ATTACHMENT_KIND_VALUE_SOURCE {
        return Err(err(format!(
            "copy_spec.attachment_reference.kind must be `{ATTACHMENT_KIND_VALUE_SOURCE}`, got `{kind}`"
        )));
    }
    let relation = exact_nonempty_str(
        &ref_map["relation"],
        "copy_spec.attachment_reference.relation",
    )?;
    if relation != attachment_kind.expected_relation() {
        return Err(err(format!(
            "copy_spec.attachment_reference.relation `{relation}` mismatches attachment_kind `{:?}` (expected `{}`)",
            attachment_kind,
            attachment_kind.expected_relation()
        )));
    }
    let required_type_name = exact_nonempty_str(
        &ref_map["required_card_type"],
        "copy_spec.attachment_reference.required_card_type",
    )?;
    let required_card_type = card_type_from_name(required_type_name).ok_or_else(|| {
        err(format!(
            "copy_spec.attachment_reference.required_card_type `{required_type_name}` is unknown"
        ))
    })?;
    let schema_version = exact_u16(
        &ref_map["schema_version"],
        "copy_spec.attachment_reference.schema_version",
    )?;

    let attachment = CopyAttachmentRef {
        attachment_kind,
        required_card_type,
        schema_version,
    };
    attachment.validate()?;
    Ok(attachment)
}

fn parse_extended_exception(raw: &Value) -> LoweringResult<ExtendedCopyException> {
    let exc = allow_keys(raw, EXCEPTION_ALLOWED_KEYS, "copy_spec.exception")?;
    let schema_version = exact_u16(
        exc.get("schema_version")
            .ok_or_else(|| err("copy_spec.exception is missing required key \"schema_version\""))?,
        "copy_spec.exception.schema_version",
    )?;

    let name = match exc.get("name") {
        None | Some(Value::Null) => None,
        Some(value) => Some(
            exact_nonempty_str(value, "copy_spec.exception.name")?
                .trim()
                .to_string(),
        ),
    };
    let add_card_types = match exc.get("add_card_types") {
        None => Vec::new(),
        Some(value) => parse_card_type_list(value, "copy_spec.exception.add_card_types")?,
    };
    let add_subtypes = match exc.get("add_subtypes") {
        None => Vec::new(),
        Some(value) => parse_string_list(value, "copy_spec.exception.add_subtypes")?,
    };
    let add_keywords = match exc.get("add_keywords") {
        None => Vec::new(),
        Some(value) => parse_keyword_list(value, "copy_spec.exception.add_keywords")?,
    };
    let add_colors = match exc.get("add_colors") {
        None => Vec::new(),
        Some(value) => parse_color_list(value, "copy_spec.exception.add_colors")?,
    };
    let set_colors = match exc.get("colors") {
        None | Some(Value::Null) => None,
        Some(value) => Some(parse_color_list(value, "copy_spec.exception.colors")?),
    };
    let set_creature_subtypes = match exc.get("creature_subtypes") {
        None | Some(Value::Null) => None,
        Some(value) => Some(parse_string_list(
            value,
            "copy_spec.exception.creature_subtypes",
        )?),
    };
    let power = match exc.get("power") {
        None | Some(Value::Null) => None,
        Some(value) => Some(exact_i32(value, "copy_spec.exception.power")?),
    };
    let toughness = match exc.get("toughness") {
        None | Some(Value::Null) => None,
        Some(value) => Some(exact_i32(value, "copy_spec.exception.toughness")?),
    };
    let remove_legendary = match exc.get("remove_legendary") {
        None => false,
        Some(value) => exact_bool(value, "copy_spec.exception.remove_legendary")?,
    };
    let remove_mana_cost = match exc.get("remove_mana_cost") {
        None => false,
        Some(value) => exact_bool(value, "copy_spec.exception.remove_mana_cost")?,
    };
    let add_supertypes = match exc.get("add_supertypes") {
        None => Vec::new(),
        Some(value) => parse_string_list(value, "copy_spec.exception.add_supertypes")?,
    };
    let add_ability_fragments = match exc.get("add_ability_fragments") {
        None => Vec::new(),
        Some(value) => parse_ability_fragments(value)?,
    };

    Ok(ExtendedCopyException {
        schema_version,
        base: TokenCopyException {
            name,
            add_card_types,
            add_subtypes,
            add_keywords,
            add_colors,
            set_colors,
            set_creature_subtypes,
            power,
            toughness,
            remove_legendary,
            add_legendary: false,
            remove_mana_cost,
        },
        remove_mana_cost,
        add_ability_fragments,
        add_supertypes,
    })
}

fn parse_ability_fragments(raw: &Value) -> LoweringResult<Vec<GrantedAbilityFragment>> {
    let items = raw
        .as_array()
        .ok_or_else(|| err("copy_spec.exception.add_ability_fragments must be a JSON array"))?;
    let mut out = Vec::with_capacity(items.len());
    for (idx, item) in items.iter().enumerate() {
        let label = format!("copy_spec.exception.add_ability_fragments[{idx}]");
        let obj = has_exact_keys(item, ABILITY_FRAGMENT_KEYS, &label)?;
        let kind = exact_nonempty_str(&obj["kind"], &format!("{label}.kind"))?;
        match kind {
            "granted_triggered" => {
                let val = has_exact_keys(
                    &obj["value"],
                    GRANTED_TRIGGERED_VALUE_KEYS,
                    &format!("{label}.value"),
                )?;
                let fragment = GrantedTriggeredFragment {
                    ability_id: exact_nonempty_str(
                        &val["ability_id"],
                        &format!("{label}.value.ability_id"),
                    )?
                    .to_string(),
                    event: exact_nonempty_str(&val["event"], &format!("{label}.value.event"))?
                        .to_string(),
                    label: exact_nonempty_str(&val["label"], &format!("{label}.value.label"))?
                        .to_string(),
                    schema_version: exact_u16(
                        &val["schema_version"],
                        &format!("{label}.value.schema_version"),
                    )?,
                    semantic_key: exact_nonempty_str(
                        &val["semantic_key"],
                        &format!("{label}.value.semantic_key"),
                    )?
                    .to_string(),
                };
                fragment.validate()?;
                out.push(GrantedAbilityFragment::GrantedTriggered(fragment));
            }
            other => {
                return Err(err(format!(
                    "{label}.kind `{other}` is unsupported (expected `granted_triggered`)"
                )));
            }
        }
    }
    Ok(out)
}

fn parse_card_type_list(raw: &Value, label: &str) -> LoweringResult<Vec<CardType>> {
    let mut out = Vec::new();
    for item in exact_str_list(raw, label)? {
        let card_type = card_type_from_name(item)
            .ok_or_else(|| err(format!("{label} contains unknown card type `{item}`")))?;
        out.push(card_type);
    }
    validate_unique_card_types(&out, label)?;
    Ok(out)
}

fn parse_keyword_list(raw: &Value, label: &str) -> LoweringResult<Vec<Keyword>> {
    let mut out = Vec::new();
    for item in exact_str_list(raw, label)? {
        let kw = keyword_from_name(item)
            .ok_or_else(|| err(format!("{label} contains unknown keyword `{item}`")))?;
        out.push(kw);
    }
    validate_unique_keywords(&out, label)?;
    Ok(out)
}

fn parse_color_list(raw: &Value, label: &str) -> LoweringResult<Vec<ManaColor>> {
    let mut out = Vec::new();
    for item in exact_str_list(raw, label)? {
        let color = mana_color_from_symbol(item).ok_or_else(|| {
            err(format!(
                "{label} contains invalid mana color symbol `{item}`"
            ))
        })?;
        out.push(color);
    }
    validate_unique_colors(&out, label)?;
    Ok(out)
}

fn parse_string_list(raw: &Value, label: &str) -> LoweringResult<Vec<String>> {
    let mut out = Vec::new();
    for item in exact_str_list(raw, label)? {
        let trimmed = item.trim();
        if trimmed.is_empty() {
            return Err(err(format!("{label} contains an empty string entry")));
        }
        out.push(trimmed.to_string());
    }
    validate_unique_strings(&out, label)?;
    Ok(out)
}

fn validate_unique_card_types(items: &[CardType], label: &str) -> LoweringResult<()> {
    let mut seen = BTreeSet::new();
    for item in items {
        if !seen.insert(format!("{item:?}")) {
            return Err(err(format!(
                "{label} contains duplicate card type `{item:?}`"
            )));
        }
    }
    Ok(())
}

fn validate_unique_keywords(items: &[Keyword], label: &str) -> LoweringResult<()> {
    let mut seen = BTreeSet::new();
    for item in items {
        if !seen.insert(format!("{item:?}")) {
            return Err(err(format!(
                "{label} contains duplicate keyword `{item:?}`"
            )));
        }
    }
    Ok(())
}

fn validate_unique_colors(items: &[ManaColor], label: &str) -> LoweringResult<()> {
    let mut seen = BTreeSet::new();
    for item in items {
        if !seen.insert(format!("{item:?}")) {
            return Err(err(format!(
                "{label} contains duplicate mana color `{item:?}`"
            )));
        }
    }
    Ok(())
}

fn validate_unique_strings(items: &[String], label: &str) -> LoweringResult<()> {
    let mut seen = BTreeSet::new();
    for item in items {
        if !seen.insert(item.as_str()) {
            return Err(err(format!("{label} contains duplicate entry `{item}`")));
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn ctx<'a>(
        record: &'a CardRecord,
        program: &'a CardProgram,
        schema_version: u16,
    ) -> LoweringContext<'a> {
        LoweringContext::new(record, program, schema_version)
    }

    #[test]
    fn parses_event_object_shapes_including_minion_reflector_and_flameshadow() {
        let record = CardRecord::default();
        let program = CardProgram {
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        };
        let v6 = ctx(&record, &program, 6);

        let minion_reflector = json!({
            "cleanup": "none",
            "exception": {
                "add_ability_fragments": [{
                    "kind": "granted_triggered",
                    "value": {
                        "ability_id": "trigger:front:n1:granted:token:1",
                        "event": "step.begin",
                        "label": "At the beginning of the end step, sacrifice this permanent.",
                        "schema_version": 1,
                        "semantic_key": "0124977f-06e6-430a-a874-f7d05883a97c:trigger:front:n1:granted:token:1"
                    }
                }],
                "add_card_types": [],
                "add_keywords": ["Haste"],
                "add_subtypes": [],
                "colors": null,
                "creature_subtypes": null,
                "power": null,
                "remove_legendary": false,
                "schema_version": 1,
                "toughness": null
            },
            "keyword_duration": "zone_object",
            "origin": "event_object",
            "schema_version": 1,
            "temporary_keywords": []
        });
        assert!(is_copy_event_spec(&minion_reflector));
        let parsed = parse_copy_event_spec(&v6, &minion_reflector).unwrap();
        assert_eq!(parsed.origin, CopyEventOrigin::EventObject);
        assert_eq!(parsed.exception.base.add_keywords, vec![Keyword::Haste]);
        assert_eq!(parsed.exception.add_ability_fragments.len(), 1);
        assert!(parsed.pure_base_exception().is_none());

        let flameshadow = json!({
            "cleanup": "exile_next_end_step",
            "exception": {
                "add_ability_fragments": [],
                "add_card_types": [],
                "add_keywords": [],
                "add_subtypes": [],
                "colors": null,
                "creature_subtypes": null,
                "power": null,
                "remove_legendary": false,
                "schema_version": 1,
                "toughness": null
            },
            "keyword_duration": "zone_object",
            "origin": "event_object",
            "schema_version": 1,
            "temporary_keywords": ["Haste"]
        });
        let fs = parse_copy_event_spec(&v6, &flameshadow).unwrap();
        assert_eq!(fs.cleanup, Some(TokenCleanup::ExileAtEndStep));
        assert_eq!(fs.temporary_keywords, vec![Keyword::Haste]);
        assert_eq!(
            fs.effective_keyword_duration(),
            Some(TokenKeywordDuration::ZoneObject)
        );

        let miirym = json!({
            "cleanup": "none",
            "exception": {
                "add_ability_fragments": [],
                "add_card_types": [],
                "add_keywords": [],
                "add_subtypes": [],
                "colors": null,
                "creature_subtypes": null,
                "power": null,
                "remove_legendary": true,
                "schema_version": 1,
                "toughness": null
            },
            "keyword_duration": "zone_object",
            "origin": "event_object",
            "schema_version": 1,
            "temporary_keywords": []
        });
        let m = parse_copy_event_spec(&v6, &miirym).unwrap();
        assert!(m.exception.base.remove_legendary);
        assert!(m.pure_base_exception().is_some());

        let ratadrabik = json!({
            "cleanup": "none",
            "exception": {
                "add_ability_fragments": [],
                "add_card_types": [],
                "add_colors": ["B"],
                "add_keywords": [],
                "add_subtypes": ["zombie"],
                "colors": null,
                "creature_subtypes": null,
                "power": 2,
                "remove_legendary": true,
                "schema_version": 10,
                "toughness": 2
            },
            "keyword_duration": "zone_object",
            "origin": "event_object",
            "schema_version": 1,
            "temporary_keywords": []
        });
        let r = parse_copy_event_spec(&v6, &ratadrabik).unwrap();
        assert_eq!(r.exception.schema_version, 10);
        assert_eq!(r.exception.base.add_colors, vec![ManaColor::Black]);
        assert_eq!(r.exception.base.power, Some(2));
        assert_eq!(r.exception.base.toughness, Some(2));
    }

    #[test]
    fn parses_source_attachment_shapes_and_rejects_relation_mismatch() {
        let record = CardRecord::default();
        let program = CardProgram {
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        };
        let v6 = ctx(&record, &program, 6);

        let endless_evil = json!({
            "attachment_kind": "enchanted",
            "attachment_reference": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 2
            },
            "cleanup": "none",
            "exception": {
                "add_ability_fragments": [],
                "add_card_types": [],
                "add_keywords": [],
                "add_subtypes": [],
                "colors": null,
                "creature_subtypes": null,
                "power": 1,
                "remove_legendary": false,
                "schema_version": 1,
                "toughness": 1
            },
            "keyword_duration": "zone_object",
            "origin": "source_attachment",
            "schema_version": 3,
            "temporary_keywords": []
        });
        let ee = parse_copy_event_spec(&v6, &endless_evil).unwrap();
        assert_eq!(
            ee.origin,
            CopyEventOrigin::SourceAttachment(CopyAttachmentRef {
                attachment_kind: CopyAttachmentKind::Enchanted,
                required_card_type: CardType::Creature,
                schema_version: 2,
            })
        );
        assert_eq!(ee.exception.base.power, Some(1));
        assert_eq!(ee.exception.base.toughness, Some(1));

        let helm = json!({
            "attachment_kind": "equipped",
            "attachment_reference": {
                "kind": "source_attachment",
                "relation": "equipped_object",
                "required_card_type": "creature",
                "schema_version": 2
            },
            "cleanup": "none",
            "exception": {
                "add_ability_fragments": [],
                "add_card_types": [],
                "add_keywords": [],
                "add_subtypes": [],
                "colors": null,
                "creature_subtypes": null,
                "power": null,
                "remove_legendary": true,
                "schema_version": 1,
                "toughness": null
            },
            "keyword_duration": "zone_object",
            "origin": "source_attachment",
            "schema_version": 7,
            "temporary_keywords": ["Haste"]
        });
        assert!(parse_copy_event_spec(&v6, &helm).is_ok());

        let mechanized = json!({
            "attachment_kind": "enchanted",
            "attachment_reference": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "artifact",
                "schema_version": 2
            },
            "cleanup": "none",
            "exception": {
                "add_ability_fragments": [],
                "add_card_types": [],
                "add_keywords": [],
                "add_subtypes": [],
                "colors": null,
                "creature_subtypes": null,
                "power": null,
                "remove_legendary": false,
                "schema_version": 1,
                "toughness": null
            },
            "keyword_duration": "zone_object",
            "origin": "source_attachment",
            "schema_version": 10,
            "temporary_keywords": []
        });
        assert!(parse_copy_event_spec(&v6, &mechanized).is_ok());

        let mismatched = json!({
            "attachment_kind": "enchanted",
            "attachment_reference": {
                "kind": "source_attachment",
                "relation": "equipped_object",
                "required_card_type": "creature",
                "schema_version": 2
            },
            "cleanup": "none",
            "exception": {
                "schema_version": 1
            },
            "keyword_duration": "zone_object",
            "origin": "source_attachment",
            "schema_version": 3,
            "temporary_keywords": []
        });
        assert!(parse_copy_event_spec(&v6, &mismatched).is_err());
    }

    #[test]
    fn parses_event_spell_osgood_shape() {
        let record = CardRecord::default();
        let program = CardProgram {
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        };
        let v6 = ctx(&record, &program, 6);

        let osgood = json!({
            "cleanup": "none",
            "exception": {
                "add_ability_fragments": [],
                "add_card_types": [],
                "add_keywords": [],
                "add_subtypes": [],
                "colors": null,
                "creature_subtypes": null,
                "power": null,
                "remove_legendary": true,
                "schema_version": 1,
                "toughness": null
            },
            "keyword_duration": "zone_object",
            "origin": "event_spell",
            "schema_version": 4,
            "temporary_keywords": []
        });
        assert!(is_copy_event_spec(&osgood));
        let parsed = parse_copy_event_spec(&v6, &osgood).unwrap();
        assert_eq!(parsed.origin, CopyEventOrigin::EventSpell);
        assert_eq!(parsed.schema_version, 4);
        assert!(parsed.exception.base.remove_legendary);
    }

    #[test]
    fn parses_embalm_sv2_shape_and_rejects_missing_invariants() {
        let record = CardRecord::default();
        let program = CardProgram {
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        };
        let v6 = ctx(&record, &program, 6);

        let angel_of_sanctions = json!({
            "cleanup": "none",
            "creation_origin": "embalm",
            "exception": {
                "add_ability_fragments": [],
                "add_card_types": [],
                "add_keywords": [],
                "add_subtypes": ["zombie"],
                "colors": ["W"],
                "creature_subtypes": null,
                "power": null,
                "remove_legendary": false,
                "remove_mana_cost": true,
                "schema_version": 2,
                "toughness": null
            },
            "keyword_duration": "zone_object",
            "origin": "source",
            "schema_version": 2,
            "temporary_keywords": []
        });
        assert!(is_copy_event_spec(&angel_of_sanctions));
        let parsed = parse_copy_event_spec(&v6, &angel_of_sanctions).unwrap();
        assert_eq!(parsed.origin, CopyEventOrigin::SourceEmbalm);
        assert_eq!(parsed.creation_origin, Some(CopyCreationOrigin::Embalm));
        assert!(parsed.exception.remove_mana_cost);
        assert_eq!(
            parsed.exception.base.set_colors,
            Some(vec![ManaColor::White])
        );
        assert_eq!(
            parsed.exception.base.add_subtypes,
            vec!["zombie".to_string()]
        );
        assert!(parsed.pure_base_exception().is_none());

        let missing_creation_origin = json!({
            "cleanup": "none",
            "exception": { "remove_mana_cost": true, "schema_version": 2 },
            "keyword_duration": "zone_object",
            "origin": "source",
            "schema_version": 2,
            "temporary_keywords": []
        });
        assert!(parse_copy_event_spec(&v6, &missing_creation_origin).is_err());

        let false_remove_mana_cost = json!({
            "cleanup": "none",
            "creation_origin": "embalm",
            "exception": { "remove_mana_cost": false, "schema_version": 2 },
            "keyword_duration": "zone_object",
            "origin": "source",
            "schema_version": 2,
            "temporary_keywords": []
        });
        assert!(parse_copy_event_spec(&v6, &false_remove_mana_cost).is_err());
    }

    #[test]
    fn enforces_schema_v6_gate_and_strict_validation() {
        let record = CardRecord::default();
        let program = CardProgram {
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        };
        let v5 = ctx(&record, &program, 5);
        let v6 = ctx(&record, &program, 6);

        let valid = json!({
            "cleanup": "none",
            "exception": { "schema_version": 1 },
            "keyword_duration": "zone_object",
            "origin": "event_object",
            "schema_version": 1,
            "temporary_keywords": []
        });
        assert!(
            parse_copy_event_spec(&v5, &valid)
                .unwrap_err()
                .message
                .contains("schema-v6")
        );
        assert!(parse_copy_event_spec(&v6, &valid).is_ok());

        let dup_kw = json!({
            "cleanup": "none",
            "exception": { "schema_version": 1 },
            "keyword_duration": "zone_object",
            "origin": "event_object",
            "schema_version": 1,
            "temporary_keywords": ["Haste", "Haste"]
        });
        assert!(parse_copy_event_spec(&v6, &dup_kw).is_err());

        let unknown_key = json!({
            "cleanup": "none",
            "exception": { "schema_version": 1 },
            "extra": true,
            "keyword_duration": "zone_object",
            "origin": "event_object",
            "schema_version": 1,
            "temporary_keywords": []
        });
        assert!(parse_copy_event_spec(&v6, &unknown_key).is_err());
    }
}
