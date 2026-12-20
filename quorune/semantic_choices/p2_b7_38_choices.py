"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-338``
(``p2-b7-38``).

1. ``RakdossReturnChoiceHandler`` — Deals X damage to target opponent or
   planeswalker, then that player or that planeswalker's controller discards
   X cards (choosing which cards if they have more than X cards in hand).
2. ``DovinsDismissalChoiceHandler`` — Puts up to one target tapped creature
   on top of its owner's library, then controller may search their library
   and/or graveyard for a card named Dovin, Architect of Law, reveal it, and
   put it into their hand (shuffling if the library was searched).
"""

from __future__ import annotations

from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_38_runtime import (
    DOVINS_DISMISSAL_CAPABILITY,
    DOVINS_DISMISSAL_HANDLER_ID,
    DOVINS_DISMISSAL_NAME,
    DOVINS_DISMISSAL_OP,
    DOVINS_DISMISSAL_SEARCH_NAME,
    RAKDOSS_RETURN_CAPABILITY,
    RAKDOSS_RETURN_HANDLER_ID,
    RAKDOSS_RETURN_NAME,
    RAKDOSS_RETURN_OP,
    DovinsDismissalIntent,
    RakdossReturnIntent,
    _hand_refs,
    _is_legal_tapped_creature_target,
    _matching_dovin_refs,
    _resolve_rakdos_target,
    _resolve_target_ref,
    _resolve_x_value,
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


_SEARCH_MODES = ("decline", "graveyard", "library", "both")


def _extract_ref_tuple(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError(
                f"Expected string refs for '{field_name}', got {response!r}"
            )
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "value", "choice"):
            if key in response:
                return _extract_ref_tuple(response.get(key), field_name)
    raise SemanticChoiceError(
        f"Expected ref list response for '{field_name}', got {type(response).__name__}"
    )


def _extract_search_mode(response: Any) -> str:
    if response is None:
        return "decline"
    if isinstance(response, str):
        norm = response.strip().lower()
        if norm in _SEARCH_MODES:
            return norm
        if norm in ("no", "none", "false", "0"):
            return "decline"
    if isinstance(response, Mapping):
        for key in ("search_mode", "mode", "value", "choice", "selected"):
            if key in response:
                return _extract_search_mode(response.get(key))
    raise SemanticChoiceError(
        f"Expected search_mode in {_SEARCH_MODES}, got {response!r}"
    )


def _search_flags(mode: str) -> tuple[bool, bool]:
    if mode == "library":
        return True, False
    if mode == "graveyard":
        return False, True
    if mode == "both":
        return True, True
    return False, False


class RakdossReturnChoiceHandler:
    handler_id: str = RAKDOSS_RETURN_HANDLER_ID
    operation: str = RAKDOSS_RETURN_OP
    capability: str = RAKDOSS_RETURN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.3a",
        "CR 120.3a",
        "CR 120.3c",
        "CR 608.2",
        "CR 701.8a",
    )
    capability_dependencies: tuple[str, ...] = (RAKDOSS_RETURN_CAPABILITY,)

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
        target_ref = str(effect.get("target_ref") or _resolve_target_ref(effect, item))
        x_value = _resolve_x_value(effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["target_ref"] = target_ref
        cont["x_value"] = x_value

        target_kind, discarding_seat, _card = _resolve_rakdos_target(
            host_or_query, controller, target_ref
        )
        if target_kind is None or discarding_seat is None:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="target_illegal"),
                continuation_effect=FrozenMap(cont),
            )
        cont["discarding_seat"] = discarding_seat
        cont["target_kind"] = target_kind

        if x_value <= 0:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="x_is_zero"),
                continuation_effect=FrozenMap(cont),
            )

        hand_refs = _hand_refs(host_or_query, discarding_seat)
        cont["hand_refs"] = hand_refs
        if not hand_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_cards_to_discard"),
                continuation_effect=FrozenMap(cont),
            )
        if len(hand_refs) <= x_value:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="must_discard_entire_hand"),
                continuation_effect=FrozenMap(cont),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{RAKDOSS_RETURN_NAME}: {discarding_seat} must discard "
                f"{x_value} card(s)."
            ),
            choice=ObjectChoice(
                field_name="discard_refs",
                zones=("hand",),
                legal_refs=hand_refs,
                minimum=x_value,
                maximum=min(x_value, len(hand_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": RAKDOSS_RETURN_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "discarding_seat": discarding_seat,
                    "target_ref": target_ref,
                    "target_kind": target_kind,
                    "source_ref": source_ref,
                    "x_value": x_value,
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
        target_ref = str(effect.get("target_ref") or _resolve_target_ref(effect, item))
        x_value = _resolve_x_value(effect, item)

        target_kind, discarding_seat, _card = _resolve_rakdos_target(
            host_or_query, controller, target_ref
        )
        if target_kind is None or discarding_seat is None or x_value <= 0:
            intent = RakdossReturnIntent(
                controller=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                target_ref=target_ref,
                x_value=x_value,
                discard_refs=(),
            )
            return SemanticChoiceCompletion(intents=(intent,))

        hand_refs = tuple(effect.get("hand_refs") or _hand_refs(host_or_query, discarding_seat))
        if not hand_refs:
            discard_refs: tuple[str, ...] = ()
        elif len(hand_refs) <= x_value:
            discard_refs = hand_refs
        else:
            chosen = _extract_ref_tuple(response, "discard_refs")
            if len(chosen) != x_value:
                raise SemanticChoiceError(
                    f"{RAKDOSS_RETURN_NAME} requires discarding exactly {x_value} card(s), got {len(chosen)}"
                )
            hand_set = set(hand_refs)
            seen: set[str] = set()
            for ref in chosen:
                if ref not in hand_set:
                    raise SemanticChoiceError(
                        f"Card ref '{ref}' is not in {discarding_seat}'s hand"
                    )
                if ref in seen:
                    raise SemanticChoiceError(
                        f"Duplicate card ref '{ref}' in discard choice"
                    )
                seen.add(ref)
            discard_refs = chosen

        intent = RakdossReturnIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            target_ref=target_ref,
            x_value=x_value,
            discard_refs=discard_refs,
        )
        return SemanticChoiceCompletion(intents=(intent,))


class DovinsDismissalChoiceHandler:
    handler_id: str = DOVINS_DISMISSAL_HANDLER_ID
    operation: str = DOVINS_DISMISSAL_OP
    capability: str = DOVINS_DISMISSAL_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 401.2",
        "CR 608.2",
        "CR 701.19a",
        "CR 701.20a",
    )
    capability_dependencies: tuple[str, ...] = (DOVINS_DISMISSAL_CAPABILITY,)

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
        target_ref = str(effect.get("target_ref") or _resolve_target_ref(effect, item))
        stage = str(effect.get("stage") or "choose_search_zones")

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["target_ref"] = target_ref
        cont["stage"] = stage

        # CR 608.2b: if a target was chosen and is now illegal, fizzle entirely.
        if target_ref and _is_legal_tapped_creature_target(host_or_query, target_ref) is None:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="target_illegal"),
                continuation_effect=FrozenMap(cont),
            )

        if stage == "choose_card":
            search_library = bool(effect.get("search_library", False))
            search_graveyard = bool(effect.get("search_graveyard", False))
            legal_refs = tuple(
                effect.get("legal_refs")
                or _matching_dovin_refs(
                    host_or_query,
                    controller,
                    search_library=search_library,
                    search_graveyard=search_graveyard,
                )
            )
            cont["legal_refs"] = legal_refs
            if not legal_refs:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_matching_dovin"),
                    continuation_effect=FrozenMap(cont),
                )
            zones: list[str] = []
            if search_library:
                zones.append("library")
            if search_graveyard:
                zones.append("graveyard")
            request = SemanticChoiceRequest(
                prompt=(
                    f"{DOVINS_DISMISSAL_NAME}: choose up to one card named "
                    f"{DOVINS_DISMISSAL_SEARCH_NAME} to reveal and put into your hand."
                ),
                choice=ObjectChoice(
                    field_name="chosen_ref",
                    zones=tuple(zones),
                    legal_refs=legal_refs,
                    minimum=0,
                    maximum=min(1, len(legal_refs)),
                ),
                public_context=FrozenMap(
                    {
                        "card_name": DOVINS_DISMISSAL_NAME,
                        "capability": self.capability,
                        "controller": controller,
                        "source_ref": source_ref,
                        "stage": "choose_card",
                        "search_library": search_library,
                        "search_graveyard": search_graveyard,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(cont),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{DOVINS_DISMISSAL_NAME}: you may search your library and/or graveyard "
                f"for a card named {DOVINS_DISMISSAL_SEARCH_NAME}."
            ),
            choice=ScalarChoice(
                field_name="search_mode",
                legal_values=_SEARCH_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DOVINS_DISMISSAL_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "stage": "choose_search_zones",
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
        target_ref = str(effect.get("target_ref") or _resolve_target_ref(effect, item))
        stage = str(effect.get("stage") or "choose_search_zones")

        if target_ref and _is_legal_tapped_creature_target(host_or_query, target_ref) is None:
            intent = DovinsDismissalIntent(
                controller=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                target_ref=target_ref,
                search_library=False,
                search_graveyard=False,
                chosen_ref="",
            )
            return SemanticChoiceCompletion(intents=(intent,))

        if stage == "choose_card":
            search_library = bool(effect.get("search_library", False))
            search_graveyard = bool(effect.get("search_graveyard", False))
            legal_refs = tuple(
                effect.get("legal_refs")
                or _matching_dovin_refs(
                    host_or_query,
                    controller,
                    search_library=search_library,
                    search_graveyard=search_graveyard,
                )
            )
            chosen_tuple = _extract_ref_tuple(response, "chosen_ref")
            if len(chosen_tuple) > 1:
                raise SemanticChoiceError(
                    f"{DOVINS_DISMISSAL_NAME} allows choosing at most one {DOVINS_DISMISSAL_SEARCH_NAME}"
                )
            chosen_ref = chosen_tuple[0] if chosen_tuple else ""
            if chosen_ref and chosen_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Card ref '{chosen_ref}' is not a legal {DOVINS_DISMISSAL_SEARCH_NAME} in searched zones"
                )
            intent = DovinsDismissalIntent(
                controller=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                target_ref=target_ref,
                search_library=search_library,
                search_graveyard=search_graveyard,
                chosen_ref=chosen_ref,
            )
            return SemanticChoiceCompletion(intents=(intent,))

        search_mode = _extract_search_mode(response)
        search_library, search_graveyard = _search_flags(search_mode)
        if not search_library and not search_graveyard:
            intent = DovinsDismissalIntent(
                controller=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                target_ref=target_ref,
                search_library=False,
                search_graveyard=False,
                chosen_ref="",
            )
            return SemanticChoiceCompletion(intents=(intent,))

        legal_refs = _matching_dovin_refs(
            host_or_query,
            controller,
            search_library=search_library,
            search_graveyard=search_graveyard,
        )
        # Allow combined single-call response with chosen_ref.
        if isinstance(response, Mapping) and ("chosen_ref" in response or "selected_ref" in response):
            raw_chosen = response.get("chosen_ref", response.get("selected_ref"))
            chosen_tuple = _extract_ref_tuple(raw_chosen, "chosen_ref")
            if len(chosen_tuple) > 1:
                raise SemanticChoiceError(
                    f"{DOVINS_DISMISSAL_NAME} allows choosing at most one {DOVINS_DISMISSAL_SEARCH_NAME}"
                )
            chosen_ref = chosen_tuple[0] if chosen_tuple else ""
            if chosen_ref and chosen_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Card ref '{chosen_ref}' is not a legal {DOVINS_DISMISSAL_SEARCH_NAME} in searched zones"
                )
            intent = DovinsDismissalIntent(
                controller=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                target_ref=target_ref,
                search_library=search_library,
                search_graveyard=search_graveyard,
                chosen_ref=chosen_ref,
            )
            return SemanticChoiceCompletion(intents=(intent,))

        if not legal_refs:
            intent = DovinsDismissalIntent(
                controller=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                target_ref=target_ref,
                search_library=search_library,
                search_graveyard=search_graveyard,
                chosen_ref="",
            )
            return SemanticChoiceCompletion(intents=(intent,))

        next_effect = dict(effect)
        next_effect["controller"] = controller
        next_effect["source_ref"] = source_ref
        if source_object_id:
            next_effect["source_object_id"] = source_object_id
        next_effect["target_ref"] = target_ref
        next_effect["stage"] = "choose_card"
        next_effect["search_library"] = search_library
        next_effect["search_graveyard"] = search_graveyard
        next_effect["legal_refs"] = legal_refs
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(FrozenMap(next_effect),),
        )


P2_B7_38_CHOICE_HANDLERS: tuple[Any, ...] = (
    RakdossReturnChoiceHandler(),
    DovinsDismissalChoiceHandler(),
)
