"""Unit tests for P2 Stage B batch p2-sb-276 (bundle p2-b6-36).

Covers:
1. Gandalf the Grey (dfd12e3c-2b2a-4461-a08d-09d4e6c4626e)
2. Gix's Command (9270eb03-4600-40cc-83a5-ea987d5d4978)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.modal_spells_gandalf_gix_runtime import (
    GANDALF_CAPABILITY,
    GANDALF_COPY_SPELL_OP,
    GANDALF_MODE_COPY_SPELL,
    GANDALF_MODE_DAMAGE_OPPONENTS,
    GANDALF_MODE_TAP_UNTAP,
    GANDALF_MODE_TOP_LIBRARY,
    GANDALF_OP,
    GANDALF_TAP_ACTION_OP,
    GANDALF_TAP_UNTAP_OP,
    GIX_CAPABILITY,
    GIX_COUNTERS_LIFELINK_OP,
    GIX_LIFELINK_ANNOTATION,
    GIX_MODE_COUNTERS_LIFELINK,
    GIX_MODE_DESTROY_SMALL,
    GIX_MODE_OPPONENTS_SACRIFICE,
    GIX_MODE_RETURN_CREATURES,
    GIX_OP,
    GIX_RETURN_CREATURES_OP,
    GIX_SACRIFICE_GREATEST_OP,
    P2_B6_36_INTENT_TYPES,
    bind_p2_b6_36_effect,
    gandalf_chosen_modes,
)
from tests.common import resolve_pinned_card_db

GANDALF_OID = "dfd12e3c-2b2a-4461-a08d-09d4e6c4626e"
GIX_OID = "9270eb03-4600-40cc-83a5-ea987d5d4978"
LIGHTNING_BOLT_OID = "d0a7f97d-63c4-4821-817e-4b322b5b5c0c"

SPEC_PATH = Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_36.json"


def _make_state(seats: tuple[str, ...] = ("p1", "p2", "p3")) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    for p in players.values():
        p.zones.setdefault("battlefield", [])
        p.zones.setdefault("hand", [])
        p.zones.setdefault("graveyard", [])
        p.zones.setdefault("library", [])
        p.zones.setdefault("stack", [])
    return GameState(
        game_id="test-p2-sb-276",
        config=GameConfig(seed=42),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={s: f"deck-{s}" for s in seats},
        commander_oracle_ids={s: [] for s in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    owner: str,
    controller: str | None = None,
    zone: str = "battlefield",
    type_line: str = "Creature — Human",
    power: str | None = None,
    tapped: bool = False,
    keywords: tuple[str, ...] = (),
) -> CardInstance:
    ctrl = controller or owner
    ann: dict[str, object] = {"type_line": type_line}
    if power is not None:
        ann["power"] = power
    if keywords:
        ann["keywords"] = list(keywords)
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=ctrl,
        tapped=tapped,
    )
    state.cards[object_id] = card
    zone_owner = ctrl if zone == "battlefield" else owner
    state.players[zone_owner].zones.setdefault(zone, []).append(object_id)
    return card


class TestP2Sb276(unittest.TestCase):
    def setUp(self) -> None:
        self.db = CardDatabase(resolve_pinned_card_db())
        self.registry = default_semantic_choice_registry()

    def test_wire_spec_matches_db_and_registrations_p2_sb_276(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_card = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn("Gandalf the Grey", by_card)
        self.assertIn("Gix's Command", by_card)

        gandalf_rec = self.db.by_oracle_id(GANDALF_OID)
        gix_rec = self.db.by_oracle_id(GIX_OID)
        self.assertIsNotNone(gandalf_rec)
        self.assertIsNotNone(gix_rec)
        self.assertEqual(
            by_card["Gandalf the Grey"]["nodes"][0]["match"]["exact_material"],
            gandalf_rec.oracle_text,
        )
        self.assertEqual(
            by_card["Gix's Command"]["nodes"][0]["match"]["exact_material"],
            gix_rec.oracle_text,
        )

        for op in (
            GANDALF_OP,
            GANDALF_TAP_UNTAP_OP,
            GANDALF_TAP_ACTION_OP,
            GANDALF_COPY_SPELL_OP,
            GIX_OP,
            GIX_COUNTERS_LIFELINK_OP,
            GIX_RETURN_CREATURES_OP,
            GIX_SACRIFICE_GREATEST_OP,
        ):
            self.assertIn(op, self.registry.operations)
            handler = self.registry.handler_for_operation(op)
            self.assertEqual(handler.schema_version, 1)
            self.assertTrue(handler.capability_dependencies)

        for intent_cls in P2_B6_36_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_gandalf_damage_opponents_and_mode_tracking_p2_sb_276(self) -> None:
        state = _make_state()
        gandalf = _add_card(
            state,
            object_id="1",
            ref="obj:gandalf",
            oracle_id=GANDALF_OID,
            printed_name="Gandalf the Grey",
            owner="p1",
            type_line="Legendary Creature — Avatar Wizard",
            power="3",
        )
        host = SimpleNamespace(state=state, card_db=self.db)
        item = StackItem(
            ref="stk:gandalf-1",
            stack_id="1",
            label="Gandalf trigger",
            kind="trigger",
            controller="p1",
            source_object_id=gandalf.object_id,
            context={"effects": []},
        )
        bound = bind_p2_b6_36_effect(host, item, {"op": GANDALF_OP})
        self.assertIsNotNone(bound)
        handler = self.registry.handler_for_operation(GANDALF_OP)
        self.assertEqual(handler.capability, GANDALF_CAPABILITY)

        prep = handler.prepare(host, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertIn(GANDALF_MODE_DAMAGE_OPPONENTS, prep.request.choice.legal_values)

        comp = handler.complete(host, item, bound, prep.request, {"mode": GANDALF_MODE_DAMAGE_OPPONENTS})
        for intent in comp.intents:
            execute_creation_intent(host, intent)

        self.assertEqual(state.players["p1"].life, 40)
        self.assertEqual(state.players["p2"].life, 37)
        self.assertEqual(state.players["p3"].life, 37)
        self.assertEqual(
            gandalf_chosen_modes(host, "p1", gandalf.object_id, item.ref),
            (GANDALF_MODE_DAMAGE_OPPONENTS,),
        )

        # Next trigger cannot choose damage_opponents again
        prep2 = handler.prepare(host, item, bound)
        self.assertNotIn(GANDALF_MODE_DAMAGE_OPPONENTS, prep2.request.choice.legal_values)

    def test_gandalf_tap_untap_and_copy_spell_p2_sb_276(self) -> None:
        state = _make_state(("p1", "p2"))
        gandalf = _add_card(
            state,
            object_id="1",
            ref="obj:gandalf",
            oracle_id=GANDALF_OID,
            printed_name="Gandalf the Grey",
            owner="p1",
            type_line="Legendary Creature — Avatar Wizard",
            power="3",
        )
        target_perm = _add_card(
            state,
            object_id="2",
            ref="obj:perm",
            oracle_id=GIX_OID,
            printed_name="Test Permanent",
            owner="p2",
            type_line="Artifact",
            tapped=False,
        )
        bolt_item = StackItem(
            ref="stk:bolt-1",
            stack_id="10",
            label="Instant Spell",
            kind="instant",
            controller="p1",
            source_object_id="3",
            context={"effects": [{"op": "noop"}], "targets": ["p2"]},
        )
        state.stack.append(bolt_item)
        host = SimpleNamespace(state=state, card_db=self.db)
        trig = StackItem(
            ref="stk:gandalf-t",
            stack_id="11",
            label="Gandalf trigger",
            kind="trigger",
            controller="p1",
            source_object_id=gandalf.object_id,
            context={"effects": []},
        )
        bound = bind_p2_b6_36_effect(host, trig, {"op": GANDALF_OP})

        # Tap permanent flow
        main_h = self.registry.handler_for_operation(GANDALF_OP)
        tap_h = self.registry.handler_for_operation(GANDALF_TAP_UNTAP_OP)
        act_h = self.registry.handler_for_operation(GANDALF_TAP_ACTION_OP)
        prep = main_h.prepare(host, trig, bound)
        comp = main_h.complete(host, trig, bound, prep.request, {"mode": GANDALF_MODE_TAP_UNTAP})
        for intent in comp.intents:
            execute_creation_intent(host, intent)
        self.assertEqual(comp.prepend_effects[0]["op"], GANDALF_TAP_UNTAP_OP)

        tap_prep = tap_h.prepare(host, trig, comp.prepend_effects[0])
        tap_comp = tap_h.complete(host, trig, comp.prepend_effects[0], tap_prep.request, {"target_ref": target_perm.ref})
        act_prep = act_h.prepare(host, trig, tap_comp.prepend_effects[0])
        act_comp = act_h.complete(host, trig, tap_comp.prepend_effects[0], act_prep.request, {"action": "tap"})
        for intent in act_comp.intents:
            execute_creation_intent(host, intent)
        self.assertTrue(target_perm.tapped)

        # Copy spell flow
        copy_h = self.registry.handler_for_operation(GANDALF_COPY_SPELL_OP)
        prep_copy = main_h.prepare(host, trig, bound)
        self.assertIn(GANDALF_MODE_COPY_SPELL, prep_copy.request.choice.legal_values)
        comp_copy = main_h.complete(host, trig, bound, prep_copy.request, {"mode": GANDALF_MODE_COPY_SPELL})
        for intent in comp_copy.intents:
            execute_creation_intent(host, intent)
        cp_prep = copy_h.prepare(host, trig, comp_copy.prepend_effects[0])
        cp_comp = copy_h.complete(
            host,
            trig,
            comp_copy.prepend_effects[0],
            cp_prep.request,
            {"target_stack_ref": bolt_item.ref, "new_targets": ["p1"]},
        )
        for intent in cp_comp.intents:
            execute_creation_intent(host, intent)
        self.assertEqual(len(state.stack), 2)
        copied = state.stack[-1]
        self.assertTrue(copied.context.get("is_copy"))
        self.assertEqual(copied.context.get("targets"), ["p1"])

    def test_gandalf_top_of_library_resets_modes_p2_sb_276(self) -> None:
        state = _make_state(("p1", "p2"))
        gandalf = _add_card(
            state,
            object_id="1",
            ref="obj:gandalf",
            oracle_id=GANDALF_OID,
            printed_name="Gandalf the Grey",
            owner="p1",
            type_line="Legendary Creature — Avatar Wizard",
            power="3",
        )
        other_lib = _add_card(
            state,
            object_id="9",
            ref="obj:lib",
            oracle_id=GIX_OID,
            printed_name="Library Card",
            owner="p1",
            zone="library",
            type_line="Sorcery",
        )
        host = SimpleNamespace(state=state, card_db=self.db)
        trig = StackItem(
            ref="stk:gandalf-lib",
            stack_id="2",
            label="Gandalf trigger",
            kind="trigger",
            controller="p1",
            source_object_id=gandalf.object_id,
            context={"effects": []},
        )
        bound = bind_p2_b6_36_effect(host, trig, {"op": GANDALF_OP})
        main_h = self.registry.handler_for_operation(GANDALF_OP)

        prep = main_h.prepare(host, trig, bound)
        comp = main_h.complete(host, trig, bound, prep.request, {"mode": GANDALF_MODE_TOP_LIBRARY})
        for intent in comp.intents:
            execute_creation_intent(host, intent)

        self.assertEqual(gandalf.zone, "library")
        self.assertEqual(state.players["p1"].zones["library"], [gandalf.object_id, other_lib.object_id])
        self.assertEqual(gandalf_chosen_modes(host, "p1", gandalf.object_id, trig.ref), ())

    def test_gix_printed_order_counters_save_from_destroy_p2_sb_276(self) -> None:
        state = _make_state(("p1", "p2"))
        saved = _add_card(
            state,
            object_id="1",
            ref="obj:saved",
            oracle_id=GANDALF_OID,
            printed_name="Small Saved",
            owner="p1",
            type_line="Creature — Human",
            power="1",
        )
        doomed = _add_card(
            state,
            object_id="2",
            ref="obj:doomed",
            oracle_id=GANDALF_OID,
            printed_name="Small Doomed",
            owner="p2",
            type_line="Creature — Goblin",
            power="2",
        )
        indestr = _add_card(
            state,
            object_id="3",
            ref="obj:indestr",
            oracle_id=GANDALF_OID,
            printed_name="Indestructible One",
            owner="p2",
            type_line="Creature — God",
            power="1",
            keywords=("indestructible",),
        )
        host = SimpleNamespace(state=state, card_db=self.db)
        item = StackItem(
            ref="stk:gix-1",
            stack_id="1",
            label="Gix's Command",
            kind="sorcery",
            controller="p1",
            source_object_id="99",
            context={"effects": []},
        )
        bound = bind_p2_b6_36_effect(host, item, {"op": GIX_OP})
        main_h = self.registry.handler_for_operation(GIX_OP)
        self.assertEqual(main_h.capability, GIX_CAPABILITY)
        prep = main_h.prepare(host, item, bound)

        # Reject duplicate modes
        with self.assertRaises(SemanticChoiceError):
            main_h.complete(
                host,
                item,
                bound,
                prep.request,
                {"modes": [GIX_MODE_DESTROY_SMALL, GIX_MODE_DESTROY_SMALL]},
            )

        # Pass modes in reverse order; handler must execute counters_lifelink BEFORE destroy_small
        comp = main_h.complete(
            host,
            item,
            bound,
            prep.request,
            {"modes": [GIX_MODE_DESTROY_SMALL, GIX_MODE_COUNTERS_LIFELINK]},
        )
        self.assertEqual(len(comp.prepend_effects), 2)
        c_eff, d_eff = comp.prepend_effects

        c_h = self.registry.handler_for_operation(GIX_COUNTERS_LIFELINK_OP)
        c_prep = c_h.prepare(host, item, c_eff)
        c_comp = c_h.complete(host, item, c_eff, c_prep.request, {"target_ref": saved.ref})
        for intent in c_comp.intents:
            execute_creation_intent(host, intent)

        self.assertEqual(saved.counters.get("+1/+1"), 2)
        self.assertIn(GIX_LIFELINK_ANNOTATION, saved.annotations)
        self.assertIn("lifelink", saved.annotations.get("keywords", []))

        d_prep = c_h.prepare(host, item, d_eff)
        d_comp = c_h.complete(host, item, d_eff, d_prep.request, None)
        for intent in d_comp.intents:
            execute_creation_intent(host, intent)

        self.assertEqual(saved.zone, "battlefield")
        self.assertEqual(doomed.zone, "graveyard")
        self.assertEqual(indestr.zone, "battlefield")

    def test_gix_return_creatures_and_opponents_sacrifice_greatest_p2_sb_276(self) -> None:
        state = _make_state(("p1", "p2"))
        gy1 = _add_card(
            state,
            object_id="1",
            ref="obj:gy1",
            oracle_id=GANDALF_OID,
            printed_name="GY Creature 1",
            owner="p1",
            zone="graveyard",
            type_line="Creature — Elf",
            power="2",
        )
        gy2 = _add_card(
            state,
            object_id="2",
            ref="obj:gy2",
            oracle_id=GANDALF_OID,
            printed_name="GY Creature 2",
            owner="p1",
            zone="graveyard",
            type_line="Creature — Zombie",
            power="3",
        )
        opp_big_a = _add_card(
            state,
            object_id="3",
            ref="obj:opp-big-a",
            oracle_id=GANDALF_OID,
            printed_name="Big A",
            owner="p2",
            type_line="Creature — Giant",
            power="5",
        )
        opp_big_b = _add_card(
            state,
            object_id="4",
            ref="obj:opp-big-b",
            oracle_id=GANDALF_OID,
            printed_name="Big B",
            owner="p2",
            type_line="Creature — Dragon",
            power="5",
        )
        opp_small = _add_card(
            state,
            object_id="5",
            ref="obj:opp-small",
            oracle_id=GANDALF_OID,
            printed_name="Small",
            owner="p2",
            type_line="Creature — Goblin",
            power="1",
        )
        host = SimpleNamespace(state=state, card_db=self.db)
        item = StackItem(
            ref="stk:gix-2",
            stack_id="2",
            label="Gix's Command",
            kind="sorcery",
            controller="p1",
            source_object_id="99",
            context={"effects": []},
        )
        bound = bind_p2_b6_36_effect(host, item, {"op": GIX_OP})
        main_h = self.registry.handler_for_operation(GIX_OP)
        prep = main_h.prepare(host, item, bound)
        comp = main_h.complete(
            host,
            item,
            bound,
            prep.request,
            {"modes": f"{GIX_MODE_RETURN_CREATURES},{GIX_MODE_OPPONENTS_SACRIFICE}"},
        )
        self.assertEqual(len(comp.prepend_effects), 2)
        ret_eff, sac_eff = comp.prepend_effects

        ret_h = self.registry.handler_for_operation(GIX_RETURN_CREATURES_OP)
        ret_prep = ret_h.prepare(host, item, ret_eff)
        ret_comp = ret_h.complete(host, item, ret_eff, ret_prep.request, {"card_refs": [gy1.ref, gy2.ref]})
        for intent in ret_comp.intents:
            execute_creation_intent(host, intent)
        self.assertEqual(gy1.zone, "hand")
        self.assertEqual(gy2.zone, "hand")

        sac_h = self.registry.handler_for_operation(GIX_SACRIFICE_GREATEST_OP)
        sac_prep = sac_h.prepare(host, item, sac_eff)
        self.assertEqual(set(sac_prep.request.choice.legal_refs), {opp_big_a.ref, opp_big_b.ref})
        sac_comp = sac_h.complete(host, item, sac_eff, sac_prep.request, {"chosen_ref": opp_big_b.ref})
        for intent in sac_comp.intents:
            execute_creation_intent(host, intent)
        self.assertEqual(opp_big_b.zone, "graveyard")
        self.assertEqual(opp_big_a.zone, "battlefield")
        self.assertEqual(opp_small.zone, "battlefield")


if __name__ == "__main__":
    unittest.main()
