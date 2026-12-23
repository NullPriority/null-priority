"""Native announced-X return with a typed sealed set and terminal exile."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
import test_qualified_hexproof as native
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.public_zone_moves import ANNOUNCED_GRAVEYARD_RETURN_CAPABILITY
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index, discover_tests


class AnnouncedGraveyardReturnTests(unittest.TestCase):
    witness = native.QualifiedHexproofTests
    register_fixture_cards_on_add = True
    session = witness.session
    add = witness.add
    prepare = witness.prepare
    checkpoint = witness.checkpoint
    binding = witness.binding
    resolve = witness.resolve
    replay = witness.replay
    priority = witness.priority
    cast = witness.cast
    spell = "Warproot Return"
    zero = "Ash Seed"
    low = "Ash Runner"
    planeswalker = "Ash Keeper"
    high = "Ash Tower"
    above = "Ash Citadel"
    artifact = "Ash Loop"
    high_value = 21
    above_value = 24

    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory()
        path = Path(cls.temp.name) / "announced-return.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json",
            "fixed-stack-spell-copy-cards.json",
            "announced-owned-graveyard-return-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Mass reanimation X", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temp.cleanup()

    def offer(self, session, spell):
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next(row for row in actions if row["id"] == "cast:" + spell.ref)

    def test_declared_return_set_keeps_zero_large_x_ownership_and_terminal_exile(self):
        for x in (0, 3, 22):
            with self.subTest(x=x):
                session = self.session(601_410 + x)
                spell = self.add(session.engine, self.spell, zone="hand")
                zero = self.add(session.engine, self.zero, zone="graveyard", ref="mass-return-zero")
                low = self.add(session.engine, self.low, zone="graveyard", ref="mass-return-low")
                walker = self.add(session.engine, self.planeswalker, zone="graveyard", ref="mass-return-walker")
                high = self.add(session.engine, self.high, zone="graveyard", ref="mass-return-high")
                above = self.add(session.engine, self.above, zone="graveyard", ref="mass-return-above")
                inert = self.add(session.engine, self.artifact, zone="graveyard", ref="mass-return-inert")
                foreign = self.add(session.engine, self.low, seat="B", zone="graveyard", ref="mass-return-foreign")
                hidden = self.add(session.engine, self.low, seat="D", zone="hand", ref="mass-return-hidden")
                payment = {"W": 3, **({"C": x} if x else {})}
                scenario.prepare_checkpoint(self, session, mana=payment)
                bound = self.binding(session, spell)
                self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
                action = self.offer(session, spell)
                self.assertFalse(action.get("target_schema"))
                self.assertEqual(x, action["cost_options"][0]["choice_schema"]["x"]["maximum"])
                self.assertNotIn(hidden.ref, json.dumps(session.packet("pilot:A", full=True)))
                before = authoritative_state_hash(session.state)
                denied = session.act("pilot:A", {"action_id": action["id"], "x": x + 1, "pay": "auto"})
                self.assertFalse(denied.ok, denied.summary)
                self.assertEqual(before, authoritative_state_hash(session.state))
                accepted = session.act("pilot:A", {"action_id": action["id"], "x": x,
                                                    "pay": "manual", "payment": payment})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertEqual(x, session.state.stack[-1].x_value)
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                for card, value in ((zero, 0), (low, 2), (walker, 3), (high, self.high_value), (above, self.above_value)):
                    current = session.state.cards[card.object_id]
                    self.assertEqual("battlefield" if value <= x else "graveyard", current.zone)
                    if value <= x:
                        self.assertEqual("A", current.controller)
                        self.assertFalse(current.tapped)
                self.assertEqual("exile", session.state.cards[spell.object_id].zone)
                self.assertTrue(all(session.state.cards[c.object_id].zone == "graveyard" for c in (inert, foreign)))
                self.replay(session, load=True)

    def test_copied_return_uses_its_controller_and_the_copied_x(self):
        session = self.session(601_435)
        spell = self.add(session.engine, self.spell, zone="hand")
        echo = self.add(session.engine, "Reverberate", seat="B", zone="hand")
        a = self.add(session.engine, self.low, zone="graveyard", ref="mass-copy-a")
        b = self.add(session.engine, self.low, seat="B", zone="graveyard", ref="mass-copy-b")
        high = self.add(session.engine, self.high, seat="B", zone="graveyard", ref="mass-copy-high")
        session.state.players["B"].mana_pool["R"] = 2
        scenario.prepare_checkpoint(self, session, mana={"W": 3, "C": 2})
        sent = session.act("pilot:A", {"action_id": self.offer(session, spell)["id"], "x": 2,
            "pay": "manual", "payment": {"W": 3, "C": 2}})
        self.assertTrue(sent.ok, sent.summary)
        original = session.state.stack[-1]
        self.cast(session, "B", echo, [original.ref], {"R": 2})
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(("battlefield", "A"), (session.state.cards[a.object_id].zone, session.state.cards[a.object_id].controller))
        self.assertEqual(("battlefield", "B"), (session.state.cards[b.object_id].zone, session.state.cards[b.object_id].controller))
        self.assertEqual("graveyard", session.state.cards[high.object_id].zone)
        self.assertEqual("exile", session.state.cards[spell.object_id].zone)
        self.replay(session, load=True)

    def test_declared_return_set_withdraws_with_its_paired_authority(self):
        source = self.db.lookup(self.spell)
        exact = compile_oracle_card(source, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", exact.status, exact.material_residuals)
        node, = (n for face in exact.faces for n in face.nodes if n.event == "resolve")
        self.assertIn(ANNOUNCED_GRAVEYARD_RETURN_CAPABILITY, node.capability_dependencies)
        self.assertIn("zone.exile.resolving_spell", node.capability_dependencies)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        row = next(r for r in raw["capabilities"] if r["id"] == ANNOUNCED_GRAVEYARD_RETURN_CAPABILITY)
        row.update(status="blocked", blockers=["Announced graveyard return withdrawn."])
        withdrawn = CapabilityRegistry(raw)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        index = build_index(registry_value=raw, declaration_source=declarations,
                            discovered_test_ids=set(discover_tests(ROOT).values()))
        withdrawn.mark_evidence_verified(validate_capability_evidence_index(index, registry=withdrawn))
        self.assertNotEqual("exact", compile_oracle_card(source, capability_registry=withdrawn,
                                                         capability_profile="commander_review").status)
        with patch("quorune.compiler.declared_effect_amounts._announced_graveyard_set_template", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(source, capability_registry=self.registry,
                                                             capability_profile="commander_review").status)

    @staticmethod
    def aggregate_target_schema(maximum):
        from quorune.target_cardinality import AnnouncedTargetCardinality

        return {"zones": ["graveyard"], "categories": ["card"], "types_any": ["creature"],
                "count_parameter": AnnouncedTargetCardinality("up_to", "any_number", 2).to_dict(),
                "mana_value_total_max": maximum}

    def test_graveyard_target_budget_is_typed_and_never_uses_a_fixed_target_count(self):
        from quorune.target_cardinality import bind_any_number_target_schema
        from quorune.targets import target_plan

        raw = self.aggregate_target_schema(3)
        bound = bind_any_number_target_schema(raw, 14)
        group, = target_plan(bound).groups
        self.assertEqual((0, 14, 3), (group.min_targets, group.max_targets, group.mana_value_total_max))
        for change in ({"mana_value_total_max": -1}, {"mana_value_total_max": True},
                       {"mana_value_total_max": 3.5}, {"zones": ["hand"]}, {"types_any": ["artifact"]},
                       {"owner_relation": "you"}, {"allow_reuse": True}, {"distinct": False}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                target_plan({**bound, **change})

    def test_public_graveyard_target_budget_accepts_exact_and_unbounded_zero_value_sets(self):
        from quorune.model import StackItem
        from quorune.trigger_processing import enqueue_trigger_batch

        for select_zero in (False, True):
            with self.subTest(select_zero=select_zero):
                game = self.session(136300 + select_zero)
                engine = game.engine
                source = self.add(engine, self.low, zone="battlefield", ref="target-budget-source")
                zeros = tuple(self.add(engine, self.zero, seat="D", zone="graveyard",
                                       ref=f"budget-zero-{index}") for index in range(7))
                cheap_a = self.add(engine, self.low, zone="graveyard", ref="budget-cheap-a")
                cheap_b = self.add(engine, self.low, seat="B", zone="graveyard", ref="budget-cheap-b")
                expensive = self.add(engine, self.high, seat="C", zone="graveyard", ref="budget-expensive")
                noncreature = self.add(engine, self.artifact, seat="B", zone="graveyard", ref="budget-noncreature")
                hidden = self.add(engine, self.low, seat="B", zone="hand", ref="budget-foreign-hidden")
                self.prepare(game, mana={})
                ref = engine._next_ref("S")
                enqueue_trigger_batch(engine, (StackItem(
                    stack_id=engine._stable_runtime_id("stack", ref), ref=ref, kind="triggered_ability",
                    controller="A", source_object_id=source.object_id, label="Aggregate target witness",
                    visibility=list(engine.seats), context={"dynamic_effects": [],
                        "trigger_target_selection_pending": True,
                        "target_schema_override": self.aggregate_target_schema(2)},
                ),))
                engine.permissions.invalidate_current()
                game.state.pending_decision = None
                game.state.priority_player = None
                game.state.priority_passes = []
                engine._grant_priority("A")
                engine.pump()
                self.assertEqual("semantic.target", game.state.pending_decision.kind)
                self.checkpoint(game)
                game = self.replay(game, load=True)
                packet = game.packet("pilot:A", full=True)["decision"]
                action, = [row for row in packet["legal_actions"] if row["id"] == "choose"]
                group, = action["target_schema"]["groups"]
                expected = {card.ref: 0 for card in zeros} | {cheap_a.ref: 2, cheap_b.ref: 2}
                self.assertEqual({"maximum": 2, "values": expected}, group["mana_value_budget"])
                self.assertEqual(set(expected), set(group["legal_refs"]))
                self.assertEqual((0, 9), (group["min"], group["max"]))
                for viewer in "ACD":
                    self.assertNotIn(hidden.ref, json.dumps(game.packet(f"pilot:{viewer}", full=True)))
                initial = authoritative_state_hash(game.state)
                for actor, refs in (("B", [cheap_a.ref]), ("A", [cheap_a.ref, cheap_b.ref]),
                                    ("A", [cheap_b.ref, cheap_b.ref]), ("A", [expensive.ref]),
                                    ("A", [noncreature.ref]), ("A", [hidden.ref])):
                    denied = game.act(f"pilot:{actor}", {"action_id": "choose", "targets": refs})
                    self.assertFalse(denied.ok, denied.summary)
                    self.assertEqual(initial, authoritative_state_hash(game.state))
                selected = [] if select_zero else [cheap_b.ref, *(card.ref for card in zeros)]
                accepted = game.act("pilot:A", {"action_id": "choose", "targets": selected})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertEqual(selected, game.state.stack[-1].targets)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.replay(game, load=True)

    def test_public_graveyard_total_projection_is_not_a_per_card_only_mutant(self):
        from types import SimpleNamespace
        from quorune.errors import GameRuleError
        from quorune.selection.target_validation import validate_grouped_target_assignment
        from quorune.target_cardinality import bind_any_number_target_schema
        from quorune.targets import target_plan

        plan = target_plan(bind_any_number_target_schema(self.aggregate_target_schema(3), 2))
        group, = plan.groups
        chosen = {group.group_id: ["target-A", "target-B"]}
        host = SimpleNamespace(_target_snapshot=lambda ref: {"zone": "graveyard", "category": "card", "mana_value": 2})

        def correct_total():
            with self.assertRaises(GameRuleError):
                validate_grouped_target_assignment(host, plan, chosen, chosen)

        correct_total()
        with patch("quorune.selection.target_validation.graveyard_target_mana_value", return_value=0):
            with self.assertRaises(AssertionError):
                correct_total()
