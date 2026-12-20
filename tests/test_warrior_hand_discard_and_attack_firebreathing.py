"""Tests for Diplomacy of the Wastes and Dragonrage semantic runtime, choice
handlers, and wire specs.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_choices.warrior_hand_discard_and_attack_firebreathing import (
    DiplomacyOfTheWastesChoiceHandler,
    DragonrageChoiceHandler,
    WARRIOR_HAND_DISCARD_AND_ATTACK_FIREBREATHING_CHOICE_HANDLERS,
    register_warrior_hand_discard_and_attack_firebreathing_choices,
)
from quorune.semantic_runtime.warrior_hand_discard_and_attack_firebreathing import (
    DIPLOMACY_OF_THE_WASTES_CAPABILITY,
    DIPLOMACY_OF_THE_WASTES_EVENT,
    DIPLOMACY_OF_THE_WASTES_NAME,
    DIPLOMACY_OF_THE_WASTES_OP,
    DIPLOMACY_OF_THE_WASTES_ORACLE_ID,
    DRAGONRAGE_ABILITY_TEXT,
    DRAGONRAGE_CAPABILITY,
    DRAGONRAGE_EVENT,
    DRAGONRAGE_NAME,
    DRAGONRAGE_OP,
    DRAGONRAGE_ORACLE_ID,
    DiplomacyOfTheWastesIntent,
    DragonrageIntent,
    activate_dragonrage_firebreathing,
    bind_warrior_hand_discard_and_attack_firebreathing_effect,
    controls_warrior,
    dragonrage_power_bonus_for_turn,
    execute_warrior_hand_discard_and_attack_firebreathing_intent,
    has_dragonrage_firebreathing,
)
from tests.common import resolve_pinned_card_db


class _FakeHost:
    def __init__(
        self,
        state: GameState,
        active_seats: tuple[str, ...] | None = None,
    ) -> None:
        self.state = state
        self.active_seats = (
            active_seats if active_seats is not None else tuple(state.turn_order)
        )
        self.events: list[dict[str, Any]] = []

    def _log(
        self,
        actor: str,
        code: str,
        summary: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.events.append(
            {
                "actor": actor,
                "code": code,
                "summary": summary,
                "details": dict(details or {}),
            }
        )


def _make_state(
    seats: tuple[str, ...] = ("p1", "p2", "p3"),
    *,
    life: int = 40,
    turn_number: int = 1,
    phase: str = "combat",
    step: str = "declare_attackers",
) -> GameState:
    players = {
        seat: PlayerState(seat=seat, name=seat, in_game=True, life=life)
        for seat in seats
    }
    state = GameState(
        game_id="test-warrior-discard-firebreath",
        config=GameConfig(),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.active_player = seats[0]
    state.turn_sequence = turn_number
    state.phase = phase
    state.step = step
    return state


def _add_card(
    state: GameState,
    ref: str,
    *,
    name: str,
    type_line: str,
    owner: str,
    controller: str | None = None,
    zone: str = "hand",
    attacking: bool = False,
    annotations: dict[str, Any] | None = None,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    ann = dict(annotations or {})
    ann.setdefault("type_line", type_line)
    if attacking:
        ann["attacking"] = True
    card = CardInstance(
        object_id=ref,
        ref=ref,
        oracle_id=f"oid-{ref}",
        printed_name=name,
        marked_damage=0,
        owner=owner,
        controller=ctrl,
        zone=zone,
        annotations=ann,
    )
    state.cards[ref] = card
    if zone == "hand":
        hand = getattr(state.players[owner], "hand", None)
        if isinstance(hand, list):
            hand.append(ref)
    elif zone == "graveyard":
        gy = getattr(state.players[owner], "graveyard", None)
        if isinstance(gy, list):
            gy.append(ref)
    elif zone == "battlefield":
        bf = getattr(state, "battlefield", None)
        if isinstance(bf, list):
            bf.append(ref)
    return card


def _make_stack_item(
    ref: str,
    *,
    name: str,
    controller: str,
    targets: tuple[str, ...] = (),
    context: dict[str, Any] | None = None,
) -> StackItem:
    return StackItem(
        stack_id=f"stack-{ref}",
        ref=ref,
        kind="spell",
        controller=controller,
        label=name,
        card_object_id=ref,
        source_object_id=ref,
        targets=targets,
        context=context or {},
        mana_spent_counts=None,
    )


class WarriorHandDiscardAndAttackFirebreathingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = SemanticChoiceRegistry(())
        register_warrior_hand_discard_and_attack_firebreathing_choices(self.registry)

    def test_handlers_registered_and_wire_spec_valid(self) -> None:
        self.assertEqual(
            len(WARRIOR_HAND_DISCARD_AND_ATTACK_FIREBREATHING_CHOICE_HANDLERS), 2
        )
        self.assertIsInstance(
            self.registry.handler_for_operation(DIPLOMACY_OF_THE_WASTES_OP),
            DiplomacyOfTheWastesChoiceHandler,
        )
        self.assertIsInstance(
            self.registry.handler_for_operation(DRAGONRAGE_OP),
            DragonrageChoiceHandler,
        )
        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "warrior_hand_discard_and_attack_firebreathing.json"
        )
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(len(data["handlers"]), 2)
        cap_deps = {
            dep
            for h in data["handlers"]
            for n in h["nodes"]
            for dep in n["capability_deps"]
        }
        self.assertEqual(
            cap_deps,
            {DIPLOMACY_OF_THE_WASTES_CAPABILITY, DRAGONRAGE_CAPABILITY},
        )

    def test_oracle_card_metadata_matches_pinned_db(self) -> None:
        from quorune.carddb import CardDatabase

        db_path = resolve_pinned_card_db()
        if db_path is None:
            self.skipTest("Pinned card DB not available")
        db = CardDatabase(db_path)
        diplomacy = db.lookup(DIPLOMACY_OF_THE_WASTES_NAME)
        self.assertEqual(diplomacy.oracle_id, DIPLOMACY_OF_THE_WASTES_ORACLE_ID)
        dragonrage = db.lookup(DRAGONRAGE_NAME)
        self.assertEqual(dragonrage.oracle_id, DRAGONRAGE_ORACLE_ID)
        from quorune.rules.capabilities import (
            DEFAULT_CAPABILITY_REGISTRY,
            read_capability_registry_document,
        )

        raw = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        frag_path = (
            Path(__file__).resolve().parent.parent
            / "local"
            / "cap-fragments"
            / "warrior_hand_discard_and_attack_firebreathing.json"
        )
        if frag_path.exists():
            frag = json.loads(frag_path.read_text(encoding="utf-8"))
            existing = {c["id"] for c in raw["capabilities"]}
            for entry in frag["capabilities"]:
                if entry["id"] not in existing:
                    raw["capabilities"].append(entry)
                    existing.add(entry["id"])
        cap_reg = CapabilityRegistry(raw)
        for rec in (diplomacy, dragonrage):
            ir = compile_oracle_card(rec, capability_registry=cap_reg)
            self.assertEqual(len(ir.faces), 1)
            self.assertEqual(len(ir.faces[0].nodes), 1)

    # ------------------------------------------------------------------
    # Diplomacy of the Wastes
    # ------------------------------------------------------------------

    def test_reveal_discard_nonland_with_and_without_warrior(self) -> None:
        # Without Warrior: discard happens, no life loss.
        state = _make_state()
        host = _FakeHost(state)
        _add_card(state, "opp_land", name="Swamp", type_line="Basic Land — Swamp", owner="p2", zone="hand")
        _add_card(state, "opp_spell", name="Sign in Blood", type_line="Sorcery", owner="p2", zone="hand")
        _add_card(state, "p1_elf", name="Elvish Mystic", type_line="Creature — Elf Druid", owner="p1", zone="battlefield")
        self.assertFalse(controls_warrior(host, "p1"))

        handler = DiplomacyOfTheWastesChoiceHandler()
        item = _make_stack_item("dip-1", name=DIPLOMACY_OF_THE_WASTES_NAME, controller="p1", targets=("p2",))
        bound = bind_warrior_hand_discard_and_attack_firebreathing_effect(
            host, item, {"op": DIPLOMACY_OF_THE_WASTES_OP}
        )
        assert bound is not None
        prep = handler.prepare(host, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("opp_spell",))
        self.assertEqual(
            prep.request.public_context["revealed_hand_refs"],
            ("opp_land", "opp_spell"),
        )
        comp = handler.complete(host, prep.request, prep.continuation_effect, {"chosen_card_ref": "opp_spell"})
        self.assertEqual(len(comp.intents), 1)
        _actor, details = execute_warrior_hand_discard_and_attack_firebreathing_intent(host, comp.intents[0])
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["discarded_ref"], "opp_spell")
        self.assertEqual(state.cards["opp_spell"].zone, "graveyard")
        self.assertEqual(state.cards["opp_land"].zone, "hand")
        self.assertFalse(details["controlled_warrior"])
        self.assertEqual(details["life_lost"], 0)
        self.assertEqual(state.players["p2"].life, 40)

        # With Warrior: discard happens AND target opponent loses 2 life.
        _add_card(state, "opp_crea", name="Bear Cub", type_line="Creature — Bear", owner="p2", zone="hand")
        _add_card(state, "p1_warrior", name="Zurgo Bellstriker", type_line="Legendary Creature — Orc Warrior", owner="p1", zone="battlefield")
        self.assertTrue(controls_warrior(host, "p1"))

        intent = DiplomacyOfTheWastesIntent(
            controller="p1",
            source_ref="dip-2",
            target_player="p2",
            chosen_card_ref="opp_crea",
        )
        _actor2, details2 = execute_warrior_hand_discard_and_attack_firebreathing_intent(host, intent)
        self.assertEqual(details2["discarded_ref"], "opp_crea")
        self.assertEqual(state.cards["opp_crea"].zone, "graveyard")
        self.assertTrue(details2["controlled_warrior"])
        self.assertEqual(details2["life_lost"], 2)
        self.assertEqual(state.players["p2"].life, 38)
        self.assertEqual(host.events[-1]["code"], DIPLOMACY_OF_THE_WASTES_EVENT)

    def test_warrior_life_loss_with_empty_hand_and_all_lands(self) -> None:
        # Scryfall ruling (2014-11-24): target opponent loses 2 life if you
        # control a Warrior even if no card was discarded.
        state = _make_state()
        host = _FakeHost(state)
        _add_card(state, "p1_war", name="Mardu Woe-Reaper", type_line="Creature — Human Warrior", owner="p1", zone="battlefield")

        # Empty hand
        handler = DiplomacyOfTheWastesChoiceHandler()
        item = _make_stack_item("dip-empty", name=DIPLOMACY_OF_THE_WASTES_NAME, controller="p1", targets=("p2",))
        prep = handler.prepare(host, item, {"op": DIPLOMACY_OF_THE_WASTES_OP, "controller": "p1", "target_player": "p2"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        _a1, d1 = execute_warrior_hand_discard_and_attack_firebreathing_intent(host, prep.preparation_intents[0])
        self.assertEqual(d1["revealed_hand_refs"], [])
        self.assertEqual(d1["discarded_ref"], "")
        self.assertTrue(d1["controlled_warrior"])
        self.assertEqual(state.players["p2"].life, 38)

        # All-land hand
        _add_card(state, "opp_plains", name="Plains", type_line="Basic Land — Plains", owner="p2", zone="hand")
        prep2 = handler.prepare(host, item, {"op": DIPLOMACY_OF_THE_WASTES_OP, "controller": "p1", "target_player": "p2"})
        self.assertIsNone(prep2.request)
        self.assertIsNotNone(prep2.auto_continue)
        _a2, d2 = execute_warrior_hand_discard_and_attack_firebreathing_intent(host, prep2.preparation_intents[0])
        self.assertEqual(d2["revealed_hand_refs"], ["opp_plains"])
        self.assertEqual(d2["discarded_ref"], "")
        self.assertEqual(state.cards["opp_plains"].zone, "hand")
        self.assertEqual(state.players["p2"].life, 36)

    def test_multiplayer_opponent_selection_and_other_players_untouched(self) -> None:
        state = _make_state(seats=("p1", "p2", "p3"))
        host = _FakeHost(state)
        _add_card(state, "p2_card", name="Doom Blade", type_line="Instant", owner="p2", zone="hand")
        _add_card(state, "p3_card", name="Counterspell", type_line="Instant", owner="p3", zone="hand")
        _add_card(state, "p1_war", name="Boldwyr Intimidator", type_line="Creature — Giant Warrior", owner="p1", zone="battlefield")

        handler = DiplomacyOfTheWastesChoiceHandler()
        item = _make_stack_item("dip-mp", name=DIPLOMACY_OF_THE_WASTES_NAME, controller="p1")
        prep1 = handler.prepare(host, item, {"op": DIPLOMACY_OF_THE_WASTES_OP, "controller": "p1"})
        self.assertIsNotNone(prep1.request)
        self.assertEqual(prep1.request.choice.legal_values, ("p2", "p3"))
        comp1 = handler.complete(host, prep1.request, prep1.continuation_effect, {"target_player": "p3"})
        self.assertEqual(len(comp1.prepend_effects), 1)

        prep2 = handler.prepare(host, item, comp1.prepend_effects[0])
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.choice.legal_refs, ("p3_card",))
        comp2 = handler.complete(host, prep2.request, prep2.continuation_effect, {"chosen_card_ref": "p3_card"})
        execute_warrior_hand_discard_and_attack_firebreathing_intent(host, comp2.intents[0])

        self.assertEqual(state.cards["p3_card"].zone, "graveyard")
        self.assertEqual(state.players["p3"].life, 38)
        self.assertEqual(state.cards["p2_card"].zone, "hand")
        self.assertEqual(state.players["p2"].life, 40)

    def test_hand_reveal_exposes_full_hand_in_public_context(self) -> None:
        state = _make_state()
        host = _FakeHost(state)
        _add_card(state, "opp_land", name="Mountain", type_line="Basic Land — Mountain", owner="p2", zone="hand")
        _add_card(state, "opp_bolt", name="Lightning Bolt", type_line="Instant", owner="p2", zone="hand")
        handler = DiplomacyOfTheWastesChoiceHandler()
        item = _make_stack_item("dip-priv", name=DIPLOMACY_OF_THE_WASTES_NAME, controller="p1", targets=("p2",))
        prep = handler.prepare(host, item, {"op": DIPLOMACY_OF_THE_WASTES_OP, "controller": "p1", "target_player": "p2"})
        self.assertEqual(prep.request.choice.visibility, "public")
        self.assertEqual(prep.request.public_context["revealed_hand_refs"], ("opp_bolt", "opp_land"))
        self.assertEqual(prep.request.choice.legal_refs, ("opp_bolt",))

    def test_rejects_land_choice_and_self_target_and_illegal_target_fizzles(self) -> None:
        state = _make_state()
        host = _FakeHost(state)
        _add_card(state, "opp_land", name="Forest", type_line="Basic Land — Forest", owner="p2", zone="hand")
        _add_card(state, "opp_spell", name="Growth Spiral", type_line="Instant", owner="p2", zone="hand")
        _add_card(state, "p1_war", name="Blood-Chin Rager", type_line="Creature — Human Warrior", owner="p1", zone="battlefield")

        handler = DiplomacyOfTheWastesChoiceHandler()
        item = _make_stack_item("dip-neg", name=DIPLOMACY_OF_THE_WASTES_NAME, controller="p1", targets=("p2",))
        prep = handler.prepare(host, item, {"op": DIPLOMACY_OF_THE_WASTES_OP, "controller": "p1", "target_player": "p2"})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(host, prep.request, prep.continuation_effect, {"chosen_card_ref": "opp_land"})

        # Self target is illegal and fizzles without discarding or life loss.
        self_intent = DiplomacyOfTheWastesIntent(controller="p1", source_ref="dip-self", target_player="p1", chosen_card_ref="opp_spell")
        _a, d_self = execute_warrior_hand_discard_and_attack_firebreathing_intent(host, self_intent)
        self.assertTrue(d_self["fizzled"])
        self.assertEqual(d_self["life_lost"], 0)
        self.assertEqual(state.players["p1"].life, 40)

        # Target gains hexproof before resolution -> fizzles even with Warrior.
        state.players["p2"].stats["hexproof"] = True
        hex_intent = DiplomacyOfTheWastesIntent(controller="p1", source_ref="dip-hex", target_player="p2", chosen_card_ref="opp_spell")
        _a2, d_hex = execute_warrior_hand_discard_and_attack_firebreathing_intent(host, hex_intent)
        self.assertTrue(d_hex["fizzled"])
        self.assertEqual(d_hex["revealed_hand_refs"], [])
        self.assertEqual(d_hex["discarded_ref"], "")
        self.assertEqual(d_hex["life_lost"], 0)
        self.assertEqual(state.cards["opp_spell"].zone, "hand")
        self.assertEqual(state.players["p2"].life, 40)

    def test_diplomacy_deterministic_state_hash_and_bind(self) -> None:
        hashes: list[str] = []
        for _ in range(2):
            state = _make_state()
            host = _FakeHost(state)
            _add_card(state, "opp_s", name="Duress", type_line="Sorcery", owner="p2", zone="hand")
            _add_card(state, "p1_w", name="Surrak", type_line="Legendary Creature — Human Warrior", owner="p1", zone="battlefield")
            item = _make_stack_item("dip-r", name=DIPLOMACY_OF_THE_WASTES_NAME, controller="p1", targets=("p2",), context={"chosen_card_ref": "opp_s"})
            bound = bind_warrior_hand_discard_and_attack_firebreathing_effect(host, item, {"op": DIPLOMACY_OF_THE_WASTES_OP})
            assert bound is not None
            prep = DiplomacyOfTheWastesChoiceHandler().prepare(host, item, bound)
            execute_warrior_hand_discard_and_attack_firebreathing_intent(host, prep.preparation_intents[0])
            hashes.append(authoritative_state_hash(state))
        self.assertEqual(hashes[0], hashes[1])

    # ------------------------------------------------------------------
    # Dragonrage
    # ------------------------------------------------------------------

    def test_dragonrage_adds_red_and_grants_firebreathing_to_attackers(self) -> None:
        state = _make_state(turn_number=3, phase="combat", step="declare_attackers")
        host = _FakeHost(state)
        a1 = _add_card(state, "atk_1", name="Goblin Guide", type_line="Creature — Goblin Scout", owner="p1", zone="battlefield", attacking=True)
        a2 = _add_card(state, "atk_2", name="Monastery Swiftspear", type_line="Creature — Human Monk", owner="p1", zone="battlefield", attacking=True)
        idle = _add_card(state, "idle_1", name="Wall of Omens", type_line="Creature — Wall", owner="p1", zone="battlefield", attacking=False)

        handler = DragonrageChoiceHandler()
        item = _make_stack_item("dr-1", name=DRAGONRAGE_NAME, controller="p1")
        bound = bind_warrior_hand_discard_and_attack_firebreathing_effect(host, item, {"op": DRAGONRAGE_OP})
        assert bound is not None
        prep = handler.prepare(host, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        _actor, details = execute_warrior_hand_discard_and_attack_firebreathing_intent(host, prep.preparation_intents[0])

        self.assertEqual(details["red_mana_added"], 2)
        self.assertEqual(state.players["p1"].mana_pool["R"], 2)
        self.assertFalse(details["is_mana_ability"])
        self.assertTrue(details["uses_stack"])
        self.assertEqual(details["granted_ability"], DRAGONRAGE_ABILITY_TEXT)
        self.assertTrue(has_dragonrage_firebreathing(host, a1, turn_sequence=3))
        self.assertTrue(has_dragonrage_firebreathing(host, a2, turn_sequence=3))
        self.assertFalse(has_dragonrage_firebreathing(host, idle, turn_sequence=3))

    def test_locked_set_excludes_later_attackers_and_allows_firebreathing_activation(self) -> None:
        state = _make_state(turn_number=4, phase="combat", step="declare_attackers")
        host = _FakeHost(state)
        a1 = _add_card(state, "atk_early", name="Zurgo Helmsmasher", type_line="Legendary Creature — Orc Warrior", owner="p1", zone="battlefield", attacking=True)
        execute_warrior_hand_discard_and_attack_firebreathing_intent(
            host, DragonrageIntent(controller="p1", source_ref="dr-lock", turn_sequence=4)
        )
        # Creature that enters attacking AFTER resolution does NOT gain it (CR 611.2c / ruling 1).
        late = _add_card(state, "atk_late", name="Goblin Token", type_line="Creature — Goblin", owner="p1", zone="battlefield", attacking=True)
        self.assertTrue(has_dragonrage_firebreathing(host, a1, turn_sequence=4))
        self.assertFalse(has_dragonrage_firebreathing(host, late, turn_sequence=4))

        # Spend the generated {R} to pump atk_early by +1/+0 until end of turn.
        res = activate_dragonrage_firebreathing(host, "p1", "atk_early", turn_sequence=4)
        self.assertEqual(res["power_bonus_eot"], 1)
        self.assertEqual(dragonrage_power_bonus_for_turn(host, a1, turn_sequence=4), 1)
        self.assertEqual(state.players["p1"].mana_pool["R"], 0)

    def test_counts_only_controllers_attacking_creatures(self) -> None:
        state = _make_state(seats=("p1", "p2", "p3"), turn_number=2)
        host = _FakeHost(state)
        _add_card(state, "p1_atk", name="Isamaru", type_line="Legendary Creature — Hound", owner="p1", zone="battlefield", attacking=True)
        opp_atk = _add_card(state, "p2_atk", name="Savannah Lions", type_line="Creature — Cat", owner="p2", zone="battlefield", attacking=True)
        _actor, details = execute_warrior_hand_discard_and_attack_firebreathing_intent(
            host, DragonrageIntent(controller="p1", source_ref="dr-mp", turn_sequence=2)
        )
        self.assertEqual(details["red_mana_added"], 1)
        self.assertEqual(details["granted_firebreathing_refs"], ["p1_atk"])
        self.assertFalse(has_dragonrage_firebreathing(host, opp_atk, turn_sequence=2))

    def test_before_declare_attackers_adds_zero_and_activation_guards(self) -> None:
        state = _make_state(turn_number=1, phase="main1", step="main1")
        host = _FakeHost(state)
        c1 = _add_card(state, "c1", name="Hill Giant", type_line="Creature — Giant", owner="p1", zone="battlefield", attacking=False)
        _actor, details = execute_warrior_hand_discard_and_attack_firebreathing_intent(
            host, DragonrageIntent(controller="p1", source_ref="dr-early", turn_sequence=1, phase="main1", step="main1")
        )
        self.assertEqual(details["red_mana_added"], 0)
        self.assertEqual(details["granted_firebreathing_refs"], [])
        self.assertFalse(has_dragonrage_firebreathing(host, c1, turn_sequence=1))
        with self.assertRaises(Exception):
            activate_dragonrage_firebreathing(host, "p1", "c1", turn_sequence=1)

    def test_dragonrage_logs_public_stack_resolution_event(self) -> None:
        state = _make_state(turn_number=2)
        host = _FakeHost(state)
        _add_card(state, "atk_pub", name="Shivan Dragon", type_line="Creature — Dragon", owner="p1", zone="battlefield", attacking=True)
        execute_warrior_hand_discard_and_attack_firebreathing_intent(
            host, DragonrageIntent(controller="p1", source_ref="dr-pub", turn_sequence=2)
        )
        self.assertEqual(len(host.events), 1)
        self.assertEqual(host.events[0]["code"], DRAGONRAGE_EVENT)
        self.assertTrue(host.events[0]["details"]["uses_stack"])
        self.assertFalse(host.events[0]["details"]["is_mana_ability"])

    def test_dragonrage_deterministic_state_hash_and_eot_expiry(self) -> None:
        hashes: list[str] = []
        for _ in range(2):
            state = _make_state(turn_number=5)
            host = _FakeHost(state)
            a1 = _add_card(state, "atk_det", name="Ball Lightning", type_line="Creature — Elemental", owner="p1", zone="battlefield", attacking=True)
            execute_warrior_hand_discard_and_attack_firebreathing_intent(
                host, DragonrageIntent(controller="p1", source_ref="dr-det", turn_sequence=5)
            )
            self.assertTrue(has_dragonrage_firebreathing(host, a1, turn_sequence=5))
            # Next turn (after cleanup step): grant has expired.
            self.assertFalse(has_dragonrage_firebreathing(host, a1, turn_sequence=6))
            hashes.append(authoritative_state_hash(state))
        self.assertEqual(hashes[0], hashes[1])


if __name__ == "__main__":
    unittest.main()
