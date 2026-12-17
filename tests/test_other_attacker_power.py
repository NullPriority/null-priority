import json
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from recipient_result_fixture import RecipientResultFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class OtherAttackerPowerTests(RecipientResultFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        source = dict(base["cards"][0], oracle_id="ca4c0945-7035-47dc-aba8-fbda351d9b7b",
                      name="Cultivator of Blades", type_line="Creature — Elf Artificer", mana_cost="{3}{G}{G}",
                      cmc=5, colors=["G"], color_identity=["G"], power="1", toughness="1", keywords=["Fabricate"],
                      oracle_text="Fabricate 2 (When this creature enters, put two +1/+1 counters on it or create two 1/1 colorless Servo artifact creature tokens.)\n"
                                  "Whenever this creature attacks, you may have other attacking creatures get +X/+X until end of turn, where X is this creature's power.")
        body = dict(source, oracle_id="00000000-0000-4000-8000-000000292318", name="Attacking Probe",
                    oracle_text="", keywords=[], power="2", toughness="2")
        fixture = folder / "attack.json"
        fixture.write_text(json.dumps({**base, "cards": [*base["cards"], source, body]}), encoding="utf-8")
        database = folder / "attack.sqlite3"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Attack", [DeckEntry("Generic Bound Commander", 1, "commander"),
                                             DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def test_apply_decline_other_attackers_and_replay(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.semantics import SemanticProgram

        profile = "commander_review"
        record = self.db.by_oracle_id("ca4c0945-7035-47dc-aba8-fbda351d9b7b")
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=profile)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = (n for n in ir.faces[0].nodes if n.event == "creature.attacks")

        def bind(dependencies):
            program = SemanticProgram(
                key="compiler:other-attackers-power", label="Other attacking creatures",
                ability_id="trigger:front:n2", event=node.event, active_zone=node.active_zone,
                event_condition=node.event_condition, effects=list(node.effects),
                coverage=[*node.mechanics, *node.runtime_coverage],
                capability_dependencies=list(dependencies),
                capability_closure=self.registry.closure(dependencies, profile=profile).to_dict(),
            )
            return bind_semantic_program_runtime(program, capability_registry=self.registry, profile=profile)

        declared = tuple(node.capability_dependencies)
        full = bind(declared)
        self.assertTrue(full["strict"], full)
        for owner in ("effect.choice.optional_fixed", "quantity_expression.scalar_effect_amount"):
            with self.subTest(withdrawn=owner):
                self.assertIn(owner, declared)
                denied = bind(tuple(dep for dep in declared if dep != owner))
                self.assertFalse(denied["strict"], denied)
                self.assertIn("capability:undeclared_runtime_dependency:" + owner, denied["blockers"])
        for accept in (False, True):
            with self.subTest(accept=accept):
                game = self.session(292318 + int(accept))
                source = self.add(game.engine, "Cultivator of Blades")
                source.counters["+1/+1"] = 2
                ally = self.add(game.engine, "Attacking Probe")
                bench = self.add(game.engine, "Attacking Probe", ref="BENCH")
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)
                self.attack(game, [(source, "B"), (ally, "C")])
                self.assertEqual(1, self.trigger_count(game, source))
                self.until(game, lambda s: s.state.pending_decision is not None
                           and s.state.pending_decision.kind == "semantic.choice")
                game = self.optional(game, accept)
                self.settle(game)
                for stat in ("power", "toughness"):
                    self.assertEqual([3, 5 if accept else 2, 2],
                                     [game.engine._numeric_stat(card.object_id, stat) for card in (source, ally, bench)])
                self.replay(game, load=True)
