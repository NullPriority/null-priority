"""Controller entry point with synthetic state and no native side effects."""
from contextlib import nullcontext
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import factory
from journal import Journal


class OperatorTests(unittest.TestCase):
    def setUp(self):
        self.db = Journal(self.enterContext(TemporaryDirectory()))
        policy = factory.settings({"controls": {"native_limit": 16}})
        start = factory.utc()
        self.db.update(lambda s: s.update(
            binding=dict(policy=policy, controller="test", session_start=start, author_start=start),
            leases={"inherited": {"ids": ["held"], "writes": ["held.py"]}}, events=[]))
        self.enterContext(patch.object(factory.migration, "current"))
        self.enterContext(patch.object(factory, "admission"))
        self.enterContext(patch.object(factory.active_target, "writer_lease", return_value=nullcontext()))
        self.enterContext(patch.object(factory.active_target, "require_current"))
        self.enterContext(patch.object(factory, "_lineage", return_value=(None, None, None)))
        self.host = self.enterContext(patch.object(factory, "pressure", return_value=dict(
            host="green", max_add=2, governor={})))
        self.data = dict(cards=[], proven_routes=[], protected_ids=[], accepted_ids=[], admissions={},
                         observations=dict(queues={"default": dict(ready=0, integration=0, successor=0)},
                                           support=[dict(id="check", role="certifier", priority=1)]))

    def test_restart_cannot_send_twice_or_invent_execution(self):
        action, = factory.tick(None, self.db, self.data)["actions"]
        self.assertEqual("medium", action["effort"])
        self.assertEqual("read-only", action["authorization"]["scope"])
        with patch.object(factory, "codex_events", return_value=[]):
            result = factory.tick(None, self.db, self.data)
        self.assertFalse(result["actions"])
        self.assertIn(action["key"], result["native_unknown"])
        state = self.db.read()
        self.assertEqual("spawn_requested", factory.status(state, factory.utc())["requests"][action["key"]])
        for kind in ("started", "completed"):
            with self.assertRaises(ValueError):
                factory.capture(None, state, dict(key=action["key"], kind=kind), None)

    def test_author_defaults_and_support_override_use_exact_medium(self):
        obs = self.data["observations"]
        obs.update(requested_model="other", requested_effort="high")
        obs["support"] = [dict(id="map", role="scout", priority=1,
                               requested_model="other", requested_effort="high")]
        with patch.object(factory, "qualify", wraps=factory.qualify) as qualify:
            action, = factory.tick(None, self.db, self.data)["actions"]
        observed = qualify.call_args.args[3]
        self.assertEqual(("gpt-6.3-astra", "medium"),
                         (observed["requested_model"], observed["requested_effort"]))
        self.assertEqual(("gpt-6.3-astra", "medium"), (action["model"], action["effort"]))

    def test_host_override_cannot_authorize(self):
        self.host.return_value = dict(host="critical", max_add=0, governor={})
        self.data["observations"].update(host="green", max_add=10)
        self.assertFalse(factory.tick(None, self.db, self.data)["actions"])

    def test_unsealed_portfolio_does_not_displace_support(self):
        self.data["cards"] = [dict(oracle_id="00000000-0000-4000-8000-000000000001",
                                   source="f" * 40, priority="P1", route="x", owner="y",
                                   classification="new", eligible=True, source_qualified=True,
                                   write_paths=["x.py"])]
        result = factory.tick(None, self.db, self.data)
        self.assertEqual(["missing sealed handoff"], list(result["blocked"].values()))
        self.assertEqual(["certifier"], [a["role"] for a in result["actions"]])
