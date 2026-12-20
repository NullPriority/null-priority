"""Consolidated P2 Stage B choices module: modal_spells_05_choices.

Bundles: p2_b4_36_choices, p2_b6_28_choices, p2_b7_42_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.modal_spells_02_runtime import (
    MOONLIGHT_BARGAIN_HANDLER_ID,
    MOONLIGHT_BARGAIN_LIFE_COST,
    MOONLIGHT_BARGAIN_LOOK_COUNT,
    MOONLIGHT_BARGAIN_NAME,
    MOONLIGHT_BARGAIN_OP,
    MYTH_UNBOUND_DRAW_HANDLER_ID,
    MYTH_UNBOUND_DRAW_OP,
    MYTH_UNBOUND_NAME,
    MoonlightBargainIntent,
    MythUnboundDrawIntent,
    player_life,
    top_library_refs,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.modal_spells_glorfindel_gorbag_runtime import (
    GLORFINDEL_CAPABILITY,
    GLORFINDEL_HANDLER_ID,
    GLORFINDEL_MODES,
    GLORFINDEL_NAME,
    GLORFINDEL_OP,
    GORBAG_CAPABILITY,
    GORBAG_HANDLER_ID,
    GORBAG_MODE_HANDLER_ID,
    GORBAG_MODE_OP,
    GORBAG_MODES,
    GORBAG_NAME,
    GORBAG_OP,
    GORBAG_OPTION_DECLINE,
    GORBAG_OPTION_SACRIFICE,
    GORBAG_SACRIFICE_OPTIONS,
    GlorfindelDauntlessRescuerIntent,
    GorbagOfMinasMorgulIntent,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
    _is_goblin_or_orc,
    _resolve_trigger_subject,
)
from ..semantic_runtime.modal_spells_dimir_drown_runtime import (
    DIMIR_CHARM_CAPABILITY,
    DIMIR_CHARM_HANDLER_ID,
    DIMIR_CHARM_LOOK_COUNT,
    DIMIR_CHARM_MODE_COUNTER,
    DIMIR_CHARM_MODE_DESTROY,
    DIMIR_CHARM_MODE_LOOK,
    DIMIR_CHARM_NAME,
    DIMIR_CHARM_OP,
    DROWN_IN_FILTH_CAPABILITY,
    DROWN_IN_FILTH_HANDLER_ID,
    DROWN_IN_FILTH_OP,
    DimirCharmCounterSorceryIntent,
    DimirCharmDestroyIntent,
    DimirCharmLookIntent,
    DrownInFilthIntent,
    _resolve_dimir_charm_mode,
    _resolve_target_player,
    _resolve_target_ref,
    _top_library_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# === p2_b4_36_choices ===
# ---------------------------------------------------------------------------
# 1. Moonlight Bargain
# ---------------------------------------------------------------------------

def _bargain_state(
    effect: Mapping[str, Any],
    query: Any,
) -> tuple[str, str, tuple[str, ...], int, tuple[str, ...], tuple[str, ...]]:
    actor = effect.get("_actor") or effect.get("player")
    if type(actor) is not str or not actor:
        raise SemanticChoiceError(f"{MOONLIGHT_BARGAIN_NAME} requires a valid controller")
    source_ref = effect.get("_source_ref") or effect.get("_stack_ref") or "moonlight_bargain"
    raw_looked = effect.get("_looked_refs")
    if raw_looked is None:
        looked = top_library_refs(query, actor, MOONLIGHT_BARGAIN_LOOK_COUNT)
    elif isinstance(raw_looked, (list, tuple)):
        looked = tuple(str(r) for r in raw_looked if isinstance(r, str) and r)
    else:
        raise SemanticChoiceError(f"{MOONLIGHT_BARGAIN_NAME} continuation _looked_refs is malformed")
    index = effect.get("_index", 0)
    if type(index) is not int or index < 0:
        raise SemanticChoiceError(f"{MOONLIGHT_BARGAIN_NAME} continuation _index is malformed")
    raw_pay = effect.get("_pay_refs", ())
    raw_gy = effect.get("_graveyard_refs", ())
    if not isinstance(raw_pay, (list, tuple)) or not isinstance(raw_gy, (list, tuple)):
        raise SemanticChoiceError(f"{MOONLIGHT_BARGAIN_NAME} continuation card lists are malformed")
    return (
        actor,
        str(source_ref),
        looked,
        index,
        tuple(str(r) for r in raw_pay),
        tuple(str(r) for r in raw_gy),
    )


@dataclass(frozen=True, slots=True)
class MoonlightBargainChoiceHandler:
    operation: str = MOONLIGHT_BARGAIN_OP
    handler_id: str = MOONLIGHT_BARGAIN_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("119.4", "608.2", "701.18")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "p2_b4_36_version",
        "player",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_looked_refs",
        "_index",
        "_pay_refs",
        "_graveyard_refs",
    )
    private_data: tuple[str, ...] = ("_looked_refs",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "current_card_ref",
        "remaining_count",
        "remaining_life",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("MoonlightBargainIntent",)
    replay_fixture: str = "moonlight_bargain"
    test_modules: tuple[str, ...] = ()

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_36_version") != 1:
            raise SemanticChoiceError(f"{MOONLIGHT_BARGAIN_NAME} requires p2_b4_36_version == 1")
        actor, source_ref, looked, index, pay_refs, gy_refs = _bargain_state(
            effect,
            context.query,
        )
        current_life = player_life(context.query, actor)
        while index < len(looked):
            remaining_life = current_life - (MOONLIGHT_BARGAIN_LIFE_COST * len(pay_refs))
            current_ref = looked[index]
            if remaining_life < MOONLIGHT_BARGAIN_LIFE_COST:
                # CR 119.4: cannot pay 2 life; must put into graveyard.
                gy_refs = gy_refs + (current_ref,)
                index += 1
                continue
            cont = dict(effect)
            cont["_actor"] = actor
            cont["_source_ref"] = source_ref
            cont["_looked_refs"] = looked
            cont["_index"] = index
            cont["_pay_refs"] = pay_refs
            cont["_graveyard_refs"] = gy_refs
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{MOONLIGHT_BARGAIN_NAME}: Pay {MOONLIGHT_BARGAIN_LIFE_COST} life "
                        f"to put this card into your hand, or put it into your graveyard."
                    ),
                    choice=ScalarChoice(
                        field_name="decision",
                        legal_values=("pay_life", "graveyard"),
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": MOONLIGHT_BARGAIN_NAME,
                            "source_ref": source_ref,
                            "current_card_ref": current_ref,
                            "remaining_count": len(looked) - index,
                            "remaining_life": remaining_life,
                        }
                    ),
                ),
                continuation_effect=FrozenMap(cont),
            )

        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            auto_continue=AutoContinue(
                reason=(
                    f"{MOONLIGHT_BARGAIN_NAME}: all looked-at cards decided "
                    f"(pay={len(pay_refs)}, graveyard={len(gy_refs)})."
                ),
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect if hasattr(continuation, "effect") else continuation
        actor, source_ref, looked, index, pay_refs, gy_refs = _bargain_state(effect, query)
        if index >= len(looked):
            return SemanticChoiceCompletion(
                intents=(
                    MoonlightBargainIntent(
                        actor=actor,
                        source_ref=source_ref,
                        pay_refs=pay_refs,
                        graveyard_refs=gy_refs,
                    ),
                ),
                prepend_effects=(),
            )

        decision = response.get("decision")
        if decision not in ("pay_life", "graveyard"):
            raise SemanticChoiceError(
                f"{MOONLIGHT_BARGAIN_NAME}: decision must be 'pay_life' or 'graveyard'"
            )
        current_ref = looked[index]
        current_life = player_life(query, actor)
        remaining_life = current_life - (MOONLIGHT_BARGAIN_LIFE_COST * len(pay_refs))
        if decision == "pay_life":
            if remaining_life < MOONLIGHT_BARGAIN_LIFE_COST:
                raise SemanticChoiceError(
                    f"{MOONLIGHT_BARGAIN_NAME}: insufficient life to pay {MOONLIGHT_BARGAIN_LIFE_COST}"
                )
            pay_refs = pay_refs + (current_ref,)
        else:
            gy_refs = gy_refs + (current_ref,)
        index += 1

        # Auto-advance any trailing cards that can no longer be paid for.
        while index < len(looked):
            rem = current_life - (MOONLIGHT_BARGAIN_LIFE_COST * len(pay_refs))
            if rem < MOONLIGHT_BARGAIN_LIFE_COST:
                gy_refs = gy_refs + (looked[index],)
                index += 1
            else:
                break

        if index < len(looked):
            next_effect = dict(effect)
            next_effect["_actor"] = actor
            next_effect["_source_ref"] = source_ref
            next_effect["_looked_refs"] = looked
            next_effect["_index"] = index
            next_effect["_pay_refs"] = pay_refs
            next_effect["_graveyard_refs"] = gy_refs
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(FrozenMap(next_effect),),
            )

        return SemanticChoiceCompletion(
            intents=(
                MoonlightBargainIntent(
                    actor=actor,
                    source_ref=source_ref,
                    pay_refs=pay_refs,
                    graveyard_refs=gy_refs,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Myth Unbound (command-zone draw trigger)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MythUnboundDrawChoiceHandler:
    operation: str = MYTH_UNBOUND_DRAW_OP
    handler_id: str = MYTH_UNBOUND_DRAW_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.2", "603.6c", "903.9")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "p2_b4_36_version",
        "player",
        "_actor",
        "_source_ref",
        "_commander_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("MythUnboundDrawIntent",)
    replay_fixture: str = "myth_unbound_draw"
    test_modules: tuple[str, ...] = ()

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        del context
        if effect.get("p2_b4_36_version") != 1:
            raise SemanticChoiceError(f"{MYTH_UNBOUND_NAME} requires p2_b4_36_version == 1")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            auto_continue=AutoContinue(
                reason=f"{MYTH_UNBOUND_NAME}: draw a card when commander enters command zone.",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del response, query
        effect = continuation.effect if hasattr(continuation, "effect") else continuation
        actor = effect.get("_actor") or effect.get("player")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError(f"{MYTH_UNBOUND_NAME} requires a valid controller")
        source_ref = str(effect.get("_source_ref") or "myth_unbound")
        commander_ref = str(effect.get("_commander_ref") or "")
        return SemanticChoiceCompletion(
            intents=(
                MythUnboundDrawIntent(
                    actor=actor,
                    source_ref=source_ref,
                    commander_ref=commander_ref,
                    count=1,
                ),
            ),
            prepend_effects=(),
        )


P2_B4_36_CHOICE_HANDLERS: tuple[Any, ...] = (
    MoonlightBargainChoiceHandler(),
    MythUnboundDrawChoiceHandler(),
)


# === p2_b6_28_choices ===
def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "option", "mode", "action"):
            if key in response:
                val = response[key]
                if isinstance(val, str):
                    return val
    raise SemanticChoiceError(
        f"Unsupported scalar response for {field_name}: {type(response).__name__}"
    )


@dataclass(frozen=True)
class GlorfindelDauntlessRescuerChoiceHandler:
    handler_id: str = GLORFINDEL_HANDLER_ID
    operation: str = GLORFINDEL_OP
    capability: str = GLORFINDEL_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 509.1b",
        "CR 509.1c",
        "CR 603.2",
        "CR 613.4c",
        "CR 700.2",
        "CR 701.18",
    )
    capability_dependencies: tuple[str, ...] = (GLORFINDEL_CAPABILITY,)

    def prepare(
        self,
        host: Any,
        item: Any,
        effect: Mapping[str, Any],
        *,
        instruction_pointer: int = 0,
    ) -> SemanticChoicePreparation:
        actor = str(effect.get("player") or getattr(item, "controller", ""))
        source_ref = str(effect.get("source_ref") or "")
        stack_ref = str(effect.get("stack_ref") or getattr(item, "ref", ""))
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host))

        if not source_ref and getattr(item, "source_object_id", None):
            source_card = _card_by_object_id_or_ref(host, str(item.source_object_id))
            if source_card is not None:
                source_ref = str(getattr(source_card, "ref", ""))

        continuation = FrozenMap(
            {
                "op": GLORFINDEL_OP,
                "player": actor,
                "source_ref": source_ref,
                "stack_ref": stack_ref,
                "turn_sequence": turn_seq,
                "instruction_pointer": instruction_pointer,
            }
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{GLORFINDEL_NAME}: Choose one — Glorfindel must be blocked this turn "
                f"if able, or can't be blocked by more than one creature each combat this turn. "
                f"(Glorfindel gets +1/+1 until end of turn.)"
            ),
            choice=ScalarChoice(
                field_name="mode",
                legal_values=GLORFINDEL_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": GLORFINDEL_NAME,
                    "source_ref": source_ref,
                    "stack_ref": stack_ref,
                    "turn_sequence": turn_seq,
                    "modes": GLORFINDEL_MODES,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=continuation,
        )

    def complete(
        self,
        host: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        mode = _extract_scalar(response, "mode")
        if mode not in GLORFINDEL_MODES:
            raise SemanticChoiceError(
                f"Invalid mode {mode!r} for {GLORFINDEL_NAME}; expected one of {GLORFINDEL_MODES}"
            )
        actor = str(continuation_effect.get("player") or getattr(item, "controller", ""))
        source_ref = str(continuation_effect.get("source_ref") or "")
        stack_ref = str(continuation_effect.get("stack_ref") or getattr(item, "ref", ""))
        turn_seq = int(continuation_effect.get("turn_sequence") or _current_turn_sequence(host))
        ip = int(continuation_effect.get("instruction_pointer") or 0)

        intent = GlorfindelDauntlessRescuerIntent(
            actor=actor,
            source_ref=source_ref,
            stack_ref=stack_ref,
            mode=mode,
            turn_sequence=turn_seq,
            instruction_pointer=ip,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


@dataclass(frozen=True)
class GorbagOfMinasMorgulChoiceHandler:
    handler_id: str = GORBAG_HANDLER_ID
    operation: str = GORBAG_OP
    capability: str = GORBAG_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 603.2",
        "CR 603.12",
        "CR 701.17",
    )
    capability_dependencies: tuple[str, ...] = (GORBAG_CAPABILITY,)

    def prepare(
        self,
        host: Any,
        item: Any,
        effect: Mapping[str, Any],
        *,
        instruction_pointer: int = 0,
    ) -> SemanticChoicePreparation:
        actor = str(effect.get("player") or getattr(item, "controller", ""))
        source_ref = str(effect.get("source_ref") or "")
        stack_ref = str(effect.get("stack_ref") or getattr(item, "ref", ""))
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host))

        subject = _resolve_trigger_subject(host, item, effect)
        subject_ref = str(getattr(subject, "ref", "")) if subject is not None else str(effect.get("subject_ref") or "")

        eligible = (
            subject is not None
            and getattr(subject, "zone", None) == "battlefield"
            and getattr(subject, "controller", None) == actor
            and _is_goblin_or_orc(host, subject)
        )
        if not eligible:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_eligible_goblin_or_orc_to_sacrifice"),
                continuation_effect=FrozenMap({}),
            )

        subject_name = str(getattr(subject, "printed_name", subject_ref))
        continuation = FrozenMap(
            {
                "op": GORBAG_OP,
                "player": actor,
                "source_ref": source_ref,
                "stack_ref": stack_ref,
                "subject_ref": subject_ref,
                "turn_sequence": turn_seq,
                "instruction_pointer": instruction_pointer,
            }
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{GORBAG_NAME}: You may sacrifice {subject_name}. "
                f"When you do, choose to draw a card or create a Treasure token."
            ),
            choice=ScalarChoice(
                field_name="action",
                legal_values=GORBAG_SACRIFICE_OPTIONS,
            ),
            public_context=FrozenMap(
                {
                    "card_name": GORBAG_NAME,
                    "source_ref": source_ref,
                    "stack_ref": stack_ref,
                    "subject_ref": subject_ref,
                    "subject_name": subject_name,
                    "turn_sequence": turn_seq,
                    "options": GORBAG_SACRIFICE_OPTIONS,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=continuation,
        )

    def complete(
        self,
        host: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        action = _extract_scalar(response, "action")
        if action not in GORBAG_SACRIFICE_OPTIONS:
            raise SemanticChoiceError(
                f"Invalid action {action!r} for {GORBAG_NAME}; expected one of {GORBAG_SACRIFICE_OPTIONS}"
            )
        actor = str(continuation_effect.get("player") or getattr(item, "controller", ""))
        source_ref = str(continuation_effect.get("source_ref") or "")
        stack_ref = str(continuation_effect.get("stack_ref") or getattr(item, "ref", ""))
        subject_ref = str(continuation_effect.get("subject_ref") or "")
        turn_seq = int(continuation_effect.get("turn_sequence") or _current_turn_sequence(host))
        ip = int(continuation_effect.get("instruction_pointer") or 0)

        if action == GORBAG_OPTION_DECLINE:
            intent = GorbagOfMinasMorgulIntent(
                actor=actor,
                source_ref=source_ref,
                stack_ref=stack_ref,
                subject_ref=subject_ref,
                action=GORBAG_OPTION_DECLINE,
                mode="",
                turn_sequence=turn_seq,
                instruction_pointer=ip,
            )
            return SemanticChoiceCompletion(
                intents=(intent,),
                prepend_effects=(),
            )

        mode_effect = FrozenMap(
            {
                "op": GORBAG_MODE_OP,
                "player": actor,
                "source_ref": source_ref,
                "stack_ref": stack_ref,
                "subject_ref": subject_ref,
                "turn_sequence": turn_seq,
                "instruction_pointer": ip,
            }
        )
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(mode_effect,),
        )


@dataclass(frozen=True)
class GorbagModeChoiceHandler:
    handler_id: str = GORBAG_MODE_HANDLER_ID
    operation: str = GORBAG_MODE_OP
    capability: str = GORBAG_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 111.10a",
        "CR 603.12",
        "CR 700.2",
    )
    capability_dependencies: tuple[str, ...] = (GORBAG_CAPABILITY,)

    def prepare(
        self,
        host: Any,
        item: Any,
        effect: Mapping[str, Any],
        *,
        instruction_pointer: int = 0,
    ) -> SemanticChoicePreparation:
        actor = str(effect.get("player") or getattr(item, "controller", ""))
        source_ref = str(effect.get("source_ref") or "")
        stack_ref = str(effect.get("stack_ref") or getattr(item, "ref", ""))
        subject_ref = str(effect.get("subject_ref") or "")
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host))

        continuation = FrozenMap(
            {
                "op": GORBAG_MODE_OP,
                "player": actor,
                "source_ref": source_ref,
                "stack_ref": stack_ref,
                "subject_ref": subject_ref,
                "turn_sequence": turn_seq,
                "instruction_pointer": int(effect.get("instruction_pointer") or instruction_pointer),
            }
        )
        request = SemanticChoiceRequest(
            prompt=f"{GORBAG_NAME}: Choose one — Draw a card, or create a Treasure token.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=GORBAG_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": GORBAG_NAME,
                    "source_ref": source_ref,
                    "stack_ref": stack_ref,
                    "subject_ref": subject_ref,
                    "turn_sequence": turn_seq,
                    "modes": GORBAG_MODES,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=continuation,
        )

    def complete(
        self,
        host: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        mode = _extract_scalar(response, "mode")
        if mode not in GORBAG_MODES:
            raise SemanticChoiceError(
                f"Invalid mode {mode!r} for {GORBAG_NAME}; expected one of {GORBAG_MODES}"
            )
        actor = str(continuation_effect.get("player") or getattr(item, "controller", ""))
        source_ref = str(continuation_effect.get("source_ref") or "")
        stack_ref = str(continuation_effect.get("stack_ref") or getattr(item, "ref", ""))
        subject_ref = str(continuation_effect.get("subject_ref") or "")
        turn_seq = int(continuation_effect.get("turn_sequence") or _current_turn_sequence(host))
        ip = int(continuation_effect.get("instruction_pointer") or 0)

        intent = GorbagOfMinasMorgulIntent(
            actor=actor,
            source_ref=source_ref,
            stack_ref=stack_ref,
            subject_ref=subject_ref,
            action=GORBAG_OPTION_SACRIFICE,
            mode=mode,
            turn_sequence=turn_seq,
            instruction_pointer=ip,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B6_28_CHOICE_HANDLERS = (
    GlorfindelDauntlessRescuerChoiceHandler(),
    GorbagOfMinasMorgulChoiceHandler(),
    GorbagModeChoiceHandler(),
)


# === p2_b7_42_choices ===
def _extract_single_ref(response: Any, field_name: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response.strip()
    if isinstance(response, (list, tuple)):
        if len(response) != 1 or not isinstance(response[0], str):
            raise SemanticChoiceError(
                f"Expected a single string ref for '{field_name}', got {response!r}"
            )
        return response[0].strip()
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "value", "choice"):
            if key in response:
                return _extract_single_ref(response.get(key), field_name)
    raise SemanticChoiceError(
        f"Expected ref response for '{field_name}', got {type(response).__name__}"
    )


class DimirCharmChoiceHandler:
    handler_id: str = DIMIR_CHARM_HANDLER_ID
    operation: str = DIMIR_CHARM_OP
    capability: str = DIMIR_CHARM_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 401.3",
        "CR 608.2",
        "CR 700.2",
        "CR 701.5a",
        "CR 701.6a",
        "CR 701.8a",
    )
    capability_dependencies: tuple[str, ...] = (DIMIR_CHARM_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        mode = _resolve_dimir_charm_mode(effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["mode"] = mode

        if mode == DIMIR_CHARM_MODE_COUNTER:
            cont["target_ref"] = _resolve_target_ref(effect, item)
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="resolve_dimir_charm_counter_sorcery"),
                continuation_effect=FrozenMap(cont),
            )

        if mode == DIMIR_CHARM_MODE_DESTROY:
            cont["target_ref"] = _resolve_target_ref(effect, item)
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="resolve_dimir_charm_destroy"),
                continuation_effect=FrozenMap(cont),
            )

        # Look mode: top 3 cards of target player's library.
        target_player = _resolve_target_player(effect, item, controller)
        cont["target_player"] = target_player
        looked_refs = _top_library_refs(host_or_query, target_player, DIMIR_CHARM_LOOK_COUNT)
        cont["looked_refs"] = looked_refs
        if not looked_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="target_library_empty"),
                continuation_effect=FrozenMap(cont),
            )
        if len(looked_refs) == 1:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="single_card_put_back"),
                continuation_effect=FrozenMap(cont),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{DIMIR_CHARM_NAME}: look at the top {len(looked_refs)} card(s) "
                f"of {target_player}'s library. Choose one to put back on top; "
                "the rest go into that player's graveyard."
            ),
            choice=ObjectChoice(
                field_name="put_back_ref",
                zones=("library",),
                legal_refs=looked_refs,
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DIMIR_CHARM_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "target_player": target_player,
                    "source_ref": source_ref,
                    "mode": mode,
                    "looked_count": len(looked_refs),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        mode = _resolve_dimir_charm_mode(effect, item)

        if mode == DIMIR_CHARM_MODE_COUNTER:
            target_ref = str(effect.get("target_ref") or _resolve_target_ref(effect, item))
            return SemanticChoiceCompletion(
                intents=(
                    DimirCharmCounterSorceryIntent(
                        controller=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        target_ref=target_ref,
                    ),
                )
            )

        if mode == DIMIR_CHARM_MODE_DESTROY:
            target_ref = str(effect.get("target_ref") or _resolve_target_ref(effect, item))
            return SemanticChoiceCompletion(
                intents=(
                    DimirCharmDestroyIntent(
                        controller=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        target_ref=target_ref,
                    ),
                )
            )

        target_player = str(
            effect.get("target_player")
            or _resolve_target_player(effect, item, controller)
        )
        looked_refs = tuple(
            effect.get("looked_refs")
            or _top_library_refs(host_or_query, target_player, DIMIR_CHARM_LOOK_COUNT)
        )
        if not looked_refs:
            put_back_ref = ""
        elif len(looked_refs) == 1:
            put_back_ref = looked_refs[0]
        else:
            put_back_ref = _extract_single_ref(response, "put_back_ref")
            if put_back_ref not in set(looked_refs):
                raise SemanticChoiceError(
                    f"Card ref '{put_back_ref}' is not among the looked cards for {DIMIR_CHARM_NAME}"
                )
        return SemanticChoiceCompletion(
            intents=(
                DimirCharmLookIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    target_player=target_player,
                    looked_refs=looked_refs,
                    put_back_ref=put_back_ref,
                ),
            )
        )


class DrownInFilthChoiceHandler:
    handler_id: str = DROWN_IN_FILTH_HANDLER_ID
    operation: str = DROWN_IN_FILTH_OP
    capability: str = DROWN_IN_FILTH_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 608.2",
        "CR 611.2",
        "CR 613.4c",
        "CR 701.13a",
    )
    capability_dependencies: tuple[str, ...] = (DROWN_IN_FILTH_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        target_ref = _resolve_target_ref(effect, item)
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["target_ref"] = target_ref
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="resolve_drown_in_filth"),
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        target_ref = str(effect.get("target_ref") or _resolve_target_ref(effect, item))
        return SemanticChoiceCompletion(
            intents=(
                DrownInFilthIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    target_ref=target_ref,
                ),
            )
        )


P2_B7_42_CHOICE_HANDLERS: tuple[Any, ...] = (
    DimirCharmChoiceHandler(),
    DrownInFilthChoiceHandler(),
)
