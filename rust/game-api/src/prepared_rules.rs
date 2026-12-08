//! Match-local index of the CardPrograms pinned by a Game Record.

mod wire;

use crate::GameRecordDirectory;
use serde::Deserialize;
use serde_json::value::RawValue;
use std::{collections::BTreeMap, io};
use wire::{Object, field, hash_fields, hash_joined, object, require_hash};

/// A verified copy of the saved catalog for this match. Callers still own
/// executable capability and runtime admission for each rule they use.
pub struct PreparedCardPrograms {
    fingerprint: String,
    abilities: Vec<PreparedAbility>,
    keys: BTreeMap<String, usize>,
    cards: BTreeMap<String, CardQueries>,
    foreign_activation: bool,
}

struct CardQueries {
    fingerprint: String,
    windows: BTreeMap<String, BTreeMap<String, Vec<usize>>>,
}

pub struct PreparedAbility {
    key: String,
    effects: Vec<PreparedEffect>,
    foreign_activation: bool,
}

impl PreparedAbility {
    pub fn key(&self) -> &str {
        &self.key
    }

    pub fn effects(&self) -> &[PreparedEffect] {
        &self.effects
    }
}

pub struct PreparedEffect {
    operation: String,
    wire: Box<RawValue>,
    fixed_mana: Option<FixedManaProduction>,
}

/// A fixed mana leaf without retention or spend restrictions.
pub struct FixedManaProduction {
    pub color: char,
    pub amount: u64,
}

impl PreparedEffect {
    pub fn operation(&self) -> &str {
        &self.operation
    }

    /// Retain printed ordering inside descriptors such as mode maps.
    pub fn descriptor(&self) -> &RawValue {
        &self.wire
    }

    pub fn fixed_mana(&self) -> Option<&FixedManaProduction> {
        self.fixed_mana.as_ref()
    }
}

#[derive(Deserialize)]
struct SavedCatalog<'a> {
    schema_version: u64,
    card_program_schema_version: Option<u64>,
    include_builtin_packs: Option<bool>,
    runtime_handler_compatibility_enabled: bool,
    #[serde(borrow)]
    programs: &'a RawValue,
    #[serde(borrow)]
    card_programs: &'a RawValue,
}

#[derive(Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
struct TrustPin<'a> {
    #[serde(borrow)]
    fingerprint: &'a str,
    #[serde(borrow)]
    trust_closure_fingerprint: &'a str,
    #[serde(borrow)]
    trust_basis: &'a str,
    strict_capability_ready: bool,
}

#[derive(Deserialize)]
struct ManifestCards<'a> {
    schema_version: u64,
    #[serde(borrow)]
    fingerprints: BTreeMap<String, &'a str>,
    #[serde(borrow)]
    trust: BTreeMap<String, TrustPin<'a>>,
}

impl PreparedCardPrograms {
    pub fn open(record: &GameRecordDirectory) -> io::Result<Self> {
        let manifest = record.read_manifest()?;
        let state = record.read_semantics()?;
        let identity = manifest["semantics_fingerprint"]
            .as_str()
            .ok_or_else(|| invalid("The record has no semantic registry fingerprint"))?;
        let pins = serde_json::value::to_raw_value(&manifest["card_programs"])
            .map_err(io::Error::other)?;
        Self::prepare(&state, identity, &pins)
    }

    fn prepare(bytes: &[u8], fingerprint: &str, pins: &RawValue) -> io::Result<Self> {
        let saved: SavedCatalog<'_> = serde_json::from_slice(bytes).map_err(io::Error::other)?;
        let mut programs = object(saved.programs)?;
        let cards = object(saved.card_programs)?;
        let synthetic_empty_v1 = saved.schema_version == 1
            && saved.include_builtin_packs != Some(true)
            && cards.is_empty()
            && programs.is_empty();
        if saved.runtime_handler_compatibility_enabled
            || (!synthetic_empty_v1
                && (saved.schema_version != 3
                    || saved.card_program_schema_version != Some(2)
                    || saved.include_builtin_packs != Some(false)))
        {
            return Err(invalid(
                "The record does not pin a complete supported rules catalog",
            ));
        }
        let schema = RawValue::from_string("1".into()).expect("constant JSON");
        let observed_fingerprint = hash_fields(&BTreeMap::from([
            ("schema_version".into(), schema.as_ref()),
            ("programs".into(), saved.programs),
        ]))?;
        require_hash(
            fingerprint,
            &observed_fingerprint,
            "Semantic registry fingerprint mismatch",
        )?;

        let mut prepared = Self {
            fingerprint: observed_fingerprint,
            abilities: Vec::with_capacity(programs.len()),
            keys: BTreeMap::new(),
            cards: BTreeMap::new(),
            foreign_activation: false,
        };
        if synthetic_empty_v1 && pins.get() == "null" {
            return Ok(prepared);
        }
        let mut pins: ManifestCards<'_> =
            serde_json::from_str(pins.get()).map_err(io::Error::other)?;
        if pins.schema_version != 2 {
            return Err(invalid("The manifest does not pin CardProgram V2"));
        }
        for (oracle, saved) in cards {
            let declared = pins
                .fingerprints
                .remove(&oracle)
                .ok_or_else(|| invalid("The manifest is missing a CardProgram fingerprint"))?;
            let trust = pins
                .trust
                .remove(&oracle)
                .ok_or_else(|| invalid("The manifest is missing a CardProgram trust pin"))?;
            let card = prepared.index_card(&oracle, saved, &mut programs, declared, trust)?;
            prepared.cards.insert(oracle, card);
        }
        if !programs.is_empty() || !pins.fingerprints.is_empty() || !pins.trust.is_empty() {
            return Err(invalid(
                "CardPrograms, semantic programs, and manifest pins have different coverage",
            ));
        }
        Ok(prepared)
    }

    fn index_card(
        &mut self,
        oracle: &str,
        saved: &RawValue,
        programs: &mut Object<'_>,
        declared: &str,
        trust: TrustPin<'_>,
    ) -> io::Result<CardQueries> {
        let mut fields = object(saved)?;
        let fingerprint = wire::text(
            fields
                .remove("fingerprint")
                .ok_or_else(|| invalid("CardProgram is missing its fingerprint"))?,
        )?;
        if wire::text(field(&fields, "oracle_id")?)? != oracle
            || field(&fields, "schema_version")?.get() != "2"
        {
            return Err(invalid("CardProgram identity or schema mismatch"));
        }
        require_hash(
            &fingerprint,
            declared,
            "CardProgram fingerprint differs from the manifest",
        )?;
        require_hash(
            &fingerprint,
            &hash_fields(&fields)?,
            "CardProgram fingerprint does not verify",
        )?;
        verify_trust(&fields, &fingerprint, trust)?;

        let abilities: Vec<&RawValue> =
            serde_json::from_str(field(&fields, "abilities")?.get()).map_err(io::Error::other)?;
        let mut semantic_abilities = Vec::with_capacity(abilities.len());
        let mut windows: BTreeMap<String, BTreeMap<String, Vec<usize>>> = BTreeMap::new();
        for ability in abilities {
            let mut ability_fields = object(ability)?;
            let (event, zone, program) =
                prepare_ability(&mut ability_fields, field(&fields, "oracle_id")?, programs)?;
            let index = self.abilities.len();
            if self.keys.insert(program.key.clone(), index).is_some() {
                return Err(invalid("A semantic key has multiple CardProgram owners"));
            }
            self.foreign_activation |= event == "activate" && program.foreign_activation;
            self.abilities.push(program);
            windows
                .entry(zone)
                .or_default()
                .entry(event)
                .or_default()
                .push(index);
            semantic_abilities.push(ability_fields);
        }
        let semantic = hash_joined(
            &semantic_abilities,
            field(&fields, "faces")?,
            field(&fields, "residuals")?,
        )?;
        require_hash(
            &wire::text(field(&fields, "semantic_hash")?)?,
            &semantic,
            "Semantic CardProgram fingerprint mismatch",
        )?;
        Ok(CardQueries {
            fingerprint,
            windows,
        })
    }

    pub fn fingerprint(&self) -> &str {
        &self.fingerprint
    }

    pub fn card_count(&self) -> usize {
        self.cards.len()
    }

    pub fn ability_count(&self) -> usize {
        self.abilities.len()
    }

    pub fn may_offer_foreign_activation(&self) -> bool {
        self.foreign_activation
    }

    pub fn card_fingerprint(&self, oracle: &str) -> Option<&str> {
        self.cards.get(oracle).map(|card| card.fingerprint.as_str())
    }

    pub fn ability(&self, key: &str) -> Option<&PreparedAbility> {
        self.keys.get(key).map(|index| &self.abilities[*index])
    }

    pub fn abilities_in_window(
        &self,
        oracle: &str,
        zone: &str,
        event: &str,
    ) -> impl Iterator<Item = &PreparedAbility> {
        self.cards
            .get(oracle)
            .and_then(|card| card.windows.get(zone))
            .and_then(|events| events.get(event))
            .into_iter()
            .flatten()
            .map(|index| &self.abilities[*index])
    }
}

fn verify_trust(card: &Object<'_>, fingerprint: &str, expected: TrustPin<'_>) -> io::Result<()> {
    let mut closure = object(field(card, "trust_closure")?)?;
    let proof = wire::text(
        closure
            .remove("fingerprint")
            .ok_or_else(|| invalid("CardProgram trust closure is missing its fingerprint"))?,
    )?;
    require_hash(
        &proof,
        &hash_fields(&closure)?,
        "CardProgram trust-closure fingerprint mismatch",
    )?;
    if expected.fingerprint != fingerprint
        || expected.trust_closure_fingerprint != proof
        || expected.trust_basis != wire::text(field(&closure, "trust_basis")?)?
        || field(&closure, "strict_capability_ready")?.get()
            != if expected.strict_capability_ready {
                "true"
            } else {
                "false"
            }
        || !wire::same(
            field(card, "capability_dependencies")?,
            field(&closure, "capability_dependencies")?,
        )?
    {
        return Err(invalid(
            "CardProgram trust closure differs from the manifest or its dependencies",
        ));
    }
    Ok(())
}

fn prepare_ability(
    ability: &mut Object<'_>,
    oracle: &RawValue,
    programs: &mut Object<'_>,
) -> io::Result<(String, String, PreparedAbility)> {
    let runtime = ability
        .remove("runtime")
        .ok_or_else(|| invalid("CardProgram ability has no runtime descriptor"))?;
    let closure = ability
        .remove("trust_closure")
        .ok_or_else(|| invalid("CardProgram ability has no trust descriptor"))?;
    let mut legacy = object(runtime)?;
    let dependencies = field(ability, "capability_dependencies")?;
    let deps: Vec<&RawValue> =
        serde_json::from_str(dependencies.get()).map_err(io::Error::other)?;
    let foreign_activation = deps.iter().any(|dependency| {
        matches!(
            serde_json::from_str::<&str>(dependency.get()).ok(),
            Some(
                "activation.permission.public_battlefield"
                    | "activation.grantor_only.finite_damage_redirect"
            )
        )
    });
    if !deps.is_empty() {
        legacy.insert("capability_dependencies".into(), dependencies);
        legacy.insert("capability_closure".into(), closure);
    }
    let zones: Vec<&RawValue> =
        serde_json::from_str(field(ability, "active_zones")?.get()).map_err(io::Error::other)?;
    let [zone] = zones.as_slice() else {
        return Err(invalid(
            "A CardProgram V2 compatibility ability must have one active zone",
        ));
    };
    let timing = object(field(ability, "timing_permissions")?)?;
    let event = field(&timing, "event")?;
    legacy.extend([
        ("oracle_id".into(), oracle),
        ("active_zone".into(), *zone),
        ("event".into(), event),
    ]);
    for (name, key) in [
        ("key", "semantic_key"),
        ("ability_id", "ability_id"),
        ("label", "label"),
        ("effects", "effect_nodes"),
        ("target_schema", "targets"),
        ("cost_schema", "costs"),
    ] {
        legacy.insert(name.into(), field(ability, key)?);
    }
    let key = wire::text(field(ability, "semantic_key")?)?;
    let matching = programs
        .remove(&key)
        .ok_or_else(|| invalid("CardProgram ability is missing its legacy semantic program"))?;
    wire::verify_alias(&legacy, matching)?;

    let nodes: Vec<Box<RawValue>> =
        serde_json::from_str(field(ability, "effect_nodes")?.get()).map_err(io::Error::other)?;
    let effects = nodes
        .into_iter()
        .map(|wire| {
            let node: Operation<'_> = serde_json::from_str(wire.get()).map_err(io::Error::other)?;
            if node.op.is_empty() {
                return Err(invalid("CardProgram effect operation is missing"));
            }
            let fixed_mana = if node.op == "mana" {
                fixed_mana_shape(&wire)
            } else {
                None
            };
            Ok(PreparedEffect {
                operation: node.op.to_owned(),
                wire,
                fixed_mana,
            })
        })
        .collect::<io::Result<Vec<_>>>()?;
    Ok((
        wire::text(event)?,
        wire::text(zone)?,
        PreparedAbility {
            key,
            effects,
            foreign_activation,
        },
    ))
}

#[derive(Deserialize)]
struct Operation<'a> {
    #[serde(borrow)]
    op: &'a str,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct FixedManaShape<'a> {
    op: &'a str,
    player: &'a str,
    source: &'a str,
    color: char,
    amount: u64,
}

fn fixed_mana_shape(wire: &RawValue) -> Option<FixedManaProduction> {
    let shape: FixedManaShape<'_> = serde_json::from_str(wire.get()).ok()?;
    (shape.op == "mana"
        && shape.player == "$controller"
        && shape.source == "$source"
        && "WUBRGC".contains(shape.color)
        && shape.amount > 0)
        .then_some(FixedManaProduction {
            color: shape.color,
            amount: shape.amount,
        })
}

fn invalid(message: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, message)
}
