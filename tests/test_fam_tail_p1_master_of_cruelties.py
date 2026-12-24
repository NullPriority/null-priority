"""Complete P1 Master of Cruelties: unblocked player life total -> 1, assigns no combat damage."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.effect_runtime.damage_life_and_turns import _apply_suppress_source_combat_damage
from quorune.errors import GameRuleError
from quorune.model import CombatState
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.unblocked_attacker_model import CURRENT_UNBLOCKED_ATTACKER_EVENT_VERSION, UnblockedAttackerOccurrence
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


class FamTailP1MasterOfCrueltiesTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-tail-p1-master-of-cruelties.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-tail-p1-master-of-cruelties.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "fam-tail-p1-master-of-cruelties fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 10), DeckEntry("Swamp", 10), DeckEntry("Mountain", 10)],
            [commander],
        )

    tearDownClass = native_database_teardown()

    def _demoted_registry(self, capability_id):
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for entry in raw["capabilities"]:
            if entry["id"] == capability_id:
                entry["status"] = "implemented"
        demoted = CapabilityRegistry(raw)
        demoted.mark_evidence_verified(self.registry.evidence_fingerprint)
        return demoted

    def _advance_to_combat_attackers(self, game):
        for _ in range(40):
            dec = game.state.pending_decision
            if dec is not None and dec.kind == "combat.attackers":
                return
            if dec is None:
                game.engine.pump()
                continue
            res = scenario.accepted_action(self, game.act, f"pilot:{dec.actors[0]}", {"action_id": "pass"})
        self.fail("Did not reach combat.attackers")

    def _attack_with(self, game, attacker, target):
        self._advance_to_combat_attackers(game)
        res = game.act("pilot:A", {"action_id": "attack", "attackers": {attacker.ref: target}})
        self.assertTrue(res.ok, res.summary)

    def _pass_until_postcombat(self, game):
        for _ in range(80):
            if game.state.phase == "postcombat_main":
                return
            dec = game.state.pending_decision
            if dec is None:
                game.engine.pump()
                continue
            if dec.kind == "combat.blockers":
                res = game.act(f"pilot:{dec.actors[0]}", {"action_id": "block", "blocks": {}})
                if not res.ok:
                    res = game.act(f"pilot:{dec.actors[0]}", {"action_id": "pass"})
                self.assertTrue(res.ok, res.summary)
                continue
            res = scenario.accepted_action(self, game.act, f"pilot:{dec.actors[0]}", {"action_id": "pass"})
        self.fail(f"Did not reach postcombat_main (stuck at {game.state.phase}/{game.state.step})")

    def test_fam_tail_p1_master_of_cruelties_exact_trusted_and_fail_closed(self):
        rec = self.db.lookup("Master of Cruelties", fuzzy=False)
        ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        progs = generated_programs(
            self.db, rec, capability_registry=self.registry,
            capability_profile="commander_review", trust_level="trusted",
        )
        self.assertEqual(3, len(progs))
        self.assertTrue(all(p.trust_level == "trusted" for p in progs))
        for prog in progs:
            bound = bind_semantic_program_runtime(prog, capability_registry=self.registry, profile="commander_review")
            self.assertEqual([], bound["blockers"], prog.ability_id)

        for cap in (
            "trigger.event.unblocked_attacker",
            "life.change.set_total",
            "combat.damage.participation.strike_steps",
            "combat.declaration.typed_components",
        ):
            demoted = self._demoted_registry(cap)
            self.assertNotEqual(
                "exact",
                compile_oracle_card(rec, capability_registry=demoted, capability_profile="commander_review").status,
                cap,
            )

    def test_fam_tail_p1_master_of_cruelties_live_unblocked_sets_life_1_no_damage_and_replays(self):
        game = self.session(71300901)
        game.state.config.semantic_policy = "trusted_only"
        game.state.unblocked_attacker_event_version = CURRENT_UNBLOCKED_ATTACKER_EVENT_VERSION
        master = self.add(game.engine, "Master of Cruelties", seat="A", ref="master")
        self.assert_closed(game, master)
        game.state.players["B"].life = 40
        master.entered_battlefield_turn_sequence = -1
        master.acquired_control_turn_count = -1
        master.tapped = False
        scenario.prepare_checkpoint(self, game, actor="A", active="A")

        self._attack_with(game, master, "B")
        self._pass_until_postcombat(game)
        self.assertEqual(1, game.state.players["B"].life)
        self.assertEqual([], game.state.combat.no_combat_damage_attackers)
        self.replay(game, load=True)

    def test_fam_tail_p1_master_of_cruelties_blocked_and_planeswalker_do_not_trigger(self):
        # Blocked attack: trigger does NOT fire, blocker dies to first strike + deathtouch, B stays at 40.
        game = self.session(71300902)
        game.state.config.semantic_policy = "trusted_only"
        game.state.unblocked_attacker_event_version = CURRENT_UNBLOCKED_ATTACKER_EVENT_VERSION
        master = self.add(game.engine, "Master of Cruelties", seat="A", ref="master")
        blocker = self.add(game.engine, "Isamaru, Hound of Konda", seat="B", ref="blocker")
        game.state.players["B"].life = 40
        master.entered_battlefield_turn_sequence = -1
        master.acquired_control_turn_count = -1
        master.tapped = False
        blocker.tapped = False
        self.prepare(game, actor="A", active="A")
        self._attack_with(game, master, "B")
        for _ in range(40):
            dec = game.state.pending_decision
            if dec is not None and dec.kind == "combat.blockers":
                break
            if dec is None:
                game.engine.pump()
                continue
            self.assertTrue(game.act(f"pilot:{dec.actors[0]}", {"action_id": "pass"}).ok)
        prompt = game.state.pending_decision
        self.assertIsNotNone(prompt)
        self.assertEqual("combat.blockers", prompt.kind)
        res = game.act("pilot:B", {"action_id": "block", "blocks": {blocker.ref: master.ref}})
        self.assertTrue(res.ok, res.summary)
        self._pass_until_postcombat(game)
        self.assertEqual(40, game.state.players["B"].life)
        self.assertEqual("graveyard", game.state.cards[blocker.object_id].zone)

        # Unblocked attack against planeswalker: target_is_player is False, trigger does NOT fire, B stays at 40.
        game2 = self.session(71300903)
        game2.state.config.semantic_policy = "trusted_only"
        game2.state.unblocked_attacker_event_version = CURRENT_UNBLOCKED_ATTACKER_EVENT_VERSION
        master2 = self.add(game2.engine, "Master of Cruelties", seat="A", ref="master2")
        jace = self.add(game2.engine, "Jace Beleren", seat="B", ref="jace")
        game2.state.cards[jace.object_id].counters["loyalty"] = 3
        game2.state.players["B"].life = 40
        master2.entered_battlefield_turn_sequence = -1
        master2.acquired_control_turn_count = -1
        master2.tapped = False
        self.prepare(game2, actor="A", active="A")
        self._attack_with(game2, master2, jace.ref)
        self._pass_until_postcombat(game2)
        self.assertEqual(40, game2.state.players["B"].life)
        self.assertEqual(2, game2.state.cards[jace.object_id].counters.get("loyalty", 0))

    def test_fam_tail_p1_master_of_cruelties_negative_guards(self):
        for bad in (["b", "a"], ["a", "a"], [""], "a"):
            with self.assertRaises(ValueError):
                CombatState(no_combat_damage_attackers=bad)
        with self.assertRaises(ValueError):
            UnblockedAttackerOccurrence("m", "oid", "lid", "A", "B", target_is_player="yes")
        occ = UnblockedAttackerOccurrence("m", "oid", "lid", "A", "B", target_is_player=False)
        self.assertIs(False, occ.semantic_context()["attack_target_is_player"])

        game = self.session(71300904)
        master = self.add(game.engine, "Master of Cruelties", seat="A", ref="master")
        with self.assertRaises(GameRuleError):
            _apply_suppress_source_combat_damage(
                game.engine,
                {"op": "suppress_source_combat_damage", "schema_version": 1},
                actor="A", operation="suppress_source_combat_damage", reason="test",
            )
        # Blinked / mismatched logical_object_id is safely ignored (no suppression).
        _apply_suppress_source_combat_damage(
            game.engine,
            {
                "op": "suppress_source_combat_damage", "schema_version": 1,
                "_runtime_source": {
                    "stack_ref": "S1", "object_id": master.object_id,
                    "logical_object_id": "stale-incarnation", "card_ref": master.ref,
                },
            },
            actor="A", operation="suppress_source_combat_damage", reason="test",
        )
        self.assertEqual([], game.state.combat.no_combat_damage_attackers)
