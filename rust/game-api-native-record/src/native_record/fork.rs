//! One-way admission of a witnessed held private choice into a distinct native save.

#[allow(unused_imports)] use _np_rules_native::game::state::{CardExt, CardLegacyExt, StateExt, StateManaExt, GameConfigExt, StateGoadExt, StateLinksExt, StateLibraryExt, StateObjectsExt, StatePureExt, StateGoadPureExt, StateLibraryPureExt, StateLinksPureExt, StateManaPureExt, StateObjectsPureExt };
use std::{
    collections::BTreeMap,
    io::{self, BufRead},
    sync::Arc,
};

use _np_rules_native::game::{
    Game,
    artifacts::{Catalog, LibraryInstruction, Operation},
    scheduler,
    state::{ObjectRef, SeatId, Snapshot, State, Zone},
    wire::{Action, ChoiceValue, Command, Decision, DecisionKind, Selection, Viewer},
};
use serde::Serialize;
use serde_json::{Value, json};

use super::{
    decode, malformed, money_map, raw_member, require_not_eliminated_label, unsupported,
    verify_manifest_hash_and_game_id, verify_no_hidden_card_leakage,
    verify_ordinary_card_invariants,
};
use crate::{
    GameRecordDirectory, VerifiedCheckpoint,
    native_record_state::{PLAYER_ZONES, logical_object_id, player_label},
};

pub struct LegacyScryForkRequest<'a> {
    pub ready_hash: &'a str,
    pub held_hash: &'a str,
    pub native_game_id: &'a str,
    pub native_seed: u64,
    pub timeline_generation: u64,
}

pub struct NativeScryFork {
    pub snapshot: Snapshot,
    pub receipt: NativeScryForkReceipt,
}

#[derive(Debug, Serialize)]
pub struct NativeScryForkReceipt {
    pub schema_version: u16,
    pub ancestor_game_id: String,
    pub ancestor_ready_hash: String,
    pub ancestor_held_hash: String,
    pub ancestor_semantics: String,
    pub ancestor_held_revision: u64,
    pub ancestor_held_decision: String,
    pub ancestor_event_sequence: u64,
    pub ancestor_commands: usize,
    pub native_game_id: String,
    pub native_catalog: String,
    pub native_revision: u64,
    pub native_decision: u64,
    pub timeline_generation: u64,
    pub actor: SeatId,
}

/// Replays the closed cast and passing suffix through real Game commands.
/// The held stock record verifies the resulting private decision and is never
/// rewritten. A new game seed and timeline are explicit successor inputs.
pub fn fork_verified_scry(
    ready: &GameRecordDirectory,
    held: &GameRecordDirectory,
    catalog: Arc<Catalog>,
    request: LegacyScryForkRequest<'_>,
) -> io::Result<NativeScryFork> {
    let ready_cp = ready.read_verified_checkpoint()?;
    let held_cp = held.read_verified_checkpoint()?;
    let ancestor_id: String = raw_member(&ready_cp, "game_id")?;
    if ready_cp.state_hash() != request.ready_hash
        || held_cp.state_hash() != request.held_hash
        || raw_member::<String>(&held_cp, "game_id")? != ancestor_id
        || request.native_game_id == ancestor_id
        || request.timeline_generation == 0
    {
        return Err(malformed(
            "native fork ancestry hash, source game, or distinct successor identity",
        ));
    }
    let ready_manifest = ready.read_manifest()?;
    let held_manifest = held.read_manifest()?;
    verify_initial_ancestry(
        &ready.read_initial_checkpoint()?,
        &held.read_initial_checkpoint()?,
    )?;
    let registry = ready_manifest["semantics_fingerprint"]
        .as_str()
        .ok_or_else(|| malformed("native fork stock registry"))?;
    verify_manifest_hash_and_game_id(
        &ready_manifest,
        &ancestor_id,
        request.ready_hash,
        "native fork ready manifest binding",
    )?;
    verify_manifest_hash_and_game_id(
        &held_manifest,
        &ancestor_id,
        request.held_hash,
        "native fork held manifest binding",
    )?;
    if held_manifest["semantics_fingerprint"] != registry
        || ready_manifest["card_programs"] != held_manifest["card_programs"]
        || ready_manifest["runtime_trust"] != held_manifest["runtime_trust"]
    {
        return Err(malformed("native fork pinned ancestor manifests differ"));
    }
    let before = read_journal(ready, "commands.jsonl")?;
    let descendant = read_journal(held, "commands.jsonl")?;
    let Some([cast, first, second]) = descendant.strip_prefix(before.as_slice()) else {
        return Err(unsupported(
            "native Scry fork needs one authentic cast and passing round",
        ));
    };
    for name in ["events.jsonl", "decisions.jsonl", "opportunities.jsonl"] {
        if !read_journal(held, name)?.starts_with(&read_journal(ready, name)?) {
            return Err(malformed(
                "native fork changed a retained historical journal prefix",
            ));
        }
    }
    verify_suffix(
        &ready_cp,
        &held_cp,
        before.len(),
        registry,
        [cast, first, second],
    )?;
    verify_frame_scope(&ready_cp, &held_cp)?;

    let actor_name: String = raw_member(&ready_cp, "priority_player")?;
    require_not_eliminated_label(
        &ready_cp,
        &actor_name,
        "native fork actor has been eliminated",
    )?;
    let source_ref = cast["normalized_payload"]["card"]
        .as_str()
        .ok_or_else(|| malformed("native fork's exact announced stock source"))?;
    if cast["actor"] != actor_name
        || first["actor"] != actor_name
        || cast["action_template_id"] != format!("cast:{source_ref}")
        || cast["normalized_payload"]["from"] != "hand"
        || cast["normalized_payload"]["pay"] != "auto"
        || cast["targets"] != json!([])
        || cast["modes"] != json!([])
        || cast["selected_costs"] != json!({})
        || !cast["x"].is_null()
        || first["action_template_id"] != "pass"
        || second["action_template_id"] != "pass"
        || !cast["continuation"].is_null()
        || !first["continuation"].is_null()
        || !second["continuation"].is_null()
    {
        return Err(unsupported(
            "native Scry fork cast declaration or pass scope",
        ));
    }
    let (mut candidate, _, _) = decode(&ready_cp, &catalog)?;
    if !candidate.stack.spells.is_empty()
        || candidate.players.len() != 2
        || !candidate.players.iter().all(|player| player.in_game)
    {
        return Err(unsupported(
            "native Scry fork requires the verified empty ready stack and two live pilots",
        ));
    }
    let actor = candidate.authority.actor;
    candidate.game_id = request.native_game_id.to_owned();
    candidate.seed = request.native_seed;
    let input = _np_rules_native::game::state::legacy::LegacyPriorityCandidateExt::into_native_snapshot(candidate, &catalog)
        .map_err(io::Error::other)?;
    let mut game = Game::restore(Arc::clone(&catalog), input).map_err(io::Error::other)?;
    let decision = current(&game, &actor_name)?;
    if decision.actor != actor {
        return Err(malformed(
            "native fork's cast actor differs from the verified ready actor",
        ));
    }
    let Some(offer) = decision.offers.iter().find(|offer| match offer.action {
        Action::Cast { source, .. } => {
            super::legacy_ref(game.trusted_state(), source).ok() == Some(source_ref)
        }
        _ => false,
    }) else {
        return Err(unsupported(
            "native fork cannot issue the verified historical source's cast",
        ));
    };
    let Action::Cast {
        source,
        ref ability,
    } = offer.action
    else {
        unreachable!()
    };
    let stock_source = verify_ability(
        ready,
        &ready_manifest,
        &catalog,
        game.trusted_state(),
        source,
        ability,
    )?;
    let casting_offer = OfferAddress::from_offer(&decision, offer.id);
    submit(&mut game, casting_offer)?;
    for row in [first, second] {
        let label = row["actor"]
            .as_str()
            .ok_or_else(|| malformed("native fork pass actor"))?;
        let decision = current(&game, label)?;
        let offer = decision
            .offers
            .iter()
            .find(|offer| offer.action == Action::Pass)
            .ok_or_else(|| unsupported("native fork's verified pass was not issued"))?;
        let address = OfferAddress::from_offer(&decision, offer.id);
        submit(&mut game, address)?;
    }
    let held_decision = verify_held(
        &game,
        &ready_cp,
        &held_cp,
        &actor_name,
        &stock_source,
        actor,
    )?;
    game.fork_timeline(request.timeline_generation)
        .map_err(io::Error::other)?;
    let rebound = game
        .observe(Viewer::Seat(actor))
        .map_err(io::Error::other)?
        .decision
        .ok_or_else(|| malformed("native fork lost its private continuation while rebinding"))?;
    if rebound.kind != DecisionKind::Choice
        || rebound.actor != actor
        || rebound.revision != held_cp.revision()
    {
        return Err(malformed(
            "native fork scoped decision changed during lineage binding",
        ));
    }
    Ok(NativeScryFork {
        receipt: NativeScryForkReceipt {
            schema_version: 1,
            ancestor_game_id: ancestor_id,
            ancestor_ready_hash: ready_cp.state_hash().into(),
            ancestor_held_hash: held_cp.state_hash().into(),
            ancestor_semantics: registry.into(),
            ancestor_held_revision: held_cp.revision(),
            ancestor_held_decision: held_decision,
            ancestor_event_sequence: raw_member(&held_cp, "event_sequence")?,
            ancestor_commands: descendant.len(),
            native_game_id: request.native_game_id.into(),
            native_catalog: catalog.fingerprint().into(),
            native_revision: rebound.revision,
            native_decision: rebound.id.0,
            timeline_generation: request.timeline_generation,
            actor,
        },
        snapshot: game.into_snapshot(),
    })
}

fn verify_initial_ancestry(ready: &[u8], held: &[u8]) -> io::Result<()> {
    // The stock writer uses a named gzip member. Its timestamp may differ
    // between exports of identical initial bytes. The remaining header,
    // compressed body and trailer must match exactly.
    let stock_member = |data: &[u8]| {
        data.len() > 32
            && data.starts_with(&[0x1f, 0x8b, 8, 8])
            && data[10..].starts_with(b"initial-checkpoint.json.gz.tmp\0")
    };
    if !stock_member(ready) || !stock_member(held) || ready[8..] != held[8..] {
        return Err(unsupported(
            "historical fork initial checkpoint ancestry differs",
        ));
    }
    Ok(())
}

fn read_journal(directory: &GameRecordDirectory, name: &str) -> io::Result<Vec<Value>> {
    let journal = directory
        .open_journal(name)?
        .ok_or_else(|| malformed("native fork is missing a complete stock journal"))?;
    journal
        .lines()
        .map(|line| serde_json::from_str(&line?).map_err(io::Error::other))
        .collect()
}

fn verify_suffix(
    before: &VerifiedCheckpoint,
    held: &VerifiedCheckpoint,
    count: usize,
    registry: &str,
    suffix: [&Value; 3],
) -> io::Result<()> {
    if before.revision().checked_add(3) != Some(held.revision()) {
        return Err(malformed("native fork suffix revision length"));
    }
    let mut hash = before.state_hash();
    for (index, (row, action)) in suffix.into_iter().zip(["cast", "pass", "pass"]).enumerate() {
        let actor = row["actor"]
            .as_str()
            .ok_or_else(|| malformed("native fork stock actor"))?;
        if row["sequence"].as_u64() != Some((count + index + 1) as u64)
            || row["before_state_hash"] != hash
            || row["action"] != action
            || row["execution"] != "external_decision"
            || row["principal"] != format!("pilot:{actor}")
            || row["semantics_fingerprint"] != registry
            || row["rng"]["consumed"] != false
            || row["rng"]["results"] != json!({})
            || row["rng"]["shuffle_counts_before"] != row["rng"]["shuffle_counts_after"]
        {
            return Err(unsupported(
                "native fork stock command authority or chance proof",
            ));
        }
        hash = row["after_state_hash"]
            .as_str()
            .ok_or_else(|| malformed("native fork's stock successor hash"))?;
    }
    if hash != held.state_hash() {
        return Err(malformed(
            "native fork commands do not terminate at the withheld checkpoint",
        ));
    }
    Ok(())
}

fn verify_frame_scope(before: &VerifiedCheckpoint, held: &VerifiedCheckpoint) -> io::Result<()> {
    const AUTHORED_CHANGE: &[&str] = &[
        "action_opportunities",
        "cards",
        "event_sequence",
        "opportunity_sequence",
        "pending_decision",
        "players",
        "priority_player",
        "ref_counters",
        "revision",
        "spell_resolution_name_ledger",
        "stack",
        "timestamp_sequence",
        "turn_history",
    ];
    for member in before.state_member_names().chain(held.state_member_names()) {
        if !AUTHORED_CHANGE.contains(&member)
            && before.state_member(member).map(|raw| raw.get())
                != held.state_member(member).map(|raw| raw.get())
        {
            return Err(unsupported(&format!(
                "native Scry fork has an unconverted changed state member: {member}"
            )));
        }
    }
    if raw_member::<String>(before, "phase")? != "precombat_main"
        || !raw_member::<Value>(held, "priority_player")?.is_null()
    {
        return Err(unsupported(
            "native fork expects a main-phase Scry interruption without a live priority holder",
        ));
    }
    Ok(())
}

struct OfferAddress {
    actor: SeatId,
    revision: u64,
    decision: _np_rules_native::game::wire::DecisionId,
    offer: _np_rules_native::game::wire::OfferId,
}
impl OfferAddress {
    fn from_offer(decision: &Decision, offer: _np_rules_native::game::wire::OfferId) -> Self {
        Self {
            actor: decision.actor,
            revision: decision.revision,
            decision: decision.id,
            offer,
        }
    }
}

fn current(game: &Game, actor: &str) -> io::Result<Decision> {
    let seat = game
        .decision_owner()
        .ok_or_else(|| malformed("native fork needs the next authentic actor"))?;
    if player_label(game.trusted_state(), seat)? != actor {
        return Err(malformed(
            "native fork stock actor differs from current native decision",
        ));
    }
    let decision = game
        .observe(Viewer::Seat(seat))
        .map_err(io::Error::other)?
        .decision
        .ok_or_else(|| malformed("native fork actor did not receive a decision"))?;
    if decision.kind != DecisionKind::Priority {
        return Err(unsupported(
            "native fork suffix ended at a different nonempty decision",
        ));
    }
    Ok(decision)
}

fn submit(game: &mut Game, address: OfferAddress) -> io::Result<()> {
    game.submit(&Command {
        pilot: address.actor,
        expected_revision: address.revision,
        decision_id: address.decision,
        offer_id: address.offer,
        selection: Selection::default(),
    })
    .map_err(io::Error::other)?;
    Ok(())
}

struct StockSource {
    object_id: String,
    reference: String,
    ability: String,
    object: ObjectRef,
    definition: String,
}

fn stock_effects() -> [Value; 2] {
    [
        json!({"op":"scry","count":1,"player":"$controller"}),
        json!({"op":"draw","count":1,"player":"$controller","private":true}),
    ]
}

fn verify_ability(
    ready: &GameRecordDirectory,
    manifest: &Value,
    catalog: &Catalog,
    state: &State,
    object: ObjectRef,
    key: &str,
) -> io::Result<StockSource> {
    let card = state.object(object).map_err(io::Error::other)?;
    let identity = card
        .legacy_identity()
        .ok_or_else(|| malformed("native fork announced physical identity"))?;
    let definition = catalog
        .card(&card.definition)
        .ok_or_else(|| malformed("native fork immutable definition"))?;
    let program = definition
        .spell_ability()
        .ok_or_else(|| malformed("native fork immutable spell body"))?;
    if card.zone != Zone::Hand
        || program.id != key
        || !program.targets.is_empty()
        || program.costs.is_some()
        || !program.modes.is_empty()
        || !matches!(
            program.instructions.as_slice(),
            [
                Operation::Library {
                    instruction: LibraryInstruction::Scry { count: 1 }
                },
                Operation::Draw { amount: 1 }
            ]
        )
    {
        return Err(unsupported(
            "native fork recipe only covers a verified fixed one-card Scry then one card draw",
        ));
    }
    let semantics = super::provenance::load_verified_semantics(ready, manifest)?;
    let stock = semantics
        .prepared
        .ability(key)
        .ok_or_else(|| malformed("pinned stock does not own the native fork program"))?;
    let actual: Vec<Value> = stock
        .effects()
        .iter()
        .map(|effect| serde_json::from_str(effect.descriptor().get()))
        .collect::<Result<_, _>>()
        .map_err(io::Error::other)?;
    let compiled = &semantics.source["card_programs"][&card.definition];
    if actual != stock_effects()
        || compiled["oracle_source_hash"] != definition.source.oracle_source_hash
        || compiled["rulings_source_hash"] != definition.source.rulings_source_hash
        || semantics.source["programs"][key]["oracle_id"] != card.definition
    {
        return Err(unsupported(
            "stock and native Scry fork have different source semantics",
        ));
    }
    Ok(StockSource {
        object_id: identity.object_id.clone(),
        reference: identity.public_ref.clone(),
        ability: key.into(),
        object,
        definition: card.definition.clone(),
    })
}

fn verify_held(
    game: &Game,
    ready: &VerifiedCheckpoint,
    held: &VerifiedCheckpoint,
    actor_name: &str,
    source: &StockSource,
    actor: SeatId,
) -> io::Result<String> {
    let pending: Value = raw_member(held, "pending_decision")?;
    let stack: Vec<Value> = raw_member(held, "stack")?;
    let [stock_spell] = stack.as_slice() else {
        return Err(unsupported(
            "held stock Scry does not have its single resolving spell",
        ));
    };
    let c = &pending["continuation"];
    let frame = &c["semantic_frame"];
    let effect = &c["effect"];
    let held_id = pending["decision_id"]
        .as_str()
        .ok_or_else(|| malformed("stock held decision identity"))?;
    let payload = &pending["payload_by_actor"][actor_name];
    let legal = payload["legal_actions"]
        .as_array()
        .ok_or_else(|| malformed("stock private Scry offer"))?;
    let [choice] = legal.as_slice() else {
        return Err(unsupported(
            "stock private Scry has multiple unconverted responses",
        ));
    };
    let option = &choice["choice_schema"];
    let looked = option["legal_refs"]
        .as_array()
        .ok_or_else(|| malformed("stock held option domain"))?;
    let [chosen] = looked.as_slice() else {
        return Err(unsupported(
            "stock private Scry fork requires a genuine one-object hold",
        ));
    };
    if pending["kind"] != "semantic.choice"
        || pending["role"] != "pilot"
        || pending["allowed_actions"] != json!(["choose"])
        || pending["actors"] != json!([actor_name])
        || pending["simultaneous"] != false
        || pending["responses"] != json!({})
        || pending["created_revision"].as_u64() != Some(held.revision())
        || c["handler_id"] != "choice.library.scry.v1"
        || c["handler_version"] != 1
        || c["schema_version"] != 2
        || c["destination"] != "graveyard"
        || c["note"] != ""
        || frame["schema_version"] != 2
        || frame["instruction_pointer"] != 0
        || frame["semantic_program_version"] != 1
        || frame["semantic_program_id"] != source.ability
        || frame["controller"] != actor_name
        || frame["pending_choice_id"] != held_id
        || frame["locals"] != json!({})
        || frame["stack_object"] != c["stack_ref"]
        || c["stack_ref"] != stock_spell["ref"]
        || c["remaining"] != json!([stock_effects()[1]])
        || effect["op"] != "scry"
        || effect["count"] != 1
        || effect["player"] != actor_name
        || effect["_choice_actor"] != actor_name
        || effect["_looked_refs"] != json!(looked)
        || payload["operation"] != "scry"
        || payload["stack"] != c["stack_ref"]
        || choice["action"] != "choose"
        || choice["id"] != "choose"
        || option["shape"] != "ordered_partition"
        || option["destination"] != "library_bottom"
        || option["field"] != "cards"
        || option["complete"] != true
        || option["distinct"] != true
        || option["partitions"]["top"]["order"] != "top_to_bottom"
        || option["partitions"]["bottom"]["order"] != "bottom_to_top"
        || stock_spell["semantic_key"] != source.ability
        || stock_spell["card_object_id"] != source.object_id
        || stock_spell["controller"] != actor_name
        || stock_spell["kind"] != "spell"
        || stock_spell["context"]["currently_resolving"] != true
        || stock_spell["context"]["targets_revalidated"] != true
        || stock_spell["targets"] != json!([])
        || stock_spell["modes"] != json!([])
    {
        return Err(unsupported(
            "stock held continuation is not the closed witnessed Opt Scry frame",
        ));
    }
    let state = game.trusted_state();
    let [spell] = scheduler::stack(state) else {
        return Err(malformed("native fork lost the exact resolving item"));
    };
    let object = spell
        .object
        .source
        .ok_or_else(|| malformed("native resolving physical source"))?;
    let stock_cards: BTreeMap<String, Value> = raw_member(held, "cards")?;
    let card = state.object(object).map_err(io::Error::other)?;
    let paid = spell
        .paid_cost
        .as_ref()
        .ok_or_else(|| malformed("native fork lost the already paid cost receipt"))?;
    let used = &stock_spell["mana_spent_counts"];
    if spell.object.program.ability.as_deref() != Some(source.ability.as_str())
        || spell.object.controller != actor
        || object.id != source.object.id
        || source.object.incarnation.checked_add(1) != Some(object.incarnation)
        || card.zone != Zone::Stack
        || card.definition != source.definition
        || super::legacy_ref(state, object)? != source.reference
        || spell.instruction != 0
        || !spell.targets_checked
        || paid.announced_source != source.object
        || paid.payer != actor
        || used["object_id"] != source.object_id
        || used["logical_object_id"] != logical_object_id(&source.object_id, object.incarnation)
        || used["amounts"] != json!(money_map(paid.mana_spent, true))
    {
        return Err(malformed(
            "native fork resolving source or verified paid receipt differs",
        ));
    }
    verify_native_material_state(state, held, &stock_cards)?;
    let inspected = state
        .top_of_library(actor)
        .ok_or_else(|| malformed("native fork lost its exact inspected top"))?;
    let inspected_card = state.object(inspected).map_err(io::Error::other)?;
    let identity = inspected_card
        .legacy_identity()
        .ok_or_else(|| malformed("native fork exact inspected identity"))?;
    let logical = logical_object_id(&identity.object_id, inspected.incarnation);
    if chosen.as_str() != Some(identity.public_ref.as_str())
        || effect["_looked_incarnations"] != json!([[identity.object_id, logical]])
        || stock_cards[&identity.object_id]["known_to"] != json!([actor_name])
    {
        return Err(malformed("stock and native held private membership differ"));
    }
    verify_no_hidden_card_leakage(
        &stock_cards[&identity.object_id],
        actor_name,
        "native fork inspected library card",
    )?;
    verify_exact_stock_member_changes(
        ready,
        held,
        &stock_cards,
        &source.object_id,
        &identity.object_id,
        actor_name,
    )?;
    let observation = game
        .observe(Viewer::Seat(actor))
        .map_err(io::Error::other)?;
    let decision = observation
        .decision
        .as_ref()
        .ok_or_else(|| malformed("native fork private decision absent"))?;
    let [offer] = decision.offers.as_slice() else {
        return Err(malformed(
            "native fork private decision has multiple response forms",
        ));
    };
    let [top, bottom] = offer.choices.as_slice() else {
        return Err(malformed("native fork allowed partitions differ"));
    };
    let advice = observation
        .library_advice()
        .ok_or_else(|| malformed("native fork has no authorized private preview"))?;
    let enclosing_targets = |slot: &_np_rules_native::game::wire::ChoiceSlot| {
        slot.options.as_slice()
            == [ChoiceValue::Target {
                target: _np_rules_native::game::wire::Target::Object { object: inspected },
            }]
            || slot.options.as_slice() == [ChoiceValue::CostObject { object: inspected }]
    };
    if decision.kind != DecisionKind::Choice
        || decision.actor != actor
        || offer.action != Action::Choose
        || decision.revision != held.revision()
        || top.id != "scry_top"
        || bottom.id != "scry_bottom"
        || !enclosing_targets(top)
        || !enclosing_targets(bottom)
        || advice.offer != offer.id
        || advice.kind != (LibraryInstruction::Scry { count: 1 })
        || advice.options.len() != 1
        || advice.options[0].definition != inspected_card.definition
    {
        return Err(malformed(
            "native fork actual private offer differs from the stock partition",
        ));
    }
    let other = state
        .players()
        .iter()
        .find(|player| player.id != actor)
        .ok_or_else(|| malformed("native fork missing opponent"))?
        .id;
    for viewer in [Viewer::Seat(other), Viewer::Spectator] {
        let hidden = game.observe(viewer).map_err(io::Error::other)?;
        if hidden.decision.is_some()
            || hidden.library_advice().is_some()
            || hidden.players.iter().any(|player| {
                player
                    .known_library_top
                    .iter()
                    .any(|card| card.reference == inspected)
            })
        {
            return Err(malformed(
                "native fork exposed the private held option outside its chooser",
            ));
        }
    }
    Ok(held_id.into())
}

fn same_members_except(before: &Value, after: &Value, allowed: &[&str]) -> bool {
    before
        .as_object()
        .zip(after.as_object())
        .is_some_and(|(before, after)| {
            before
                .keys()
                .chain(after.keys())
                .all(|key| allowed.contains(&key.as_str()) || before.get(key) == after.get(key))
        })
}

fn verify_exact_stock_member_changes(
    ready: &VerifiedCheckpoint,
    held: &VerifiedCheckpoint,
    held_cards: &BTreeMap<String, Value>,
    source: &str,
    inspected: &str,
    actor: &str,
) -> io::Result<()> {
    let ready_cards: BTreeMap<String, Value> = raw_member(ready, "cards")?;
    if ready_cards.len() != held_cards.len()
        || source == inspected
        || ready_cards.iter().any(|(id, before)| {
            let Some(after) = held_cards.get(id) else {
                return true;
            };
            if id == source {
                !same_members_except(
                    before,
                    after,
                    &["zone", "zone_change_counter", "zone_timestamp"],
                )
            } else if id == inspected {
                before["known_to"] != json!([])
                    || !same_members_except(before, after, &["known_to"])
            } else {
                before != after
            }
        })
    {
        return Err(unsupported(
            "historical fork contains other changed card state or permissions",
        ));
    }
    let old: BTreeMap<String, Value> = raw_member(ready, "players")?;
    let new: BTreeMap<String, Value> = raw_member(held, "players")?;
    if old.len() != new.len()
        || old.iter().any(|(seat, before)| {
            let Some(after) = new.get(seat) else {
                return true;
            };
            let casting = seat == actor;
            let player_fields: &[&str] = if casting {
                &["mana_pool", "zones", "stats"]
            } else {
                &["stats"]
            };
            let stat_fields: &[&str] = if casting {
                &[
                    "decision_optimization",
                    "mana_provenance_v1",
                    "reversible_mana_activations",
                ]
            } else {
                &["decision_optimization"]
            };
            let diagnostic_fields: &[&str] = if casting {
                &[
                    "actions_removed_for_no_targets",
                    "illegal_target_actions_prevented",
                    "priority_windows_considered",
                    "stack_interaction_windows_auto_passed",
                ]
            } else {
                &[
                    "priority_windows_considered",
                    "stack_interaction_windows_auto_passed",
                ]
            };
            !same_members_except(before, after, player_fields)
                || (casting
                    && (!same_members_except(&before["zones"], &after["zones"], &["hand"])
                        || !after["stats"]["mana_provenance_v1"].is_null()
                        || !after["stats"]["reversible_mana_activations"].is_null()))
                || !same_members_except(&before["stats"], &after["stats"], stat_fields)
                || !same_members_except(
                    &before["stats"]["decision_optimization"],
                    &after["stats"]["decision_optimization"],
                    diagnostic_fields,
                )
        })
    {
        return Err(unsupported(
            "historical fork contains other changed participant state",
        ));
    }
    Ok(())
}

fn verify_native_material_state(
    state: &State,
    held: &VerifiedCheckpoint,
    stock_cards: &BTreeMap<String, Value>,
) -> io::Result<()> {
    let players: BTreeMap<String, Value> = raw_member(held, "players")?;
    let stock_turn = raw_member::<u64>(held, "turn_sequence")?;
    let stock_active = raw_member::<String>(held, "active_player")?;
    let turn = scheduler::turn(state);
    if turn.step != scheduler::Step::PrecombatMain
        || stock_turn != state.turn_sequence()
        || stock_active != player_label(state, turn.active)?
        || state.revision() != held.revision()
        || players.len() != state.players().len()
        || stock_cards.len() != state.cards().count()
        || state.result().is_some()
        || state.rng_position(None) != 0
    {
        return Err(malformed(
            "native fork phase, revision, roster, or chance scope differs",
        ));
    }
    for seat in state.players() {
        let row = players
            .get(&seat.label)
            .ok_or_else(|| malformed("native fork participant"))?;
        if row["life"].as_i64() != Some(i64::from(seat.life))
            || row["poison"].as_u64() != Some(seat.poison.into())
            || row["in_game"] != seat.in_game
            || row["turns_begun"].as_u64() != Some(seat.turns_begun)
            || row["land_plays_remaining"].as_u64() != Some(seat.land_plays_remaining.into())
            || (row["mana_pool"] != json!(money_map(seat.mana, true))
                && row["mana_pool"] != json!(money_map(seat.mana, false)))
            || state.rng_position(Some(&format!("library-shuffles:{}", seat.id.0))) != 0
        {
            return Err(malformed(
                "native and stock fork participant balances or clocks differ",
            ));
        }
        for &(zone, label) in PLAYER_ZONES {
            let actual = state
                .objects_in(seat.id, zone)
                .iter()
                .map(|id| {
                    state
                        .card(*id)
                        .and_then(|card| card.legacy_identity())
                        .map(|legacy| legacy.object_id.as_str())
                        .ok_or_else(|| {
                            malformed("native fork zone has no registered physical identity")
                        })
                })
                .collect::<io::Result<Vec<_>>>()?;
            if row["zones"][label] != json!(actual) {
                return Err(malformed(
                    "native fork exact zone order differs from held stock",
                ));
            }
        }
    }
    for card in state.cards() {
        verify_ordinary_card_invariants(state, card.reference(), "native fork card state")?;
        let identity = card
            .legacy_identity()
            .ok_or_else(|| malformed("native fork card source identity"))?;
        let row = stock_cards
            .get(&identity.object_id)
            .ok_or_else(|| malformed("native fork physical source missing from held stock"))?;
        let owner = player_label(state, card.owner)?;
        let controller = player_label(state, card.controller)?;
        if row["oracle_id"] != card.definition
            || row["ref"] != identity.public_ref
            || row["owner"] != owner
            || row["controller"] != controller
            || row["zone"] != json!(card.zone)
            || row["tapped"] != card.tapped
            || row["zone_change_counter"].as_u64() != Some(u64::from(card.incarnation))
            || row["zone_timestamp"].as_u64() != Some(card.timestamp)
            || row["counters"] != json!(card.counters)
            || row["is_commander"] != card.commander.is_some()
            || row["is_token"] != false
            || row["marked_damage"].as_u64() != Some(u64::from(card.marked_damage))
        {
            return Err(malformed(
                "native fork material occurrence facts differ from held stock",
            ));
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn initial_ancestry_allows_only_gzip_header_timestamp_drift() {
        let mut a = b"\x1f\x8b\x08\x08\x01\x02\x03\x04\x00\x03initial-checkpoint.json.gz.tmp\0body-bytes".to_vec();
        let mut b = a.clone();
        b[4] = 0x99;
        b[5] = 0x88;
        assert!(verify_initial_ancestry(&a, &b).is_ok());

        let last = b.len() - 1;
        b[last] ^= 0xff;
        assert_eq!(
            verify_initial_ancestry(&a, &b).unwrap_err().kind(),
            io::ErrorKind::Unsupported
        );

        a[0] = 0x00;
        assert_eq!(
            verify_initial_ancestry(&a, &a).unwrap_err().kind(),
            io::ErrorKind::Unsupported
        );
    }

    #[test]
    fn same_members_except_detects_unauthorized_mutations() {
        let before = json!({"a": 1, "b": 2});
        let ok_after = json!({"a": 1, "b": 99});
        let bad_after = json!({"a": 2, "b": 99});
        assert!(same_members_except(&before, &ok_after, &["b"]));
        assert!(!same_members_except(&before, &bad_after, &["b"]));
        assert!(!same_members_except(&before, &json!({"a": 1, "b": 2, "c": 3}), &["b"]));
    }

    #[test]
    fn scry_fork_receipt_contains_no_hidden_card_identity_fields() {
        let receipt = NativeScryForkReceipt {
            schema_version: 1,
            ancestor_game_id: "g-old".into(),
            ancestor_ready_hash: "r".into(),
            ancestor_held_hash: "h".into(),
            ancestor_semantics: "s".into(),
            ancestor_held_revision: 3,
            ancestor_held_decision: "D4".into(),
            ancestor_event_sequence: 12,
            ancestor_commands: 5,
            native_game_id: "g-new".into(),
            native_catalog: "c".into(),
            native_revision: 3,
            native_decision: 4,
            timeline_generation: 1,
            actor: SeatId(0),
        };
        let encoded = serde_json::to_value(&receipt).unwrap();
        let map = encoded.as_object().unwrap();
        for forbidden in [
            "known_to",
            "revealed_to",
            "library",
            "hand",
            "looked_refs",
            "looked_incarnations",
            "card_object_id",
        ] {
            assert!(!map.contains_key(forbidden), "receipt leaked {forbidden}");
        }
    }
}
