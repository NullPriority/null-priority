from __future__ import annotations

import base64
import copy
from collections import Counter
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator

from common import keep_all, load_assets, make_session
from quorune import (
    CommandEnvelope,
    CommanderSession,
    GameConfig,
    GameService,
    PROTOCOL_VERSION,
    parse_deck_text,
)
from quorune.record import authoritative_state_hash, replay_record
from quorune.turn_priority_model import PriorityWindowHolds


ROOT = Path(__file__).resolve().parents[1]


class ApplicationProtocolTests(unittest.TestCase):
    def test_optional_native_canonical_json_matches_bytes_and_fallbacks(self):
        from quorune import native_rules
        from quorune.util import _python_stable_json, stable_json

        native = native_rules.native
        if native is None:
            self.skipTest("Native rules extension is not installed")
        shared = ["a/Ω", chr(1), chr(127), chr(0x2028), "line\n", -0.0, 1e-7]
        represented = {"z": shared, "a": (True, None, float("inf"), float("nan")), "😀": shared}
        with patch.object(native, "canonical_json", wraps=native.canonical_json) as encode:
            actual = stable_json(represented)
        encode.assert_called_once()
        cases = (represented, {chr(0xD800): "surrogate"}, {"wide": 2**100}, {1: "numeric key"})
        actual_outputs = tuple(stable_json(case) for case in cases)
        reference = tuple(_python_stable_json(case) for case in cases)
        self.assertEqual(actual_outputs, reference)
        self.assertEqual(actual, reference[0])
        with patch.object(native_rules, "native", None), self.assertRaises(AttributeError):
            stable_json(represented)
        cyclic = []
        cyclic.append(cyclic)
        with self.assertRaisesRegex(ValueError, "Circular reference detected"):
            stable_json(cyclic)

    def test_generated_wire_adapters_reach_native_for_slotted_models(self):
        from quorune import native_rules
        from quorune.additional_beginning_model import AdditionalBeginningPhases
        from quorune.additional_end_step_model import AdditionalEndSteps, EndStepInstance
        from quorune.attachment_source_return_model import AttachmentDepartureSource, AttachmentSourceReturnSpec
        from quorune.attack_transition_model import AttackObjectIdentity
        from quorune.commander_damage_identity_model import PhysicalCommanderDamageIdentity
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.state_based_legend_model import LegendCandidateSnapshot

        native = native_rules.native
        if native is None:
            self.skipTest("Native rules extension is not installed")
        samples = (
            ("additional_beginning_phases", AdditionalBeginningPhases(1)),
            ("additional_end_steps", AdditionalEndSteps(2)),
            ("end_step_instance", EndStepInstance(2, 0, 0)),
            ("attachment_departure_source", AttachmentDepartureSource("object", "A1", "old", 1, "A")),
            ("attachment_source_return_spec", AttachmentSourceReturnSpec("controller", "immediate")),
            ("attack_object_identity", AttackObjectIdentity("object", "old", "A1")),
            ("physical_commander_damage_identity", PhysicalCommanderDamageIdentity("original", "oracle")),
            ("continuous_object_identity", ContinuousObjectIdentity("object", "old")),
            ("legend_candidate_snapshot", LegendCandidateSnapshot("object", "old", "A1")),
        )
        for name, sample in samples:
            with self.subTest(model=name):
                export = "wire_" + name
                with patch.object(native, export, wraps=getattr(native, export)) as encode:
                    actual = sample.to_dict()
                encode.assert_called_once()
                self.assertEqual(actual, sample.to_dict())
                with patch.object(native_rules, "native", None), self.assertRaises(AttributeError):
                    sample.to_dict()

    def test_native_wire_adapters_keep_valid_fields_and_exact_errors(self):
        from quorune import service

        native = service._quorune_rules_native
        if native is None:
            self.skipTest("Native rules extension is not installed")
        body = {
            "protocol_version": PROTOCOL_VERSION, "game_id": "test-game", "command_id": "test:1",
            "decision_id": "test-decision", "action_id": "pass", "capability": "a" * 32,
            "expected_view_revision": 0, "choices": {"value": [1]},
        }
        with patch.object(native, "validated_command_fields", wraps=native.validated_command_fields) as read:
            command = CommandEnvelope.from_mapping(body)
        read.assert_called_once()
        body["choices"]["value"].append(2)
        self.assertEqual(command.choices, {"value": [1]})
        with self.assertRaisesRegex(ValueError, "unknown field.*principal"):
            CommandEnvelope.from_mapping({**body, "principal": "pilot:B"})
        receipt = service.CommandReceipt(True, "ok", "Done", "test-game", "test:1", None, 1, True, (7,))
        with patch.object(native, "wire_command_receipt", wraps=native.wire_command_receipt) as encode:
            wire = receipt.to_dict()
        encode.assert_called_once()
        with patch.object(service, "_quorune_rules_native", None):
            reference = receipt.to_dict()
        self.assertEqual(wire, reference)
        self.assertEqual(wire["event_ids"], [7])

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.command_schema = json.loads(
            (ROOT / "schemas" / "command-envelope.schema.json").read_text(
                encoding="utf-8"
            )
        )
        cls.packet_schema = json.loads(
            (ROOT / "schemas" / "decision-packet.schema.json").read_text(
                encoding="utf-8"
            )
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def make_service(self, seed: int = 31001):
        session = make_session(
            self.db, self.mishra, self.zimone, seed=seed
        )
        return session, GameService(session)

    def envelope(
        self,
        session,
        *,
        principal: str = "pilot:A",
        command_id: str = "cmd-1",
        action_id: str = "keep",
        choices: dict | None = None,
    ) -> CommandEnvelope:
        capability = session.engine.permissions.capability_for(principal)
        self.assertIsNotNone(capability)
        decision = session.state.pending_decision
        self.assertIsNotNone(decision)
        return CommandEnvelope(
            protocol_version=PROTOCOL_VERSION,
            game_id=session.state.game_id,
            command_id=command_id,
            decision_id=decision.decision_id,
            action_id=action_id,
            capability=capability.token,
            expected_view_revision=session.state.revision,
            choices=choices or {},
        )

    def test_command_mapping_is_strict_and_has_no_principal(self):
        session, _ = self.make_service()
        envelope = self.envelope(session)
        body = {
            "protocol_version": envelope.protocol_version,
            "game_id": envelope.game_id,
            "command_id": envelope.command_id,
            "decision_id": envelope.decision_id,
            "action_id": envelope.action_id,
            "capability": envelope.capability,
            "expected_view_revision": envelope.expected_view_revision,
            "choices": {},
        }
        parsed = CommandEnvelope.from_mapping(body)
        self.assertEqual(envelope, parsed)
        Draft202012Validator(self.command_schema).validate(body)

        with self.assertRaisesRegex(ValueError, "unknown field"):
            CommandEnvelope.from_mapping({**body, "principal": "pilot:B"})
        with self.assertRaisesRegex(ValueError, "unknown field"):
            CommandEnvelope.from_mapping({**body, "semantic_key": "forged"})
        with self.assertRaisesRegex(ValueError, "missing field"):
            CommandEnvelope.from_mapping(
                {key: value for key, value in body.items() if key != "command_id"}
            )
        with self.assertRaisesRegex(ValueError, "decision_id must contain valid Unicode"):
            CommandEnvelope.from_mapping({**body, "decision_id": chr(0xD800)})
        with self.assertRaises(ValueError) as error:
            CommandEnvelope.from_mapping({**body, chr(0xD800): True})
        self.assertIn(r"\ud800", str(error.exception))
        str(error.exception).encode("utf-8")

    def test_current_turn_pass_intent_rejects_stale_scope_and_unknown_activations(self):
        session, service = self.make_service(31017)
        keep_all(session)
        principal = session.pending_principals()[0]
        baseline = authoritative_state_hash(session.state)
        turn = session.state.turn_sequence
        for key, choices in (
            ("old-turn", {"pass_turn_sequence": turn - 1}),
            ("forged-ability", {"pass_turn_sequence": turn, "ignored_activation_ids": ["activate:missing:ab1"]}),
            ("missing-scope", {"ignored_activation_ids": []}),
        ):
            rejected = service.command(self.envelope(
                session, principal=principal, command_id=key, action_id="pass", choices=choices,
            ), principal=principal)
            self.assertFalse(rejected.ok, rejected.summary)
            self.assertEqual(baseline, authoritative_state_hash(session.state))
        accepted = service.command(self.envelope(
            session, principal=principal, command_id="turn-pass", action_id="pass",
            choices={"pass_turn_sequence": turn},
        ), principal=principal)
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(turn, session.commands[-1]["payload"]["pass_turn_sequence"])

    def test_fast_priority_preserves_only_the_selected_empty_hold_and_replays_it(self):
        deck = parse_deck_text("Commander:\n1 Yargle and Multani\nMainboard:\n99 Swamp\n")
        session = CommanderSession.create(
            self.db, {seat: deck for seat in "ABCD"}, first_player="A",
            config=GameConfig(seed=31018, auto_pass_empty_priority=True),
        )
        service = GameService(session)
        holds = {
            "B": PriorityWindowHolds((), False, seat_steps=(("A", ("upkeep",)),)),
            "C": PriorityWindowHolds((), False, seat_steps=(("D", ("upkeep",)),)),
        }
        for seat in "ABCD":
            principal = f"pilot:{seat}"
            result = service.command(
                self.envelope(session, principal=principal, command_id=f"keep-with-hold-{seat}"),
                principal=principal, priority_window_holds=holds,
            )
            self.assertTrue(result.ok, result.summary)

        self.assertEqual("upkeep", session.state.step)
        self.assertEqual(["pilot:B"], session.pending_principals())
        self.assertEqual(["A"], session.state.priority_passes)
        self.assertEqual({
            "B": {"steps": [], "preserve_empty": False, "seat_steps": {"A": ["upkeep"]}},
            "C": {"steps": [], "preserve_empty": False, "seat_steps": {"D": ["upkeep"]}},
        }, session.commands[-1]["priority_window_holds"])
        self.assertEqual({}, session.engine.turn_priority.window_holds)

        receipt = service.command(
            self.envelope(session, principal="pilot:B", command_id="resume-upkeep", action_id="pass"),
            principal="pilot:B", priority_window_holds=holds,
        )
        self.assertTrue(receipt.ok, receipt.summary)
        self.assertEqual("precombat_main", session.state.phase)
        self.assertEqual(["pilot:A"], session.pending_principals())
        self.assertEqual({"D": ["upkeep"]}, session.commands[-1]["priority_window_holds"]["C"]["seat_steps"])

        schema = json.loads((ROOT / "schemas/game-record-v3-command.schema.json").read_text(encoding="utf-8"))
        for row in session.commands:
            Draft202012Validator(schema).validate(row)
        with tempfile.TemporaryDirectory() as record_dir:
            session.save(record_dir)
            self.assertTrue(replay_record(record_dir, self.db)["ok"])
        with tempfile.TemporaryDirectory() as directory:
            session.save(directory)
            replay = replay_record(directory, session.card_db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(authoritative_state_hash(session.state), replay["final_state_hash"])

    def test_fast_empty_priority_removes_only_empty_commands_from_matched_turns(self):
        deck = parse_deck_text("Commander:\n1 Yargle and Multani\nMainboard:\n99 Swamp\n")
        holds = {"B": PriorityWindowHolds((), False, seat_steps=(("A", ("upkeep",)),))}

        def window(row):
            return tuple(row[key] for key in ("turn_sequence", "phase", "step", "seat"))

        def play(fast):
            session = CommanderSession.create(
                self.db, {"A": deck, "B": deck}, first_player="A",
                config=GameConfig(
                    seed=31021, profile="commander_duel", auto_pass_empty_priority=fast, manual_active_main_phase=True,
                ),
            )
            service = GameService(session)
            submitted_passes = Counter()
            reserved = Counter()
            for index in range(120):
                state = session.state
                if (state.turn_sequence == 3 and state.phase == "precombat_main" and state.step == "main"
                        and state.priority_player == "A" and not state.stack):
                    break
                principal = session.pending_principals()[0]
                seat = principal.removeprefix("pilot:")
                decision = service.observe(principal, full=True)["decision"]
                kind = decision["kind"]
                actions = decision["legal_actions"]
                choices = {}
                if kind in {"mulligan", "mulligan.declare"}:
                    action_id = "keep"
                elif kind == "combat.attackers":
                    action_id, choices = "attack", {"attackers": {}}
                else:
                    self.assertEqual("priority", kind, decision)
                    land = next((offer for offer in actions if offer["action"] == "play_land"), None)
                    action_id = land["id"] if land is not None else "pass"
                    if action_id == "pass":
                        boundary = (state.turn_sequence, state.phase, state.step, seat)
                        submitted_passes[boundary] += 1
                        if decision["ctx"].get("manual_main_priority"):
                            reserved[boundary] += 1
                receipt = service.command(
                    self.envelope(session, principal=principal, command_id=f"priority-comparison-{index}",
                                  action_id=action_id, choices=choices),
                    principal=principal, priority_window_holds=holds,
                )
                self.assertTrue(receipt.ok, receipt.summary)
            else:
                self.fail("The priority comparison did not reach turn 3.")

            rows = session.state.action_opportunities
            skipped = Counter(window(row) for row in rows if row["pass_only_auto_pass"])
            meaningful = [(window(row), row["meaningful_action_ids"]) for row in rows if row["meaningful_actions_exist"]]
            gameplay = [
                (event.code, event.actor, event.turn_sequence)
                for event in session.state.events
                if event.code != "priority.pass"
                and not (event.code == "decision.response" and event.details["action"] == "pass")
            ]
            position = {
                seat: (player.life, {zone: len(cards) for zone, cards in player.zones.items()})
                for seat, player in session.state.players.items()
            }
            with tempfile.TemporaryDirectory() as record_dir:
                session.save(record_dir)
                replay = replay_record(record_dir, session.card_db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(authoritative_state_hash(session.state), replay["final_state_hash"])
            self.assertEqual(len(rows), sum(
                player.stats.get("decision_optimization", {}).get("priority_windows_considered", 0)
                for player in session.state.players.values()
            ))
            self.assertEqual(sum(skipped.values()), sum(
                player.stats.get("decision_optimization", {}).get("pass_only_windows_skipped", 0)
                for player in session.state.players.values()
            ))
            return submitted_passes, skipped, reserved, meaningful, gameplay, position

        legacy = play(False)
        fast = play(True)
        self.assertEqual({}, legacy[1])
        self.assertGreater(sum(fast[1].values()), 0)
        self.assertEqual(legacy[0], fast[0] + fast[1])
        self.assertTrue(fast[2])
        self.assertEqual(legacy[2:], fast[2:])
        self.assertEqual(1, fast[0][(1, "beginning", "upkeep", "B")])
        print("Matched priority runs:", {
            "legacy_pass_commands": sum(legacy[0].values()), "fast_pass_commands": sum(fast[0].values()),
            "engine_empty_skips": sum(fast[1].values()), "manual_main_passes": sum(fast[2].values()),
            "meaningful_windows": len(fast[3]),
        })

    def test_scheduled_concession_waits_for_the_personal_turn_and_replays(self):
        deck = parse_deck_text("Commander:\n1 Yargle and Multani\nMainboard:\n99 Swamp\n")
        session = CommanderSession.create(
            self.db, {seat: deck for seat in "ABCD"}, first_player="A",
            config=GameConfig(seed=31019, auto_pass_empty_priority=True),
        )
        keep_all(session)
        service = GameService(session)
        holds = {"B": PriorityWindowHolds((), False, session.state.turn_sequence, concede_on_return=True)}

        for index in range(32):
            if not session.state.players["B"].in_game:
                break
            self.assertEqual(1, session.state.turn_sequence)
            principal, = session.pending_principals()
            decision = session.state.pending_decision
            if decision.kind == "combat.attackers":
                action, choices = "attack", {"attackers": {}}
            elif decision.kind == "cleanup.discard":
                context = decision.payload_by_actor[decision.actors[0]]
                action = "discard"
                choices = {"cards": [card["id"] for card in context["hand"][:context["count"]]]}
            else:
                self.assertEqual("priority", decision.kind)
                action, choices = "pass", {}
            result = service.command(
                self.envelope(session, principal=principal, command_id=f"defer-concession-{index}",
                              action_id=action, choices=choices),
                principal=principal, priority_window_holds=holds,
            )
            self.assertTrue(result.ok, result.summary)
        self.assertFalse(session.state.players["B"].in_game)
        departures = [event for event in session.state.events if event.code == "player.eliminated"]
        departure, = departures
        self.assertEqual(("B", 2, "conceded"), (departure.actor, departure.turn_sequence, departure.details["reason"]))
        self.assertNotEqual("B", session.state.priority_player)
        with tempfile.TemporaryDirectory() as directory:
            session.save(directory)
            replay = replay_record(directory, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(authoritative_state_hash(session.state), replay["final_state_hash"])

    def test_projected_packet_is_protocol_v3_strict_and_uses_full_game_id(self):
        session, service = self.make_service(31002)
        packet = service.observe("pilot:A", full=True)
        self.assertEqual(PROTOCOL_VERSION, packet["v"])
        self.assertEqual(session.state.game_id, packet["state"]["game"]["id"])
        self.assertEqual(session.state.revision, packet["view_revision"])
        Draft202012Validator(self.packet_schema).validate(packet)
        blade = self.db.lookup("Tithing Blade")
        definition = session.projector._definition(blade.oracle_id)
        self.assertEqual(
            ["Tithing Blade", "Consuming Sepulcher"],
            [face["n"] for face in definition["faces"]],
        )
        self.assertIn("beginning of your upkeep", definition["faces"][1]["o"])

    def test_projected_choice_form_and_command_fields_share_one_adapter(self):
        session, service = self.make_service(31009)
        packet = service.observe("pilot:A", full=True)
        mulligan = next(
            action
            for action in packet["decision"]["legal_actions"]
            if action["id"] == "mulligan"
        )
        self.assertEqual(1, mulligan["form"]["v"])
        self.assertEqual(
            "override_reason", mulligan["form"]["fields"][0]["name"]
        )

        result = service.command(
            self.envelope(
                session,
                command_id="form-mulligan-1",
                action_id="mulligan",
                choices={"override_reason": "Protocol form coverage"},
            ),
            principal="pilot:A",
        )
        self.assertTrue(result.ok, result.summary)

    def test_capability_uses_256_bits_of_randomness(self):
        session, _ = self.make_service(31003)
        token = session.engine.permissions.capability_for("pilot:A").token
        encoded = token.removeprefix("c_")
        padding = "=" * (-len(encoded) % 4)
        raw = base64.urlsafe_b64decode(encoded + padding)
        self.assertEqual(32, len(raw))

    def test_stale_revision_rejects_without_consuming_capability(self):
        session, service = self.make_service(31004)
        envelope = self.envelope(session)
        envelope = replace(
            envelope,
            expected_view_revision=envelope.expected_view_revision + 1,
        )
        capability = session.engine.permissions.capability_for("pilot:A")
        before_revision = session.state.revision
        result = service.command(envelope, principal="pilot:A")
        self.assertFalse(result.ok)
        self.assertEqual("stale_view", result.code)
        self.assertEqual(before_revision, session.state.revision)
        self.assertFalse(capability.consumed)

    def test_action_choices_reject_server_derived_and_unknown_fields(self):
        session, service = self.make_service(31005)
        envelope = self.envelope(
            session,
            choices={"seat": "B", "semantic_key": "forged"},
        )
        capability = session.engine.permissions.capability_for("pilot:A")
        result = service.command(envelope, principal="pilot:A")
        self.assertFalse(result.ok)
        self.assertEqual("invalid_choices", result.code)
        self.assertFalse(capability.consumed)
        self.assertFalse(session.commands)

    def test_accepted_command_is_idempotent_and_audits_client_id(self):
        session, service = self.make_service(31006)
        envelope = self.envelope(session, command_id="browser-A-0001")
        first = service.command(envelope, principal="pilot:A")
        second = service.command(envelope, principal="pilot:A")
        self.assertTrue(first.ok)
        self.assertFalse(first.replayed)
        self.assertTrue(second.ok)
        self.assertTrue(second.replayed)
        self.assertEqual(first.state_revision, second.state_revision)
        self.assertEqual(1, len(session.commands))
        self.assertEqual(
            "browser-A-0001", session.commands[0]["client_command_id"]
        )
        self.assertNotIn(envelope.capability, json.dumps(session.commands))
        command_schema = json.loads(
            (ROOT / "schemas" / "game-record-v3-command.schema.json")
            .read_text(encoding="utf-8")
        )
        Draft202012Validator(command_schema).validate(session.commands[0])

    def test_reusing_command_id_for_another_request_conflicts(self):
        session, service = self.make_service(31007)
        envelope = self.envelope(session, command_id="same-id")
        accepted = service.command(envelope, principal="pilot:A")
        self.assertTrue(accepted.ok)
        changed = CommandEnvelope(
            protocol_version=envelope.protocol_version,
            game_id=envelope.game_id,
            command_id=envelope.command_id,
            decision_id=envelope.decision_id,
            action_id="mulligan",
            capability=envelope.capability,
            expected_view_revision=envelope.expected_view_revision,
            choices={},
        )
        conflict = service.command(changed, principal="pilot:A")
        self.assertFalse(conflict.ok)
        self.assertEqual("idempotency_conflict", conflict.code)
        self.assertEqual(1, len(session.commands))

    def test_wrong_principal_cannot_use_another_seat_capability(self):
        session, service = self.make_service(31008)
        envelope = self.envelope(session)
        result = service.command(envelope, principal="pilot:B")
        self.assertFalse(result.ok)
        self.assertEqual("unauthorized_capability", result.code)
        self.assertFalse(
            session.engine.permissions.capability_for("pilot:A").consumed
        )


if __name__ == "__main__":
    unittest.main()
