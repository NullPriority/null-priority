from __future__ import annotations

import unittest
from copy import deepcopy
from random import Random
from unittest.mock import patch

from quorune import apply_json_patch, json_patch, view_hash
from quorune import protocol
from common import load_assets, make_session
from native_database_fixture import native_database_teardown


class ProtocolPatchTests(unittest.TestCase):
    def test_patch_round_trip_handles_lists_and_escaped_keys(self):
        old = {
            "players": {
                "A": {
                    "bf": [{"id": "A1"}, {"id": "A2"}],
                    "path/with~chars": 1,
                }
            }
        }
        new = {
            "players": {
                "A": {
                    "bf": [{"id": "A2"}, {"id": "A3"}],
                    "path/with~chars": 2,
                    "life": 37,
                }
            }
        }
        operations = json_patch(old, new)
        self.assertEqual(new, apply_json_patch(old, operations))
        self.assertTrue(any("~1" in op["path"] and "~0" in op["path"] for op in operations))

    def test_sparse_updates_patch_existing_cards_without_replacing_the_zone(self):
        old = {"bf": [{"id": str(index), "tap": False, "ctr": {}} for index in range(40)]}
        new = {"bf": [dict(card) for card in old["bf"]]}
        new["bf"][1]["tap"] = True
        new["bf"][38]["ctr"] = {"loyalty": 2}

        operations = json_patch(old, new)
        self.assertEqual([
            {"op": "replace", "path": "/bf/1/tap", "value": True},
            {"op": "add", "path": "/bf/38/ctr/loyalty", "value": 2},
        ], operations)
        self.assertEqual(new, apply_json_patch(old, operations))

        new["bf"][2], new["bf"][3] = new["bf"][3], new["bf"][2]
        self.assertEqual(new, apply_json_patch(old, json_patch(old, new)))


    def test_view_hash_is_canonical_across_key_order(self):
        self.assertEqual(view_hash({"b": 2, "a": 1}), view_hash({"a": 1, "b": 2}))

    def test_view_hash_matches_the_previous_canonical_string_hash(self):
        from hashlib import sha256
        from json import dumps

        projected = {"game": {"winner": None}, "detail/é": [False, -0.0, "Épée\n☂", 2**90]}
        encoded = dumps(projected, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        self.assertEqual(sha256(encoded).hexdigest()[:20], view_hash(projected))

    @unittest.skipIf(protocol._quorune_rules_native is None, "Rust extension is optional")
    def test_oracle_prefix_scan_uses_only_dicts_and_lists_and_keeps_lookup_hooks(self):
        native = protocol._quorune_rules_native
        projected = {"nested": [{"cid": "visible"}, {"cid": ""}, {"cid": None}],
                     "tuple": ({"cid": "ignored"},)}
        self.assertEqual({"visible"}, native.projected_oracle_prefixes((projected,)))

        calls = []

        class View(dict):
            def get(self, key, default=None):
                calls.append(key)
                return "alternate"

        class Key(str):
            def __hash__(self):
                return hash("cid")

            def __eq__(self, other):
                calls.append("comparison")
                return other == "cid"

        legacy = {Key("old"): "legacy"}
        self.assertIsNone(native.projected_oracle_prefixes((legacy,)))
        self.assertIsNone(native.projected_oracle_prefixes((View(),)))
        self.assertEqual([], calls)
        extension_view = {"view": View(), "legacy": legacy, "numeric": {"cid": 17}}
        with self.assertRaises(protocol.ProtocolError):
            protocol.projected_oracle_prefixes(extension_view)
        self.assertEqual([], calls)
        self.assertEqual(
            {"alpha", "plain"},
            protocol.projected_oracle_prefixes({"a": {"cid": "alpha"}, "list": [{"cid": "plain"}]}),
        )

    def test_detached_projection_preserves_internal_aliases_and_custom_copy_hooks(self):
        shared = ["value"]
        projected = {"left": shared, "right": shared}
        detached = protocol.detach_projection(projected)
        self.assertIs(detached["left"], detached["right"])
        detached["left"].append("different")
        self.assertEqual(["value"], shared)

        class CustomValue:
            def __deepcopy__(self, memo):
                return {"ref": deepcopy(shared, memo)}

        projected["custom"] = CustomValue()
        detached = protocol.detach_projection(projected)
        self.assertIs(detached["custom"]["ref"], detached["left"])

    @unittest.skipIf(protocol._quorune_rules_native is None, "Rust extension is optional")
    def test_rust_protocol_matches_exact_reference_edits(self):
        random = Random(206)
        before = {"a": [0, 1, 2, 3], "b": [{"id": "1", "a": 1, "b": 1, "c": 1}]}
        cases = [
            (before, {"a": [0, "x", 3], "b": [{"id": "1", "a": 2, "b": 2, "c": 2}]}),
            ({"old": 1, "test": 0}, {"~0/~1": {}, "test": 1, "💡": 1}),
            ({"one": 1, "none": None, "n": 2**128}, {"one": True, "none": -0.0, "n": 2**128 + 1}),
            (None, []),
            ({"discard": []}, None),
            ({"derived": (["grant"], 3)}, {"derived": (["grant", "ability"], 3)}),
        ]
        for _ in range(64):
            old_cards = [{"id": str(index), "data": [0, index]} for index in range(random.randrange(1, 12))]
            new_cards = deepcopy(old_cards)
            for _ in range(random.randrange(1, len(new_cards) + 1)):
                random.choice(new_cards)["data"].append(random.randrange(100))
            if random.choice((True, False)):
                new_cards.pop(random.randrange(len(new_cards)))
            cases.append(({"cards": old_cards}, {"cards": new_cards}))

        native = protocol._quorune_rules_native
        for old, new in cases:
            expected = json_patch(old, new)
            with self.subTest(expected=expected):
                self.assertEqual(expected, native.diff_projection(old, new, ""))
                if isinstance(old, dict) and isinstance(new, dict):
                    with patch.object(protocol, "json_patch", side_effect=AssertionError("Rust diff fell back")):
                        self.assertEqual(expected, protocol.snapshot_json_patch(old, new))
            expected_document = protocol._reference_apply_json_patch(old, expected)
            self.assertEqual((expected_document,), native.patch_projection(old, expected))
            with patch.object(protocol, "_reference_apply_json_patch", side_effect=AssertionError("Rust patch fell back")):
                self.assertEqual(expected_document, apply_json_patch(old, tuple(expected)))

    def test_patch_preserves_aliases_and_legacy_index_semantics(self):
        shared = [{"counter": 1}, {"counter": 2}]
        document = {"left": shared, "right": shared}
        altered = apply_json_patch(document, [{"op": "replace", "path": "/left/0/counter", "value": 3}])
        self.assertIs(altered["left"], altered["right"])
        self.assertEqual(1, document["left"][0]["counter"])
        self.assertEqual(3, altered["right"][0]["counter"])
        self.assertEqual([2], apply_json_patch([2, 5], [{"op": "remove", "path": "/-1"}]))
        self.assertIsNone(apply_json_patch(document, [{"op": "remove", "path": ""}]))
        with self.assertRaisesRegex(protocol.ProtocolError, "Missing key for replacement"):
            apply_json_patch(document, [{"op": "replace", "path": "/missing", "value": 1}])

    def test_projection_diff_with_non_native_card_identity_follows_reference(self):
        class ExtendedIdentity(str):
            pass

        for identity in (ExtendedIdentity("object"), chr(0xD800)):
            before = [{"changed": 1, "id": identity}]
            after = [{"changed": 2, "id": identity}]
            with self.assertRaises(protocol.ProtocolError):
                json_patch(before, after)


class PilotRunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_shared_projection_reuses_public_display_and_redacts_other_hands(self):
        import json

        session = make_session(self.db, self.mishra, self.zimone, seed=698)
        seat = session.state.players["A"]
        private = session.state.cards[seat.zones["hand"][0]]
        commander = session.state.cards[seat.zones["command"][0]]
        epoch = object()
        projector = session.projector
        with (
            patch.object(projector, "_read_effective_display", wraps=projector._read_effective_display) as display,
            patch.object(projector, "land_play_count_resolver", wraps=projector.land_play_count_resolver) as land_quota,
        ):
            pilot = session.packet("pilot:A", full=True, observation_epoch=epoch)
            other = session.packet("pilot:B", full=True, observation_epoch=epoch)
            spectator = session.packet("spectator", full=True, observation_epoch=epoch)
        self.assertIn(private.ref, {card["id"] for card in pilot["state"]["players"]["A"]["hand"]})
        for packet in (other, spectator):
            self.assertNotIn("hand", packet["state"]["players"]["A"])
            self.assertNotIn(f'"id": "{private.ref}"', json.dumps(packet))
        self.assertEqual(1, sum(call.args[0] is commander for call in display.call_args_list))
        self.assertEqual(list(session.state.turn_order), [call.args[0] for call in land_quota.call_args_list])

    def test_reused_projection_cursor_restarts_when_the_viewer_changes(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=701)
        epoch = object()
        cursor = {"cursor_key": "test-reconnected-client", "observation_epoch": epoch}
        pilot = session.packet("pilot:A", **cursor)
        self.assertIsNotNone(pilot["decision"])
        self.assertTrue(pilot["state"]["players"]["A"]["hand"])

        spectator = session.packet("spectator", **cursor)
        self.assertEqual("full", spectator["mode"])
        self.assertIsNone(spectator["base"])
        self.assertIsNone(spectator["decision"])
        self.assertNotIn("hand", spectator["state"]["players"]["A"])

        other = session.packet("pilot:B", **cursor)
        self.assertEqual("full", other["mode"])
        self.assertNotIn("hand", other["state"]["players"]["A"])
        self.assertTrue(other["state"]["players"]["B"]["hand"])
        self.assertEqual(other["view"], view_hash(other["state"]))

    def test_mutating_delivered_projection_does_not_poison_shared_observation(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=702)
        epoch = object()
        first = session.packet("pilot:A", observation_epoch=epoch)
        expected_state, expected_defs = deepcopy(first["state"]), deepcopy(first["defs"])
        first["state"]["players"]["A"]["hand"].clear()
        first["defs"][0]["n"] = "Modified by consumer"

        delta = session.packet("pilot:A", observation_epoch=epoch)
        self.assertEqual("delta", delta["mode"])
        self.assertEqual([], delta["patch"])
        self.assertEqual(view_hash(expected_state), delta["view"])
        reconnected = session.packet("pilot:A", cursor_key="new-client", observation_epoch=epoch)
        self.assertEqual(expected_state, reconnected["state"])
        self.assertEqual(expected_defs, reconnected["defs"])

    def test_runner_retries_rejected_action_on_same_capability(self):
        from quorune import SequentialPilotRunner

        session = make_session(self.db, self.mishra, self.zimone, seed=700)
        calls = []

        def pilot(principal, packet):
            calls.append((principal, packet))
            if len(calls) == 1:
                return {"a": "cast", "card": "not-a-card"}
            self.assertIn("retry", packet)
            self.assertIn("outside capability scope", packet["retry"]["error"])
            return {"a": "keep"}

        runner = SequentialPilotRunner(session, pilot, max_retries_per_decision=1)
        self.assertTrue(runner.step())
        self.assertEqual(1, runner.metrics.accepted_decisions)
        self.assertEqual(2, runner.metrics.action_attempts)
        self.assertEqual(1, runner.metrics.failed_actions)
        self.assertEqual(1, runner.metrics.retries)
        self.assertEqual(["pilot:B"], session.pending_principals())


if __name__ == "__main__":
    unittest.main()
