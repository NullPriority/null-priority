"""CR 107.3, 115, 120.4, 608.2b. One legal target and current untargeted creatures."""
import scenario_protocol_fixture as scenario
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import SelectedCatalogFixture
import test_announced_x_public_damage_sets as announced
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules import controlled_creature_damage as owner
from scripts.build_test_database import build_fixture_database
from fixture_db_support import attach_fixture_db_deck


class ControlledCreatureDamageTests(SelectedCatalogFixture, unittest.TestCase):
    normal_program = announced.AnnouncedXDamageSetTests.normal_program
    reject = announced.AnnouncedXDamageSetTests.reject
    finish = announced.AnnouncedXDamageSetTests.finish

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
        attach_fixture_db_deck(cls, path, 'Controlled creatures', commander='Sliver Hivelord')

    def test_split_damage_registration_and_closed_source(self):
        self.use_selected_catalog()
        card, semantics, _, bound = self.normal_program("Radiating Lightning")
        self.assertEqual("9794f397-dd86-4cfe-a431-5f8d8c6b68ea", card.oracle_id)
        self.assertEqual(("{3}{R}", "Instant"), (card.mana_cost, card.type_line))
        self.assertEqual("Radiating Lightning deals 3 damage to target player and 1 damage to each creature "
                         "that player controls.", card.oracle_text)
        self.assertEqual(["Radiating Lightning targets only the player. Creatures that player controls with "
                          "hexproof will be dealt damage."], [r.comment for r in self.db.rulings(card)])
        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        self.assertTrue(bound["compatible_ready"])
        for opts in ({}, {"capability_profile": "commander_review"}):
            ir = compile_oracle_card(card, capability_registry=self.registry, **opts)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            self.assertFalse(ir.material_residuals)
        spell, = semantics.programs_for_oracle(card.oracle_id)
        self.assertEqual(("resolve", "trusted", False), (spell.event, spell.trust_level, spell.requires_arbiter))
        self.assertEqual("damage-target-and-controlled-creatures-v2", spell.provenance["template_id"])
        self.assertEqual(2, spell.effects[0][owner.FIELD])
        self.assertNotIn(owner.DECLARED_AMOUNT_CAPABILITY, spell.capability_dependencies)
        for missing in owner.FIXED_REQUIRED:
            deps = tuple(c for c in spell.capability_dependencies if c != missing)
            altered = replace(spell, capability_dependencies=deps,
                              capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
            denied = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(denied["strict"])
            self.assertIn("capability:undeclared_runtime_dependency:" + missing, denied["blockers"])
        for change in ({owner.FIELD: True}, {"source": "$target.0"}, {"amount": False},
                       {"creature_amount": 0}, {"creature_amount": True}, {"groups": []}):
            with self.assertRaises(ValueError):
                owner.validate({**spell.effects[0], **change})
        for phrase, substitute in ((card.name, "Another Spell"), ("each creature", "each other creature"),
                                   ("that player controls", "its owner controls")):
            near = replace(card, oracle_text=card.oracle_text.replace(phrase, substitute))
            self.assertTrue(compile_oracle_card(near, capability_registry=self.registry).material_residuals)

    def test_split_damage_one_target_current_control_hexproof_and_batch(self):
        from quorune import fixed_damage_set

        self.use_selected_catalog()
        s = self.session(813330)
        source = self.add(s.engine, "Radiating Lightning", zone="hand")
        bolt = self.add(s.engine, "Lightning Bolt", seat="B", zone="hand")
        response = self.add(s.engine, "Blind with Anger", seat="B", zone="hand")
        for index in range(5):
            self.add(s.engine, "Mountain", seat="B", ref=f"response-mountain-{index}")
        victim = self.add(s.engine, "Air Elemental", seat="B")
        scout = self.add(s.engine, "Gladecover Scout", seat="B")
        borrowed = self.add(s.engine, "Grizzly Bears", seat="D")
        unaffected = self.add(s.engine, "Grizzly Bears", seat="C", ref="other-creature")
        private = self.add(s.engine, "Counterspell", seat="C", zone="hand", ref="private-split-card")
        scenario.prepare_checkpoint(self, s, source, mana={"R": 1, "C": 3})
        self.cast(s, "B", bolt, targets=["D"])
        self.priority(s, "A")
        self.assertEqual(bolt.object_id, s.state.stack[-1].card_object_id)
        offer = self.action(s, "A", source)
        self.assertEqual(set("ABCD"), set(offer["target_schema"]["legal_refs"]))
        command = {"action_id": offer["id"], "targets": ["B"], "pay": "auto"}
        self.reject(s, "B", command)
        self.reject(s, "A", {**command, "action_id": "cast:" + bolt.ref})
        for targets in ([], [victim.ref], [scout.ref], ["B", "D"]):
            self.reject(s, "A", {**command, "targets": targets})
        scenario.accepted_action(self, s.act, "pilot:A", command)
        self.assertEqual(source.object_id, s.state.stack[-1].card_object_id)
        self.assertEqual(["B"], s.state.stack[-1].targets)
        self.assertFalse(any(s.state.players["A"].mana_pool.values()))
        self.cast(s, "B", response, targets=[borrowed.ref])
        self.resolve_top(s)
        self.assertEqual("B", s.state.cards[borrowed.object_id].controller)
        self.assertEqual(40, s.state.players["B"].life)
        s = self.replay(s, load=True)
        with patch.object(fixed_damage_set, "resolve_damage_batch", wraps=fixed_damage_set.resolve_damage_batch) as batch:
            self.resolve_top(s)
        batch.assert_called_once()
        self.assertEqual(4, len(batch.call_args.args[1]))
        self.assertEqual((40, 37, 40, 40), tuple(s.state.players[seat].life for seat in "ABCD"))
        self.assertEqual((1, 1, 0), tuple(s.state.cards[c.object_id].marked_damage
                                         for c in (victim, borrowed, unaffected)))
        self.assertEqual("graveyard", s.state.cards[scout.object_id].zone)
        self.assertEqual("graveyard", s.state.cards[source.object_id].zone)
        self.assertIsNone(self.resolve(s))
        self.assertEqual(37, s.state.players["D"].life)
        self.finish(s, private)

    def test_split_damage_requires_red_and_allows_self_without_creatures(self):
        self.use_selected_catalog()
        for index, mana in enumerate(({"C": 4}, {"R": 1, "C": 2}, {"R": 1, "C": 3})):
            with self.subTest(mana=mana):
                s = self.session(813332 + index)
                source = self.add(s.engine, "Radiating Lightning", zone="hand")
                other = self.add(s.engine, "Grizzly Bears", seat="B")
                scenario.prepare_checkpoint(self, s, source, mana=mana)
                if index < 2:
                    self.reject(s, "A", {"action_id": "cast:" + source.ref, "targets": ["A"], "pay": "auto"})
                    self.assertEqual("hand", s.state.cards[source.object_id].zone)
                    continue
                self.cast(s, "A", source, targets=["A"])
                self.assertIsNone(self.resolve(s))
                self.assertEqual(37, s.state.players["A"].life)
                self.assertEqual(0, s.state.cards[other.object_id].marked_damage)
                self.replay(s, load=True)

    def test_split_damage_player_gains_hexproof_in_response(self):
        self.use_selected_catalog()
        s = self.session(813331)
        source = self.add(s.engine, "Radiating Lightning", zone="hand")
        victim = self.add(s.engine, "Grizzly Bears", seat="B")
        self.add(s.engine, "Vedalken Orrery", seat="B")
        shield = self.add(s.engine, "Witchbane Orb", seat="B", zone="hand")
        for index in range(4):
            self.add(s.engine, "Plains", seat="B", ref=f"shield-plains-{index}")
        scenario.prepare_checkpoint(self, s, source, mana={"R": 1, "C": 3})
        self.cast(s, "A", source, targets=["B"])
        self.cast(s, "B", shield)
        self.resolve_top(s)
        self.assertEqual("battlefield", s.state.cards[shield.object_id].zone)
        s = self.replay(s, load=True)
        self.assertIsNone(self.resolve(s))
        self.assertEqual("graveyard", s.state.cards[source.object_id].zone)
        self.assertEqual(40, s.state.players["B"].life)
        self.assertEqual(0, s.state.cards[victim.object_id].marked_damage)
        self.assertFalse(any(e.code == "damage.dealt" for e in s.state.events))
        self.replay(s, load=True)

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
        scenario.prepare_checkpoint(self, s, source, mana={"B": 1, "R": 1, "G": 1, "C": 1})
        self.priority(s, "A")
        command = {"action_id": self.action(s, "A", source)["id"], "x": x, "targets": [target], "pay": "auto"}
        self.reject(s, "B", command)
        for bad in ({"targets": []}, {"targets": [victim.ref]}, {"targets": [target, other.ref]}, {"x": 2}):
            self.reject(s, "A", {**command, **bad})
        result = scenario.accepted_action(self, s.act, "pilot:A", command)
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
        from quorune import fixed_damage_set

        resolve_batch = fixed_damage_set.resolve_damage_batch
        observed = []

        def fault(host, *args, **kwargs):
            resolve_batch(host, *args, **kwargs)
            observed.append((host.state.players["B"].life, host.state.cards[victim].marked_damage))
            raise GameRuleError("Injected controlled creature damage fault")

        with patch.object(fixed_damage_set, "resolve_damage_batch", side_effect=fault):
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
