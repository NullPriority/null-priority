"""Unit tests for P2 Stage B batch ``p2-sb-289`` (bundle ``p2-b6-49``).

Cards covered:
1. Multiple Choice (``b4d23acf-ff1f-4a6a-9ede-2667a99e9665``)
2. Not Forgotten (``e0fa6d08-1808-4a29-b1e4-5cec9d31d798``)
"""

from __future__ import annotations

import json
import pathlib
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.tokens_counters_05_runtime import (
    MULTIPLE_CHOICE_BOUNCE_CREATURE_OP,
    MULTIPLE_CHOICE_BOUNCE_PLAYER_OP,
    MULTIPLE_CHOICE_CAPABILITY,
    MULTIPLE_CHOICE_OP,
    MULTIPLE_CHOICE_TOKEN_OP,
    NOT_FORGOTTEN_CAPABILITY,
    NOT_FORGOTTEN_OP,
    NOT_FORGOTTEN_POSITION_OP,
    OPTION_DECLINE,
    POSITION_BOTTOM,
    POSITION_TOP,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item
from tests.engine_card_fixture_support import _build_card_instance, place_zone_card, seat_for_zone
from runtime_assertion_support import make_basic_state

MULTIPLE_CHOICE_OID = "b4d23acf-ff1f-4a6a-9ede-2667a99e9665"
NOT_FORGOTTEN_OID = "e0fa6d08-1808-4a29-b1e4-5cec9d31d798"


def _make_state(
    seats: tuple[str, ...] = ("alice", "bob"),
) -> GameState:
    return make_basic_state('test_p2_sb_289_game', seats=seats, active_player=None, turn_sequence=None, deck_names={seat: f'deck_{seat}' for seat in seats})


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    oracle_id: str = "",
    type_line: str = "Creature — Human",
    annotations: dict | None = None,
) -> CardInstance:
    ann = dict(annotations or {})
    ann.setdefault("type_line", type_line)
    card = _build_card_instance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        zone=zone,
        owner=owner,
        controller=controller or owner,
        annotations=ann,
    )
    return place_zone_card(state, card, seat=seat_for_zone(card.owner, card.controller, card.zone, 'bf_controller'))


def _make_stack_item(
    *,
    controller: str,
    ref: str,
    label: str,
    op: str,
    x_value: int = 0,
) -> StackItem:
    return make_effect_stack_item(
        ref=ref,
        stack_id=f"stack_{ref}",
        label=label,
        controller=controller,
        source_object_id=f"src_{ref}",
        x_value=x_value,
        op=op,
        effect_fields={"player": "$controller"},
    )


class _Host:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def draw_cards(self, seat: str, count: int = 1, *, reason: str = "") -> list[str]:
        pstate = self.state.players.get(seat)
        if pstate is None:
            return []
        lib = pstate.zones.setdefault("library", [])
        hand = pstate.zones.setdefault("hand", [])
        drawn: list[str] = []
        for _ in range(max(0, int(count))):
            if not lib:
                break
            oid = lib.pop(0)
            card = self.state.cards.get(oid)
            if card is not None:
                card.zone = "hand"
                card.controller = seat
            hand.append(oid)
            drawn.append(oid)
        return drawn


class TestP2Sb289(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_and_registry_p2_sb_289(self) -> None:
        spec_path = pathlib.Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_49.json"
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(len(spec["handlers"]), 2)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn("Multiple Choice", by_name)
        self.assertIn("Not Forgotten", by_name)
        for name, oid in (
            ("Multiple Choice", MULTIPLE_CHOICE_OID),
            ("Not Forgotten", NOT_FORGOTTEN_OID),
        ):
            rec = self.card_db.by_oracle_id(oid)
            self.assertIsNotNone(rec)
            node = by_name[name]["nodes"][0]
            self.assertEqual(node["match"]["exact_material"], rec.oracle_text)
        for op in (
            MULTIPLE_CHOICE_OP,
            MULTIPLE_CHOICE_BOUNCE_PLAYER_OP,
            MULTIPLE_CHOICE_BOUNCE_CREATURE_OP,
            MULTIPLE_CHOICE_TOKEN_OP,
            NOT_FORGOTTEN_OP,
            NOT_FORGOTTEN_POSITION_OP,
        ):
            self.assertIn(op, self.registry.operations)
            handler = self.registry.handler_for_operation(op)
            self.assertEqual(handler.schema_version, 1)
            self.assertTrue(handler.rule_references)
            self.assertTrue(handler.capability_dependencies)
        self.assertEqual(
            self.registry.handler_for_operation(MULTIPLE_CHOICE_OP).capability,
            MULTIPLE_CHOICE_CAPABILITY,
        )
        self.assertEqual(
            self.registry.handler_for_operation(NOT_FORGOTTEN_OP).capability,
            NOT_FORGOTTEN_CAPABILITY,
        )

    def test_multiple_choice_x1_scry_bottom_then_draw_p2_sb_289(self) -> None:
        state = _make_state()
        host = _Host(state, self.card_db)
        _add_card(state, object_id="lib1", ref="lib_1", name="Top Card", zone="library", owner="alice", type_line="Sorcery")
        _add_card(state, object_id="lib2", ref="lib_2", name="Second Card", zone="library", owner="alice", type_line="Sorcery")
        item = _make_stack_item(
            controller="alice",
            ref="mc_x1",
            label="Multiple Choice",
            op=MULTIPLE_CHOICE_OP,
            x_value=1,
        )
        raw_effect = item.context["effects"][0]
        _, bound = _bind_original_occurrence_result(host, item, raw_effect)
        self.assertIsNotNone(bound)
        self.assertEqual(bound["x_value"], 1)

        handler = self.registry.handler_for_operation(MULTIPLE_CHOICE_OP)
        prep = handler.prepare(host, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_values, (POSITION_TOP, POSITION_BOTTOM))

        completion = handler.complete(host, item, prep.continuation_effect, prep.request, POSITION_BOTTOM)
        self.assertEqual(len(completion.intents), 1)
        self.assertEqual(completion.prepend_effects, ())
        execute_creation_intent(host, completion.intents[0])

        self.assertEqual(state.players["alice"].zones["hand"], ["lib2"])
        self.assertEqual(state.players["alice"].zones["library"], ["lib1"])

    def test_multiple_choice_x2_bounce_to_owner_hand_and_decline_p2_sb_289(self) -> None:
        state = _make_state()
        host = _Host(state, self.card_db)
        # Bob controls a creature owned by Alice to verify bounce returns to owner's hand.
        _add_card(
            state,
            object_id="cr1",
            ref="cr_1",
            name="Borrowed Bear",
            zone="battlefield",
            owner="alice",
            controller="bob",
            type_line="Creature — Bear",
        )
        item = _make_stack_item(
            controller="alice",
            ref="mc_x2",
            label="Multiple Choice",
            op=MULTIPLE_CHOICE_OP,
            x_value=2,
        )
        _, bound = _bind_original_occurrence_result(host, item, item.context["effects"][0])
        handler = self.registry.handler_for_operation(MULTIPLE_CHOICE_OP)
        prep = handler.prepare(host, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertIn(OPTION_DECLINE, prep.request.choice.legal_values)
        self.assertIn("bob", prep.request.choice.legal_values)

        # Decline path.
        decline_comp = handler.complete(host, item, prep.continuation_effect, prep.request, OPTION_DECLINE)
        self.assertEqual(len(decline_comp.intents), 1)
        execute_creation_intent(host, decline_comp.intents[0])
        self.assertEqual(state.cards["cr1"].zone, "battlefield")

        # Choose bob -> bounce cr_1 to alice's hand.
        comp = handler.complete(host, item, prep.continuation_effect, prep.request, "bob")
        self.assertEqual(len(comp.prepend_effects), 1)
        bounce_eff = comp.prepend_effects[0]
        self.assertEqual(bounce_eff["op"], MULTIPLE_CHOICE_BOUNCE_CREATURE_OP)
        bounce_handler = self.registry.handler_for_operation(MULTIPLE_CHOICE_BOUNCE_CREATURE_OP)
        b_prep = bounce_handler.prepare(host, item, bounce_eff)
        self.assertEqual(b_prep.request.choice.legal_refs, ("cr_1",))
        b_comp = bounce_handler.complete(host, item, b_prep.continuation_effect, b_prep.request, "cr_1")
        execute_creation_intent(host, b_comp.intents[0])

        self.assertEqual(state.cards["cr1"].zone, "hand")
        self.assertEqual(state.cards["cr1"].controller, "alice")
        self.assertIn("cr1", state.players["alice"].zones["hand"])

    def test_multiple_choice_x3_creates_elemental_token_p2_sb_289(self) -> None:
        state = _make_state()
        host = _Host(state, self.card_db)
        item = _make_stack_item(
            controller="alice",
            ref="mc_x3",
            label="Multiple Choice",
            op=MULTIPLE_CHOICE_OP,
            x_value=3,
        )
        _, bound = _bind_original_occurrence_result(host, item, item.context["effects"][0])
        handler = self.registry.handler_for_operation(MULTIPLE_CHOICE_OP)
        prep = handler.prepare(host, item, bound)
        self.assertIsNone(prep.request)
        self.assertEqual(len(prep.preparation_intents), 1)
        execute_creation_intent(host, prep.preparation_intents[0])

        bf = state.players["alice"].zones["battlefield"]
        self.assertEqual(len(bf), 1)
        tok = state.cards[bf[0]]
        self.assertTrue(tok.is_token)
        self.assertEqual(tok.printed_name, "Elemental")
        self.assertEqual(tok.annotations["power"], 4)
        self.assertEqual(tok.annotations["toughness"], 4)
        self.assertEqual(tok.annotations["colors"], ["U", "R"])

    def test_multiple_choice_x4_does_all_three_modes_p2_sb_289(self) -> None:
        state = _make_state()
        host = _Host(state, self.card_db)
        _add_card(state, object_id="lib1", ref="lib_1", name="First", zone="library", owner="alice", type_line="Sorcery")
        _add_card(state, object_id="lib2", ref="lib_2", name="Second", zone="library", owner="alice", type_line="Sorcery")
        _add_card(state, object_id="bobcr", ref="bob_cr", name="Goblin", zone="battlefield", owner="bob", controller="bob", type_line="Creature — Goblin")

        item = _make_stack_item(
            controller="alice",
            ref="mc_x4",
            label="Multiple Choice",
            op=MULTIPLE_CHOICE_OP,
            x_value=4,
        )
        _, bound = _bind_original_occurrence_result(host, item, item.context["effects"][0])
        h_main = self.registry.handler_for_operation(MULTIPLE_CHOICE_OP)
        p1 = h_main.prepare(host, item, bound)
        c1 = h_main.complete(host, item, p1.continuation_effect, p1.request, POSITION_TOP)
        execute_creation_intent(host, c1.intents[0])
        self.assertEqual(state.players["alice"].zones["hand"], ["lib1"])
        self.assertEqual(len(c1.prepend_effects), 1)
        self.assertEqual(c1.prepend_effects[0]["op"], MULTIPLE_CHOICE_BOUNCE_PLAYER_OP)
        self.assertTrue(c1.prepend_effects[0]["also_create_token"])

        h_bp = self.registry.handler_for_operation(MULTIPLE_CHOICE_BOUNCE_PLAYER_OP)
        p2 = h_bp.prepare(host, item, c1.prepend_effects[0])
        c2 = h_bp.complete(host, item, p2.continuation_effect, p2.request, "bob")
        self.assertEqual(len(c2.prepend_effects), 1)
        self.assertEqual(c2.prepend_effects[0]["op"], MULTIPLE_CHOICE_BOUNCE_CREATURE_OP)

        h_bc = self.registry.handler_for_operation(MULTIPLE_CHOICE_BOUNCE_CREATURE_OP)
        p3 = h_bc.prepare(host, item, c2.prepend_effects[0])
        c3 = h_bc.complete(host, item, p3.continuation_effect, p3.request, "bob_cr")
        for intent in c3.intents:
            execute_creation_intent(host, intent)

        self.assertEqual(state.cards["bobcr"].zone, "hand")
        self.assertIn("bobcr", state.players["bob"].zones["hand"])
        alice_bf = state.players["alice"].zones["battlefield"]
        self.assertEqual(len(alice_bf), 1)
        self.assertEqual(state.cards[alice_bf[0]].printed_name, "Elemental")

    def test_not_forgotten_top_and_bottom_plus_spirit_token_p2_sb_289(self) -> None:
        for pos, expected_lib in (
            (POSITION_TOP, ["gy1", "lib1"]),
            (POSITION_BOTTOM, ["lib1", "gy1"]),
        ):
            with self.subTest(position=pos):
                state = _make_state()
                host = _Host(state, self.card_db)
                _add_card(state, object_id="lib1", ref="lib_1", name="Existing", zone="library", owner="bob", type_line="Instant")
                _add_card(state, object_id="gy1", ref="gy_1", name="Fallen Hero", zone="graveyard", owner="bob", type_line="Creature — Human")
                item = _make_stack_item(
                    controller="alice",
                    ref=f"nf_{pos}",
                    label="Not Forgotten",
                    op=NOT_FORGOTTEN_OP,
                )
                _, bound = _bind_original_occurrence_result(host, item, item.context["effects"][0])
                h_main = self.registry.handler_for_operation(NOT_FORGOTTEN_OP)
                p1 = h_main.prepare(host, item, bound)
                self.assertEqual(p1.request.choice.legal_refs, ("gy_1",))
                c1 = h_main.complete(host, item, p1.continuation_effect, p1.request, "gy_1")
                self.assertEqual(len(c1.prepend_effects), 1)
                self.assertEqual(c1.prepend_effects[0]["op"], NOT_FORGOTTEN_POSITION_OP)

                h_pos = self.registry.handler_for_operation(NOT_FORGOTTEN_POSITION_OP)
                p2 = h_pos.prepare(host, item, c1.prepend_effects[0])
                c2 = h_pos.complete(host, item, p2.continuation_effect, p2.request, pos)
                execute_creation_intent(host, c2.intents[0])

                self.assertEqual(state.cards["gy1"].zone, "library")
                self.assertEqual(state.players["bob"].zones["library"], expected_lib)
                self.assertEqual(state.players["bob"].zones["graveyard"], [])
                alice_bf = state.players["alice"].zones["battlefield"]
                self.assertEqual(len(alice_bf), 1)
                spirit = state.cards[alice_bf[0]]
                self.assertTrue(spirit.is_token)
                self.assertEqual(spirit.printed_name, "Spirit")
                self.assertEqual(spirit.annotations["power"], 1)
                self.assertEqual(spirit.annotations["toughness"], 1)
                self.assertEqual(spirit.annotations["colors"], ["W"])
                self.assertIn("Flying", spirit.annotations["keywords"])

    def test_not_forgotten_empty_graveyard_auto_continues_p2_sb_289(self) -> None:
        state = _make_state()
        host = _Host(state, self.card_db)
        item = _make_stack_item(
            controller="alice",
            ref="nf_empty",
            label="Not Forgotten",
            op=NOT_FORGOTTEN_OP,
        )
        _, bound = _bind_original_occurrence_result(host, item, item.context["effects"][0])
        h_main = self.registry.handler_for_operation(NOT_FORGOTTEN_OP)
        prep = h_main.prepare(host, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(prep.preparation_intents, ())
        self.assertEqual(state.players["alice"].zones.get("battlefield", []), [])


if __name__ == "__main__":
    unittest.main()
