"""Focused tests for neutral untargeted bounce-creature + LKI power counters (Wave 4 Slice 3)."""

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
from quorune.compiler.bounce_power_counters_templates import (
    bounce_power_counters_template,
    bounce_power_counters_trigger_template,
)
from quorune.continuous_effect_model import ContinuousOperation, Layer
from quorune.continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash, replay_record
from quorune.rules import bounce_power_counters as owner
from quorune.rules.capabilities import load_default_capability_registry

TARGET_ORACLE_ID = "8f5aed57-d0f3-4fa8-826c-0d94fa143f08"
EXACT_END_STEP_LINE = (
    "At the beginning of your end step, you may return another creature you control "
    "to its owner's hand, then put a number of +1/+1 counters equal to that creature's power "
    "on this creature."
)
EXACT_BODY = (
    "you may return another creature you control to its owner's hand, "
    "then put a number of +1/+1 counters equal to that creature's power on this creature."
)


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


class BouncePowerCountersUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_template_compilation_and_negative_wordings_bounce_power_counters(self) -> None:
        # Exact canonical phrasing (optional + another)
        compiled = bounce_power_counters_template(EXACT_BODY, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertIsNone(target_schema)
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertEqual(
            effects,
            (
                owner.bounce_power_counters_effect(
                    controller="$controller",
                    optional=True,
                    exclude_source=True,
                    counter_name="+1/+1",
                ),
            ),
        )
        self.assertEqual(
            owner.bounce_power_counters_node_capabilities(effects, target_schema),
            owner.DEPENDENCIES,
        )

        # Curly apostrophe and omitted trailing period
        curly = (
            "You may return another creature you control to its owner\u2019s hand, "
            "then put a number of +1/+1 counters equal to that creature\u2019s power on this creature"
        )
        self.assertEqual(bounce_power_counters_template(curly, source_is_permanent=True), compiled)

        # General mandatory + non-excluding variant
        mandatory_body = (
            "Return a creature you control to its owner's hand, "
            "then put a number of +1/+1 counters equal to that creature's power on this creature."
        )
        mandatory = bounce_power_counters_template(mandatory_body, source_is_permanent=True)
        self.assertIsNotNone(mandatory)
        self.assertEqual(
            mandatory[1],
            (
                owner.bounce_power_counters_effect(
                    controller="$controller",
                    optional=False,
                    exclude_source=False,
                    counter_name="+1/+1",
                ),
            ),
        )

        # Trigger binding wrapper accepts battlefield step.begin and rejects non-step / non-battlefield
        step_binding = SimpleNamespace(event=SimpleNamespace(value="step.begin"), active_zone="battlefield")
        self.assertEqual(bounce_power_counters_trigger_template(step_binding, EXACT_BODY), compiled)
        bad_binding = SimpleNamespace(event=SimpleNamespace(value="permanent.enter"), active_zone="battlefield")
        self.assertIsNone(bounce_power_counters_trigger_template(bad_binding, EXACT_BODY))
        gy_binding = SimpleNamespace(event=SimpleNamespace(value="step.begin"), active_zone="graveyard")
        self.assertIsNone(bounce_power_counters_trigger_template(gy_binding, EXACT_BODY))

        # Non-permanent / unknown source_is_permanent must fail closed
        self.assertIsNone(bounce_power_counters_template(EXACT_BODY, source_is_permanent=False))
        self.assertIsNone(bounce_power_counters_template(EXACT_BODY, source_is_permanent=None))

        # Negative nearby wording must all fail closed
        bad_clauses = (
            "",
            "You may return target creature you control to its owner's hand, then put a number of +1/+1 counters equal to that creature's power on this creature.",
            "You may return another permanent you control to its owner's hand, then put a number of +1/+1 counters equal to that creature's power on this creature.",
            "You may return another creature an opponent controls to its owner's hand, then put a number of +1/+1 counters equal to that creature's power on this creature.",
            "You may return another creature you control to your hand, then put a number of +1/+1 counters equal to that creature's power on this creature.",
            "You may return another creature you control to its owner's hand. If you do, put a number of +1/+1 counters equal to that creature's power on this creature.",
            "You may return another creature you control to its owner's hand, then put a number of -1/-1 counters equal to that creature's power on this creature.",
            "You may return another creature you control to its owner's hand, then put a number of +1/+1 counters equal to that creature's toughness on this creature.",
            "You may return another creature you control to its owner's hand, then put a number of +1/+1 counters equal to that creature's mana value on this creature.",
            "You may return another creature you control to its owner's hand, then put a number of +1/+1 counters equal to that creature's power on target creature.",
            "You may return another creature you control to its owner's hand, then put a number of +1/+1 counters equal to that creature's power on this creature, then draw a card.",
            "You may return up to one creature you control to its owner's hand, then put a number of +1/+1 counters equal to that creature's power on this creature.",
            "You may return two other creatures you control to their owners' hands, then put a number of +1/+1 counters equal to that creature's power on this creature.",
            "You may return another nontoken creature you control to its owner's hand, then put a number of +1/+1 counters equal to that creature's power on this creature.",
        )
        for bad in bad_clauses:
            with self.subTest(bad=bad):
                self.assertIsNone(bounce_power_counters_template(bad, source_is_permanent=True))

    def test_oracle_db_text_and_trigger_body_match_bounce_power_counters(self) -> None:
        try:
            record = self.db.by_oracle_id(TARGET_ORACLE_ID)
        except KeyError:
            self.skipTest(f"Card {TARGET_ORACLE_ID} not present in {self.db_path.name}")
        self.assertEqual(record.name, "First Responder")
        self.assertEqual(record.type_line, "Creature \u2014 Ogre Citizen")
        self.assertEqual(record.power, "3")
        self.assertEqual(record.toughness, "3")
        self.assertIn("Vigilance", record.keywords)
        lines = [line.strip() for line in record.oracle_text.splitlines() if line.strip()]
        self.assertEqual(lines, ["Vigilance", EXACT_END_STEP_LINE])
        _, body = lines[1].split(", ", 1)
        compiled = bounce_power_counters_template(body, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        self.assertEqual(compiled[0], owner.TEMPLATE)
        self.assertEqual(
            owner.bounce_power_counters_node_capabilities(compiled[1], compiled[2]),
            owner.DEPENDENCIES,
        )

    def test_program_and_spec_invariants_bounce_power_counters(self) -> None:
        effect = owner.bounce_power_counters_effect()
        base_program = {
            "event": "step.begin",
            "active_zone": "battlefield",
            "ability_id": "test:end-step-bounce-counters",
            "event_condition": {"field": "step", "op": "eq", "value": "end"},
            "cost_schema": None,
            "target_schema": None,
            "trigger_limit": None,
            "handlers": (),
            "effects": (effect,),
            "capability_dependencies": owner.DEPENDENCIES,
        }
        self.assertEqual(
            owner.bounce_power_counters_runtime_dependencies(SimpleNamespace(**base_program)),
            owner.DEPENDENCIES,
        )
        for mutation in (
            {"event": "permanent.enter"},
            {"active_zone": "graveyard"},
            {"target_schema": {"count": 1}},
            {"cost_schema": {"tap": True}},
            {"trigger_limit": 1},
            {"handlers": ("extra",)},
            {"effects": ({**effect, "extra": True},)},
            {"effects": ({**effect, owner.FIELD: 99},)},
            {"effects": (owner.bounce_power_counters_effect(controller="A"),)},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.bounce_power_counters_runtime_dependencies(
                        SimpleNamespace(**{**base_program, **mutation})
                    )

        # Unsupported counter name and CR 107.1b clamp
        with self.assertRaises(ValueError):
            owner.bounce_power_counters_effect(counter_name="-1/-1")
        self.assertEqual(owner.clamped_counter_amount(-5), 0)
        self.assertEqual(owner.clamped_counter_amount(0), 0)
        self.assertEqual(owner.clamped_counter_amount(7), 7)


class BouncePowerCountersEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Bounce power counters",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _add_layer7c_pt_mod(self, engine, card, power_delta: int, toughness_delta: int) -> None:
        create_resolution_continuous_effect(
            engine,
            source=ResolutionEffectSource(f"l7c-{card.object_id}-{power_delta}-{toughness_delta}"),
            targets=(card,),
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7c",
            operations=(ContinuousOperation("modify_power_toughness", (power_delta, toughness_delta)),),
        )

    def _count_plus_counters(self, card) -> int:
        return int(card.counters.get("+1/+1", 0))

    def test_decline_and_no_other_creature_are_clean_noops_bounce_power_counters(self) -> None:
        game = self.session(80401001)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-only")
        self.checkpoint(game)
        effect = owner.bounce_power_counters_effect(optional=True, exclude_source=True)

        # No other creature controlled -> clean no-op, selecting source itself rejected
        before_hash = authoritative_state_hash(game.state)
        noop = owner.resolve_bounce_power_counters(
            game.engine,
            effect,
            actor="A",
            selected_ref=None,
            source_card=source,
        )
        self.assertTrue(noop.no_eligible)
        self.assertFalse(noop.returned_to_hand)
        self.assertEqual(noop.counters_placed, 0)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Add another creature, then decline -> no bounce, no counters
        ally = self.add(game.engine, "Grizzly Bears", seat="A", ref="ally-decline")
        hash_with_ally = authoritative_state_hash(game.state)
        declined = owner.resolve_bounce_power_counters(
            game.engine,
            effect,
            actor="A",
            selected_ref=None,
            source_card=source,
        )
        self.assertTrue(declined.declined)
        self.assertFalse(declined.no_eligible)
        self.assertFalse(declined.returned_to_hand)
        self.assertEqual(declined.counters_placed, 0)
        self.assertEqual(ally.zone, "battlefield")
        self.assertEqual(self._count_plus_counters(source), 0)
        self.assertEqual(authoritative_state_hash(game.state), hash_with_ally)

        # Mandatory variant cannot decline when an eligible creature exists
        mandatory = owner.bounce_power_counters_effect(optional=False, exclude_source=True)
        with self.assertRaises(GameRuleError):
            owner.resolve_bounce_power_counters(
                game.engine,
                mandatory,
                actor="A",
                selected_ref=None,
                source_card=source,
            )
        self.assertEqual(authoritative_state_hash(game.state), hash_with_ally)

    def test_accept_uses_lki_layer7_buffs_negative_clamp_and_zero_power_bounce_power_counters(self) -> None:
        game = self.session(80401002)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-lki")
        buffed = self.add(game.engine, "Grizzly Bears", seat="A", ref="ally-buffed")
        debuffed = self.add(game.engine, "Grizzly Bears", seat="A", ref="ally-debuffed")
        zero_p = self.add(game.engine, "Grizzly Bears", seat="A", ref="ally-zero")
        self._add_layer7c_pt_mod(game.engine, buffed, 3, 3)    # 2/2 -> 5/5
        self._add_layer7c_pt_mod(game.engine, debuffed, -5, 0)  # 2/2 -> -3/2 (clamps to 0 per CR 107.1b)
        self._add_layer7c_pt_mod(game.engine, zero_p, -2, 0)    # 2/2 -> 0/2
        self.checkpoint(game)
        effect = owner.bounce_power_counters_effect(optional=True, exclude_source=True)

        # Buffed creature (5 power) -> returns to A's hand, puts 5 +1/+1 counters on source
        res_buff = owner.resolve_bounce_power_counters(
            game.engine,
            effect,
            actor="A",
            selected_ref=buffed.ref,
            source_card=source,
        )
        self.assertTrue(res_buff.returned_to_hand)
        self.assertEqual(res_buff.destination, "hand")
        self.assertEqual(res_buff.owner, "A")
        self.assertEqual(res_buff.lki_power, 5)
        self.assertEqual(res_buff.counters_requested, 5)
        self.assertEqual(res_buff.counters_placed, 5)
        self.assertEqual(buffed.zone, "hand")
        self.assertEqual(self._count_plus_counters(source), 5)

        # Debuffed negative-power creature (-3 power) -> returns to hand, 0 counters added (CR 107.1b)
        res_neg = owner.resolve_bounce_power_counters(
            game.engine,
            effect,
            actor="A",
            selected_ref=debuffed.ref,
            source_card=source,
        )
        self.assertTrue(res_neg.returned_to_hand)
        self.assertEqual(res_neg.lki_power, -3)
        self.assertEqual(res_neg.counters_requested, 0)
        self.assertEqual(res_neg.counters_placed, 0)
        self.assertEqual(debuffed.zone, "hand")
        self.assertEqual(self._count_plus_counters(source), 5)

        # Zero-power creature (0 power) -> returns to hand, 0 counters added
        res_zero = owner.resolve_bounce_power_counters(
            game.engine,
            effect,
            actor="A",
            selected_ref=zero_p.ref,
            source_card=source,
        )
        self.assertTrue(res_zero.returned_to_hand)
        self.assertEqual(res_zero.lki_power, 0)
        self.assertEqual(res_zero.counters_requested, 0)
        self.assertEqual(res_zero.counters_placed, 0)
        self.assertEqual(zero_p.zone, "hand")
        self.assertEqual(self._count_plus_counters(source), 5)

    def test_counter_replacement_effect_is_preserved_bounce_power_counters(self) -> None:
        game = self.session(80401003)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-repl")
        ally = self.add(game.engine, "Grizzly Bears", seat="A", ref="ally-repl")
        try:
            self.add(game.engine, "Hardened Scales", seat="A", ref="scales-repl")
        except KeyError:
            self.skipTest(f"Hardened Scales not present in {self.db_path.name}")
        self.checkpoint(game)
        effect = owner.bounce_power_counters_effect(optional=True, exclude_source=True)

        result = owner.resolve_bounce_power_counters(
            game.engine,
            effect,
            actor="A",
            selected_ref=ally.ref,
            source_card=source,
        )
        self.assertTrue(result.returned_to_hand)
        self.assertEqual(result.lki_power, 2)
        self.assertEqual(result.counters_requested, 2)
        # Canonical place_counters applies Hardened Scales (+1 -> 3 total)!
        self.assertEqual(result.counters_placed, 3)
        self.assertEqual(self._count_plus_counters(source), 3)

    def test_multiplayer_owners_hand_preserved_bounce_power_counters(self) -> None:
        game = self.session(80401004)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-mp")
        borrowed = self.add(game.engine, "Grizzly Bears", seat="B", ref="owned-by-b")
        # Simulate seat A controlling seat B's creature (e.g., Control Magic)
        borrowed.controller = "A"
        self._add_layer7c_pt_mod(game.engine, borrowed, 2, 0)  # 2/2 -> 4/2
        self.checkpoint(game)
        effect = owner.bounce_power_counters_effect(optional=True, exclude_source=True)

        result = owner.resolve_bounce_power_counters(
            game.engine,
            effect,
            actor="A",
            selected_ref=borrowed.ref,
            source_card=source,
        )
        self.assertTrue(result.returned_to_hand)
        self.assertEqual(result.owner, "B")
        self.assertEqual(result.origin_controller, "A")
        self.assertEqual(borrowed.zone, "hand")
        self.assertIn(borrowed.object_id, game.state.players["B"].zones["hand"])
        self.assertNotIn(borrowed.object_id, game.state.players["A"].zones["hand"])
        self.assertEqual(result.lki_power, 4)
        self.assertEqual(result.counters_placed, 4)
        self.assertEqual(self._count_plus_counters(source), 4)

    def test_source_already_left_battlefield_still_bounces_bounce_power_counters(self) -> None:
        game = self.session(80401005)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-gone")
        ally = self.add(game.engine, "Grizzly Bears", seat="A", ref="ally-bounce-only")
        src_oid = source.object_id
        src_lid = source.logical_object_id
        # Source leaves the battlefield before the ability resolves
        game.engine.move_card(source.object_id, "graveyard", reason="removed before resolution")
        self.checkpoint(game)
        effect = owner.bounce_power_counters_effect(optional=True, exclude_source=True)

        result = owner.resolve_bounce_power_counters(
            game.engine,
            effect,
            actor="A",
            selected_ref=ally.ref,
            source_object_id=src_oid,
            source_logical_object_id=src_lid,
        )
        self.assertTrue(result.returned_to_hand)
        self.assertEqual(ally.zone, "hand")
        self.assertIn(ally.object_id, game.state.players["A"].zones["hand"])
        self.assertFalse(result.source_present)
        self.assertEqual(result.lki_power, 2)
        self.assertEqual(result.counters_placed, 0)
        self.assertEqual(self._count_plus_counters(source), 0)

    def test_wrong_actor_invalid_selection_rollback_privacy_and_replay_bounce_power_counters(self) -> None:
        game = self.session(80401006)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-sec")
        ally = self.add(game.engine, "Grizzly Bears", seat="A", ref="ally-sec")
        noncreature = self.add(game.engine, "Plains", seat="A", ref="land-sec")
        opp_creature = self.add(game.engine, "Grizzly Bears", seat="B", ref="opp-sec")
        self.checkpoint(game)
        effect = owner.bounce_power_counters_effect(optional=True, exclude_source=True)
        before_hash = authoritative_state_hash(game.state)

        # Wrong actor rejected with full state hash preserved
        with self.assertRaises(GameRuleError):
            owner.resolve_bounce_power_counters(
                game.engine,
                effect,
                actor="B",
                selected_ref=ally.ref,
                source_card=source,
                stack_item=SimpleNamespace(controller="A"),
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Selecting self, noncreature, opponent's creature, or unknown ref all fail closed
        for bad_ref in (source.ref, noncreature.ref, opp_creature.ref, "no-such-object"):
            with self.subTest(bad_ref=bad_ref):
                with self.assertRaises(GameRuleError):
                    owner.resolve_bounce_power_counters(
                        game.engine,
                        effect,
                        actor="A",
                        selected_ref=bad_ref,
                        source_card=source,
                    )
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Privacy: unrelated hand cards remain redacted from opponents and spectators
        for principal in ("pilot:B", "spectator"):
            packet_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            for oid in game.state.players["A"].zones["hand"]:
                self.assertNotIn(game.state.cards[oid].ref, packet_text)

        # Verify record replay(load=True) hash matches cleanly on the checkpointed game
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), before_hash)


if __name__ == "__main__":
    unittest.main()
