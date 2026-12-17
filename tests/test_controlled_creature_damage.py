"""CR 107.3, 115, 120.4, 608.2b. One legal target and current untargeted creatures."""
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_announced_x_public_damage_sets as announced
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules import controlled_creature_damage as owner
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class ControlledCreatureDamageTests(InheritedNativeFixture, unittest.TestCase):
    normal_program = announced.AnnouncedXDamageSetTests.normal_program
    reject = announced.AnnouncedXDamageSetTests.reject

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        raw = json.loads((fixtures / "bound-effect-program-cards.json").read_text(encoding="utf-8"))
        raw["cards"] = [row for row in raw["cards"] if row["name"] == "Generic Bound Plains"]
        raw["rulings"] = []
        basic = folder / "basic.json"
        basic.write_text(json.dumps(raw), encoding="utf-8")
        path = folder / "controlled.sqlite3"
        build_fixture_database([basic, announced.FIXTURE, fixtures / "fateful-absence-cards.json",
                                fixtures / "precons-wave3-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Controlled creatures", [DeckEntry("Sliver Hivelord", 1, "commander"),
                                  DeckEntry("Generic Bound Plains", 30)], ["Sliver Hivelord"])

    def test_lavalanche_exact_source_and_dependency_withdrawal(self):
        card, semantics, _, bound = self.normal_program("Lavalanche")
        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        self.assertEqual("exact", compile_oracle_card(card, capability_registry=self.registry).status)
        near = replace(card, oracle_text=card.oracle_text.replace("each creature", "each other creature"))
        self.assertTrue(compile_oracle_card(near, capability_registry=self.registry).material_residuals)
        spell = next(p for p in semantics.programs_for_oracle(card.oracle_id) if p.event == "resolve")
        for missing in owner.REQUIRED:
            deps = tuple(c for c in spell.capability_dependencies if c != missing)
            altered = replace(spell, capability_dependencies=deps,
                              capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
            denied = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(denied["strict"])
            self.assertIn("capability:undeclared_runtime_dependency:" + missing, denied["blockers"])
        for change in ({owner.FIELD: True}, {"source": "$target.0"}, {"amount": 2}, {"groups": []}):
            with self.assertRaises(ValueError):
                owner.validate({**owner.effect(), **change})

    def game(self, *, walker=False, x=1, remove=False):
        s = self.session(813300 + int(walker) + 2 * x + 4 * int(remove))
        source = self.add(s.engine, "Lavalanche", zone="hand")
        victim = self.add(s.engine, "Grizzly Bears", seat="B")
        other = self.add(s.engine, "Grizzly Bears", seat="D", ref="other-bear")
        target = "B"
        if walker:
            jace = self.add(s.engine, "Jace Beleren", seat="B")
            jace.owner = "D"
            jace.counters["loyalty"] = 3
            target = jace.ref
        if remove:
            answer = self.add(s.engine, "Fateful Absence", seat="C", zone="hand")
            for i in range(2):
                self.add(s.engine, "Generic Bound Plains", seat="C", ref=f"response-plains-{i}")
        self.assert_closed(s, source)
        self.prepare(s, mana={"B": 1, "R": 1, "G": 1, "C": 1})
        self.checkpoint(s)
        self.priority(s, "A")
        command = {"action_id": self.action(s, "A", source)["id"], "x": x, "targets": [target], "pay": "auto"}
        self.reject(s, "B", command)
        for bad in ({"targets": []}, {"targets": [victim.ref]}, {"targets": [target, other.ref]}, {"x": 2}):
            self.reject(s, "A", {**command, **bad})
        result = s.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(x, s.state.stack[-1].x_value)
        if remove:
            self.cast(s, "C", answer, targets=[target])
            self.resolve_top(s)
        return self.replay(s, load=True), victim.object_id, other.object_id, jace.object_id if walker else None

    def test_player_and_planeswalker_current_controller(self):
        for walker in (False, True):
            s, victim, other, jace = self.game(walker=walker)
            from quorune import fixed_damage_set
            with patch.object(fixed_damage_set, "resolve_damage_batch", wraps=fixed_damage_set.resolve_damage_batch) as batch:
                self.assertIsNone(self.resolve(s))
            self.assertEqual(40 if walker else 39, s.state.players["B"].life)
            if walker:
                self.assertEqual(2, s.state.cards[jace].counters["loyalty"])
            self.assertEqual(1, s.state.cards[victim].marked_damage)
            self.assertEqual(0, s.state.cards[other].marked_damage)
            # Allocated damage skips the generic fixed-set summary event.
            batch.assert_called_once()
            self.assertEqual(2, len(batch.call_args.args[1]))
            self.replay(s, load=True)

    def test_illegal_target_and_zero(self):
        for options in ({"walker": True, "remove": True}, {"x": 0}):
            s, victim, _, _ = self.game(**options)
            self.assertIsNone(self.resolve(s))
            self.assertEqual(40, s.state.players["B"].life)
            self.assertEqual(0, s.state.cards[victim].marked_damage)
            self.assertFalse(any(e.code == "damage.dealt" for e in s.state.events))
            self.replay(s, load=True)

    def test_rollback_and_retry(self):
        s, victim, _, _ = self.game()
        dispatch = s.engine._dispatch_semantic_event
        observed = []

        def fault(event, context, **kwargs):
            result = dispatch(event, context, **kwargs)
            if event == "damage.dealt":
                observed.append((s.state.players["B"].life, s.state.cards[victim].marked_damage))
                raise GameRuleError("Injected controlled creature damage fault")
            return result

        with patch.object(s.engine, "_dispatch_semantic_event", side_effect=fault):
            for _ in range(8):
                actor = s.pending_principals()[0]
                before = authoritative_state_hash(s.state)
                if not s.act(actor, {"action_id": "pass"}).ok:
                    self.assertEqual(before, authoritative_state_hash(s.state))
                    break
            else:
                self.fail("Expected transaction rejection")
        self.assertEqual([(39, 1)], observed)
        self.assertTrue(s.act(actor, {"action_id": "pass"}).ok)
        self.assertIsNone(self.resolve(s))
        self.assertEqual(1, s.state.cards[victim].marked_damage)
        self.replay(s, load=True)

    def test_missing_creature_mutant_detected(self):
        snapshot = owner.snapshot_fixed_damage_set

        def empty(*args, **kwargs):
            return replace(snapshot(*args, **kwargs), recipients=())

        with patch.object(owner, "snapshot_fixed_damage_set", side_effect=empty):
            with self.assertRaises(AssertionError):
                self.test_player_and_planeswalker_current_controller()
