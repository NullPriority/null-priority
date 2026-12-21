"""Semantic choice handlers for Tahngarth, First Mate (C19)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.tahngarth_first_mate import (
    TAHNGARTH_CAPABILITY,
    TAHNGARTH_HANDOFF_HANDLER_ID,
    TAHNGARTH_HANDOFF_OPTIONS,
    TAHNGARTH_NAME,
    TAHNGARTH_OP,
    TAHNGARTH_OPTION_DECLINE,
    TAHNGARTH_OPTION_GIVE,
    TAHNGARTH_RECIPIENT_HANDLER_ID,
    TAHNGARTH_RECIPIENT_OP,
    TahngarthFirstMateIntent,
    opponent_attacked_players_and_planeswalkers,
    tahngarth_intervening_if_holds,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _optional_int(raw: Any) -> int | None:
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return None


def _extract_choice_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response.strip()
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "selected", "ref", "target"):
            val = response.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
            if isinstance(val, (list, tuple)) and len(val) == 1 and isinstance(val[0], str):
                return val[0].strip()
    val = getattr(response, "value", None)
    if isinstance(val, str) and val.strip():
        return val.strip()
    values = getattr(response, "values", None)
    if isinstance(values, Mapping):
        inner = values.get(field_name)
        if isinstance(inner, str) and inner.strip():
            return inner.strip()
    raise SemanticChoiceError(f"Missing scalar choice value for field {field_name!r}.")


def _active_seats(host_or_query: Any) -> set[str]:
    active = getattr(host_or_query, "active_seats", None)
    if active is not None:
        return set(active)
    state = getattr(host_or_query, "state", None)
    if state is None:
        return set()
    eliminated = set(getattr(state, "eliminated_players", ()) or ())
    players = getattr(state, "players", {}) or {}
    return {
        seat
        for seat, pstate in players.items()
        if seat not in eliminated and getattr(pstate, "in_game", True)
    }


def _common_fields(effect: Mapping[str, Any], item: Any) -> dict[str, Any]:
    ctx = getattr(item, "context", None) or {}
    return {
        "controller": str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        ),
        "attacking_opponent": str(
            effect.get("attacking_opponent") or ctx.get("player") or ""
        ),
        "source_object_id": str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ctx.get("source_object_id")
            or ""
        ),
        "source_ref": str(effect.get("source_ref") or ctx.get("source") or ""),
        "source_logical_object_id": str(
            effect.get("source_logical_object_id")
            or ctx.get("source_logical_object_id")
            or ""
        ),
        "stack_ref": str(effect.get("stack_ref") or getattr(item, "ref", "") or ""),
        **({"recipients": effect["recipients"]} if "recipients" in effect else {}),
        "turn_sequence": _optional_int(effect.get("turn_sequence")),
    }


def _recipients(host_or_query, fields):
    # Immutable choice snapshots retain the live public recipients sealed by the binder.
    if not hasattr(host_or_query, "state"):
        return fields["recipients"]
    return opponent_attacked_players_and_planeswalkers(host_or_query, fields["attacking_opponent"])


def _choice_inputs(host_or_query, item, effect):
    if effect is not None:
        return host_or_query, item, effect
    instruction, context = host_or_query, item
    if (instruction.get("controller") != context.actor or context.actor != context.stack_controller
            or instruction.get("stack_ref") != context.stack_ref):
        raise SemanticChoiceError("Combat handoff lost its resolving controller")
    return context.query, context, instruction


def _answer_inputs(host_or_query, item, continuation_effect, response, actor):
    if response is not None:
        return host_or_query, item, continuation_effect, response, actor
    saved = host_or_query
    if saved.stack_ref != saved.effect.get("stack_ref"):
        raise SemanticChoiceError("Combat handoff lost its stack identity")
    return continuation_effect, saved, saved.effect, item, saved.semantic_frame.controller


@dataclass(frozen=True)
class TahngarthFirstMateHandoffChoiceHandler:
    """Ask the trigger controller whether to give control of Tahngarth to the
    attacking opponent until end of combat (CR 603.4, CR 508.4, CR 800.4a)."""

    handler_id: str = TAHNGARTH_HANDOFF_HANDLER_ID
    operation: str = TAHNGARTH_OP
    capability: str = TAHNGARTH_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "508.3",
        "508.4",
        "511.2",
        "603.4",
        "613.1b",
        "800.4a",
    )
    capability_dependencies: tuple[str, ...] = (TAHNGARTH_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any] | None = None,
    ) -> SemanticChoicePreparation:
        host_or_query, item, effect = _choice_inputs(host_or_query, item, effect)
        fields = _common_fields(effect, item)
        controller = fields["controller"]
        attacking_opponent = fields["attacking_opponent"]
        active = _active_seats(host_or_query)

        if attacking_opponent not in active:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({"op": TAHNGARTH_OP, **fields}),
                preparation_intents=(
                    TahngarthFirstMateIntent(
                        actor=controller,
                        source_ref=fields["source_ref"],
                        source_object_id=fields["source_object_id"],
                        source_logical_object_id=fields["source_logical_object_id"],
                        attacking_opponent=attacking_opponent,
                        stack_ref=fields["stack_ref"],
                        give_control=False,
                        turn_sequence=fields["turn_sequence"],
                    ),
                ),
                auto_continue=AutoContinue(reason="tahngarth_attacking_opponent_left_game"),
            )

        if not tahngarth_intervening_if_holds(
            host_or_query,
            source_object_id=fields["source_object_id"],
            source_ref=fields["source_ref"],
            expected_logical_object_id=fields["source_logical_object_id"],
        ):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({"op": TAHNGARTH_OP, **fields}),
                preparation_intents=(
                    TahngarthFirstMateIntent(
                        actor=controller,
                        source_ref=fields["source_ref"],
                        source_object_id=fields["source_object_id"],
                        source_logical_object_id=fields["source_logical_object_id"],
                        attacking_opponent=attacking_opponent,
                        stack_ref=fields["stack_ref"],
                        give_control=False,
                        turn_sequence=fields["turn_sequence"],
                    ),
                ),
                auto_continue=AutoContinue(reason="tahngarth_intervening_if_false"),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{TAHNGARTH_NAME}: Have {attacking_opponent} gain control of "
                f"{TAHNGARTH_NAME} until end of combat?"
            ),
            choice=ScalarChoice(
                field_name="handoff_action",
                legal_values=TAHNGARTH_HANDOFF_OPTIONS,
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": TAHNGARTH_NAME,
                    "controller": controller,
                    "attacking_opponent": attacking_opponent,
                    "source_ref": fields["source_ref"],
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap({"op": TAHNGARTH_OP, **fields}),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any = None,
        *,
        actor: str | None = None,
    ) -> SemanticChoiceCompletion:
        host_or_query, item, continuation_effect, response, actor = _answer_inputs(
            host_or_query, item, continuation_effect, response, actor,
        )
        fields = _common_fields(continuation_effect, item)
        controller = fields["controller"]
        if actor is not None and controller and actor != controller:
            raise SemanticChoiceError(
                f"Only {controller!r} may choose for {TAHNGARTH_NAME}."
            )
        action = _extract_choice_value(response, "handoff_action").lower()
        if action not in TAHNGARTH_HANDOFF_OPTIONS:
            raise SemanticChoiceError(
                f"Invalid action {action!r} for {TAHNGARTH_NAME}; "
                f"expected one of {TAHNGARTH_HANDOFF_OPTIONS}."
            )
        if action == TAHNGARTH_OPTION_DECLINE:
            return SemanticChoiceCompletion(
                intents=(
                    TahngarthFirstMateIntent(
                        actor=controller,
                        source_ref=fields["source_ref"],
                        source_object_id=fields["source_object_id"],
                        source_logical_object_id=fields["source_logical_object_id"],
                        attacking_opponent=fields["attacking_opponent"],
                        stack_ref=fields["stack_ref"],
                        give_control=False,
                        turn_sequence=fields["turn_sequence"],
                    ),
                ),
                prepend_effects=(),
            )

        recipients = _recipients(host_or_query, fields)
        if len(recipients) == 0:
            # 2019-08-23 ruling: still gives control until end of combat, not attacking.
            return SemanticChoiceCompletion(
                intents=(
                    TahngarthFirstMateIntent(
                        actor=controller,
                        source_ref=fields["source_ref"],
                        source_object_id=fields["source_object_id"],
                        source_logical_object_id=fields["source_logical_object_id"],
                        attacking_opponent=fields["attacking_opponent"],
                        stack_ref=fields["stack_ref"],
                        give_control=True,
                        chosen_recipient="",
                        chosen_recipient_logical_id=None,
                        turn_sequence=fields["turn_sequence"],
                    ),
                ),
                prepend_effects=(),
            )
        if len(recipients) == 1:
            only = recipients[0]
            return SemanticChoiceCompletion(
                intents=(
                    TahngarthFirstMateIntent(
                        actor=controller,
                        source_ref=fields["source_ref"],
                        source_object_id=fields["source_object_id"],
                        source_logical_object_id=fields["source_logical_object_id"],
                        attacking_opponent=fields["attacking_opponent"],
                        stack_ref=fields["stack_ref"],
                        give_control=True,
                        chosen_recipient=str(only["target"]),
                        chosen_recipient_logical_id=only["logical_object_id"],
                        turn_sequence=fields["turn_sequence"],
                    ),
                ),
                prepend_effects=(),
            )
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(
                FrozenMap(
                    {
                        "op": TAHNGARTH_RECIPIENT_OP,
                        **fields,
                    }
                ),
            ),
        )


@dataclass(frozen=True)
class TahngarthFirstMateRecipientChoiceHandler:
    """Choose which player or planeswalker the attacking opponent is attacking
    when there are two or more legal options."""

    handler_id: str = TAHNGARTH_RECIPIENT_HANDLER_ID
    operation: str = TAHNGARTH_RECIPIENT_OP
    capability: str = TAHNGARTH_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "508.4",
        "511.2",
        "603.4",
        "613.1b",
    )
    capability_dependencies: tuple[str, ...] = (TAHNGARTH_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any] | None = None,
    ) -> SemanticChoicePreparation:
        host_or_query, item, effect = _choice_inputs(host_or_query, item, effect)
        fields = _common_fields(effect, item)
        controller = fields["controller"]
        recipients = _recipients(host_or_query, fields)
        if not recipients:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({"op": TAHNGARTH_RECIPIENT_OP, **fields}),
                preparation_intents=(
                    TahngarthFirstMateIntent(
                        actor=controller,
                        source_ref=fields["source_ref"],
                        source_object_id=fields["source_object_id"],
                        source_logical_object_id=fields["source_logical_object_id"],
                        attacking_opponent=fields["attacking_opponent"],
                        stack_ref=fields["stack_ref"],
                        give_control=True,
                        chosen_recipient="",
                        chosen_recipient_logical_id=None,
                        turn_sequence=fields["turn_sequence"],
                    ),
                ),
                auto_continue=AutoContinue(reason="tahngarth_no_legal_attack_recipients"),
            )
        if len(recipients) == 1:
            only = recipients[0]
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({"op": TAHNGARTH_RECIPIENT_OP, **fields}),
                preparation_intents=(
                    TahngarthFirstMateIntent(
                        actor=controller,
                        source_ref=fields["source_ref"],
                        source_object_id=fields["source_object_id"],
                        source_logical_object_id=fields["source_logical_object_id"],
                        attacking_opponent=fields["attacking_opponent"],
                        stack_ref=fields["stack_ref"],
                        give_control=True,
                        chosen_recipient=str(only["target"]),
                        chosen_recipient_logical_id=only["logical_object_id"],
                        turn_sequence=fields["turn_sequence"],
                    ),
                ),
                auto_continue=AutoContinue(reason="tahngarth_single_legal_attack_recipient"),
            )

        legal_targets = tuple(str(r["target"]) for r in recipients)
        request = SemanticChoiceRequest(
            prompt=(
                f"{TAHNGARTH_NAME}: Choose a player or planeswalker "
                f"{fields['attacking_opponent']} is attacking."
            ),
            choice=ScalarChoice(
                field_name="attack_recipient",
                legal_values=legal_targets,
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": TAHNGARTH_NAME,
                    "controller": controller,
                    "attacking_opponent": fields["attacking_opponent"],
                    "source_ref": fields["source_ref"],
                    "legal_recipients": list(legal_targets),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap({"op": TAHNGARTH_RECIPIENT_OP, **fields}),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any = None,
        *,
        actor: str | None = None,
    ) -> SemanticChoiceCompletion:
        host_or_query, item, continuation_effect, response, actor = _answer_inputs(
            host_or_query, item, continuation_effect, response, actor,
        )
        fields = _common_fields(continuation_effect, item)
        controller = fields["controller"]
        if actor is not None and controller and actor != controller:
            raise SemanticChoiceError(
                f"Only {controller!r} may choose an attack recipient for {TAHNGARTH_NAME}."
            )
        chosen_target = _extract_choice_value(response, "attack_recipient")
        recipients = _recipients(host_or_query, fields)
        match = next(
            (r for r in recipients if str(r["target"]) == chosen_target),
            None,
        )
        if match is None:
            raise SemanticChoiceError(
                f"Invalid attack recipient {chosen_target!r} for {TAHNGARTH_NAME}; "
                f"legal recipients are {tuple(str(r['target']) for r in recipients)}."
            )
        return SemanticChoiceCompletion(
            intents=(
                TahngarthFirstMateIntent(
                    actor=controller,
                    source_ref=fields["source_ref"],
                    source_object_id=fields["source_object_id"],
                    source_logical_object_id=fields["source_logical_object_id"],
                    attacking_opponent=fields["attacking_opponent"],
                    stack_ref=fields["stack_ref"],
                    give_control=True,
                    chosen_recipient=str(match["target"]),
                    chosen_recipient_logical_id=match["logical_object_id"],
                    turn_sequence=fields["turn_sequence"],
                ),
            ),
            prepend_effects=(),
        )


TAHNGARTH_FIRST_MATE_CHOICE_HANDLERS = (
    TahngarthFirstMateHandoffChoiceHandler(),
    TahngarthFirstMateRecipientChoiceHandler(),
)

__all__ = [
    "TAHNGARTH_FIRST_MATE_CHOICE_HANDLERS",
    "TahngarthFirstMateHandoffChoiceHandler",
    "TahngarthFirstMateRecipientChoiceHandler",
]
