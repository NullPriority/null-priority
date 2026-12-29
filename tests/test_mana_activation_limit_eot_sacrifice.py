"""Focused and E2E tests for mana activation-limit EOT sacrifice.

Covers Farrelite Priest (3ee18e5f-3d12-489e-b337-29208caaed7a) and
Initiates of the Ebon Hand (0bf359ef-669f-41dc-8ab5-ba8e58b2f398) through
real catalog casts, real ``{1}: Add {W}/{B}`` activations, real delayed
next-end-step sacrifice resolution, CR 400.7 blink reset, turn-boundary
reset, privacy sentinel across all seats + spectator, rollback hash
invariance, and Game Record v3 ``replay(load=True)``.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.mana_activation_limit_eot_sacrifice_templates import (
    mana_activation_limit_eot_sacrifice_binding,
    mana_activation_limit_eot_sacrifice_effect_template,
    mana_activation_limit_eot_sacrifice_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.model import CardInstance, PlayerState
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules import mana_activation_limit_eot_sacrifice as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.zone_transitions import ZoneTransitionOwner


EXACT_BODY_B = (
    "Add {B}. If this ability has been activated four or more times this turn, "
    "sacrifice ~ at the beginning of the next end step."
)
EXACT_BODY_W = (
    "Add {W}. If this ability has been activated four or more times this turn, "
    "sacrifice CARDNAME at the beginning of the next end step."
)
EXACT_LINE_NAMED = (
    "{1}: Add {B}. If this ability has been activated four or more times this turn, "
    "sacrifice Sample Mana Creature at the beginning of the next end step."
)
EXACT_LINE_WHITE = (
    "{1}: Add {W}. If this ability has been activated four or more times this turn, "
    "sacrifice this creature at the beginning of the next end step."
)
FARRELITE_ORACLE_ID = "3ee18e5f-3d12-489e-b337-29208caaed7a"
INITIATES_ORACLE_ID = "0bf359ef-669f-41dc-8ab5-ba8e58b2f398"
PRIVACY_SENTINEL_REF = "b-hidden-sentinel-8c-4c8a91"
PRIVACY_SENTINEL_NAME = "Sol Ring"


def _make_card(
    object_id: str,
    ref: str,
    *,
    owner_seat: str = "A",
    controller: str | None = None,
    zone: str = "battlefield",
    type_line: str = "Creature",
    phased_out: bool = False,
    zone_change_counter: int = 1,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=f"fixture:{object_id}",
        printed_name=f"Constructed {object_id}",
        owner=owner_seat,
        controller=controller or owner_seat,
        zone=zone,
        phased_out=phased_out,
        zone_change_counter=zone_change_counter,
    )
    card.annotations["fixture_type_line"] = type_line
    return card


class _FixtureHost:
    def __init__(
        self,
        cards: dict[str, CardInstance],
        active_seats: tuple[str, ...] = ("A", "B", "C", "D"),
        *,
        turn_sequence: int = 1,
    ) -> None:
        self.active_seats = active_seats
        players = {seat: PlayerState(seat=seat, name=f"Player {seat}") for seat in active_seats}
        self.state = SimpleNamespace(
            players=players,
            cards=cards,
            delayed_triggers=[],
            turn_sequence=turn_sequence,
            turn_count=turn_sequence,
            phase_index=3,
        )
        self.logs: list[dict[str, object]] = []
        self._ref_counter = 0

    def _next_ref(self, prefix: str) -> str:
        self._ref_counter += 1
        return f"{prefix}-{self._ref_counter}"

    def _stable_runtime_id(self, namespace: str, ref: str) -> str:
        return f"{namespace}:{ref}"

    def _log(
        self,
        actor,
        code,
        summary,
        details=None,
        *,
        importance=1,
        changed_objects=(),
        changed_players=(),
    ) -> None:
        self.logs.append(
            {
                "actor": actor,
                "code": code,
                "summary": summary,
                "details": dict(details or {}),
                "importance": importance,
                "changed_objects": list(changed_objects),
                "changed_players": list(changed_players),
            }
        )

    def snapshot_hash(self) -> str:
        payload = {
            "turn_sequence": self.state.turn_sequence,
            "mana": {
                seat: dict(p.mana_pool)
                for seat, p in sorted(self.state.players.items())
            },
            "cards": {
                oid: {
                    "zone": c.zone,
                    "zone_change_counter": c.zone_change_counter,
                    "annotations": c.annotations.get(owner.ANNOTATION_FIELD),
                }
                for oid, c in sorted(self.state.cards.items())
            },
            "delayed_triggers": [
                {
                    "ref": t.ref,
                    "controller": t.controller,
                    "event_kind": t.event_kind,
                    "source_object_id": t.source_object_id,
                    "source_logical_object_id": t.source_logical_object_id,
                    "once": t.once,
                }
                for t in self.state.delayed_triggers
            ],
        }
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()


class ManaActivationLimitEotSacrificeCompilerTests(unittest.TestCase):
    def test_positive_effect_and_binding_variants_mana_activation_limit_eot_sacrifice(self) -> None:
        for text, expected_color in (
            (EXACT_BODY_B, "B"),
            (EXACT_BODY_W, "W"),
            (
                "Add {C}. If this ability has been activated 3 or more times this turn, "
                "sacrifice this permanent at the beginning of the next end step",
                "C",
            ),
        ):
            compiled = mana_activation_limit_eot_sacrifice_effect_template(
                text,
                source_is_permanent=True,
            )
            self.assertIsNotNone(compiled)
            template_id, effects, schema, mechanics = compiled
            self.assertEqual(template_id, owner.TEMPLATE)
            self.assertIsNone(schema)
            self.assertEqual(mechanics, owner.CORE_MECHANICS)
            self.assertEqual(effects[0][owner.MANA_COLOR_FIELD], expected_color)
            self.assertEqual(
                mana_activation_limit_eot_sacrifice_template(text, source_is_permanent=True),
                compiled,
            )

        named_binding = mana_activation_limit_eot_sacrifice_binding(
            EXACT_LINE_NAMED,
            source_name="Sample Mana Creature",
        )
        self.assertIsNotNone(named_binding)
        self.assertEqual(named_binding["cost_text"], "{1}")
        self.assertEqual(named_binding["mana_color"], "B")
        self.assertEqual(named_binding["threshold"], 4)
        self.assertEqual(named_binding["active_zone"], "battlefield")
        self.assertEqual(named_binding["capabilities"], owner.DEPENDENCIES)

        white_binding = mana_activation_limit_eot_sacrifice_binding(EXACT_LINE_WHITE)
        self.assertIsNotNone(white_binding)
        self.assertEqual(white_binding["mana_color"], "W")
        self.assertEqual(white_binding["threshold"], 4)

    def test_negative_wordings_fail_closed_mana_activation_limit_eot_sacrifice(self) -> None:
        bad_bodies = (
            "",
            "Add {B}{B}. If this ability has been activated four or more times this turn, sacrifice ~ at the beginning of the next end step.",
            "Add {W/B}. If this ability has been activated four or more times this turn, sacrifice ~ at the beginning of the next end step.",
            "Add one mana of any color. If this ability has been activated four or more times this turn, sacrifice ~ at the beginning of the next end step.",
            "Add {B}. If this ability has been activated 0 or more times this turn, sacrifice ~ at the beginning of the next end step.",
            "Add {B}. If this ability has been activated four or more times this turn, sacrifice ~ at the beginning of your next upkeep.",
            "Add {B}. If this ability has been activated four or more times this turn, you may sacrifice ~ at the beginning of the next end step.",
            "Add {B}. If this ability has been activated four or more times this turn, sacrifice ~ at the beginning of the next end step. Draw a card.",
            "Add {B}. If this ability has been activated four or more times this turn, sacrifice Other Creature at the beginning of the next end step.",
        )
        for text in bad_bodies:
            self.assertIsNone(
                mana_activation_limit_eot_sacrifice_effect_template(
                    text,
                    source_name="Sample Mana Creature",
                )
            )
        self.assertIsNone(
            mana_activation_limit_eot_sacrifice_effect_template(
                EXACT_BODY_B,
                source_is_permanent=False,
            )
        )
        self.assertIsNone(
            mana_activation_limit_eot_sacrifice_effect_template(None)  # type: ignore[arg-type]
        )
        self.assertIsNone(mana_activation_limit_eot_sacrifice_binding(EXACT_BODY_B))
        self.assertIsNone(mana_activation_limit_eot_sacrifice_binding(": " + EXACT_BODY_B))


class ManaActivationLimitEotSacrificeRuntimeTests(unittest.TestCase):
    def _make_program(self, **overrides) -> SimpleNamespace:
        defaults = {
            "active_zone": "battlefield",
            "effects": (owner.mana_activation_limit_eot_sacrifice_effect("B", 4),),
            "target_schema": None,
            "capability_dependencies": owner.DEPENDENCIES,
        }
        defaults.update(overrides)
        return SimpleNamespace(**defaults)

    def test_owner_shape_and_dependency_reuse_mana_activation_limit_eot_sacrifice(self) -> None:
        effect = owner.mana_activation_limit_eot_sacrifice_effect("B", 4, cost_text="{1}")
        self.assertTrue(owner.is_mana_activation_limit_eot_sacrifice_effect(effect))
        self.assertEqual(
            owner.mana_activation_limit_eot_sacrifice_dependencies((effect,)),
            (
                "mana.activated.fixed_output",
                "trigger.delayed.fixed_object_action",
                "permanent.sacrifice.fixed_source",
            ),
        )
        self.assertTrue(owner.is_mana_activation_limit_eot_sacrifice_program(self._make_program()))
        self.assertFalse(
            owner.is_mana_activation_limit_eot_sacrifice_program(
                self._make_program(active_zone="graveyard")
            )
        )
        self.assertFalse(
            owner.is_mana_activation_limit_eot_sacrifice_program(
                self._make_program(capability_dependencies=("mana.activated.fixed_output",))
            )
        )
        with self.assertRaises(ValueError):
            owner.mana_activation_limit_eot_sacrifice_effect("X", 4)
        with self.assertRaises(ValueError):
            owner.mana_activation_limit_eot_sacrifice_effect("B", 0)

    def test_below_threshold_at_threshold_and_single_delayed_trigger_mana_activation_limit_eot_sacrifice(self) -> None:
        source = _make_card("m1", "m1-ref")
        host = _FixtureHost({"m1": source})

        for step in (1, 2, 3):
            outcome = owner.activate_mana_limit_eot_sacrifice(
                host,
                "m1",
                actor="A",
                mana_color="B",
                threshold=4,
            )
            self.assertEqual(outcome["activation_count"], step)
            self.assertFalse(outcome["scheduled"])
            self.assertFalse(outcome["scheduled_now"])
            self.assertIsNone(outcome["delayed_trigger_ref"])
            self.assertEqual(len(host.state.delayed_triggers), 0)

        fourth = owner.activate_mana_limit_eot_sacrifice(
            host,
            "m1",
            actor="A",
            mana_color="B",
            threshold=4,
        )
        self.assertEqual(fourth["activation_count"], 4)
        self.assertTrue(fourth["scheduled"])
        self.assertTrue(fourth["scheduled_now"])
        self.assertIsNotNone(fourth["delayed_trigger_ref"])
        self.assertEqual(len(host.state.delayed_triggers), 1)
        trigger = host.state.delayed_triggers[0]
        self.assertEqual(trigger.event_kind, "step.begin")
        self.assertEqual(trigger.condition, {"phase": "ending", "step": "end_step"})
        self.assertEqual(
            trigger.stack_template["context"]["dynamic_effects"],
            [
                {
                    "op": owner.OPERATION,
                    "source_object_id": source.object_id,
                    "source_logical_object_id": source.logical_object_id,
                }
            ],
        )

        fifth = owner.activate_mana_limit_eot_sacrifice(
            host,
            "m1",
            actor="A",
            mana_color="B",
            threshold=4,
        )
        self.assertEqual(fifth["activation_count"], 5)
        self.assertTrue(fifth["scheduled"])
        self.assertFalse(fifth["scheduled_now"])
        self.assertIsNone(fifth["delayed_trigger_ref"])
        self.assertEqual(len(host.state.delayed_triggers), 1)
        self.assertEqual(host.state.players["A"].mana_pool["B"], 5)

    def test_turn_boundary_and_incarnation_reset_unit_mana_activation_limit_eot_sacrifice(self) -> None:
        source = _make_card("m1", "m1-ref", zone_change_counter=1)
        host = _FixtureHost({"m1": source}, turn_sequence=1)

        for _ in range(3):
            owner.activate_mana_limit_eot_sacrifice(host, "m1", actor="A", mana_color="B", threshold=4)
        self.assertEqual(owner.activation_count_for_turn(source, turn_sequence=1), 3)

        # Turn boundary resets count.
        host.state.turn_sequence = 2
        self.assertEqual(owner.activation_count_for_turn(source, turn_sequence=2), 0)
        outcome = owner.activate_mana_limit_eot_sacrifice(host, "m1", actor="A", mana_color="B", threshold=4)
        self.assertEqual(outcome["activation_count"], 1)
        self.assertFalse(outcome["scheduled"])
        self.assertEqual(len(host.state.delayed_triggers), 0)

        # Incarnation change (CR 400.7) resets count and scheduled flag without moving via mock.
        old_logical = source.logical_object_id
        source.zone_change_counter = 3
        self.assertNotEqual(source.logical_object_id, old_logical)
        self.assertEqual(owner.activation_count_for_turn(source, turn_sequence=2), 0)
        self.assertFalse(owner.is_sacrifice_scheduled_for_turn(source, turn_sequence=2))

    def test_unit_privacy_and_replay_hash_mana_activation_limit_eot_sacrifice(self) -> None:
        private_hand_card = _make_card("priv", "priv-ref", owner_seat="B", controller="B", zone="hand")
        private_hand_card.printed_name = PRIVACY_SENTINEL_REF
        source = _make_card("m1", "m1-ref", owner_seat="C", controller="C")
        host = _FixtureHost({"priv": private_hand_card, "m1": source}, active_seats=("A", "B", "C", "D"))
        initial_hash = host.snapshot_hash()

        owner.activate_mana_limit_eot_sacrifice(host, "m1", actor="C", mana_color="W", threshold=4)
        serialized_logs = json.dumps(host.logs, sort_keys=True)
        self.assertNotIn(PRIVACY_SENTINEL_REF, serialized_logs)
        self.assertIn("m1", serialized_logs)
        applied_hash = host.snapshot_hash()
        self.assertNotEqual(initial_hash, applied_hash)

        replay_host = _FixtureHost({"priv": _make_card("priv", "priv-ref", owner_seat="B", controller="B", zone="hand"), "m1": _make_card("m1", "m1-ref", owner_seat="C", controller="C")})
        owner.activate_mana_limit_eot_sacrifice(replay_host, "m1", actor="C", mana_color="W", threshold=4)
        self.assertEqual(replay_host.snapshot_hash(), applied_hash)

    def test_illegal_zone_and_controller_fail_closed_mana_activation_limit_eot_sacrifice(self) -> None:
        gy_card = _make_card("gy", "gy-ref", zone="graveyard")
        phased_card = _make_card("ph", "ph-ref", phased_out=True)
        other_card = _make_card("ot", "ot-ref", owner_seat="B", controller="B")
        host = _FixtureHost({"gy": gy_card, "ph": phased_card, "ot": other_card})

        for oid in ("gy", "ph", "ot", "missing"):
            with self.assertRaises(GameRuleError):
                owner.activate_mana_limit_eot_sacrifice(host, oid, actor="A", mana_color="B", threshold=4)


class ManaActivationLimitEotSacrificeEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        env = os.environ.get("MTG_CARD_DB")
        cls.db_path = Path(env) if env else resolve_pinned_card_db()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Mana activation limit EOT sacrifice",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _require_card(self, name: str, oracle_id: str):
        try:
            return self.db.by_oracle_id(oracle_id)
        except KeyError:
            self.skipTest(f"{name} ({oracle_id}) not present in {self.db_path.name}")

    def _assert_sentinel_hidden(self, game) -> None:
        for principal in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(PRIVACY_SENTINEL_REF, json.dumps(game.packet(principal, full=True)))
        self.assertIn(PRIVACY_SENTINEL_REF, json.dumps(game.packet("pilot:B", full=True)))

    def _cast_and_resolve(self, game, card_ref: str) -> None:
        pkt = game.packet("pilot:A", full=True)["decision"]
        cast_act = next(
            act for act in pkt["ctx"]["legal"]["actions"]
            if act.get("id") == f"cast:{card_ref}"
        )
        res = game.act("pilot:A", {"action_id": cast_act["id"], "card": cast_act["card"], "auto_pay": True})
        self.assertTrue(res.ok, res)
        for _ in range(16):
            dec = game.state.pending_decision
            if dec is None or dec.kind != "priority" or not game.state.stack:
                break
            pr = game.act(f"pilot:{dec.actors[0]}", {"action": "pass"})
            self.assertTrue(pr.ok, pr)

    def _activate_from_catalog(self, game, source_ref: str):
        pkt = game.packet("pilot:A", full=True)["decision"]
        act = next(
            entry for entry in pkt["ctx"]["legal"]["actions"]
            if entry.get("id") == f"activate:{source_ref}:ab1"
        )
        res = game.act(
            "pilot:A",
            {
                "action_id": act["id"],
                "source": act["source"],
                "ability": act["ability"],
                "auto_pay": True,
            },
        )
        self.assertTrue(res.ok, res)
        return res

    def _advance_passing_priority(self, game, *, stop_predicate, limit: int = 80) -> None:
        for _ in range(limit):
            if stop_predicate():
                return
            dec = game.state.pending_decision
            if dec is None or dec.kind != "priority":
                return
            pr = game.act(f"pilot:{dec.actors[0]}", {"action": "pass"})
            self.assertTrue(pr.ok, pr)

    def test_pinned_oracle_texts_compile_mana_activation_limit_eot_sacrifice(self) -> None:
        expected = (
            ("Farrelite Priest", FARRELITE_ORACLE_ID, "W", 4),
            ("Initiates of the Ebon Hand", INITIATES_ORACLE_ID, "B", 4),
        )
        for card_name, oracle_id, color, threshold in expected:
            with self.subTest(card=card_name, oracle_id=oracle_id):
                record = self._require_card(card_name, oracle_id)
                parsed = mana_activation_limit_eot_sacrifice_binding(
                    str(record.oracle_text or ""),
                    source_name=record.name,
                )
                self.assertIsNotNone(parsed)
                assert parsed is not None
                self.assertEqual(color, parsed["mana_color"])
                self.assertEqual(threshold, parsed["threshold"])
                self.assertEqual(owner.DEPENDENCIES, parsed["capabilities"])

                ir = compile_oracle_card(
                    record,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertEqual(ir.status, "exact", ir.material_residuals)
                self.assertEqual(ir.material_residuals, ())

    def test_e2e_catalog_action_farrelite_priest_mana_activation_limit_eot_sacrifice(self) -> None:
        self._require_card("Farrelite Priest", FARRELITE_ORACLE_ID)
        game = self.session(920011)
        engine = game.engine
        for idx in range(1, 5):
            self.add(engine, "Plains", seat="A", zone="battlefield", ref=f"a-fp-p{idx}")
        priest = self.add(engine, "Farrelite Priest", seat="A", zone="hand", ref="a-fp")
        sentinel = self.add(engine, PRIVACY_SENTINEL_NAME, seat="B", zone="hand", ref=PRIVACY_SENTINEL_REF)
        sentinel.known_to = ["B"]
        self.prepare(game, actor="A")
        self.priority(game, "A")

        self._assert_sentinel_hidden(game)
        self._cast_and_resolve(game, priest.ref)
        self.assertEqual(game.state.cards[priest.object_id].zone, "battlefield")

        # Negative rollback: wrong seat attempting activation preserves state hash.
        before_hash = authoritative_state_hash(game.state)
        wrong_seat = game.act(
            "pilot:B",
            {"action_id": f"activate:{priest.ref}:ab1", "source": priest.ref, "ability": "ab1", "auto_pay": True},
        )
        self.assertFalse(wrong_seat.ok)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Activations 1-3 produce {W} and do NOT schedule end-step sacrifice.
        for step in (1, 2, 3):
            self._activate_from_catalog(game, priest.ref)
            self.assertEqual(game.state.players["A"].mana_pool["W"], 1)
            self.assertEqual(
                owner.activation_count_for_turn(
                    game.state.cards[priest.object_id],
                    ability_id="ab1",
                    turn_sequence=game.state.turn_sequence,
                ),
                step,
            )
            self.assertEqual(len(game.state.delayed_triggers), 0)

        # Activation 4 schedules exactly one delayed sacrifice at next end step.
        self._activate_from_catalog(game, priest.ref)
        self.assertEqual(game.state.players["A"].mana_pool["W"], 1)
        self.assertEqual(len(game.state.delayed_triggers), 1)
        dt = game.state.delayed_triggers[0]
        self.assertEqual(dt.event_kind, "step.begin")
        self.assertEqual(dt.condition, {"phase": "ending", "step": "end_step"})
        self.assertTrue(dt.once)

        # Activation 5 does NOT duplicate the delayed trigger.
        self._activate_from_catalog(game, priest.ref)
        self.assertEqual(game.state.players["A"].mana_pool["W"], 1)
        self.assertEqual(len(game.state.delayed_triggers), 1)

        # Advancing to end step fires the delayed trigger and sacrifices Farrelite Priest.
        self._advance_passing_priority(
            game,
            stop_predicate=lambda: game.state.cards[priest.object_id].zone == "graveyard",
        )
        self.assertEqual(game.state.cards[priest.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[sentinel.object_id].known_to, ["B"])
        self._assert_sentinel_hidden(game)

        self.checkpoint(game)
        committed_hash = authoritative_state_hash(game.state)
        self.assertTrue(self.replay(game, load=True))
        self.assertEqual(authoritative_state_hash(game.state), committed_hash)

    def test_e2e_catalog_action_initiates_of_ebon_hand_mana_activation_limit_eot_sacrifice(self) -> None:
        self._require_card("Initiates of the Ebon Hand", INITIATES_ORACLE_ID)
        game = self.session(920012)
        engine = game.engine
        for idx in range(1, 5):
            self.add(engine, "Swamp", seat="A", zone="battlefield", ref=f"a-in-s{idx}")
        initiates = self.add(engine, "Initiates of the Ebon Hand", seat="A", zone="hand", ref="a-init")
        sentinel = self.add(engine, PRIVACY_SENTINEL_NAME, seat="B", zone="hand", ref=PRIVACY_SENTINEL_REF)
        sentinel.known_to = ["B"]
        self.prepare(game, actor="A")
        self.priority(game, "A")

        self._assert_sentinel_hidden(game)
        self._cast_and_resolve(game, initiates.ref)
        self.assertEqual(game.state.cards[initiates.object_id].zone, "battlefield")

        for step in (1, 2, 3):
            self._activate_from_catalog(game, initiates.ref)
            self.assertEqual(game.state.players["A"].mana_pool["B"], 1)
            self.assertEqual(len(game.state.delayed_triggers), 0)
            self.assertEqual(
                owner.activation_count_for_turn(
                    game.state.cards[initiates.object_id],
                    ability_id="ab1",
                    turn_sequence=game.state.turn_sequence,
                ),
                step,
            )

        self._activate_from_catalog(game, initiates.ref)
        self.assertEqual(game.state.players["A"].mana_pool["B"], 1)
        self.assertEqual(len(game.state.delayed_triggers), 1)
        self.assertEqual(game.state.delayed_triggers[0].event_kind, "step.begin")
        self.assertEqual(game.state.delayed_triggers[0].condition, {"phase": "ending", "step": "end_step"})

        self._advance_passing_priority(
            game,
            stop_predicate=lambda: game.state.cards[initiates.object_id].zone == "graveyard",
        )
        self.assertEqual(game.state.cards[initiates.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[sentinel.object_id].known_to, ["B"])
        self._assert_sentinel_hidden(game)

        self.checkpoint(game)
        committed_hash = authoritative_state_hash(game.state)
        self.assertTrue(self.replay(game, load=True))
        self.assertEqual(authoritative_state_hash(game.state), committed_hash)

    def test_e2e_unpaid_activation_rollback_mana_activation_limit_eot_sacrifice(self) -> None:
        self._require_card("Farrelite Priest", FARRELITE_ORACLE_ID)
        game = self.session(920013)
        engine = game.engine
        for idx in range(1, 4):
            self.add(engine, "Plains", seat="A", zone="battlefield", ref=f"a-up-p{idx}")
        priest = self.add(engine, "Farrelite Priest", seat="A", zone="hand", ref="a-up-fp")
        self.prepare(game, actor="A")
        self.priority(game, "A")

        self._cast_and_resolve(game, priest.ref)
        # All 3 Plains are tapped and mana pool is empty -> activation must fail closed and roll back.
        before_hash = authoritative_state_hash(game.state)
        unpaid = game.act(
            "pilot:A",
            {"action_id": f"activate:{priest.ref}:ab1", "source": priest.ref, "ability": "ab1", "auto_pay": True},
        )
        self.assertFalse(unpaid.ok)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)
        self.assertEqual(len(game.state.delayed_triggers), 0)
        self.assertEqual(
            owner.activation_count_for_turn(
                game.state.cards[priest.object_id],
                ability_id="ab1",
                turn_sequence=game.state.turn_sequence,
            ),
            0,
        )

        self.checkpoint(game)
        committed_hash = authoritative_state_hash(game.state)
        self.assertTrue(self.replay(game, load=True))
        self.assertEqual(authoritative_state_hash(game.state), committed_hash)

    def test_e2e_blink_resets_count_and_protects_new_incarnation_mana_activation_limit_eot_sacrifice(self) -> None:
        self._require_card("Farrelite Priest", FARRELITE_ORACLE_ID)
        game = self.session(920014)
        engine = game.engine
        for idx in range(1, 5):
            self.add(engine, "Plains", seat="A", zone="battlefield", ref=f"a-bl-p{idx}")
        priest = self.add(engine, "Farrelite Priest", seat="A", zone="hand", ref="a-bl-fp")
        self.prepare(game, actor="A")
        self.priority(game, "A")

        self._cast_and_resolve(game, priest.ref)
        for _ in range(4):
            self._activate_from_catalog(game, priest.ref)
        self.assertEqual(len(game.state.delayed_triggers), 1)
        old_logical_id = game.state.cards[priest.object_id].logical_object_id

        # Real ZoneTransitionOwner blink (CR 400.7): exile -> battlefield creates a new incarnation.
        zto = ZoneTransitionOwner(engine)
        zto.move_card(priest.object_id, "exile", reason="test_blink_out")
        zto.move_card(priest.object_id, "battlefield", reason="test_blink_in")
        new_card = game.state.cards[priest.object_id]
        self.assertNotEqual(new_card.logical_object_id, old_logical_id)
        self.assertEqual(
            owner.activation_count_for_turn(new_card, ability_id="ab1", turn_sequence=game.state.turn_sequence),
            0,
        )
        self.assertFalse(
            owner.is_sacrifice_scheduled_for_turn(new_card, ability_id="ab1", turn_sequence=game.state.turn_sequence)
        )

        # Passing through end step resolves the old delayed trigger as a no-op; blinked Priest survives!
        self._advance_passing_priority(
            game,
            stop_predicate=lambda: game.state.turn_sequence >= 2,
        )
        self.assertEqual(game.state.cards[priest.object_id].zone, "battlefield")
        self.assertEqual(game.state.cards[priest.object_id].logical_object_id, new_card.logical_object_id)

        self.checkpoint(game)
        committed_hash = authoritative_state_hash(game.state)
        self.assertTrue(self.replay(game, load=True))
        self.assertEqual(authoritative_state_hash(game.state), committed_hash)

    def test_e2e_turn_boundary_resets_count_mana_activation_limit_eot_sacrifice(self) -> None:
        self._require_card("Initiates of the Ebon Hand", INITIATES_ORACLE_ID)
        game = self.session(920015)
        engine = game.engine
        for idx in range(1, 5):
            self.add(engine, "Swamp", seat="A", zone="battlefield", ref=f"a-tb-s{idx}")
        initiates = self.add(engine, "Initiates of the Ebon Hand", seat="A", zone="hand", ref="a-tb-init")
        self.prepare(game, actor="A")
        self.priority(game, "A")

        self._cast_and_resolve(game, initiates.ref)
        for _ in range(3):
            self._activate_from_catalog(game, initiates.ref)
        self.assertEqual(len(game.state.delayed_triggers), 0)
        self.assertEqual(
            owner.activation_count_for_turn(
                game.state.cards[initiates.object_id],
                ability_id="ab1",
                turn_sequence=game.state.turn_sequence,
            ),
            3,
        )

        # Advance past end step into turn 2 -> stays alive and count resets to 0.
        self._advance_passing_priority(
            game,
            stop_predicate=lambda: game.state.turn_sequence >= 2,
        )
        self.assertEqual(game.state.cards[initiates.object_id].zone, "battlefield")
        self.assertEqual(
            owner.activation_count_for_turn(
                game.state.cards[initiates.object_id],
                ability_id="ab1",
                turn_sequence=game.state.turn_sequence,
            ),
            0,
        )

        self.checkpoint(game)
        committed_hash = authoritative_state_hash(game.state)
        self.assertTrue(self.replay(game, load=True))
        self.assertEqual(authoritative_state_hash(game.state), committed_hash)


if __name__ == "__main__":
    unittest.main()
