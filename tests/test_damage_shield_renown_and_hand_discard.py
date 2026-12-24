"""Tests for Enshrouding Mist and Nightsnare semantic runtime and choice handlers."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

import atexit
from tempfile import TemporaryDirectory
from scripts.build_test_database import build_fixture_database

_RECOVERY_FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "functional02-recovery-cards.json"
_RECOVERY_TMPDIR: TemporaryDirectory[str] | None = None
_RECOVERY_DB_PATH: Path | None = None


def _open_recovery_db() -> CardDatabase:
    global _RECOVERY_TMPDIR, _RECOVERY_DB_PATH
    if _RECOVERY_DB_PATH is None:
        _RECOVERY_TMPDIR = TemporaryDirectory(ignore_cleanup_errors=True)
        atexit.register(_RECOVERY_TMPDIR.cleanup)
        _RECOVERY_DB_PATH = Path(_RECOVERY_TMPDIR.name) / "functional02-recovery.sqlite3"
        build_fixture_database([_RECOVERY_FIXTURE_PATH], _RECOVERY_DB_PATH)
    db = CardDatabase(_RECOVERY_DB_PATH)
    atexit.register(db.close)
    return db
from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.semantic_choices.damage_shield_renown_and_hand_discard import (
    DAMAGE_SHIELD_RENOWN_AND_HAND_DISCARD_CHOICE_HANDLERS,
    EnshroudingMistChoiceHandler,
    NightsnareChooseNonlandChoiceHandler,
    NightsnareOpponentDiscardTwoChoiceHandler,
    NightsnareTargetChoiceHandler,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.damage_shield_renown_and_hand_discard import (
    ENSHROUDING_MIST_CAPABILITY,
    ENSHROUDING_MIST_NAME,
    ENSHROUDING_MIST_OP,
    ENSHROUDING_MIST_ORACLE_ID,
    ENSHROUDING_MIST_STATS_KEY,
    NIGHTSNARE_CAPABILITY,
    NIGHTSNARE_CHOOSE_NONLAND_OP,
    NIGHTSNARE_NAME,
    NIGHTSNARE_OPPONENT_DISCARD_TWO_OP,
    NIGHTSNARE_ORACLE_ID,
    NIGHTSNARE_STATS_KEY,
    NIGHTSNARE_TARGET_OP,
    EnshroudingMistIntent,
    NightsnareIntent,
    execute_damage_shield_renown_and_hand_discard_intent,
)

ROOT = Path(__file__).resolve().parents[1]


def _make_card(
    object_id: str,
    ref: str,
    name: str,
    type_line: str,
    owner: str,
    zone: str,
    *,
    controller: str | None = None,
    tapped: bool = False,
    renowned: bool = False,
    annotations: dict | None = None,
) -> CardInstance:
    ann = {"type_line": type_line}
    if annotations:
        ann.update(annotations)
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=f"00000000-0000-0000-0000-{object_id[:12].ljust(12, '0')}",
        printed_name=name,
        owner=owner,
        controller=controller or owner,
        zone=zone,
        tapped=tapped,
        renowned=renowned,
        annotations=ann,
    )


def _make_state(seats: tuple[str, ...] = ("P1", "P2", "P3")) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    state = GameState(
        game_id="test-damage-shield-renown-hand-discard",
        config=GameConfig(seed=42),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.active_player = seats[0]
    state.turn_sequence = 1
    return state


def _make_host(state: GameState) -> SimpleNamespace:
    def _log(actor: str, code: str, summary: str, details: dict) -> None:
        state.events.append(
            Event(
                event_id=len(state.events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=int(getattr(state, "turn_sequence", 0) or 0),
                active_player=str(getattr(state, "active_player", actor) or actor),
                phase="main1",
                step="main1",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )

    return SimpleNamespace(
        state=state,
        _log=_log,
        card_type_line=lambda card: (getattr(card, "annotations", None) or {}).get("type_line", ""),
    )


def _make_stack_item(controller: str, ref: str, label: str) -> StackItem:
    return StackItem(
        stack_id=f"stack:{ref}",
        ref=ref,
        kind="spell",
        controller=controller,
        label=label,
    )


class EnshroudingMistTests(unittest.TestCase):
    def test_pump_and_prevent_all_damage_shield_applied(self) -> None:
        state = _make_state(("P1", "P2"))
        creature = _make_card(
            "c1", "c1", "Consul's Lieutenant", "Creature — Human Soldier", "P1", "battlefield"
        )
        state.cards["c1"] = creature
        state.players["P1"].zones["battlefield"].append("c1")
        host = _make_host(state)
        handler = EnshroudingMistChoiceHandler()
        item = _make_stack_item("P1", "s1", ENSHROUDING_MIST_NAME)

        prep = handler.prepare(host, item, {"op": ENSHROUDING_MIST_OP, "player": "$controller"})
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("c1",))

        comp = handler.complete(host, item, prep.continuation_effect, prep.request, {"target_ref": ["c1"]})
        self.assertEqual(len(comp.intents), 1)
        executed = execute_damage_shield_renown_and_hand_discard_intent(host, comp.intents[0])
        self.assertTrue(executed)

        self.assertEqual(creature.annotations["power_mod"], 1)
        self.assertEqual(creature.annotations["toughness_mod"], 1)
        self.assertEqual(creature.annotations["temp_power_bonus"], 1)
        self.assertEqual(creature.annotations["temp_toughness_bonus"], 1)
        self.assertTrue(creature.annotations["prevent_all_damage"])
        self.assertEqual(len(creature.annotations["damage_prevention_shields"]), 1)
        self.assertEqual(creature.annotations["damage_prevention_shields"][0]["duration"], "end_of_turn")
        rec = state.players["P1"].stats[ENSHROUDING_MIST_STATS_KEY][-1]
        self.assertFalse(rec["fizzled"])
        self.assertTrue(rec["damage_prevented_this_turn"])
        self.assertFalse(rec["renowned"])
        self.assertFalse(rec["untapped"])

    def test_renowned_creature_untaps_and_non_renowned_stays_tapped(self) -> None:
        state = _make_state(("P1", "P2"))
        renowned_card = _make_card(
            "r1", "r1", "Topan Freeblade", "Creature — Human Soldier", "P1", "battlefield",
            tapped=True, renowned=True,
        )
        plain_card = _make_card(
            "p1", "p1", "Grizzly Bears", "Creature — Bear", "P1", "battlefield",
            tapped=True, renowned=False,
        )
        state.cards["r1"] = renowned_card
        state.cards["p1"] = plain_card
        state.players["P1"].zones["battlefield"].extend(["r1", "p1"])
        host = _make_host(state)

        execute_damage_shield_renown_and_hand_discard_intent(
            host, EnshroudingMistIntent(controller="P1", source_ref="s1", target_ref="r1")
        )
        self.assertFalse(renowned_card.tapped)
        self.assertTrue(state.players["P1"].stats[ENSHROUDING_MIST_STATS_KEY][-1]["untapped"])

        execute_damage_shield_renown_and_hand_discard_intent(
            host, EnshroudingMistIntent(controller="P1", source_ref="s2", target_ref="p1")
        )
        self.assertTrue(plain_card.tapped)
        self.assertFalse(state.players["P1"].stats[ENSHROUDING_MIST_STATS_KEY][-1]["untapped"])

    def test_illegal_target_rejected_and_fizzle(self) -> None:
        state = _make_state(("P1", "P2"))
        creature = _make_card(
            "c1", "c1", "Watchwolf", "Creature — Wolf", "P1", "battlefield"
        )
        shroud_creature = _make_card(
            "c2", "c2", "Invisible Stalker", "Creature — Human Rogue", "P2", "battlefield",
            annotations={"hexproof": True},
        )
        land = _make_card("l1", "l1", "Plains", "Basic Land — Plains", "P1", "battlefield")
        state.cards.update({"c1": creature, "c2": shroud_creature, "l1": land})
        state.players["P1"].zones["battlefield"].extend(["c1", "l1"])
        state.players["P2"].zones["battlefield"].append("c2")
        host = _make_host(state)
        handler = EnshroudingMistChoiceHandler()
        item = _make_stack_item("P1", "s1", ENSHROUDING_MIST_NAME)

        prep = handler.prepare(host, item, {"op": ENSHROUDING_MIST_OP})
        self.assertEqual(prep.request.choice.legal_refs, ("c1",))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(host, item, prep.continuation_effect, prep.request, {"target_ref": ["c2"]})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(host, item, prep.continuation_effect, prep.request, {"target_ref": ["l1"]})

        # Simulate target leaving battlefield before resolution (CR 608.2b fizzle).
        creature.zone = "graveyard"
        execute_damage_shield_renown_and_hand_discard_intent(
            host, EnshroudingMistIntent(controller="P1", source_ref="s1", target_ref="c1")
        )
        self.assertTrue(state.players["P1"].stats[ENSHROUDING_MIST_STATS_KEY][-1]["fizzled"])

    def test_multiplayer_target_and_replay_hash_determinism(self) -> None:
        hashes: list[str] = []
        for _ in range(2):
            state = _make_state(("P1", "P2", "P3"))
            ally = _make_card(
                "c3", "c3", "Kytheon's Irregulars", "Creature — Human Soldier", "P3", "battlefield",
                tapped=True, renowned=True,
            )
            state.cards["c3"] = ally
            state.players["P3"].zones["battlefield"].append("c3")
            host = _make_host(state)
            execute_damage_shield_renown_and_hand_discard_intent(
                host, EnshroudingMistIntent(controller="P1", source_ref="s9", target_ref="c3")
            )
            self.assertFalse(ally.tapped)
            hashes.append(authoritative_state_hash(state))
        self.assertEqual(hashes[0], hashes[1])


class NightsnareTests(unittest.TestCase):
    def _seed_hands(self, state: GameState) -> None:
        cards = [
            _make_card("p2_l1", "p2_l1", "Swamp", "Basic Land — Swamp", "P2", "hand"),
            _make_card("p2_s1", "p2_s1", "Murder", "Instant", "P2", "hand"),
            _make_card("p2_c1", "p2_c1", "Runeclaw Bear", "Creature — Bear", "P2", "hand"),
            _make_card("p3_secret", "p3_secret", "Sol Ring", "Artifact", "P3", "hand"),
        ]
        for card in cards:
            state.cards[card.object_id] = card
            state.players[card.owner].zones["hand"].append(card.object_id)

    def test_controller_picks_nonland_card_to_discard(self) -> None:
        state = _make_state(("P1", "P2", "P3"))
        self._seed_hands(state)
        host = _make_host(state)
        target_h = NightsnareTargetChoiceHandler()
        pick_h = NightsnareChooseNonlandChoiceHandler()
        item = _make_stack_item("P1", "ns1", NIGHTSNARE_NAME)

        prep1 = target_h.prepare(host, item, {"op": NIGHTSNARE_TARGET_OP})
        self.assertEqual(prep1.request.choice.legal_values, ("P2", "P3"))
        comp1 = target_h.complete(host, item, prep1.continuation_effect, prep1.request, {"target_opponent": "P2"})
        self.assertEqual(comp1.prepend_effects[0]["op"], NIGHTSNARE_CHOOSE_NONLAND_OP)

        prep2 = pick_h.prepare(host, item, comp1.prepend_effects[0])
        self.assertEqual(prep2.request.choice.legal_refs, ("p2_s1", "p2_c1"))
        comp2 = pick_h.complete(host, item, prep2.continuation_effect, prep2.request, {"chosen_nonland_ref": ["p2_s1"]})
        execute_damage_shield_renown_and_hand_discard_intent(host, comp2.intents[0])

        self.assertNotIn("p2_s1", state.players["P2"].zones["hand"])
        self.assertIn("p2_s1", state.players["P2"].zones["graveyard"])
        self.assertIn("p2_l1", state.players["P2"].zones["hand"])
        self.assertIn("p2_c1", state.players["P2"].zones["hand"])
        rec = state.players["P1"].stats[NIGHTSNARE_STATS_KEY][-1]
        self.assertEqual(rec["branch"], "controller_picked_nonland")
        self.assertEqual(rec["discarded_refs"], ["p2_s1"])

    def test_decline_routes_to_opponent_choosing_two_cards(self) -> None:
        state = _make_state(("P1", "P2", "P3"))
        self._seed_hands(state)
        host = _make_host(state)
        pick_h = NightsnareChooseNonlandChoiceHandler()
        opp_h = NightsnareOpponentDiscardTwoChoiceHandler()
        item = _make_stack_item("P1", "ns2", NIGHTSNARE_NAME)

        prep2 = pick_h.prepare(host, item, {"op": NIGHTSNARE_CHOOSE_NONLAND_OP, "target_opponent": "P2"})
        comp2 = pick_h.complete(host, item, prep2.continuation_effect, prep2.request, {"chosen_nonland_ref": []})
        self.assertEqual(len(comp2.intents), 0)
        self.assertEqual(comp2.prepend_effects[0]["op"], NIGHTSNARE_OPPONENT_DISCARD_TWO_OP)

        prep3 = opp_h.prepare(host, item, comp2.prepend_effects[0])
        self.assertEqual(prep3.request.public_context["deciding_player"], "P2")
        self.assertEqual(prep3.request.choice.minimum, 2)
        self.assertEqual(prep3.request.choice.maximum, 2)
        comp3 = opp_h.complete(
            host, item, prep3.continuation_effect, prep3.request, {"opponent_discard_refs": ["p2_l1", "p2_c1"]}
        )
        execute_damage_shield_renown_and_hand_discard_intent(host, comp3.intents[0])

        self.assertEqual(state.players["P2"].zones["hand"], ["p2_s1"])
        self.assertEqual(set(state.players["P2"].zones["graveyard"]), {"p2_l1", "p2_c1"})
        rec = state.players["P1"].stats[NIGHTSNARE_STATS_KEY][-1]
        self.assertEqual(rec["branch"], "opponent_discard_two")

    def test_all_lands_and_short_hand_branches(self) -> None:
        # All-lands hand with 3 cards -> auto-continues to opponent picking 2.
        state = _make_state(("P1", "P2"))
        for i in range(1, 4):
            card = _make_card(f"l{i}", f"l{i}", "Swamp", "Basic Land — Swamp", "P2", "hand")
            state.cards[card.object_id] = card
            state.players["P2"].zones["hand"].append(card.object_id)
        host = _make_host(state)
        pick_h = NightsnareChooseNonlandChoiceHandler()
        item = _make_stack_item("P1", "ns3", NIGHTSNARE_NAME)
        prep = pick_h.prepare(host, item, {"op": NIGHTSNARE_CHOOSE_NONLAND_OP, "target_opponent": "P2"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(prep.auto_continue.prepend_effects[0]["op"], NIGHTSNARE_OPPONENT_DISCARD_TWO_OP)

        # Short hand with 2 cards -> declining discards both automatically (CR 701.9b).
        short_state = _make_state(("P1", "P2"))
        for oid, name, tl in (("s_a", "Forest", "Basic Land — Forest"), ("s_b", "Elvish Mystic", "Creature — Elf Druid")):
            card = _make_card(oid, oid, name, tl, "P2", "hand")
            short_state.cards[oid] = card
            short_state.players["P2"].zones["hand"].append(oid)
        short_host = _make_host(short_state)
        prep_short = pick_h.prepare(short_host, item, {"op": NIGHTSNARE_CHOOSE_NONLAND_OP, "target_opponent": "P2"})
        comp_short = pick_h.complete(short_host, item, prep_short.continuation_effect, prep_short.request, {"chosen_nonland_ref": []})
        execute_damage_shield_renown_and_hand_discard_intent(short_host, comp_short.intents[0])
        self.assertEqual(short_state.players["P2"].zones["hand"], [])
        self.assertEqual(set(short_state.players["P2"].zones["graveyard"]), {"s_a", "s_b"})

    def test_rejects_land_pick_and_invalid_targets(self) -> None:
        state = _make_state(("P1", "P2", "P3"))
        self._seed_hands(state)
        host = _make_host(state)
        target_h = NightsnareTargetChoiceHandler()
        pick_h = NightsnareChooseNonlandChoiceHandler()
        opp_h = NightsnareOpponentDiscardTwoChoiceHandler()
        item = _make_stack_item("P1", "ns4", NIGHTSNARE_NAME)

        prep1 = target_h.prepare(host, item, {"op": NIGHTSNARE_TARGET_OP})
        with self.assertRaises(SemanticChoiceError):
            target_h.complete(host, item, prep1.continuation_effect, prep1.request, {"target_opponent": "P1"})

        prep2 = pick_h.prepare(host, item, {"op": NIGHTSNARE_CHOOSE_NONLAND_OP, "target_opponent": "P2"})
        with self.assertRaises(SemanticChoiceError):
            pick_h.complete(host, item, prep2.continuation_effect, prep2.request, {"chosen_nonland_ref": ["p2_l1"]})
        with self.assertRaises(SemanticChoiceError):
            pick_h.complete(host, item, prep2.continuation_effect, prep2.request, {"chosen_nonland_ref": ["p3_secret"]})

        prep3 = opp_h.prepare(host, item, {"op": NIGHTSNARE_OPPONENT_DISCARD_TWO_OP, "target_opponent": "P2"})
        with self.assertRaises(SemanticChoiceError):
            opp_h.complete(host, item, prep3.continuation_effect, prep3.request, {"opponent_discard_refs": ["p2_l1"]})

    def test_privacy_only_reveals_target_opponent_hand_in_multiplayer(self) -> None:
        hashes: list[str] = []
        for _ in range(2):
            state = _make_state(("P1", "P2", "P3"))
            self._seed_hands(state)
            host = _make_host(state)
            pick_h = NightsnareChooseNonlandChoiceHandler()
            item = _make_stack_item("P1", "ns5", NIGHTSNARE_NAME)
            prep = pick_h.prepare(host, item, {"op": NIGHTSNARE_CHOOSE_NONLAND_OP, "target_opponent": "P2"})
            revealed_refs = {entry["ref"] for entry in prep.request.public_context["revealed_hand"]}
            self.assertEqual(revealed_refs, {"p2_l1", "p2_s1", "p2_c1"})
            self.assertNotIn("p3_secret", revealed_refs)
            execute_damage_shield_renown_and_hand_discard_intent(
                host,
                NightsnareIntent(
                    controller="P1",
                    source_ref="ns5",
                    target_opponent="P2",
                    chosen_nonland_ref="p2_c1",
                    mode="controller_picked",
                ),
            )
            hashes.append(authoritative_state_hash(state))
        self.assertEqual(hashes[0], hashes[1])


class RegistrationAndSpecTests(unittest.TestCase):
    def test_registry_and_wire_spec_registration(self) -> None:
        registry = SemanticChoiceRegistry(())
        for handler in DAMAGE_SHIELD_RENOWN_AND_HAND_DISCARD_CHOICE_HANDLERS:
            registry.register(handler)

        handlers = load_p2_wire_spec_handlers()
        all_faces = {fn for h in handlers for fn in h.face_names}
        self.assertIn(ENSHROUDING_MIST_NAME, all_faces)
        self.assertIn(NIGHTSNARE_NAME, all_faces)

    def test_capability_fragment_schema(self) -> None:
        frag_path = ROOT / "local" / "cap-fragments" / "damage_shield_renown_and_hand_discard.json"
        if not frag_path.exists():
            self.skipTest(f"gitignored local fragment absent: {frag_path}")
        self.assertTrue(frag_path.exists())
        frag = json.loads(frag_path.read_text(encoding="utf-8"))
        caps = {entry["id"]: entry for entry in frag["capabilities"]}
        self.assertIn(ENSHROUDING_MIST_CAPABILITY, caps)
        self.assertIn(NIGHTSNARE_CAPABILITY, caps)

        rule_index = json.loads((ROOT / "rules" / "rule-index.json").read_text(encoding="utf-8"))
        valid_rules = {str(r["rule_id"]) for r in rule_index["rules"]}
        for entry in caps.values():
            for rule_id in entry["official_rules"]:
                self.assertIn(rule_id, valid_rules)

    def test_oracle_compilation_if_db_available(self) -> None:
        db = _open_recovery_db()
        for oracle_id, name in (
            (ENSHROUDING_MIST_ORACLE_ID, ENSHROUDING_MIST_NAME),
            (NIGHTSNARE_ORACLE_ID, NIGHTSNARE_NAME),
        ):
            card = db.lookup_oracle(oracle_id) if hasattr(db, "lookup_oracle") else db.lookup(name)
            self.assertIsNotNone(card)
            compiled = compile_oracle_card(card)
            self.assertTrue(compiled.faces[0].nodes)


if __name__ == "__main__":
    unittest.main()
