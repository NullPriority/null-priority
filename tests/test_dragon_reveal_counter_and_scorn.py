"""Tests for Scaleguard Sentinels and Silumgar's Scorn."""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from typing import Any
import unittest

from quorune.carddb import CardRecord
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    read_capability_registry_document,
)
from quorune.semantic_choices.dragon_reveal_counter_and_scorn import (
    DRAGON_REVEAL_COUNTER_AND_SCORN_CHOICE_HANDLERS,
    ScaleguardSentinelsChoiceHandler,
    ScaleguardSentinelsRevealCostHandler,
    SilumgarsScornChoiceHandler,
)
from quorune.semantic_choices.model import (
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.dragon_reveal_counter_and_scorn import (
    SCALEGUARD_SENTINELS_CAPABILITY,
    SCALEGUARD_SENTINELS_OP,
    SCALEGUARD_SENTINELS_ORACLE_ID,
    SCALEGUARD_SENTINELS_REVEAL_OP,
    SILUMGARS_SCORN_CAPABILITY,
    SILUMGARS_SCORN_OP,
    SILUMGARS_SCORN_ORACLE_ID,
    ScaleguardSentinelsIntent,
    SilumgarsScornIntent,
    bind_dragon_reveal_counter_and_scorn_effect,
    execute_dragon_reveal_counter_and_scorn_intent,
)


@dataclass
class _StubCard:
    ref: str
    name: str
    type_line: str
    zone: str
    owner: str
    controller: str
    counters: dict[str, int] = field(default_factory=dict)
    annotations: dict[str, Any] = field(default_factory=dict)


@dataclass
class _StubPlayer:
    seat: str
    life: int = 40
    in_game: bool = True
    battlefield: list[str] = field(default_factory=list)
    hand: list[str] = field(default_factory=list)
    graveyard: list[str] = field(default_factory=list)
    mana_pool: dict[str, int] = field(default_factory=dict)
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class _StubState:
    players: dict[str, _StubPlayer]
    cards: dict[str, _StubCard]
    stack: list[StackItem] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)


class _StubSink:
    def __init__(self, state: _StubState) -> None:
        self.state = state
        self.events = state.events

    def log(
        self,
        actor: str,
        kind: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.events.append(
            {
                "actor": actor,
                "kind": kind,
                "message": message,
                "details": dict(details or {}),
            }
        )


def _canonical_stub_hash(state: _StubState) -> str:
    payload = {
        "players": {
            seat: {
                "life": player.life,
                "battlefield": list(player.battlefield),
                "hand": list(player.hand),
                "graveyard": list(player.graveyard),
                "mana_pool": dict(sorted(player.mana_pool.items())),
            }
            for seat, player in sorted(state.players.items())
        },
        "cards": {
            ref: {
                "zone": card.zone,
                "controller": card.controller,
                "counters": dict(sorted(card.counters.items())),
            }
            for ref, card in sorted(state.cards.items())
        },
        "stack": [item.ref for item in state.stack],
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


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
        semantic_key=label.lower().replace(" ", "_").replace("'", ""),
        targets=targets,
        context=context or {},
    )


def _record_scaleguard_sentinels() -> CardRecord:
    return CardRecord(
        oracle_id=SCALEGUARD_SENTINELS_ORACLE_ID,
        name="Scaleguard Sentinels",
        mana_cost="{G}{G}",
        mana_value=2.0,
        type_line="Creature — Human Soldier",
        oracle_text=(
            "As an additional cost to cast this spell, you may reveal a Dragon card from your hand.\n"
            "This creature enters with a +1/+1 counter on it if you revealed a Dragon card or "
            "controlled a Dragon as you cast this spell."
        ),
        power="2",
        toughness="3",
        loyalty=None,
        defense=None,
        colors=("G",),
        color_identity=("G",),
        keywords=(),
        produced_mana=(),
        layout="normal",
        released_at="2015-07-01",
        legalities={},
        faces=(),
        raw={},
    )


def _record_silumgars_scorn() -> CardRecord:
    return CardRecord(
        oracle_id=SILUMGARS_SCORN_ORACLE_ID,
        name="Silumgar's Scorn",
        mana_cost="{U}{U}",
        mana_value=2.0,
        type_line="Instant",
        oracle_text=(
            "As an additional cost to cast this spell, you may reveal a Dragon card from your hand.\n"
            "Counter target spell unless its controller pays {1}. If you revealed a Dragon card or "
            "controlled a Dragon as you cast this spell, counter that spell instead."
        ),
        power=None,
        toughness=None,
        loyalty=None,
        defense=None,
        colors=("U",),
        color_identity=("U",),
        keywords=(),
        produced_mana=(),
        layout="normal",
        released_at="2015-03-27",
        legalities={},
        faces=(),
        raw={},
    )


def _build_state(*seats: str) -> _StubState:
    return _StubState(
        players={seat: _StubPlayer(seat=seat) for seat in seats},
        cards={},
    )


def _add_card(state: _StubState, card: _StubCard) -> None:
    state.cards[card.ref] = card
    zone_owner = card.controller if card.zone == "battlefield" else card.owner
    zone_list = getattr(state.players[zone_owner], card.zone, None)
    if isinstance(zone_list, list) and card.ref not in zone_list:
        zone_list.append(card.ref)


class DragonRevealCounterAndScornTests(unittest.TestCase):
    def test_dragon_reveal_counter_wire_spec_and_choice_registry(self) -> None:
        handlers = load_p2_wire_spec_handlers()
        matched_faces = {face for handler in handlers for face in handler.face_names}
        self.assertIn("Scaleguard Sentinels", matched_faces)
        self.assertIn("Silumgar's Scorn", matched_faces)

        registry = SemanticChoiceRegistry(())
        for handler in DRAGON_REVEAL_COUNTER_AND_SCORN_CHOICE_HANDLERS:
            registry.register(handler)
        self.assertIsNotNone(registry.handler_for_operation(SCALEGUARD_SENTINELS_REVEAL_OP))
        self.assertIsNotNone(registry.handler_for_operation(SCALEGUARD_SENTINELS_OP))
        self.assertIsNotNone(registry.handler_for_operation(SILUMGARS_SCORN_OP))

        cap_registry = CapabilityRegistry(
            read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        )
        sentinels_ir = compile_oracle_card(
            _record_scaleguard_sentinels(),
            capability_registry=cap_registry,
        )
        self.assertEqual(len(sentinels_ir.faces), 1)
        self.assertEqual(len(sentinels_ir.faces[0].nodes), 2)
        self.assertEqual(sentinels_ir.faces[0].nodes[0].kind, "static_ability")
        self.assertEqual(sentinels_ir.faces[0].nodes[1].kind, "static_ability")

        scorn_ir = compile_oracle_card(
            _record_silumgars_scorn(),
            capability_registry=cap_registry,
        )
        self.assertEqual(len(scorn_ir.faces), 1)
        self.assertEqual(len(scorn_ir.faces[0].nodes), 1)
        self.assertEqual(scorn_ir.faces[0].nodes[0].kind, "spell_ability")

        self.assertEqual(
            set(ScaleguardSentinelsChoiceHandler().capability_dependencies),
            {SCALEGUARD_SENTINELS_CAPABILITY},
        )
        self.assertEqual(
            set(ScaleguardSentinelsRevealCostHandler().capability_dependencies),
            {SCALEGUARD_SENTINELS_CAPABILITY},
        )
        self.assertEqual(
            set(SilumgarsScornChoiceHandler().capability_dependencies),
            {SILUMGARS_SCORN_CAPABILITY},
        )

    def test_scaleguard_sentinels_reveal_bonus_adds_one_counter(self) -> None:
        state = _build_state("seat_a", "seat_b")
        _add_card(
            state,
            _StubCard("dragon_hand", "Shivan Dragon", "Creature — Dragon", "hand", "seat_a", "seat_a"),
        )
        _add_card(
            state,
            _StubCard("sentinels_perm", "Scaleguard Sentinels", "Creature — Human Soldier", "battlefield", "seat_a", "seat_a"),
        )
        sink = _StubSink(state)
        item = _make_stack_item(
            stack_id="stk_sentinels",
            ref="sentinels_perm",
            controller="seat_a",
            label="Scaleguard Sentinels",
        )
        bound = bind_dragon_reveal_counter_and_scorn_effect(
            sink, item, {"op": SCALEGUARD_SENTINELS_OP}
        )
        assert bound is not None
        handler = ScaleguardSentinelsChoiceHandler()
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        assert prep.request is not None
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        assert isinstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.zones, ("hand",))
        self.assertEqual(prep.request.choice.visibility, "actor_private")
        self.assertEqual(prep.request.choice.legal_refs, ("dragon_hand",))

        comp = handler.complete(
            sink, item, prep.continuation_effect, {"revealed_dragon_ref": "dragon_hand"}
        )
        for intent in comp.intents:
            execute_dragon_reveal_counter_and_scorn_intent(sink, intent)

        self.assertEqual(state.cards["sentinels_perm"].counters.get("+1/+1", 0), 1)

    def test_scaleguard_sentinels_controlled_dragon_adds_one_counter(self) -> None:
        state = _build_state("seat_a", "seat_b")
        _add_card(
            state,
            _StubCard("dragon_bf", "Dragonlord Dromoka", "Legendary Creature — Elder Dragon", "battlefield", "seat_a", "seat_a"),
        )
        _add_card(
            state,
            _StubCard("sentinels_perm", "Scaleguard Sentinels", "Creature — Human Soldier", "battlefield", "seat_a", "seat_a"),
        )
        sink = _StubSink(state)
        item = _make_stack_item(
            stack_id="stk_sentinels",
            ref="sentinels_perm",
            controller="seat_a",
            label="Scaleguard Sentinels",
        )
        bound = bind_dragon_reveal_counter_and_scorn_effect(
            sink, item, {"op": SCALEGUARD_SENTINELS_OP}
        )
        assert bound is not None
        handler = ScaleguardSentinelsChoiceHandler()
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        for intent in prep.preparation_intents:
            execute_dragon_reveal_counter_and_scorn_intent(sink, intent)
        self.assertEqual(state.cards["sentinels_perm"].counters.get("+1/+1", 0), 1)

    def test_scaleguard_sentinels_no_dragon_enters_without_counter(self) -> None:
        state = _build_state("seat_a", "seat_b")
        _add_card(
            state,
            _StubCard("sentinels_perm", "Scaleguard Sentinels", "Creature — Human Soldier", "battlefield", "seat_a", "seat_a"),
        )
        sink = _StubSink(state)
        execute_dragon_reveal_counter_and_scorn_intent(
            sink,
            ScaleguardSentinelsIntent(
                controller="seat_a",
                source_ref="sentinels_perm",
                permanent_ref="sentinels_perm",
                revealed_dragon=False,
                controlled_dragon_on_cast=False,
            ),
        )
        self.assertEqual(state.cards["sentinels_perm"].counters.get("+1/+1", 0), 0)

    def test_scaleguard_sentinels_both_reveal_and_control_adds_only_one_counter(self) -> None:
        state = _build_state("seat_a", "seat_b")
        _add_card(
            state,
            _StubCard("sentinels_perm", "Scaleguard Sentinels", "Creature — Human Soldier", "battlefield", "seat_a", "seat_a"),
        )
        sink = _StubSink(state)
        execute_dragon_reveal_counter_and_scorn_intent(
            sink,
            ScaleguardSentinelsIntent(
                controller="seat_a",
                source_ref="sentinels_perm",
                permanent_ref="sentinels_perm",
                revealed_dragon=True,
                controlled_dragon_on_cast=True,
            ),
        )
        self.assertEqual(state.cards["sentinels_perm"].counters.get("+1/+1", 0), 1)

    def test_scaleguard_sentinels_copy_only_gets_bonus_from_reveal(self) -> None:
        state = _build_state("seat_a", "seat_b")
        _add_card(
            state,
            _StubCard("dragon_bf", "Shivan Dragon", "Creature — Dragon", "battlefield", "seat_a", "seat_a"),
        )
        _add_card(
            state,
            _StubCard("copy_no_reveal", "Scaleguard Sentinels", "Creature — Human Soldier", "battlefield", "seat_a", "seat_a"),
        )
        _add_card(
            state,
            _StubCard("copy_with_reveal", "Scaleguard Sentinels", "Creature — Human Soldier", "battlefield", "seat_a", "seat_a"),
        )
        sink = _StubSink(state)

        execute_dragon_reveal_counter_and_scorn_intent(
            sink,
            ScaleguardSentinelsIntent(
                controller="seat_a",
                source_ref="copy_no_reveal",
                permanent_ref="copy_no_reveal",
                revealed_dragon=False,
                controlled_dragon_on_cast=True,
                is_copy=True,
            ),
        )
        self.assertEqual(state.cards["copy_no_reveal"].counters.get("+1/+1", 0), 0)

        execute_dragon_reveal_counter_and_scorn_intent(
            sink,
            ScaleguardSentinelsIntent(
                controller="seat_a",
                source_ref="copy_with_reveal",
                permanent_ref="copy_with_reveal",
                revealed_dragon=True,
                controlled_dragon_on_cast=False,
                is_copy=True,
            ),
        )
        self.assertEqual(state.cards["copy_with_reveal"].counters.get("+1/+1", 0), 1)

    def test_scaleguard_sentinels_cast_snapshot_survives_dragon_loss(self) -> None:
        state = _build_state("seat_a", "seat_b")
        _add_card(
            state,
            _StubCard("sentinels_perm", "Scaleguard Sentinels", "Creature — Human Soldier", "battlefield", "seat_a", "seat_a"),
        )
        sink = _StubSink(state)
        execute_dragon_reveal_counter_and_scorn_intent(
            sink,
            ScaleguardSentinelsIntent(
                controller="seat_a",
                source_ref="sentinels_perm",
                permanent_ref="sentinels_perm",
                revealed_dragon=False,
                controlled_dragon_on_cast=True,
                is_copy=False,
            ),
        )
        self.assertEqual(state.cards["sentinels_perm"].counters.get("+1/+1", 0), 1)

    def test_scaleguard_sentinels_rejects_illegal_reveal_and_multi_reveal(self) -> None:
        state = _build_state("seat_a", "seat_b")
        _add_card(
            state,
            _StubCard("forest_hand", "Forest", "Basic Land — Forest", "hand", "seat_a", "seat_a"),
        )
        _add_card(
            state,
            _StubCard("opp_dragon", "Hidden Dragon", "Creature — Dragon", "hand", "seat_b", "seat_b"),
        )
        _add_card(
            state,
            _StubCard("own_dragon_one", "Dragon One", "Creature — Dragon", "hand", "seat_a", "seat_a"),
        )
        _add_card(
            state,
            _StubCard("own_dragon_two", "Dragon Two", "Creature — Dragon", "hand", "seat_a", "seat_a"),
        )
        sink = _StubSink(state)
        item = _make_stack_item(
            stack_id="stk_sentinels",
            ref="sentinels_perm",
            controller="seat_a",
            label="Scaleguard Sentinels",
        )
        handler = ScaleguardSentinelsChoiceHandler()
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                sink,
                item,
                {"op": SCALEGUARD_SENTINELS_OP, "controller": "seat_a", "revealed_dragon_ref": "forest_hand"},
            )
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                sink,
                item,
                {"op": SCALEGUARD_SENTINELS_OP, "controller": "seat_a", "revealed_dragon_ref": "opp_dragon"},
            )
        prep = handler.prepare(
            sink, item, {"op": SCALEGUARD_SENTINELS_OP, "controller": "seat_a", "source_ref": "sentinels_perm"}
        )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                sink,
                item,
                prep.continuation_effect,
                {"revealed_dragon_ref": ["own_dragon_one", "own_dragon_two"]},
            )

    def test_scaleguard_sentinels_multiplayer_private_reveal_isolation(self) -> None:
        state = _build_state("seat_a", "seat_b", "seat_c")
        _add_card(
            state,
            _StubCard("secret_dragon_a", "Atarka Secret", "Creature — Dragon", "hand", "seat_a", "seat_a"),
        )
        _add_card(
            state,
            _StubCard("secret_dragon_c", "Kolaghan Secret", "Creature — Dragon", "hand", "seat_c", "seat_c"),
        )
        sink = _StubSink(state)
        item = _make_stack_item(
            stack_id="stk_sentinels",
            ref="sentinels_perm",
            controller="seat_a",
            label="Scaleguard Sentinels",
        )
        handler = ScaleguardSentinelsChoiceHandler()
        prep = handler.prepare(
            sink, item, {"op": SCALEGUARD_SENTINELS_OP, "controller": "seat_a", "source_ref": "sentinels_perm"}
        )
        assert prep.request is not None
        assert isinstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.visibility, "actor_private")
        self.assertEqual(prep.request.choice.legal_refs, ("secret_dragon_a",))
        self.assertNotIn("secret_dragon_a", str(prep.request.public_context))
        self.assertNotIn("Atarka Secret", str(prep.request.public_context))
        self.assertNotIn("secret_dragon_c", str(prep.request.public_context))
        self.assertNotIn("Kolaghan Secret", str(prep.request.public_context))

    def test_scaleguard_sentinels_replay_determinism_hash(self) -> None:
        def run() -> str:
            state = _build_state("seat_a", "seat_b")
            _add_card(
                state,
                _StubCard("sentinels_perm", "Scaleguard Sentinels", "Creature — Human Soldier", "battlefield", "seat_a", "seat_a"),
            )
            sink = _StubSink(state)
            execute_dragon_reveal_counter_and_scorn_intent(
                sink,
                ScaleguardSentinelsIntent(
                    controller="seat_a",
                    source_ref="sentinels_perm",
                    permanent_ref="sentinels_perm",
                    revealed_dragon=True,
                ),
            )
            return _canonical_stub_hash(state)

        self.assertEqual(run(), run())

    def test_silumgars_scorn_reveal_hard_counters_without_payment_prompt(self) -> None:
        state = _build_state("seat_a", "seat_b")
        state.players["seat_b"].mana_pool = {"U": 5}
        _add_card(
            state,
            _StubCard("dragon_hand", "Silumgar, the Drifting Death", "Legendary Creature — Dragon", "hand", "seat_a", "seat_a"),
        )
        _add_card(
            state,
            _StubCard("target_spell", "Divination", "Sorcery", "stack", "seat_b", "seat_b"),
        )
        target_item = _make_stack_item(
            stack_id="stk_target", ref="target_spell", controller="seat_b", label="Divination"
        )
        state.stack.append(target_item)
        scorn_item = _make_stack_item(
            stack_id="stk_scorn",
            ref="scorn_ref",
            controller="seat_a",
            label="Silumgar's Scorn",
            targets=("target_spell",),
            context={"revealed_dragon_ref": "dragon_hand"},
        )
        sink = _StubSink(state)
        bound = bind_dragon_reveal_counter_and_scorn_effect(
            sink, scorn_item, {"op": SILUMGARS_SCORN_OP}
        )
        assert bound is not None
        handler = SilumgarsScornChoiceHandler()
        prep = handler.prepare(sink, scorn_item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        for intent in prep.preparation_intents:
            execute_dragon_reveal_counter_and_scorn_intent(sink, intent)

        self.assertEqual(state.stack, [])
        self.assertEqual(state.cards["target_spell"].zone, "graveyard")
        self.assertEqual(state.players["seat_b"].mana_pool["U"], 5)

    def test_silumgars_scorn_tax_declined_counters_spell(self) -> None:
        state = _build_state("seat_a", "seat_b")
        state.players["seat_b"].mana_pool = {"U": 2}
        _add_card(
            state,
            _StubCard("target_spell", "Divination", "Sorcery", "stack", "seat_b", "seat_b"),
        )
        target_item = _make_stack_item(
            stack_id="stk_target", ref="target_spell", controller="seat_b", label="Divination"
        )
        state.stack.append(target_item)
        scorn_item = _make_stack_item(
            stack_id="stk_scorn",
            ref="scorn_ref",
            controller="seat_a",
            label="Silumgar's Scorn",
            targets=("target_spell",),
        )
        sink = _StubSink(state)
        bound = bind_dragon_reveal_counter_and_scorn_effect(
            sink, scorn_item, {"op": SILUMGARS_SCORN_OP}
        )
        assert bound is not None
        handler = SilumgarsScornChoiceHandler()
        prep = handler.prepare(sink, scorn_item, bound)
        self.assertIsNotNone(prep.request)
        assert prep.request is not None
        self.assertIsInstance(prep.request.choice, ScalarChoice)
        self.assertEqual(prep.request.simultaneous_actors, ("seat_b",))

        comp = handler.complete(sink, scorn_item, prep.continuation_effect, {"pay_decision": "decline"})
        for intent in comp.intents:
            execute_dragon_reveal_counter_and_scorn_intent(sink, intent)

        self.assertEqual(state.stack, [])
        self.assertEqual(state.cards["target_spell"].zone, "graveyard")
        self.assertEqual(state.players["seat_b"].mana_pool["U"], 2)

    def test_silumgars_scorn_tax_paid_prevents_counter(self) -> None:
        state = _build_state("seat_a", "seat_b")
        state.players["seat_b"].mana_pool = {"GENERIC": 0, "C": 1, "U": 2}
        _add_card(
            state,
            _StubCard("target_spell", "Divination", "Sorcery", "stack", "seat_b", "seat_b"),
        )
        target_item = _make_stack_item(
            stack_id="stk_target", ref="target_spell", controller="seat_b", label="Divination"
        )
        state.stack.append(target_item)
        scorn_item = _make_stack_item(
            stack_id="stk_scorn",
            ref="scorn_ref",
            controller="seat_a",
            label="Silumgar's Scorn",
            targets=("target_spell",),
        )
        sink = _StubSink(state)
        bound = bind_dragon_reveal_counter_and_scorn_effect(
            sink, scorn_item, {"op": SILUMGARS_SCORN_OP}
        )
        assert bound is not None
        handler = SilumgarsScornChoiceHandler()
        prep = handler.prepare(sink, scorn_item, bound)
        comp = handler.complete(sink, scorn_item, prep.continuation_effect, {"pay_decision": "pay"})
        for intent in comp.intents:
            execute_dragon_reveal_counter_and_scorn_intent(sink, intent)

        self.assertEqual(len(state.stack), 1)
        self.assertEqual(state.cards["target_spell"].zone, "stack")
        self.assertEqual(state.players["seat_b"].mana_pool["C"], 0)
        self.assertEqual(state.players["seat_b"].mana_pool["U"], 2)

    def test_silumgars_scorn_insufficient_mana_still_counters(self) -> None:
        state = _build_state("seat_a", "seat_b")
        state.players["seat_b"].mana_pool = {}
        _add_card(
            state,
            _StubCard("target_spell", "Divination", "Sorcery", "stack", "seat_b", "seat_b"),
        )
        state.stack.append(
            _make_stack_item(stack_id="stk_target", ref="target_spell", controller="seat_b", label="Divination")
        )
        sink = _StubSink(state)
        execute_dragon_reveal_counter_and_scorn_intent(
            sink,
            SilumgarsScornIntent(
                controller="seat_a",
                source_ref="scorn_ref",
                target_spell_ref="target_spell",
                revealed_dragon=False,
                controlled_dragon_on_cast=False,
                target_controller_paid=True,
            ),
        )
        self.assertEqual(state.stack, [])
        self.assertEqual(state.cards["target_spell"].zone, "graveyard")

    def test_silumgars_scorn_both_reveal_and_control_still_single_hard_counter(self) -> None:
        state = _build_state("seat_a", "seat_b")
        _add_card(
            state,
            _StubCard("target_spell", "Divination", "Sorcery", "stack", "seat_b", "seat_b"),
        )
        state.stack.append(
            _make_stack_item(stack_id="stk_target", ref="target_spell", controller="seat_b", label="Divination")
        )
        sink = _StubSink(state)
        _actor, details = execute_dragon_reveal_counter_and_scorn_intent(
            sink,
            SilumgarsScornIntent(
                controller="seat_a",
                source_ref="scorn_ref",
                target_spell_ref="target_spell",
                revealed_dragon=True,
                controlled_dragon_on_cast=True,
            ),
        )
        self.assertTrue(details["countered"])
        self.assertTrue(details["dragon_bonus"])
        self.assertEqual(details["reason"], "dragon_bonus_hard_counter")

    def test_silumgars_scorn_copy_only_gets_hard_counter_from_reveal(self) -> None:
        state = _build_state("seat_a", "seat_b")
        state.players["seat_b"].mana_pool = {"U": 2}
        _add_card(
            state,
            _StubCard("dragon_bf", "Shivan Dragon", "Creature — Dragon", "battlefield", "seat_a", "seat_a"),
        )
        _add_card(
            state,
            _StubCard("spell_one", "Spell One", "Sorcery", "stack", "seat_b", "seat_b"),
        )
        _add_card(
            state,
            _StubCard("spell_two", "Spell Two", "Sorcery", "stack", "seat_b", "seat_b"),
        )
        state.stack.append(
            _make_stack_item(stack_id="stk_one", ref="spell_one", controller="seat_b", label="Spell One")
        )
        state.stack.append(
            _make_stack_item(stack_id="stk_two", ref="spell_two", controller="seat_b", label="Spell Two")
        )
        sink = _StubSink(state)

        # Copy without reveal cannot rely on controlled Dragon; target pays {1} and survives.
        execute_dragon_reveal_counter_and_scorn_intent(
            sink,
            SilumgarsScornIntent(
                controller="seat_a",
                source_ref="scorn_copy_one",
                target_spell_ref="spell_one",
                revealed_dragon=False,
                controlled_dragon_on_cast=True,
                is_copy=True,
                target_controller_paid=True,
            ),
        )
        self.assertEqual(state.cards["spell_one"].zone, "stack")
        self.assertEqual(state.players["seat_b"].mana_pool["U"], 1)

        # Copy with revealed Dragon hard-counters even if target tried to pay.
        execute_dragon_reveal_counter_and_scorn_intent(
            sink,
            SilumgarsScornIntent(
                controller="seat_a",
                source_ref="scorn_copy_two",
                target_spell_ref="spell_two",
                revealed_dragon=True,
                controlled_dragon_on_cast=False,
                is_copy=True,
                target_controller_paid=True,
            ),
        )
        self.assertEqual(state.cards["spell_two"].zone, "graveyard")
        self.assertEqual(state.players["seat_b"].mana_pool["U"], 1)

    def test_silumgars_scorn_cast_snapshot_survives_dragon_loss(self) -> None:
        state = _build_state("seat_a", "seat_b")
        state.players["seat_b"].mana_pool = {"U": 3}
        _add_card(
            state,
            _StubCard("target_spell", "Divination", "Sorcery", "stack", "seat_b", "seat_b"),
        )
        state.stack.append(
            _make_stack_item(stack_id="stk_target", ref="target_spell", controller="seat_b", label="Divination")
        )
        sink = _StubSink(state)
        execute_dragon_reveal_counter_and_scorn_intent(
            sink,
            SilumgarsScornIntent(
                controller="seat_a",
                source_ref="scorn_ref",
                target_spell_ref="target_spell",
                revealed_dragon=False,
                controlled_dragon_on_cast=True,
                is_copy=False,
                target_controller_paid=True,
            ),
        )
        self.assertEqual(state.cards["target_spell"].zone, "graveyard")
        self.assertEqual(state.players["seat_b"].mana_pool["U"], 3)

    def test_silumgars_scorn_missing_target_does_not_crash(self) -> None:
        state = _build_state("seat_a", "seat_b")
        sink = _StubSink(state)
        _actor, details = execute_dragon_reveal_counter_and_scorn_intent(
            sink,
            SilumgarsScornIntent(
                controller="seat_a",
                source_ref="scorn_ref",
                target_spell_ref="gone_spell",
            ),
        )
        self.assertFalse(details["countered"])
        self.assertEqual(details["reason"], "target_not_on_stack")

    def test_silumgars_scorn_multiplayer_target_spell_selection_and_tax(self) -> None:
        state = _build_state("seat_a", "seat_b", "seat_c")
        state.players["seat_c"].mana_pool = {}
        _add_card(
            state,
            _StubCard("spell_b", "Opt", "Instant", "stack", "seat_b", "seat_b"),
        )
        _add_card(
            state,
            _StubCard("spell_c", "Rampant Growth", "Sorcery", "stack", "seat_c", "seat_c"),
        )
        state.stack.append(_make_stack_item(stack_id="stk_b", ref="spell_b", controller="seat_b", label="Opt"))
        state.stack.append(
            _make_stack_item(stack_id="stk_c", ref="spell_c", controller="seat_c", label="Rampant Growth")
        )
        scorn_item = _make_stack_item(
            stack_id="stk_scorn", ref="scorn_ref", controller="seat_a", label="Silumgar's Scorn"
        )
        sink = _StubSink(state)
        handler = SilumgarsScornChoiceHandler()
        prep1 = handler.prepare(
            sink, scorn_item, {"op": SILUMGARS_SCORN_OP, "controller": "seat_a", "source_ref": "scorn_ref"}
        )
        assert prep1.request is not None
        self.assertIsInstance(prep1.request.choice, ObjectChoice)
        comp1 = handler.complete(sink, scorn_item, prep1.continuation_effect, {"target_spell_ref": "spell_c"})
        self.assertEqual(len(comp1.prepend_effects), 1)

        prep2 = handler.prepare(sink, scorn_item, comp1.prepend_effects[0])
        assert prep2.request is not None
        self.assertEqual(prep2.request.simultaneous_actors, ("seat_c",))
        comp2 = handler.complete(sink, scorn_item, prep2.continuation_effect, {"pay_decision": "decline"})
        for intent in comp2.intents:
            execute_dragon_reveal_counter_and_scorn_intent(sink, intent)

        self.assertEqual(state.cards["spell_b"].zone, "stack")
        self.assertEqual(state.cards["spell_c"].zone, "graveyard")

    def test_silumgars_scorn_rejects_illegal_reveal_and_bad_decision(self) -> None:
        state = _build_state("seat_a", "seat_b")
        _add_card(
            state,
            _StubCard("island_hand", "Island", "Basic Land — Island", "hand", "seat_a", "seat_a"),
        )
        _add_card(
            state,
            _StubCard("target_spell", "Divination", "Sorcery", "stack", "seat_b", "seat_b"),
        )
        state.stack.append(
            _make_stack_item(stack_id="stk_target", ref="target_spell", controller="seat_b", label="Divination")
        )
        scorn_item = _make_stack_item(
            stack_id="stk_scorn", ref="scorn_ref", controller="seat_a", label="Silumgar's Scorn"
        )
        sink = _StubSink(state)
        handler = SilumgarsScornChoiceHandler()
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                sink,
                scorn_item,
                {
                    "op": SILUMGARS_SCORN_OP,
                    "controller": "seat_a",
                    "target_spell_ref": "target_spell",
                    "revealed_dragon_ref": "island_hand",
                },
            )
        prep = handler.prepare(
            sink,
            scorn_item,
            {"op": SILUMGARS_SCORN_OP, "controller": "seat_a", "target_spell_ref": "target_spell"},
        )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, scorn_item, prep.continuation_effect, {"pay_decision": "invalid"})

    def test_silumgars_scorn_prompt_does_not_leak_hands(self) -> None:
        state = _build_state("seat_a", "seat_b")
        _add_card(
            state,
            _StubCard("hidden_card", "Hidden Counterspell", "Instant", "hand", "seat_b", "seat_b"),
        )
        _add_card(
            state,
            _StubCard("target_spell", "Divination", "Sorcery", "stack", "seat_b", "seat_b"),
        )
        state.stack.append(
            _make_stack_item(stack_id="stk_target", ref="target_spell", controller="seat_b", label="Divination")
        )
        scorn_item = _make_stack_item(
            stack_id="stk_scorn", ref="scorn_ref", controller="seat_a", label="Silumgar's Scorn"
        )
        sink = _StubSink(state)
        handler = SilumgarsScornChoiceHandler()
        prep = handler.prepare(
            sink,
            scorn_item,
            {"op": SILUMGARS_SCORN_OP, "controller": "seat_a", "target_spell_ref": "target_spell"},
        )
        assert prep.request is not None
        self.assertNotIn("hidden_card", str(prep.request.public_context))
        self.assertNotIn("Hidden Counterspell", str(prep.request.public_context))

    def test_silumgars_scorn_replay_determinism_hash(self) -> None:
        def run() -> str:
            state = _build_state("seat_a", "seat_b")
            _add_card(
                state,
                _StubCard("target_spell", "Divination", "Sorcery", "stack", "seat_b", "seat_b"),
            )
            state.stack.append(
                _make_stack_item(stack_id="stk_target", ref="target_spell", controller="seat_b", label="Divination")
            )
            sink = _StubSink(state)
            execute_dragon_reveal_counter_and_scorn_intent(
                sink,
                SilumgarsScornIntent(
                    controller="seat_a",
                    source_ref="scorn_ref",
                    target_spell_ref="target_spell",
                    revealed_dragon=True,
                ),
            )
            return _canonical_stub_hash(state)

        self.assertEqual(run(), run())


if __name__ == "__main__":
    unittest.main()
