"""Semantic choice handlers for bounce-then-discard and mill-X-drain-per-creature spells."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.bounce_discard_mill_drain import (
    COMPELLING_DETERRENCE_CAPABILITY,
    COMPELLING_DETERRENCE_DISCARD_HANDLER_ID,
    COMPELLING_DETERRENCE_DISCARD_OP,
    COMPELLING_DETERRENCE_HANDLER_ID,
    COMPELLING_DETERRENCE_NAME,
    COMPELLING_DETERRENCE_OP,
    LILIANAS_INDIGNATION_CAPABILITY,
    LILIANAS_INDIGNATION_HANDLER_ID,
    LILIANAS_INDIGNATION_NAME,
    LILIANAS_INDIGNATION_OP,
    BounceNonlandIntent,
    MillXDrainCreatureCountIntent,
    OwnerDiscardIntent,
    controller_controls_zombie,
    extract_single_target_ref,
    extract_target_player_seat,
    extract_x_value,
    is_nonland_permanent,
    legal_nonland_permanent_refs,
    legal_owner_hand_refs,
    legal_target_player_seats,
)
from ..semantic_runtime.semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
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
from .semantic_choice_helpers_01 import (
    shared_extract_single_ref_da9b516e as _extract_single_ref,
    shared_extract_str_01e289f5 as _extract_str,
)


def _controls_zombie_after_bouncing(host_or_query: Any, controller: str, bounced_ref: str) -> bool:
    """Return True if `controller` controls a Zombie *other than* `bounced_ref`.

    Implements Compelling Deterrence's Scryfall ruling: check Zombie control after
    the target nonland permanent is returned to its owner's hand.
    """
    from ..semantic_runtime.semantic_runtime_helpers_01 import (
        shared_resolve_state_87928090 as _resolve_state,
    )
    from ..semantic_runtime.bounce_discard_mill_drain import card_types_and_subtypes

    if not controller:
        return False
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if str(getattr(card, "zone", "") or "").lower() != "battlefield":
            continue
        if str(getattr(card, "ref", "") or "") == bounced_ref:
            continue
        ctrl = str(getattr(card, "controller", None) or getattr(card, "owner", "") or "")
        if ctrl != controller:
            continue
        _, subtypes = card_types_and_subtypes(host_or_query, card)
        if "zombie" in subtypes:
            return True
    return False


@dataclass(frozen=True)
class CompellingDeterrenceChoiceHandler:
    handler_id: str = COMPELLING_DETERRENCE_HANDLER_ID
    operation: str = COMPELLING_DETERRENCE_OP
    capability: str = COMPELLING_DETERRENCE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 608.2",
        "CR 608.2b",
        "CR 701.8",
    )
    capability_dependencies: tuple[str, ...] = (COMPELLING_DETERRENCE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        announced_ref = extract_single_target_ref(item, effect)

        if announced_ref:
            target = _card_by_ref(host_or_query, announced_ref)
            if target is None or not is_nonland_permanent(host_or_query, target):
                # Ruling 3: Illegal target -> spell fizzles; no bounce and no discard.
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="compelling_deterrence_illegal_target"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        BounceNonlandIntent(
                            controller=controller,
                            source_ref=source_ref,
                            target_ref=announced_ref,
                            fizzled=True,
                        ),
                    ),
                )
            owner_seat = str(getattr(target, "owner", None) or controller)
            target_ref = str(getattr(target, "ref", "") or announced_ref)
            has_zombie_after = _controls_zombie_after_bouncing(
                host_or_query, controller, target_ref
            )
            if not has_zombie_after:
                # Ruling 2: No Zombie left after bounce -> bounce only, no discard.
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="compelling_deterrence_no_zombie_after_bounce"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        BounceNonlandIntent(
                            controller=controller,
                            source_ref=source_ref,
                            target_ref=target_ref,
                            expected_owner=owner_seat,
                        ),
                    ),
                )
            # Ruling 1: Returned card is included in the owner's legal discard choices.
            existing_hand = legal_owner_hand_refs(host_or_query, owner_seat)
            discard_legal_refs = tuple(sorted(set(existing_hand) | {target_ref}))
            if len(discard_legal_refs) == 1:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="compelling_deterrence_sole_card_discard"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        BounceNonlandIntent(
                            controller=controller,
                            source_ref=source_ref,
                            target_ref=target_ref,
                            expected_owner=owner_seat,
                            discard_ref=discard_legal_refs[0],
                        ),
                    ),
                )
            request = SemanticChoiceRequest(
                prompt=(
                    f"{COMPELLING_DETERRENCE_NAME}: Discard a card "
                    f"(may be the returned card {target_ref})."
                ),
                choice=ObjectChoice(
                    field_name="discard_ref",
                    legal_refs=discard_legal_refs,
                    zones=("hand",),
                    minimum=1,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": COMPELLING_DETERRENCE_NAME,
                        "capability": self.capability,
                        "controller": controller,
                        "actor": owner_seat,
                        "owner_seat": owner_seat,
                        "bounced_ref": target_ref,
                        "source_ref": source_ref,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "phase": "discard",
                        "controller": controller,
                        "source_ref": source_ref,
                        "owner_seat": owner_seat,
                        "target_ref": target_ref,
                        "legal_refs": discard_legal_refs,
                    }
                ),
            )

        legal_refs = legal_nonland_permanent_refs(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="compelling_deterrence_no_legal_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    BounceNonlandIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref="",
                        fizzled=True,
                    ),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"{COMPELLING_DETERRENCE_NAME}: Choose target nonland permanent to return.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": COMPELLING_DETERRENCE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "phase": "target",
                    "controller": controller,
                    "source_ref": source_ref,
                    "legal_refs": legal_refs,
                }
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
        phase = str(effect.get("phase") or "target")
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = set(effect.get("legal_refs") or ())

        if phase == "discard":
            owner_seat = str(effect.get("owner_seat") or request.public_context.get("owner_seat") or "")
            target_ref = str(effect.get("target_ref") or "")
            chosen_discard = _extract_single_ref(response, "discard_ref")
            if chosen_discard not in legal_refs:
                raise SemanticChoiceError(
                    f"{COMPELLING_DETERRENCE_NAME} illegal discard selection: {chosen_discard!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    BounceNonlandIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        expected_owner=owner_seat,
                        discard_ref=chosen_discard,
                    ),
                )
            )

        chosen_target = _extract_single_ref(response, "target_ref")
        if chosen_target not in legal_refs:
            raise SemanticChoiceError(
                f"{COMPELLING_DETERRENCE_NAME} illegal target selection: {chosen_target!r}"
            )
        target = _card_by_ref(host_or_query, chosen_target)
        owner_seat = str(getattr(target, "owner", None) or controller) if target else controller
        return SemanticChoiceCompletion(
            intents=(
                BounceNonlandIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=chosen_target,
                    expected_owner=owner_seat,
                ),
            )
        )


@dataclass(frozen=True)
class BounceDiscardOwnerCardChoiceHandler:
    """Standalone owner-discard step for Compelling Deterrence when chained after bounce."""

    handler_id: str = COMPELLING_DETERRENCE_DISCARD_HANDLER_ID
    operation: str = COMPELLING_DETERRENCE_DISCARD_OP
    capability: str = COMPELLING_DETERRENCE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 608.2",
        "CR 701.8",
    )
    capability_dependencies: tuple[str, ...] = (COMPELLING_DETERRENCE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        owner_seat = str(effect.get("owner_seat") or controller)
        bounced_ref = str(effect.get("bounced_ref") or "")
        has_zombie = controller_controls_zombie(host_or_query, controller)
        if not has_zombie:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="bounce_discard_no_zombie"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    OwnerDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        owner_seat=owner_seat,
                        discard_ref=None,
                        bounced_ref=bounced_ref,
                        controls_zombie_after_bounce=False,
                    ),
                ),
            )
        hand_refs = legal_owner_hand_refs(host_or_query, owner_seat)
        if not hand_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="bounce_discard_empty_hand"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    OwnerDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        owner_seat=owner_seat,
                        discard_ref=None,
                        bounced_ref=bounced_ref,
                        controls_zombie_after_bounce=True,
                    ),
                ),
            )
        if len(hand_refs) == 1:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="bounce_discard_sole_card"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    OwnerDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        owner_seat=owner_seat,
                        discard_ref=hand_refs[0],
                        bounced_ref=bounced_ref,
                        controls_zombie_after_bounce=True,
                    ),
                ),
            )
        request = SemanticChoiceRequest(
            prompt=f"{COMPELLING_DETERRENCE_NAME}: Discard a card.",
            choice=ObjectChoice(
                field_name="discard_ref",
                legal_refs=hand_refs,
                zones=("hand",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": COMPELLING_DETERRENCE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "actor": owner_seat,
                    "owner_seat": owner_seat,
                    "bounced_ref": bounced_ref,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "owner_seat": owner_seat,
                    "bounced_ref": bounced_ref,
                    "legal_refs": hand_refs,
                }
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
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        owner_seat = str(effect.get("owner_seat") or request.public_context.get("owner_seat") or "")
        bounced_ref = str(effect.get("bounced_ref") or "")
        legal_refs = set(effect.get("legal_refs") or ())
        chosen = _extract_single_ref(response, "discard_ref")
        if chosen not in legal_refs:
            raise SemanticChoiceError(
                f"{COMPELLING_DETERRENCE_NAME} illegal discard selection: {chosen!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                OwnerDiscardIntent(
                    controller=controller,
                    source_ref=source_ref,
                    owner_seat=owner_seat,
                    discard_ref=chosen,
                    bounced_ref=bounced_ref,
                    controls_zombie_after_bounce=True,
                ),
            )
        )


@dataclass(frozen=True)
class LilianasIndignationChoiceHandler:
    handler_id: str = LILIANAS_INDIGNATION_HANDLER_ID
    operation: str = LILIANAS_INDIGNATION_OP
    capability: str = LILIANAS_INDIGNATION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 608.2",
        "CR 608.2b",
        "CR 701.13",
        "CR 704.5b",
    )
    capability_dependencies: tuple[str, ...] = (LILIANAS_INDIGNATION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_value = extract_x_value(item, effect)
        legal_seats = legal_target_player_seats(host_or_query)
        announced_seat = extract_target_player_seat(item, effect)

        if announced_seat:
            if announced_seat not in legal_seats:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="lilianas_indignation_illegal_target"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        MillXDrainCreatureCountIntent(
                            controller=controller,
                            source_ref=source_ref,
                            target_seat=announced_seat,
                            x_value=x_value,
                            fizzled=True,
                        ),
                    ),
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="lilianas_indignation_announced_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    MillXDrainCreatureCountIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_seat=announced_seat,
                        x_value=x_value,
                    ),
                ),
            )

        if not legal_seats:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="lilianas_indignation_no_legal_players"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    MillXDrainCreatureCountIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_seat="",
                        x_value=x_value,
                        fizzled=True,
                    ),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"{LILIANAS_INDIGNATION_NAME}: Choose target player (X={x_value}).",
            choice=ScalarChoice(
                field_name="target_seat",
                legal_values=legal_seats,
            ),
            public_context=FrozenMap(
                {
                    "card_name": LILIANAS_INDIGNATION_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_value,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_value,
                    "legal_seats": legal_seats,
                }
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
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_value = extract_x_value(item, effect)
        legal_seats = set(effect.get("legal_seats") or legal_target_player_seats(host_or_query))
        chosen_seat = _extract_str(response, "target_seat", "target_player", "value", "choice")
        if chosen_seat not in legal_seats:
            raise SemanticChoiceError(
                f"{LILIANAS_INDIGNATION_NAME} illegal target player: {chosen_seat!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                MillXDrainCreatureCountIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_seat=chosen_seat,
                    x_value=x_value,
                ),
            )
        )


BOUNCE_DISCARD_MILL_DRAIN_CHOICE_HANDLERS = (
    CompellingDeterrenceChoiceHandler(),
    BounceDiscardOwnerCardChoiceHandler(),
    LilianasIndignationChoiceHandler(),
)


__all__ = [
    "BOUNCE_DISCARD_MILL_DRAIN_CHOICE_HANDLERS",
    "BounceDiscardOwnerCardChoiceHandler",
    "CompellingDeterrenceChoiceHandler",
    "LilianasIndignationChoiceHandler",
]
