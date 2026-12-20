"""Semantic choice handlers for Surgical Extraction (choose any number of
matching named copies from the targeted card owner's graveyard, hand, and
library to exile, then shuffle) and Flowering Lumberknot (static combat gate
requiring a paired creature with soulbond when attackers/blockers are declared).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.graveyard_named_copy_exile_and_soulbond_attack_block_gate import (
    FLOWERING_LUMBERKNOT_CAPABILITY,
    FLOWERING_LUMBERKNOT_HANDLER_ID,
    FLOWERING_LUMBERKNOT_NAME,
    FLOWERING_LUMBERKNOT_OP,
    FloweringLumberknotGateIntent,
    SURGICAL_EXTRACTION_CAPABILITY,
    SURGICAL_EXTRACTION_HANDLER_ID,
    SURGICAL_EXTRACTION_NAME,
    SURGICAL_EXTRACTION_OP,
    SURGICAL_EXTRACTION_SEARCH_ZONES,
    SurgicalExtractionIntent,
    _card_name,
    _card_zone_owner,
    evaluate_lumberknot_gate,
    is_basic_land_card,
    is_legal_surgical_extraction_target,
    legal_surgical_extraction_target_refs,
    matching_copy_refs_in_owner_zones,
    validate_phyrexian_payment_mode,
)
from ..semantic_runtime.semantic_runtime_helpers_01 import (
    shared_resolve_state_87928090 as _resolve_state,
)
from ..semantic_runtime.semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_refs_list(response: Any, field_name: str) -> tuple[str, ...]:
    if isinstance(response, Mapping):
        raw = response.get(field_name)
    else:
        raw = getattr(response, field_name, None)
    if raw is None:
        return ()
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if isinstance(raw, (list, tuple)):
        return tuple(str(x) for x in raw if str(x))
    raise SemanticChoiceError(f"Invalid ref list for {field_name!r}: {raw!r}")


def _extract_single_ref(response: Any, field_name: str) -> str:
    refs = _extract_refs_list(response, field_name)
    if len(refs) > 1:
        raise SemanticChoiceError(
            f"Expected at most one ref for {field_name!r}, got {len(refs)}"
        )
    return refs[0] if refs else ""


def _resolve_controller(context: Any, raw_effect: Mapping[str, Any]) -> str:
    val = (
        raw_effect.get("player")
        or getattr(context, "actor", None)
        or getattr(context, "controller", None)
        or ""
    )
    if isinstance(val, str) and val and not val.startswith("$"):
        return val
    return str(getattr(context, "actor", None) or getattr(context, "controller", None) or "")


def _resolve_source_ref(context: Any, raw_effect: Mapping[str, Any]) -> str:
    return str(
        raw_effect.get("source_ref")
        or getattr(context, "source_ref", None)
        or ""
    )


def _resolve_target_ref(context: Any, raw_effect: Mapping[str, Any]) -> str:
    explicit = raw_effect.get("target_ref") or raw_effect.get("target_card_ref") or ""
    if explicit:
        return str(explicit)
    targets = getattr(context, "targets", None) or ()
    if targets:
        return str(targets[0])
    ctx_map = getattr(context, "context", None)
    if isinstance(ctx_map, Mapping):
        t = ctx_map.get("target_ref") or ""
        if t:
            return str(t)
    return ""


@dataclass(frozen=True)
class SurgicalExtractionChoiceHandler:
    """Choice handler for Surgical Extraction.

    Supports both:
    - Private search of the targeted card owner's graveyard, hand, and library
      for ANY number (0..N) of cards with the same name as the target.
    - Explicit fizzle (no search, no shuffle) if the target left the graveyard
      or is a basic land card.
    - Target selection step when no target_ref is pre-bound on raw_effect.
    """

    handler_id: str = SURGICAL_EXTRACTION_HANDLER_ID
    operation: str = SURGICAL_EXTRACTION_OP
    schema_version: int = 1
    capability_dependencies: tuple[str, ...] = (SURGICAL_EXTRACTION_CAPABILITY,)
    rule_references: tuple[str, ...] = (
        "107.4f",
        "205.4c",
        "406.1",
        "608.2b",
        "701.13a",
        "701.23a",
        "701.24a",
    )

    def prepare(
        self,
        host: Any,
        context: Any,
        raw_effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        state = _resolve_state(host)
        if state is None:
            raise SemanticChoiceError(f"{SURGICAL_EXTRACTION_NAME}: missing game state")

        controller = _resolve_controller(context, raw_effect)
        source_ref = _resolve_source_ref(context, raw_effect)
        payment_mode_raw = str(raw_effect.get("phyrexian_payment_mode") or "mana")
        try:
            payment_mode = validate_phyrexian_payment_mode(host, controller, payment_mode_raw)
        except Exception as exc:
            raise SemanticChoiceError(str(exc)) from exc

        target_ref = _resolve_target_ref(context, raw_effect)

        # If no target was pre-bound, offer legal nonbasic graveyard targets.
        if not target_ref:
            legal_targets = legal_surgical_extraction_target_refs(host)
            if not legal_targets:
                cont = FrozenMap(
                    {
                        "op": self.operation,
                        "step": "fizzled",
                        "controller": controller,
                        "source_ref": source_ref,
                        "target_ref": "",
                        "target_owner": "",
                        "target_name": "",
                        "phyrexian_payment_mode": payment_mode,
                    }
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=cont,
                    preparation_intents=(),
                    auto_continue=AutoContinue(reason="no_legal_target"),
                )
            choice = ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_targets,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
                visibility="public",
            )
            request = SemanticChoiceRequest(
                prompt=f"{SURGICAL_EXTRACTION_NAME}: choose target card in a graveyard other than a basic land card.",
                choice=choice,
                public_context=FrozenMap(
                    {
                        "card": SURGICAL_EXTRACTION_NAME,
                        "controller": controller,
                        "source_ref": source_ref,
                        "step": "choose_target",
                    }
                ),
                simultaneous_actors=(),
            )
            cont = FrozenMap(
                {
                    "op": self.operation,
                    "step": "choose_target",
                    "controller": controller,
                    "source_ref": source_ref,
                    "phyrexian_payment_mode": payment_mode,
                }
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=cont,
                preparation_intents=(),
                auto_continue=None,
            )

        # Target was specified: verify it is still legal (in a graveyard & not a basic land).
        if not is_legal_surgical_extraction_target(host, target_ref):
            card = _card_by_ref(host, target_ref)
            reason = (
                "target_is_basic_land"
                if (card is not None and is_basic_land_card(host, card))
                else "target_no_longer_in_graveyard"
            )
            cont = FrozenMap(
                {
                    "op": self.operation,
                    "step": "fizzled",
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "target_owner": "",
                    "target_name": "",
                    "phyrexian_payment_mode": payment_mode,
                    "fizzle_reason": reason,
                }
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                preparation_intents=(),
                auto_continue=AutoContinue(reason=reason),
            )

        target_card = _card_by_ref(host, target_ref)
        target_owner, _zone = _card_zone_owner(state, target_card)
        target_name = _card_name(host, target_card)
        matching_refs = matching_copy_refs_in_owner_zones(host, target_owner, target_name)

        choice = ObjectChoice(
            field_name="selected_refs",
            legal_refs=matching_refs,
            zones=SURGICAL_EXTRACTION_SEARCH_ZONES,
            minimum=0,
            maximum=len(matching_refs),
            visibility="actor_private",
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{SURGICAL_EXTRACTION_NAME}: search {target_owner}'s graveyard, hand, and "
                f"library for any number of cards named {target_name!r} to exile."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card": SURGICAL_EXTRACTION_NAME,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "target_owner": target_owner,
                    "target_name": target_name,
                    "search_zones": SURGICAL_EXTRACTION_SEARCH_ZONES,
                    "step": "select_copies",
                }
            ),
            simultaneous_actors=(),
        )
        cont = FrozenMap(
            {
                "op": self.operation,
                "step": "select_copies",
                "controller": controller,
                "source_ref": source_ref,
                "target_ref": target_ref,
                "target_owner": target_owner,
                "target_name": target_name,
                "legal_refs": matching_refs,
                "phyrexian_payment_mode": payment_mode,
            }
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=cont,
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        host: Any,
        context: Any,
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        cont = getattr(context, "continuation_effect", None)
        if not isinstance(cont, Mapping):
            cont = {}
        step = str(cont.get("step") or "select_copies")
        controller = str(cont.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(cont.get("source_ref") or getattr(context, "source_ref", "") or "")
        payment_mode = str(cont.get("phyrexian_payment_mode") or "mana")

        if step == "fizzled":
            intent = SurgicalExtractionIntent(
                controller=controller,
                source_ref=source_ref,
                target_ref=str(cont.get("target_ref") or ""),
                target_owner=str(cont.get("target_owner") or ""),
                target_name=str(cont.get("target_name") or ""),
                selected_refs=(),
                fizzled=True,
                phyrexian_payment_mode=payment_mode,
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=(), repeat_effect=None)

        if step == "choose_target":
            chosen_target = _extract_single_ref(response, "target_ref")
            if request is not None and request.choice is not None:
                legal = set(getattr(request.choice, "legal_refs", ()))
                if chosen_target not in legal:
                    raise SemanticChoiceError(
                        f"{SURGICAL_EXTRACTION_NAME}: illegal target ref {chosen_target!r}"
                    )
            next_effect = FrozenMap(
                {
                    "op": self.operation,
                    "player": controller,
                    "source_ref": source_ref,
                    "target_ref": chosen_target,
                    "phyrexian_payment_mode": payment_mode,
                }
            )
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(next_effect,),
                repeat_effect=None,
            )

        # select_copies step
        selected = _extract_refs_list(response, "selected_refs")
        if request is not None and request.choice is not None:
            legal = set(getattr(request.choice, "legal_refs", ()))
        else:
            legal = set(cont.get("legal_refs") or ())
        for ref in selected:
            if ref not in legal:
                raise SemanticChoiceError(
                    f"{SURGICAL_EXTRACTION_NAME}: illegal copy selection {ref!r}; "
                    f"must be a matching card in the target owner's graveyard, hand, or library"
                )
        deduped: list[str] = []
        seen: set[str] = set()
        for ref in selected:
            if ref not in seen:
                seen.add(ref)
                deduped.append(ref)

        intent = SurgicalExtractionIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=str(cont.get("target_ref") or ""),
            target_owner=str(cont.get("target_owner") or ""),
            target_name=str(cont.get("target_name") or ""),
            selected_refs=tuple(deduped),
            fizzled=False,
            phyrexian_payment_mode=payment_mode,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=(), repeat_effect=None)


@dataclass(frozen=True)
class FloweringLumberknotGateChoiceHandler:
    """Static combat restriction gate handler for Flowering Lumberknot.

    Evaluates whether Flowering Lumberknot is currently paired with a creature
    that has soulbond when attackers or blockers are declared.
    """

    handler_id: str = FLOWERING_LUMBERKNOT_HANDLER_ID
    operation: str = FLOWERING_LUMBERKNOT_OP
    schema_version: int = 1
    capability_dependencies: tuple[str, ...] = (FLOWERING_LUMBERKNOT_CAPABILITY,)
    rule_references: tuple[str, ...] = (
        "508.1c",
        "509.1b",
        "702.95a",
        "702.95b",
        "702.95d",
    )

    def prepare(
        self,
        host: Any,
        context: Any,
        raw_effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = _resolve_controller(context, raw_effect)
        source_ref = _resolve_source_ref(context, raw_effect)
        action_type = str(raw_effect.get("action_type") or "declare_attack").strip().casefold()

        source_card = _card_by_ref(host, source_ref) if source_ref else None
        try:
            allowed, reason, partner_ref, paired, partner_has_sb = evaluate_lumberknot_gate(
                host,
                source_card,
                action_type=action_type,
            )
        except Exception as exc:
            raise SemanticChoiceError(str(exc)) from exc

        intent = FloweringLumberknotGateIntent(
            controller=controller,
            source_ref=source_ref,
            action_type=action_type,
            partner_ref=partner_ref,
            paired=paired,
            partner_has_soulbond=partner_has_sb,
            allowed=allowed,
            reason=reason,
        )
        cont = FrozenMap(
            {
                "op": self.operation,
                "controller": controller,
                "source_ref": source_ref,
                "action_type": action_type,
                "partner_ref": partner_ref,
                "paired": paired,
                "partner_has_soulbond": partner_has_sb,
                "allowed": allowed,
                "reason": reason,
            }
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=cont,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(reason=reason),
        )

    def complete(
        self,
        host: Any,
        context: Any,
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        cont = getattr(context, "continuation_effect", None)
        if not isinstance(cont, Mapping):
            cont = {}
        intent = FloweringLumberknotGateIntent(
            controller=str(cont.get("controller") or getattr(context, "actor", "") or ""),
            source_ref=str(cont.get("source_ref") or getattr(context, "source_ref", "") or ""),
            action_type=str(cont.get("action_type") or "declare_attack"),
            partner_ref=str(cont.get("partner_ref") or ""),
            paired=bool(cont.get("paired", False)),
            partner_has_soulbond=bool(cont.get("partner_has_soulbond", False)),
            allowed=bool(cont.get("allowed", False)),
            reason=str(cont.get("reason") or ""),
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=(), repeat_effect=None)


GRAVEYARD_NAMED_COPY_EXILE_AND_SOULBOND_ATTACK_BLOCK_GATE_CHOICE_HANDLERS: tuple[Any, ...] = (
    SurgicalExtractionChoiceHandler(),
    FloweringLumberknotGateChoiceHandler(),
)

__all__ = [
    "FloweringLumberknotGateChoiceHandler",
    "GRAVEYARD_NAMED_COPY_EXILE_AND_SOULBOND_ATTACK_BLOCK_GATE_CHOICE_HANDLERS",
    "SurgicalExtractionChoiceHandler",
]
