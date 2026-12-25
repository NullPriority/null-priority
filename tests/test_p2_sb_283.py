"""Stage B tests for P2 batch p2-sb-283 (bundle p2-b6-43):
- Enlarge (405cd74a-6b44-4a80-b53c-ff1406d8ff45)
- Crypt Rats (104095ed-55e3-408e-bf70-4fe06bb16d2f)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.combat_triggers_enlarge_crypt_runtime import (
    CRYPT_RATS_CAPABILITY,
    CRYPT_RATS_EVENT,
    CRYPT_RATS_OP,
    CRYPT_RATS_ORACLE_ID,
    ENLARGE_CAPABILITY,
    ENLARGE_EVENT,
    ENLARGE_OP,
    ENLARGE_ORACLE_ID,
    CryptRatsIntent,
    EnlargeIntent,
    available_black_mana,
    can_activate_crypt_rats,
    enlarge_stat_bonus,
    has_enlarge_trample,
    legal_enlarge_targets,
    must_be_blocked_this_turn,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item

GRIZZLY_BEARS_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
LLANOWAR_ELVES_OID = "68954295-54e3-4303-a6bc-fc4547a4e3a3"

REPO_ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_43.json"


class _HostSink:
    """Minimal GameState + CardDatabase host exposing ``_log``."""

    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        seq = len(self.state.events) + 1
        self.state.events.append(
            Event(
                event_id=seq,
                revision=seq,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player,
                phase=self.state.phase,
                step=self.state.step,
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(turn_sequence: int = 3) -> GameState:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    p1.zones["battlefield"] = []
    p2.zones["battlefield"] = []
    p1.zones["graveyard"] = []
    p2.zones["graveyard"] = []
    p1.zones["stack"] = []
    p2.zones["stack"] = []
    p1.life = 40
    p2.life = 40
    p1.mana_pool = {"B": 0, "C": 0, "G": 0}
    p2.mana_pool = {"B": 0, "C": 0, "G": 0}
    state = GameState(
        game_id="test_p2_sb_283",
        config=GameConfig(seed=42),
        players={"p1": p1, "p2": p2},
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": [], "p2": []},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = turn_sequence
    state.active_player = "p1"
    state.phase = "main1"
    state.step = "main1"
    return state


def _add_card(
    state: GameState,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    owner: str,
    controller: str | None = None,
    zone: str = "battlefield",
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller or owner
    inst = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations={} if annotations is None else dict(annotations),
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = inst
    state.players[ctrl].zones.setdefault(zone, []).append(object_id)
    return inst


def _make_stack_item(
    ref: str,
    stack_id: str,
    label: str,
    kind: str,
    controller: str,
    source_object_id: str,
    effect: dict,
) -> StackItem:
    return make_effect_stack_item(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind=kind,
        controller=controller,
        source_object_id=source_object_id,
        effect=effect,
    )


class TestP2Sb283(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_p2_sb_283(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn("Enlarge", handlers)
        self.assertIn("Crypt Rats", handlers)

        enlarge_rec = self.card_db.by_oracle_id(ENLARGE_ORACLE_ID)
        rats_rec = self.card_db.by_oracle_id(CRYPT_RATS_ORACLE_ID)
        self.assertEqual(enlarge_rec.name, "Enlarge")
        self.assertEqual(rats_rec.name, "Crypt Rats")

        enlarge_exact = handlers["Enlarge"]["nodes"][0]["match"]["exact_material"]
        self.assertTrue(enlarge_rec.oracle_text.startswith(enlarge_exact))
        self.assertNotIn("(", enlarge_exact)

        rats_exact = handlers["Crypt Rats"]["nodes"][0]["match"]["exact_material"]
        self.assertEqual(rats_exact, rats_rec.oracle_text)

        registry = default_semantic_choice_registry()
        self.assertIn(ENLARGE_OP, registry.operations)
        self.assertIn(CRYPT_RATS_OP, registry.operations)
        enlarge_h = registry.handler_for_operation(ENLARGE_OP)
        rats_h = registry.handler_for_operation(CRYPT_RATS_OP)
        self.assertEqual(enlarge_h.capability, ENLARGE_CAPABILITY)
        self.assertEqual(rats_h.capability, CRYPT_RATS_CAPABILITY)
        self.assertEqual(enlarge_h.schema_version, 1)
        self.assertEqual(rats_h.schema_version, 1)

    def test_enlarge_pump_trample_must_be_blocked_and_expiry_p2_sb_283(self) -> None:
        state = _make_state(turn_sequence=3)
        host = _HostSink(state, self.card_db)
        bear = _add_card(state, "obj_bear", "ref_bear", GRIZZLY_BEARS_OID, "Grizzly Bears", "p1")
        elf = _add_card(state, "obj_elf", "ref_elf", LLANOWAR_ELVES_OID, "Llanowar Elves", "p2")
        enlarge_card = _add_card(
            state, "obj_enlarge", "ref_enlarge", ENLARGE_ORACLE_ID, "Enlarge", "p1", zone="stack"
        )

        # Any creature on battlefield is a legal target.
        self.assertEqual(legal_enlarge_targets(host), ("ref_bear", "ref_elf"))

        item = _make_stack_item(
            "stk_enlarge",
            "1",
            "Enlarge",
            "spell",
            "p1",
            enlarge_card.object_id,
            {"op": ENLARGE_OP, "player": "$controller"},
        )
        bound_item, bound_eff = _bind_original_occurrence_result(host, item, item.context["effects"][0])
        self.assertEqual(bound_eff["controller"], "p1")

        handler = default_semantic_choice_registry().handler_for_operation(ENLARGE_OP)
        prep = handler.prepare(host, bound_item, bound_eff)
        self.assertIsNotNone(prep.request)
        completion = handler.complete(host, bound_item, bound_eff, prep.request, "ref_bear")
        self.assertEqual(len(completion.intents), 1)
        self.assertIsInstance(completion.intents[0], EnlargeIntent)

        execute_creation_intent(host, completion.intents[0])
        self.assertEqual(enlarge_stat_bonus(host, bear.ref), (7, 7))
        self.assertTrue(has_enlarge_trample(host, bear.ref))
        self.assertTrue(must_be_blocked_this_turn(host, bear.ref))
        self.assertEqual(enlarge_stat_bonus(host, elf.ref), (0, 0))
        self.assertFalse(must_be_blocked_this_turn(host, elf.ref))
        self.assertEqual(state.events[-1].code, ENLARGE_EVENT)

        # Advances to next turn: end-of-turn rider expires.
        state.turn_sequence = 4
        self.assertEqual(enlarge_stat_bonus(host, bear.ref), (0, 0))
        self.assertFalse(has_enlarge_trample(host, bear.ref))
        self.assertFalse(must_be_blocked_this_turn(host, bear.ref))

    def test_enlarge_fizzles_and_auto_continues_without_targets_p2_sb_283(self) -> None:
        state = _make_state(turn_sequence=1)
        host = _HostSink(state, self.card_db)
        item = _make_stack_item(
            "stk_enlarge_empty",
            "2",
            "Enlarge",
            "spell",
            "p1",
            "obj_enlarge",
            {"op": ENLARGE_OP, "controller": "p1", "source_ref": "ref_enlarge"},
        )
        handler = default_semantic_choice_registry().handler_for_operation(ENLARGE_OP)
        prep = handler.prepare(host, item, item.context["effects"][0])
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

        # Direct execution fizzles cleanly if target left the battlefield.
        execute_creation_intent(
            host,
            EnlargeIntent(
                controller="p1",
                source_ref="ref_enlarge",
                target_ref="ref_gone",
                turn_sequence=1,
            ),
        )
        self.assertTrue(state.events[-1].details["fizzled"])
        self.assertFalse(state.events[-1].details["applied"])

    def test_crypt_rats_black_only_mana_and_damage_all_p2_sb_283(self) -> None:
        state = _make_state(turn_sequence=2)
        host = _HostSink(state, self.card_db)
        rats = _add_card(state, "obj_rats", "ref_rats", CRYPT_RATS_ORACLE_ID, "Crypt Rats", "p1")
        bear = _add_card(state, "obj_bear", "ref_bear", GRIZZLY_BEARS_OID, "Grizzly Bears", "p1")
        elf = _add_card(state, "obj_elf", "ref_elf", LLANOWAR_ELVES_OID, "Llanowar Elves", "p2")

        # Non-black mana ("C", "G") cannot be spent on X.
        state.players["p1"].mana_pool = {"B": 2, "C": 5, "G": 3}
        self.assertTrue(can_activate_crypt_rats(host, rats, "p1"))
        self.assertEqual(available_black_mana(host, "p1"), 2)

        item = _make_stack_item(
            "stk_rats",
            "3",
            "Crypt Rats ability",
            "activated",
            "p1",
            rats.object_id,
            {"op": CRYPT_RATS_OP, "player": "$controller"},
        )
        bound_item, bound_eff = _bind_original_occurrence_result(host, item, item.context["effects"][0])
        handler = default_semantic_choice_registry().handler_for_operation(CRYPT_RATS_OP)
        prep = handler.prepare(host, bound_item, bound_eff)
        self.assertEqual(prep.request.choice.legal_values, ("0", "1", "2"))

        # Attempting X=3 when only 2 black mana is available must fail.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(host, bound_item, bound_eff, prep.request, {"x_value": 3})

        completion = handler.complete(host, bound_item, bound_eff, prep.request, {"x_value": 2})
        self.assertEqual(len(completion.intents), 1)
        self.assertIsInstance(completion.intents[0], CryptRatsIntent)

        execute_creation_intent(host, completion.intents[0])
        self.assertEqual(state.players["p1"].mana_pool["B"], 0)
        self.assertEqual(state.players["p1"].mana_pool["C"], 5)
        self.assertEqual(state.players["p1"].mana_pool["G"], 3)
        self.assertEqual(rats.marked_damage, 2)
        self.assertEqual(bear.marked_damage, 2)
        self.assertEqual(elf.marked_damage, 2)
        self.assertEqual(state.players["p1"].life, 38)
        self.assertEqual(state.players["p2"].life, 38)
        self.assertEqual(state.events[-1].code, CRYPT_RATS_EVENT)
        self.assertEqual(state.events[-1].details["mana_spent_black"], 2)

    def test_crypt_rats_zero_x_and_lifelink_p2_sb_283(self) -> None:
        state = _make_state(turn_sequence=2)
        host = _HostSink(state, self.card_db)
        rats = _add_card(
            state,
            "obj_rats",
            "ref_rats",
            CRYPT_RATS_ORACLE_ID,
            "Crypt Rats",
            "p1",
            annotations={"lifelink": True},
        )
        elf = _add_card(state, "obj_elf", "ref_elf", LLANOWAR_ELVES_OID, "Llanowar Elves", "p2")

        # X=0 with no black mana is legal and deals no damage.
        execute_creation_intent(
            host,
            CryptRatsIntent(controller="p1", source_ref=rats.ref, x_value=0, pay_mana=True),
        )
        self.assertEqual(rats.marked_damage, 0)
        self.assertEqual(elf.marked_damage, 0)
        self.assertEqual(state.players["p1"].life, 40)
        self.assertEqual(state.players["p2"].life, 40)

        # X=1 with lifelink deals 1 to 2 creatures + 2 players = 4 total damage; p1 loses 1 and gains 4.
        state.players["p1"].mana_pool = {"B": 1}
        execute_creation_intent(
            host,
            CryptRatsIntent(controller="p1", source_ref=rats.ref, x_value=1, pay_mana=True),
        )
        self.assertEqual(rats.marked_damage, 1)
        self.assertEqual(elf.marked_damage, 1)
        self.assertEqual(state.players["p1"].life, 43)
        self.assertEqual(state.players["p2"].life, 39)
        self.assertEqual(state.events[-1].details["lifelink_gained"], 4)


if __name__ == "__main__":
    unittest.main()
