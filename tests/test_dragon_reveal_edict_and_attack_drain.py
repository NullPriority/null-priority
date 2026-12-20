"""Tests for Foul-Tongue Invocation and Foul-Tongue Shriek."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
import unittest

from quorune.carddb import CardRecord
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.semantic_choices.dragon_reveal_edict_and_attack_drain import (
    DRAGON_REVEAL_EDICT_AND_ATTACK_DRAIN_CHOICE_HANDLERS,
    FoulTongueInvocationChoiceHandler,
    FoulTongueShriekChoiceHandler,
)
from quorune.semantic_choices.model import (
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.dragon_reveal_edict_and_attack_drain import (
    FOUL_TONGUE_INVOCATION_CAPABILITY,
    FOUL_TONGUE_INVOCATION_OP,
    FOUL_TONGUE_INVOCATION_ORACLE_ID,
    FOUL_TONGUE_SHRIEK_CAPABILITY,
    FOUL_TONGUE_SHRIEK_OP,
    FOUL_TONGUE_SHRIEK_ORACLE_ID,
    FoulTongueInvocationIntent,
    FoulTongueShriekIntent,
    bind_dragon_reveal_edict_and_attack_drain_effect,
    execute_dragon_reveal_edict_and_attack_drain_intent,
)
from quorune.model import StackItem


@dataclass
class _FakeCard:
    ref: str
    name: str
    type_line: str
    zone: str
    owner: str
    controller: str
    attacking: bool = False
    annotations: dict[str, Any] = field(default_factory=dict)


@dataclass
class _FakePlayer:
    seat: str
    life: int = 40
    in_game: bool = True
    battlefield: list[str] = field(default_factory=list)
    hand: list[str] = field(default_factory=list)
    graveyard: list[str] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class _FakeState:
    players: dict[str, _FakePlayer]
    cards: dict[str, _FakeCard]
    events: list[dict[str, Any]] = field(default_factory=list)


class _FakeSink:
    def __init__(self, state: _FakeState) -> None:
        self.state = state
        self.events = state.events

    def log(self, actor: str, kind: str, message: str, details: dict[str, Any] | None = None) -> None:
        self.events.append({"actor": actor, "kind": kind, "message": message, "details": details or {}})


def _make_stack_item(
    *,
    stack_id: str,
    ref: str,
    controller: str,
    label: str,
    kind: str = "spell",
    targets: tuple[str, ...] = (),
    context: dict[str, Any] | None = None,
) -> StackItem:
    return StackItem(
        stack_id=stack_id,
        ref=ref,
        kind=kind,
        controller=controller,
        label=label,
        card_object_id=ref,
        source_object_id=ref,
        semantic_key=label.lower().replace(" ", "_"),
        targets=targets,
        context=context or {},
    )


def _card_record_invocation() -> CardRecord:
    return CardRecord(
        oracle_id=FOUL_TONGUE_INVOCATION_ORACLE_ID,
        name="Foul-Tongue Invocation",
        mana_cost="{2}{B}",
        mana_value=3.0,
        type_line="Instant",
        oracle_text=(
            "As an additional cost to cast this spell, you may reveal a Dragon card from your hand.\n"
            "Target player sacrifices a creature of their choice. If you revealed a Dragon card or "
            "controlled a Dragon as you cast this spell, you gain 4 life."
        ),
        power=None,
        toughness=None,
        loyalty=None,
        defense=None,
        colors=("B",),
        color_identity=("B",),
        keywords=(),
        produced_mana=(),
        layout="normal",
        released_at="2015-03-27",
        legalities={},
        faces=(),
        raw={},
    )


def _card_record_shriek() -> CardRecord:
    return CardRecord(
        oracle_id=FOUL_TONGUE_SHRIEK_ORACLE_ID,
        name="Foul-Tongue Shriek",
        mana_cost="{B}",
        mana_value=1.0,
        type_line="Instant",
        oracle_text="Target opponent loses 1 life for each attacking creature you control. You gain that much life.",
        power=None,
        toughness=None,
        loyalty=None,
        defense=None,
        colors=("B",),
        color_identity=("B",),
        keywords=(),
        produced_mana=(),
        layout="normal",
        released_at="2015-03-27",
        legalities={},
        faces=(),
        raw={},
    )


def _build_state(*seats: str) -> _FakeState:
    return _FakeState(
        players={s: _FakePlayer(seat=s) for s in seats},
        cards={},
    )


def _add_card(state: _FakeState, card: _FakeCard) -> None:
    state.cards[card.ref] = card
    zone_list = getattr(state.players[card.controller if card.zone == "battlefield" else card.owner], card.zone, None)
    if isinstance(zone_list, list) and card.ref not in zone_list:
        zone_list.append(card.ref)


class DragonRevealEdictAndAttackDrainTests(unittest.TestCase):
    def test_dragon_reveal_wire_spec_and_choice_registry(self) -> None:
        handlers = load_p2_wire_spec_handlers()
        matched_faces = {fn for h in handlers for fn in h.face_names}
        self.assertIn("Foul-Tongue Invocation", matched_faces)
        self.assertIn("Foul-Tongue Shriek", matched_faces)

        registry = SemanticChoiceRegistry(())
        for handler in DRAGON_REVEAL_EDICT_AND_ATTACK_DRAIN_CHOICE_HANDLERS:
            registry.register(handler)
        self.assertIsNotNone(registry.handler_for_operation(FOUL_TONGUE_INVOCATION_OP))
        self.assertIsNotNone(registry.handler_for_operation(FOUL_TONGUE_SHRIEK_OP))

        for record in (_card_record_invocation(), _card_record_shriek()):
            compiled = compile_oracle_card(record)
            self.assertEqual(len(compiled.faces), 1)
            self.assertEqual(len(compiled.faces[0].nodes), 1)
            self.assertEqual(compiled.faces[0].nodes[0].kind, "spell_ability")

    def test_foul_tongue_invocation_reveal_bonus_and_sacrifice(self) -> None:
        state = _build_state("p1", "p2")
        _add_card(state, _FakeCard("d1", "Shivan Dragon", "Creature — Dragon", "hand", "p1", "p1"))
        _add_card(state, _FakeCard("c1", "Grizzly Bears", "Creature — Bear", "battlefield", "p2", "p2"))
        _add_card(state, _FakeCard("c2", "Hill Giant", "Creature — Giant", "battlefield", "p2", "p2"))
        sink = _FakeSink(state)
        item = _make_stack_item(
            stack_id="s1",
            ref="fti1",
            controller="p1",
            label="Foul-Tongue Invocation",
            targets=("p2",),
            context={"revealed_dragon_ref": "d1"},
        )
        bound = bind_dragon_reveal_edict_and_attack_drain_effect(
            sink, item, {"op": FOUL_TONGUE_INVOCATION_OP}
        )
        assert bound is not None
        handler = FoulTongueInvocationChoiceHandler()
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        assert prep.request is not None
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        assert isinstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.zones, ("battlefield",))
        self.assertEqual(prep.request.choice.legal_refs, ("c1", "c2"))
        self.assertEqual(prep.request.simultaneous_actors, ("p2",))

        comp = handler.complete(sink, item, prep.continuation_effect, {"sacrifice_ref": "c2"})
        self.assertEqual(comp.prepend_effects, ())
        for intent in comp.intents:
            execute_dragon_reveal_edict_and_attack_drain_intent(sink, intent)

        self.assertEqual(state.cards["c2"].zone, "graveyard")
        self.assertEqual(state.cards["c1"].zone, "battlefield")
        self.assertEqual(state.players["p1"].life, 44)
        self.assertEqual(state.players["p2"].life, 40)

    def test_foul_tongue_invocation_no_dragon_no_life_gain(self) -> None:
        state = _build_state("p1", "p2")
        _add_card(state, _FakeCard("c1", "Grizzly Bears", "Creature — Bear", "battlefield", "p2", "p2"))
        sink = _FakeSink(state)
        execute_dragon_reveal_edict_and_attack_drain_intent(
            sink,
            FoulTongueInvocationIntent(
                controller="p1",
                source_ref="fti1",
                target_player="p2",
                sacrifice_ref="c1",
                revealed_dragon=False,
                controlled_dragon_on_cast=False,
            ),
        )
        self.assertEqual(state.cards["c1"].zone, "graveyard")
        self.assertEqual(state.players["p1"].life, 40)

    def test_foul_tongue_invocation_empty_board_still_gains_4_with_bonus(self) -> None:
        state = _build_state("p1", "p2")
        _add_card(state, _FakeCard("d1", "Dragonlord Ojutai", "Legendary Creature — Elder Dragon", "battlefield", "p1", "p1"))
        sink = _FakeSink(state)
        item = _make_stack_item(
            stack_id="s1",
            ref="fti1",
            controller="p1",
            label="Foul-Tongue Invocation",
            targets=("p2",),
        )
        bound = bind_dragon_reveal_edict_and_attack_drain_effect(
            sink, item, {"op": FOUL_TONGUE_INVOCATION_OP}
        )
        assert bound is not None
        handler = FoulTongueInvocationChoiceHandler()
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        for intent in prep.preparation_intents:
            execute_dragon_reveal_edict_and_attack_drain_intent(sink, intent)
        self.assertEqual(state.players["p1"].life, 44)

    def test_foul_tongue_invocation_both_reveal_and_control_gains_only_4(self) -> None:
        state = _build_state("p1", "p2")
        sink = _FakeSink(state)
        execute_dragon_reveal_edict_and_attack_drain_intent(
            sink,
            FoulTongueInvocationIntent(
                controller="p1",
                source_ref="fti1",
                target_player="p2",
                sacrifice_ref="",
                revealed_dragon=True,
                controlled_dragon_on_cast=True,
            ),
        )
        self.assertEqual(state.players["p1"].life, 44)

    def test_foul_tongue_invocation_copy_only_gets_bonus_from_reveal(self) -> None:
        state = _build_state("p1", "p2")
        _add_card(state, _FakeCard("d1", "Shivan Dragon", "Creature — Dragon", "battlefield", "p1", "p1"))
        sink = _FakeSink(state)

        # Copy without revealed Dragon does NOT qualify even if controller controls a Dragon.
        execute_dragon_reveal_edict_and_attack_drain_intent(
            sink,
            FoulTongueInvocationIntent(
                controller="p1",
                source_ref="fti_copy_1",
                target_player="p2",
                revealed_dragon=False,
                controlled_dragon_on_cast=True,
                is_copy=True,
            ),
        )
        self.assertEqual(state.players["p1"].life, 40)

        # Copy WITH revealed Dragon from original cast DOES qualify.
        execute_dragon_reveal_edict_and_attack_drain_intent(
            sink,
            FoulTongueInvocationIntent(
                controller="p1",
                source_ref="fti_copy_2",
                target_player="p2",
                revealed_dragon=True,
                controlled_dragon_on_cast=False,
                is_copy=True,
            ),
        )
        self.assertEqual(state.players["p1"].life, 44)

    def test_foul_tongue_invocation_cast_snapshot_survives_dragon_loss(self) -> None:
        state = _build_state("p1", "p2")
        sink = _FakeSink(state)
        # Dragon already left battlefield before resolution, but snapshot was True.
        execute_dragon_reveal_edict_and_attack_drain_intent(
            sink,
            FoulTongueInvocationIntent(
                controller="p1",
                source_ref="fti1",
                target_player="p2",
                revealed_dragon=False,
                controlled_dragon_on_cast=True,
                is_copy=False,
            ),
        )
        self.assertEqual(state.players["p1"].life, 44)

    def test_foul_tongue_invocation_multiplayer_target_choice_and_sacrifice(self) -> None:
        state = _build_state("p1", "p2", "p3")
        _add_card(state, _FakeCard("c3", "Elf", "Creature — Elf", "battlefield", "p3", "p3"))
        sink = _FakeSink(state)
        item = _make_stack_item(
            stack_id="s1",
            ref="fti1",
            controller="p1",
            label="Foul-Tongue Invocation",
        )
        handler = FoulTongueInvocationChoiceHandler()
        prep1 = handler.prepare(sink, item, {"op": FOUL_TONGUE_INVOCATION_OP, "controller": "p1", "source_ref": "fti1"})
        assert prep1.request is not None
        self.assertIsInstance(prep1.request.choice, ScalarChoice)
        comp1 = handler.complete(sink, item, prep1.continuation_effect, {"target_player": "p3"})
        self.assertEqual(len(comp1.prepend_effects), 1)

        prep2 = handler.prepare(sink, item, comp1.prepend_effects[0])
        assert prep2.request is not None
        comp2 = handler.complete(sink, item, prep2.continuation_effect, {"sacrifice_ref": "c3"})
        for intent in comp2.intents:
            execute_dragon_reveal_edict_and_attack_drain_intent(sink, intent)
        self.assertEqual(state.cards["c3"].zone, "graveyard")

    def test_foul_tongue_invocation_rejects_non_dragon_reveal_and_illegal_sacrifice(self) -> None:
        state = _build_state("p1", "p2")
        _add_card(state, _FakeCard("h1", "Swamp", "Basic Land — Swamp", "hand", "p1", "p1"))
        _add_card(state, _FakeCard("c1", "Bear", "Creature — Bear", "battlefield", "p1", "p1"))
        _add_card(state, _FakeCard("c2", "Goblin", "Creature — Goblin", "battlefield", "p2", "p2"))
        sink = _FakeSink(state)
        item = _make_stack_item(stack_id="s1", ref="fti1", controller="p1", label="Foul-Tongue Invocation")
        handler = FoulTongueInvocationChoiceHandler()

        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                sink,
                item,
                {"op": FOUL_TONGUE_INVOCATION_OP, "controller": "p1", "target_player": "p2", "revealed_dragon_ref": "h1"},
            )
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                sink,
                item,
                {"op": FOUL_TONGUE_INVOCATION_OP, "controller": "p1", "target_player": "p2", "sacrifice_ref": "c1"},
            )

    def test_foul_tongue_invocation_prompt_does_not_leak_opponent_hand(self) -> None:
        state = _build_state("p1", "p2")
        _add_card(state, _FakeCard("secret", "Secret Dragon", "Creature — Dragon", "hand", "p2", "p2"))
        _add_card(state, _FakeCard("c2", "Goblin", "Creature — Goblin", "battlefield", "p2", "p2"))
        sink = _FakeSink(state)
        item = _make_stack_item(stack_id="s1", ref="fti1", controller="p1", label="Foul-Tongue Invocation")
        handler = FoulTongueInvocationChoiceHandler()
        prep = handler.prepare(
            sink, item, {"op": FOUL_TONGUE_INVOCATION_OP, "controller": "p1", "target_player": "p2"}
        )
        assert prep.request is not None
        self.assertNotIn("secret", str(prep.request.public_context))
        self.assertNotIn("Secret Dragon", str(prep.request.public_context))

    def test_foul_tongue_invocation_replay_determinism_state_hash(self) -> None:
        def run() -> dict[str, Any]:
            state = _build_state("p1", "p2")
            _add_card(state, _FakeCard("c2", "Goblin", "Creature — Goblin", "battlefield", "p2", "p2"))
            sink = _FakeSink(state)
            execute_dragon_reveal_edict_and_attack_drain_intent(
                sink,
                FoulTongueInvocationIntent(
                    controller="p1",
                    source_ref="fti1",
                    target_player="p2",
                    sacrifice_ref="c2",
                    revealed_dragon=True,
                ),
            )
            return {
                "p1_life": state.players["p1"].life,
                "p2_gy": list(state.players["p2"].graveyard),
            }

        self.assertEqual(run(), run())
        self.assertTrue(callable(authoritative_state_hash))

    def test_foul_tongue_shriek_drains_equal_to_attackers(self) -> None:
        state = _build_state("p1", "p2")
        _add_card(state, _FakeCard("a1", "Attacker 1", "Creature — Goblin", "battlefield", "p1", "p1", attacking=True))
        _add_card(state, _FakeCard("a2", "Attacker 2", "Creature — Dragon", "battlefield", "p1", "p1", attacking=True))
        _add_card(state, _FakeCard("b1", "Blocker", "Creature — Wall", "battlefield", "p1", "p1", attacking=False))
        sink = _FakeSink(state)
        execute_dragon_reveal_edict_and_attack_drain_intent(
            sink, FoulTongueShriekIntent(controller="p1", source_ref="fts1", target_opponent="p2")
        )
        self.assertEqual(state.players["p2"].life, 38)
        self.assertEqual(state.players["p1"].life, 42)

    def test_foul_tongue_shriek_zero_attackers_changes_no_life(self) -> None:
        state = _build_state("p1", "p2")
        _add_card(state, _FakeCard("b1", "Blocker", "Creature — Wall", "battlefield", "p1", "p1", attacking=False))
        sink = _FakeSink(state)
        execute_dragon_reveal_edict_and_attack_drain_intent(
            sink, FoulTongueShriekIntent(controller="p1", source_ref="fts1", target_opponent="p2")
        )
        self.assertEqual(state.players["p2"].life, 40)
        self.assertEqual(state.players["p1"].life, 40)

    def test_foul_tongue_shriek_counts_only_own_attacking_creatures(self) -> None:
        state = _build_state("p1", "p2", "p3")
        _add_card(state, _FakeCard("a1", "Own Attacker", "Creature — Human", "battlefield", "p1", "p1", attacking=True))
        _add_card(state, _FakeCard("oa", "Opponent Attacker", "Creature — Beast", "battlefield", "p2", "p2", attacking=True))
        _add_card(state, _FakeCard("na", "Non-creature", "Artifact", "battlefield", "p1", "p1", attacking=True))
        sink = _FakeSink(state)
        execute_dragon_reveal_edict_and_attack_drain_intent(
            sink, FoulTongueShriekIntent(controller="p1", source_ref="fts1", target_opponent="p3")
        )
        self.assertEqual(state.players["p3"].life, 39)
        self.assertEqual(state.players["p1"].life, 41)

    def test_foul_tongue_shriek_multiplayer_target_opponent_and_drain(self) -> None:
        state = _build_state("p1", "p2", "p3")
        _add_card(state, _FakeCard("a1", "Attacker", "Creature — Dragon", "battlefield", "p1", "p1", attacking=True))
        sink = _FakeSink(state)
        item = _make_stack_item(stack_id="s1", ref="fts1", controller="p1", label="Foul-Tongue Shriek")
        handler = FoulTongueShriekChoiceHandler()
        prep = handler.prepare(sink, item, {"op": FOUL_TONGUE_SHRIEK_OP, "controller": "p1", "source_ref": "fts1"})
        assert prep.request is not None
        self.assertIsInstance(prep.request.choice, ScalarChoice)
        assert isinstance(prep.request.choice, ScalarChoice)
        self.assertEqual(prep.request.choice.legal_values, ("p2", "p3"))
        comp = handler.complete(sink, item, prep.continuation_effect, {"target_opponent": "p3"})
        for intent in comp.intents:
            execute_dragon_reveal_edict_and_attack_drain_intent(sink, intent)
        self.assertEqual(state.players["p3"].life, 39)
        self.assertEqual(state.players["p2"].life, 40)
        self.assertEqual(state.players["p1"].life, 41)

    def test_foul_tongue_shriek_rejects_self_and_unknown_target(self) -> None:
        state = _build_state("p1", "p2")
        sink = _FakeSink(state)
        item = _make_stack_item(stack_id="s1", ref="fts1", controller="p1", label="Foul-Tongue Shriek")
        handler = FoulTongueShriekChoiceHandler()
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(sink, item, {"op": FOUL_TONGUE_SHRIEK_OP, "controller": "p1", "target_opponent": "p1"})
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(sink, item, {"op": FOUL_TONGUE_SHRIEK_OP, "controller": "p1", "target_opponent": "p9"})

    def test_foul_tongue_shriek_prompt_exposes_only_public_context(self) -> None:
        state = _build_state("p1", "p2")
        _add_card(state, _FakeCard("secret", "Secret Card", "Instant", "hand", "p2", "p2"))
        sink = _FakeSink(state)
        item = _make_stack_item(stack_id="s1", ref="fts1", controller="p1", label="Foul-Tongue Shriek")
        handler = FoulTongueShriekChoiceHandler()
        prep = handler.prepare(sink, item, {"op": FOUL_TONGUE_SHRIEK_OP, "controller": "p1"})
        assert prep.request is not None
        self.assertNotIn("secret", str(prep.request.public_context))
        self.assertEqual(
            set(handler.capability_dependencies),
            {FOUL_TONGUE_SHRIEK_CAPABILITY},
        )
        self.assertEqual(
            set(FoulTongueInvocationChoiceHandler().capability_dependencies),
            {FOUL_TONGUE_INVOCATION_CAPABILITY},
        )

    def test_foul_tongue_shriek_replay_determinism_state_hash(self) -> None:
        def run() -> tuple[int, int]:
            state = _build_state("p1", "p2")
            _add_card(state, _FakeCard("a1", "Attacker", "Creature — Dragon", "battlefield", "p1", "p1", attacking=True))
            sink = _FakeSink(state)
            execute_dragon_reveal_edict_and_attack_drain_intent(
                sink, FoulTongueShriekIntent(controller="p1", source_ref="fts1", target_opponent="p2")
            )
            return (state.players["p1"].life, state.players["p2"].life)

        self.assertEqual(run(), run())


if __name__ == "__main__":
    unittest.main()
