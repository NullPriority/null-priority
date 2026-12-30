from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from rust.migration import bridge_vectors_to_rust as bridge
from rust.migration import export_test_vectors as etv


class TestBridgeVectorsToRust(unittest.TestCase):
    def _synthetic_pack(self, root: Path) -> Path:
        pack = {
            "schema_version": 3,
            "cards": [
                {"id": "a3fb7228-e76b-4e96-a40e-20b5fed75685", "name": "Mountain"},
                {"id": "11111111-2222-3333-4444-555555555501", "name": "Forest"},
                {"id": "14c8f55d-d177-4c25-a931-ebeb9e6062a0", "name": "Grizzly Bears"},
            ],
        }
        path = root / "pack.json"
        path.write_text(json.dumps(pack), encoding="utf-8")
        return path

    def _make_v1_vector(self, *, vector_id: str = "vec-1", setup_extra: dict | None = None, action: str = "keep") -> dict:
        setup = {
            "seed": 42,
            "turn_order": ["A", "B"],
            "players": {"A": {"life": 40}, "B": {"life": 40}},
            "config": {"starting_life": 40, "opening_hand_size": 7, "max_hand_size": 7},
            "fixture_cards": [
                {"definition": "Mountain", "owner": "A", "zone": "hand"},
                {"definition": "Grizzly Bears", "owner": "B", "zone": "hand"},
                {"definition": "Forest", "owner": "B", "zone": "library"},
            ],
        }
        if setup_extra:
            setup.update(setup_extra)
        return etv.finalize_vector({
            "schema": 1,
            "id": vector_id,
            "setup": setup,
            "commands": [
                {
                    "sequence": 1,
                    "principal": "pilot:A",
                    "response": {"action": action, "decision_id": "D1"},
                    "ok": True,
                    "state_changed": True,
                    "event_ids": [1, 2],
                    "summary": f"Accepted {action}",
                }
            ],
            "rejected_attempts": [
                {
                    "sequence": 2,
                    "principal": "pilot:B",
                    "response": {"action": "keep", "decision_id": "D1"},
                    "ok": False,
                    "state_changed": False,
                    "summary": "No pending capability for pilot:B",
                }
            ],
            "expected_events_count": 2,
            "expected_privacy_sentinels": {"seats": ["A", "B"], "leaks": [], "spectator_has_decision": False},
            "expected_outcome": {"game_over": False, "winner": None, "draw": False},
            "expected_final_hash": "a" * 64,
        })

    def test_fixture_vector_translates_to_strict_rust_shape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pack = self._synthetic_pack(root)
            in_path = root / "in.jsonl"
            out_path = root / "out.jsonl"
            etv.write_jsonl([self._make_v1_vector(action="pass")], in_path)

            report = bridge.bridge_jsonl(in_path, out_path, pack_path=pack, rules_edition="established")
            self.assertTrue(report["ok"])
            self.assertEqual(report["output_count"], 1)

            row = json.loads(out_path.read_text(encoding="utf-8").strip())
            allowed_keys = {
                "id", "description", "schema_version", "rules_edition", "setup",
                "commands", "rejected_attempts", "privacy_sentinels",
                "verify_privacy", "verify_roundtrip", "verify_replay",
                "expected_final_hash", "expected_events_hash", "expected_result",
                "expect_non_terminal",
            }
            self.assertTrue(set(row).issubset(allowed_keys))
            self.assertEqual(row["setup"]["kind"], "fixture")
            self.assertEqual(row["setup"]["cards"][0]["definition"], "a3fb7228-e76b-4e96-a40e-20b5fed75685")
            self.assertEqual(row["commands"][0]["command"]["action"], {"kind": "pass"})
            self.assertEqual(row["rejected_attempts"][0]["expected_code"], "foreign_pilot")

    def test_unmapped_card_fails_explicitly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pack = self._synthetic_pack(root)
            in_path = root / "in.jsonl"
            out_path = root / "out.jsonl"
            vec = self._make_v1_vector(setup_extra={
                "fixture_cards": [{"definition": "Black Lotus", "owner": "A", "zone": "hand"}],
            })
            etv.write_jsonl([vec], in_path)
            with self.assertRaises(bridge.UnmappedCardError) as ctx:
                bridge.bridge_jsonl(in_path, out_path, pack_path=pack)
            self.assertEqual(ctx.exception.missing, ["Black Lotus"])

    def test_metadata_only_decks_without_card_lists_fail_explicitly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pack = self._synthetic_pack(root)
            by_name, by_id, schema = bridge.load_pack_card_index(pack)
            vec = etv.finalize_vector({
                "schema": 1,
                "id": "meta-only",
                "setup": {
                    "seed": 101,
                    "turn_order": ["A", "B"],
                    "players": {"A": {"life": 40}, "B": {"life": 40}},
                    "config": {"starting_life": 40},
                    "decks": {"A": "Mishra", "B": "Zimone"},
                },
                "commands": [],
                "rejected_attempts": [],
                "expected_events_count": 0,
                "expected_privacy_sentinels": {"seats": ["A", "B"], "leaks": []},
                "expected_outcome": {"game_over": False},
                "expected_final_hash": "b" * 64,
            })
            with self.assertRaises(bridge.UnsupportedVectorShapeError):
                bridge.bridge_vector(vec, by_name=by_name, by_id=by_id, pack_schema=schema)

    def test_unsupported_action_and_tampered_digest_fail_explicitly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pack = self._synthetic_pack(root)
            by_name, by_id, schema = bridge.load_pack_card_index(pack)
            with self.assertRaises(bridge.UnsupportedVectorShapeError):
                bridge.bridge_vector(
                    self._make_v1_vector(action="cast_spell"),
                    by_name=by_name, by_id=by_id, pack_schema=schema,
                )
            tampered = self._make_v1_vector(action="pass")
            tampered["vector_sha256"] = "0" * 64
            with self.assertRaises(bridge.UnsupportedVectorShapeError):
                bridge.bridge_vector(tampered, by_name=by_name, by_id=by_id, pack_schema=schema)


if __name__ == "__main__":
    unittest.main()
