"""Semantic choice handlers for mass non-Eldrazi sacrifice token generation
(Emrakul's Evangel) and dual-type spell regrowth with discard and self-exile
(Shreds of Sanity).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.mass_sacrifice_and_spell_regrowth import (
    EMRAKULS_EVANGEL_CAPABILITY,
    EMRAKULS_EVANGEL_HANDLER_ID,
    EMRAKULS_EVANGEL_NAME,
    EMRAKULS_EVANGEL_OP,
    EmrakulsEvangelSacrificeTokensIntent,
    SHREDS_OF_SANITY_CAPABILITY,
    SHREDS_OF_SANITY_HANDLER_ID,
    SHREDS_OF_SANITY_NAME,
    SHREDS_OF_SANITY_OP,
    ShredsOfSanityIntent,
    hand_refs_for,
    is_graveyard_card_owned_by,
    is_instant_card,
    is_sorcery_card,
    legal_graveyard_instant_refs,
    legal_graveyard_sorcery_refs,
    legal_other_non_eldrazi_creature_refs,
)
from ..semantic_runtime.semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .semantic_choice_helpers_01 import (
    shared_extract_selected_refs_895a3c83 as _extract_selected_refs,
    shared_extract_single_ref_da9b516e as _extract_single_ref,
)


# ---------------------------------------------------------------------------
# Emrakul's Evangel
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EmrakulsEvangelChoiceHandler:
    handler_id: str = EMRAKULS_EVANGEL_HANDLER_ID
    operation: str = EMRAKULS_EVANGEL_OP
    capability: str = EMRAKULS_EVANGEL_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 111.1",
        "CR 602.2",
        "CR 701.21",
    )
    capability_dependencies: tuple[str, ...] = (EMRAKULS_EVANGEL_CAPABILITY,)

    def _validate_selected(
        self,
        chosen: tuple[str, ...],
        legal_refs: tuple[str, ...],
    ) -> tuple[str, ...]:
        legal_set = set(legal_refs)
        seen: set[str] = set()
        out: list[str] = []
        for ref in chosen:
            if not ref:
                continue
            if ref in seen:
                raise SemanticChoiceError(
                    f"{EMRAKULS_EVANGEL_NAME}: duplicate sacrifice ref {ref!r}"
                )
            if ref not in legal_set:
                raise SemanticChoiceError(
                    f"{EMRAKULS_EVANGEL_NAME}: illegal sacrifice ref {ref!r} (must be another non-Eldrazi creature you control)"
                )
            seen.add(ref)
            out.append(ref)
        return tuple(out)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_other_non_eldrazi_creature_refs(
            host_or_query, controller, source_ref
        )

        if "additional_sacrifice_refs" in effect:
            raw = effect.get("additional_sacrifice_refs")
            if not isinstance(raw, (list, tuple)):
                raise SemanticChoiceError(
                    f"{EMRAKULS_EVANGEL_NAME}: additional_sacrifice_refs must be a sequence"
                )
            chosen = self._validate_selected(
                tuple(str(r) for r in raw if r is not None and str(r)),
                legal_refs,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="emrakuls_evangel_explicit_sacrifices"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    EmrakulsEvangelSacrificeTokensIntent(
                        controller=controller,
                        source_ref=source_ref,
                        additional_sacrifice_refs=chosen,
                    ),
                ),
            )

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="emrakuls_evangel_no_other_non_eldrazi_creatures"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    EmrakulsEvangelSacrificeTokensIntent(
                        controller=controller,
                        source_ref=source_ref,
                        additional_sacrifice_refs=(),
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["legal_refs"] = legal_refs

        request = SemanticChoiceRequest(
            prompt=(
                f"{EMRAKULS_EVANGEL_NAME}: Choose any number of other non-Eldrazi "
                "creatures you control to sacrifice along with Emrakul's Evangel."
            ),
            choice=ObjectChoice(
                field_name="additional_sacrifice_refs",
                legal_refs=legal_refs,
                min_count=0,
                max_count=len(legal_refs),
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        raw_legal = continuation_effect.get("legal_refs") or ()
        legal_refs = tuple(str(r) for r in raw_legal if str(r))
        chosen = self._validate_selected(
            _extract_selected_refs(response, "additional_sacrifice_refs"),
            legal_refs,
        )
        return SemanticChoiceCompletion(
            intents=(
                EmrakulsEvangelSacrificeTokensIntent(
                    controller=controller,
                    source_ref=source_ref,
                    additional_sacrifice_refs=chosen,
                ),
            ),
            continuation=None,
        )


# ---------------------------------------------------------------------------
# Shreds of Sanity
# ---------------------------------------------------------------------------


def _shreds_discard_candidates(
    host_or_query: Any,
    controller: str,
    instant_target_ref: str,
    sorcery_target_ref: str,
) -> tuple[str, ...]:
    hand = list(hand_refs_for(host_or_query, controller))
    seen = set(hand)
    for ref in (instant_target_ref, sorcery_target_ref):
        if ref and ref not in seen:
            card = _card_by_ref(host_or_query, ref)
            if card is not None and is_graveyard_card_owned_by(card, controller):
                seen.add(ref)
                hand.append(ref)
    hand.sort()
    return tuple(hand)


def _shreds_still_legal_target_refs(
    host_or_query: Any,
    controller: str,
    instant_target_ref: str,
    sorcery_target_ref: str,
) -> tuple[str, str]:
    valid_inst = ""
    if instant_target_ref:
        card = _card_by_ref(host_or_query, instant_target_ref)
        if (
            card is not None
            and is_graveyard_card_owned_by(card, controller)
            and is_instant_card(host_or_query, card)
        ):
            valid_inst = instant_target_ref
    valid_sorc = ""
    if sorcery_target_ref:
        card = _card_by_ref(host_or_query, sorcery_target_ref)
        if (
            card is not None
            and is_graveyard_card_owned_by(card, controller)
            and is_sorcery_card(host_or_query, card)
        ):
            valid_sorc = sorcery_target_ref
    return valid_inst, valid_sorc


@dataclass(frozen=True)
class ShredsOfSanityChoiceHandler:
    handler_id: str = SHREDS_OF_SANITY_HANDLER_ID
    operation: str = SHREDS_OF_SANITY_OP
    capability: str = SHREDS_OF_SANITY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 608.2b",
        "CR 701.8",
        "CR 406",
    )
    capability_dependencies: tuple[str, ...] = (SHREDS_OF_SANITY_CAPABILITY,)

    def _advance(
        self,
        host_or_query: Any,
        *,
        controller: str,
        source_ref: str,
        instant_decided: bool,
        instant_target_ref: str,
        sorcery_decided: bool,
        sorcery_target_ref: str,
        discard_ref: str,
        discard_provided: bool,
        had_targets_override: bool | None = None,
    ) -> SemanticChoicePreparation | SemanticChoiceCompletion:
        if not instant_decided:
            legal_inst = legal_graveyard_instant_refs(host_or_query, controller)
            if legal_inst:
                return SemanticChoicePreparation(
                    request=SemanticChoiceRequest(
                        prompt=(
                            f"{SHREDS_OF_SANITY_NAME}: Choose up to one target instant "
                            "card in your graveyard to return to your hand."
                        ),
                        choice=ObjectChoice(
                            field_name="instant_target_ref",
                            legal_refs=legal_inst,
                            min_count=0,
                            max_count=1,
                        ),
                    ),
                    auto_continue=None,
                    continuation_effect=FrozenMap(
                        {
                            "phase": "select_instant",
                            "controller": controller,
                            "source_ref": source_ref,
                            "legal_instant_refs": legal_inst,
                            "sorcery_decided": sorcery_decided,
                            "sorcery_target_ref": sorcery_target_ref,
                            "discard_ref": discard_ref,
                            "discard_provided": discard_provided,
                        }
                    ),
                    preparation_intents=(),
                )
            instant_decided = True
            instant_target_ref = ""

        if not sorcery_decided:
            legal_sorc = legal_graveyard_sorcery_refs(host_or_query, controller)
            if legal_sorc:
                return SemanticChoicePreparation(
                    request=SemanticChoiceRequest(
                        prompt=(
                            f"{SHREDS_OF_SANITY_NAME}: Choose up to one target sorcery "
                            "card in your graveyard to return to your hand."
                        ),
                        choice=ObjectChoice(
                            field_name="sorcery_target_ref",
                            legal_refs=legal_sorc,
                            min_count=0,
                            max_count=1,
                        ),
                    ),
                    auto_continue=None,
                    continuation_effect=FrozenMap(
                        {
                            "phase": "select_sorcery",
                            "controller": controller,
                            "source_ref": source_ref,
                            "instant_target_ref": instant_target_ref,
                            "legal_sorcery_refs": legal_sorc,
                            "discard_ref": discard_ref,
                            "discard_provided": discard_provided,
                        }
                    ),
                    preparation_intents=(),
                )
            sorcery_decided = True
            sorcery_target_ref = ""

        had_targets = (
            bool(had_targets_override)
            if had_targets_override is not None
            else bool(instant_target_ref or sorcery_target_ref)
        )
        valid_inst, valid_sorc = _shreds_still_legal_target_refs(
            host_or_query, controller, instant_target_ref, sorcery_target_ref
        )
        if had_targets and not valid_inst and not valid_sorc:
            intent = ShredsOfSanityIntent(
                controller=controller,
                source_ref=source_ref,
                instant_target_ref=instant_target_ref,
                sorcery_target_ref=sorcery_target_ref,
                discard_ref="",
                had_targets=True,
                fizzled=True,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="shreds_of_sanity_all_targets_illegal"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        discard_candidates = _shreds_discard_candidates(
            host_or_query, controller, valid_inst, valid_sorc
        )
        if discard_provided:
            if discard_ref and discard_ref not in discard_candidates:
                raise SemanticChoiceError(
                    f"{SHREDS_OF_SANITY_NAME}: illegal discard_ref {discard_ref!r}"
                )
            if not discard_ref and discard_candidates:
                raise SemanticChoiceError(
                    f"{SHREDS_OF_SANITY_NAME}: must discard a card when hand is non-empty"
                )
            intent = ShredsOfSanityIntent(
                controller=controller,
                source_ref=source_ref,
                instant_target_ref=instant_target_ref,
                sorcery_target_ref=sorcery_target_ref,
                discard_ref=discard_ref,
                had_targets=had_targets,
                fizzled=False,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="shreds_of_sanity_explicit_discard"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        if not discard_candidates:
            intent = ShredsOfSanityIntent(
                controller=controller,
                source_ref=source_ref,
                instant_target_ref=instant_target_ref,
                sorcery_target_ref=sorcery_target_ref,
                discard_ref="",
                had_targets=had_targets,
                fizzled=False,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="shreds_of_sanity_no_cards_to_discard"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{SHREDS_OF_SANITY_NAME}: Discard a card.",
                choice=ObjectChoice(
                    field_name="discard_ref",
                    legal_refs=discard_candidates,
                    min_count=1,
                    max_count=1,
                ),
            ),
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "phase": "discard",
                    "controller": controller,
                    "source_ref": source_ref,
                    "instant_target_ref": instant_target_ref,
                    "sorcery_target_ref": sorcery_target_ref,
                    "had_targets": had_targets,
                    "discard_candidates": discard_candidates,
                }
            ),
            preparation_intents=(),
        )

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets_explicit = bool(effect.get("targets_explicit"))
        instant_decided = targets_explicit or ("instant_target_ref" in effect)
        sorcery_decided = targets_explicit or ("sorcery_target_ref" in effect)
        instant_target_ref = str(effect.get("instant_target_ref") or "")
        sorcery_target_ref = str(effect.get("sorcery_target_ref") or "")
        discard_provided = "discard_ref" in effect
        discard_ref = str(effect.get("discard_ref") or "")
        had_targets_override = (
            bool(effect["had_targets"]) if "had_targets" in effect else None
        )
        result = self._advance(
            host_or_query,
            controller=controller,
            source_ref=source_ref,
            instant_decided=instant_decided,
            instant_target_ref=instant_target_ref,
            sorcery_decided=sorcery_decided,
            sorcery_target_ref=sorcery_target_ref,
            discard_ref=discard_ref,
            discard_provided=discard_provided,
            had_targets_override=had_targets_override,
        )
        assert isinstance(result, SemanticChoicePreparation)
        return result

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        phase = str(continuation_effect.get("phase") or "")
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")

        if phase == "select_instant":
            legal = {str(r) for r in (continuation_effect.get("legal_instant_refs") or ())}
            chosen = _extract_single_ref(response, "instant_target_ref")
            if chosen and chosen not in legal:
                raise SemanticChoiceError(
                    f"{SHREDS_OF_SANITY_NAME}: illegal instant_target_ref {chosen!r}"
                )
            next_step = self._advance(
                host_or_query,
                controller=controller,
                source_ref=source_ref,
                instant_decided=True,
                instant_target_ref=chosen,
                sorcery_decided=bool(continuation_effect.get("sorcery_decided")),
                sorcery_target_ref=str(continuation_effect.get("sorcery_target_ref") or ""),
                discard_ref=str(continuation_effect.get("discard_ref") or ""),
                discard_provided=bool(continuation_effect.get("discard_provided")),
            )
            assert isinstance(next_step, SemanticChoicePreparation)
            if next_step.request is None:
                return SemanticChoiceCompletion(
                    intents=next_step.preparation_intents,
                    continuation=None,
                )
            return SemanticChoiceCompletion(
                intents=(),
                continuation=SemanticChoiceContinuation(
                    request=next_step.request,
                    continuation_effect=next_step.continuation_effect,
                ),
            )

        if phase == "select_sorcery":
            legal = {str(r) for r in (continuation_effect.get("legal_sorcery_refs") or ())}
            chosen = _extract_single_ref(response, "sorcery_target_ref")
            if chosen and chosen not in legal:
                raise SemanticChoiceError(
                    f"{SHREDS_OF_SANITY_NAME}: illegal sorcery_target_ref {chosen!r}"
                )
            next_step = self._advance(
                host_or_query,
                controller=controller,
                source_ref=source_ref,
                instant_decided=True,
                instant_target_ref=str(continuation_effect.get("instant_target_ref") or ""),
                sorcery_decided=True,
                sorcery_target_ref=chosen,
                discard_ref=str(continuation_effect.get("discard_ref") or ""),
                discard_provided=bool(continuation_effect.get("discard_provided")),
            )
            assert isinstance(next_step, SemanticChoicePreparation)
            if next_step.request is None:
                return SemanticChoiceCompletion(
                    intents=next_step.preparation_intents,
                    continuation=None,
                )
            return SemanticChoiceCompletion(
                intents=(),
                continuation=SemanticChoiceContinuation(
                    request=next_step.request,
                    continuation_effect=next_step.continuation_effect,
                ),
            )

        if phase == "discard":
            candidates = {
                str(r) for r in (continuation_effect.get("discard_candidates") or ())
            }
            chosen = _extract_single_ref(response, "discard_ref")
            if not chosen or chosen not in candidates:
                raise SemanticChoiceError(
                    f"{SHREDS_OF_SANITY_NAME}: illegal discard_ref {chosen!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    ShredsOfSanityIntent(
                        controller=controller,
                        source_ref=source_ref,
                        instant_target_ref=str(
                            continuation_effect.get("instant_target_ref") or ""
                        ),
                        sorcery_target_ref=str(
                            continuation_effect.get("sorcery_target_ref") or ""
                        ),
                        discard_ref=chosen,
                        had_targets=bool(continuation_effect.get("had_targets")),
                        fizzled=False,
                    ),
                ),
                continuation=None,
            )

        raise SemanticChoiceError(
            f"{SHREDS_OF_SANITY_NAME}: unknown choice phase {phase!r}"
        )


MASS_SACRIFICE_AND_SPELL_REGROWTH_CHOICE_HANDLERS: tuple[Any, ...] = (
    EmrakulsEvangelChoiceHandler(),
    ShredsOfSanityChoiceHandler(),
)


def register_mass_sacrifice_and_spell_regrowth_choices(registry: Any) -> None:
    """Register Emrakul's Evangel and Shreds of Sanity choice handlers."""
    for handler in MASS_SACRIFICE_AND_SPELL_REGROWTH_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "EmrakulsEvangelChoiceHandler",
    "MASS_SACRIFICE_AND_SPELL_REGROWTH_CHOICE_HANDLERS",
    "ShredsOfSanityChoiceHandler",
    "register_mass_sacrifice_and_spell_regrowth_choices",
)
