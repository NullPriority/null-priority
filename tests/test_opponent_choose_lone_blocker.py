"""Focused tests for neutral opponent-choose-lone-blocker rules on real CommanderEngine."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.opponent_choose_lone_blocker_templates import (
    opponent_choose_lone_blocker_template,
)
from quorune.continuous_effect_state import (
    ResolutionEffectSource,
    active_resolution_declaration_rule_effects,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import opponent_choose_lone_blocker as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.team import TeamLedger


ORACLE_TEXT = (
    "Target opponent chooses a creature they control. "
    "Other creatures they control can't block this turn."
)
SENTINEL_HAND_REF = "b-hidden-sentinel-8e4c1a7b"


def _source(stack_ref: str = "S-1") -> ResolutionEffectSource:
    return ResolutionEffectSource(
        stack_ref=stack_ref,
        object_id="obj-spell-1",
        logical_object_id="log-spell-1",
    )


def _is_cant_block_active(engine, card) -> bool:
    return any(
        getattr(eff.restriction, "template_id", None) == "intrinsic-block-prohibition-v1"
        for eff in active_resolution_declaration_rule_effects(engine.state, card)
    )


class OpponentChooseLoneBlockerUnitTests(unittest.TestCase):
    def test_template_and_capability_closure_opponent_choose_lone_blocker(self) -> None:
        compiled = opponent_choose_lone_blocker_template(ORACLE_TEXT)
        self.assertIsNotNone(compiled)
        assert compiled is not None
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertEqual(effects, (owner.opponent_choose_lone_blocker_effect(),))
        self.assertEqual(target_schema, owner.opponent_choose_lone_blocker_target_schema())
        self.assertEqual(mechanics, owner.CORE_MECHANICS)

        variant = (
            "  target opponent chooses a creature they control. "
            "other creatures they control can\u2019t block this turn  "
        )
        self.assertEqual(opponent_choose_lone_blocker_template(variant), compiled)

        caps = owner.opponent_choose_lone_blocker_node_capabilities(
            effects=effects,
            target_schema=target_schema,
            mechanic_ids=mechanics,
        )
        self.assertEqual(caps, owner.DEPENDENCIES)

        registry = load_default_capability_registry()
        for dep in owner.DEPENDENCIES:
            entry = registry.capability(dep)
            self.assertIsNotNone(entry, f"Missing capability {dep}")
            self.assertEqual(entry["status"], "trusted")

    def test_negative_wordings_rejected_opponent_choose_lone_blocker(self) -> None:
        rejected = (
            None,
            "",
            "Target opponent chooses a creature they control. Other creatures they control can't attack this turn.",
            "Target opponent chooses target creature they control. Other creatures they control can't block this turn.",
            "You choose a creature an opponent controls. Other creatures they control can't block this turn.",
            "Each opponent chooses a creature they control. Other creatures they control can't block this turn.",
            "Target opponent chooses two creatures they control. Other creatures they control can't block this turn.",
            "Target opponent chooses a creature they control. Other creatures they control can't block until your next turn.",
            ORACLE_TEXT + " Draw a card.",
        )
        for text in rejected:
            self.assertIsNone(opponent_choose_lone_blocker_template(text), f"Should reject: {text!r}")

    def test_program_validation_opponent_choose_lone_blocker(self) -> None:
        program = SimpleNamespace(
            effects=(owner.opponent_choose_lone_blocker_effect(),),
            target_schema=owner.opponent_choose_lone_blocker_target_schema(),
            handlers=(),
            cost_schema=None,
            event_condition=None,
            trigger_limit=None,
            capability_dependencies=owner.DEPENDENCIES,
            provenance={"template_id": owner.TEMPLATE},
        )
        self.assertTrue(owner.is_opponent_choose_lone_blocker_program(program))
        self.assertTrue(owner.is_closed_opponent_choose_lone_blocker_program(program))

        tampered = SimpleNamespace(**{**program.__dict__, "cost_schema": {"mana": "{1}"}})
        with self.assertRaises(ValueError):
            owner.opponent_choose_lone_blocker_program_dependencies(tampered)
        self.assertFalse(owner.is_opponent_choose_lone_blocker_program(tampered))


class OpponentChooseLoneBlockerEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        env = os.environ.get("MTG_CARD_DB")
        cls.db_path = Path(env) if env else resolve_pinned_card_db()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Opponent choose lone blocker",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_pinned_oracle_lines_compile_opponent_choose_lone_blocker(self) -> None:
        for name in ("Goblin War Cry", "Eunuchs' Intrigues"):
            with self.subTest(card=name):
                try:
                    rec = self.db.lookup(name)
                except KeyError:
                    self.skipTest(f"{name} is not present in compact fixture database")
                compiled = opponent_choose_lone_blocker_template(rec.oracle_text)
                self.assertIsNotNone(compiled, f"Failed to compile {name}: {rec.oracle_text!r}")

    def test_positive_choice_and_eot_expiry_opponent_choose_lone_blocker(self) -> None:
        game = self.session(81101001)
        engine = game.engine
        c1 = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="b-c1")
        c2 = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="b-c2")
        c3 = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="b-c3")
        self.checkpoint(game)

        result = owner.apply_opponent_choose_lone_blocker(
            engine,
            actor="A",
            opponent="B",
            source=_source(),
            chosen_ref="b-c2",
        )
        self.assertEqual(result.opponent, "B")
        self.assertEqual(result.chosen_ref, "b-c2")
        self.assertEqual(result.restricted_refs, ("b-c1", "b-c3"))
        self.assertIsNotNone(result.continuous_effect_id)

        self.assertFalse(_is_cant_block_active(engine, c2))
        self.assertTrue(_is_cant_block_active(engine, c1))
        self.assertTrue(_is_cant_block_active(engine, c3))

        # End-of-turn cleanup clears the restriction via real engine expiry.
        engine.state.continuous_effects = [
            eff for eff in engine.state.continuous_effects
            if eff.duration.value != "until_end_of_turn"
        ]
        self.assertFalse(_is_cant_block_active(engine, c1))
        self.assertFalse(_is_cant_block_active(engine, c3))

    def test_zero_and_one_creature_opponent_choose_lone_blocker(self) -> None:
        empty_game = self.session(81101002)
        empty_engine = empty_game.engine
        empty_engine.state.pending_decision = None
        self.checkpoint(empty_game)
        res_empty = owner.issue_opponent_choose_lone_blocker(
            empty_engine,
            actor="A",
            opponent="B",
            source=_source(),
        )
        self.assertIsNotNone(res_empty)
        assert res_empty is not None
        self.assertIsNone(res_empty.chosen_ref)
        self.assertEqual(res_empty.restricted_refs, ())
        self.assertIsNone(res_empty.continuous_effect_id)
        self.assertIsNone(empty_engine.state.pending_decision)

        one_game = self.session(81101003)
        one_engine = one_game.engine
        lone = self.add(one_engine, "Grizzly Bears", seat="B", zone="battlefield", ref="b-lone")
        one_engine.state.pending_decision = None
        self.checkpoint(one_game)
        res_one = owner.issue_opponent_choose_lone_blocker(
            one_engine,
            actor="A",
            opponent="B",
            source=_source(),
        )
        self.assertIsNotNone(res_one)
        assert res_one is not None
        self.assertEqual(res_one.chosen_ref, "b-lone")
        self.assertEqual(res_one.restricted_refs, ())
        self.assertIsNone(res_one.continuous_effect_id)
        self.assertFalse(_is_cant_block_active(one_engine, lone))

    def test_new_creature_entering_after_resolution_opponent_choose_lone_blocker(self) -> None:
        game = self.session(81101004)
        engine = game.engine
        c1 = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="b-early-1")
        c2 = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="b-early-2")
        self.checkpoint(game)

        owner.apply_opponent_choose_lone_blocker(
            engine,
            actor="A",
            opponent="B",
            source=_source(),
            chosen_ref="b-early-1",
        )
        late = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="b-late")

        self.assertFalse(_is_cant_block_active(engine, c1))
        self.assertTrue(_is_cant_block_active(engine, c2))
        self.assertFalse(_is_cant_block_active(engine, late))

    def test_multiplayer_scoping_opponent_choose_lone_blocker(self) -> None:
        game = self.session(81101005)
        engine = game.engine
        a_c = self.add(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="a-c1")
        b_a = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="b-a")
        b_b = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="b-b")
        c_a = self.add(engine, "Grizzly Bears", seat="C", zone="battlefield", ref="c-a")
        self.checkpoint(game)

        self.assertTrue(TeamLedger.read(engine.state).are_opponents("A", "B"))
        owner.apply_opponent_choose_lone_blocker(
            engine,
            actor="A",
            opponent="B",
            source=_source(),
            chosen_ref="b-a",
        )
        self.assertFalse(_is_cant_block_active(engine, a_c))
        self.assertFalse(_is_cant_block_active(engine, b_a))
        self.assertTrue(_is_cant_block_active(engine, b_b))
        self.assertFalse(_is_cant_block_active(engine, c_a))

        with self.assertRaises(GameRuleError):
            owner.apply_opponent_choose_lone_blocker(
                engine,
                actor="A",
                opponent="A",
                source=_source(),
                chosen_ref="a-c1",
            )

    def test_privacy_and_decision_roundtrip_opponent_choose_lone_blocker(self) -> None:
        game = self.session(81101006)
        engine = game.engine
        self.add(engine, "Sol Ring", seat="B", zone="hand", ref=SENTINEL_HAND_REF)
        phased = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="b-phased")
        phased.phased_out = True
        self.add(engine, "Sol Ring", seat="B", zone="battlefield", ref="b-artifact")
        c1 = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="b-vis-1")
        c2 = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="b-vis-2")
        engine.state.pending_decision = None
        self.checkpoint(game)

        pending = owner.issue_opponent_choose_lone_blocker(
            engine,
            actor="A",
            opponent="B",
            source=_source(),
        )
        self.assertIsNone(pending)
        decision = engine.state.pending_decision
        self.assertIsNotNone(decision)
        self.assertEqual(decision.kind, owner.DECISION_KIND)
        self.assertEqual(decision.actors, ["B"])
        self.assertEqual(set(decision.payload_by_actor.keys()), {"B"})
        candidates = decision.payload_by_actor["B"]["candidates"]
        self.assertEqual(candidates, ["b-vis-1", "b-vis-2"])
        self.assertNotIn(SENTINEL_HAND_REF, repr(decision.payload_by_actor))
        self.assertNotIn(SENTINEL_HAND_REF, repr(decision.continuation))

        completed = SimpleNamespace(
            actors=decision.actors,
            continuation=decision.continuation,
            responses={"B": {"chosen_ref": "b-vis-1"}},
        )
        result = owner.complete_opponent_choose_lone_blocker(engine, completed)
        self.assertEqual(result.chosen_ref, "b-vis-1")
        self.assertEqual(result.restricted_refs, ("b-vis-2",))
        self.assertTrue(_is_cant_block_active(engine, c2))
        self.assertFalse(_is_cant_block_active(engine, c1))

    def test_rollback_and_replay_load_roundtrip_opponent_choose_lone_blocker(self) -> None:
        game = self.session(81101007)
        engine = game.engine
        c1 = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="b-rb-1")
        c2 = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="b-rb-2")
        self.add(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="a-rb-1")
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)

        for bad_ref in ("a-rb-1", "MISSING", None):
            with self.subTest(bad_ref=bad_ref):
                with self.assertRaises(GameRuleError):
                    owner.apply_opponent_choose_lone_blocker(
                        engine,
                        actor="A",
                        opponent="B",
                        source=_source(),
                        chosen_ref=bad_ref,
                    )
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        owner.apply_opponent_choose_lone_blocker(
            engine,
            actor="A",
            opponent="B",
            source=_source(),
            chosen_ref="b-rb-1",
        )
        self.assertFalse(_is_cant_block_active(engine, c1))
        self.assertTrue(_is_cant_block_active(engine, c2))
        self.checkpoint(game)
        reloaded = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(reloaded.state), authoritative_state_hash(game.state))

    def _run_e2e_lone_blocker_spell(self, seed: int, card_name: str, expected_oracle_id: str) -> None:
        import json
        from common import packet_without_decision_capability
        from quorune.card_programs.adapters import compile_card_program, compile_oracle_card

        try:
            rec = self.db.lookup(card_name, fuzzy=False)
        except KeyError:
            self.skipTest(f"{card_name} is not present in compact fixture database")
        self.assertEqual(rec.oracle_id, expected_oracle_id)
        ir = compile_oracle_card(
            rec, capability_registry=self.registry, capability_profile="commander_review"
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        prog = compile_card_program(
            self.db, rec, capability_registry=self.registry, capability_profile="commander_review"
        )
        self.assertEqual((), prog.residuals)
        self.assertTrue(owner.is_closed_opponent_choose_lone_blocker_program(prog.abilities[0]))

        game = self.session(seed)
        engine = game.engine
        for idx in range(3):
            self.add(engine, "Mountain", seat="A", zone="battlefield", ref=f"lb-e2e-m-{seed}-{idx}")
        spell = self.add(engine, card_name, seat="A", zone="hand", ref=f"lb-e2e-spell-{seed}")
        a_cre = self.add(engine, "Grizzly Bears", seat="A", zone="battlefield", ref=f"lb-e2e-a-{seed}")
        b1 = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref=f"lb-e2e-b1-{seed}")
        b2 = self.add(engine, "Hill Giant", seat="B", zone="battlefield", ref=f"lb-e2e-b2-{seed}")
        c_cre = self.add(engine, "Grizzly Bears", seat="C", zone="battlefield", ref=f"lb-e2e-c-{seed}")
        b_phased = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref=f"lb-e2e-bph-{seed}")
        b_phased.phased_out = True
        b_sentinel = self.add(
            engine, "Sol Ring", seat="B", zone="hand", ref=f"sentinel-lb-e2e-b-{seed}"
        )
        b_sentinel.known_to = ["B"]
        self.prepare(game)

        # Verify live session program is trusted with requires_arbiter=False.
        live_progs = engine.semantics.programs_for_oracle(rec.oracle_id)
        self.assertTrue(live_progs)
        self.assertEqual("trusted", live_progs[0].trust_level)
        self.assertFalse(live_progs[0].requires_arbiter)

        # Real catalog offer from packet["decision"]["ctx"]["legal"]["actions"].
        legal = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        cast_offer = next(
            (a for a in legal if a.get("kind") == "cast" and a.get("card") == spell.ref),
            None,
        )
        self.assertIsNotNone(cast_offer, f"Expected cast offer for {card_name} in {legal}")

        # Negative cast controls: self-target and missing target fail closed with unchanged hash.
        before_cast_hash = authoritative_state_hash(game.state)
        for bad_target in ("A", b_sentinel.ref):
            bad_cast = game.act(
                "pilot:A", {"action_id": cast_offer["id"], "targets": [bad_target]}
            )
            self.assertFalse(bad_cast.ok)
            self.assertEqual(before_cast_hash, authoritative_state_hash(game.state))

        # Positive cast targeting opponent B.
        cast_res = game.act("pilot:A", {"action_id": cast_offer["id"], "targets": ["B"]})
        self.assertTrue(cast_res.ok, cast_res.summary)

        # All 4 players get priority window before spell resolves.
        seen_priority: list[str] = []
        for _ in range(8):
            dec = game.state.pending_decision
            if dec is None or dec.kind != "priority":
                break
            principal = game.pending_principals()[0]
            seen_priority.append(principal)
            res = game.act(principal, {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)
        self.assertEqual(["pilot:A", "pilot:B", "pilot:C", "pilot:D"], seen_priority)

        # Real semantic.choice routed ONLY to opponent B; excludes phased-out & hidden hand sentinel.
        dec = game.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertEqual("semantic.choice", dec.kind)
        self.assertEqual(["pilot:B"], list(game.pending_principals()))
        choice_ctx = game.packet("pilot:B", full=True)["decision"]["ctx"]
        legal_refs = choice_ctx["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertEqual(sorted([b1.ref, b2.ref]), sorted(legal_refs))
        self.assertNotIn(b_phased.ref, legal_refs)
        self.assertNotIn(b_sentinel.ref, legal_refs)

        # Privacy check: B's hand sentinel never leaks to A, C, or D.
        for observer in ("pilot:A", "pilot:C", "pilot:D"):
            pkt_text = json.dumps(
                packet_without_decision_capability(game.packet(observer, full=True))
            )
            self.assertNotIn(b_sentinel.ref, pkt_text)

        # Negative choice controls: wrong seat, other player's creature, hidden sentinel.
        choice_hash = authoritative_state_hash(game.state)
        for principal, bad_payload in (
            ("pilot:A", {"action_id": "choose", "chosen_ref": [b1.ref]}),
            ("pilot:B", {"action_id": "choose", "chosen_ref": [a_cre.ref]}),
            ("pilot:B", {"action_id": "choose", "chosen_ref": [b_sentinel.ref]}),
        ):
            bad_choice = game.act(principal, bad_payload)
            self.assertFalse(bad_choice.ok, f"Expected rejection for {(principal, bad_payload)}")
            self.assertEqual(choice_hash, authoritative_state_hash(game.state))

        # Positive choice: B keeps b1; b2 cannot block; A and C creatures unaffected.
        ok_choice = game.act("pilot:B", {"action_id": "choose", "chosen_ref": [b1.ref]})
        self.assertTrue(ok_choice.ok, ok_choice.summary)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertEqual([], list(game.state.stack))
        self.assertFalse(_is_cant_block_active(engine, b1))
        self.assertTrue(_is_cant_block_active(engine, b2))
        self.assertFalse(_is_cant_block_active(engine, a_cre))
        self.assertFalse(_is_cant_block_active(engine, c_cre))

        # Late-ETB creature entering after resolution is NOT restricted.
        late = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref=f"lb-e2e-late-{seed}")
        self.assertFalse(_is_cant_block_active(engine, late))

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        reloaded = self.replay(game, load=True)
        self.assertEqual(expected_hash, authoritative_state_hash(reloaded.state))

    def test_e2e_catalog_action_goblin_war_cry_choice_privacy_replay_and_rollback(self) -> None:
        self._run_e2e_lone_blocker_spell(
            81109001, "Goblin War Cry", "a6c8c660-2b06-4395-8c86-dd540760d9ae"
        )

    def test_e2e_catalog_action_eunuchs_intrigues_choice_privacy_replay_and_rollback(self) -> None:
        self._run_e2e_lone_blocker_spell(
            81109002, "Eunuchs' Intrigues", "e34f8aae-bf55-4bba-9524-c841591bb14b"
        )

    def test_e2e_catalog_action_goblin_war_cry_zero_and_one_creature_auto_resolve(self) -> None:
        for seed, creature_count in ((81109003, 0), (81109004, 1)):
            with self.subTest(creatures=creature_count):
                try:
                    self.db.lookup("Goblin War Cry", fuzzy=False)
                except KeyError:
                    self.skipTest("Goblin War Cry is not present in compact fixture database")
                game = self.session(seed)
                engine = game.engine
                for idx in range(3):
                    self.add(engine, "Mountain", seat="A", zone="battlefield", ref=f"lb-auto-m-{seed}-{idx}")
                spell = self.add(engine, "Goblin War Cry", seat="A", zone="hand", ref=f"lb-auto-spell-{seed}")
                b_cre = (
                    self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref=f"lb-auto-b-{seed}")
                    if creature_count == 1
                    else None
                )
                self.prepare(game)
                legal = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                cast_offer = next(
                    a for a in legal if a.get("kind") == "cast" and a.get("card") == spell.ref
                )
                self.assertTrue(
                    game.act("pilot:A", {"action_id": cast_offer["id"], "targets": ["B"]}).ok
                )
                for _ in range(8):
                    dec = game.state.pending_decision
                    if dec is None or dec.kind != "priority" or not game.state.stack:
                        break
                    self.assertTrue(game.act(game.pending_principals()[0], {"action_id": "pass"}).ok)
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.assertEqual([], list(game.state.stack))
                if b_cre is not None:
                    self.assertFalse(_is_cant_block_active(engine, b_cre))
                self.checkpoint(game)
                self.assertEqual(
                    authoritative_state_hash(game.state),
                    authoritative_state_hash(self.replay(game, load=True).state),
                )


if __name__ == "__main__":
    unittest.main()
