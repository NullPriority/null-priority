"""Unit tests for P2 Stage B batch ``p2-sb-299`` (``p2-b6-59``).

Covers:
1. Kami's Flare — 3 damage to target creature or planeswalker, plus 2 damage
   to that permanent's controller if you control a modified creature (CR 700.9).
2. Old Rutstein — mill a card; Treasure for land, 1/1 green Insect for
   creature, Blood for noncreature nonland (and both Treasure+Insect for land
   creature).
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_09_runtime import (
    KAMIS_FLARE_CAPABILITY,
    KAMIS_FLARE_OP,
    KAMIS_FLARE_STATS_KEY,
    OLD_RUTSTEIN_CAPABILITY,
    OLD_RUTSTEIN_OP,
    OLD_RUTSTEIN_STATS_KEY,
    KamisFlareResolveIntent,
    OldRutsteinMillIntent,
    bind_p2_b6_59_effect,
)
from stack_item_support import make_effect_stack_item

REPO_ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_59.json"


class _FakeSink:
    def __init__(self, state: GameState) -> None:
        self.state = state
        self.logged: list[tuple[str, str, str, dict]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.logged.append((actor, code, summary, dict(details)))


def _make_state() -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    for p in players.values():
        p.zones.setdefault("battlefield", [])
        p.zones.setdefault("library", [])
        p.zones.setdefault("graveyard", [])
        p.zones.setdefault("hand", [])
        p.zones.setdefault("stack", [])
    return GameState(
        game_id="test_p2_sb_299",
        config=GameConfig(seed=42),
        players=players,
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "Deck1", "p2": "Deck2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        current_turn=None,
        last_normal_turn_player=None,
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    printed_name: str,
    type_line: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    oracle_id: str = "00000000-0000-0000-0000-000000000000",
    counters: dict[str, int] | None = None,
    attached_to: str | None = None,
) -> CardInstance:
    ctrl = controller or owner
    ann: dict = {"type_line": type_line}
    if attached_to is not None:
        ann["attached_to"] = attached_to
    card = CardInstance(
        object_id=object_id,
        ref=f"ref:{object_id}",
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    if counters is not None:
        card.counters = dict(counters)
    state.cards[object_id] = card
    zone_owner = ctrl if zone == "battlefield" else owner
    state.players[zone_owner].zones[zone].append(object_id)
    return card


def _make_stack_item(op: str, controller: str, source_oid: str) -> StackItem:
    return make_effect_stack_item(
        ref=f"stack:{op}",
        stack_id=f"sid_{op}",
        label=op,
        kind="spell" if op == KAMIS_FLARE_OP else "trigger",
        controller=controller,
        source_object_id=source_oid,
        op=op,
        effect_fields={"controller": controller},
    )


class TestP2Sb299(unittest.TestCase):
    def test_wire_spec_and_registry_p2_sb_299(self) -> None:
        data = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(len(data["handlers"]), 2)
        for handler in data["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            self.assertTrue(handler["nodes"][0]["lowerable"])

        registry = default_semantic_choice_registry()
        self.assertIn(KAMIS_FLARE_OP, registry.operations)
        self.assertIn(OLD_RUTSTEIN_OP, registry.operations)
        kf = registry.handler_for_operation(KAMIS_FLARE_OP)
        or_h = registry.handler_for_operation(OLD_RUTSTEIN_OP)
        self.assertEqual(kf.capability, KAMIS_FLARE_CAPABILITY)
        self.assertEqual(or_h.capability, OLD_RUTSTEIN_CAPABILITY)
        self.assertEqual(kf.schema_version, 1)
        self.assertEqual(or_h.schema_version, 1)
        self.assertTrue(kf.rule_references)
        self.assertTrue(or_h.rule_references)

    def test_stack_binder_p2_sb_299(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        item = _make_stack_item(KAMIS_FLARE_OP, "p1", "src1")
        bound = bind_p2_b6_59_effect(sink, item, {"op": KAMIS_FLARE_OP, "player": "$controller"})
        self.assertIsNotNone(bound)
        self.assertEqual(bound["controller"], "p1")
        self.assertEqual(bound["source_object_id"], "src1")
        self.assertIsNone(bind_p2_b6_59_effect(sink, item, {"op": "other_op"}))

    def test_kamis_flare_no_modified_creature_p2_sb_299(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        target = _add_card(
            state,
            object_id="bear_p2",
            printed_name="Grizzly Bears",
            type_line="Creature — Bear",
            zone="battlefield",
            owner="p2",
        )
        _add_card(
            state,
            object_id="elf_p1",
            printed_name="Llanowar Elves",
            type_line="Creature — Elf Druid",
            zone="battlefield",
            owner="p1",
        )
        p2_start = state.players["p2"].life
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(KAMIS_FLARE_OP)
        item = _make_stack_item(KAMIS_FLARE_OP, "p1", "kf_1")
        effect = {"op": KAMIS_FLARE_OP, "controller": "p1", "source_ref": "ref:kf_1"}
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        self.assertIn(target.ref, prep.request.choice.legal_refs)
        comp = handler.complete(sink, item, effect, prep.request, {"target_ref": target.ref})
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], KamisFlareResolveIntent)
        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(target.marked_damage, 3)
        self.assertEqual(state.players["p2"].life, p2_start)
        rec = state.players["p1"].stats[KAMIS_FLARE_STATS_KEY][-1]
        self.assertFalse(rec["modified_bonus"])
        self.assertEqual(rec["controller_damage"], 0)

    def test_kamis_flare_with_counter_modified_p2_sb_299(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        target = _add_card(
            state,
            object_id="beast_p2",
            printed_name="Rumbling Baloth",
            type_line="Creature — Beast",
            zone="battlefield",
            owner="p2",
        )
        _add_card(
            state,
            object_id="elf_p1",
            printed_name="Llanowar Elves",
            type_line="Creature — Elf Druid",
            zone="battlefield",
            owner="p1",
            counters={"+1/+1": 1},
        )
        p2_start = state.players["p2"].life
        execute_creation_intent(
            sink,
            KamisFlareResolveIntent(controller="p1", source_ref="ref:kf_2", target_ref=target.ref),
        )
        self.assertEqual(target.marked_damage, 3)
        self.assertEqual(state.players["p2"].life, p2_start - 2)

    def test_kamis_flare_aura_and_equipment_rules_p2_sb_299(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        target = _add_card(
            state,
            object_id="target_p2",
            printed_name="Target Bear",
            type_line="Creature — Bear",
            zone="battlefield",
            owner="p2",
        )
        my_creature = _add_card(
            state,
            object_id="hero_p1",
            printed_name="Hero",
            type_line="Creature — Human",
            zone="battlefield",
            owner="p1",
        )
        # Opponent's Aura does NOT modify p1's creature (CR 700.9).
        _add_card(
            state,
            object_id="opp_aura",
            printed_name="Pacifism",
            type_line="Enchantment — Aura",
            zone="battlefield",
            owner="p2",
            controller="p2",
            attached_to=my_creature.object_id,
        )
        p2_start = state.players["p2"].life
        execute_creation_intent(
            sink,
            KamisFlareResolveIntent(controller="p1", source_ref="ref:kf_a", target_ref=target.ref),
        )
        self.assertEqual(state.players["p2"].life, p2_start)

        # Opponent's Equipment DOES modify p1's creature (CR 700.9).
        _add_card(
            state,
            object_id="opp_equip",
            printed_name="Short Sword",
            type_line="Artifact — Equipment",
            zone="battlefield",
            owner="p2",
            controller="p2",
            attached_to=my_creature.object_id,
        )
        execute_creation_intent(
            sink,
            KamisFlareResolveIntent(controller="p1", source_ref="ref:kf_b", target_ref=target.ref),
        )
        self.assertEqual(target.marked_damage, 6)
        self.assertEqual(state.players["p2"].life, p2_start - 2)

    def test_kamis_flare_planeswalker_and_no_targets_p2_sb_299(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(KAMIS_FLARE_OP)
        item = _make_stack_item(KAMIS_FLARE_OP, "p1", "kf_pw")
        effect = {"op": KAMIS_FLARE_OP, "controller": "p1", "source_ref": "ref:kf_pw"}

        # No targets -> auto-continue.
        prep_empty = handler.prepare(sink, item, effect)
        self.assertIsNone(prep_empty.request)
        self.assertIsNotNone(prep_empty.auto_continue)

        pw = _add_card(
            state,
            object_id="pw_p2",
            printed_name="Jace",
            type_line="Legendary Planeswalker — Jace",
            zone="battlefield",
            owner="p2",
            counters={"loyalty": 4},
        )
        execute_creation_intent(
            sink,
            KamisFlareResolveIntent(controller="p1", source_ref="ref:kf_pw", target_ref=pw.ref),
        )
        self.assertEqual(pw.counters["loyalty"], 1)

    def test_old_rutstein_land_creature_blood_and_dual_p2_sb_299(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(OLD_RUTSTEIN_OP)
        item = _make_stack_item(OLD_RUTSTEIN_OP, "p1", "rut_1")
        effect = {"op": OLD_RUTSTEIN_OP, "controller": "p1", "source_ref": "ref:rut_1"}

        # Empty library -> no tokens.
        prep = handler.prepare(sink, item, effect)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        self.assertIsInstance(prep.preparation_intents[0], OldRutsteinMillIntent)
        execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(state.players["p1"].stats[OLD_RUTSTEIN_STATS_KEY][-1]["created_tokens"], [])

        # Push in bottom-to-top order: dual land creature, instant, creature, land (top).
        _add_card(
            state,
            object_id="dryad_arbor",
            printed_name="Dryad Arbor",
            type_line="Land Creature — Forest Dryad",
            zone="library",
            owner="p1",
        )
        _add_card(
            state,
            object_id="opt_spell",
            printed_name="Opt",
            type_line="Instant",
            zone="library",
            owner="p1",
        )
        _add_card(
            state,
            object_id="elf_card",
            printed_name="Elvish Mystic",
            type_line="Creature — Elf Druid",
            zone="library",
            owner="p1",
        )
        _add_card(
            state,
            object_id="forest_card",
            printed_name="Forest",
            type_line="Basic Land — Forest",
            zone="library",
            owner="p1",
        )

        # 1. Mill Land -> Treasure
        execute_creation_intent(
            sink, OldRutsteinMillIntent(controller="p1", source_ref="ref:rut_1", source_object_id="rut_1")
        )
        self.assertEqual(state.players["p1"].stats[OLD_RUTSTEIN_STATS_KEY][-1]["created_tokens"], ["treasure"])

        # 2. Mill Creature -> Insect
        execute_creation_intent(
            sink, OldRutsteinMillIntent(controller="p1", source_ref="ref:rut_1", source_object_id="rut_1")
        )
        self.assertEqual(state.players["p1"].stats[OLD_RUTSTEIN_STATS_KEY][-1]["created_tokens"], ["insect"])

        # 3. Mill Instant -> Blood
        execute_creation_intent(
            sink, OldRutsteinMillIntent(controller="p1", source_ref="ref:rut_1", source_object_id="rut_1")
        )
        self.assertEqual(state.players["p1"].stats[OLD_RUTSTEIN_STATS_KEY][-1]["created_tokens"], ["blood"])

        # 4. Mill Land Creature -> BOTH Treasure and Insect
        execute_creation_intent(
            sink, OldRutsteinMillIntent(controller="p1", source_ref="ref:rut_1", source_object_id="rut_1")
        )
        self.assertEqual(
            state.players["p1"].stats[OLD_RUTSTEIN_STATS_KEY][-1]["created_tokens"],
            ["treasure", "insect"],
        )

        self.assertEqual(len(state.players["p1"].zones["graveyard"]), 4)
        self.assertEqual(len(state.players["p1"].zones["library"]), 0)
        self.assertEqual(len(state.players["p1"].zones["battlefield"]), 5)


if __name__ == "__main__":
    unittest.main()
