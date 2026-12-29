"""Focused tests for neutral planeswalker entry loyalty counter movement."""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from quorune.compiler.planeswalker_entry_loyalty_counter_templates import (
    planeswalker_entry_loyalty_binding,
    planeswalker_entry_loyalty_body,
    planeswalker_entry_loyalty_result,
    planeswalker_entry_loyalty_template,
)
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import planeswalker_entry_loyalty_counter as owner


EXACT_ARTIFACT_TEXT = (
    "Whenever a planeswalker you control enters, if this artifact has loyalty "
    "counters on it, you may move a loyalty counter from this artifact onto "
    "that planeswalker."
)
EXACT_ARTIFACT_BODY = (
    "you may move a loyalty counter from this artifact onto that planeswalker."
)
EXACT_NAMED_TEXT = (
    "Whenever a planeswalker you control enters, if Constructed Loyalty Beacon "
    "has loyalty counters on it, you may move a loyalty counter from "
    "Constructed Loyalty Beacon onto that planeswalker."
)


class _DummyEvent:
    def __init__(self, value: str) -> None:
        self.value = value


class _DummyBinding:
    def __init__(
        self,
        *,
        event: _DummyEvent,
        variant: str,
        body: str,
        public_condition: dict,
        public_mechanic: str,
        public_template_id: str,
        active_zone: str = owner.ACTIVE_ZONE,
    ) -> None:
        self.event = event
        self.variant = variant
        self.body = body
        self.event_condition = public_condition
        self.public_condition = public_condition
        self.public_mechanic = public_mechanic
        self.public_template_id = public_template_id
        self.active_zone = active_zone


def _make_card(
    *,
    object_id: str,
    ref: str,
    logical_object_id: str,
    controller: str,
    type_line: str,
    zone: str = "battlefield",
    phased_out: bool = False,
    counters: dict[str, int] | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        object_id=object_id,
        ref=ref,
        logical_object_id=logical_object_id,
        controller=controller,
        type_line=type_line,
        zone=zone,
        phased_out=phased_out,
        counters=dict(counters or {}),
    )


def _make_host(cards: list[SimpleNamespace], *, active_seats: tuple[str, ...] = ("p1", "p2")) -> SimpleNamespace:
    by_id = {card.object_id: card for card in cards}
    state = SimpleNamespace(cards=by_id)
    return SimpleNamespace(
        state=state,
        active_seats=active_seats,
        _effective_card_data=lambda card: {"type_line": card.type_line},
    )


class PlaneswalkerEntryLoyaltyCounterTests(unittest.TestCase):
    def test_template_matches_exact_self_and_named_forms_pw_entry_loyalty_counter(self) -> None:
        compiled = planeswalker_entry_loyalty_template(EXACT_ARTIFACT_TEXT)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(owner.TEMPLATE, template_id)
        self.assertEqual((owner.planeswalker_entry_loyalty_effect(),), effects)
        self.assertIsNone(target_schema)
        self.assertEqual(owner.CORE_MECHANICS, mechanics)

        named = planeswalker_entry_loyalty_template(
            EXACT_NAMED_TEXT,
            source_name="Constructed Loyalty Beacon",
            source_is_permanent=True,
        )
        self.assertEqual(compiled, named)

    def test_template_fails_closed_on_mutations_pw_entry_loyalty_counter(self) -> None:
        bad_cases = (
            EXACT_ARTIFACT_TEXT.replace("a planeswalker", "another planeswalker"),
            EXACT_ARTIFACT_TEXT.replace("a planeswalker", "a creature"),
            EXACT_ARTIFACT_TEXT.replace("you control", "an opponent controls"),
            EXACT_ARTIFACT_TEXT.replace("loyalty counters", "charge counters"),
            EXACT_ARTIFACT_TEXT.replace("if this artifact has loyalty counters on it, ", ""),
            EXACT_ARTIFACT_TEXT.replace("you may move", "move"),
            EXACT_ARTIFACT_TEXT.replace("a loyalty counter", "two loyalty counters"),
            EXACT_ARTIFACT_TEXT.replace("onto that planeswalker", "onto target planeswalker"),
            EXACT_ARTIFACT_TEXT.replace("from this artifact", "from this creature"),
            EXACT_ARTIFACT_TEXT + " Draw a card.",
            EXACT_ARTIFACT_TEXT + " (extra)",
        )
        for text in bad_cases:
            with self.subTest(text=text):
                self.assertIsNone(planeswalker_entry_loyalty_template(text))

        self.assertIsNone(
            planeswalker_entry_loyalty_template(
                EXACT_ARTIFACT_TEXT,
                source_is_permanent=False,
            )
        )
        self.assertIsNone(
            planeswalker_entry_loyalty_template(
                EXACT_NAMED_TEXT,
                source_name="Constructed Other Artifact",
            )
        )
        self.assertIsNone(
            planeswalker_entry_loyalty_body(
                "you may move a charge counter from this artifact onto that planeswalker."
            )
        )

    def test_binding_and_result_round_trip_pw_entry_loyalty_counter(self) -> None:
        binding = planeswalker_entry_loyalty_binding(
            EXACT_ARTIFACT_TEXT,
            binding_type=_DummyBinding,
            event_type=_DummyEvent,
        )
        self.assertIsNotNone(binding)
        result = planeswalker_entry_loyalty_result(binding, EXACT_ARTIFACT_BODY)
        self.assertIsNotNone(result)
        compiled, requires_current = result
        self.assertTrue(requires_current)
        self.assertEqual(owner.TEMPLATE, compiled[0])

        tampered = _DummyBinding(
            event=_DummyEvent(owner.EVENT),
            variant=owner.VARIANT,
            body=EXACT_ARTIFACT_BODY,
            public_condition={"all": []},
            public_mechanic=owner.CORE_MECHANICS[2],
            public_template_id=owner.TEMPLATE,
        )
        self.assertIsNone(planeswalker_entry_loyalty_result(tampered, EXACT_ARTIFACT_BODY))

    def test_intervening_condition_requires_loyalty_counters_pw_entry_loyalty_counter(self) -> None:
        beacon_loyalty = _make_card(
            object_id="obj-1",
            ref="perm:1",
            logical_object_id="lid-1",
            controller="p1",
            type_line="Artifact",
            counters={"loyalty": 3},
        )
        beacon_charge_only = _make_card(
            object_id="obj-2",
            ref="perm:2",
            logical_object_id="lid-2",
            controller="p1",
            type_line="Artifact",
            counters={"charge": 2, "+1/+1": 1},
        )
        beacon_empty = _make_card(
            object_id="obj-3",
            ref="perm:3",
            logical_object_id="lid-3",
            controller="p1",
            type_line="Artifact",
            counters={},
        )
        beacon_phased = _make_card(
            object_id="obj-4",
            ref="perm:4",
            logical_object_id="lid-4",
            controller="p1",
            type_line="Artifact",
            phased_out=True,
            counters={"loyalty": 3},
        )
        beacon_graveyard = _make_card(
            object_id="obj-5",
            ref="perm:5",
            logical_object_id="lid-5",
            controller="p1",
            type_line="Artifact",
            zone="graveyard",
            counters={"loyalty": 3},
        )
        self.assertTrue(
            owner.source_has_loyalty_counters(
                beacon_loyalty, context={"source_logical_object_id": "lid-1"}
            )
        )
        self.assertFalse(
            owner.source_has_loyalty_counters(
                beacon_loyalty, context={"source_logical_object_id": "lid-stale"}
            )
        )
        self.assertFalse(owner.source_has_loyalty_counters(beacon_charge_only))
        self.assertFalse(owner.source_has_loyalty_counters(beacon_empty))
        self.assertFalse(owner.source_has_loyalty_counters(beacon_phased))
        self.assertFalse(owner.source_has_loyalty_counters(beacon_graveyard))

    def test_entrant_predicate_checks_controller_and_type_pw_entry_loyalty_counter(self) -> None:
        source = _make_card(
            object_id="obj-src",
            ref="perm:src",
            logical_object_id="lid-src",
            controller="p1",
            type_line="Artifact",
            counters={"loyalty": 3},
        )
        walker = _make_card(
            object_id="obj-pw",
            ref="perm:pw",
            logical_object_id="lid-pw",
            controller="p1",
            type_line="Legendary Planeswalker",
            counters={"loyalty": 4},
        )
        creature = _make_card(
            object_id="obj-cr",
            ref="perm:cr",
            logical_object_id="lid-cr",
            controller="p1",
            type_line="Creature",
        )
        host = _make_host([source, walker, creature])
        self.assertTrue(
            owner.entrant_is_controlled_planeswalker(
                host,
                source=source,
                context={"event": owner.EVENT, "controller": "p1", "card": "perm:pw"},
            )
        )
        self.assertFalse(
            owner.entrant_is_controlled_planeswalker(
                host,
                source=source,
                context={"event": owner.EVENT, "controller": "p2", "card": "perm:pw"},
            )
        )
        self.assertFalse(
            owner.entrant_is_controlled_planeswalker(
                host,
                source=source,
                context={"event": owner.EVENT, "controller": "p1", "card": "perm:cr"},
            )
        )

    def test_resolve_intent_handles_move_decline_and_guards_pw_entry_loyalty_counter(self) -> None:
        source = _make_card(
            object_id="obj-src",
            ref="perm:src",
            logical_object_id="lid-src",
            controller="p1",
            type_line="Artifact",
            counters={"loyalty": 2},
        )
        walker = _make_card(
            object_id="obj-pw",
            ref="perm:pw",
            logical_object_id="lid-pw",
            controller="p1",
            type_line="Planeswalker",
            counters={"loyalty": 3},
        )
        host = _make_host([source, walker])

        intent = owner.resolve_entry_loyalty_movement_intent(
            host,
            actor="p1",
            source_ref="perm:src",
            source_identity="lid-src",
            recipient_ref="perm:pw",
            recipient_identity="lid-pw",
            choice=owner.MOVE_CHOICE,
            stack_ref="stack:1",
        )
        self.assertIsNotNone(intent)
        self.assertEqual("loyalty", intent.counter_name)
        self.assertEqual(1, intent.amount)
        self.assertEqual("perm:src", intent.from_ref)
        self.assertEqual("perm:pw", intent.to_ref)

        declined = owner.resolve_entry_loyalty_movement_intent(
            host,
            actor="p1",
            source_ref="perm:src",
            source_identity="lid-src",
            recipient_ref="perm:pw",
            recipient_identity="lid-pw",
            choice=owner.DECLINE_CHOICE,
        )
        self.assertIsNone(declined)

        stale_entrant = owner.resolve_entry_loyalty_movement_intent(
            host,
            actor="p1",
            source_ref="perm:src",
            source_identity="lid-src",
            recipient_ref="perm:pw",
            recipient_identity="lid-blinked",
            choice=owner.MOVE_CHOICE,
        )
        self.assertIsNone(stale_entrant)

        self.assertIsNone(
            owner.resolve_entry_loyalty_movement_intent(
                host,
                actor="p1",
                source_ref="perm:src",
                source_identity="lid-src",
                recipient_ref="perm:src",
                recipient_identity="lid-src",
                choice=owner.MOVE_CHOICE,
            )
        )

        with self.assertRaises(GameRuleError):
            owner.resolve_entry_loyalty_movement_intent(
                host,
                actor="p1",
                source_ref="perm:src",
                source_identity="lid-src",
                recipient_ref="perm:pw",
                recipient_identity="lid-pw",
                choice="invalid",
            )

    def test_program_closure_and_dependencies_pw_entry_loyalty_counter(self) -> None:
        program = SimpleNamespace(
            event=owner.EVENT,
            active_zone=owner.ACTIVE_ZONE,
            event_condition=owner.planeswalker_entry_loyalty_condition(),
            effects=(owner.planeswalker_entry_loyalty_effect(),),
            target_schema=None,
            cost_schema=None,
            handlers=(),
            destination=None,
            trigger_limit=None,
            coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"),
            capability_dependencies=owner.DEPENDENCIES,
        )
        self.assertEqual(
            owner.DEPENDENCIES,
            owner.planeswalker_entry_loyalty_program_dependencies(program),
        )
        self.assertTrue(owner.is_closed_planeswalker_entry_loyalty_program(program))
        self.assertEqual(
            (owner.DEPENDENCIES, frozenset(owner.CORE_MECHANICS)),
            owner.planeswalker_entry_loyalty_closure(program),
        )

        bad_program = SimpleNamespace(**{**program.__dict__, "target_schema": {"count": 1}})
        with self.assertRaises(ValueError):
            owner.planeswalker_entry_loyalty_program_dependencies(bad_program)
        self.assertFalse(owner.is_closed_planeswalker_entry_loyalty_program(bad_program))

        missing_cap_program = SimpleNamespace(**{**program.__dict__, "capability_dependencies": ()})
        self.assertFalse(owner.is_closed_planeswalker_entry_loyalty_program(missing_cap_program))


class PlaneswalkerEntryLoyaltyCounterReplayTests(InheritedNativeFixture, unittest.TestCase):
    def test_replay_roundtrip_planeswalker_entry_loyalty_counter(self) -> None:
        game = self.session(80501001)
        source = self.add(game.engine, "Generic Bound Plains", seat="A", ref="pw-entry-src")
        recipient = self.add(game.engine, "Isamaru, Hound of Konda", seat="A", ref="pw-entry-dst")
        source.counters["loyalty"] = 2
        recipient.counters["loyalty"] = 3
        self.checkpoint(game)

        before_hash = authoritative_state_hash(game.state)
        self.assertTrue(
            owner.source_has_loyalty_counters(
                source,
                context={"source_logical_object_id": source.logical_object_id},
            )
        )
        replayed_before = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed_before.state), before_hash)

        intent = owner.resolve_entry_loyalty_movement_intent(
            game.engine,
            actor="A",
            source_ref=source.ref,
            source_identity=source.logical_object_id,
            recipient_ref=recipient.ref,
            recipient_identity=recipient.logical_object_id,
            choice=owner.DECLINE_CHOICE,
            stack_ref="stack:pw-entry-1",
        )
        self.assertIsNone(intent)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), before_hash)

    def test_live_trigger_discovery_and_intervening_if_pw_entry_loyalty_counter(self) -> None:
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantics import SemanticProgram
        from quorune.trigger_discovery import (
            semantic_event_matches,
            semantic_intervening_condition_matches,
        )

        game = self.session(80501002)
        source = self.add(game.engine, "Generic Bound Plains", seat="A", ref="pw-live-src")
        entrant = self.add(game.engine, "Isamaru, Hound of Konda", seat="A", ref="pw-live-entrant")
        closure = load_default_capability_registry().closure(owner.DEPENDENCIES, profile="commander_review")
        program = SemanticProgram.from_dict({
            "key": f"{source.oracle_id}:trigger:front:n1",
            "oracle_id": source.oracle_id,
            "ability_id": "trigger:front:n1",
            "label": "Constructed loyalty move trigger",
            "active_zone": owner.ACTIVE_ZONE,
            "event": owner.EVENT,
            "event_condition": owner.planeswalker_entry_loyalty_condition(),
            "effects": [owner.planeswalker_entry_loyalty_effect()],
            "handlers": [],
            "target_schema": None,
            "cost_schema": None,
            "trigger_limit": None,
            "destination": None,
            "coverage": sorted(owner.REQUIRED_COVERAGE),
            "capability_dependencies": list(owner.DEPENDENCIES),
            "capability_closure": closure.to_dict(),
            "trust_level": "trusted",
            "tests": ["tests.test_planeswalker_entry_loyalty_counter"],
            "provenance": {
                "template_id": owner.TEMPLATE,
                "capability_closure_fingerprint": closure.fingerprint,
                "authored_by": "smoke-test",
                "review_status": "approved",
                "source_oracle_hash": "0" * 64,
                "source_rulings_hash": "0" * 64,
            },
        })
        enter_ctx = {
            "event": owner.EVENT,
            "card": entrant.ref,
            "controller": "A",
            "types": ["planeswalker"],
            "source_logical_object_id": source.logical_object_id,
        }

        source.counters["charge"] = 2
        self.assertFalse(semantic_event_matches(game.engine, program, source, owner.EVENT, enter_ctx))

        source.counters["loyalty"] = 1
        self.assertTrue(semantic_event_matches(game.engine, program, source, owner.EVENT, enter_ctx))
        self.assertTrue(
            semantic_intervening_condition_matches(
                game.engine, program, source=source, context=enter_ctx, controller="A", source_object_id=source.object_id,
            )
        )
        self.assertFalse(
            semantic_event_matches(game.engine, program, source, owner.EVENT, {**enter_ctx, "controller": "B"})
        )
        self.assertFalse(
            semantic_event_matches(game.engine, program, source, owner.EVENT, {**enter_ctx, "types": ["creature"]})
        )
        self.assertFalse(
            semantic_intervening_condition_matches(
                game.engine,
                program,
                source=source,
                context={**enter_ctx, "source_logical_object_id": "blinked-other-id"},
                controller="A",
                source_object_id=source.object_id,
            )
        )
        source.counters.pop("loyalty")
        self.assertFalse(
            semantic_intervening_condition_matches(
                game.engine, program, source=source, context=enter_ctx, controller="A", source_object_id=source.object_id,
            )
        )


if __name__ == "__main__":
    unittest.main()
