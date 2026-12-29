"""Focused unit and real-engine tests for neutral blocked-shrink-beyond-first rules.

Uses InheritedNativeFixture / CommanderSession against the pinned card database
(zero fake hosts, zero NP016 test-local hooks).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import packet_without_decision_capability, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.compiler.blocked_shrink_beyond_first_templates import (
    blocked_shrink_beyond_first_body,
    blocked_shrink_beyond_first_template,
)
from quorune.continuous_effect_model import ContinuousEffect
from quorune.continuous_effect_state import ResolutionEffectSource
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import blocked_shrink_beyond_first as owner
from quorune.rules.capabilities import load_default_capability_registry


SELF_TEXT_1_1 = (
    "Whenever this creature becomes blocked, it gets -1/-1 until end of turn "
    "for each creature blocking it beyond the first."
)
SELF_TEXT_2_1 = (
    "Whenever this creature becomes blocked, it gets -2/-1 until end of turn "
    "for each creature blocking it beyond the first."
)


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


def _source(attacker, stack_ref: str = "S-1") -> ResolutionEffectSource:
    return ResolutionEffectSource(
        stack_ref=stack_ref,
        object_id=attacker.object_id,
        logical_object_id=attacker.logical_object_id,
        card_ref=attacker.ref,
    )


class BlockedShrinkBeyondFirstUnitTests(unittest.TestCase):
    def test_template_and_capability_closure_blocked_shrink_beyond_first(self) -> None:
        for text, p_delta, t_delta in (
            (SELF_TEXT_1_1, -1, -1),
            (SELF_TEXT_2_1, -2, -1),
        ):
            compiled = blocked_shrink_beyond_first_template(text)
            self.assertIsNotNone(compiled)
            assert compiled is not None
            template_id, effects, target_schema, mechanics = compiled
            self.assertEqual(template_id, owner.TEMPLATE)
            self.assertEqual(effects, (owner.blocked_shrink_beyond_first_effect(p_delta, t_delta),))
            self.assertIsNone(target_schema)
            self.assertEqual(mechanics, owner.CORE_MECHANICS)

            caps = owner.blocked_shrink_beyond_first_node_capabilities(
                effects=effects,
                target_schema=target_schema,
                mechanic_ids=mechanics,
                event_condition=owner.blocked_shrink_beyond_first_condition(),
            )
            self.assertEqual(caps, owner.DEPENDENCIES)

        named = blocked_shrink_beyond_first_template(
            "Whenever Sample Wurm becomes blocked, it gets -2/-1 until end of turn "
            "for each creature blocking it beyond the first",
            card_name="Sample Wurm",
        )
        self.assertEqual(named, blocked_shrink_beyond_first_template(SELF_TEXT_2_1))
        tilde = blocked_shrink_beyond_first_template(
            "  whenever ~ becomes blocked, it gets -1/-1 until end of turn "
            "for each creature blocking it beyond the first.  "
        )
        self.assertEqual(tilde, blocked_shrink_beyond_first_template(SELF_TEXT_1_1))

        body = blocked_shrink_beyond_first_body(
            "it gets -1/-1 until end of turn for each creature blocking it beyond the first."
        )
        self.assertEqual(body, blocked_shrink_beyond_first_template(SELF_TEXT_1_1))

        registry = load_default_capability_registry()
        for dep in owner.DEPENDENCIES:
            entry = registry.capability(dep)
            self.assertIsNotNone(entry, f"Missing capability {dep}")
            assert entry is not None
            self.assertEqual(entry["status"], "trusted")

    def test_pinned_oracle_records_match_template_blocked_shrink_beyond_first(self) -> None:
        db = CardDatabase(_active_card_db_path())
        try:
            expected_cards = (
                ("457705c9-5b0c-4c3a-89dd-80286fac6a6c", "Jungle Wurm", "{3}{G}{G}", 5.0, "Creature \u2014 Wurm", SELF_TEXT_1_1, -1, -1),
                ("ab5a8242-4e42-43e6-a6ee-eeb0a8db3d11", "Johtull Wurm", "{5}{G}", 6.0, "Creature \u2014 Wurm", SELF_TEXT_2_1, -2, -1),
            )
            for oracle_id, name, mana_cost, mana_value, type_line, text, p_delta, t_delta in expected_cards:
                with self.subTest(card=name):
                    try:
                        record = db.lookup(name, fuzzy=False)
                    except KeyError:
                        self.skipTest(f"{name} is not present in compact fixture database")
                    self.assertIsNotNone(record)
                    self.assertEqual(record.oracle_id, oracle_id)
                    self.assertEqual(record.mana_cost, mana_cost)
                    self.assertEqual(record.mana_value, mana_value)
                    self.assertEqual(record.type_line, type_line)
                    self.assertEqual(record.oracle_text, text)
                    compiled = blocked_shrink_beyond_first_template(record.oracle_text, card_name=record.name)
                    self.assertIsNotNone(compiled)
                    self.assertEqual(compiled[0], owner.TEMPLATE)
                    self.assertEqual(compiled[1], (owner.blocked_shrink_beyond_first_effect(p_delta, t_delta),))
        finally:
            db.close()

    def test_negative_wordings_rejected_blocked_shrink_beyond_first(self) -> None:
        rejected = (
            None,
            "",
            "Whenever this creature becomes blocked, it gets +1/+1 until end of turn for each creature blocking it beyond the first.",
            "Whenever this creature becomes blocked, it gets -0/-0 until end of turn for each creature blocking it beyond the first.",
            "Whenever this creature becomes blocked, it gets -1/-1 until end of turn for each creature blocking it.",
            "Whenever this creature becomes blocked, it gets -1/-1 for each creature blocking it beyond the first.",
            "Whenever this creature blocks, it gets -1/-1 until end of turn for each creature blocking it beyond the first.",
            "Whenever this creature becomes blocked, you may give it -1/-1 until end of turn for each creature blocking it beyond the first.",
            SELF_TEXT_1_1 + " Draw a card.",
            "Whenever Other Wurm becomes blocked, it gets -1/-1 until end of turn for each creature blocking it beyond the first.",
        )
        for text in rejected:
            self.assertIsNone(
                blocked_shrink_beyond_first_template(text, card_name="Sample Wurm"),
                f"Should reject: {text!r}",
            )

    def test_program_validation_and_tamper_rejection_blocked_shrink_beyond_first(self) -> None:
        program = SimpleNamespace(
            effects=(owner.blocked_shrink_beyond_first_effect(-1, -1),),
            target_schema=None,
            handlers=(),
            cost_schema=None,
            event_condition=owner.blocked_shrink_beyond_first_condition(),
            trigger_limit=None,
            capability_dependencies=owner.DEPENDENCIES,
            provenance={"template_id": owner.TEMPLATE},
        )
        self.assertTrue(owner.is_blocked_shrink_beyond_first_program(program))
        self.assertTrue(owner.is_closed_blocked_shrink_beyond_first_program(program))

        tampered = SimpleNamespace(**{**program.__dict__, "target_schema": {"count": 1}})
        with self.assertRaises(ValueError):
            owner.blocked_shrink_beyond_first_program_dependencies(tampered)
        self.assertFalse(owner.is_blocked_shrink_beyond_first_program(tampered))


class BlockedShrinkBeyondFirstEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Blocked shrink beyond first",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Forest", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _stage_block(self, game, attacker, blockers) -> None:
        attacker.attacking = "B"
        game.state.combat.attackers[attacker.object_id] = "B"
        for blocker in blockers:
            blocker.blocking = attacker.object_id
        game.state.combat.blockers[attacker.object_id] = [b.object_id for b in blockers]

    def test_one_blocker_no_effect_blocked_shrink_beyond_first(self) -> None:
        game = self.session(80810001)
        attacker = self._add_or_skip(game, "Jungle Wurm", seat="A", ref="atk-jungle-1")
        b1 = self.add(game.engine, "Grizzly Bears", seat="B", ref="blk-bear-1")
        self._stage_block(game, attacker, [b1])

        self.checkpoint(game)
        result = owner.resolve_blocked_shrink_beyond_first(
            game.engine,
            controller="A",
            source=_source(attacker),
            spec=owner.BlockedShrinkSpec(-1, -1),
        )
        self.assertFalse(result.stale)
        self.assertEqual(result.blocker_count, 1)
        self.assertEqual(result.extra_blockers, 0)
        self.assertEqual((result.power_delta, result.toughness_delta), (0, 0))
        self.assertIsNone(result.continuous_effect_id)
        self.assertEqual(game.state.continuous_effects, [])

    def test_multiple_blockers_scaled_shrink_minus_one_minus_one_blocked_shrink_beyond_first(self) -> None:
        for idx, count in enumerate((2, 3, 4)):
            with self.subTest(blocker_count=count):
                game = self.session(80810100 + idx)
                attacker = self._add_or_skip(game, "Jungle Wurm", seat="A", ref=f"atk-jungle-{count}")
                blockers = [
                    self.add(game.engine, "Grizzly Bears", seat="B", ref=f"blk-bear-{count}-{i}")
                    for i in range(count)
                ]
                self._stage_block(game, attacker, blockers)
                self.checkpoint(game)
                result = owner.resolve_blocked_shrink_beyond_first(
                    game.engine,
                    controller="A",
                    source=_source(attacker),
                    spec=owner.BlockedShrinkSpec(-1, -1),
                )
                extra = count - 1
                self.assertFalse(result.stale)
                self.assertEqual(result.blocker_count, count)
                self.assertEqual(result.extra_blockers, extra)
                self.assertEqual((result.power_delta, result.toughness_delta), (-extra, -extra))
                self.assertIsNotNone(result.continuous_effect_id)
                eff = game.state.continuous_effects[-1]
                self.assertEqual(eff.duration.value, "until_end_of_turn")
                self.assertEqual(eff.sublayer, "7c")
                self.assertEqual(eff.operations[0].op, "modify_power_toughness")
                self.assertEqual(list(eff.operations[0].value), [-extra, -extra])

                self.checkpoint(game)
                expected_hash = authoritative_state_hash(game.state)
                replayed = self.replay(game, load=True)
                self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_multiple_blockers_scaled_shrink_minus_two_minus_one_blocked_shrink_beyond_first(self) -> None:
        for idx, (count, expected) in enumerate(((2, (-2, -1)), (3, (-4, -2)))):
            with self.subTest(blocker_count=count):
                game = self.session(80810200 + idx)
                attacker = self._add_or_skip(game, "Johtull Wurm", seat="A", ref=f"atk-johtull-{count}")
                blockers = [
                    self.add(game.engine, "Grizzly Bears", seat="B", ref=f"blk-joh-{count}-{i}")
                    for i in range(count)
                ]
                self._stage_block(game, attacker, blockers)
                self.checkpoint(game)
                result = owner.resolve_blocked_shrink_beyond_first(
                    game.engine,
                    controller="A",
                    source=_source(attacker),
                    spec=owner.BlockedShrinkSpec(-2, -1),
                )
                self.assertEqual((result.power_delta, result.toughness_delta), expected)
                eff = game.state.continuous_effects[-1]
                self.assertEqual(list(eff.operations[0].value), list(expected))

    def test_resolution_time_sampling_and_blocker_removal_blocked_shrink_beyond_first(self) -> None:
        game = self.session(80810004)
        attacker = self._add_or_skip(game, "Johtull Wurm", seat="A", ref="atk-sample-1")
        b1 = self.add(game.engine, "Grizzly Bears", seat="B", ref="blk-live-1")
        b2 = self.add(game.engine, "Grizzly Bears", seat="B", ref="blk-dead-2", zone="graveyard")
        b3 = self.add(game.engine, "Grizzly Bears", seat="B", ref="blk-phased-3")
        b3.phased_out = True
        b4 = self.add(game.engine, "Grizzly Bears", seat="B", ref="blk-live-4")
        attacker.attacking = "B"
        b1.blocking = attacker.object_id
        b3.blocking = attacker.object_id
        b4.blocking = attacker.object_id
        game.state.combat.attackers[attacker.object_id] = "B"
        # Duplicate blocker id must only count once.
        game.state.combat.blockers[attacker.object_id] = [
            b1.object_id, b1.object_id, b2.object_id, b3.object_id, b4.object_id,
        ]

        self.checkpoint(game)
        result = owner.resolve_blocked_shrink_beyond_first(
            game.engine,
            controller="A",
            source=_source(attacker),
            spec=owner.BlockedShrinkSpec(-2, -1),
        )
        self.assertEqual(result.blocker_count, 2)
        self.assertEqual(result.extra_blockers, 1)
        self.assertEqual((result.power_delta, result.toughness_delta), (-2, -1))

    def test_stale_source_and_blink_no_effect_blocked_shrink_beyond_first(self) -> None:
        for idx, mode in enumerate(("graveyard", "phased_out", "blinked")):
            with self.subTest(mode=mode):
                game = self.session(80810300 + idx)
                attacker = self._add_or_skip(game, "Jungle Wurm", seat="A", ref=f"atk-stale-{mode}")
                b1 = self.add(game.engine, "Grizzly Bears", seat="B", ref=f"blk-s1-{mode}")
                b2 = self.add(game.engine, "Grizzly Bears", seat="B", ref=f"blk-s2-{mode}")
                self._stage_block(game, attacker, [b1, b2])
                original_source = _source(attacker)
                if mode == "graveyard":
                    game.engine.move_card(attacker.object_id, "graveyard", log=False, semantic_events=False)
                elif mode == "phased_out":
                    attacker.phased_out = True
                else:
                    game.engine.move_card(attacker.object_id, "exile", log=False, semantic_events=False)
                    game.engine.move_card(attacker.object_id, "battlefield", log=False, semantic_events=False)

                self.checkpoint(game)
                result = owner.resolve_blocked_shrink_beyond_first(
                    game.engine,
                    controller="A",
                    source=original_source,
                    spec=owner.BlockedShrinkSpec(-1, -1),
                )
                self.assertTrue(result.stale)
                self.assertIsNone(result.continuous_effect_id)
                self.assertEqual(game.state.continuous_effects, [])

    def test_privacy_rollback_and_replay_roundtrip_blocked_shrink_beyond_first(self) -> None:
        game = self.session(80810005)
        secret_hand = self._add_or_skip(
            game,
            "Johtull Wurm",
            seat="A",
            zone="hand",
            ref="sentinel-blk-hand-8d1a",
        )
        attacker = self._add_or_skip(game, "Johtull Wurm", seat="A", ref="atk-priv-1")
        b1 = self.add(game.engine, "Grizzly Bears", seat="B", ref="blk-priv-1")
        b2 = self.add(game.engine, "Grizzly Bears", seat="B", ref="blk-priv-2")
        b3 = self.add(game.engine, "Grizzly Bears", seat="B", ref="blk-priv-3")
        self._stage_block(game, attacker, [b1, b2, b3])

        self.checkpoint(game)
        hash_before = authoritative_state_hash(game.state)
        for bad_pair in ((0, 0), (1, -1), (-1, 1), (True, -1), (-1, False)):
            with self.assertRaises(ValueError):
                owner.BlockedShrinkSpec(*bad_pair)
        with self.assertRaises(ValueError):
            owner.compute_blocked_shrink_deltas(-1, -1, -1)
        with self.assertRaises(GameRuleError):
            owner.resolve_blocked_shrink_beyond_first(
                game.engine,
                controller="Z",
                source=_source(attacker),
                spec=owner.BlockedShrinkSpec(-1, -1),
            )
        self.assertEqual(authoritative_state_hash(game.state), hash_before)

        owner.resolve_blocked_shrink_beyond_first(
            game.engine,
            controller="A",
            source=_source(attacker),
            spec=owner.BlockedShrinkSpec(-2, -1),
        )
        self.assertEqual(secret_hand.zone, "hand")
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            pkt_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            self.assertNotIn("sentinel-blk-hand-8d1a", pkt_text)

        serialized = [eff.to_dict() for eff in game.state.continuous_effects]
        reloaded = [ContinuousEffect.from_dict(row) for row in serialized]
        self.assertEqual([eff.to_dict() for eff in reloaded], serialized)
        self.assertEqual(list(reloaded[-1].operations[0].value), [-4, -2])

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def _add_or_skip(self, game, name: str, **kwargs):
        try:
            return self.add(game.engine, name, **kwargs)
        except KeyError:
            self.skipTest(f"{name} is not present in compact fixture database")

    def _find_cast_action(self, game, seat: str, card_ref: str) -> dict:
        packet = game.packet(f"pilot:{seat}", full=True)
        decision = packet.get("decision") or {}
        actions = (decision.get("ctx") or {}).get("legal", {}).get("actions") or []
        match = next(
            (action for action in actions if action.get("action") == "cast" and action.get("card") == card_ref),
            None,
        )
        self.assertIsNotNone(match, f"Expected legal cast action for {card_ref!r} in {actions!r}")
        return match

    def _pass_priority_until_settled(self, game, *, max_steps: int = 20) -> None:
        for _ in range(max_steps):
            principals = list(game.pending_principals())
            if not principals or not game.state.stack:
                return
            decision = (game.packet(principals[0], full=True) or {}).get("decision")
            if not decision:
                return
            self.assertEqual(decision.get("kind"), "priority", f"Unexpected decision: {decision.get('kind')!r}")
            result = game.act(principals[0], {"a": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.fail("Stack did not settle within max_steps")

    def _enter_declare_attackers(self, game) -> None:
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.priority_player = None
        game.state.phase = "combat"
        game.state.step = "declare_attackers"
        game.state.phase_index = 5
        game.engine._enter_step()
        game.engine.pump()

    def test_e2e_catalog_action_combat_blocked_shrink_privacy_and_rollback_blocked_shrink_beyond_first(self) -> None:
        cases = (
            ("Jungle Wurm", 5, 8081101, "3", "3", "sentinel-hand-jungle-8d1a"),
            ("Johtull Wurm", 6, 8081102, "2", "4", "sentinel-hand-johtull-8d1b"),
        )
        for card_name, forest_count, seed, exp_power, exp_toughness, sentinel_ref in cases:
            with self.subTest(card=card_name):
                game = self.session(seed)
                for idx in range(forest_count):
                    self.add(game.engine, "Forest", seat="A", ref=f"e2e-bs-land-{seed}-{idx}")
                blockers = [
                    self.add(game.engine, "Grizzly Bears", seat="B", ref=f"e2e-bs-blk-{seed}-{i}")
                    for i in range(3)
                ]
                secret_hand = self.add(game.engine, "Forest", seat="A", zone="hand", ref=sentinel_ref)
                creature = self._add_or_skip(game, card_name, seat="A", zone="hand", ref=f"e2e-bs-wurm-{seed}")
                self.prepare(game)

                programs = [
                    prog for prog in game.engine.semantics.programs_for_oracle(creature.oracle_id)
                    if prog.provenance.get("template_id") == owner.TEMPLATE
                ]
                self.assertEqual(len(programs), 1)
                self.assertEqual(programs[0].trust_level, "trusted")
                self.assertFalse(programs[0].requires_arbiter)
                self.assertTrue(game.engine.semantic_program_is_current_trusted(programs[0]))

                cast_action = self._find_cast_action(game, "A", creature.ref)
                cast_res = game.act(
                    "pilot:A",
                    {"a": cast_action["action"], "card": cast_action["card"], "auto_pay": True},
                )
                self.assertTrue(cast_res.ok, cast_res.summary)
                self._pass_priority_until_settled(game)

                wurm = game.state.cards[creature.object_id]
                self.assertEqual(wurm.zone, "battlefield")
                wurm.acquired_control_turn_count = -1

                self._enter_declare_attackers(game)
                atk_principal = list(game.pending_principals())[0]
                self.assertEqual(atk_principal, "pilot:A")
                # Negative rollback: wrong seat attempting to declare attackers fails closed.
                before_atk_hash = authoritative_state_hash(game.state)
                bad_atk = game.act("pilot:B", {"a": "attack", "attacks": {wurm.ref: "B"}})
                self.assertFalse(bad_atk.ok)
                self.assertEqual(authoritative_state_hash(game.state), before_atk_hash)

                atk_res = game.act("pilot:A", {"a": "attack", "attacks": {wurm.ref: "B"}})
                self.assertTrue(atk_res.ok, atk_res.summary)

                for _ in range(10):
                    principals = list(game.pending_principals())
                    dec = game.packet(principals[0], full=True)["decision"]
                    if dec["kind"] == "combat.blockers":
                        break
                    pass_res = game.act(principals[0], {"a": "pass"})
                    self.assertTrue(pass_res.ok, pass_res.summary)

                blk_principal = list(game.pending_principals())[0]
                self.assertEqual(blk_principal, "pilot:B")
                # Negative rollback: non-defender attempting to declare blockers fails closed.
                before_blk_hash = authoritative_state_hash(game.state)
                bad_blk = game.act("pilot:A", {"a": "block", "blocks": {blockers[0].ref: wurm.ref}})
                self.assertFalse(bad_blk.ok)
                self.assertEqual(authoritative_state_hash(game.state), before_blk_hash)

                blk_res = game.act(
                    "pilot:B",
                    {"a": "block", "blocks": {b.ref: wurm.ref for b in blockers}},
                )
                self.assertTrue(blk_res.ok, blk_res.summary)
                self.assertTrue(game.state.stack, "Expected becomes-blocked trigger on stack")

                self._pass_priority_until_settled(game)

                wurm_after = game.state.cards[creature.object_id]
                eff = game.engine._effective_card_data(wurm_after)
                self.assertEqual(str(eff.get("power")), exp_power)
                self.assertEqual(str(eff.get("toughness")), exp_toughness)
                self.assertEqual(len(game.state.continuous_effects), 1)
                self.assertEqual(game.state.cards[secret_hand.object_id].zone, "hand")
                for non_actor in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    pkt_text = json.dumps(packet_without_decision_capability(game.packet(non_actor, full=True)))
                    self.assertNotIn(sentinel_ref, pkt_text)

                self.checkpoint(game)
                expected_hash = authoritative_state_hash(game.state)
                replayed = self.replay(game, load=True)
                self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)


if __name__ == "__main__":
    unittest.main()
