import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from dataclasses import replace
from common import ROOT
import test_kicked_target_groups as controls
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from quorune.card_programs.binding import bind_semantic_program_runtime
from scripts.build_test_database import build_fixture_database


class RemovalValueTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    for method in ("session start add ready prepare checkpoint resolve replay binding priority "
                   "private_replay private reject stats cast").split():
        locals()[method] = getattr(controls.KickedTargetGroupTests, method)

    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory()
        path = Path(cls.temp.name) / "removal.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / (name + "-cards.json") for name in
                                ("bound-effect-program", "target-destruction-mana-value-tokens",
                                 "kicked-target-group", "precons-finish")], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Removal", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temp.cleanup()

    def closure(self, s, source):
        self.assertTrue(self.binding(s, source)["strict_capability_ready"])
        program = next(p for p in s.engine.semantics.programs_for_oracle(source.oracle_id)
                       if p.effects and p.effects[0].get("op") == "destroy")
        from copy import deepcopy
        from quorune.replacement.immutable import thaw_value
        altered_effects = deepcopy(thaw_value(program.effects))
        altered_effects[0]["card"] = "$source"
        self.assertNotEqual(program.effects[0]["card"], altered_effects[0]["card"])
        if program.event == "activate":
            from quorune.rules.removal_power import removal_power_dependencies
            self.assertTrue(removal_power_dependencies(program.effects, program.target_schema, program.cost_schema))
            self.assertFalse(removal_power_dependencies(altered_effects, program.target_schema, program.cost_schema))
        else:
            from quorune.rules.kicked_target_shapes import kicked_target_capabilities
            args = dict(target_schema=program.target_schema, mechanic_ids=program.coverage, cost_schema=program.cost_schema)
            self.assertTrue(kicked_target_capabilities(effects=program.effects, **args))
            self.assertFalse(kicked_target_capabilities(effects=altered_effects, **args))
        cap = "permanent.destroy.effect"
        self.assertIn(cap, program.capability_dependencies)
        deps = tuple(d for d in program.capability_dependencies if d != cap)
        altered = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        self.assertFalse(bind_semantic_program_runtime(altered, capability_registry=self.registry,
                                                       profile="commander_review")["strict"])

    def test_dragon(self):
        for i, (name, zone, power) in enumerate((("Leaden Myr", "hand", 5),
                                                 ("Great Furnace", "graveyard", 5),
                                                 ("Leaden Myr", "graveyard", 7),
                                                 ("Darksteel Ingot", "battlefield", 8))):
            s = self.start(794040 + i)
            source = self.add(s.engine, "Hoard-Smelter Dragon")
            target = self.add(s.engine, name, seat="B")
            if zone == "hand":
                bounce = self.add(s.engine, "Unsummon", seat="B", zone="hand")
                s.state.players["B"].mana_pool["U"] = 1
            self.ready(s)
            self.closure(s, source)
            actions = s.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            row = next(a for a in actions if a["id"].startswith("activate:" + source.ref + ":"))
            command = {"action_id": row["id"], "targets": [target.ref], "pay": "auto"}
            self.reject(s, {**command, "targets": [source.ref]}, "A")
            self.assertTrue(s.act("pilot:A", command).ok)
            if zone == "hand":
                self.cast(s, bounce, [target.ref], seat="B")
            self.assertIsNone(self.resolve(s))
            self.assertEqual(zone, s.state.cards[target.object_id].zone)
            self.assertEqual(power, s.engine._numeric_stat(source.object_id, "power"))
            self.replay(s, load=True)

    def test_thunder(self):
        for i, mode in enumerate(("normal", "kicked", "zero", "lost_first", "lost_second")):
            s = self.start(794050 + i)
            source = self.add(s.engine, "Orim's Thunder", zone="hand")
            first = self.add(s.engine, "Great Furnace" if mode == "zero" else "Leaden Myr", seat="B")
            second = self.add(s.engine, "Generic Bound Body", seat="C")
            bounce = self.add(s.engine, "Unsummon", seat="B", zone="hand")
            s.state.players["B"].mana_pool["U"] = 1
            self.ready(s)
            self.closure(s, source)
            targets = {"target_0": [first.ref], "target_1": []}
            self.reject(s, {"action_id": "cast:" + source.ref, "targets": targets,
                            "cost_option": "kicked", "pay": "auto"}, "A")
            if mode != "normal":
                targets["target_1"] = [second.ref]
            self.cast(s, source, targets, kicked=mode != "normal")
            if mode.startswith("lost"):
                self.cast(s, bounce, [first.ref if mode == "lost_first" else second.ref], seat="B")
            self.assertIsNone(self.resolve(s))
            self.assertEqual("hand" if mode == "lost_first" else "graveyard", s.state.cards[first.object_id].zone)
            self.assertEqual(2 if mode == "kicked" else 0, s.state.cards[second.object_id].marked_damage)
            self.replay(s, load=True)
