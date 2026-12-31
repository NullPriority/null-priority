"""Hub-only launch challenges and replay of Antigravity Desktop evidence."""
from pathlib import Path
import json
import secrets
import time

import active_target
import antigravity_runtime as native
import campaign_guard as guard


def _read(root, ref):
    return guard.artifact(root, ref, True)


def _event(root, phase, ref, controller):
    with (Path(root).parent / "phase.jsonl").open("rb") as rows:
        found = []
        for raw in rows:
            guard.require(raw.endswith(b"\n"), "truncated native controller ledger")
            row = guard.decode(raw)
            if (row.get("phase") == phase and row.get("role") == "hub"
                    and row.get("controller_id") == controller and row.get("native_ref") == ref):
                found.append(row)
    guard.require(len(found) == 1, "missing or duplicate native controller pin")
    return found[0]


def _plan(root, intent):
    plan = _read(root, intent["plan"])
    control = intent["control"]
    cards, authors, _, included, jobs = guard.validate_plan(plan)
    assignment = _read(root, control["assignment_ref"])
    guard.validate_assignment(assignment, control["assignment_ref"]["sha256"], plan, cards, included, jobs)
    guard.require(control["controller_id"] == plan["controller_id"]
                  and intent["candidate"] == plan["candidate"], "unbound native plan")
    return plan, authors


def _identity(row):
    return dict(run_id=row["run_id"], wave_id=row["control"]["wave"], role="hub",
                batch_id="native", cohort_id=row["cohort_id"], attempt_id=row["nonce"],
                controller_id=row["control"]["controller_id"], target_revision=row["revision"])


def _review_scope(root, intent):
    from provider_adapter import verify_prospective_policy

    policy = intent["policy"]
    guard.require(isinstance(policy, dict) and policy.get("successor_ref") == intent["plan"],
                  "missing prospective reviewer policy")
    approved = verify_prospective_policy(root, **policy)
    prior = _read(root, policy["qualification"]["native_ref"])
    probe = _read(root, prior["intent_ref"])
    guard.require(approved["reviewer_route"]["provider"] == "gemini"
                  and all(probe[k] == intent[k] for k in ("revision", "workspace", "parent_id", "candidate")),
                  "wrong or stale native reviewer qualification")
    return approved


def _operation_scope(root, row, plan, proposal, action):
    config = proposal["configuration"]
    runtime = config["effective"]["runtime"]
    guard.require(proposal["control"] == row["control"] and config["identity"]["role"] == row["role"]
                  and runtime["provider"] == "gemini" and runtime["effort"] == row["effort"]
                  and action["key"] == row["policy"]["action_key"]
                  and action["kind"] == row["policy"]["kind"], "native operation mismatch")
    kind = action["kind"]
    guard.require(kind in {"PROPOSE_HANDOFF", "INTEGRATE_HANDOFF", "ASSEMBLE", "REVIEW_PUBLICATION"},
                  "not an executable native action")
    view = _read(root, proposal["input"])
    if view.get("verification_dispatch"):
        dispatch = _read(root, view["verification_dispatch"])
        guard.require(dispatch["plan_sha256"] == row["plan"]["sha256"], "wrong native action plan")
    prospective = proposal.get("native_lanes", {}).get("prospective")
    if prospective is not None:
        guard.require(prospective["successor_ref"] == row["plan"], "wrong native successor")
    if view.get("frozen_cohort"):
        guard.require(view["frozen_cohort"] == plan["cohort_id"], "wrong native cohort")
    assignment = _read(root, row["control"]["assignment_ref"])
    batches = {b["batch_id"]: b for b in assignment["batches"]}
    if kind == "PROPOSE_HANDOFF":
        item = action["handoff"]
        guard.require(any(set(b["oracle_ids"]) == set(item["oracle_ids"])
                          and set(b["write_paths"]) == set(item["write_paths"])
                          and b["worker_id"] == item["owner"] for b in batches.values()),
                      "handoff is not owned by the sealed worker")
    elif kind == "REVIEW_PUBLICATION":
        guard.require(action["cohort"] == row["cohort_id"], "wrong review cohort")
    else:
        ids = [action["batch_id"]] if kind == "INTEGRATE_HANDOFF" else action["batch_ids"]
        guard.require(ids and set(ids) <= set(batches), "foreign integration handoff")


def issue(target, *, control, plan_ref, role, parent_id, effort, body, purpose, policy=None):
    """Prepare one native child message. No model is invoked by this command."""
    import hub_control
    from hub_evidence import record, save

    root, ledger, hold = hub_control._lineage(target)
    guard.require(isinstance(target, active_target.Snapshot) and target.revision,
                  "native launch requires committed target")
    guard.require(role in {"certifier", "mapper", "hub", "bounded_author", "author", "difficult_author"}
                  and purpose in {"probe", "review", "operation"}
                  and (purpose == "probe" or (purpose == "review") == (role == "certifier"))
                  and effort in {"low", "medium", "high"} and (role != "certifier" or effort == "high")
                  and isinstance(body, str) and body.strip() and "\r" not in body, "invalid native request")
    with active_target.writer_lease(hold):
        active_target.require_current(target)
        run = hub_control._check_control(control, root, ledger)
        plan = _read(root, plan_ref)
        guard.require(run == plan["run_id"] and plan["candidate"]["commit"] ==
                      active_target.checkout_commit(target), "wrong native source or run")
        native.require_channel(parent_id)
        row = dict(host=native.HOST, model_id=native.MODEL, effort=effort, role=role,
                   purpose=purpose, parent_id=parent_id, plan=plan_ref, candidate=plan["candidate"],
                   revision=target.revision, workspace=target.workspace, control=control,
                   run_id=run, cohort_id=plan["cohort_id"], nonce=secrets.token_hex(24),
                   issued_ns=time.time_ns(), policy=policy)
        _plan(root, row)
        if purpose == "review":
            _review_scope(root, row)
        elif purpose == "operation":
            # Operational launches go through the latest keyed proposal. Probes
            # can qualify a capability but never count as production output.
            guard.require(isinstance(policy, dict) and set(policy) == {"proposal", "action_key", "kind"},
                          "missing approved native action")
            action = hub_control.authorize_action(target, policy["proposal"], policy["action_key"],
                                                   policy["kind"], source=plan["candidate"]["commit"])
            proposal = _read(root, policy["proposal"])
            _operation_scope(root, row, plan, proposal, action)
        else:
            guard.require(policy is None, "probe is not a production action")
        token = guard.digest(json.dumps(row, sort_keys=True, separators=(",", ":")).encode())
        prompt = "Null Priority " + purpose + " " + role + " " + token + "\n" + body
        row["request_sha256"] = guard.digest(prompt.encode())
        ref = save(root, row)
        record(ledger, _identity(row), "native_intent", native_ref=ref)
    return dict(intent_ref=ref, message=prompt)


def _observe(root, ref, agent, invocation):
    intent = _read(root, ref)
    plan, authors = _plan(root, intent)
    pin = _event(root, "native_intent", ref, plan["controller_id"])
    guard.require(all(pin.get(k) == v for k, v in _identity(intent).items()), "native request pin differs")
    if intent["role"] == "certifier":
        guard.require(agent not in authors and agent != plan["controller_id"], "reviewer not independent")
    witness = native.observe(agent, invocation, intent["parent_id"])
    guard.require(witness["agent_id"] == agent and witness["invocation_id"] == invocation
                  and witness["completed"] is True and witness["provider"] == "gemini"
                  and witness["host"] == intent["host"] == native.HOST
                  and witness["model_id"] == intent["model_id"] == native.MODEL
                  and witness["effort"] == intent["effort"]
                  and witness["parent_id"] == intent["parent_id"]
                  and Path(witness["workspace"]) == Path(intent["workspace"])
                  and intent["issued_ns"] <= witness["started_ns"] <= time.time_ns()
                  and witness["request_sha256"] == intent["request_sha256"],
                  "native host, invocation, route or request mismatch")
    return dict(intent_ref=ref, observation=witness), intent


def capture(target, *, intent_ref, agent_id, invocation_id):
    from hub_control import _lineage, _check_control
    from hub_evidence import record, save

    root, ledger, hold = _lineage(target)
    with active_target.writer_lease(hold):
        active_target.require_current(target)
        receipt, intent = _observe(root, intent_ref, agent_id, invocation_id)
        guard.require(_check_control(intent["control"], root, ledger) == intent["run_id"]
                      and intent["revision"] == target.revision and intent["candidate"]["commit"] ==
                      active_target.checkout_commit(target), "stale native capture")
        ref = save(root, receipt)
        with ledger.open("rb") as rows:
            for raw in rows:
                prior = guard.decode(raw)
                if prior.get("phase") == "native_capture":
                    guard.require(prior.get("attempt_id") != intent["nonce"]
                                  and prior.get("invocation_id") != invocation_id, "replayed native capture")
        record(ledger, _identity(intent), "native_capture", native_ref=ref, invocation_id=invocation_id)
    return ref


def replay(root, ref, *, purpose, role):
    receipt = _read(root, ref)
    guard.require(isinstance(receipt, dict) and isinstance(receipt.get("observation"), dict)
                  and "intent_ref" in receipt, "missing trusted native evidence")
    observation = receipt["observation"]
    actual, intent = _observe(root, receipt["intent_ref"], observation["agent_id"], observation["invocation_id"])
    pin = _event(root, "native_capture", ref, intent["control"]["controller_id"])
    guard.require(actual == receipt and intent["purpose"] == purpose and intent["role"] == role
                  and pin.get("invocation_id") == observation["invocation_id"]
                  and all(pin.get(k) == v for k, v in _identity(intent).items()), "unqualified native capture")
    return observation, intent


def usable(root, ref, role, runtime, target, controller_id):
    witness, intent = replay(root, ref, purpose="probe", role=role)
    guard.require(intent["control"]["controller_id"] == controller_id and intent["revision"] == target.revision
                  and Path(intent["workspace"]) == Path(target.workspace)
                  and intent["candidate"]["commit"] == active_target.checkout_commit(target)
                  and all(witness[k] == runtime[k] for k in ("host", "model_id", "effort", "provider")),
                  "stale native qualification or wrong operation")
    native.require_channel(intent["parent_id"])
    return witness


def reviewer(root, plan_ref, dispatch_ref, ref):
    observation, intent = replay(root, ref, purpose="review", role="certifier")
    dispatch = _read(root, dispatch_ref)
    plan = _read(root, plan_ref)
    guard.envelope(dispatch, plan)
    guard.require(intent["plan"] == plan_ref and dispatch["plan_sha256"] == plan_ref["sha256"]
                  and dispatch["cohort_id"] == plan["cohort_id"]
                  and dispatch["agent_id"] == observation["agent_id"]
                  and dispatch["invocation_id"] == observation["invocation_id"]
                  and dispatch["target_revision"] == intent["revision"]
                  and dispatch["native_intent"] == _read(root, ref)["intent_ref"]
                  and intent["policy"]["successor_ref"] == plan_ref, "native review dispatch differs")
    policy = _review_scope(root, intent)
    guard.require(all(observation[k] == v for k, v in policy["reviewer_route"].items()),
                  "wrong observed reviewer route")
    return {**{k: dispatch[k] for k in ("schema", "run_id", "controller_id", "cohort_id",
                                        "plan_sha256", "candidate")}, **observation,
            "dispatch_ref": dispatch_ref, "rollout": ref, "native_plan": plan_ref}
