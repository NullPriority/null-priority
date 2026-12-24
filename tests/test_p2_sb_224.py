from __future__ import annotations

import json
import unittest
from pathlib import Path

from quorune.carddb import CardDatabase
from tests.common import resolve_pinned_card_db
from quorune.model import (
    CardInstance,
    CombatState,
    Event,
    GameConfig,
    GameState,
    PlayerState,
    StackItem,
)
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_08_runtime import (
    BUMI_BASH_MODE_DAMAGE,
    BUMI_BASH_MODE_DESTROY,
    BUMI_BASH_OP,
    BUMI_BASH_ORACLE_ID,
    BUMI_BASH_TARGET_OP,
    RAZOR_RINGS_OP,
    RAZOR_RINGS_ORACLE_ID,
    BumiBashIntent,
    RazorRingsIntent,
    bind_p2_b5_44_effect,
    count_controlled_lands,
    legal_bumi_bash_modes,
    legal_bumi_bash_targets,
    legal_razor_rings_targets,
)
from quorune.semantic_runtime.stack_effect_binding import (
    _bind_original_occurrence_result,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_44.json"
FRAGMENT_PATH = REPO_ROOT / "tests" / "fixtures" / "cap-fragments" / "p2_sb_224.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=self.state.revision,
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


def _make_state(seats: tuple[str, ...] = ("p1", "p2")) -> GameState:
    players = {
        seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats
    }
    state = GameState(
        game_id="test_p2_sb_224",
        config=GameConfig(seed=224),
        players=players,
        cards={},
        turn_order=list(seats),
        active_player=seats[0],
        deck_names={seat: f"deck_{seat}" for seat in seats},
        commander_oracle_ids={seat: () for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.phase = "combat"
    state.step = "declare_blockers"
    state.turn_sequence = 3
    return state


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
    annotations: dict | None = None,
    marked_damage: int = 0,
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=str(object_id),
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=marked_damage,
        annotations=dict(annotations) if annotations else {},
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[str(object_id)] = card
    zone_list = state.players[ctrl if zone == "battlefield" else owner].zones.setdefault(
        zone, []
    )
    zone_list.append(str(object_id))
    return card


class TestP2Sb224(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_and_fragment_integrity_p2_sb_224(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)

        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            record = self.card_db.lookup(handler["card_name"])
            self.assertIsNotNone(record)
            expected_text = record.oracle_text
            for node in handler["nodes"]:
                self.assertEqual(node["match"]["exact_material"], expected_text)

        self.assertTrue(FRAGMENT_PATH.exists())
        fragment = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(fragment["schema_version"], 1)
        self.assertEqual(fragment["batch_id"], "p2-sb-224")
        self.assertNotIn("test_modules", fragment)
        card_map = {c["name"]: c["oracle_id"] for c in fragment["cards"]}
        self.assertEqual(card_map["Razor Rings"], RAZOR_RINGS_ORACLE_ID)
        self.assertEqual(card_map["Bumi Bash"], BUMI_BASH_ORACLE_ID)

    def test_registry_wiring_p2_sb_224(self) -> None:
        for op in (RAZOR_RINGS_OP, BUMI_BASH_OP, BUMI_BASH_TARGET_OP):
            self.assertIn(op, self.registry.operations)
            self.assertIsNotNone(self.registry.handler_for_operation(op))

    def test_razor_rings_targeting_and_excess_life_gain_p2_sb_224(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)

        attacker = _add_card(
            state,
            object_id="1",
            ref="atk_1",
            oracle_id=RAZOR_RINGS_ORACLE_ID,
            printed_name="Grizzly Bears",
            owner="p2",
            annotations={"type_line": "Creature — Bear", "power": 2, "toughness": 2},
        )
        blocker = _add_card(
            state,
            object_id="2",
            ref="blk_1",
            oracle_id=RAZOR_RINGS_ORACLE_ID,
            printed_name="Hill Giant",
            owner="p1",
            annotations={"type_line": "Creature — Giant", "power": 3, "toughness": 3},
            marked_damage=1,
        )
        big_atk = _add_card(
            state,
            object_id="3",
            ref="atk_big",
            oracle_id=RAZOR_RINGS_ORACLE_ID,
            printed_name="Big Beast",
            owner="p2",
            annotations={"type_line": "Creature — Beast", "power": 5, "toughness": 5},
        )
        idle = _add_card(
            state,
            object_id="4",
            ref="idle_1",
            oracle_id=RAZOR_RINGS_ORACLE_ID,
            printed_name="Idle Elf",
            owner="p2",
            annotations={"type_line": "Creature — Elf", "power": 1, "toughness": 1},
        )
        state.combat = CombatState(
            attackers_declared=True,
            blockers_declared=True,
            attackers={"1": "p1", "3": "p1"},
            blockers={"1": ["2"]},
        )

        legal = legal_razor_rings_targets(sink)
        self.assertEqual(legal, ("atk_1", "atk_big", "blk_1"))
        self.assertNotIn(idle.ref, legal)

        handler = self.registry.handler_for_operation(RAZOR_RINGS_OP)
        effect = {
            "op": RAZOR_RINGS_OP,
            "p2_b5_44_version": 1,
            "_actor": "p1",
            "_source_ref": "rr_src",
            "damage": 4,
        }
        prep = handler.prepare(effect, sink)
        self.assertIsNotNone(prep.request)
        self.assertIsNone(prep.auto_continue)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"target_ref": idle.ref}, sink)

        start_life = state.players["p1"].life
        comp = handler.complete(prep.continuation_effect, {"target_ref": attacker.ref}, sink)
        self.assertEqual(len(comp.intents), 1)
        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(attacker.marked_damage, 4)
        self.assertEqual(state.players["p1"].life, start_life + 2)

        # Blocker is 3/3 with 1 marked damage -> lethal=2, excess=2
        life_before_blk = state.players["p1"].life
        execute_creation_intent(
            sink,
            RazorRingsIntent(
                actor="p1",
                source_ref="rr_src_2",
                target_ref=blocker.ref,
                damage=4,
                turn_sequence=3,
            ),
        )
        self.assertEqual(blocker.marked_damage, 5)
        self.assertEqual(state.players["p1"].life, life_before_blk + 2)

        # 5/5 attacker -> excess=0, no life gained
        life_before_big = state.players["p1"].life
        execute_creation_intent(
            sink,
            RazorRingsIntent(
                actor="p1",
                source_ref="rr_src_3",
                target_ref=big_atk.ref,
                damage=4,
                turn_sequence=3,
            ),
        )
        self.assertEqual(big_atk.marked_damage, 4)
        self.assertEqual(state.players["p1"].life, life_before_big)

    def test_razor_rings_fizzles_when_removed_from_combat_p2_sb_224(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        _add_card(
            state,
            object_id="10",
            ref="ex_atk",
            oracle_id=RAZOR_RINGS_ORACLE_ID,
            printed_name="Grizzly Bears",
            owner="p2",
            annotations={"type_line": "Creature — Bear", "power": 2, "toughness": 2},
        )
        state.combat = CombatState()
        start_life = state.players["p1"].life
        _, details = execute_creation_intent(
            sink,
            RazorRingsIntent(
                actor="p1",
                source_ref="rr_src",
                target_ref="ex_atk",
                damage=4,
                turn_sequence=3,
            ),
        )
        self.assertFalse(details["resolved"])
        self.assertEqual(details["damage_dealt"], 0)
        self.assertEqual(state.players["p1"].life, start_life)

    def test_bumi_bash_modal_damage_and_destroy_p2_sb_224(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)

        # p1 controls 3 lands (2 basic, 1 nonbasic)
        _add_card(
            state,
            object_id="1",
            ref="p1_mtn_1",
            oracle_id=BUMI_BASH_ORACLE_ID,
            printed_name="Mountain",
            owner="p1",
            annotations={"type_line": "Basic Land — Mountain"},
        )
        _add_card(
            state,
            object_id="2",
            ref="p1_mtn_2",
            oracle_id=BUMI_BASH_ORACLE_ID,
            printed_name="Mountain",
            owner="p1",
            annotations={"type_line": "Basic Land — Mountain"},
        )
        nonbasic = _add_card(
            state,
            object_id="3",
            ref="p2_nonbasic",
            oracle_id=BUMI_BASH_ORACLE_ID,
            printed_name="Command Tower",
            owner="p2",
            annotations={"type_line": "Land"},
        )
        basic_opp = _add_card(
            state,
            object_id="4",
            ref="p2_basic",
            oracle_id=BUMI_BASH_ORACLE_ID,
            printed_name="Plains",
            owner="p2",
            annotations={"type_line": "Basic Land — Plains"},
        )
        land_creature = _add_card(
            state,
            object_id="5",
            ref="p2_land_cr",
            oracle_id=BUMI_BASH_ORACLE_ID,
            printed_name="Awakened Forest",
            owner="p2",
            annotations={"type_line": "Basic Land Creature — Forest Elemental", "power": 3, "toughness": 3},
        )
        plain_creature = _add_card(
            state,
            object_id="6",
            ref="p2_cr",
            oracle_id=BUMI_BASH_ORACLE_ID,
            printed_name="Hill Giant",
            owner="p2",
            annotations={"type_line": "Creature — Giant", "power": 3, "toughness": 3},
        )
        indestructible_land = _add_card(
            state,
            object_id="7",
            ref="p2_ind_land",
            oracle_id=BUMI_BASH_ORACLE_ID,
            printed_name="Darksteel Citadel",
            owner="p2",
            annotations={"type_line": "Artifact Land", "indestructible": True},
        )

        self.assertEqual(count_controlled_lands(sink, "p1"), 2)
        self.assertEqual(
            legal_bumi_bash_modes(sink),
            (BUMI_BASH_MODE_DAMAGE, BUMI_BASH_MODE_DESTROY),
        )
        self.assertEqual(
            legal_bumi_bash_targets(sink, BUMI_BASH_MODE_DAMAGE),
            ("p2_cr", "p2_land_cr"),
        )
        destroy_legal = legal_bumi_bash_targets(sink, BUMI_BASH_MODE_DESTROY)
        self.assertEqual(
            destroy_legal,
            ("p2_ind_land", "p2_land_cr", "p2_nonbasic"),
        )
        self.assertNotIn(basic_opp.ref, destroy_legal)
        self.assertNotIn(plain_creature.ref, destroy_legal)

        # Two-step choice flow: mode -> target -> damage
        mode_handler = self.registry.handler_for_operation(BUMI_BASH_OP)
        target_handler = self.registry.handler_for_operation(BUMI_BASH_TARGET_OP)
        base_effect = {
            "op": BUMI_BASH_OP,
            "p2_b5_44_version": 1,
            "_actor": "p1",
            "_source_ref": "bb_src",
        }
        prep = mode_handler.prepare(base_effect, sink)
        self.assertIsNotNone(prep.request)
        with self.assertRaises(SemanticChoiceError):
            mode_handler.complete(prep.continuation_effect, {"mode": "invalid"}, sink)

        mode_comp = mode_handler.complete(
            prep.continuation_effect, {"mode": BUMI_BASH_MODE_DAMAGE}, sink
        )
        self.assertEqual(len(mode_comp.prepend_effects), 1)
        followup = mode_comp.prepend_effects[0]
        target_prep = target_handler.prepare(followup, sink)
        self.assertIsNotNone(target_prep.request)
        target_comp = target_handler.complete(
            target_prep.continuation_effect, {"target_ref": plain_creature.ref}, sink
        )
        execute_creation_intent(sink, target_comp.intents[0])
        self.assertEqual(plain_creature.marked_damage, 2)

        # Destroy nonbasic land
        execute_creation_intent(
            sink,
            BumiBashIntent(
                actor="p1",
                source_ref="bb_src_2",
                mode=BUMI_BASH_MODE_DESTROY,
                target_ref=nonbasic.ref,
                turn_sequence=3,
            ),
        )
        self.assertEqual(nonbasic.zone, "graveyard")

        # Destroy land creature (even though it has Basic supertype!)
        execute_creation_intent(
            sink,
            BumiBashIntent(
                actor="p1",
                source_ref="bb_src_3",
                mode=BUMI_BASH_MODE_DESTROY,
                target_ref=land_creature.ref,
                turn_sequence=3,
            ),
        )
        self.assertEqual(land_creature.zone, "graveyard")

        # Indestructible nonbasic land survives destruction
        _, ind_details = execute_creation_intent(
            sink,
            BumiBashIntent(
                actor="p1",
                source_ref="bb_src_4",
                mode=BUMI_BASH_MODE_DESTROY,
                target_ref=indestructible_land.ref,
                turn_sequence=3,
            ),
        )
        self.assertFalse(ind_details["destroyed"])
        self.assertEqual(indestructible_land.zone, "battlefield")

    def test_stack_effect_binding_p2_sb_224(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        src_card = _add_card(
            state,
            object_id="99",
            ref="rr_card",
            oracle_id=RAZOR_RINGS_ORACLE_ID,
            printed_name="Razor Rings",
            owner="p1",
            zone="stack",
        )
        item = StackItem(
            ref="stack_rr",
            stack_id="1",
            label="Razor Rings",
            kind="spell",
            controller="p1",
            source_object_id=src_card.object_id,
            context={"effects": [], "target_ref": "atk_1"},
        )
        raw = {"op": RAZOR_RINGS_OP, "p2_b5_44_version": 1, "damage": 4}
        bound = bind_p2_b5_44_effect(sink, item, raw)
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "rr_card")
        self.assertEqual(bound["target_ref"], "atk_1")

        # Verify _bind_original_occurrence_result integrates cleanly
        bound_item, bound_eff = _bind_original_occurrence_result(sink, item, raw)
        self.assertIs(bound_item, item)
        self.assertEqual(bound_eff["target_ref"], "atk_1")


if __name__ == "__main__":
    unittest.main()
