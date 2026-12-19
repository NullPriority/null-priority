import unittest

from quorune.model import GameConfig, GameState, MarkerPlan, PlayerState, StackItem
from quorune.record_state_provenance import format_configuration, validate_initial_configuration
from quorune.rules.variant_spec import Attack, Variant, VariantSpec


class StateTests(unittest.TestCase):
    def test_repair278_state_StateTests_depart(self):
        seats = tuple("ABCDEFGHIJKL")
        plan = MarkerPlan.confirmed(seats)
        self.assertEqual(plan.live, seats)
        with self.assertRaises(ValueError):
            MarkerPlan.confirmed(tuple("ABCA"))
        plan.give_priority(1, "A")
        plan.push(StackItem("one", "one", "triggered", "A", "keep"))
        plan.give_priority(1, "L")
        gone = StackItem("two", "two", "triggered", "L", "drop")
        plan.push(gone)
        plan.depart(("K", "L"))
        self.assertEqual(plan.markers[1].priority, "A")
        with self.assertRaises(ValueError):
            plan.push(gone, cause="one")
        self.assertEqual(plan.resolve_top(1).stack_id, "one")
        self.assertFalse(plan.markers[1].stack)

    def test_wait(self):
        plan = MarkerPlan.confirmed(tuple("ABCDEFGHIJKLM"))
        plan.depart(("E",))
        plan.finish(1)
        self.assertFalse(plan.markers[1].active)
        plan.finish(2)
        # E departed, so only C and D sit live between B and F (CR 807.4d).
        self.assertFalse(plan.markers[1].active)

    def checkpoint(self, spec):
        seats = spec.seats
        config = GameConfig(multiplayer=spec, seed=278, max_players=len(seats))
        state = GameState("ring", config, {s: PlayerState(s, s) for s in seats},
                          {}, {}, {s: [] for s in seats}, list(seats[1:] + seats[:1]), None, None)
        raw = state.to_dict()
        manifest = dict(format=format_configuration(config, len(seats)), seed=278,
                        player_count=len(seats), trace_level=config.trace_level)
        validate_initial_configuration(manifest, raw)
        self.assertEqual(GameState.from_dict(raw).config.multiplayer, spec)
        wrong = list(reversed(raw["turn_order"]))
        for bad in (dict(raw, turn_order=wrong), dict(raw, players={})):
            with self.assertRaises(ValueError):
                validate_initial_configuration(manifest, bad)
            with self.assertRaises(ValueError):
                GameState.from_dict(bad)
        return raw, manifest

    def test_repair278_state_StateTests_alternating(self):
        spec = VariantSpec.resolve(Variant.ALTERNATING_TEAMS, tuple("ABCDEF"),
                                   teams=tuple("XYZXYZ"), radius=1, deploy=True, attack=Attack.RIGHT)
        raw, manifest = self.checkpoint(spec)
        options = manifest["format"]["multiplayer"]
        for field, value in (("deploy", False), ("range_of_influence", 2),
                             ("attack", Attack.LEFT.value)):
            with self.assertRaises(ValueError):
                validate_initial_configuration(dict(manifest, format=dict(
                    manifest["format"], multiplayer=dict(options, **{field: value}))), raw)

    def test_repair278_state_StateTests_emperor(self):
        spec = VariantSpec.resolve(Variant.EMPEROR, tuple("ABCDEFGHIJKLMNO"),
                                   teams=tuple("XXXXXYYYYYZZZZZ"))
        raw, manifest = self.checkpoint(spec)
        raw["players"]["B"]["seat"] = "C"
        with self.assertRaises(ValueError):
            GameState.from_dict(raw)
