"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-289``
(``p2-b6-49``).

1. ``MultipleChoiceChoiceHandler`` (plus bounce-player, bounce-creature, and
   token follow-up handlers) — Handles announced ``X`` branches:
   - ``X == 1``: scry 1, then draw a card.
   - ``X == 2``: optionally choose a player; they return a creature they
     control to its owner's hand.
   - ``X == 3``: create a 4/4 blue and red Elemental creature token.
   - ``X >= 4``: do all three in order.
2. ``NotForgottenChoiceHandler`` (plus position follow-up handler) — Targets
   a card in any graveyard, lets its controller put it on the top or bottom
   of its owner's library, and creates a 1/1 white Spirit creature token
   with flying.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_49_runtime import (
    LEGAL_LIBRARY_POSITIONS,
    MULTIPLE_CHOICE_BOUNCE_CREATURE_HANDLER_ID,
    MULTIPLE_CHOICE_BOUNCE_CREATURE_OP,
    MULTIPLE_CHOICE_BOUNCE_PLAYER_HANDLER_ID,
    MULTIPLE_CHOICE_BOUNCE_PLAYER_OP,
    MULTIPLE_CHOICE_CAPABILITY,
    MULTIPLE_CHOICE_HANDLER_ID,
    MULTIPLE_CHOICE_NAME,
    MULTIPLE_CHOICE_OP,
    MULTIPLE_CHOICE_TOKEN_HANDLER_ID,
    MULTIPLE_CHOICE_TOKEN_OP,
    NOT_FORGOTTEN_CAPABILITY,
    NOT_FORGOTTEN_HANDLER_ID,
    NOT_FORGOTTEN_NAME,
    NOT_FORGOTTEN_OP,
    NOT_FORGOTTEN_POSITION_HANDLER_ID,
    NOT_FORGOTTEN_POSITION_OP,
    OPTION_DECLINE,
    MultipleChoiceBounceIntent,
    MultipleChoiceScryDrawIntent,
    MultipleChoiceTokenIntent,
    NotForgottenIntent,
    _coerce_x_value,
    legal_controlled_battlefield_creatures,
    legal_graveyard_cards,
    legal_in_game_players,
    multiple_choice_modes,
    player_has_library_cards,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_single_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_value(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single value for '{field_name}', got {response!r}"
    )


def _bounce_player_preparation(
    host_or_query: Any,
    controller: str,
    source_ref: str,
    effect: Mapping[str, Any],
    *,
    also_create_token: bool,
) -> SemanticChoicePreparation:
    legal_values = (*legal_in_game_players(host_or_query), OPTION_DECLINE)
    continuation = dict(effect)
    continuation["controller"] = controller
    continuation["source_ref"] = source_ref
    continuation["also_create_token"] = bool(also_create_token)
    request = SemanticChoiceRequest(
        prompt=f"{MULTIPLE_CHOICE_NAME}: You may choose a player to return a creature they control to its owner's hand.",
        choice=ScalarChoice(
            field_name="chosen_player",
            legal_values=legal_values,
        ),
        public_context=FrozenMap(
            {
                "card_name": MULTIPLE_CHOICE_NAME,
                "capability": MULTIPLE_CHOICE_CAPABILITY,
                "controller": controller,
                "source_ref": source_ref,
                "step": "choose_player",
                "also_create_token": bool(also_create_token),
            }
        ),
    )
    return SemanticChoicePreparation(
        request=request,
        continuation_effect=FrozenMap(continuation),
    )


def _bounce_player_completion(
    host_or_query: Any,
    controller: str,
    source_ref: str,
    request: SemanticChoiceRequest,
    response: Any,
    *,
    also_create_token: bool,
) -> SemanticChoiceCompletion:
    chosen_player = _extract_single_value(response, "chosen_player")
    if chosen_player not in request.choice.legal_values:
        raise SemanticChoiceError(
            f"Illegal player choice for {MULTIPLE_CHOICE_NAME}: {chosen_player!r}"
        )
    intents: list[Any] = []
    prepend: list[FrozenMap] = []
    if chosen_player == OPTION_DECLINE:
        intents.append(
            MultipleChoiceBounceIntent(
                controller=controller,
                source_ref=source_ref,
                chosen_player="",
                target_ref=None,
                declined=True,
            )
        )
        if also_create_token:
            intents.append(
                MultipleChoiceTokenIntent(
                    controller=controller,
                    source_ref=source_ref,
                )
            )
        return SemanticChoiceCompletion(intents=tuple(intents))

    creatures = legal_controlled_battlefield_creatures(host_or_query, chosen_player)
    if creatures:
        prepend.append(
            FrozenMap(
                {
                    "op": MULTIPLE_CHOICE_BOUNCE_CREATURE_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "chosen_player": chosen_player,
                    "also_create_token": bool(also_create_token),
                }
            )
        )
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=tuple(prepend),
        )

    intents.append(
        MultipleChoiceBounceIntent(
            controller=controller,
            source_ref=source_ref,
            chosen_player=chosen_player,
            target_ref=None,
            declined=False,
        )
    )
    if also_create_token:
        intents.append(
            MultipleChoiceTokenIntent(
                controller=controller,
                source_ref=source_ref,
            )
        )
    return SemanticChoiceCompletion(intents=tuple(intents))


@dataclass(frozen=True)
class MultipleChoiceChoiceHandler:
    handler_id: str = MULTIPLE_CHOICE_HANDLER_ID
    operation: str = MULTIPLE_CHOICE_OP
    capability: str = MULTIPLE_CHOICE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.3a",
        "CR 111.1",
        "CR 121.1",
        "CR 400.7",
        "CR 608.2",
        "CR 701.18",
    )
    capability_dependencies: tuple[str, ...] = (MULTIPLE_CHOICE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_value = _coerce_x_value(item, effect)
        do_scry_draw, do_bounce, do_token = multiple_choice_modes(x_value)

        if not (do_scry_draw or do_bounce or do_token):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="multiple_choice_x_zero"),
                continuation_effect=FrozenMap({}),
            )

        if do_scry_draw and player_has_library_cards(host_or_query, controller):
            continuation = dict(effect)
            continuation["controller"] = controller
            continuation["source_ref"] = source_ref
            continuation["x_value"] = x_value
            request = SemanticChoiceRequest(
                prompt=f"{MULTIPLE_CHOICE_NAME}: Scry 1 — put the top card of your library on the top or bottom.",
                choice=ScalarChoice(
                    field_name="scry_position",
                    legal_values=LEGAL_LIBRARY_POSITIONS,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": MULTIPLE_CHOICE_NAME,
                        "capability": self.capability,
                        "controller": controller,
                        "source_ref": source_ref,
                        "x_value": x_value,
                        "step": "scry_1",
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(continuation),
            )

        if do_bounce:
            return _bounce_player_preparation(
                host_or_query,
                controller,
                source_ref,
                effect,
                also_create_token=do_token,
            )

        if do_token:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="multiple_choice_create_token"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    MultipleChoiceTokenIntent(
                        controller=controller,
                        source_ref=source_ref,
                    ),
                ),
            )

        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="multiple_choice_empty_library"),
            continuation_effect=FrozenMap({}),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        step = str(request.public_context.get("step") or "")

        if step == "scry_1":
            scry_position = _extract_single_value(response, "scry_position")
            if scry_position not in LEGAL_LIBRARY_POSITIONS:
                raise SemanticChoiceError(
                    f"Illegal scry position for {MULTIPLE_CHOICE_NAME}: {scry_position!r}"
                )
            x_value = _coerce_x_value(item, effect)
            _, do_bounce, do_token = multiple_choice_modes(x_value)
            prepend: list[FrozenMap] = []
            if do_bounce:
                prepend.append(
                    FrozenMap(
                        {
                            "op": MULTIPLE_CHOICE_BOUNCE_PLAYER_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                            "also_create_token": bool(do_token),
                        }
                    )
                )
            elif do_token:
                prepend.append(
                    FrozenMap(
                        {
                            "op": MULTIPLE_CHOICE_TOKEN_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                        }
                    )
                )
            return SemanticChoiceCompletion(
                intents=(
                    MultipleChoiceScryDrawIntent(
                        controller=controller,
                        source_ref=source_ref,
                        scry_position=scry_position,
                    ),
                ),
                prepend_effects=tuple(prepend),
            )

        also_create_token = bool(effect.get("also_create_token"))
        return _bounce_player_completion(
            host_or_query,
            controller,
            source_ref,
            request,
            response,
            also_create_token=also_create_token,
        )


@dataclass(frozen=True)
class MultipleChoiceBouncePlayerChoiceHandler:
    handler_id: str = MULTIPLE_CHOICE_BOUNCE_PLAYER_HANDLER_ID
    operation: str = MULTIPLE_CHOICE_BOUNCE_PLAYER_OP
    capability: str = MULTIPLE_CHOICE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (MULTIPLE_CHOICE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        also_create_token = bool(effect.get("also_create_token"))
        return _bounce_player_preparation(
            host_or_query,
            controller,
            source_ref,
            effect,
            also_create_token=also_create_token,
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        also_create_token = bool(effect.get("also_create_token"))
        return _bounce_player_completion(
            host_or_query,
            controller,
            source_ref,
            request,
            response,
            also_create_token=also_create_token,
        )


@dataclass(frozen=True)
class MultipleChoiceBounceCreatureChoiceHandler:
    handler_id: str = MULTIPLE_CHOICE_BOUNCE_CREATURE_HANDLER_ID
    operation: str = MULTIPLE_CHOICE_BOUNCE_CREATURE_OP
    capability: str = MULTIPLE_CHOICE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (MULTIPLE_CHOICE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        chosen_player = str(effect.get("chosen_player") or controller)
        also_create_token = bool(effect.get("also_create_token"))
        legal_refs = legal_controlled_battlefield_creatures(host_or_query, chosen_player)
        if not legal_refs:
            prep_intents: list[Any] = [
                MultipleChoiceBounceIntent(
                    controller=controller,
                    source_ref=source_ref,
                    chosen_player=chosen_player,
                    target_ref=None,
                    declined=False,
                )
            ]
            if also_create_token:
                prep_intents.append(
                    MultipleChoiceTokenIntent(
                        controller=controller,
                        source_ref=source_ref,
                    )
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_controlled_creatures_to_bounce"),
                continuation_effect=FrozenMap({}),
                preparation_intents=tuple(prep_intents),
            )
        request = SemanticChoiceRequest(
            prompt=f"{MULTIPLE_CHOICE_NAME}: {chosen_player} chooses a creature they control to return to its owner's hand.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": MULTIPLE_CHOICE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "chosen_player": chosen_player,
                    "also_create_token": also_create_token,
                    "step": "choose_creature_to_bounce",
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        chosen_player = str(effect.get("chosen_player") or controller)
        also_create_token = bool(effect.get("also_create_token"))
        target_ref = _extract_single_value(response, "target_ref")
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal creature choice for {MULTIPLE_CHOICE_NAME}: {target_ref!r}"
            )
        intents: list[Any] = [
            MultipleChoiceBounceIntent(
                controller=controller,
                source_ref=source_ref,
                chosen_player=chosen_player,
                target_ref=target_ref,
                declined=False,
            )
        ]
        if also_create_token:
            intents.append(
                MultipleChoiceTokenIntent(
                    controller=controller,
                    source_ref=source_ref,
                )
            )
        return SemanticChoiceCompletion(intents=tuple(intents))


@dataclass(frozen=True)
class MultipleChoiceTokenChoiceHandler:
    handler_id: str = MULTIPLE_CHOICE_TOKEN_HANDLER_ID
    operation: str = MULTIPLE_CHOICE_TOKEN_OP
    capability: str = MULTIPLE_CHOICE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.1", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (MULTIPLE_CHOICE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="multiple_choice_create_token"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                MultipleChoiceTokenIntent(
                    controller=controller,
                    source_ref=source_ref,
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        return SemanticChoiceCompletion(intents=())


@dataclass(frozen=True)
class NotForgottenChoiceHandler:
    handler_id: str = NOT_FORGOTTEN_HANDLER_ID
    operation: str = NOT_FORGOTTEN_OP
    capability: str = NOT_FORGOTTEN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 111.1",
        "CR 115.1",
        "CR 401.2",
        "CR 404.1",
        "CR 608.2",
        "CR 702.9",
    )
    capability_dependencies: tuple[str, ...] = (NOT_FORGOTTEN_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_graveyard_cards(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_graveyard_cards"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{NOT_FORGOTTEN_NAME}: Choose target card in a graveyard.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("graveyard",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": NOT_FORGOTTEN_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "step": "choose_target_graveyard_card",
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = _extract_single_value(response, "target_ref")
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal graveyard target for {NOT_FORGOTTEN_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(
                FrozenMap(
                    {
                        "op": NOT_FORGOTTEN_POSITION_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "target_ref": target_ref,
                    }
                ),
            ),
        )


@dataclass(frozen=True)
class NotForgottenPositionChoiceHandler:
    handler_id: str = NOT_FORGOTTEN_POSITION_HANDLER_ID
    operation: str = NOT_FORGOTTEN_POSITION_OP
    capability: str = NOT_FORGOTTEN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 111.1",
        "CR 401.2",
        "CR 608.2",
        "CR 702.9",
    )
    capability_dependencies: tuple[str, ...] = (NOT_FORGOTTEN_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        request = SemanticChoiceRequest(
            prompt=f"{NOT_FORGOTTEN_NAME}: Put {target_ref} on the top or bottom of its owner's library?",
            choice=ScalarChoice(
                field_name="position",
                legal_values=LEGAL_LIBRARY_POSITIONS,
            ),
            public_context=FrozenMap(
                {
                    "card_name": NOT_FORGOTTEN_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "step": "choose_library_position",
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        position = _extract_single_value(response, "position")
        if position not in LEGAL_LIBRARY_POSITIONS:
            raise SemanticChoiceError(
                f"Illegal library position for {NOT_FORGOTTEN_NAME}: {position!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                NotForgottenIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    position=position,
                ),
            ),
        )


P2_B6_49_CHOICE_HANDLERS = (
    MultipleChoiceChoiceHandler(),
    MultipleChoiceBouncePlayerChoiceHandler(),
    MultipleChoiceBounceCreatureChoiceHandler(),
    MultipleChoiceTokenChoiceHandler(),
    NotForgottenChoiceHandler(),
    NotForgottenPositionChoiceHandler(),
)
