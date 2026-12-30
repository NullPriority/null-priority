//! Project legacy execution provenance for an actual committed fixed damage spell.

use std::io;

use _quorune_rules_native::game::artifacts::Catalog;
use serde_json::{Value, json, value::to_raw_value};

use super::{malformed, unsupported};
use crate::{
    GameRecordDirectory, checkpoint_io::sha256_hex, fingerprint::write_value,
    prepared_rules::PreparedCardPrograms,
};

pub(super) struct ResolvedProgram {
    pub card: String,
    pub ability: String,
    pub amount: u32,
}

pub(super) struct ProgramUse {
    pub card: String,
    pub card_fingerprint: String,
    pub execution: Value,
}

pub(super) struct VerifiedSemantics {
    pub prepared: PreparedCardPrograms,
    pub source: Value,
}

pub(super) fn load_verified_semantics(
    directory: &GameRecordDirectory,
    manifest: &Value,
) -> io::Result<VerifiedSemantics> {
    let registry = manifest["semantics_fingerprint"]
        .as_str()
        .ok_or_else(|| malformed("stock registry identity"))?;
    let source_bytes = directory.read_semantics()?;
    let pins = to_raw_value(&manifest["card_programs"]).map_err(io::Error::other)?;
    let prepared = PreparedCardPrograms::prepare(&source_bytes, registry, &pins)?;
    let source: Value = serde_json::from_slice(&source_bytes).map_err(io::Error::other)?;
    Ok(VerifiedSemantics { prepared, source })
}

pub(super) fn resolved_fixed_damage(
    directory: &GameRecordDirectory,
    manifest: &Value,
    catalog: &Catalog,
    actual: &ResolvedProgram,
) -> io::Result<ProgramUse> {
    let source = catalog
        .card(&actual.card)
        .ok_or_else(|| malformed("native resolved definition"))?;
    let semantics = load_verified_semantics(directory, manifest)?;
    let verified_ability = semantics.prepared.ability(&actual.ability).ok_or_else(|| {
        unsupported("resolved ability is absent from the verified stock card program")
    })?;
    let [effect] = verified_ability.effects() else {
        return Err(unsupported(
            "historical provenance for an unconverted multi-instruction effect",
        ));
    };
    let observed_effect: Value =
        serde_json::from_str(effect.descriptor().get()).map_err(io::Error::other)?;
    let actual_effect =
        json!({"op":"damage","source":"$source","target":"$target.0","amount":actual.amount});
    if effect.operation() != "damage" || observed_effect != actual_effect {
        return Err(unsupported(
            "committed native damage has no matching pinned stock instruction",
        ));
    }
    let card = &semantics.source["card_programs"][&actual.card];
    let ability = &semantics.source["programs"][&actual.ability];
    let card_fingerprint = semantics
        .prepared
        .card_fingerprint(&actual.card)
        .ok_or_else(|| malformed("verified stock card fingerprint"))?;
    if card["oracle_source_hash"] != source.source.oracle_source_hash
        || card["rulings_source_hash"] != source.source.rulings_source_hash
        || ability["oracle_id"] != actual.card
        || ability["key"] != actual.ability
        || ability["active_zone"] != "stack"
        || ability["destination"] != "graveyard"
        || ability["requires_arbiter"] != false
        || ability["trust_level"] != "trusted"
        || !ability["event_condition"].is_null()
        || ability["handlers"]
            .as_array()
            .is_none_or(|items| !items.is_empty())
    {
        return Err(unsupported(
            "native resolution differs from its stock source and fixed effect envelope",
        ));
    }
    let trust = &manifest["runtime_trust"];
    let closure = &ability["capability_closure"];
    let card_trust = &card["trust_closure"];
    let (handler_fingerprint, handler_inventory) = verify_inventory(
        trust,
        "semantic_handler_inventory",
        "semantic_handler_registry_fingerprint",
    )?;
    let (component_fingerprint, _) = verify_inventory(
        trust,
        "runtime_component_inventory",
        "runtime_component_registry_fingerprint",
    )?;
    let handler = handler_inventory
        .iter()
        .filter(|candidate| candidate["operation"] == effect.operation())
        .collect::<Vec<_>>();
    let [handler] = handler.as_slice() else {
        return Err(unsupported(
            "fixed stock damage cannot bind one registered handler",
        ));
    };
    let mut declared: Vec<String> =
        serde_json::from_value(ability["capability_dependencies"].clone())
            .map_err(io::Error::other)?;
    declared.sort();
    if declared.windows(2).any(|equal| equal[0] == equal[1]) {
        return Err(malformed("duplicate stock capability dependency"));
    }
    if trust["schema_version"] != 2
        || closure["profile"] != "commander_review"
        || closure["trusted"] != true
        || closure["blockers"] != json!([])
        || closure["registry_fingerprint"] != trust["capability_registry_fingerprint"]
        || closure["evidence_fingerprint"] != trust["capability_evidence_fingerprint"]
        || closure["requested"] != json!(declared)
        || card_trust["trust_basis"] != "capability_closed"
        || handler["capability_dependencies"] != json!([])
    {
        return Err(unsupported(
            "unconverted stock fixed damage binding profile or declared capability scope",
        ));
    }
    let ordinary_ability = ability["ability_id"]
        .as_str()
        .ok_or_else(|| malformed("stock ability id"))?;
    let version = ability["version"]
        .as_u64()
        .ok_or_else(|| malformed("stock ability version"))?;
    let handler_id = handler["handler_id"]
        .as_str()
        .ok_or_else(|| malformed("stock damage handler id"))?;
    let binding = json!({
        "ability_id":ordinary_ability,"semantic_key":actual.ability,"profile":closure["profile"],
        "capability_registry_fingerprint":closure["registry_fingerprint"],
        "capability_evidence_fingerprint":closure["evidence_fingerprint"],
        "semantic_handler_registry_fingerprint":handler_fingerprint,"runtime_component_registry_fingerprint":component_fingerprint,
        "declared_capabilities":declared,"required_registered_capabilities":handler["capability_dependencies"],
        "semantic_handlers":[handler],"runtime_components":[],"unregistered_legacy_operations":[],
        "capability_closure":closure,"compatibility_path":false,"blockers":[],"strict":true,
    });
    let execution = json!({
        "card_program_fingerprint":card_fingerprint, "card_program_trust_basis":card_trust["trust_basis"],
        "card_program_trust_closure_fingerprint":card_trust["fingerprint"],
        "runtime_binding_fingerprint":canonical_digest(&binding)?,
        "runtime_capability_closure_fingerprint":closure["fingerprint"],
        "semantic_handler_ids":[handler_id],"runtime_component_ids":[],
        "legacy_compatibility":false,"builtin":false,"key":actual.ability,"oracle_id":actual.card,"version":version,
    });
    Ok(ProgramUse {
        card: actual.card.clone(),
        card_fingerprint: card_fingerprint.to_owned(),
        execution,
    })
}

fn verify_inventory<'a>(
    trust: &'a Value,
    list: &str,
    fingerprint: &str,
) -> io::Result<(&'a str, &'a [Value])> {
    let claimed = trust[fingerprint]
        .as_str()
        .ok_or_else(|| malformed("stock runtime inventory fingerprint"))?;
    let handlers = trust[list]
        .as_array()
        .ok_or_else(|| malformed("stock runtime inventory"))?;
    if canonical_digest(&json!({"schema_version":1,"handlers":handlers}))? != claimed {
        return Err(malformed("stock runtime inventory checksum mismatch"));
    }
    Ok((claimed, handlers.as_slice()))
}

fn canonical_digest(value: &Value) -> io::Result<String> {
    let raw = to_raw_value(value).map_err(io::Error::other)?;
    let mut canonical = String::new();
    write_value(&mut canonical, &raw).map_err(|_| malformed("stock canonical runtime metadata"))?;
    Ok(sha256_hex(canonical.as_bytes()))
}
