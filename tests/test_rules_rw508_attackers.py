from __future__ import annotations

import scenario_protocol_fixture as scenario
"""Focused RW-508 tests for CR 508.1c/d attacker declaration fixes."""

import tempfile
import unittest
from pathlib import Path

from common import keep_all, load_assets, make_session
from declaration_support import compiled_declaration_fragments
from quorune.ability_fragments import ability_fragment_to_dict
from quorune.aura import SimpleEnchantSpec
from quorune.bound_declaration_model import BoundStaticDeclarationRulesSpec
from quorune.combat_constraints import DeclarationProblem, DeclarationRestriction
from quorune.declaration_restrictions import parse_declaration_restriction_line
from quorune.engine import TURN_STEPS
from quorune.model import CombatState
from quorune.object_predicate import ObjectQuerySpec
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.wars_toll_attack_rule import ConditionalAllOrNothingAttackGroup
from native_database_fixture import native_database_teardown


class RulesRW508AttackersTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _combat_session(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.phase_index = TURN_STEPS.index(("combat", "declare_attackers"))
        engine.state.combat = CombatState()
        session.commands.clear()
        session.decisions.clear()
        return session

    @staticmethod
    def _creature(
        engine,
        seat: str,
        name: str,
        *,
        oracle_text: str = "",
        keywords: tuple[str, ...] = (),
        type_line: str = "Token Creature — Test",
    ):
        ref = engine.create_token(
            seat,
            name=name,
            characteristics={
                "type_line": type_line,
                "oracle_text": oracle_text,
                "ability_fragments": compiled_declaration_fragments(name, oracle_text),
                "power": "2",
                "toughness": "2",
            },
            temporary_keywords=keywords,
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    def _assert_replay(self, session):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rw508"
            session.save(path)
            replay = replay_record(path, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(authoritative_state_hash(session.state), replay["final_state_hash"])

    def test_rw508_1c_only_attack_alone_scopes_trigger_variable_and_allows_other_pair(self):
        session = self._combat_session(50800101, players=2)
        engine = session.engine
        lone = self._creature(
            engine,
            "A",
            "Lone Attacker",
            oracle_text="This creature can only attack alone.",
            keywords=("Haste",),
        )
        bear_a = self._creature(engine, "A", "Bear One", keywords=("Haste",))
        bear_b = self._creature(engine, "A", "Bear Two", keywords=("Haste",))
        engine._issue_attackers()
        session.initial_checkpoint = checkpoint_envelope(session.state)
        before = authoritative_state_hash(session.state)

        restrictions = engine.state.pending_decision.payload_by_actor["A"][
            "declaration_constraints"
        ]["restrictions"]
        max_restrictions = [
            item for item in restrictions if item["kind"] == "maximum_total_selections"
        ]
        self.assertEqual(1, len(max_restrictions))
        self.assertEqual(1, max_restrictions[0]["count"])
        self.assertEqual(lone.ref, max_restrictions[0]["trigger_variable"])

        # Negative: lone attacker cannot attack alongside another creature.
        rejected = session.act("pilot:A", {"a": "attack", "atk": {lone.ref: "B", bear_a.ref: "B"}})
        self.assertFalse(rejected.ok, rejected.summary)
        self.assertEqual(before, authoritative_state_hash(session.state))

        # Positive: two other creatures may attack together while lone attacker stays home.
        pair = session.act("pilot:A", {"a": "attack", "atk": {bear_a.ref: "B", bear_b.ref: "B"}})
        self.assertTrue(pair.ok, pair.summary)
        self.assertEqual({bear_a.object_id, bear_b.object_id}, set(session.state.combat.attackers))
        self._assert_replay(session)

    def test_rw508_1c_only_attack_alone_bound_aura_allows_other_pair(self):
        session = self._combat_session(50800102, players=2)
        engine = session.engine
        enchanted = self._creature(engine, "A", "Enchanted Grizzly", keywords=("Haste",))
        bear_a = self._creature(engine, "A", "Bear One", keywords=("Haste",))
        bear_b = self._creature(engine, "A", "Bear Two", keywords=("Haste",))
        parsed = parse_declaration_restriction_line("This creature can only attack alone.")
        self.assertTrue(parsed.exact and parsed.template is not None)
        bound = BoundStaticDeclarationRulesSpec(
            scope="attached",
            query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
            rules=(parsed.template,),
        )
        engine.create_token(
            "A",
            name="Solo Aura",
            characteristics={
                "type_line": "Token Enchantment — Aura",
                "oracle_text": "Enchant creature\nEnchanted creature can only attack alone.",
                "ability_fragments": [
                    ability_fragment_to_dict(SimpleEnchantSpec("creature")),
                    ability_fragment_to_dict(bound),
                ],
            },
            aura_target_ref=enchanted.ref,
        )
        engine._issue_attackers()
        session.initial_checkpoint = checkpoint_envelope(session.state)
        before = authoritative_state_hash(session.state)

        rejected = scenario.rejected_action(self, session.act,
            "pilot:A", {"a": "attack", "atk": {enchanted.ref: "B", bear_a.ref: "B"}}
        )
        self.assertEqual(before, authoritative_state_hash(session.state))

        pair = session.act("pilot:A", {"a": "attack", "atk": {bear_a.ref: "B", bear_b.ref: "B"}})
        self.assertTrue(pair.ok, pair.summary)
        self.assertEqual({bear_a.object_id, bear_b.object_id}, set(session.state.combat.attackers))
        self._assert_replay(session)

    def test_rw508_1c_attack_alone_unless_public_state_condition_respected(self):
        oracle_text = "This creature can't attack alone unless you control an artifact."

        # Condition false: solo attack is illegal, paired attack is legal.
        s_false = self._combat_session(50800103, players=2)
        e_false = s_false.engine
        shy = self._creature(e_false, "A", "Reluctant One", oracle_text=oracle_text, keywords=("Haste",))
        ally = self._creature(e_false, "A", "Ally", keywords=("Haste",))
        e_false._issue_attackers()
        s_false.initial_checkpoint = checkpoint_envelope(s_false.state)
        before = authoritative_state_hash(s_false.state)
        self.assertFalse(s_false.act("pilot:A", {"a": "attack", "atk": {shy.ref: "B"}}).ok)
        self.assertEqual(before, authoritative_state_hash(s_false.state))
        self.assertTrue(s_false.act("pilot:A", {"a": "attack", "atk": {shy.ref: "B", ally.ref: "B"}}).ok)
        self._assert_replay(s_false)

        # Condition true: solo attack is allowed and replays identically.
        s_true = self._combat_session(50800104, players=2)
        e_true = s_true.engine
        shy_ok = self._creature(e_true, "A", "Emboldened One", oracle_text=oracle_text, keywords=("Haste",))
        e_true.create_token(
            "A",
            name="Relic",
            characteristics={"type_line": "Token Artifact", "oracle_text": ""},
        )
        e_true._issue_attackers()
        s_true.initial_checkpoint = checkpoint_envelope(s_true.state)
        solo = scenario.accepted_action(self, s_true.act, "pilot:A", {"a": "attack", "atk": {shy_ok.ref: "B"}})
        self.assertEqual({shy_ok.object_id}, set(s_true.state.combat.attackers))
        self._assert_replay(s_true)

    def test_rw508_1d_only_attack_alone_does_not_cap_other_required_attackers(self):
        session = self._combat_session(50800105, players=2)
        engine = session.engine
        lone = self._creature(
            engine,
            "A",
            "Lone Attacker",
            oracle_text="This creature can only attack alone.",
            keywords=("Haste",),
        )
        eager_a = self._creature(
            engine,
            "A",
            "Eager One",
            oracle_text="This creature attacks each combat if able.",
            keywords=("Haste",),
        )
        eager_b = self._creature(
            engine,
            "A",
            "Eager Two",
            oracle_text="This creature attacks each combat if able.",
            keywords=("Haste",),
        )
        engine._issue_attackers()
        session.initial_checkpoint = checkpoint_envelope(session.state)
        before = authoritative_state_hash(session.state)

        constraints = engine.state.pending_decision.payload_by_actor["A"]["declaration_constraints"]
        self.assertEqual(2, constraints["maximum_requirements"])

        for illegal in ({}, {lone.ref: "B"}, {eager_a.ref: "B"}):
            with self.subTest(illegal=illegal):
                res = scenario.rejected_action(self, session.act, "pilot:A", {"a": "attack", "atk": illegal})
                self.assertEqual(before, authoritative_state_hash(session.state))

        both = session.act("pilot:A", {"a": "attack", "atk": {eager_a.ref: "B", eager_b.ref: "B"}})
        self.assertTrue(both.ok, both.summary)
        self.assertEqual({eager_a.object_id, eager_b.object_id}, set(session.state.combat.attackers))
        self._assert_replay(session)

    def test_rw508_1d_only_attack_alone_with_wars_toll_extension_semantics(self):
        problem = DeclarationProblem(
            domains={"c1": ("A",), "c2": ("A",), "c3": ("A",)},
            restrictions=(
                DeclarationRestriction(
                    restriction_id="c3:only-alone",
                    kind="maximum_total_selections",
                    count=1,
                    trigger_variable="c3",
                ),
            ),
            conditional_attack_groups=(
                ConditionalAllOrNothingAttackGroup(
                    group_id="wt:B",
                    source_logical_object_id="wt-src",
                    source_controller="A",
                    attacking_player="B",
                    variables=("c1", "c2", "c3"),
                ),
            ),
        )
        # c1 alone is illegal because c2 can legally join c1 without c3.
        self.assertFalse(problem.evaluate({"c1": "A"}).legal)
        # c1 + c2 is legal because c3 cannot join them.
        self.assertTrue(problem.evaluate({"c1": "A", "c2": "A"}).legal)
        # c3 alone is legal because neither c1 nor c2 can join c3.
        self.assertTrue(problem.evaluate({"c3": "A"}).legal)
        # Empty attack is legal under War's Toll.
        self.assertTrue(problem.evaluate({}).legal)
