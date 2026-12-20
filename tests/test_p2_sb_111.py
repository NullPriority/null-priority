"""Stage B real CommanderEngine tests for P2 Batch 3 ``p2-sb-111`` (``p2-b3-51``).

Covers 2 cards:
1. Vivien's Stampede (``b0700c79-f948-4235-ad87-f8c6079a368a``, NCC)
   - ``Each creature you control gains vigilance, trample, and melee until end
     of turn.``
   - ``At the beginning of the next main phase this turn, draw a card for each
     player who was dealt combat damage this turn.``
2. Zndrsplt's Judgment (``7aacfc42-be6c-46a8-b474-f43a1b6b2ef8``, BBD)
   - ``For each player, choose friend or foe. Each friend creates a token
     that's a copy of a creature they control. Each foe returns a creature they
     control to its owner's hand.``
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig
from quorune.rules.capabilities import (
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_runtime.bounce_exile_vivien_zndrsplt_runtime import (
    P2_B3_51_OPS,
    VIVIEN_STAMPEDE_DELAYED_DRAW_ANNOTATION_KIND,
    VIVIEN_STAMPEDE_DELAYED_DRAW_CAPABILITY,
    VIVIEN_STAMPEDE_DELAYED_DRAW_OP,
    VIVIEN_STAMPEDE_GRANT_CAPABILITY,
    VIVIEN_STAMPEDE_GRANT_OP,
    VIVIEN_STAMPEDE_GRANTED_KEYWORDS,
    VIVIEN_STAMPEDE_NAME,
    VIVIEN_STAMPEDE_ORACLE_ID,
    ZNDRSPLTS_JUDGMENT_CAPABILITY,
    ZNDRSPLTS_JUDGMENT_NAME,
    ZNDRSPLTS_JUDGMENT_OP,
    ZNDRSPLTS_JUDGMENT_ORACLE_ID,
    ViviensStampedeDelayedDrawIntent,
    ViviensStampedeGrantIntent,
    ZndrspltsJudgmentIntent,
    apply_melee_trigger_bonus,
    bind_p2_b3_51_effect,
    card_has_melee,
    execute_p2_b3_51_intent,
    melee_pump_amount,
    players_dealt_combat_damage_this_turn,
)
from quorune.semantics import SemanticRegistry

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_51.json"
_GRIZZLY_BEARS_ORACLE_ID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
_HILL_GIANT_ORACLE_ID = "342199e0-15b6-4824-83da-25caef2592b3"
_RAVENOUS_BALOTH_ORACLE_ID = "ee771e66-72f8-480f-9920-92c68ab93c3b"
_ISAMARU_ORACLE_ID = "cfb756dd-6fe1-430a-8f04-8b10cac62a86"
_TARGET_ORACLE_IDS = (VIVIEN_STAMPEDE_ORACLE_ID, ZNDRSPLTS_JUDGMENT_ORACLE_ID)


def _cloned_registry_with_sb111_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition"
    )
    for cap_id in (
        VIVIEN_STAMPEDE_GRANT_CAPABILITY,
        VIVIEN_STAMPEDE_DELAYED_DRAW_CAPABILITY,
        ZNDRSPLTS_JUDGMENT_CAPABILITY,
    ):
        row = copy.deepcopy(tmpl)
        row.update(
            id=cap_id,
            dependencies=[],
            dependency_fail_closed_status="passed",
            dependency_fail_closed_rationale="",
            status="trusted",
            blockers=[],
        )
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _build_engine(
    db: CardDatabase,
    *,
    seats: tuple[str, ...] = ("A", "B"),
    seed: int = 11101,
) -> CommanderEngine:
    deck = DeckDefinition(
        "P2 SB111 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ("Isamaru, Hound of Konda",),
    )
    decks = {seat: deck for seat in seats}
    trusted_reg = _cloned_registry_with_sb111_trusted()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=trusted_reg,
        capability_profile="commander_review",
    )
    return CommanderEngine.create(
        db,
        decks,
        first_player=seats[0],
        config=GameConfig(seed=seed),
        semantics=sem,
    )


def _add_card(
    engine: CommanderEngine,
    *,
    ref: str,
    oracle_id: str,
    printed_name: str,
    owner: str,
    controller: str | None = None,
    zone: str = "battlefield",
    type_line: str = "Creature — Beast",
    power: int = 3,
    toughness: int = 3,
    colors: list[str] | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller or owner
    ann = dict(annotations or {})
    ann.setdefault("type_line", type_line)
    ann.setdefault("power", power)
    ann.setdefault("toughness", toughness)
    ann.setdefault("colors", list(colors or ["G"]))
    card = CardInstance(
        object_id=ref,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        owner=owner,
        controller=ctrl,
        zone=zone,
    )
    card.annotations = ann
    engine.state.cards[card.object_id] = card
    engine.state.players[ctrl].zones.setdefault(zone, []).append(card.object_id)
    return card


class _FakeQuery:
    def __init__(self, engine: CommanderEngine) -> None:
        self._engine = engine

    def objects(self, *, zones: tuple[str, ...] = ("battlefield",), controller: str | None = None):
        rows = []
        for card in self._engine.state.cards.values():
            if card.zone not in zones:
                continue
            if controller is not None and card.controller != controller:
                continue
            ann = getattr(card, "annotations", {}) or {}
            rows.append(
                SimpleNamespace(
                    object_id=card.object_id,
                    ref=card.ref,
                    controller=card.controller,
                    owner=card.owner,
                    zone=card.zone,
                    type_line=ann.get("type_line", ""),
                    annotations=ann,
                )
            )
        return rows


class P2Sb111WireAndRegistryTests(unittest.TestCase):
    def test_wire_spec_loads_and_has_no_oracle_ids_p2_sb_111(self) -> None:
        raw_text = _WIRE_SPEC_PATH.read_text(encoding="utf-8")
        self.assertNotIn("oracle_id", raw_text)
        self.assertNotIn("oracle_text_hash", raw_text)
        spec = json.loads(raw_text)
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)

        handlers = load_p2_wire_spec_handlers()
        face_names = {fn for h in handlers for fn in h.face_names}
        self.assertIn(VIVIEN_STAMPEDE_NAME, face_names)
        self.assertIn(ZNDRSPLTS_JUDGMENT_NAME, face_names)

    def test_choice_registry_and_program_registration(self) -> None:
        reg = default_semantic_choice_registry()
        for op in P2_B3_51_OPS:
            handler = reg.handler_for_operation(op)
            self.assertIsNotNone(handler, f"Missing choice handler for {op}")

        db = CardDatabase(resolve_pinned_card_db())
        engine = _build_engine(db)
        self.assertIsNotNone(engine.state)

    def test_bind_p2_b3_51_effect_validates_version(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        engine = _build_engine(db, seats=("A", "B", "C"))
        item = SimpleNamespace(controller="A", source_ref="spell-1", ref="spell-1")

        bound_grant = bind_p2_b3_51_effect(
            engine, item, {"op": VIVIEN_STAMPEDE_GRANT_OP, "p2_b3_51_version": 1}
        )
        self.assertEqual(bound_grant["_actor"], "A")
        self.assertEqual(bound_grant["_source_ref"], "spell-1")

        bound_draw = bind_p2_b3_51_effect(
            engine, item, {"op": VIVIEN_STAMPEDE_DELAYED_DRAW_OP, "p2_b3_51_version": 1}
        )
        self.assertEqual(bound_draw["_actor"], "A")
        self.assertEqual(bound_draw["_turn_sequence"], engine.state.turn_sequence)

        bound_z = bind_p2_b3_51_effect(
            engine, item, {"op": ZNDRSPLTS_JUDGMENT_OP, "p2_b3_51_version": 1}
        )
        self.assertEqual(bound_z["_actor"], "A")
        self.assertEqual(set(bound_z["_players"]), {"A", "B", "C"})

        with self.assertRaises(Exception):
            bind_p2_b3_51_effect(
                engine, item, {"op": ZNDRSPLTS_JUDGMENT_OP, "p2_b3_51_version": 99}
            )


class P2Sb111ViviensStampedeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = CardDatabase(resolve_pinned_card_db())
        self.engine = _build_engine(self.db, seats=("A", "B", "C"))

    def test_grant_locks_in_creatures_and_applies_melee_bonus(self) -> None:
        a_beast = _add_card(
            self.engine,
            ref="c-a-1",
            oracle_id=_GRIZZLY_BEARS_ORACLE_ID,
            printed_name="Grizzly Bears",
            owner="A",
            type_line="Creature — Bear",
            power=2,
            toughness=2,
        )
        b_beast = _add_card(
            self.engine,
            ref="c-b-1",
            oracle_id=_HILL_GIANT_ORACLE_ID,
            printed_name="Hill Giant",
            owner="B",
            type_line="Creature — Giant",
            power=3,
            toughness=3,
        )

        # Grant via choice handler -> AutoContinue -> execute intent
        handler = default_semantic_choice_registry().handler_for_operation(
            VIVIEN_STAMPEDE_GRANT_OP
        )
        ctx = SimpleNamespace(actor="A", state=self.engine.state, query=_FakeQuery(self.engine))
        prep = handler.prepare(
            {
                "op": VIVIEN_STAMPEDE_GRANT_OP,
                "p2_b3_51_version": 1,
                "_actor": "A",
                "_source_ref": "vs-1",
            },
            ctx,
        )
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        intent = prep.preparation_intents[0]
        self.assertIsInstance(intent, ViviensStampedeGrantIntent)

        _, result = execute_p2_b3_51_intent(self.engine, intent)
        self.assertEqual(result["affected_refs"], ("c-a-1",))
        self.assertEqual(result["keywords"], VIVIEN_STAMPEDE_GRANTED_KEYWORDS)
        self.assertTrue(result["delayed_draw_scheduled"])
        self.assertEqual(
            a_beast.annotations["granted_keywords_eot"],
            ["vigilance", "trample", "melee"],
        )
        self.assertTrue(card_has_melee(a_beast, self.engine.state.turn_sequence))
        self.assertFalse(card_has_melee(b_beast, self.engine.state.turn_sequence))

        # Creature entering AFTER resolution does not gain keywords (CR 611.2c)
        late = _add_card(
            self.engine,
            ref="c-a-late",
            oracle_id=_ISAMARU_ORACLE_ID,
            printed_name="Isamaru, Hound of Konda",
            owner="A",
            type_line="Legendary Creature — Dog",
        )
        self.assertFalse(card_has_melee(late, self.engine.state.turn_sequence))

        # Melee trigger bonus (+N/+N for N opponents attacked)
        self.assertEqual(melee_pump_amount(2), 2)
        melee_res = apply_melee_trigger_bonus(self.engine, "c-a-1", 2)
        self.assertTrue(melee_res["applied"])
        self.assertEqual(melee_res["bonus"], 2)
        self.assertEqual(a_beast.annotations["melee_power_bonus_eot"], 2)
        self.assertEqual(a_beast.annotations["melee_toughness_bonus_eot"], 2)

        no_melee = apply_melee_trigger_bonus(self.engine, "c-a-late", 2)
        self.assertFalse(no_melee["applied"])

    def test_delayed_draw_counts_distinct_combat_damaged_players_and_fires_once(self) -> None:
        # Register delayed trigger via grant
        execute_p2_b3_51_intent(
            self.engine,
            ViviensStampedeGrantIntent(actor="A", source_ref="vs-2"),
        )
        turn = self.engine.state.turn_sequence
        self.engine.state.annotations.extend(
            [
                {
                    "code": "combat_damage_dealt",
                    "combat": True,
                    "target_kind": "player",
                    "damaged_player": "B",
                    "amount": 3,
                    "turn_sequence": turn,
                },
                {
                    "code": "combat_damage_dealt",
                    "combat": True,
                    "target_kind": "player",
                    "damaged_player": "B",
                    "amount": 4,
                    "turn_sequence": turn,
                },
                {
                    "code": "combat_damage_dealt",
                    "combat": True,
                    "target_kind": "player",
                    "damaged_player": "C",
                    "amount": 1,
                    "turn_sequence": turn,
                },
                {
                    "code": "damage.dealt",
                    "combat": False,
                    "target_kind": "player",
                    "damaged_player": "A",
                    "amount": 2,
                    "turn_sequence": turn,
                },
            ]
        )
        damaged = players_dealt_combat_damage_this_turn(self.engine.state)
        self.assertEqual(damaged, ("B", "C"))

        hand_before = len(self.engine.state.players["A"].zones["hand"])
        handler = default_semantic_choice_registry().handler_for_operation(
            VIVIEN_STAMPEDE_DELAYED_DRAW_OP
        )
        ctx = SimpleNamespace(actor="A", state=self.engine.state, query=_FakeQuery(self.engine))
        prep = handler.prepare(
            {
                "op": VIVIEN_STAMPEDE_DELAYED_DRAW_OP,
                "p2_b3_51_version": 1,
                "_actor": "A",
                "_source_ref": "vs-2",
                "_turn_sequence": turn,
            },
            ctx,
        )
        intent = prep.preparation_intents[0]
        self.assertIsInstance(intent, ViviensStampedeDelayedDrawIntent)

        _, res = execute_p2_b3_51_intent(self.engine, intent)
        self.assertTrue(res["fired"])
        self.assertEqual(res["damaged_players"], ("B", "C"))
        self.assertEqual(res["drawn"], 2)
        self.assertEqual(len(self.engine.state.players["A"].zones["hand"]), hand_before + 2)

        # Fires only once per delayed trigger
        _, second = execute_p2_b3_51_intent(self.engine, intent)
        self.assertFalse(second["fired"])
        self.assertEqual(second["skipped_reason"], "already_fired")

        # Turn mismatch expires
        _, expired = execute_p2_b3_51_intent(
            self.engine,
            ViviensStampedeDelayedDrawIntent(
                actor="A",
                source_ref="vs-old",
                turn_sequence=turn - 1,
            ),
        )
        self.assertFalse(expired["fired"])
        self.assertEqual(expired["skipped_reason"], "expired_turn")

        scheduled = [
            a
            for a in self.engine.state.annotations
            if isinstance(a, dict)
            and a.get("kind") == VIVIEN_STAMPEDE_DELAYED_DRAW_ANNOTATION_KIND
            and a.get("source_ref") == "vs-2"
        ]
        self.assertTrue(scheduled and scheduled[0]["fired"] is True)


class P2Sb111ZndrspltsJudgmentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = CardDatabase(resolve_pinned_card_db())
        self.engine = _build_engine(self.db, seats=("A", "B", "C"))

    def test_friend_or_foe_full_flow_friends_before_foes_and_owner_hand(self) -> None:
        # A controls a 4/4 Beast (friend -> copy)
        _add_card(
            self.engine,
            ref="c-a-1",
            oracle_id=_RAVENOUS_BALOTH_ORACLE_ID,
            printed_name="Ravenous Baloth",
            owner="A",
            type_line="Creature — Beast",
            power=4,
            toughness=4,
            colors=["G"],
        )
        # B controls a creature owned by A (foe -> bounce to OWNER A's hand!)
        b_stolen = _add_card(
            self.engine,
            ref="c-b-stolen",
            oracle_id=_GRIZZLY_BEARS_ORACLE_ID,
            printed_name="Grizzly Bears",
            owner="A",
            controller="B",
            type_line="Creature — Bear",
            power=2,
            toughness=2,
            colors=["G"],
        )
        # C controls no creatures (friend -> skipped cleanly)

        handler = default_semantic_choice_registry().handler_for_operation(
            ZNDRSPLTS_JUDGMENT_OP
        )
        ctx = SimpleNamespace(actor="A", state=self.engine.state, query=_FakeQuery(self.engine))

        effect = {
            "op": ZNDRSPLTS_JUDGMENT_OP,
            "p2_b3_51_version": 1,
            "_actor": "A",
            "_source_ref": "zj-1",
            "_players": ("A", "B", "C"),
        }

        # Step 1: friend/foe for A -> friend
        p1 = handler.prepare(effect, ctx)
        self.assertIsInstance(p1.request.choice, ScalarChoice)
        self.assertEqual(p1.request.public_context["target_player"], "A")
        c1 = handler.complete(p1.continuation_effect, {"friend_or_foe": "friend"}, ctx)

        # Step 2: friend/foe for B -> foe
        p2 = handler.prepare(c1.prepend_effects[0], ctx)
        self.assertEqual(p2.request.public_context["target_player"], "B")
        c2 = handler.complete(p2.continuation_effect, {"friend_or_foe": "foe"}, ctx)

        # Step 3: friend/foe for C -> friend (C has 0 creatures, will be skipped)
        p3 = handler.prepare(c2.prepend_effects[0], ctx)
        self.assertEqual(p3.request.public_context["target_player"], "C")
        c3 = handler.complete(p3.continuation_effect, {"friend_or_foe": "friend"}, ctx)

        # Step 4: friend A chooses creature to copy
        p4 = handler.prepare(c3.prepend_effects[0], ctx)
        self.assertIsInstance(p4.request.choice, ObjectChoice)
        self.assertEqual(p4.request.choice.visibility, "actor_private")
        self.assertEqual(p4.request.public_context["phase"], "friend_copy")
        self.assertEqual(p4.request.public_context["target_player"], "A")

        # Reject illegal choice
        with self.assertRaises(SemanticChoiceError):
            handler.complete(p4.continuation_effect, {"copy_creature_ref": "c-b-stolen"}, ctx)
        c4 = handler.complete(p4.continuation_effect, {"copy_creature_ref": "c-a-1"}, ctx)

        # Step 5: foe B chooses creature to bounce (C was skipped automatically)
        p5 = handler.prepare(c4.prepend_effects[0], ctx)
        self.assertIsInstance(p5.request.choice, ObjectChoice)
        self.assertEqual(p5.request.choice.visibility, "actor_private")
        self.assertEqual(p5.request.public_context["phase"], "foe_bounce")
        self.assertEqual(p5.request.public_context["target_player"], "B")
        c5 = handler.complete(p5.continuation_effect, {"bounce_creature_ref": "c-b-stolen"}, ctx)

        intent = c5.intents[0]
        self.assertIsInstance(intent, ZndrspltsJudgmentIntent)
        self.assertEqual(intent.friends, ("A", "C"))
        self.assertEqual(intent.foes, ("B",))
        self.assertEqual(intent.copy_choices, (("A", "c-a-1"),))
        self.assertEqual(intent.bounce_choices, (("B", "c-b-stolen"),))

        a_hand_before = len(self.engine.state.players["A"].zones["hand"])
        _, res = execute_p2_b3_51_intent(self.engine, intent)
        self.assertEqual(res["resolution_order"], "friends_then_foes")
        self.assertEqual(len(res["created_tokens"]), 1)
        self.assertEqual(len(res["bounced_refs"]), 1)
        self.assertEqual(res["bounced_refs"][0]["owner"], "A")

        tok_ref = res["created_tokens"][0]["token_ref"]
        tok = next(c for c in self.engine.state.cards.values() if c.ref == tok_ref)
        self.assertEqual(tok.controller, "A")
        self.assertEqual(tok.zone, "battlefield")
        self.assertEqual(tok.annotations.get("copy_of_ref"), "c-a-1")

        # Stolen creature returned to owner A's hand
        self.assertEqual(b_stolen.zone, "hand")
        self.assertEqual(b_stolen.controller, "A")
        self.assertEqual(len(self.engine.state.players["A"].zones["hand"]), a_hand_before + 1)
        self.assertNotIn(
            b_stolen.object_id,
            self.engine.state.players["B"].zones.get("battlefield", []),
        )

    def test_rejects_invalid_friend_or_foe_value(self) -> None:
        handler = default_semantic_choice_registry().handler_for_operation(
            ZNDRSPLTS_JUDGMENT_OP
        )
        ctx = SimpleNamespace(actor="A", state=self.engine.state, query=_FakeQuery(self.engine))
        prep = handler.prepare(
            {
                "op": ZNDRSPLTS_JUDGMENT_OP,
                "p2_b3_51_version": 1,
                "_actor": "A",
                "_players": ("A", "B"),
            },
            ctx,
        )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"friend_or_foe": "neutral"}, ctx)


if __name__ == "__main__":
    unittest.main()
