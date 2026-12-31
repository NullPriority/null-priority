//! Attachment-return, attached-death reattachment, and linked graveyard aura
//! extended `reanimate` specs extracted verbatim from `w8_reanimate_ext.rs`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringError, LoweringResult, exact_bool, exact_keys as has_exact_keys, exact_str, exact_u32,
    require_v6_version_paren as require_v6,
};
use crate::lowering::instructions::zone_moves::reanimation_reanimate_ext::{
    REF_TARGET_0, ReanimateExtSpec, parse_inner_sv, require_obj, require_sentinel,
};

pub(crate) const REF_CARD: &str = "$card";
pub(crate) const REF_SOURCE: &str = "$source";
pub(crate) const REF_CONTEXT_OBJECT_IDENTITY: &str = "$context.card_object_identity";
pub(crate) const REF_ATTACHMENT_DEPARTURE_SOURCE: &str = "$attachment_departure.source";
pub(crate) const REF_CONTEXT_ATTACHMENT_DEPARTURE_SOURCE: &str = "$context.attachment_departure_source";
pub(crate) const REF_CONTEXT_DEATH_BATTLEFIELD_ARRIVALS: &str = "$context.death_battlefield_arrivals";

pub(crate) const EVENT_CODE_AURA_LINKED_GY_RETURN: &str = "aura.linked_graveyard_return";
pub(crate) const LINK_ANNOTATION_GY_AURA_CREATURE: &str = "linked_graveyard_aura_creature";

const ATTACHMENT_RETURN_KEYS: &[&str] = &[
    "attachment_return",
    "op",
    "phase",
    "schema_version",
    "source",
];
const ATTACHMENT_RETURN_INNER_KEYS: &[&str] =
    &["graveyard_scope", "schema_version", "timing", "transformed"];
const ATTACHED_DEATH_REATTACHMENT_KEYS: &[&str] = &[
    "arrivals",
    "attached_death_reattachment_version",
    "aura",
    "op",
    "stage",
];

const PREPARE_GY_AURA_KEYS: &[&str] = &["aura", "card", "op"];
const REANIMATE_ATTACHED_AURA_KEYS: &[&str] = &[
    "aura",
    "aura_incarnation",
    "event_code",
    "link_annotation",
    "op",
];
const REANIMATE_ATTACHED_AURA_LINKED_KEYS: &[&str] = &[
    "aura",
    "aura_incarnation",
    "card",
    "linked_enchantment_entry_version",
    "op",
];

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub(crate) enum AttachmentReturnGraveyardScope {
    Any,
    Controller,
}

/// Timing for `attachment_return`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub(crate) enum AttachmentReturnTiming {
    Immediate,
    NextEndStep,
}

/// Strict parsed `reanimate` instruction carrying `attachment_return` (`schema_version = 7`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub(crate) struct AttachmentReturnSpec {
    pub(crate) inner_schema_version: u16,
    pub(crate) nested_schema_version: u16,
    pub(crate) graveyard_scope: AttachmentReturnGraveyardScope,
    pub(crate) timing: AttachmentReturnTiming,
    pub(crate) transformed: bool,
}

/// Strict parsed `reanimate` instruction carrying `attached_death_reattachment_version = 1`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub(crate) struct AttachedDeathReattachmentSpec {
    pub(crate) version: u32,
    pub(crate) stage_creature: bool,
}

/// Strict parsed `prepare_graveyard_creature_aura` (Animate Dead).
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub(crate) struct PrepareGraveyardCreatureAuraSpec;

/// Variant of `reanimate_attached_creature_aura`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub(crate) enum ReanimateAttachedCreatureAuraKind {
    /// Animate Dead trigger form (`event_code`, `link_annotation`).
    TriggeredLinkedReturn,
    /// Necromancy form (`card: "$target.0"`, `linked_enchantment_entry_version: 1`).
    LinkedEnchantmentEntry { version: u32 },
}

/// Strict parsed `reanimate_attached_creature_aura`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub(crate) struct ReanimateAttachedCreatureAuraSpec {
    pub(crate) kind: ReanimateAttachedCreatureAuraKind,
}

/// Strictly parse an `attachment_return` `reanimate` instruction (`schema_version = 7`).
pub(crate) fn parse_attachment_return(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<AttachmentReturnSpec> {
    require_v6(schema_version, "reanimate.attachment_return")?;
    if !has_exact_keys(map, ATTACHMENT_RETURN_KEYS) {
        return Err(LoweringError::native(format!(
            "reanimate.attachment_return must have exact keys {ATTACHMENT_RETURN_KEYS:?}"
        )));
    }
    require_sentinel(&map["op"], "reanimate", "op")?;
    require_sentinel(&map["phase"], "start", "reanimate.phase")?;
    require_sentinel(
        &map["source"],
        REF_ATTACHMENT_DEPARTURE_SOURCE,
        "reanimate.source",
    )?;
    let inner_sv = parse_inner_sv(&map["schema_version"], "reanimate.schema_version")?;
    if inner_sv != 7 {
        return Err(LoweringError::native(format!(
            "reanimate.attachment_return requires schema_version 7 (got {inner_sv})"
        )));
    }
    let nested = require_obj(&map["attachment_return"], "reanimate.attachment_return")?;
    if !has_exact_keys(nested, ATTACHMENT_RETURN_INNER_KEYS) {
        return Err(LoweringError::native(format!(
            "reanimate.attachment_return payload must have exact keys {ATTACHMENT_RETURN_INNER_KEYS:?}"
        )));
    }
    let nested_sv = parse_inner_sv(
        &nested["schema_version"],
        "reanimate.attachment_return.schema_version",
    )?;
    if nested_sv != 1 && nested_sv != 2 {
        return Err(LoweringError::native(format!(
            "unsupported reanimate.attachment_return.schema_version {nested_sv} (expected 1 or 2)"
        )));
    }
    let graveyard_scope = match exact_str(
        &nested["graveyard_scope"],
        "reanimate.attachment_return.graveyard_scope",
    )? {
        "any" => AttachmentReturnGraveyardScope::Any,
        "controller" => AttachmentReturnGraveyardScope::Controller,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported attachment_return.graveyard_scope `{other}`"
            )));
        }
    };
    let timing = match exact_str(&nested["timing"], "reanimate.attachment_return.timing")? {
        "immediate" => AttachmentReturnTiming::Immediate,
        "next_end_step" => AttachmentReturnTiming::NextEndStep,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported attachment_return.timing `{other}`"
            )));
        }
    };
    let transformed = exact_bool(
        &nested["transformed"],
        "reanimate.attachment_return.transformed",
    )?;

    // The nested version carries the destination. Validate the complete
    // tuple before lowering drops that version. Otherwise e.g. v1 any /
    // immediate / false silently aliases v2's return-to-hand instruction.
    if !matches!(
        (nested_sv, graveyard_scope, timing, transformed),
        (
            1,
            AttachmentReturnGraveyardScope::Controller,
            AttachmentReturnTiming::Immediate,
            false
        ) | (
            1,
            AttachmentReturnGraveyardScope::Any,
            AttachmentReturnTiming::NextEndStep,
            false
        ) | (
            1,
            AttachmentReturnGraveyardScope::Any,
            AttachmentReturnTiming::Immediate,
            true
        ) | (
            2,
            AttachmentReturnGraveyardScope::Any,
            AttachmentReturnTiming::Immediate,
            false
        )
    ) {
        return Err(LoweringError::native(format!(
            "unsupported attachment_return tuple version={nested_sv} scope={graveyard_scope:?} timing={timing:?} transformed={transformed}"
        )));
    }

    Ok(AttachmentReturnSpec {
        inner_schema_version: inner_sv,
        nested_schema_version: nested_sv,
        graveyard_scope,
        timing,
        transformed,
    })
}

/// Strictly parse an `attached_death_reattachment_version` `reanimate` instruction (Gift of Immortality).
pub(crate) fn parse_attached_death_reattachment(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<AttachedDeathReattachmentSpec> {
    require_v6(
        schema_version,
        "reanimate.attached_death_reattachment_version",
    )?;
    if !has_exact_keys(map, ATTACHED_DEATH_REATTACHMENT_KEYS) {
        return Err(LoweringError::native(format!(
            "reanimate.attached_death_reattachment_version must have exact keys {ATTACHED_DEATH_REATTACHMENT_KEYS:?}"
        )));
    }
    require_sentinel(&map["op"], "reanimate", "op")?;
    require_sentinel(
        &map["arrivals"],
        REF_CONTEXT_DEATH_BATTLEFIELD_ARRIVALS,
        "reanimate.arrivals",
    )?;
    require_sentinel(
        &map["aura"],
        REF_CONTEXT_ATTACHMENT_DEPARTURE_SOURCE,
        "reanimate.aura",
    )?;
    require_sentinel(&map["stage"], "creature", "reanimate.stage")?;
    let version = exact_u32(
        &map["attached_death_reattachment_version"],
        "reanimate.attached_death_reattachment_version",
    )?;
    if version != 1 {
        return Err(LoweringError::native(format!(
            "unsupported attached_death_reattachment_version {version} (expected 1)"
        )));
    }
    Ok(AttachedDeathReattachmentSpec {
        version,
        stage_creature: true,
    })
}

/// Strictly parse `prepare_graveyard_creature_aura` or `reanimate_attached_creature_aura`.
pub(crate) fn parse_linked_aura_reanimate_op(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<ReanimateExtSpec> {
    require_v6(schema_version, "linked_aura_reanimate_op")?;
    let op = exact_str(&map["op"], "op")?;
    match op {
        "prepare_graveyard_creature_aura" => {
            if !has_exact_keys(map, PREPARE_GY_AURA_KEYS) {
                return Err(LoweringError::native(format!(
                    "prepare_graveyard_creature_aura must have exact keys {PREPARE_GY_AURA_KEYS:?}"
                )));
            }
            require_sentinel(
                &map["aura"],
                REF_CARD,
                "prepare_graveyard_creature_aura.aura",
            )?;
            require_sentinel(
                &map["card"],
                REF_TARGET_0,
                "prepare_graveyard_creature_aura.card",
            )?;
            Ok(ReanimateExtSpec::PrepareGraveyardCreatureAura(
                PrepareGraveyardCreatureAuraSpec,
            ))
        }
        "reanimate_attached_creature_aura" => {
            if has_exact_keys(map, REANIMATE_ATTACHED_AURA_KEYS) {
                require_sentinel(
                    &map["aura"],
                    REF_SOURCE,
                    "reanimate_attached_creature_aura.aura",
                )?;
                require_sentinel(
                    &map["aura_incarnation"],
                    REF_CONTEXT_OBJECT_IDENTITY,
                    "reanimate_attached_creature_aura.aura_incarnation",
                )?;
                require_sentinel(
                    &map["event_code"],
                    EVENT_CODE_AURA_LINKED_GY_RETURN,
                    "reanimate_attached_creature_aura.event_code",
                )?;
                require_sentinel(
                    &map["link_annotation"],
                    LINK_ANNOTATION_GY_AURA_CREATURE,
                    "reanimate_attached_creature_aura.link_annotation",
                )?;
                Ok(ReanimateExtSpec::ReanimateAttachedCreatureAura(
                    ReanimateAttachedCreatureAuraSpec {
                        kind: ReanimateAttachedCreatureAuraKind::TriggeredLinkedReturn,
                    },
                ))
            } else if has_exact_keys(map, REANIMATE_ATTACHED_AURA_LINKED_KEYS) {
                require_sentinel(
                    &map["aura"],
                    REF_SOURCE,
                    "reanimate_attached_creature_aura.aura",
                )?;
                require_sentinel(
                    &map["aura_incarnation"],
                    REF_CONTEXT_OBJECT_IDENTITY,
                    "reanimate_attached_creature_aura.aura_incarnation",
                )?;
                require_sentinel(
                    &map["card"],
                    REF_TARGET_0,
                    "reanimate_attached_creature_aura.card",
                )?;
                let version = exact_u32(
                    &map["linked_enchantment_entry_version"],
                    "reanimate_attached_creature_aura.linked_enchantment_entry_version",
                )?;
                if version != 1 {
                    return Err(LoweringError::native(format!(
                        "unsupported linked_enchantment_entry_version {version} (expected 1)"
                    )));
                }
                Ok(ReanimateExtSpec::ReanimateAttachedCreatureAura(
                    ReanimateAttachedCreatureAuraSpec {
                        kind: ReanimateAttachedCreatureAuraKind::LinkedEnchantmentEntry { version },
                    },
                ))
            } else {
                Err(LoweringError::native(
                    "reanimate_attached_creature_aura keys do not match triggered or linked-entry shape",
                ))
            }
        }
        other => Err(LoweringError::native(format!(
            "unsupported linked aura reanimate op `{other}`"
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(value: Value) -> Map<String, Value> {
        value.as_object().expect("test JSON object").clone()
    }

    #[test]
    fn reanimate_attachment_return_requires_a_supported_destination_tuple() {
        // Template contract from attachment_source_return_model.py. This is
        // the full cross product, including tuples which used to collapse.
        let mut admitted = 0;
        for version in [1_u16, 2] {
            for scope in ["any", "controller"] {
                for timing in ["immediate", "next_end_step"] {
                    for transformed in [false, true] {
                        let input = as_map(json!({
                            "op": "reanimate", "schema_version": 7, "phase": "start",
                            "source": "$attachment_departure.source",
                            "attachment_return": {
                                "schema_version": version,
                                "graveyard_scope": scope,
                                "timing": timing,
                                "transformed": transformed,
                            }
                        }));
                        let accepted = matches!(
                            (version, scope, timing, transformed),
                            (1, "controller", "immediate", false)
                                | (1, "any", "next_end_step", false)
                                | (1, "any", "immediate", true)
                                | (2, "any", "immediate", false)
                        );
                        let parsed = parse_attachment_return(&input, 6);
                        assert_eq!(parsed.is_ok(), accepted, "bad admission for {input:?}");
                        if let Ok(spec) = parsed {
                            admitted += 1;
                            assert_eq!(spec.nested_schema_version, version);
                            assert_eq!(spec.transformed, transformed);
                        }
                        assert!(parse_attachment_return(&input, 5).is_err());
                    }
                }
            }
        }
        assert_eq!(admitted, 4);
    }

    #[test]
    fn attachment_return_and_reattachment_parse_strictly() {
        let endless_evil = as_map(json!({
            "attachment_return": {
                "graveyard_scope": "any",
                "schema_version": 2,
                "timing": "immediate",
                "transformed": false
            },
            "op": "reanimate",
            "phase": "start",
            "schema_version": 7,
            "source": "$attachment_departure.source"
        }));
        let parsed = parse_attachment_return(&endless_evil, 6).unwrap();
        assert_eq!(parsed.nested_schema_version, 2);
        assert_eq!(parsed.graveyard_scope, AttachmentReturnGraveyardScope::Any);
        assert_eq!(parsed.timing, AttachmentReturnTiming::Immediate);
        assert!(!parsed.transformed);

        let ghoulish = as_map(json!({
            "attachment_return": {
                "graveyard_scope": "any",
                "schema_version": 1,
                "timing": "next_end_step",
                "transformed": false
            },
            "op": "reanimate",
            "phase": "start",
            "schema_version": 7,
            "source": "$attachment_departure.source"
        }));
        assert_eq!(
            parse_attachment_return(&ghoulish, 6).unwrap().timing,
            AttachmentReturnTiming::NextEndStep
        );

        let screams = as_map(json!({
            "attachment_return": {
                "graveyard_scope": "controller",
                "schema_version": 1,
                "timing": "immediate",
                "transformed": false
            },
            "op": "reanimate",
            "phase": "start",
            "schema_version": 7,
            "source": "$attachment_departure.source"
        }));
        assert_eq!(
            parse_attachment_return(&screams, 6)
                .unwrap()
                .graveyard_scope,
            AttachmentReturnGraveyardScope::Controller
        );

        let gift = as_map(json!({
            "arrivals": "$context.death_battlefield_arrivals",
            "attached_death_reattachment_version": 1,
            "aura": "$context.attachment_departure_source",
            "op": "reanimate",
            "stage": "creature"
        }));
        assert_eq!(
            parse_attached_death_reattachment(&gift, 6).unwrap().version,
            1
        );

        let bad_phase = as_map(json!({
            "attachment_return": {
                "graveyard_scope": "any",
                "schema_version": 2,
                "timing": "immediate",
                "transformed": false
            },
            "op": "reanimate",
            "phase": "end",
            "schema_version": 7,
            "source": "$attachment_departure.source"
        }));
        assert!(parse_attachment_return(&bad_phase, 6).is_err());
    }

    #[test]
    fn linked_aura_reanimate_specs_parse_strictly() {
        let animate_dead_prep = as_map(json!({
            "aura": "$card",
            "card": "$target.0",
            "op": "prepare_graveyard_creature_aura"
        }));
        assert!(matches!(
            parse_linked_aura_reanimate_op(&animate_dead_prep, 6).unwrap(),
            ReanimateExtSpec::PrepareGraveyardCreatureAura(_)
        ));

        let animate_dead_trig = as_map(json!({
            "aura": "$source",
            "aura_incarnation": "$context.card_object_identity",
            "event_code": "aura.linked_graveyard_return",
            "link_annotation": "linked_graveyard_aura_creature",
            "op": "reanimate_attached_creature_aura"
        }));
        assert!(matches!(
            parse_linked_aura_reanimate_op(&animate_dead_trig, 6).unwrap(),
            ReanimateExtSpec::ReanimateAttachedCreatureAura(ReanimateAttachedCreatureAuraSpec {
                kind: ReanimateAttachedCreatureAuraKind::TriggeredLinkedReturn
            })
        ));

        let necromancy = as_map(json!({
            "aura": "$source",
            "aura_incarnation": "$context.card_object_identity",
            "card": "$target.0",
            "linked_enchantment_entry_version": 1,
            "op": "reanimate_attached_creature_aura"
        }));
        assert!(matches!(
            parse_linked_aura_reanimate_op(&necromancy, 6).unwrap(),
            ReanimateExtSpec::ReanimateAttachedCreatureAura(ReanimateAttachedCreatureAuraSpec {
                kind: ReanimateAttachedCreatureAuraKind::LinkedEnchantmentEntry { version: 1 }
            })
        ));

        let bad_link = as_map(json!({
            "aura": "$source",
            "aura_incarnation": "$context.card_object_identity",
            "card": "$target.0",
            "linked_enchantment_entry_version": 99,
            "op": "reanimate_attached_creature_aura"
        }));
        assert!(parse_linked_aura_reanimate_op(&bad_link, 6).is_err());
    }
}
