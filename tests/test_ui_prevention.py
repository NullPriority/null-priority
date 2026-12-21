"""Combat damage allocation through the seat-scoped service contract."""

from contextlib import ExitStack
from dataclasses import replace
import json
import unittest

from quorune import CommandEnvelope, GameService, PROTOCOL_VERSION
from quorune.record import checkpoint_envelope
from tests import test_damage_prevention_shields as native


def build_prevention_scene(stack):
    """Give B two competing shields for two simultaneous damage events."""
    class Scene(native.DamagePreventionShieldTests):
        pass

    Scene.setUpClass()
    stack.callback(Scene.tearDownClass)
    fixture = Scene()
    session = fixture.session(615061, players=4)
    engine = session.engine
    state = engine.state
    sources = [
        fixture.add_permanent(engine, seat=seat, name="Mishra, Eminent One", ref=f"source-{seat}")
        for seat in ("A", "C")
    ]
    for amount in (2, 3):
        shield = fixture.shield(engine, shield_id=f"ward-{amount}", remaining=amount)
        state.damage_prevention_shields[-1] = replace(shield, label=f"Prevent the next {amount} damage")
    state.active_player, state.phase, state.step = "A", "combat", "combat_damage"
    fixture.assertTrue(engine._apply_combat_assignments([
        {"source": source.ref, "target": "B", "amount": 3} for source in sources
    ]))
    session.initial_checkpoint = checkpoint_envelope(state)
    return session


class PreventionTests(unittest.TestCase):
    def test_switch_shield_rejects_stale_split_and_applies_numeric_amounts(self):
        session = build_prevention_scene(self.enterContext(ExitStack()))
        service = GameService(session)
        owner = service.observe("pilot:B", full=True)
        decision = owner["decision"]
        self.assertEqual(("replacement.order", "B"), (decision["kind"], decision["actor"]))
        for viewer in ("pilot:A", "spectator"):
            self.assertIsNone(service.observe(viewer, full=True)["decision"])
        action, = decision["legal_actions"]
        replacement, allocation = action["form"]["fields"]
        self.assertEqual(("prevention_allocation", "object_map"), (allocation["name"], allocation["control"]))
        self.assertEqual([0, 1, 2, 3], [option["value"] for option in allocation["options"]])
        small, large = [option["value"] for option in replacement["options"]]
        shields = decision["ctx"]["prevention_allocations"]
        branches = allocation["by_replacement"]
        self.assertEqual({small, large}, set(branches))
        expected_labels = {f"Mishra, Eminent One · Seat {seat}" for seat in ("A", "C")}
        for seat in ("A", "C"):
            self.assertNotIn(f"source-{seat}", json.dumps(decision))
        for effect, available in ((small, 2), (large, 3)):
            shield = shields[effect]
            branch = branches[effect]
            self.assertEqual("quantity_map", branch["control"])
            self.assertTrue(branch["required"])
            self.assertEqual(available, branch["exact_total"])
            self.assertEqual(expected_labels, {option["label"] for option in branch["options"]})
            self.assertEqual([
                {"value": row["event_id"], "label": row["label"], "maximum": row["amount"]}
                for row in shield["events"]
            ], branch["options"])
            self.assertTrue(shield["required"])
            self.assertEqual(available, shield["available"])
            self.assertEqual(allocation["keys"], [row["event_id"] for row in shield["events"]])
            self.assertEqual([3, 3], [row["amount"] for row in shield["events"]])

        def submit(packet, command_id, effect, amounts):
            current = packet["decision"]
            events = current["ctx"]["prevention_allocations"][effect]["events"]
            command = CommandEnvelope.from_mapping({
                "protocol_version": PROTOCOL_VERSION, "game_id": session.state.game_id,
                "command_id": command_id, "decision_id": current["id"],
                "action_id": current["legal_actions"][0]["id"],
                "capability": current["cap"], "expected_view_revision": packet["view_revision"],
                "choices": {
                    "replacement": effect,
                    "prevention_allocation": {
                        row["event_id"]: amount for row, amount in zip(events, amounts, strict=True)
                    },
                },
            })
            return service.command(command, principal="pilot:B")

        for name, split in (("stale", (1, 1)), ("strings", ("1", "2"))):
            rejected = submit(owner, name, large, split)
            self.assertFalse(rejected.ok, rejected.summary)
            self.assertFalse(session.commands)
            self.assertEqual(40, session.state.players["B"].life)
        accepted = submit(owner, "large", large, (1, 2))
        self.assertTrue(accepted.ok, accepted.summary)
        next_view = service.observe("pilot:B", full=True)
        remaining = next_view["decision"]["ctx"]["prevention_allocations"]
        self.assertEqual([small], list(remaining))
        self.assertEqual([2, 1], [row["amount"] for row in remaining[small]["events"]])
        next_field = next_view["decision"]["legal_actions"][0]["form"]["fields"][1]
        self.assertEqual([small], list(next_field["by_replacement"]))
        options = next_field["by_replacement"][small]["options"]
        self.assertEqual([2, 1], [option["maximum"] for option in options])
        self.assertEqual([row["label"] for row in branches[small]["options"]], [row["label"] for row in options])
        final = submit(next_view, "small", small, (1, 1))
        self.assertTrue(final.ok, final.summary)
        self.assertEqual(39, session.state.players["B"].life)
        self.assertEqual(2, len(session.commands))
