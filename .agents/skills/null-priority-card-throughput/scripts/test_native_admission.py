"""Synthetic Antigravity SQLite fixtures. They never qualify an installed host."""
from contextlib import closing, nullcontext
from pathlib import Path
from unittest.mock import Mock, patch
import json
import shutil
import sqlite3
import time
import unittest
import uuid

import active_target
import antigravity_runtime as host
import campaign_guard as guard
import hub_control as ctl
import hub_evidence as hub
import native_admission as admission
import provider_adapter as provider
import test_report_adapter
from test_campaign_planner import family


def number(n):
    return bytes((n & 127 | 128,)) + number(n >> 7) if n >= 128 else bytes((n,))


def wire(**fields):
    out = bytearray()
    for key, value in fields.items():
        tag = int(key[1:]) << 3
        if type(value) is int:
            out += number(tag) + number(value)
        else:
            value = value.encode() if type(value) is str else value
            out += number(tag + 2) + number(len(value)) + value
    return bytes(out)


def conversation(root, workspace, parent, message, *, effort="medium", model=None, completed=True, response="review"):
    agent, turn, track = (str(uuid.uuid4()) for _ in range(3))
    native_id, label, display = {
        "medium": (1557, "gemini-helium-medium", "Medium"),
        "high": (1556, "gemini-helium-high", "High"),
        "low": (1558, "gemini-helium-low", "Low"),
    }[effort]
    now = time.time_ns()
    with closing(sqlite3.connect(root / "conversation_summaries.db")) as db:
        db.execute("CREATE TABLE IF NOT EXISTS conversation_summaries (conversation_id,status,not_fully_idle,"
                   "killed,step_count,workspace_uris,parent_conversation_id)")
        db.execute("INSERT INTO conversation_summaries VALUES (?,?,?,?,?,?,?)", (
            agent, "CASCADE_RUN_STATUS_IDLE", int(not completed), 0, 2, json.dumps([workspace.as_uri()]), parent))
        db.commit()
    with closing(sqlite3.connect(root / "conversations" / (agent + ".db"))) as db:
        db.execute("CREATE TABLE trajectory_meta (trajectory_id,cascade_id,trajectory_type,source)")
        db.execute("INSERT INTO trajectory_meta VALUES (?,?,4,1)", (track, agent))
        db.execute("CREATE TABLE steps (idx,step_type,status,metadata,step_format,has_subtrajectory,"
                   "error_details,step_payload)")
        db.execute("CREATE TABLE gen_metadata (idx,data)")
        origin = wire(f1=wire(f1=now // 10**9, f2=now % 10**9), f3=5, f12=turn,
                      f20=wire(f1=track, f4=agent), f40=wire(f1=parent))
        reply = wire(f3=2, f9=wire(f1=native_id), f11=native_id, f12=turn, f20=wire(f1=track, f2=1, f4=agent))
        content = wire(f1=message, f2=wire(f10=wire(f1=message)), f3="agent_message")
        db.execute("INSERT INTO steps VALUES (0,101,3,?,0,0,NULL,?)",
                   (origin, wire(f1=101, f4=3, f5=origin, f114=content)))
        db.execute("INSERT INTO steps VALUES (1,15,3,?,0,0,NULL,?)",
                   (reply, wire(f1=15, f4=3, f5=reply, f20=wire(f1=response, f8=response, f12=2))))
        db.execute("INSERT INTO gen_metadata VALUES (0,?)", (wire(
            f1=wire(f19=model or "gemini-4-helium", f21=f"Gemini Helium ({display})"),
            f3=wire(f1=native_id, f28=label), f4=turn),))
        db.commit()
    return agent, turn


class NativeRoutes(unittest.TestCase):
    def setUp(self):
        self.adapter = test_report_adapter.AdapterTests("test_positive")
        self.addCleanup(self.adapter.doCleanups)
        self.adapter.setUp()
        self.f = f = self.adapter.f
        self.home = f.root.resolve()
        self.root = self.home / "artifacts"
        self.root.mkdir()
        for path in self.home.glob("*"):
            if path.is_file():
                shutil.copyfile(path, self.root / path.name)
        f.root = self.root
        self.parent = str(uuid.uuid4())
        (self.home / "conversations").mkdir()
        self.enterContext(patch.object(host, "_home", return_value=self.home))
        self.channel = self.enterContext(patch.object(host, "require_channel"))
        self.target = active_target.Snapshot("test/repo", str(self.home), "delivery", str(self.home),
                                             "a" * 32, 3, "main", "a" * 40, "b" * 40)
        self.ledger = self.home / "phase.jsonl"
        self.ledger.write_bytes(b"")
        self.enterContext(patch.object(ctl, "_lineage", return_value=(
            self.root, self.ledger, self.home / "consolidation.json")))
        self.enterContext(patch.object(active_target, "writer_lease", return_value=nullcontext()))
        self.enterContext(patch.object(active_target, "require_current", return_value=self.target))
        self.enterContext(patch.object(active_target, "launch_env", return_value={}))
        self.enterContext(patch.object(active_target, "checkout_commit", return_value=f.target["commit"]))
        self.control = dict(controller_id="hub", wave="wave", assignment_ref=f.assignment_ref)
        folder = self.home / "wave"
        folder.mkdir()
        contract = hub.save(self.root, dict(key="wave", base=f.target["commit"]))
        refs = dict(assignment=f.assignment_ref, contract=contract)
        for key, value in refs.items():
            (folder / (key + ".json")).write_bytes(guard.artifact(self.root, value))
        (folder / "seal.json").write_text(json.dumps(refs), encoding="utf8")
        hub.record(self.ledger, dict(role="hub", wave_id="wave", run_id=f.plan["run_id"],
                   cohort_id="unit", batch_id="hub", attempt_id="initial"), "sealed",
                   assignment_sha256=f.assignment_ref["sha256"])
        self.prior = hub.save(self.root, f.plan)
        self.codex = {"profile": "openai-codex", "models": {"gpt-6.3-astra": {"efforts": ["medium", "high"]}}}
        self.context = dict(control=self.control, authority={"author_cap": 3},
                            capacity=dict(author_cap=3, active_authors=0, max_heavy_producers=1),
                            governor=dict(state="green", max_add=3))
        self.state = dict(source=f.target["commit"], cards=family("deck", 20, classification="new",
                          eligible=True, source_qualified=True), proven_routes=["known"],
                          metrics=dict(observation_id="sample", native_available=True, review_available=True,
                                       stable_inputs=True, review_capacity=50, verification_capacity=50))
        self.settings = dict(identity=dict(campaign_id="demo", run_id=f.plan["run_id"], role="bounded_author"),
                             profile={"profile_id": "gemini-native"})

    def start(self, role, effort, plan=None, **kwargs):
        return admission.issue(self.target, control=self.control, plan_ref=plan or self.prior, role=role,
                               effort=effort, parent_id=self.parent, body="Synthetic role packet",
                               purpose=kwargs.pop("purpose", "probe"), **kwargs)

    def complete(self, issued, effort="medium", **kwargs):
        agent, turn = conversation(self.home, self.home, self.parent, issued["message"], effort=effort, **kwargs)
        ref = admission.capture(self.target, intent_ref=issued["intent_ref"], agent_id=agent, invocation_id=turn)
        return ref, agent, turn

    def inventory(self, ref):
        return {"profile": "gemini-native", "host": "antigravity", "qualification_ref": ref,
                "models": {"gemini-helium": {"efforts": ["low", "medium", "high"]}}}

    def plan(self):
        return ctl.record_plan(self.target, self.settings, self.context, self.state, 1000)

    def test_native_author_codex_review_packet_apply_and_stale_channel(self):
        ref, _, _ = self.complete(self.start("bounded_author", "medium"))
        self.context["capabilities"] = dict(operation=self.inventory(ref), certifier=self.codex)
        row = self.plan()
        key = row["actions"][0]["key"]
        decision = guard.artifact(self.root, row["decision"], True)
        handoff = decision["decision"]["actions"][0]["handoff"]
        contract = dict(source=self.state["source"], owner=handoff["owner"],
                        assigned_ids=handoff["oracle_ids"], claims=handoff["write_paths"])
        cards = [dict(oracle_id=k, faces=["front"], rulings=[], material_clauses=["one"],
                      required_tests=["fixture"]) for k in handoff["oracle_ids"]]
        packet = ctl.handoff_packet(self.target, row["decision"], key, contract, cards, evidence=[ref])
        self.assertEqual(cards, packet["cards"])
        op = Mock(return_value={"received": len(cards)})
        def apply():
            return ctl.apply_action(self.target, row["decision"], key, "PROPOSE_HANDOFF",
                                    source=self.state["source"], controller_id="hub", operation=op)
        self.channel.side_effect = ValueError("host disconnected")
        with self.assertRaisesRegex(ValueError, "disconnected"):
            apply()
        op.assert_not_called()
        self.channel.side_effect = None
        self.assertEqual(apply(), apply())
        op.assert_called_once()

    def test_wrong_agent_invocation_model_effort_completion_or_packet_fails(self):
        request = self.start("hub", "high")
        for change in (dict(model="other"), dict(completed=False), dict(effort="medium"), dict(message="other")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                content = change.pop("message", request["message"])
                self.complete(dict(request, message=content), **{"effort": "high", **change})
        ref, agent, turn = self.complete(request, "high")
        for a, i, parent in ((self.parent, turn, agent), (agent, agent, self.parent),
                             (agent, str(uuid.uuid4()), self.parent), (agent, turn, str(uuid.uuid4()))):
            with self.assertRaises(ValueError):
                host.observe(a, i, parent)
        with self.assertRaises(ValueError):
            admission.capture(self.target, intent_ref=request["intent_ref"], agent_id=agent, invocation_id=turn)
        with self.assertRaises(ValueError):
            admission.replay(self.root, ref, purpose="probe", role="mapper")

    def test_assertions_inventory_and_legacy_cannot_admit(self):
        forged = hub.save(self.root, dict(available=True, completed=True))
        for invalid in (self.inventory(forged), dict(self.inventory(forged), host="other"),
                        dict(self.inventory(forged), available=True)):
            self.context["capabilities"] = dict(operation=invalid, certifier=self.codex)
            with self.assertRaises((KeyError, ValueError)):
                self.plan()
        held = active_target.HeldSnapshot(**vars(self.target), lease_sha256="a" * 64)
        with self.assertRaises(ValueError):
            ctl.record_plan(held, self.settings, self.context, self.state, 1000)

    def test_distinct_low_mapper_and_high_hub_require_their_own_observations(self):
        for role, effort in (("mapper", "low"), ("hub", "high")):
            ref, _, _ = self.complete(self.start(role, effort), effort)
            self.settings["identity"]["role"] = role
            self.settings["run"] = {"runtime": {"effort": effort}}
            self.context["capabilities"] = dict(operation=self.inventory(ref), certifier=self.codex)
            self.plan()
            self.context["capabilities"]["certifier"] = self.inventory(ref)
            with self.assertRaises(ValueError):
                self.plan()

    def test_codex_author_and_separately_qualified_native_reviewer_reconcile(self):
        f, adapter = self.f, self.adapter
        probe, probe_id, _ = self.complete(self.start("certifier", "high"), "high")
        route = dict(provider="gemini", model_id="gemini-helium", effort="high")
        f.plan.update(reviewer_route=route, cohort_id="native-cohort")
        f.plan_ref = hub.save(self.root, f.plan)
        qualification = dict(plan_ref=self.prior, native_ref=probe)
        policy = dict(reviewer_route=route, predecessor_sha256=self.prior["sha256"],
                      successor_sha256=f.plan_ref["sha256"], qualification=qualification)
        policy_ref = hub.save(self.root, policy)
        authority_ref = hub.save(self.root, dict(
            action="authorize_prospective_reviewer", controller_id="hub",
            run_id=f.plan["run_id"], policy_sha256=policy_ref["sha256"]))
        approval = dict(predecessor_ref=self.prior, successor_ref=f.plan_ref, policy_ref=policy_ref,
                        authority_ref=authority_ref, qualification=qualification)
        self.settings["profile"] = {"profile_id": "openai-codex"}
        self.settings["run"] = dict(runtime=dict(model_id="gpt-6.3-astra", effort="high"), reviewer_route=route)
        self.context["capabilities"] = dict(operation=self.codex, certifier=self.inventory(probe))
        with self.assertRaisesRegex(ValueError, "explicit authority"):
            self.plan()
        self.context["authority"]["allow_reviewer_override"] = True
        with self.assertRaisesRegex(ValueError, "prospective"):
            self.plan()
        self.context["prospective"] = approval
        self.assertTrue(self.plan()["actions"])
        with self.assertRaises(ValueError):
            provider.verify_prospective_policy(self.root, **dict(approval, successor_ref=self.prior))
        issue = self.start("certifier", "high", plan=f.plan_ref, purpose="review", policy=approval)
        response = json.dumps(dict(verdict="accept", plan_sha256=f.plan_ref["sha256"],
                                   cards=f.review["cards"], full_diff_sha256=f.target["diff_sha256"],
                                   assessment="Checked all synthetic fixture clauses."))
        receipt, agent, turn = self.complete(issue, "high", response=response)
        with self.assertRaisesRegex(ValueError, "stale native reviewer"):
            admission.issue(active_target.Snapshot(**{**vars(self.target), "revision": "c" * 32}),
                            control=self.control, plan_ref=f.plan_ref, parent_id=self.parent, role="certifier",
                            effort="high", body="Synthetic review", purpose="review", policy=approval)
        self.assertNotEqual(probe_id, agent)
        for row in (adapter.dispatch, adapter.capture, adapter.semantic, f.review):
            row.update(plan_sha256=f.plan_ref["sha256"], cohort_id=f.plan["cohort_id"])
        f.review.update(reviewer_id=agent, invocation_id=turn, note=f.ref("review.md", response.encode()))
        adapter.capture["review"] = f.ref("review.json", f.review)
        semantic = f.ref("semantic.json", adapter.semantic)
        adapter.dispatch.update(agent_id=agent, invocation_id=turn, native_intent=issue["intent_ref"],
                                target_revision=self.target.revision, semantic_sha256=semantic["sha256"])
        dispatch = f.ref("dispatch.json", adapter.dispatch)
        adapter.runtime = provider.qualify_runtime(self.root, f.plan_ref, dispatch, receipt)
        self.assertTrue(adapter.result()["cohort_complete_current_target"])
        original = adapter.capture["review"]
        adapter.capture["review"] = f.ref("forgery.json", dict(
            f.review, note=f.ref("unbound-response.txt", b'{"verdict":"accept"}')))
        self.assertFalse(adapter.result()["cohort_complete_current_target"])
        adapter.capture["review"] = original
        for name, value in (("agent_id", "worker-a"), ("agent_id", "hub"),
                            ("plan_sha256", self.prior["sha256"]), ("invocation_id", str(uuid.uuid4()))):
            with self.subTest(field=name), self.assertRaises(ValueError):
                provider.qualify_runtime(self.root, f.plan_ref, hub.save(
                    self.root, {**adapter.dispatch, name: value}), receipt)
        with self.assertRaises(ValueError):
            provider.qualify_runtime(self.root, f.plan_ref, dispatch, probe)
        with closing(sqlite3.connect(self.home / "conversation_summaries.db")) as con:
            con.execute("UPDATE conversation_summaries SET killed=1 WHERE conversation_id=?", (agent,))
            con.commit()
        with self.assertRaises(ValueError):
            adapter.result()

    def test_missing_channel_and_untrusted_record_never_become_available(self):
        self.channel.side_effect = ValueError("no native channel")
        with self.assertRaisesRegex(ValueError, "no native channel"):
            self.start("mapper", "low")
        with self.assertRaises(ValueError):
            host.observe("../other", str(uuid.uuid4()), self.parent)
        with self.assertRaises(ValueError):
            host._get(wire(f1=1556) + wire(f1=1557), 1)
        with self.assertRaises(ValueError):
            host._get(b"\x0a\xff", 1)

    def test_compacted_earlier_generation_must_agree_with_usage(self):
        agent, turn = conversation(self.home, self.home, self.parent, "sample")
        with closing(sqlite3.connect(self.home / "conversation_summaries.db")) as con:
            con.execute("UPDATE conversation_summaries SET step_count=3")
            con.commit()
        with closing(sqlite3.connect(self.home / "conversations" / (agent + ".db"))) as con:
            track, = con.execute("SELECT trajectory_id FROM trajectory_meta").fetchone()
            meta = wire(f3=2, f9=wire(f1=1557), f11=1557, f12=turn, f20=wire(f1=track, f2=2, f3=1, f4=agent))
            con.execute("INSERT INTO steps VALUES (2,15,3,?,0,0,NULL,?)", (
                meta, wire(f1=15, f4=3, f5=meta, f20=wire(f1="done", f8="done", f12=2))))
            con.execute("UPDATE gen_metadata SET idx=1")
            for name in ("Medium", "Low"):
                data = wire(f1=wire(f19="gemini-4-helium", f21=f"Gemini Helium ({name})"), f4=turn)
                con.execute("DELETE FROM gen_metadata WHERE idx=0")
                con.execute("INSERT INTO gen_metadata VALUES (0,?)", (data,))
                con.commit()
                if name == "Medium":
                    self.assertEqual("medium", host.observe(agent, turn, self.parent)["effort"])
                else:
                    with self.assertRaisesRegex(ValueError, "model/effort"):
                        host.observe(agent, turn, self.parent)

    def test_operation_requires_an_executable_matching_plan_and_handoff(self):
        ref, _, _ = self.complete(self.start("bounded_author", "medium"))
        self.context["capabilities"] = dict(operation=self.inventory(ref), certifier=self.codex)
        current = self.plan()
        proposal = guard.artifact(self.root, current["decision"], True)
        action = proposal["decision"]["actions"][0]
        row = dict(control=self.control, role="bounded_author", effort="medium", plan=self.prior,
                   policy=dict(kind=action["kind"], action_key=action["key"]))
        check = lambda: admission._operation_scope(self.root, row, self.f.plan, proposal, action)
        with self.assertRaisesRegex(ValueError, "owned"):
            check()
        batch = self.f.assignment["batches"][0]
        action["handoff"] = dict(owner=batch["worker_id"], oracle_ids=batch["oracle_ids"],
                                 write_paths=batch["write_paths"])
        check()
        old = proposal["input"]
        proposal["input"] = hub.save(self.root, dict(self.state, frozen_cohort="unrelated"))
        with self.assertRaisesRegex(ValueError, "cohort"):
            check()
        proposal["input"] = old
        action["kind"] = row["policy"]["kind"] = "WAIT_FOR_EXISTING_OWNER"
        with self.assertRaisesRegex(ValueError, "executable"):
            check()
