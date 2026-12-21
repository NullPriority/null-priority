"""Tests for Creeping Dread and Sparkmage's Gambit semantic runtime and choice handlers."""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_choices.upkeep_discard_and_cant_block_ping import (
    CreepingDreadChoiceHandler,
    SparkmagesGambitChoiceHandler,
    UPKEEP_DISCARD_AND_CANT_BLOCK_PING_CHOICE_HANDLERS,
    register_upkeep_discard_and_cant_block_ping_choices,
)
from quorune.semantic_runtime.upkeep_discard_and_cant_block_ping import (
    CREEPING_DREAD_CAPABILITY,
    CREEPING_DREAD_NAME,
    CREEPING_DREAD_OP,
    CREEPING_DREAD_ORACLE_ID,
    CreepingDreadDiscardIntent,
    SPARKMAGES_GAMBIT_CAPABILITY,
    SPARKMAGES_GAMBIT_NAME,
    SPARKMAGES_GAMBIT_OP,
    SPARKMAGES_GAMBIT_ORACLE_ID,
    SparkmagesGambitIntent,
    bind_upkeep_discard_and_cant_block_ping_effect,
    can_block_with_gambit,
    cant_block_refs_for_turn,
    execute_upkeep_discard_and_cant_block_ping_intent,
)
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


class _FakeHost:
    def __init__(self, state: GameState, active_seats: tuple[str, ...] | None = None) -> None:
        self.state = state
        self.active_seats = active_seats if active_seats is not None else tuple(state.turn_order)
        self.events: list[dict[str, Any]] = []

    def log_event(self, event_type: str, text: str, actor: str, details: dict[str, Any] | None = None) -> None:
        self.events.append(
            {
                "event_type": event_type,
                "text": text,
                "actor": actor,
                "details": dict(details or {}),
            }
        )


def _make_state(seats: tuple[str, ...] = ("p1", "p2", "p3"), *, life: int = 40, turn_number: int = 1) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True, life=life) for seat in seats}
    state = GameState(
        game_id="test-upkeep-discard-gambit",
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
    return state


def _add_card(
    state: GameState,
    ref: str,
    *,
    name: str,
    type_line: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    oracle_id: str | None = None,
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=ref,
        ref=ref,
        oracle_id=oracle_id or f"oracle-{ref}",
        printed_name=name,
        marked_damage=0,
        annotations={"type_line": type_line},
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[ref] = card
    pstate = state.players[owner if zone != "battlefield" else ctrl]
    zone_list = getattr(pstate, zone, None)
    if isinstance(zone_list, list) and ref not in zone_list:
        zone_list.append(ref)
    global_list = getattr(state, zone, None)
    if isinstance(global_list, list) and ref not in global_list:
        global_list.append(ref)
    return card


def _make_stack_item(ref: str, controller: str, *, kind: str = "triggered_ability", targets: tuple[str, ...] = (), context: dict[str, Any] | None = None) -> StackItem:
    return StackItem(
        stack_id=f"stack-{ref}",
        ref=ref,
        kind=kind,
        controller=controller,
        label=ref,
        card_object_id=ref,
        source_object_id=ref,
        targets=targets,
        context=context or {},
    )


def _cloned_registry_with_fragment() -> CapabilityRegistry:
    from quorune.rules.capabilities import DEFAULT_CAPABILITY_REGISTRY, read_capability_registry_document
    raw = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
    frag_path = Path(__file__).resolve().parents[1] / "local" / "cap-fragments" / "upkeep_discard_and_cant_block_ping.json"
    if frag_path.exists():
        frag = json.loads(frag_path.read_text(encoding="utf-8"))
        existing = {c["id"] for c in raw["capabilities"]}
        for entry in frag["capabilities"]:
            if entry["id"] not in existing:
                raw["capabilities"].append(entry)
                existing.add(entry["id"])
    return CapabilityRegistry(raw)


class UpkeepDiscardAndCantBlockPingTests(unittest.TestCase):
    def test_choice_registry_registration(self) -> None:
        reg = SemanticChoiceRegistry(())
        register_upkeep_discard_and_cant_block_ping_choices(reg)
        self.assertEqual(len(UPKEEP_DISCARD_AND_CANT_BLOCK_PING_CHOICE_HANDLERS), 2)

    def test_compile_oracle_cards_wired(self) -> None:
        db = _open_recovery_db()
        reg = _cloned_registry_with_fragment()

        dread = db.lookup(CREEPING_DREAD_NAME)
        self.assertEqual(dread.oracle_id, CREEPING_DREAD_ORACLE_ID)
        dread_compiled = compile_oracle_card(dread, capability_registry=reg)
        self.assertTrue(any(CREEPING_DREAD_CAPABILITY in (n.capability_dependencies or ()) for n in dread_compiled.faces[0].nodes))

        gambit = db.lookup(SPARKMAGES_GAMBIT_NAME)
        self.assertEqual(gambit.oracle_id, SPARKMAGES_GAMBIT_ORACLE_ID)
        gambit_compiled = compile_oracle_card(gambit, capability_registry=reg)
        self.assertTrue(any(SPARKMAGES_GAMBIT_CAPABILITY in (n.capability_dependencies or ()) for n in gambit_compiled.faces[0].nodes))

    def test_creeping_dread_multiplayer_apnap_simultaneous_discard_and_life_loss(self) -> None:
        state = _make_state(("p1", "p2", "p3"), life=40)
        _add_card(state, "cd-src", name=CREEPING_DREAD_NAME, type_line="Enchantment", zone="battlefield", owner="p1", oracle_id=CREEPING_DREAD_ORACLE_ID)
        _add_card(state, "p1-cr", name="Bear", type_line="Creature — Bear", zone="hand", owner="p1")
        _add_card(state, "p2-cr", name="Elf", type_line="Creature — Elf", zone="hand", owner="p2")
        _add_card(state, "p3-ln", name="Forest", type_line="Basic Land — Forest", zone="hand", owner="p3")
        _add_card(state, "p3-secret", name="Secret Instant", type_line="Instant", zone="hand", owner="p3")

        host = _FakeHost(state)
        handler = CreepingDreadChoiceHandler()
        item = _make_stack_item("cd-src", "p1")

        # p1 chooses first
        prep1 = handler.prepare(host, item, {"op": CREEPING_DREAD_OP, "controller": "p1", "source_ref": "cd-src"})
        self.assertIsNotNone(prep1.request)
        self.assertEqual(prep1.request.choice.visibility, "actor_private")
        self.assertEqual(prep1.request.public_context["actor"], "p1")
        comp1 = handler.complete(host, prep1.request, prep1.continuation_effect, {"discard_ref": "p1-cr"})
        self.assertEqual(len(comp1.prepend_effects), 1)
        # Card not moved yet!
        self.assertEqual(state.cards["p1-cr"].zone, "hand")

        # p2 chooses next (without seeing p1's card in public_context)
        prep2 = handler.prepare(host, item, comp1.prepend_effects[0])
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.public_context["actor"], "p2")
        self.assertNotIn("p1-cr", str(prep2.request.public_context))
        comp2 = handler.complete(host, prep2.request, prep2.continuation_effect, {"discard_ref": "p2-cr"})
        self.assertEqual(len(comp2.prepend_effects), 1)
        self.assertEqual(state.cards["p2-cr"].zone, "hand")

        # p3 chooses last
        prep3 = handler.prepare(host, item, comp2.prepend_effects[0])
        self.assertIsNotNone(prep3.request)
        self.assertEqual(prep3.request.public_context["actor"], "p3")
        comp3 = handler.complete(host, prep3.request, prep3.continuation_effect, {"discard_ref": "p3-ln"})
        self.assertEqual(len(comp3.intents), 1)

        intent = comp3.intents[0]
        self.assertIsInstance(intent, CreepingDreadDiscardIntent)
        _actor, details = execute_upkeep_discard_and_cant_block_ping_intent(host, intent)

        self.assertEqual(state.cards["p1-cr"].zone, "graveyard")
        self.assertEqual(state.cards["p2-cr"].zone, "graveyard")
        self.assertEqual(state.cards["p3-ln"].zone, "graveyard")
        self.assertEqual(state.cards["p3-secret"].zone, "hand")
        self.assertEqual(state.players["p1"].life, 40)
        self.assertEqual(state.players["p2"].life, 37)
        self.assertEqual(state.players["p3"].life, 40)
        self.assertEqual(details["life_loss_players"], ["p2"])
        self.assertNotIn("p3-secret", str(details))

    def test_creeping_dread_multi_type_card_matches_and_loses_life_once(self) -> None:
        state = _make_state(("p1", "p2", "p3"), life=40)
        _add_card(state, "p1-ac", name="Myr", type_line="Artifact Creature — Myr", zone="hand", owner="p1")
        _add_card(state, "p2-ac", name="Golem", type_line="Artifact Creature — Golem", zone="hand", owner="p2")
        _add_card(state, "p3-art", name="Sol Ring", type_line="Artifact", zone="hand", owner="p3")
        host = _FakeHost(state)
        intent = CreepingDreadDiscardIntent(
            controller="p1",
            source_ref="cd-src",
            discard_by_player=(("p1", "p1-ac"), ("p2", "p2-ac"), ("p3", "p3-art")),
        )
        execute_upkeep_discard_and_cant_block_ping_intent(host, intent)
        self.assertEqual(state.players["p1"].life, 40)
        # Sharing BOTH Artifact and Creature still causes only 3 life loss, not 6.
        self.assertEqual(state.players["p2"].life, 37)
        # Sharing just Artifact also causes 3 life loss.
        self.assertEqual(state.players["p3"].life, 37)

    def test_creeping_dread_rejects_illegal_discard_and_ignores_subtypes_and_supertypes(self) -> None:
        state = _make_state(("p1", "p2"), life=40)
        _add_card(state, "p1-leg-cr", name="Hero", type_line="Legendary Creature — Human", zone="hand", owner="p1")
        _add_card(state, "p2-leg-art", name="Crown", type_line="Legendary Artifact — Equipment", zone="hand", owner="p2")
        host = _FakeHost(state)
        handler = CreepingDreadChoiceHandler()
        item = _make_stack_item("cd-src", "p1")

        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                host,
                item,
                {"op": CREEPING_DREAD_OP, "controller": "p1", "source_ref": "cd-src", "discard_choices": {"p1": "p2-leg-art"}},
            )

        intent = CreepingDreadDiscardIntent(
            controller="p1",
            source_ref="cd-src",
            discard_by_player=(("p1", "p1-leg-cr"), ("p2", "p2-leg-art")),
        )
        execute_upkeep_discard_and_cant_block_ping_intent(host, intent)
        # Legendary is a supertype, NOT a card type -> no life loss!
        self.assertEqual(state.players["p2"].life, 40)

    def test_creeping_dread_controller_empty_hand_causes_no_life_loss(self) -> None:
        state = _make_state(("p1", "p2"), life=40)
        _add_card(state, "p2-cr", name="Bear", type_line="Creature — Bear", zone="hand", owner="p2")
        host = _FakeHost(state)
        intent = CreepingDreadDiscardIntent(
            controller="p1",
            source_ref="cd-src",
            discard_by_player=(("p1", ""), ("p2", "p2-cr")),
        )
        execute_upkeep_discard_and_cant_block_ping_intent(host, intent)
        self.assertEqual(state.cards["p2-cr"].zone, "graveyard")
        self.assertEqual(state.players["p2"].life, 40)

    def test_creeping_dread_private_choice_does_not_leak_prior_discards(self) -> None:
        state = _make_state(("p1", "p2"), life=40)
        _add_card(state, "p1-card", name="Secret Card", type_line="Instant", zone="hand", owner="p1")
        _add_card(state, "p2-card", name="Other Card", type_line="Creature", zone="hand", owner="p2")
        host = _FakeHost(state)
        handler = CreepingDreadChoiceHandler()
        item = _make_stack_item("cd-src", "p1")
        prep2 = handler.prepare(
            host,
            item,
            {"op": CREEPING_DREAD_OP, "controller": "p1", "source_ref": "cd-src", "discard_choices": {"p1": "p1-card"}},
        )
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.choice.visibility, "actor_private")
        self.assertNotIn("p1-card", str(prep2.request.public_context))
        self.assertNotIn("p1-card", prep2.request.prompt)

    def test_creeping_dread_replay_state_hash_deterministic(self) -> None:
        hashes = []
        for _ in range(2):
            state = _make_state(("p1", "p2"), life=40)
            _add_card(state, "p1-c", name="A", type_line="Sorcery", zone="hand", owner="p1")
            _add_card(state, "p2-c", name="B", type_line="Sorcery", zone="hand", owner="p2")
            host = _FakeHost(state)
            intent = CreepingDreadDiscardIntent(
                controller="p1",
                source_ref="cd-src",
                discard_by_player=(("p1", "p1-c"), ("p2", "p2-c")),
            )
            execute_upkeep_discard_and_cant_block_ping_intent(host, intent)
            hashes.append(authoritative_state_hash(state))
        self.assertEqual(hashes[0], hashes[1])

    def test_sparkmages_gambit_two_targets_different_opponents(self) -> None:
        state = _make_state(("p1", "p2", "p3"), turn_number=3)
        _add_card(state, "c1", name="Goblin", type_line="Creature — Goblin", zone="battlefield", owner="p2")
        _add_card(state, "c2", name="Elf", type_line="Creature — Elf", zone="battlefield", owner="p3")
        _add_card(state, "c3", name="Knight", type_line="Creature — Knight", zone="battlefield", owner="p2")
        host = _FakeHost(state)
        handler = SparkmagesGambitChoiceHandler()
        item = _make_stack_item("sg-src", "p1", kind="spell")

        prep = handler.prepare(host, item, {"op": SPARKMAGES_GAMBIT_OP, "controller": "p1", "source_ref": "sg-src"})
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 2)
        self.assertTrue(prep.request.choice.distinct)
        comp = handler.complete(host, prep.request, prep.continuation_effect, {"target_refs": ["c1", "c2"]})
        execute_upkeep_discard_and_cant_block_ping_intent(host, comp.intents[0])

        self.assertEqual(state.cards["c1"].marked_damage, 1)
        self.assertEqual(state.cards["c2"].marked_damage, 1)
        self.assertEqual(state.cards["c3"].marked_damage, 0)
        self.assertFalse(can_block_with_gambit(host, state.cards["c1"], turn_sequence=3))
        self.assertFalse(can_block_with_gambit(host, state.cards["c2"], turn_sequence=3))
        self.assertTrue(can_block_with_gambit(host, state.cards["c3"], turn_sequence=3))

    def test_sparkmages_gambit_prevented_damage_still_prevents_blocking(self) -> None:
        state = _make_state(("p1", "p2"), turn_number=2)
        _add_card(state, "c1", name="Soldier", type_line="Creature — Soldier", zone="battlefield", owner="p2")
        host = _FakeHost(state)
        intent = SparkmagesGambitIntent(
            controller="p1",
            source_ref="sg-src",
            target_refs=("c1",),
            had_targets=True,
            damage_prevented_refs=("c1",),
            turn_sequence=2,
        )
        _actor, details = execute_upkeep_discard_and_cant_block_ping_intent(host, intent)
        self.assertEqual(state.cards["c1"].marked_damage, 0)
        self.assertEqual(details["damage_prevented_refs"], ["c1"])
        self.assertFalse(can_block_with_gambit(host, state.cards["c1"], turn_sequence=2))

    def test_sparkmages_gambit_partial_illegal_target_still_affects_legal_target(self) -> None:
        state = _make_state(("p1", "p2"), turn_number=4)
        _add_card(state, "c1", name="Legal", type_line="Creature", zone="battlefield", owner="p2")
        _add_card(state, "c2", name="Gone", type_line="Creature", zone="graveyard", owner="p2")
        host = _FakeHost(state)
        intent = SparkmagesGambitIntent(
            controller="p1",
            source_ref="sg-src",
            target_refs=("c1", "c2"),
            had_targets=True,
            turn_sequence=4,
        )
        _actor, details = execute_upkeep_discard_and_cant_block_ping_intent(host, intent)
        self.assertFalse(details["fizzled"])
        self.assertEqual(state.cards["c1"].marked_damage, 1)
        self.assertEqual(state.cards["c2"].marked_damage, 0)
        self.assertFalse(can_block_with_gambit(host, state.cards["c1"], turn_sequence=4))
        self.assertTrue(can_block_with_gambit(host, state.cards["c2"], turn_sequence=4))

    def test_sparkmages_gambit_all_illegal_targets_fizzles(self) -> None:
        state = _make_state(("p1", "p2"), turn_number=4)
        _add_card(state, "c1", name="Gone", type_line="Creature", zone="graveyard", owner="p2")
        host = _FakeHost(state)
        intent = SparkmagesGambitIntent(
            controller="p1",
            source_ref="sg-src",
            target_refs=("c1",),
            had_targets=True,
            turn_sequence=4,
        )
        _actor, details = execute_upkeep_discard_and_cant_block_ping_intent(host, intent)
        self.assertTrue(details["fizzled"])
        self.assertEqual(details["damaged_refs"], [])
        self.assertEqual(details["cant_block_refs"], [])

    def test_sparkmages_gambit_zero_targets_resolves_without_fizzle(self) -> None:
        state = _make_state(("p1", "p2"), turn_number=1)
        host = _FakeHost(state)
        intent = SparkmagesGambitIntent(
            controller="p1",
            source_ref="sg-src",
            target_refs=(),
            had_targets=False,
            turn_sequence=1,
        )
        _actor, details = execute_upkeep_discard_and_cant_block_ping_intent(host, intent)
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["damaged_refs"], [])

    def test_sparkmages_gambit_cant_block_expires_next_turn(self) -> None:
        state = _make_state(("p1", "p2"), turn_number=5)
        _add_card(state, "c1", name="Blocker", type_line="Creature", zone="battlefield", owner="p2")
        host = _FakeHost(state)
        intent = SparkmagesGambitIntent(
            controller="p1",
            source_ref="sg-src",
            target_refs=("c1",),
            had_targets=True,
            turn_sequence=5,
        )
        execute_upkeep_discard_and_cant_block_ping_intent(host, intent)
        self.assertIn("c1", cant_block_refs_for_turn(host, "p2", turn_sequence=5))
        self.assertNotIn("c1", cant_block_refs_for_turn(host, "p2", turn_sequence=6))
        self.assertTrue(can_block_with_gambit(host, state.cards["c1"], turn_sequence=6))

    def test_sparkmages_gambit_rejects_duplicate_over_limit_and_non_creature_targets(self) -> None:
        state = _make_state(("p1", "p2"))
        _add_card(state, "c1", name="A", type_line="Creature", zone="battlefield", owner="p2")
        _add_card(state, "c2", name="B", type_line="Creature", zone="battlefield", owner="p2")
        _add_card(state, "c3", name="C", type_line="Creature", zone="battlefield", owner="p2")
        _add_card(state, "art1", name="Rock", type_line="Artifact", zone="battlefield", owner="p2")
        host = _FakeHost(state)
        handler = SparkmagesGambitChoiceHandler()
        item = _make_stack_item("sg-src", "p1", kind="spell")

        for bad in (["c1", "c1"], ["c1", "c2", "c3"], ["art1"]):
            with self.assertRaises(SemanticChoiceError):
                handler.prepare(
                    host,
                    item,
                    {"op": SPARKMAGES_GAMBIT_OP, "controller": "p1", "source_ref": "sg-src", "target_refs": bad},
                )

    def test_sparkmages_gambit_replay_state_hash_deterministic(self) -> None:
        hashes = []
        for _ in range(2):
            state = _make_state(("p1", "p2"), turn_number=2)
            _add_card(state, "c1", name="A", type_line="Creature", zone="battlefield", owner="p2")
            host = _FakeHost(state)
            item = _make_stack_item("sg-src", "p1", kind="spell", targets=("c1",))
            bound = bind_upkeep_discard_and_cant_block_ping_effect(
                host, item, {"op": SPARKMAGES_GAMBIT_OP, "controller": "p1"}
            )
            assert bound is not None
            intent = SparkmagesGambitIntent(
                controller=bound["controller"],
                source_ref=bound["source_ref"],
                target_refs=tuple(bound["target_refs"]),
                had_targets=True,
                turn_sequence=2,
            )
            execute_upkeep_discard_and_cant_block_ping_intent(host, intent)
            hashes.append(authoritative_state_hash(state))
        self.assertEqual(hashes[0], hashes[1])


if __name__ == "__main__":
    unittest.main()
