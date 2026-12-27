"""Authorize one reserved author checkpoint. Never start a worker here.

The trusted controller supplies its current target, dispatch action with the
journal's full portfolio, and evidence containing worker_id, observed,
request, context (including control), snapshot and optional predecessor_refs.
Map each planner predecessor batch ID to a saved artifact of its exact
acknowledged snapshot.handoffs row. Keep this call outside Journal.update.
The returned packet reference is admission evidence only. Worktree readiness
and native lifecycle receipts remain separate obligations.

After a reviewed factory-only upgrade, submit the new source in the portfolio
and snapshot, plus evidence.worktree pointing to the prepared author checkout.
The seal and diagnostic pins remain on the original commit.
"""

from pathlib import Path
import subprocess

import campaign_guard as guard
import hub_control as ctl
from campaign_guard import require, strings
from campaign_planner import _overlap
from leases import paths

FACTORY_MODEL = "gpt-6.3-astra"
FACTORY_EFFORT = "medium"


def _claims_path(target):
    common = subprocess.check_output(
        ["git", "--no-optional-locks", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=target.workspace, text=True,
    ).strip()
    return Path(common) / "shared-development" / "claims.json"


def _check_claims(path, sealed, worker, writes):
    actual = guard.decode(path.read_bytes())
    for claims in (sealed, actual):
        require({p for p, owner in claims.items() if owner == worker} == set(writes),
                "wrong worker claims")
        others = [p.casefold() for p, owner in claims.items() if owner != worker]
        require(not _overlap(paths(writes), others), "conflicting worker claims")


def _one(matches, label):
    require(len(matches) == 1, "expected exactly one " + label)
    return matches[0]


def _worker_head(target, path, worker, source):
    tree = ctl.active_target._path(path)
    require(tree.name == worker["worktree"] and tree != Path(target.workspace),
            "different author worktree")

    def git(cwd, *args):
        return ctl.active_target._run(cwd, "git", "--no-optional-locks", "--no-replace-objects", *args)

    common = ("rev-parse", "--path-format=absolute", "--git-common-dir")
    require(Path(git(tree, "rev-parse", "--show-toplevel")) == tree
            and Path(git(tree, *common)) == Path(git(target.workspace, *common))
            and git(tree, "rev-parse", "HEAD") == source
            and not git(tree, "status", "--porcelain", "--untracked-files=all"),
            "wrong or dirty author checkout")


def _binding(target, proof, step):
    """Caller holds the existing writer lease. Do not reacquire it here."""
    import migration

    state = migration.database(target).read()
    bound = migration.current(target, state)
    require(bound.get("previous_source") == proof["sealed_source"] and bound["source"] == proof["source"]
            and bound.get("review_sha256") and state["review"]["diff_sha256"] == proof["diff_sha256"],
            "missing reviewed factory-only upgrade")
    for row in state.get("requests", {}).values():
        if row["role"] != "author":
            continue
        prior = row["portfolio"]["checkpoints"][row["index"]]
        if set(prior["ids"]).intersection(step["ids"]):
            require(row["source"] == proof["source"] and not row["runtime"].get("started_at") and
                    (row["runtime"]["kind"] in {"spawn_requested", "continued"} and "authorization" not in row
                     or row["runtime"]["kind"] == "released" and row.get("rejected") is True),
                    "assignment already in use")
    return bound["review_sha256"]


def _upgrade(target, spec, source, step, worker, worktree):
    import migration

    require(ctl.active_target.checkout_commit(target) == source and
            not migration._git(target, "status", "--porcelain", "--untracked-files=all"),
            "wrong or dirty controller checkout")
    _worker_head(target, worktree, worker, source)
    old = spec["base"]
    digest = migration.skill_delta(target, old, source)
    require(migration._git(target, "rev-parse", old + "^{tree}").decode().strip() == spec["tree"]
            and not migration._git(target, "diff", "--name-only", old, source, "--", *step["writes"]),
            "different sealed tree or changed worker paths")
    proof = dict(sealed_source=old, sealed_tree=spec["tree"], diagnostic_head=old,
                 source=source, diff_sha256=digest, worktree=worktree)
    with ctl.active_target.writer_lease(ctl._lineage(target)[2]):
        ctl.active_target.require_current(target)
        proof["review_sha256"] = _binding(target, proof, step)
    return proof


def _scope(target, action, evidence):
    control = evidence["context"]["control"]
    root = Path(target.campaign_root)
    wave, worker_id = control["wave"], evidence["worker_id"]
    ledger = root / "phase.jsonl"
    assignment, spec = ctl._legacy_seal(root, root / "artifacts", ledger, wave,
                                        control["assignment_ref"], control["controller_id"])
    seal = guard.decode((root / wave / "seal.json").read_bytes())
    source, portfolio, index = action["source"], action["portfolio"], action["index"]
    guard.sha(source, 40, "checkpoint source")
    require(source == evidence["snapshot"]["source"]
            and (index != 0 or source == portfolio["source"])
            and spec["target_revision"] == target.revision, "stale checkpoint")
    identity = evidence["request"]["identity"]
    require(identity["role"] in {"author", "difficult_author", "bounded_author"}
            and identity["run_id"] == assignment["run_id"] and identity["campaign_id"] == root.name
            and seal["assignment"] == control["assignment_ref"], "wrong author run")
    require(type(index) is int and 0 <= index < len(portfolio["checkpoints"]), "invalid checkpoint")
    step = portfolio["checkpoints"][index]
    batch = _one([b for b in assignment["batches"] if b["worker_id"] == worker_id], "sealed batch")
    worker = spec["workers"][worker_id]
    ids = strings(step["ids"], "checkpoint IDs")
    rows = guard.indexed(assignment["cards"], "assignment")
    require(ids == strings(batch["oracle_ids"], "batch IDs")
            == {i for i, row in rows.items() if row["worker_id"] == worker_id}
            and strings(step["writes"], "checkpoint writes") == set(worker["paths"])
            == strings(batch["write_paths"], "batch writes")
            and portfolio["owner"] == worker["owner"] and portfolio["route"] == worker["route"],
            "checkpoint differs from sealed worker")
    require(worker["worktree"] and Path(worker["worktree"]).name == worker["worktree"],
            "invalid worker worktree")
    expected = dict(phase="sealed", role="hub", wave_id=wave, run_id=assignment["run_id"],
                    controller_id=control["controller_id"], source=spec["base"], target_revision=target.revision,
                    assignment=seal["assignment"], contract=seal["contract"], batch_id=batch["batch_id"],
                    assignment_sha256=seal["assignment"]["sha256"])
    require(any(all(row.get(k) == v for k, v in expected.items())
                and strings(row["oracle_ids"], "ledger IDs") == ids for row in ctl._rows(ledger)),
            "missing hub seal for this batch and contract")
    cards = [rows[i] for i in step["ids"]]
    proof = None
    if source != spec["base"]:
        require(index == 0 and evidence.get("worktree")
                and all(c.get("source", source) == source for c in evidence["snapshot"]["cards"]
                        if c["oracle_id"] in ids), "stale checkpoint")
        for entry in ctl._rows(ledger):
            if entry.get("wave_id") == wave and entry.get("run_id") == assignment["run_id"]:
                require(entry["phase"] in {"sealed", "queued"} or
                        (entry["phase"] in {"action_started", "action_done", "action_retry"}
                         and entry.get("factory_request") and entry.get("source") == source),
                        "assignment already used")
        _materials(root / "artifacts", seal, spec, cards, recovering=True)
        proof = _upgrade(target, spec, source, step, worker, evidence["worktree"])
    return seal, spec, worker, step, cards, proof


def _materials(artifacts, seal, spec, rows, *, recovering):
    from hub_evidence import save

    refs, cards = [seal["assignment"], seal["contract"]], []
    for row in rows:
        oid = row["oracle_id"]
        info = spec["sources"][oid]
        require(info["diagnostic_head"] == spec["base"]
                and info["source_sha256"] == row["source_sha256"], "stale card source")
        for field in ("source", "diagnostic"):
            path = Path(info[field]).resolve(strict=True)
            require(path.is_relative_to(artifacts.parent.resolve()), "external card evidence")
            data = path.read_bytes()
            require(guard.digest(data) == info[field + "_sha256"], "changed card evidence")
            digest = info[field + "_sha256"]
            refs.append(dict(path=digest, sha256=digest) if recovering else save(artifacts, data))
            if field == "source":
                source = guard.decode(data)
        card = source["card"]
        require(card["oracle_id"] == oid, "wrong card source")
        faces = card["faces"] or [{k: card[k] for k in ("name", "type_line", "oracle_text", "mana_cost")}]
        cards.append(dict(row, faces=faces, rulings=source["rulings"]))
    return refs, cards


def _predecessors(artifacts, evidence, handoff):
    refs = evidence.get("predecessor_refs", {})
    require(strings(handoff["predecessors"], "predecessors", allow_empty=True) == set(refs),
            "unverified predecessors")
    for key, ref in refs.items():
        prior = _one([p for p in evidence["snapshot"]["handoffs"] if p["batch_id"] == key],
                     "acknowledged predecessor")
        require(prior == guard.artifact(artifacts, ref, True)
                and (prior["status"] == "accepted" or
                     prior["status"] in {"ready", "frozen"} and prior.get("integrated") is True),
                "unacknowledged predecessor")
    return refs


def _pending(row):
    runtime = row["runtime"]
    require(row["role"] == "author" and "authorization" not in row
            and runtime["kind"] in {"spawn_requested", "continued"}, "not an unsent author request")
    return {**row, "kind": "continue" if runtime["kind"] == "continued" else "spawn",
            "requested_model": runtime["requested_model"], "requested_effort": runtime["requested_effort"]}


def _episode(state, action, worker_id):
    """Select only the most recent authorization of this same checkpoint."""
    row = state["requests"][action["key"]]
    current = _pending(row)
    require(all(current[k] == action[k] for k in (
        "role", "key", "lease_key", "lane", "index", "source", "portfolio", "kind",
        "requested_model", "requested_effort")), "reservation differs from journal")
    lease = state["leases"]["claims"][row["lease_key"]]
    require(all(lease[k] == row[k] for k in ("lane", "index", "source", "portfolio")),
            "no matching active lease")
    step = row["portfolio"]["checkpoints"][row["index"]]
    prior = max((p for p in state["requests"].values()
                 if p["role"] == "author" and "authorization" in p and p["source"] == row["source"]
                 and set(p["authorization"]["ids"]) == set(step["ids"])),
                key=lambda p: p["number"], default=None)
    if prior is None:
        return None
    auth = prior["authorization"]
    require(prior["number"] < row["number"] and prior.get("rejected") is True
            and prior["runtime"]["kind"] == "released" and not prior["runtime"].get("started_at")
            and auth["worker_id"] == worker_id and set(auth["writes"]) == set(step["writes"])
            and all(auth[k] == prior[k] for k in ("key", "index", "lease_key", "source", "lane")),
            "prior approval lacks a matching pre-start rejection and release")
    release = _one([e for e in state["events"] if e.get("key") == prior["key"]
                    and e["kind"] == "released"], "rejection release")["receipt"]
    refusal = _one([e for e in state["events"] if e.get("key") == prior["key"]
                    and e["kind"] == "rejected"], "native rejection")
    native = "followup_task" if prior["runtime"]["operation"] == "continued" else "spawn_agent"
    require(refusal["observation_source"] == native and refusal["reason"], "unverified rejection")
    require(release["key"] == prior["key"] and (
        state["leases"]["rejected"].get(prior["key"]) == release["rejected"]
        if prior["index"] == 0 else prior.get("retry") and prior["lease_key"] == row["lease_key"]
        and prior["index"] == row["index"]), "different rejection release")
    return auth, release["rejected"]


def recover(target, row):
    """Recover only a fresh completed approval interrupted before the journal pin."""
    action = _pending(row)
    root = Path(target.campaign_root)
    artifacts = root / "artifacts"
    history = [r for r in ctl._rows(root / "phase.jsonl") if r.get("factory_request") == row["key"]]
    if not history or history[-1]["phase"] == "action_retry":
        return None
    last = history[-1]
    require(last["phase"] == "action_done", "interrupted approval needs hub reconciliation")
    receipt = guard.artifact(artifacts, last["receipt"], True)
    require(last["proposal"] == receipt["decision"] and last["action_key"] == receipt["approved_action"]
            and last["attempt_id"] == ctl._execution_id(target, last["action_key"]),
            "wrong approval episode")
    decision = guard.artifact(artifacts, receipt["decision"], True)
    evidence = dict(request=decision["configuration"], context=dict(control=decision["control"]),
                    snapshot=guard.artifact(artifacts, decision["input"], True),
                    worker_id=receipt["worker_id"], predecessor_refs=receipt["predecessor_refs"])
    if "upgrade" in receipt:
        evidence["worktree"] = receipt["upgrade"]["worktree"]
    return _authorize(target, action, evidence, existing=receipt)


def admit(target, action, evidence, *, journal):
    """Record and apply the hub's exact handoff. No launch authority on error."""
    retry = _episode(journal.read(), action, evidence["worker_id"])
    return _authorize(target, action, evidence, retry=retry)


def _authorize(target, action, evidence, *, retry=None, existing=None):
    from hub_evidence import save

    require(action["role"] == "author" and action["kind"] in {"spawn", "continue"}
            and all(isinstance(action[k], str) and action[k].strip() for k in ("lane", "key", "lease_key")),
            "invalid author reservation")
    seal, spec, worker, step, rows, proof = _scope(target, action, evidence)
    artifacts = Path(target.campaign_root) / "artifacts"
    claims = _claims_path(target)
    _check_claims(claims, seal["claims"], worker["worktree"], step["writes"])
    refs, cards = _materials(artifacts, seal, spec, rows, recovering=existing is not None)
    if existing is None:
        plan = ctl.record_plan(target, evidence["request"], evidence["context"], evidence["snapshot"],
                               evidence["observed"], factory_author=True, factory_retry=retry,
                               factory_request=action["key"])
        ref = plan["decision"]
    else:
        ref = existing["decision"]
    proposal = guard.artifact(artifacts, ref, True)
    require(proposal["factory_request"] == action["key"], "wrong approval request")
    runtime = proposal["configuration"]["effective"]["runtime"]
    require(runtime["provider"] == "openai" and runtime["host"] == "codex"
            and runtime["model_id"] == action["requested_model"] == FACTORY_MODEL
            and runtime["effort"] == action["requested_effort"] == FACTORY_EFFORT, "wrong author runtime")
    approved = _one([a for a in proposal["decision"]["actions"] if a["kind"] == "PROPOSE_HANDOFF"
                     and strings(a["handoff"]["oracle_ids"], "planned IDs") == set(step["ids"])],
                    "approved checkpoint handoff")
    handoff = approved["handoff"]
    require((existing is not None or
             {"key": approved["key"], "kind": approved["kind"]} in plan.get("pending", plan["actions"]))
            and handoff["owner"] == worker["owner"] and handoff["route"] == worker["route"]
            and strings(handoff["write_paths"], "planned writes") == set(step["writes"]),
            "different authorized handoff")
    predecessors = _predecessors(artifacts, evidence, handoff)
    receipt = {k: action[k] for k in ("key", "lease_key", "lane", "index", "source")}
    receipt.update(worker_id=evidence["worker_id"], worktree=worker["worktree"], revision=target.revision,
                   ids=step["ids"], writes=step["writes"], decision=ref,
                   approved_action=approved["key"], predecessor_refs=predecessors)
    if proof:
        receipt["upgrade"] = proof
    contract = dict(assigned_ids=step["ids"], claims=step["writes"], owner=worker["owner"],
                    source=action["source"], revision=target.revision, hub_intents=spec["hub"],
                    expected={i: spec["expected"][i] for i in step["ids"]}, priority=handoff["priority"],
                    reservation=dict(receipt), authority="Author only within the sealed checkpoint.")
    packet = ctl.handoff_packet(target, ref, approved["key"], contract, cards,
                                evidence=refs + list(predecessors.values()), factory_author=True)
    require(packet["role"] == "author" and packet["contract"] == contract and packet["cards"] == cards
            and packet["evidence"] == refs + list(predecessors.values()), "changed author packet")
    receipt["packet"] = existing["packet"] if existing is not None else save(artifacts, packet)

    def apply(current, environment):
        require(current == approved and environment["NULLPRIORITY_TARGET_REVISION"] == target.revision,
                "changed author approval")
        if proof:
            require(_binding(target, proof, step) == proof["review_sha256"], "upgrade changed")
        require(guard.decode((artifacts.parent / spec["key"] / "seal.json").read_bytes()) == seal,
                "changed author seal")
        _check_claims(claims, seal["claims"], worker["worktree"], step["writes"])
        require(guard.artifact(artifacts, receipt["packet"], True) == packet, "lost author packet")
        for reference in packet["evidence"]:
            guard.artifact(artifacts, reference)
        return receipt

    if proof:
        _worker_head(target, proof["worktree"], worker, action["source"])
    if existing is not None:
        require(existing == receipt, "different interrupted approval")
        if proof:
            with ctl.active_target.writer_lease(ctl._lineage(target)[2]):
                return apply(approved, ctl.active_target.launch_env(target))
        return apply(approved, ctl.active_target.launch_env(target))
    result = ctl.apply_action(target, ref, approved["key"], approved["kind"], source=action["source"],
                              controller_id=evidence["context"]["control"]["controller_id"],
                              operation=apply, factory_author=True, factory_request=action["key"])
    require(result == receipt, "cached approval belongs to a different reservation")
    return result
