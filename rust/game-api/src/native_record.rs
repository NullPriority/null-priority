//! One-use Game Record v3 admission and canonical priority handoff.
//!
//! Only a verified, explicit, non-closing priority pass may cross this
//! compatibility boundary. The shared Game chooses and applies the move. Raw
//! legacy state is consumed in this call and is never a resident rules owner.

use std::fmt::Write as _;
use std::io::{self, BufRead};
use std::sync::Arc;

use _quorune_rules_native::game::{
    Game,
    artifacts::{
        AbilityKind, ActivationResult, Catalog, ManaColor, ManaCost, ManaOutput, TargetRequirement,
    },
    events::EventKind,
    scheduler::SchedulerEvent,
    state::{ObjectRef, State, Zone},
    wire::{Action, ChoiceValue, Command, Decision, DecisionKind, Selection, Target, Viewer},
};
use serde::Serialize;
use serde_json::{Value, json, value::to_raw_value};

use crate::{
    GameRecordDirectory, JournalUpdate, PriorityControl, PriorityDecisions, PriorityFrame,
    RecordUpdate, WindowOutcome,
    checkpoint_io::sha256_hex,
    fingerprint::write_value,
    native_record_state::{decode, malformed, optional_member, raw_member, unsupported},
    plan_priority_window,
};

#[derive(Debug, Serialize)]
pub struct NativeRecordHandoff {
    pub revision: u64,
    pub next_priority: String,
    pub before_hash: String,
    pub after_hash: String,
}

/// Advance a private ordinary Game Record by one v3-compatible priority
/// handoff. The caller supplies its trusted seat identity and exact observed
/// revision. A failed command, unsupported scope or changed durable base
/// returns before the record can be committed.
pub fn submit_priority_pass(
    directory: &mut GameRecordDirectory,
    catalog: Arc<Catalog>,
    actor: &str,
    expected_revision: u64,
) -> io::Result<NativeRecordHandoff> {
    let _writer = directory.acquire_native_writer()?;
    let verified = directory.read_verified_checkpoint()?;
    let mut manifest = directory.read_manifest()?;
    if manifest.get("final_state_hash").and_then(Value::as_str) != Some(verified.state_hash()) {
        return Err(malformed("manifest/checkpoint binding"));
    }
    if verified.revision() != expected_revision {
        return Err(malformed("stale checkpoint revision"));
    }
    let candidate = decode(&verified)?;
    let priority = candidate.priority;
    let prior_passes = candidate.passes.len();
    if candidate
        .players
        .get(usize::from(priority.0))
        .map(|player| player.label.as_str())
        != Some(actor)
    {
        return Err(io::Error::new(
            io::ErrorKind::PermissionDenied,
            "priority belongs to another authenticated pilot",
        ));
    }
    if prior_passes + 1 >= candidate.players.len() {
        return Err(unsupported(
            "closing priority pass may execute unconverted historical work",
        ));
    }
    let legacy_config: Value = raw_member(&verified, "config")?;
    if legacy_config.get("trace_level").and_then(Value::as_str) != Some("standard") {
        return Err(unsupported("trace_level"));
    }
    let snapshot = candidate
        .into_native_snapshot(&catalog)
        .map_err(io::Error::other)?;
    let mut game = Game::restore(Arc::clone(&catalog), snapshot).map_err(io::Error::other)?;
    let decision = game
        .observe(Viewer::Seat(priority))
        .map_err(io::Error::other)?
        .decision
        .ok_or_else(|| malformed("missing native priority decision"))?;
    let offer = decision
        .offers
        .iter()
        .find(|offer| matches!(offer.action, Action::Pass))
        .ok_or_else(|| malformed("native pass is not offered"))?;
    let transition = game
        .submit(&Command {
            pilot: priority,
            expected_revision,
            decision_id: decision.id,
            offer_id: offer.id,
            selection: Selection::default(),
        })
        .map_err(io::Error::other)?;
    let [passed] = transition.events.as_slice() else {
        return Err(unsupported(
            "native pass emitted additional legacy-incompatible events",
        ));
    };
    if !matches!(&passed.kind, EventKind::Scheduler(SchedulerEvent::PriorityPassed { seat, .. }) if *seat == priority)
    {
        return Err(malformed("native pass occurrence"));
    }
    let next = game
        .decision_owner()
        .ok_or_else(|| malformed("native pass produced no next priority owner"))?;
    let next_decision = game
        .observe(Viewer::Seat(next))
        .map_err(io::Error::other)?
        .decision
        .ok_or_else(|| malformed("missing successor decision"))?;
    let snapshot = game.into_snapshot();
    let state = snapshot.state();
    if next_decision.kind != DecisionKind::Priority
        || next_decision.actor != next
        || next_decision.revision != transition.revision
    {
        return Err(malformed("native successor priority"));
    }

    let next_player = state.player(next).map_err(io::Error::other)?;
    let states: Value = raw_member(&verified, "players")?;
    let mut states = states
        .as_object()
        .cloned()
        .ok_or_else(|| malformed("players"))?;
    let next_state = states
        .get_mut(&next_player.label)
        .ok_or_else(|| malformed("next player state"))?;
    let old_revision = verified.revision();
    let previous_opportunities =
        optional_member::<u64>(&verified, "opportunity_sequence")?.unwrap_or_default();
    // Stock standard-trace v3 counts both a decision response and the pass
    // notification even though neither is stored as an external event row.
    let event_sequence = raw_member::<u64>(&verified, "event_sequence")?
        .checked_add(2)
        .ok_or_else(|| malformed("legacy event id exhausted"))?;
    let config = legacy_config
        .as_object()
        .ok_or_else(|| malformed("config"))?;
    let mut refs: serde_json::Map<String, Value> = raw_member(&verified, "ref_counters")?;
    let revision = transition.revision;
    let next_name = &next_player.label;
    let actor_name = state
        .player(priority)
        .map_err(io::Error::other)?
        .label
        .clone();
    let epoch = |key: &str| refs.get(key).and_then(Value::as_u64).unwrap_or_default();
    let mut frame: PriorityFrame = serde_json::from_value(json!({
        "seat": next_name, "revision": revision, "event_sequence": event_sequence,
        "opportunity_sequence": previous_opportunities, "turn_sequence": state.turn_sequence(),
        "priority_epoch": raw_member::<u64>(&verified,"priority_epoch")?,
        "active_player": raw_member::<String>(&verified,"active_player")?,
        "phase": raw_member::<String>(&verified, "phase")?,
        "step": raw_member::<String>(&verified, "step")?,
        "held": false, "auto_pass_empty": false,
        "manual_main": config.get("manual_active_main_phase").and_then(Value::as_bool).unwrap_or_default(),
        "special_actions": config.get("priority_special_actions_version").and_then(Value::as_u64)==Some(1),
        "shared_rooms": optional_member::<u64>(&verified,"split_permanent_face_values_version")?==Some(2),
        "land_plays_remaining": next_player.land_plays_remaining,
        "epochs": {"stack": epoch("yield_change:stack"), "draw": epoch(&format!("yield_change:draw:{next_name}")),
            "action": epoch(&format!("yield_change:action:{next_name}")), "public":epoch("yield_change:public")},
        "stack": [],
        "yield_policy": next_state["yield_policy"],
        "optimization": next_state["stats"].get("decision_optimization").cloned().unwrap_or_else(|| json!({})),
    })).map_err(io::Error::other)?;
    let (offers, target_candidates) = project_offers(&next_decision, state, &catalog)?;
    let generated = frame
        .optimization
        .entry("target_candidates_generated".into())
        .or_default();
    *generated = generated
        .checked_add(target_candidates)
        .ok_or_else(|| malformed("legacy target counter exhausted"))?;
    let legal = to_raw_value(&offers).map_err(io::Error::other)?;
    let rendered = plan_priority_window(
        &frame,
        &legal,
        PriorityControl {
            actor_in_game: true,
            controller: None,
        },
        &PriorityDecisions::new(decision.id.0),
    )
    .map_err(|failure| io::Error::other(format!("legacy priority projection: {failure:?}")))?;
    let pending = rendered
        .decisions
        .pending()
        .ok_or_else(|| malformed("rendered successor"))?;
    if rendered.outcome != WindowOutcome::PilotTaskIssued
        || pending.id() != format!("D{}", next_decision.id.0)
    {
        return Err(malformed(
            "legacy projection differs from authoritative native decision",
        ));
    }
    next_state["stats"]["decision_optimization"] = json!(rendered.optimization);
    refs.insert("decision".into(), json!(next_decision.id.0));
    let mut pass_names: Vec<String> = raw_member(&verified, "priority_passes")?;
    pass_names.push(actor_name.clone());
    let mut draft = verified.draft();
    draft.set("players", &states)?;
    draft.set("revision", &revision)?;
    draft.set("event_sequence", &event_sequence)?;
    draft.set("priority_player", next_name)?;
    draft.set("priority_passes", &pass_names)?;
    let pending_wire = legacy_decision_wire(&verified, pending, frame.shared_rooms)?;
    draft.set("pending_decision", &pending_wire)?;
    draft.set("opportunity_sequence", &rendered.opportunity["sequence"])?;
    draft.set("ref_counters", &refs)?;
    draft.append_opportunity(&rendered.opportunity)?;
    let encoded = draft.encode_with_capabilities(&rendered.decisions.checkpoint_capabilities())?;
    let before_hash = verified.state_hash().to_owned();
    drop(verified);
    let after_hash = encoded.state_hash;
    manifest["final_state_hash"] = json!(after_hash);
    let registry = manifest["semantics_fingerprint"]
        .as_str()
        .ok_or_else(|| malformed("semantics_fingerprint"))?;
    let (command_bytes, command_count) = journal_position(directory, "commands.jsonl")?;
    let (decision_bytes, _) = journal_position(directory, "decisions.jsonl")?;
    let (opportunity_bytes, _) = journal_position(directory, "opportunities.jsonl")?;
    let sequence = command_count
        .checked_add(1)
        .ok_or_else(|| malformed("legacy command id exhausted"))?;
    let decision_id = format!("D{}", decision.id.0);
    let shuffle_counts: serde_json::Map<String, Value> = states
        .iter()
        .map(|(seat, entry)| {
            (
                seat.clone(),
                entry["stats"]
                    .get("shuffle_count")
                    .cloned()
                    .unwrap_or_else(|| json!(0)),
            )
        })
        .collect();
    let command = as_jsonl(&json!({
        "action":"pass","action_template_id":"pass","actor":actor_name,"after_state_hash":after_hash,
        "before_state_hash":before_hash,"client_command_id":null,"command_id":format!("C{sequence}"),
        "continuation":null,"decision_id":decision_id,"execution":"external_decision","modes":[],
        "normalized_payload":{"label":"Pass priority"},"payload":{"label":"Pass priority"},"principal":format!("pilot:{actor_name}"),
        "rng":{"consumed":false,"results":{},"shuffle_counts_after":shuffle_counts,"shuffle_counts_before":shuffle_counts},
        "selected_costs":{},"selected_object_refs":[],
        "semantics":{"card_program_schema_version":2,"card_programs_used":{},"programs_used":[],
            "registry_hash":registry,"registry_schema_version":1},
        "semantics_fingerprint":registry,"sequence":sequence,"targets":[],"x":null,
    }))?;
    let audit = as_jsonl(&json!({
        "accepted":true,"action":"pass","action_id":"pass","actor":actor_name,
        "before_state_hash":before_hash,"after_state_hash":after_hash,"automatic":false,
        "decision_id":decision_id,"principal":format!("pilot:{actor_name}"),"sequence":sequence,
        "revision_before":old_revision,"revision_after":revision,"execution":"external_decision",
    }))?;
    let opportunity = as_jsonl(&rendered.opportunity)?;
    directory.commit(RecordUpdate {
        previous_state_hash: &before_hash,
        manifest: &serde_json::to_vec(&manifest).map_err(io::Error::other)?,
        checkpoint: &encoded.bytes,
        journals: [
            JournalUpdate::Append {
                previous_bytes: command_bytes,
                suffix: &command,
            },
            JournalUpdate::Unchanged,
            JournalUpdate::Append {
                previous_bytes: decision_bytes,
                suffix: &audit,
            },
            JournalUpdate::Append {
                previous_bytes: opportunity_bytes,
                suffix: &opportunity,
            },
        ],
    })?;
    Ok(NativeRecordHandoff {
        revision,
        next_priority: next_name.clone(),
        before_hash,
        after_hash,
    })
}

fn journal_position(directory: &GameRecordDirectory, name: &str) -> io::Result<(u64, u64)> {
    let Some(reader) = directory.open_journal(name)? else {
        return Ok((0, 0));
    };
    let bytes = reader.get_ref().metadata()?.len();
    let count = if name == "commands.jsonl" {
        let mut count = 0;
        for line in reader.lines() {
            if !line?.trim().is_empty() {
                count += 1;
            }
        }
        count
    } else {
        0
    };
    Ok((bytes, count))
}

fn as_jsonl(value: &Value) -> io::Result<Vec<u8>> {
    let mut result = serde_json::to_vec(value).map_err(io::Error::other)?;
    result.push(b'\n');
    Ok(result)
}

fn legacy_ref(state: &State, object: ObjectRef) -> io::Result<&str> {
    state
        .object(object)
        .map_err(io::Error::other)?
        .legacy_identity()
        .map(|historic| historic.public_ref.as_str())
        .ok_or_else(|| malformed("missing legacy reference"))
}

fn legacy_decision_wire(
    verified: &crate::VerifiedCheckpoint,
    decision: &crate::PriorityDecision,
    shared_rooms: bool,
) -> io::Result<Value> {
    use crate::priority_submission_contract as contract;

    // The prior envelope identifies its compatible protocol variant. These
    // names are v3 response metadata; the Game issues every actual offer.
    let previous: Value = raw_member(verified, "pending_decision")?;
    let actions: Vec<String> = serde_json::from_value(previous["allowed_actions"].clone())
        .map_err(|_| malformed("pending_decision.allowed_actions"))?;
    let base = if shared_rooms {
        contract::PRIORITY_ACTIONS_WITH_ROOMS
    } else {
        contract::PRIORITY_ACTIONS
    };
    let mut with_companion = base.to_vec();
    let slot = with_companion
        .iter()
        .position(|name| *name == "stage_cast_lifecycle")
        .expect("legacy priority contract registers cast lifecycle");
    with_companion.insert(slot + 1, "companion_to_hand");
    if !actions.iter().map(String::as_str).eq(base.iter().copied())
        && !actions
            .iter()
            .map(String::as_str)
            .eq(with_companion.iter().copied())
    {
        return Err(unsupported("legacy priority action envelope"));
    }
    let mut result = serde_json::to_value(decision).map_err(io::Error::other)?;
    result["allowed_actions"] = json!(actions);
    Ok(result)
}

fn signed_offer(mut value: Value) -> io::Result<Value> {
    let raw = to_raw_value(&value).map_err(io::Error::other)?;
    let mut bytes = String::new();
    write_value(&mut bytes, &raw).map_err(|_| malformed("proposal fingerprint"))?;
    // ActionOffer's historical signature uses ensure_ascii=True, unlike
    // authoritative checkpoint hashes. The common writer already sorted and
    // escaped the JSON; this step changes only its non-ASCII wire encoding.
    if bytes.bytes().any(|byte| byte >= 0x7f) {
        let mut ascii = String::with_capacity(bytes.len());
        for unit in bytes.encode_utf16() {
            if unit < 0x7f {
                ascii.push(char::from(unit as u8));
            } else {
                write!(&mut ascii, r"\u{unit:04x}").expect("writing to String cannot fail");
            }
        }
        bytes = ascii;
    }
    value["proposal_fingerprint"] = json!(sha256_hex(bytes.as_bytes()));
    Ok(value)
}

fn mana_symbol(color: ManaColor) -> &'static str {
    ["W", "U", "B", "R", "G", "C"][color.index()]
}

fn cost_label(cost: ManaCost) -> String {
    let mut result = String::new();
    if cost.generic > 0 {
        result.push_str(&format!("{{{}}}", cost.generic));
    }
    for color in ManaColor::ALL {
        for _ in 0..cost.colored[color.index()] {
            result.push('{');
            result.push_str(mana_symbol(color));
            result.push('}');
        }
    }
    result
}

fn project_offers(
    decision: &Decision,
    state: &State,
    catalog: &Catalog,
) -> io::Result<(Value, u64)> {
    let seat = &state
        .player(decision.actor)
        .map_err(io::Error::other)?
        .label;
    if state.battlefield().any(|card| {
        catalog.card(&card.definition).is_some_and(|definition| {
            definition
                .abilities
                .iter()
                .any(|ability| matches!(ability.kind, AbilityKind::CastCost { .. }))
        })
    }) {
        return Err(unsupported(
            "legacy offer projection with active cost modifiers",
        ));
    }
    let mut actions = Vec::new();
    let mut casts = Vec::new();
    let mut mana = Vec::new();
    let mut target_candidates = 0u64;
    for offer in &decision.offers {
        let revision = decision.revision;
        match &offer.action {
            Action::Pass => actions.push(json!({"action":"pass","id":"pass","label":"Pass priority"})),
            Action::Concede => actions.push(signed_offer(json!({
                "schema_version":1,"action":"concede","id":"concede","label":"Concede game",
                "kind":"concede","expiry_revision":revision,"seat":seat,
                "choice_schema":{"confirm_concede":{"default":true,"label":"Concede and leave the remaining players in the game",
                    "legal_values":[true],"required":true,"type":"boolean"}},
            }))?),
            Action::Cast { source, ability } => {
                let card = state.object(*source).map_err(io::Error::other)?;
                let definition = catalog.card(&card.definition).ok_or_else(|| malformed("cast definition"))?;
                let program = catalog.ability(ability).ok_or_else(|| malformed("cast ability"))?;
                if card.zone != Zone::Hand || program.targets.as_slice() != [TargetRequirement::AnyTarget] {
                    return Err(unsupported("legacy projection for this cast offer"));
                }
                let cost = definition.mana_cost.ok_or_else(|| malformed("cast cost"))?;
                let requirements = json!({"GENERIC":cost.generic,"W":cost.colored[0],"U":cost.colored[1],
                    "B":cost.colored[2],"R":cost.colored[3],"G":cost.colored[4],"C":cost.colored[5]});
                let slots = offer.choices.iter().filter(|choice| choice.id.starts_with("target_")).collect::<Vec<_>>();
                let [slot] = slots.as_slice() else { return Err(unsupported("legacy target slots")); };
                let targets = slot.options.iter().map(|choice| match choice {
                    ChoiceValue::Target { target: Target::Player { seat } } => {
                        Ok(state.player(*seat).map_err(io::Error::other)?.label.as_str())
                    }
                    ChoiceValue::Target { target: Target::Object { object } } => legacy_ref(state, *object),
                    _ => Err(unsupported("legacy target kind")),
                }).collect::<io::Result<Vec<_>>>()?;
                target_candidates = target_candidates.checked_add(targets.len() as u64)
                    .ok_or_else(|| malformed("legacy target counter exhausted"))?;
                let schema = json!({
                    "categories":["player","permanent"],"count":1,"predicate":"damageable","legal_refs":targets,
                    "zones":["player","battlefield"],"groups":[{"id":"target_0","min":1,"max":1,"distinct":true,
                        "allow_reuse":false,"different_from_groups":[],"legal_refs":targets,"categories":["player","permanent"],
                        "zones":["player","battlefield"]}],
                });
                let reference = legacy_ref(state,*source)?;
                let cost = cost_label(cost);
                casts.push(reference);
                actions.push(signed_offer(json!({
                    "schema_version":1,"id":format!("cast:{reference}"),"action":"cast","kind":"cast","seat":seat,
                    "label":format!("Cast {} — {cost}",definition.name),"expiry_revision":revision,
                    "card":reference,"from":"hand","auto_pay":true,"cost":cost,"target_schema":schema,
                    "cost_options":[{"id":"normal","kind":"mana","requirements":requirements,"target_schema":schema}],
                }))?);
            }
            Action::Activate { source, ability } => {
                let card = state.object(*source).map_err(io::Error::other)?;
                let definition = catalog.card(&card.definition).ok_or_else(|| malformed("mana definition"))?;
                let program = catalog.ability(ability).ok_or_else(|| malformed("activation definition"))?;
                let AbilityKind::Activated { activation } = &program.kind else {
                    return Err(unsupported("legacy activation form"));
                };
                let ActivationResult::Mana(ManaOutput::FixedBundle(bundle)) = &activation.result else {
                    return Err(unsupported("legacy activation result"));
                };
                if !definition.basic || !activation.cost.tap_source || activation.cost.sacrifice_source
                    || activation.cost.costs_mana() || bundle.iter().map(|amount| u64::from(*amount)).sum::<u64>() != 1
                {
                    return Err(unsupported("legacy non-intrinsic mana activation"));
                }
                let color = ManaColor::ALL.into_iter().find(|color| bundle[color.index()] == 1)
                    .ok_or_else(|| malformed("one-unit mana source"))?;
                let [subtype] = definition.subtypes.as_slice() else { return Err(unsupported("legacy basic land subtype")); };
                let intrinsic = format!("intrinsic_{}",subtype.to_lowercase());
                let reference = legacy_ref(state,*source)?;
                let symbol = mana_symbol(color);
                mana.push(json!({"a":intrinsic,"i":20000,"mana_ability":1,"s":reference,"tap":1,"z":"battlefield"}));
                actions.push(signed_offer(json!({
                    "schema_version":1,"id":format!("activate:{reference}:{intrinsic}"),"action":"activate","kind":"activate",
                    "seat":seat,"label":format!("{} — Add {{{symbol}}}.",definition.name),"expiry_revision":revision,
                    "ability":intrinsic,"source":reference,"from":"battlefield","mana_ability":true,"cost_summary":{"tap":1},
                    "mana_tag":{"cr_rule":"605.3a","fixed_output":true,"has_side_effect":false,"kind":"pure_tap",
                        "reversible_if_unspent":true,"self_funding":true,"spends_mana":false},
                }))?);
            }
            _ => return Err(unsupported("legacy projection for a successor offer")),
        }
    }
    actions.sort_by_key(|row| match row["action"].as_str() {
        Some("pass") => 0,
        Some("cast") => 1,
        Some("activate") => 2,
        _ => 3,
    });
    Ok((
        json!({
            "actions":actions,"cast":casts,"lands":[],"abilities":[],"mana_abilities":mana,"special_actions":[],
            "diagnostic":{"unpayable":[],"unresolved_cost_semantics":[]},
        }),
        target_candidates,
    ))
}
