"""Unit tests for the neutral optional self-death next-upkeep return mechanic."""

from __future__ import annotations

import json
import unittest
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import (
    CURRENT_ABILITY_FRAGMENT_COVERAGE,
    GrantedTriggeredAbilitySpec,
    ability_fragment_to_dict,
)
from quorune.compiler.soulbond_death_return_templates import (
    paired_death_return_quoted_text,
    self_death_next_upkeep_return_body,
    self_death_next_upkeep_return_template,
)
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules.death_battlefield_return import (
    DEATH_BATTLEFIELD_ARRIVALS,
    DeathBattlefieldArrival,
)
from quorune.rules.soulbond_death_return import (
    ACTIVE_ZONE,
    CAPABILITY,
    CHOICE_OPTIONS,
    CORE_MECHANICS,
    DELAYED_LABEL,
    DELAYED_OPERATION,
    DEPENDENCIES,
    EVENT,
    FIELD,
    MECHANIC,
    OPERATION,
    PAIRED_GRANT_DEPENDENCIES,
    SelfDeathNextUpkeepReturnSpec,
    TEMPLATE,
    TRIGGER_EVENT,
    VERSION,
    arrivals_fingerprint,
    complete_self_death_next_upkeep_return,
    execute_delayed_self_death_next_upkeep_return,
    execute_schedule_self_death_next_upkeep_return,
    has_self_death_next_upkeep_return_grant,
    is_delayed_self_death_next_upkeep_return_effect,
    is_self_death_next_upkeep_return_effect,
    is_self_death_next_upkeep_return_program,
    prepare_self_death_next_upkeep_return,
    self_death_next_upkeep_return_effect,
    self_death_next_upkeep_return_node_capabilities,
    self_death_next_upkeep_return_runtime_dependencies,
    upkeep_return_condition,
    validate_delayed_self_death_next_upkeep_return_effect,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.zone_transitions import ZoneTransitionOwner


_QUOTED = (
    "When this creature dies, you may return it to the battlefield "
    "under its owner's control at the beginning of your next upkeep."
)


@dataclass
class _FakeCard:
    object_id: str
    ref: str
    owner: str
    zone: str
    zone_change_counter: int
    type_line: str = "Creature — Angel"
    is_card_object: bool = True
    is_token: bool = False
    controller: str | None = None

    @property
    def logical_object_id(self) -> str:
        return f"{self.object_id}@{self.zone_change_counter}"


@dataclass
class _FakeDelayedTrigger:
    ref: str
    controller: str
    label: str
    event_kind: str
    condition: dict[str, Any]
    stack_template: dict[str, Any]
    source_object_id: str | None
    source_logical_object_id: str | None
    referred_object_ids: tuple[str, ...]
    once: bool
    active: bool = True


@dataclass
class _FakeProgram:
    event: str = EVENT
    active_zone: str = ACTIVE_ZONE
    effects: tuple[dict[str, Any], ...] = field(
        default_factory=lambda: (self_death_next_upkeep_return_effect(),)
    )
    handlers: tuple[Any, ...] = ()
    target_schema: Any = None
    cost_schema: Any = None
    trigger_limit: Any = None
    event_condition: Any = None
    destination: Any = None
    coverage: tuple[str, ...] = (CURRENT_ABILITY_FRAGMENT_COVERAGE, MECHANIC)
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    semantic_program_id: str = "fixture:self-death-upkeep-return"


class _FakeHost:
    def __init__(
        self,
        *,
        cards: list[_FakeCard],
        active_seats: list[str] | None = None,
        program: _FakeProgram | None = None,
        trusted: bool = True,
    ) -> None:
        self.active_seats = list(active_seats or ["A", "B"])
        self.state = SimpleNamespace(
            cards={card.object_id: card for card in cards},
            stack=[],
            delayed_triggers=[],
        )
        self._program = program or _FakeProgram()
        self.semantics = {"sem:1": self._program}
        self._trusted = trusted
        self.logs: list[tuple[str | None, str, dict[str, Any]]] = []
        self._delay_seq = 0

    def transaction(self):
        return nullcontext()

    def semantic_program_is_current_trusted(self, program: Any) -> bool:
        return self._trusted and program is self._program

    def _effective_card_data(self, card: _FakeCard) -> dict[str, Any]:
        return {"type_line": card.type_line}

    def _log(
        self,
        actor: str | None,
        code: str,
        message: str,
        details: dict[str, Any],
        **_kwargs: Any,
    ) -> None:
        del message
        self.logs.append((actor, code, dict(details)))

    def next_delayed_trigger(self, **kwargs: Any) -> _FakeDelayedTrigger:
        self._delay_seq += 1
        trigger = _FakeDelayedTrigger(
            ref=f"delay:{self._delay_seq}",
            controller=kwargs["controller"],
            label=kwargs["label"],
            event_kind=kwargs["event_kind"],
            condition=dict(kwargs["condition"]),
            stack_template=kwargs["stack_template"],
            source_object_id=kwargs.get("source_object_id"),
            source_logical_object_id=kwargs.get("source_logical_object_id"),
            referred_object_ids=tuple(kwargs.get("referred_object_ids", ())),
            once=kwargs["once"],
        )
        self.state.delayed_triggers.append(trigger)
        return trigger


class _FakeZoneTransitionOwner:
    last_calls: list[dict[str, Any]] = []

    def __init__(self, host: _FakeHost) -> None:
        self.host = host

    def move_cards_simultaneously(self, moves: Any, **kwargs: Any) -> list[_FakeCard]:
        type(self).last_calls.append({"moves": tuple(moves), **kwargs})
        moved: list[_FakeCard] = []
        dest_controllers = kwargs.get("destination_controllers", {})
        for object_id, destination in moves:
            card = self.host.state.cards[object_id]
            card.zone = destination
            card.zone_change_counter += 1
            if object_id in dest_controllers:
                card.controller = dest_controllers[object_id]
            moved.append(card)
        return moved


def _make_death_item(
    *,
    stack_ref: str = "stack:1",
    controller: str = "A",
    source_object_id: str = "obj:1",
    source_logical_object_id: str = "obj:1@0",
    arrivals: list[DeathBattlefieldArrival],
    kind: str = "triggered_ability",
    semantic_key: str = "sem:1",
    currently_resolving: bool = True,
) -> SimpleNamespace:
    return SimpleNamespace(
        ref=stack_ref,
        controller=controller,
        kind=kind,
        targets=(),
        semantic_key=semantic_key,
        source_object_id=source_object_id,
        context={
            "currently_resolving": currently_resolving,
            "event": TRIGGER_EVENT,
            "from": "battlefield",
            "to": "graveyard",
            "source_logical_object_id": source_logical_object_id,
            "card_object_identity": source_logical_object_id,
            DEATH_BATTLEFIELD_ARRIVALS: [row.to_dict() for row in arrivals],
        },
    )


def _choice_context(*, actor: str = "A", stack_ref: str = "stack:1", active_seats: list[str] | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        actor=actor,
        stack_controller=actor,
        stack_ref=stack_ref,
        stack_label="Triggered ability",
        query=SimpleNamespace(active_seats=list(active_seats or ["A", "B"])),
    )


class SelfDeathNextUpkeepReturnCompilerTests(unittest.TestCase):
    def test_template_accepts_exact_and_typographic_variants_soulbond_death_return(self) -> None:
        smart = _QUOTED.replace("'", "\u2019")
        for text in (_QUOTED, smart, f"  {_QUOTED}  "):
            compiled = self_death_next_upkeep_return_template(text)
            self.assertIsNotNone(compiled)
            template_id, effects, target_schema, mechanics = compiled
            self.assertEqual(TEMPLATE, template_id)
            self.assertEqual((self_death_next_upkeep_return_effect(),), effects)
            self.assertIsNone(target_schema)
            self.assertEqual(CORE_MECHANICS, mechanics)

        body = _QUOTED.split(", ", 1)[1]
        self.assertEqual(
            self_death_next_upkeep_return_template(_QUOTED),
            self_death_next_upkeep_return_body(body),
        )
        self.assertIsNotNone(
            self_death_next_upkeep_return_body(
                "you may return this card to the battlefield under its owner's control "
                "at the beginning of your next upkeep."
            )
        )

    def test_template_rejects_altered_clauses_and_nonpermanents_soulbond_death_return(self) -> None:
        self.assertIsNone(self_death_next_upkeep_return_template(_QUOTED, source_is_permanent=False))
        rejected = (
            _QUOTED.replace("you may return", "return"),
            _QUOTED.replace("its owner's control", "your control"),
            _QUOTED.replace("your next upkeep", "the next end step"),
            _QUOTED.replace("your next upkeep", "its owner's next upkeep"),
            _QUOTED.replace("When this creature dies", "When another creature dies"),
            _QUOTED + " Draw a card.",
            _QUOTED.replace("to the battlefield", "to your hand"),
            _QUOTED.replace("at the beginning of your next upkeep", "tapped"),
        )
        for text in rejected:
            self.assertIsNone(self_death_next_upkeep_return_template(text), text)
        self.assertIsNone(self_death_next_upkeep_return_template(None))  # type: ignore[arg-type]
        self.assertIsNone(self_death_next_upkeep_return_body("return it to its owner's hand."))

    def test_paired_quoted_text_matches_self_and_source_name_only_soulbond_death_return(self) -> None:
        by_name = (
            'As long as Paired Guardian is paired with another creature, '
            f'each of those creatures has "{_QUOTED}"'
        )
        self.assertEqual(
            _QUOTED,
            paired_death_return_quoted_text(by_name, source_name="Paired Guardian"),
        )
        by_self = (
            'As long as this creature is paired with another creature, '
            f'both creatures have "{_QUOTED}"'
        )
        self.assertEqual(
            _QUOTED,
            paired_death_return_quoted_text(by_self, source_name="Paired Guardian"),
        )
        wrong_name = by_name.replace("As long as Paired Guardian", "As long as Other Creature")
        self.assertIsNone(
            paired_death_return_quoted_text(wrong_name, source_name="Paired Guardian")
        )
        wrong_quote = by_name.replace("your next upkeep", "the next end step")
        self.assertIsNone(
            paired_death_return_quoted_text(wrong_quote, source_name="Paired Guardian")
        )
        self.assertIsNone(paired_death_return_quoted_text(by_name, source_name=""))


class SelfDeathNextUpkeepReturnModelTests(unittest.TestCase):
    def test_spec_codec_and_dependency_validators_soulbond_death_return(self) -> None:
        spec = SelfDeathNextUpkeepReturnSpec()
        roundtripped = SelfDeathNextUpkeepReturnSpec.from_dict(
            json.loads(json.dumps(spec.to_dict()))
        )
        self.assertEqual(spec, roundtripped)
        effect = self_death_next_upkeep_return_effect()
        self.assertTrue(is_self_death_next_upkeep_return_effect(effect))
        self.assertEqual(
            DEPENDENCIES,
            self_death_next_upkeep_return_node_capabilities((effect,), None),
        )
        self.assertIn("pairing.soulbond", PAIRED_GRANT_DEPENDENCIES)
        self.assertIn("continuous.soulbond.paired_grant", PAIRED_GRANT_DEPENDENCIES)

        for bad in (
            {**spec.to_dict(), "schema_version": True},
            {**spec.to_dict(), "schema_version": 2},
            {**spec.to_dict(), "optional": False},
            {**spec.to_dict(), "destination": "hand"},
            {**spec.to_dict(), "controller_policy": "controller"},
            {**spec.to_dict(), "timing": "next_end_step"},
            {**spec.to_dict(), "arrivals": "$context.other"},
            {**spec.to_dict(), "extra": 1},
        ):
            with self.assertRaises(ValueError):
                SelfDeathNextUpkeepReturnSpec.from_dict(bad)

        self.assertEqual(
            (),
            self_death_next_upkeep_return_node_capabilities(
                (effect,), {"count": 1}
            ),
        )
        self.assertTrue(is_self_death_next_upkeep_return_program(_FakeProgram()))
        for mutation in (
            {"event": "creature.dies"},
            {"active_zone": "graveyard"},
            {"target_schema": {"count": 1}},
            {"cost_schema": {"text": "{1}"}},
            {"handlers": ("extra",)},
            {"trigger_limit": {"per_turn": 1}},
            {"event_condition": {"field": "token", "op": "eq", "value": False}},
            {"coverage": (MECHANIC,)},
            {"coverage": (CURRENT_ABILITY_FRAGMENT_COVERAGE, MECHANIC, "intervening_condition")},
            {"coverage": (CURRENT_ABILITY_FRAGMENT_COVERAGE, MECHANIC, "one_or_more_event_batch")},
        ):
            self.assertFalse(
                is_self_death_next_upkeep_return_program(replace(_FakeProgram(), **mutation)),
                str(mutation),
            )
            with self.assertRaises(ValueError):
                self_death_next_upkeep_return_runtime_dependencies(
                    replace(_FakeProgram(), **mutation)
                )

    def test_grant_detection_and_upkeep_condition_soulbond_death_return(self) -> None:
        host = _FakeHost(cards=[])
        grant = ability_fragment_to_dict(
            GrantedTriggeredAbilitySpec(
                ability_id="trigger:front:n2:granted",
                semantic_key="sem:1",
                event=EVENT,
                label=_QUOTED,
            )
        )
        other_grant = ability_fragment_to_dict(
            GrantedTriggeredAbilitySpec(
                ability_id="trigger:front:n3:granted",
                semantic_key="sem:other",
                event="creature.attacks",
                label="Whenever this creature attacks, draw a card.",
            )
        )
        self.assertTrue(
            has_self_death_next_upkeep_return_grant(
                host, {"ability_fragments": [other_grant, grant]}
            )
        )
        self.assertFalse(
            has_self_death_next_upkeep_return_grant(
                host, {"ability_fragments": [other_grant]}
            )
        )
        self.assertEqual(
            {"player": "A", "step": "upkeep"},
            upkeep_return_condition("A"),
        )
        with self.assertRaises(ValueError):
            upkeep_return_condition("$controller")


class SelfDeathNextUpkeepReturnRuntimeTests(unittest.TestCase):
    def _stage_borrowed_creature_death(
        self,
        *,
        owner: str = "B",
        controller: str = "A",
        zone: str = "graveyard",
        zcc: int = 1,
    ) -> tuple[_FakeHost, _FakeCard, DeathBattlefieldArrival, SimpleNamespace]:
        card = _FakeCard(
            object_id="obj:1",
            ref="borrowed-angel",
            owner=owner,
            zone=zone,
            zone_change_counter=zcc,
            controller=owner,
        )
        arrival = DeathBattlefieldArrival(card.object_id, card.ref, zcc, owner)
        host = _FakeHost(cards=[card], active_seats=["A", "B"])
        item = _make_death_item(controller=controller, arrivals=[arrival])
        host.state.stack.append(item)
        return host, card, arrival, item

    def test_accept_schedules_controller_upkeep_and_returns_under_owner_soulbond_death_return(self) -> None:
        host, card, arrival, _item = self._stage_borrowed_creature_death(owner="B", controller="A")
        ctx = _choice_context(actor="A")
        effect = self_death_next_upkeep_return_effect(player="A")
        prep = prepare_self_death_next_upkeep_return(host, effect, ctx)
        self.assertIsNotNone(prep.request)
        self.assertEqual(CHOICE_OPTIONS, prep.request.choice.legal_values)
        continuation = SimpleNamespace(
            effect=prep.continuation_effect,
            stack_ref="stack:1",
            note="paired death",
            semantic_frame=SimpleNamespace(
                controller="A", semantic_program_id="fixture:self-death-upkeep-return"
            ),
        )
        completion = complete_self_death_next_upkeep_return(
            host, continuation, {"choice": "return"}, ctx.query
        )
        self.assertEqual(1, len(completion.intents))
        intent = completion.intents[0]
        self.assertIsNotNone(intent)

        with patch(
            "quorune.trigger_processing.schedule_delayed_trigger",
            side_effect=lambda h, **kw: h.next_delayed_trigger(**kw),
        ):
            delay_ref = execute_schedule_self_death_next_upkeep_return(
                host,
                intent.effect,
                actor="A",
                operation=OPERATION,
                reason="test",
            )
        self.assertEqual("delay:1", delay_ref)
        self.assertEqual(1, len(host.state.delayed_triggers))
        clock = host.state.delayed_triggers[0]
        self.assertTrue(clock.once)
        self.assertEqual("A", clock.controller)
        self.assertEqual({"player": "A", "step": "upkeep"}, clock.condition)
        self.assertEqual(DELAYED_LABEL, clock.label)

        # Simulate the delayed trigger firing on A's next upkeep (now inactive).
        clock.active = False
        delayed_effect = clock.stack_template["context"]["dynamic_effects"][0]
        self.assertTrue(is_delayed_self_death_next_upkeep_return_effect(delayed_effect))
        host.state.stack.append(
            SimpleNamespace(
                ref="stack:delayed",
                controller="A",
                kind="triggered_ability",
                context={
                    "currently_resolving": True,
                    "event": "step.begin",
                    "delayed_trigger_ref": clock.ref,
                    "dynamic_effects": clock.stack_template["context"]["dynamic_effects"],
                },
            )
        )
        _FakeZoneTransitionOwner.last_calls.clear()
        with patch("quorune.zone_transitions.ZoneTransitionOwner", _FakeZoneTransitionOwner):
            returned = execute_delayed_self_death_next_upkeep_return(
                host, delayed_effect, actor="A"
            )
        self.assertEqual((card.ref,), returned)
        self.assertEqual("battlefield", card.zone)
        self.assertEqual("B", card.controller)
        self.assertEqual(
            {card.object_id: "B"},
            _FakeZoneTransitionOwner.last_calls[0]["destination_controllers"],
        )
        self.assertEqual(
            {card.object_id: "A"},
            _FakeZoneTransitionOwner.last_calls[0]["putting_players"],
        )

    def test_decline_and_missing_arrival_schedule_nothing_soulbond_death_return(self) -> None:
        host, _card, _arrival, _item = self._stage_borrowed_creature_death()
        ctx = _choice_context(actor="A")
        effect = self_death_next_upkeep_return_effect(player="A")
        prep = prepare_self_death_next_upkeep_return(host, effect, ctx)
        continuation = SimpleNamespace(
            effect=prep.continuation_effect,
            stack_ref="stack:1",
            note="paired death",
            semantic_frame=SimpleNamespace(
                controller="A", semantic_program_id="fixture:self-death-upkeep-return"
            ),
        )
        declined = complete_self_death_next_upkeep_return(
            host, continuation, {"choice": "decline"}, ctx.query
        )
        self.assertEqual((), declined.intents)
        self.assertEqual([], host.state.delayed_triggers)

        # Token or already-exiled arrival produces automatic preparation.
        token_host = _FakeHost(cards=[], active_seats=["A", "B"])
        token_host.state.stack.append(_make_death_item(controller="A", arrivals=[]))
        auto = prepare_self_death_next_upkeep_return(token_host, effect, ctx)
        self.assertIsNone(getattr(auto, "choice", None))

    def test_stale_incarnation_and_departed_owner_do_not_return_soulbond_death_return(self) -> None:
        host, card, arrival, _item = self._stage_borrowed_creature_death(owner="B", controller="A")
        clock = host.next_delayed_trigger(
            controller="A",
            label=DELAYED_LABEL,
            event_kind="step.begin",
            condition={"player": "A", "step": "upkeep"},
            stack_template={
                "label": DELAYED_LABEL,
                "context": {
                    "dynamic_effects": [
                        {
                            "op": DELAYED_OPERATION,
                            "schema_version": VERSION,
                            "controller": "A",
                            "arrivals": [arrival.to_dict()],
                        }
                    ]
                },
            },
            source_object_id="obj:1",
            source_logical_object_id="obj:1@0",
            referred_object_ids=(card.object_id,),
            once=True,
        )
        clock.active = False
        delayed_effect = clock.stack_template["context"]["dynamic_effects"][0]
        host.state.stack.append(
            SimpleNamespace(
                ref="stack:delayed",
                controller="A",
                kind="triggered_ability",
                context={
                    "currently_resolving": True,
                    "event": "step.begin",
                    "delayed_trigger_ref": clock.ref,
                    "dynamic_effects": clock.stack_template["context"]["dynamic_effects"],
                },
            )
        )
        # Card left graveyard and returned under a new incarnation.
        card.zone = "exile"
        card.zone_change_counter += 1
        with patch("quorune.zone_transitions.ZoneTransitionOwner", _FakeZoneTransitionOwner):
            self.assertEqual(
                (), execute_delayed_self_death_next_upkeep_return(host, delayed_effect, actor="A")
            )
        # Card is back in graveyard with original counter, but owner departed.
        card.zone = "graveyard"
        card.zone_change_counter = arrival.zone_change_counter
        host.active_seats = ["A"]
        with patch("quorune.zone_transitions.ZoneTransitionOwner", _FakeZoneTransitionOwner):
            self.assertEqual(
                (), execute_delayed_self_death_next_upkeep_return(host, delayed_effect, actor="A")
            )

    def test_tampered_responses_and_payloads_reject_soulbond_death_return(self) -> None:
        host, card, arrival, _item = self._stage_borrowed_creature_death()
        effect = self_death_next_upkeep_return_effect(player="A")
        with self.assertRaises(SemanticChoiceError):
            prepare_self_death_next_upkeep_return(host, effect, _choice_context(actor="B"))

        prep = prepare_self_death_next_upkeep_return(host, effect, _choice_context(actor="A"))
        continuation = SimpleNamespace(
            effect=prep.continuation_effect,
            stack_ref="stack:1",
            note="paired death",
            semantic_frame=SimpleNamespace(
                controller="A", semantic_program_id="fixture:self-death-upkeep-return"
            ),
        )
        for bad_response in (
            {"choice": "return", "_arrivals_fingerprint": "0" * 64},
            {"choice": "invalid"},
            {"choice": "return", "unexpected": True},
        ):
            with self.assertRaises(SemanticChoiceError):
                complete_self_death_next_upkeep_return(
                    host, continuation, bad_response, _choice_context(actor="A").query
                )

        # Fingerprint drift fails closed when the card leaves graveyard before completion.
        card.zone = "exile"
        with self.assertRaises(SemanticChoiceError):
            complete_self_death_next_upkeep_return(
                host, continuation, {"choice": "return"}, _choice_context(actor="A").query
            )

        bad_domain = {
            "op": OPERATION,
            "schema_version": VERSION,
            "stack_ref": "stack:1",
            "spec": SelfDeathNextUpkeepReturnSpec().to_dict(),
            "choice": "decline",
            "arrivals": [arrival.to_dict()],
            "arrivals_fingerprint": arrivals_fingerprint((arrival,)),
        }
        with self.assertRaises(GameRuleError):
            execute_schedule_self_death_next_upkeep_return(
                host, bad_domain, actor="A", operation=OPERATION, reason="test"
            )
        with self.assertRaises(ValueError):
            validate_delayed_self_death_next_upkeep_return_effect(
                {
                    "op": DELAYED_OPERATION,
                    "schema_version": True,
                    "controller": "A",
                    "arrivals": [arrival.to_dict()],
                }
            )


class SelfDeathNextUpkeepReturnReplayTests(InheritedNativeFixture, unittest.TestCase):
    def test_replay_roundtrip_soulbond_death_return(self) -> None:
        game = self.session(80507001)
        dead_card = self.add(game.engine, "Isamaru, Hound of Konda", seat="A", zone="battlefield", ref="sb-dead-card")
        ZoneTransitionOwner(game.engine).move_card(dead_card.object_id, "graveyard", reason="test_death")
        self.checkpoint(game)

        arrival = DeathBattlefieldArrival(
            dead_card.object_id,
            dead_card.ref,
            dead_card.zone_change_counter,
            dead_card.owner,
        )
        self.assertEqual(
            {"player": "A", "step": "upkeep"},
            upkeep_return_condition("A"),
        )
        self.assertTrue(arrivals_fingerprint((arrival,)))

        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)


if __name__ == "__main__":
    unittest.main()
