"""Focused unit tests for ``rust/migration/export_test_vectors.py``."""

from __future__ import annotations

from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest


_MODULE_PATH = Path(__file__).with_name("export_test_vectors.py")
_SPEC = importlib.util.spec_from_file_location("export_test_vectors", _MODULE_PATH)
assert _SPEC is not None and _SPEC.loader is not None
etv = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = etv
_SPEC.loader.exec_module(etv)


def _minimal_vector(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "schema": etv.SCHEMA_VERSION,
        "id": "vec-1",
        "setup": {"seed": 42, "turn_order": ["p1", "p2"]},
        "commands": [],
        "rejected_attempts": [],
        "expected_events_count": 0,
        "expected_privacy_sentinels": {
            "seats": ["p1", "p2"],
            "leaks": [],
            "spectator_has_decision": False,
        },
        "expected_outcome": {"game_over": False, "winner": None, "draw": False},
        "expected_final_hash": "a" * 64,
    }
    base.update(overrides)
    return base


class _FakeState:
    def __init__(self) -> None:
        self.revision = 1
        self.turn_order = ["p1", "p2"]
        self.phase = "main"
        self.step = "precombat"
        self.turn_sequence = 1
        self.game_over = False
        self.winner = None
        self.draw = False
        self.eliminated_players: list[str] = []
        self.events: list[dict[str, object]] = []
        self.pending_decision = SimpleNamespace(
            decision_id="d1",
            kind="priority",
            actor="p1",
            to_dict=lambda: {"decision_id": "d1", "kind": "priority", "options": ["pass"]},
        )
        self.players = {
            "p1": SimpleNamespace(life=20, name="Alice", seat="p1", zones={"hand": ["h1"], "library": ["l1"]}),
            "p2": SimpleNamespace(life=20, name="Bob", seat="p2", zones={"hand": ["h2"], "library": ["l2"]}),
        }
        self.cards = {"h1": {}, "l1": {}, "h2": {}, "l2": {}}

    def to_dict(self, include_ephemeral: bool = False, copy_journal_context: bool = False) -> dict[str, object]:
        return {
            "revision": self.revision,
            "turn_order": list(self.turn_order),
            "config": {"seed": 7, "api_key": "secret-config-key"},
            "deck_names": {"p1": "Mono Red", "p2": "Mono Blue"},
            "players": {
                seat: {"life": p.life, "name": p.name, "seat": p.seat}
                for seat, p in self.players.items()
            },
            "events": list(self.events),
            "capabilities": {"raw-cap-token": "p1"},
        }


class _FakeSession:
    def __init__(self, *, leak_to_spectator: bool = False) -> None:
        self.state = _FakeState()
        self.leak_to_spectator = leak_to_spectator

    def act(self, principal: str, response: dict[str, object], **kwargs: object) -> SimpleNamespace:
        self.state.revision += 1
        self.state.events.append({"id": f"e{self.state.revision}", "principal": principal})
        if response.get("action") == "bad":
            return SimpleNamespace(ok=False, state_changed=False, event_ids=[], summary="rejected")
        return SimpleNamespace(ok=True, state_changed=True, event_ids=[f"e{self.state.revision}"], summary="ok")

    def packet(self, viewer: str, full: bool = True) -> dict[str, object]:
        if viewer == "spectator":
            return {"hidden": "h1"} if self.leak_to_spectator else {"public": True}
        seat = viewer.split(":", 1)[1]
        hand = self.state.players[seat].zones["hand"]
        return {"decision": {"owner": seat} if seat == "p1" else None, "hand": list(hand)}


class TestExportTestVectors(unittest.TestCase):
    def test_canonical_json_and_sha256_determinism(self) -> None:
        a = {"b": 1, "a": {"y": 2, "x": "café"}}
        b = {"a": {"x": "café", "y": 2}, "b": 1}
        self.assertEqual(etv.canonical_json_str(a), '{"a":{"x":"café","y":2},"b":1}')
        self.assertEqual(etv.canonical_json_bytes(a), etv.canonical_json_bytes(b))
        self.assertEqual(etv.canonical_sha256(a), etv.canonical_sha256(b))
        with self.assertRaises(ValueError):
            etv.canonical_json_bytes({"bad": float("nan")})

    def test_finalize_vector_required_keys_and_digest(self) -> None:
        expected_keys = (
            "schema",
            "id",
            "setup",
            "commands",
            "rejected_attempts",
            "expected_events_count",
            "expected_privacy_sentinels",
            "expected_outcome",
            "expected_final_hash",
        )
        self.assertEqual(etv.REQUIRED_VECTOR_KEYS, expected_keys)

        v1 = etv.finalize_vector(_minimal_vector())
        v2 = etv.finalize_vector(dict(reversed(list(_minimal_vector().items()))))
        self.assertEqual(v1["vector_sha256"], v2["vector_sha256"])
        self.assertEqual(len(v1["vector_sha256"]), 64)
        self.assertEqual(v1["schema"], etv.SCHEMA_VERSION)

        for key in expected_keys:
            if key == "schema":
                continue
            incomplete = _minimal_vector()
            incomplete.pop(key)
            with self.assertRaisesRegex(ValueError, key):
                etv.finalize_vector(incomplete)

    def test_secret_bearer_jwt_and_capability_redaction(self) -> None:
        jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.sig_abcdefghij"
        raw = {
            "authorization": "Bearer top-secret-token",
            "transport_bearer": "raw-transport",
            "custom_token": "tok-123",
            "db_password": "pw",
            "capabilities": {"cap_raw_1": {"seat": "p1"}},
            "note": f"header Bearer abc.def-123 jwt={jwt}",
            "nested": [{"webhook_secret": "shh", "ok": "visible"}],
        }
        findings = etv.find_unredacted_secrets(raw)
        self.assertTrue(findings)

        cleaned = etv.redact_sensitive(raw)
        self.assertEqual(cleaned["authorization"], etv.REDACTED)
        self.assertEqual(cleaned["transport_bearer"], etv.REDACTED)
        self.assertEqual(cleaned["custom_token"], etv.REDACTED)
        self.assertEqual(cleaned["db_password"], etv.REDACTED)
        self.assertEqual(cleaned["capabilities"], {})
        self.assertNotIn("abc.def-123", cleaned["note"])
        self.assertNotIn(jwt, cleaned["note"])
        self.assertIn(f"Bearer {etv.REDACTED}", cleaned["note"])
        self.assertEqual(cleaned["nested"][0]["webhook_secret"], etv.REDACTED)
        self.assertEqual(cleaned["nested"][0]["ok"], "visible")
        self.assertEqual(etv.find_unredacted_secrets(cleaned), [])

    def test_recorder_and_capture_vector_round_trip(self) -> None:
        orphan = etv.VectorRecorder(vector_id="orphan")
        with self.assertRaises(ValueError):
            orphan.checkpoint("initial")
        with self.assertRaises(ValueError):
            orphan.record_visibility("final")
        built = orphan.build()
        self.assertEqual(built["id"], "orphan")

        session = _FakeSession(leak_to_spectator=True)
        service = SimpleNamespace(
            session=session,
            command=lambda principal, env: SimpleNamespace(ok=True, state_changed=True, event_ids=[], summary="svc"),
        )
        orig_act = session.act
        orig_cmd = service.command

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "vectors.jsonl"
            with etv.capture_vector("cap-1", session=session, service=service, output_path=out) as rec:
                session.act("pilot:p1", {"action": "pass", "authorization": "Bearer live-secret"})
                session.act("pilot:p2", {"action": "bad"})
                rec.record_rejection(principal="pilot:p2", response={"action": "stale"}, error="stale rev")
                service.command("pilot:p1", {"action_id": "a1", "token": "raw-tok"})

            self.assertEqual(session.act, orig_act)
            self.assertIs(service.command, orig_cmd)
            self.assertEqual(len(rec.commands), 2)
            self.assertEqual(len(rec.rejected_attempts), 2)
            self.assertTrue(rec.data["expected_privacy_sentinels"]["leaks"])
            self.assertEqual(etv.verify_jsonl(out)["ok"], True)
            self.assertEqual(etv.find_unredacted_secrets(rec.data), [])

    def test_cli_export_verify_and_summarize(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rec_dir = root / "game_rec"
            rec_dir.mkdir()
            (rec_dir / "manifest.json").write_text(
                json.dumps({"initial_state_hash": "1" * 64, "final_state_hash": "2" * 64, "event_count": 2}),
                encoding="utf-8",
            )
            (rec_dir / "initial.json").write_text(
                json.dumps({"state": {"config": {"seed": 9}, "turn_order": ["p1"], "players": {"p1": {"life": 20}}}}),
                encoding="utf-8",
            )
            (rec_dir / "final.json").write_text(
                json.dumps({"state": {"game_over": True, "winner": "p1", "players": {"p1": {"life": 20}}}}),
                encoding="utf-8",
            )
            (rec_dir / "commands.jsonl").write_text(
                json.dumps({"action": "pass", "bearer_token": "leak-me"}) + "\n",
                encoding="utf-8",
            )
            (rec_dir / "decisions.jsonl").write_text(
                json.dumps({"accepted": False, "reason": "bad"}) + "\n",
                encoding="utf-8",
            )
            out = root / "out.jsonl"

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = etv.main(["export-record", str(rec_dir), "--output", str(out), "--id", "exported-1"])
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(buf.getvalue())["id"], "exported-1")

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = etv.main(["verify", str(out)])
            self.assertEqual(rc, 0)
            self.assertTrue(json.loads(buf.getvalue())["ok"])

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = etv.main(["summarize", str(out)])
            self.assertEqual(rc, 0)
            summary = json.loads(buf.getvalue())
            self.assertEqual(summary["count"], 1)
            self.assertEqual(summary["commands"], 1)
            self.assertEqual(summary["rejected_attempts"], 1)

            # Tamper with digest and append a second row with --append
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = etv.main(["export-record", str(rec_dir), "--output", str(out), "--id", "exported-2", "--append"])
            self.assertEqual(rc, 0)
            self.assertEqual(len(etv._read_jsonl(out)), 2)

    def test_empty_malformed_and_missing_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            empty = root / "empty.jsonl"
            empty.write_text("\n  \n", encoding="utf-8")
            self.assertEqual(etv.verify_jsonl(empty), {"ok": True, "count": 0, "errors": []})

            bad = root / "bad.jsonl"
            non_canonical = json.dumps(_minimal_vector(), indent=None, sort_keys=False)
            unredacted = etv.canonical_json_str(
                {**_minimal_vector(), "setup": {"secret": "raw"}, "vector_sha256": "0" * 64}
            )
            bad.write_text("\n".join(["{not json", "[]", non_canonical, unredacted]) + "\n", encoding="utf-8")
            report = etv.verify_jsonl(bad)
            self.assertFalse(report["ok"])
            self.assertEqual(report["count"], 4)
            joined = "\n".join(report["errors"])
            self.assertIn("invalid JSON", joined)
            self.assertIn("expected JSON object", joined)
            self.assertIn("non-canonical JSON", joined)
            self.assertIn("vector_sha256", joined)
            self.assertIn("unredacted secrets", joined)

            missing = root / "does_not_exist.jsonl"
            self.assertEqual(etv._read_jsonl(missing), [])
            with self.assertRaises(FileNotFoundError):
                etv.verify_jsonl(missing)

            empty_rec = root / "empty_rec"
            empty_rec.mkdir()
            exported = etv.export_record_dir(empty_rec)
            self.assertEqual(exported["id"], "empty_rec")
            self.assertEqual(exported["expected_events_count"], 0)

            with etv.capture_vector("empty-cap", auto_flush=False) as rec:
                pass
            self.assertEqual(rec.data["id"], "empty-cap")


if __name__ == "__main__":
    unittest.main()
