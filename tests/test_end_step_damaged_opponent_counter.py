"""Focused tests for neutral end-step damaged-opponent self-counter intervening-if triggers on real CommanderEngine."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.end_step_damaged_opponent_counter_templates import (
    end_step_damaged_opponent_counter_body_template,
    end_step_damaged_opponent_counter_template,
    end_step_damaged_opponent_counter_trigger_template,
)
from quorune.damage_turn_history import COMBAT_DAMAGE_HISTORY_MARKER
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import TurnHistoryEvent
from quorune.record import authoritative_state_hash
from quorune.rules import end_step_damaged_opponent_counter as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.zone_transitions import ZoneTransitionOwner


EXACT_LINE = (
    "At the beginning of each end step, if this creature dealt damage to an opponent "
    "this turn, put a +1/+1 counter on it."
)
EXACT_BODY = (
    "if this creature dealt damage to an opponent this turn, put a +1/+1 counter on it."
)
SENTINEL_HAND_REF = "c-hidden-sentinel-7a1d5e9c"


def _record_damage(engine, *, kind: str, source, target: str, target_kind: str, amount: int, combat: bool, target_incarnation: str | None = None) -> None:
    types = ("creature", COMBAT_DAMAGE_HISTORY_MARKER) if combat else ("creature",)
    engine.state.turn_history.events.append(
        TurnHistoryEvent(
            kind=kind,
            actor=source.controller,
            object_incarnation=source.logical_object_id,
            target=target,
            target_kind=target_kind,
            target_object_incarnation=target_incarnation,
            types=types,
            amount=amount,
        )
    )


class EndStepDamagedOpponentCounterUnitTests(unittest.TestCase):
    def test_template_compilation_and_generalization_end_step_damaged_opponent_counter(self) -> None:
        compiled = end_step_damaged_opponent_counter_template(EXACT_LINE, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertIsNone(target_schema)
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertEqual(
            effects,
            (
                owner.end_step_damaged_opponent_counter_effect(
                    controller="$controller",
                    counter_name="+1/+1",
                    amount=1,
                    require_combat=False,
                ),
            ),
        )

        self.assertEqual(
            end_step_damaged_opponent_counter_body_template(EXACT_BODY, source_is_permanent=True),
            compiled,
        )
        good_binding = SimpleNamespace(
            event=SimpleNamespace(value=owner.EVENT),
            active_zone=owner.ACTIVE_ZONE,
            variant=owner.VARIANT,
        )
        self.assertEqual(
            end_step_damaged_opponent_counter_trigger_template(
                good_binding,
                EXACT_BODY,
                source_is_permanent=True,
            ),
            compiled,
        )

        combat_variant = end_step_damaged_opponent_counter_template(
            "At the beginning of each end step, if this creature dealt combat damage "
            "to an opponent this turn, put two charge counters on this creature.",
            source_is_permanent=True,
        )
        self.assertIsNotNone(combat_variant)
        self.assertEqual(
            combat_variant[1][0][owner.SPEC_FIELD],
            {
                "controller": "$controller",
                "counter_name": "charge",
                "amount": 2,
                "require_combat": True,
            },
        )

        for bad in (
            EXACT_LINE.replace("each end step", "your end step"),
            EXACT_LINE.replace("to an opponent", "to a player"),
            EXACT_LINE.replace("to an opponent", "to a creature"),
            EXACT_LINE.replace("a +1/+1 counter", "two +1/+1 counter"),
            EXACT_LINE.replace("put a +1/+1 counter on it.", "put a +1/+1 counter on it and draw a card."),
        ):
            self.assertIsNone(end_step_damaged_opponent_counter_template(bad, source_is_permanent=True))
        self.assertIsNone(end_step_damaged_opponent_counter_template(EXACT_LINE, source_is_permanent=False))
        wrong_binding = SimpleNamespace(
            event=SimpleNamespace(value=owner.EVENT),
            active_zone=owner.ACTIVE_ZONE,
            variant="your end step",
        )
        self.assertIsNone(
            end_step_damaged_opponent_counter_trigger_template(
                wrong_binding,
                EXACT_BODY,
                source_is_permanent=True,
            )
        )


class EndStepDamagedOpponentCounterEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        env = os.environ.get("MTG_CARD_DB")
        cls.db_path = Path(env) if env else resolve_pinned_card_db()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "End step damaged opponent counter",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _setup_source(self, seed: int):
        game = self.session(seed)
        engine = game.engine
        source = self.add(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="a-source")
        self.checkpoint(game)
        return game, engine, source

    def _add_or_skip(self, game, name: str, **kwargs):
        try:
            return self.add(game.engine, name, **kwargs)
        except KeyError:
            self.skipTest(f"{name} is not present in compact fixture database")

    def test_pinned_oracle_lines_compile_end_step_damaged_opponent_counter(self) -> None:
        for name in ("Whirling Dervish", "Dunerider Outlaw"):
            with self.subTest(card=name):
                try:
                    rec = self.db.lookup(name)
                except KeyError:
                    self.skipTest(f"{name} is not present in compact fixture database")
                trigger_line = next(
                    ln.strip()
                    for ln in rec.oracle_text.splitlines()
                    if ln.strip().startswith("At the beginning of each end step,")
                )
                compiled = end_step_damaged_opponent_counter_template(trigger_line, source_is_permanent=True)
                self.assertIsNotNone(compiled, f"Failed to compile {name}: {trigger_line!r}")

    def test_positive_combat_and_noncombat_damage_end_step_damaged_opponent_counter(self) -> None:
        for idx, combat in enumerate((True, False)):
            with self.subTest(combat=combat):
                game, engine, source = self._setup_source(81301001 + idx)
                _record_damage(
                    engine,
                    kind="player_damaged",
                    source=source,
                    target="B",
                    target_kind="player",
                    amount=2,
                    combat=combat,
                )
                self.assertTrue(
                    owner.source_dealt_damage_to_opponent_this_turn(
                        engine,
                        source,
                        owner.condition_spec(require_combat=False),
                    )
                )
                res = owner.resolve_end_step_damaged_opponent_counter(
                    engine,
                    source=source,
                    controller="A",
                    spec=owner.EndStepDamagedOpponentCounterSpec(),
                )
                self.assertTrue(res["resolved"])
                self.assertEqual(res["damaged_opponents"], ("B",))
                self.assertEqual(res["amount_requested"], 1)
                self.assertEqual(res["placed"], 1)
                self.assertEqual(source.counters.get("+1/+1"), 1)
                self.assertEqual(res["source_incarnation"], source.logical_object_id)

    def test_negative_creature_self_prevented_and_other_source_end_step_damaged_opponent_counter(self) -> None:
        game, engine, source = self._setup_source(81301003)
        other = self.add(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="a-other")
        self.checkpoint(game)

        _record_damage(engine, kind="permanent_damaged", source=source, target=other.object_id, target_kind="permanent", amount=3, combat=True, target_incarnation=other.logical_object_id)
        _record_damage(engine, kind="player_damaged", source=source, target="A", target_kind="player", amount=1, combat=False)
        _record_damage(engine, kind="player_damaged", source=source, target="B", target_kind="player", amount=0, combat=True)
        _record_damage(engine, kind="player_damaged", source=other, target="B", target_kind="player", amount=4, combat=True)

        self.assertFalse(owner.source_dealt_damage_to_opponent_this_turn(engine, source))
        res = owner.resolve_end_step_damaged_opponent_counter(
            engine,
            source=source,
            controller="A",
            spec=owner.EndStepDamagedOpponentCounterSpec(),
        )
        self.assertFalse(res["resolved"])
        self.assertEqual(res["reason"], "intervening_if_not_met")
        self.assertEqual(res["placed"], 0)

        _record_damage(engine, kind="player_damaged", source=source, target="B", target_kind="player", amount=1, combat=False)
        self.assertFalse(
            owner.source_dealt_damage_to_opponent_this_turn(
                engine,
                source,
                owner.condition_spec(require_combat=True),
            )
        )

        # Stale previous-turn history fails closed.
        engine.state.turn_sequence += 1
        self.assertFalse(owner.source_dealt_damage_to_opponent_this_turn(engine, source))

    def test_intervening_if_checked_at_trigger_and_resolution_end_step_damaged_opponent_counter(self) -> None:
        game, engine, source = self._setup_source(81301004)
        _record_damage(engine, kind="player_damaged", source=source, target="B", target_kind="player", amount=1, combat=True)
        self.assertTrue(owner.source_dealt_damage_to_opponent_this_turn(engine, source))

        # Source blinks before resolution -> new logical_object_id -> intervening-if fails.
        ZoneTransitionOwner(engine).move_card(source.object_id, "exile", reason="blink_out")
        ZoneTransitionOwner(engine).move_card(source.object_id, "battlefield", reason="blink_in")
        blinked_res = owner.resolve_end_step_damaged_opponent_counter(
            engine,
            source=source,
            controller="A",
            spec=owner.EndStepDamagedOpponentCounterSpec(),
        )
        self.assertFalse(blinked_res["resolved"])
        self.assertEqual(blinked_res["reason"], "intervening_if_not_met")
        self.assertEqual(blinked_res["placed"], 0)

        # Source leaves battlefield before resolution -> fails closed.
        ZoneTransitionOwner(engine).move_card(source.object_id, "graveyard", reason="destroyed")
        left_res = owner.resolve_end_step_damaged_opponent_counter(
            engine,
            source=source,
            controller="A",
            spec=owner.EndStepDamagedOpponentCounterSpec(),
        )
        self.assertFalse(left_res["resolved"])
        self.assertEqual(left_res["reason"], "source_left_battlefield")

    def test_counter_replacement_interaction_end_step_damaged_opponent_counter(self) -> None:
        """Real Hardened Scales replacement doubles placed +1/+1 counter via place_counters_on_refs."""
        game, engine, source = self._setup_source(81301005)
        self._add_or_skip(game, "Hardened Scales", seat="A", zone="battlefield", ref="a-scales")
        self.checkpoint(game)
        _record_damage(engine, kind="player_damaged", source=source, target="B", target_kind="player", amount=2, combat=True)

        res = owner.resolve_end_step_damaged_opponent_counter(
            engine,
            source=source,
            controller="A",
            spec=owner.EndStepDamagedOpponentCounterSpec(),
        )
        self.assertTrue(res["resolved"])
        self.assertEqual(res["placed"], 2)
        self.assertEqual(source.counters.get("+1/+1"), 2)

    def test_multiplayer_and_privacy_end_step_damaged_opponent_counter(self) -> None:
        game, engine, source = self._setup_source(81301006)
        self.add(engine, "Sol Ring", seat="C", zone="hand", ref=SENTINEL_HAND_REF)
        self.checkpoint(game)

        # Damaging both opponents B and C qualifies once (not twice).
        _record_damage(engine, kind="player_damaged", source=source, target="B", target_kind="player", amount=1, combat=True)
        _record_damage(engine, kind="player_damaged", source=source, target="C", target_kind="player", amount=1, combat=False)
        opponents = owner.damaged_opponents_by_source_this_turn(
            engine.state,
            source_incarnation=source.logical_object_id,
            controller="A",
        )
        self.assertEqual(opponents, ("B", "C"))
        res = owner.resolve_end_step_damaged_opponent_counter(
            engine,
            source=source,
            controller="A",
            spec=owner.EndStepDamagedOpponentCounterSpec(),
        )
        self.assertTrue(res["resolved"])
        self.assertEqual(res["damaged_opponents"], ("B", "C"))
        self.assertEqual(res["placed"], 1)
        self.assertEqual(source.counters.get("+1/+1"), 1)
        serialized = repr({k: v for k, v in res.items() if k != "results"})
        self.assertNotIn(SENTINEL_HAND_REF, serialized)

    def test_rollback_and_replay_load_end_step_damaged_opponent_counter(self) -> None:
        game, engine, source = self._setup_source(81301007)
        before_hash = authoritative_state_hash(game.state)

        # Intervening-if false leaves state hash and counters strictly unchanged.
        no_op = owner.resolve_end_step_damaged_opponent_counter(
            engine,
            source=source,
            controller="A",
            spec=owner.EndStepDamagedOpponentCounterSpec(),
        )
        self.assertFalse(no_op["resolved"])
        self.assertEqual(authoritative_state_hash(game.state), before_hash)
        self.assertEqual(source.counters.get("+1/+1", 0), 0)

        # Real damage + real counter placement replays cleanly with matching hash.
        _record_damage(engine, kind="player_damaged", source=source, target="B", target_kind="player", amount=1, combat=True)
        res = owner.resolve_end_step_damaged_opponent_counter(
            engine,
            source=source,
            controller="A",
            spec=owner.EndStepDamagedOpponentCounterSpec(),
        )
        self.assertTrue(res["resolved"])
        self.assertEqual(source.counters.get("+1/+1"), 1)
        self.checkpoint(game)
        reloaded = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(reloaded.state), authoritative_state_hash(game.state))

    def _enter_step(self, game, *, active: str, phase: str, step: str, phase_index: int) -> None:
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.priority_player = None
        game.state.active_player = active
        game.state.phase = phase
        game.state.step = step
        game.state.phase_index = phase_index
        game.engine._enter_step()
        game.engine.pump()

    def test_e2e_catalog_action_combat_damage_end_step_counter_privacy_and_rollback_end_step_damaged_opponent_counter(self) -> None:
        import json
        from common import packet_without_decision_capability

        cases = (
            ("Whirling Dervish", ("Forest", "Forest"), 8131101, "sentinel-dervish-hand-8c1a"),
            ("Dunerider Outlaw", ("Swamp", "Swamp"), 8131102, "sentinel-outlaw-hand-8c1b"),
        )
        for card_name, lands, seed, sentinel_ref in cases:
            with self.subTest(card=card_name):
                game = self.session(seed)
                for idx, land in enumerate(lands):
                    self.add(game.engine, land, seat="A", ref=f"e2e-ed-land-{seed}-{idx}")
                secret_hand = self.add(game.engine, "Plains", seat="C", zone="hand", ref=sentinel_ref)
                creature = self._add_or_skip(game, card_name, seat="A", zone="hand", ref=f"e2e-ed-cre-{seed}")
                self.prepare(game)

                programs = [
                    prog for prog in game.engine.semantics.programs_for_oracle(creature.oracle_id)
                    if prog.provenance.get("template_id") == owner.TEMPLATE
                ]
                self.assertEqual(len(programs), 1)
                self.assertEqual(programs[0].trust_level, "trusted")
                self.assertFalse(programs[0].requires_arbiter)
                self.assertTrue(game.engine.semantic_program_is_current_trusted(programs[0]))

                # Cast the actual catalog card via legal["actions"] -> game.act(...).
                packet = game.packet("pilot:A", full=True)
                actions = ((packet.get("decision") or {}).get("ctx") or {}).get("legal", {}).get("actions") or []
                cast_action = next(
                    (a for a in actions if a.get("action") == "cast" and a.get("card") == creature.ref),
                    None,
                )
                self.assertIsNotNone(cast_action)
                cast_res = game.act(
                    "pilot:A",
                    {"a": cast_action["action"], "card": cast_action["card"], "auto_pay": True},
                )
                self.assertTrue(cast_res.ok, cast_res.summary)
                for _ in range(10):
                    principals = list(game.pending_principals())
                    if not principals or not game.state.stack:
                        break
                    pass_res = game.act(principals[0], {"a": "pass"})
                    self.assertTrue(pass_res.ok, pass_res.summary)

                cre = game.state.cards[creature.object_id]
                self.assertEqual(cre.zone, "battlefield")
                cre.acquired_control_turn_count = -1

                # Deal real combat damage to opponent B.
                self._enter_step(game, active="A", phase="combat", step="declare_attackers", phase_index=5)
                life_before_b = game.state.players["B"].life
                atk_res = game.act("pilot:A", {"a": "attack", "attacks": {cre.ref: "B"}})
                self.assertTrue(atk_res.ok, atk_res.summary)
                for _ in range(30):
                    principals = list(game.pending_principals())
                    if not principals:
                        break
                    dec = game.packet(principals[0], full=True)["decision"]
                    if dec["kind"] == "combat.blockers":
                        blk_res = game.act(principals[0], {"a": "block", "blocks": {}})
                        self.assertTrue(blk_res.ok, blk_res.summary)
                    elif game.state.phase == "postcombat_main":
                        break
                    else:
                        pass_res = game.act(principals[0], {"a": "pass"})
                        self.assertTrue(pass_res.ok, pass_res.summary)
                self.assertEqual(game.state.players["B"].life, life_before_b - 1)

                # Advance to end step -> intervening-if triggers and adds a +1/+1 counter.
                self._enter_step(game, active="A", phase="ending", step="end_step", phase_index=10)
                self.assertEqual(len(game.state.stack), 1)
                # Negative rollback: wrong seat attempting to pass priority fails closed.
                before_pass_hash = authoritative_state_hash(game.state)
                bad_pass = game.act("pilot:C", {"a": "pass"})
                self.assertFalse(bad_pass.ok)
                self.assertEqual(authoritative_state_hash(game.state), before_pass_hash)

                for _ in range(10):
                    principals = list(game.pending_principals())
                    if not principals or not game.state.stack:
                        break
                    pass_res = game.act(principals[0], {"a": "pass"})
                    self.assertTrue(pass_res.ok, pass_res.summary)

                self.assertEqual(game.state.cards[creature.object_id].counters.get("+1/+1"), 1)
                self.assertEqual(game.state.cards[secret_hand.object_id].zone, "hand")
                for non_c in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
                    pkt_text = json.dumps(packet_without_decision_capability(game.packet(non_c, full=True)))
                    self.assertNotIn(sentinel_ref, pkt_text)

                self.checkpoint(game)
                expected_hash = authoritative_state_hash(game.state)
                replayed = self.replay(game, load=True)
                self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_e2e_catalog_action_no_damage_no_end_step_trigger_end_step_damaged_opponent_counter(self) -> None:
        cases = (
            ("Whirling Dervish", ("Forest", "Forest"), 8131103),
            ("Dunerider Outlaw", ("Swamp", "Swamp"), 8131104),
        )
        for card_name, lands, seed in cases:
            with self.subTest(card=card_name):
                game = self.session(seed)
                for idx, land in enumerate(lands):
                    self.add(game.engine, land, seat="A", ref=f"e2e-ed0-land-{seed}-{idx}")
                creature = self._add_or_skip(game, card_name, seat="A", zone="hand", ref=f"e2e-ed0-cre-{seed}")
                self.prepare(game)

                packet = game.packet("pilot:A", full=True)
                actions = ((packet.get("decision") or {}).get("ctx") or {}).get("legal", {}).get("actions") or []
                cast_action = next(
                    (a for a in actions if a.get("action") == "cast" and a.get("card") == creature.ref),
                    None,
                )
                self.assertIsNotNone(cast_action)
                cast_res = game.act(
                    "pilot:A",
                    {"a": cast_action["action"], "card": cast_action["card"], "auto_pay": True},
                )
                self.assertTrue(cast_res.ok, cast_res.summary)
                for _ in range(10):
                    principals = list(game.pending_principals())
                    if not principals or not game.state.stack:
                        break
                    pass_res = game.act(principals[0], {"a": "pass"})
                    self.assertTrue(pass_res.ok, pass_res.summary)

                # Enter end step with 0 damage dealt -> intervening-if suppresses trigger cleanly.
                self._enter_step(game, active="A", phase="ending", step="end_step", phase_index=10)
                self.assertEqual(game.state.stack, [])
                self.assertEqual(game.state.cards[creature.object_id].counters.get("+1/+1", 0), 0)

                self.checkpoint(game)
                expected_hash = authoritative_state_hash(game.state)
                replayed = self.replay(game, load=True)
                self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)


if __name__ == "__main__":
    unittest.main()
