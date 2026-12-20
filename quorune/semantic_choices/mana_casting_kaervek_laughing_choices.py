"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-259``
(``p2-b6-19``).

1. ``KaervekThePunisherChoiceHandler`` — Selects up to one target black card
   from the controller's graveyard to exile and copy.
2. ``KaervekCastCopyChoiceHandler`` — Chooses whether to cast the copy (losing
   2 life) or decline.
3. ``LaughingJasperFlintChoiceHandler`` — Selects target opponent whose top X
   cards (where X is the number of outlaws controlled) will be exiled with
   until-end-of-turn cast permission using mana of any type.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.mana_casting_kaervek_laughing_runtime import (
    JASPER_HANDLER_ID,
    JASPER_NAME,
    JASPER_OP,
    JASPER_UPKEEP_CAPABILITY,
    KAERVEK_CAPABILITY,
    KAERVEK_CAST_COPY_HANDLER_ID,
    KAERVEK_CAST_COPY_OP,
    KAERVEK_DECISION_CAST,
    KAERVEK_DECISION_DECLINE,
    KAERVEK_HANDLER_ID,
    KAERVEK_NAME,
    KAERVEK_OP,
    KaervekThePunisherIntent,
    LaughingJasperFlintIntent,
    _current_turn_sequence,
    count_controlled_outlaws,
    legal_graveyard_black_cards,
    legal_opponents,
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


def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "option", "decision", "seat", "target"):
            if key in response:
                val = response[key]
                if isinstance(val, str):
                    return val
    raise SemanticChoiceError(
        f"Unsupported scalar response for {field_name}: {type(response).__name__}"
    )


def _extract_optional_ref(response: Any, field_name: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        if len(response) == 0:
            return ""
        if len(response) == 1 and isinstance(response[0], str):
            return response[0]
        raise SemanticChoiceError(
            f"Expected 0 or 1 ref for {field_name}, got {len(response)}"
        )
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "object_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Unsupported optional-ref response for {field_name}: {type(response).__name__}"
    )


@dataclass(frozen=True)
class KaervekThePunisherChoiceHandler:
    handler_id: str = KAERVEK_HANDLER_ID
    operation: str = KAERVEK_OP
    capability: str = KAERVEK_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1",
        "CR 400.7",
        "CR 603.2",
        "CR 700.13",
        "CR 707.10",
        "CR 707.12",
    )
    capability_dependencies: tuple[str, ...] = (KAERVEK_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_cards = legal_graveyard_black_cards(host_or_query, controller)
        if not legal_cards:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_black_graveyard_card"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{KAERVEK_NAME}: Exile up to one target black card from your "
                "graveyard and copy it."
            ),
            choice=ObjectChoice(
                field_name="target_card_ref",
                legal_refs=legal_cards,
                zones=("graveyard",),
                minimum=0,
                maximum=min(1, len(legal_cards)),
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": KAERVEK_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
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
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = _extract_optional_ref(response, "target_card_ref")
        if not target_ref:
            return SemanticChoiceCompletion(
                intents=(
                    KaervekThePunisherIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_card_ref="",
                        cast_copy=False,
                    ),
                ),
            )
        legal = set(legal_graveyard_black_cards(host_or_query, controller))
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target black graveyard card for Kaervek: {target_ref!r}"
            )
        next_effect = FrozenMap(
            {
                "op": KAERVEK_CAST_COPY_OP,
                "controller": controller,
                "source_ref": source_ref,
                "target_card_ref": target_ref,
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True)
class KaervekCastCopyChoiceHandler:
    handler_id: str = KAERVEK_CAST_COPY_HANDLER_ID
    operation: str = KAERVEK_CAST_COPY_OP
    capability: str = KAERVEK_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 707.10", "CR 707.12")
    capability_dependencies: tuple[str, ...] = (KAERVEK_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_card_ref = str(effect.get("target_card_ref") or "")
        if not target_card_ref:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_target_card_to_copy"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{KAERVEK_NAME}: You may cast the copy. If you do, you lose 2 life."
            ),
            choice=ScalarChoice(
                field_name="decision",
                legal_values=(KAERVEK_DECISION_CAST, KAERVEK_DECISION_DECLINE),
            ),
            public_context=FrozenMap(
                {
                    "card_name": KAERVEK_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_card_ref": target_card_ref,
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
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_card_ref = str(effect.get("target_card_ref") or "")
        decision = _extract_scalar(response, "decision")
        if decision not in (KAERVEK_DECISION_CAST, KAERVEK_DECISION_DECLINE):
            raise SemanticChoiceError(
                f"Illegal cast-copy decision for Kaervek: {decision!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                KaervekThePunisherIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_card_ref=target_card_ref,
                    cast_copy=(decision == KAERVEK_DECISION_CAST),
                ),
            ),
        )


@dataclass(frozen=True)
class LaughingJasperFlintChoiceHandler:
    handler_id: str = JASPER_HANDLER_ID
    operation: str = JASPER_OP
    capability: str = JASPER_UPKEEP_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 400.7",
        "CR 603.2",
        "CR 608.2g",
        "CR 700.12",
    )
    capability_dependencies: tuple[str, ...] = (JASPER_UPKEEP_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        opponents = legal_opponents(host_or_query, controller)
        if not opponents:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_opponent"),
                continuation_effect=FrozenMap({}),
            )
        outlaw_count = count_controlled_outlaws(host_or_query, controller)
        request = SemanticChoiceRequest(
            prompt=(
                f"{JASPER_NAME}: Choose target opponent. Exile the top "
                f"{outlaw_count} card(s) of their library; until end of turn "
                "you may cast spells from among them using mana of any type."
            ),
            choice=ScalarChoice(
                field_name="opponent_seat",
                legal_values=opponents,
            ),
            public_context=FrozenMap(
                {
                    "card_name": JASPER_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "outlaw_count": outlaw_count,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap({**dict(effect), "outlaw_count": outlaw_count}),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        chosen = _extract_scalar(response, "opponent_seat")
        opponents = set(legal_opponents(host_or_query, controller))
        if chosen not in opponents:
            raise SemanticChoiceError(
                f"Illegal opponent selection for Laughing Jasper Flint: {chosen!r}"
            )
        outlaw_count = count_controlled_outlaws(host_or_query, controller)
        return SemanticChoiceCompletion(
            intents=(
                LaughingJasperFlintIntent(
                    controller=controller,
                    source_ref=source_ref,
                    opponent_seat=chosen,
                    outlaw_count=outlaw_count,
                    turn_sequence=_current_turn_sequence(host_or_query),
                ),
            ),
        )


P2_B6_19_CHOICE_HANDLERS = (
    KaervekThePunisherChoiceHandler(),
    KaervekCastCopyChoiceHandler(),
    LaughingJasperFlintChoiceHandler(),
)
