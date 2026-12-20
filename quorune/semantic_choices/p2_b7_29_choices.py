"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-329``
(``p2-b7-29``).

1. ``FiresOfInventionRestrictionChoiceHandler`` — Evaluates and records the
   turn and two-spell-per-turn cast restriction for Fires of Invention.
2. ``FiresOfInventionFreeCastChoiceHandler`` — Offers the controller the
   optional alternative cost to cast an eligible spell (mana value <= lands
   controlled) without paying its mana cost, subject to the restriction.
3. ``LuckyCloverChoiceHandler`` — Whenever the controller casts an Adventure
   instant or sorcery spell, copies it onto the stack and lets the controller
   choose new targets for the copy.
"""

from __future__ import annotations

from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_29_runtime import (
    FIRES_FREE_CAST_CAPABILITY,
    FIRES_FREE_CAST_HANDLER_ID,
    FIRES_FREE_CAST_OP,
    FIRES_OF_INVENTION_NAME,
    FIRES_RESTRICTION_CAPABILITY,
    FIRES_RESTRICTION_HANDLER_ID,
    FIRES_RESTRICTION_OP,
    LUCKY_CLOVER_CAPABILITY,
    LUCKY_CLOVER_HANDLER_ID,
    LUCKY_CLOVER_NAME,
    LUCKY_CLOVER_OP,
    FiresOfInventionFreeCastIntent,
    FiresOfInventionRestrictionIntent,
    LuckyCloverCopyIntent,
    _resolve_adventure_spell_info,
    _resolve_is_your_turn,
    _resolve_spell_mana_value,
    _resolve_spells_cast_this_turn,
    can_cast_free_with_fires_of_invention,
    can_cast_under_fires_of_invention,
    count_controlled_lands,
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


def _extract_bool(response: Any, field_name: str) -> bool:
    if isinstance(response, bool):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "selected"):
            if key in response:
                return _extract_bool(response.get(key), field_name)
    raise SemanticChoiceError(
        f"Expected bool response for '{field_name}', got {response!r}"
    )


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
        f"Expected ref response for '{field_name}', got {type(response).__name__}"
    )


class FiresOfInventionRestrictionChoiceHandler:
    handler_id: str = FIRES_RESTRICTION_HANDLER_ID
    operation: str = FIRES_RESTRICTION_OP
    capability: str = FIRES_RESTRICTION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 101.2", "CR 601.2", "CR 604.2", "CR 613.1")
    capability_dependencies: tuple[str, ...] = (FIRES_RESTRICTION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        is_your_turn = _resolve_is_your_turn(host_or_query, controller, effect, item)
        spells_cast = _resolve_spells_cast_this_turn(host_or_query, controller, effect, item)
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["is_your_turn"] = is_your_turn
        cont["spells_cast_this_turn"] = spells_cast
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="static_cast_restriction_evaluated"),
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        is_your_turn = _resolve_is_your_turn(host_or_query, controller, effect, item)
        spells_cast = _resolve_spells_cast_this_turn(host_or_query, controller, effect, item)
        can_cast, reason = can_cast_under_fires_of_invention(
            host_or_query,
            controller,
            is_your_turn=is_your_turn,
            spells_cast_this_turn=spells_cast,
        )
        return SemanticChoiceCompletion(
            intents=(
                FiresOfInventionRestrictionIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    is_your_turn=is_your_turn,
                    spells_cast_this_turn=spells_cast,
                    can_cast=can_cast,
                    reason=reason,
                ),
            ),
            prepend_effects=(),
        )


class FiresOfInventionFreeCastChoiceHandler:
    handler_id: str = FIRES_FREE_CAST_HANDLER_ID
    operation: str = FIRES_FREE_CAST_OP
    capability: str = FIRES_FREE_CAST_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 118.9", "CR 202.3", "CR 601.2b", "CR 604.2")
    capability_dependencies: tuple[str, ...] = (FIRES_FREE_CAST_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        ctx = getattr(item, "context", None)
        ctx_map = ctx if isinstance(ctx, Mapping) else {}
        card_ref = str(effect.get("card_ref") or ctx_map.get("card_ref") or "")
        mana_value = _resolve_spell_mana_value(host_or_query, effect, item)
        land_count = (
            int(effect["land_count"])
            if isinstance(effect.get("land_count"), int)
            and not isinstance(effect.get("land_count"), bool)
            else count_controlled_lands(host_or_query, controller)
        )
        is_your_turn = _resolve_is_your_turn(host_or_query, controller, effect, item)
        spells_cast = _resolve_spells_cast_this_turn(host_or_query, controller, effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["card_ref"] = card_ref
        if mana_value is not None:
            cont["mana_value"] = mana_value
        cont["land_count"] = land_count
        cont["is_your_turn"] = is_your_turn
        cont["spells_cast_this_turn"] = spells_cast

        if mana_value is None:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_spell_candidate"),
                continuation_effect=FrozenMap(cont),
            )
        allowed, reason = can_cast_free_with_fires_of_invention(
            host_or_query,
            controller,
            mana_value,
            is_your_turn=is_your_turn,
            spells_cast_this_turn=spells_cast,
            land_count=land_count,
        )
        if not allowed:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason=str(reason or "not_eligible")),
                continuation_effect=FrozenMap(cont),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{FIRES_OF_INVENTION_NAME}: cast {card_ref or 'spell'} "
                f"(MV {int(mana_value) if float(mana_value).is_integer() else mana_value} "
                f"<= {land_count} lands) without paying its mana cost?"
            ),
            choice=ScalarChoice(
                field_name="cast_without_paying",
                legal_values=(True, False),
            ),
            public_context=FrozenMap(
                {
                    "card_name": FIRES_OF_INVENTION_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "card_ref": card_ref,
                    "mana_value": mana_value,
                    "land_count": land_count,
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
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        ctx = getattr(item, "context", None)
        ctx_map = ctx if isinstance(ctx, Mapping) else {}
        card_ref = str(effect.get("card_ref") or ctx_map.get("card_ref") or "")
        mana_value = _resolve_spell_mana_value(host_or_query, effect, item)
        land_count = (
            int(effect["land_count"])
            if isinstance(effect.get("land_count"), int)
            and not isinstance(effect.get("land_count"), bool)
            else count_controlled_lands(host_or_query, controller)
        )
        is_your_turn = _resolve_is_your_turn(host_or_query, controller, effect, item)
        spells_cast = _resolve_spells_cast_this_turn(host_or_query, controller, effect, item)

        if mana_value is None:
            return SemanticChoiceCompletion(
                intents=(
                    FiresOfInventionFreeCastIntent(
                        controller=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        card_ref=card_ref,
                        mana_value=None,
                        land_count=land_count,
                        use_free_cast=False,
                        allowed=False,
                        reason="no_spell_candidate",
                    ),
                ),
                prepend_effects=(),
            )
        allowed, reason = can_cast_free_with_fires_of_invention(
            host_or_query,
            controller,
            mana_value,
            is_your_turn=is_your_turn,
            spells_cast_this_turn=spells_cast,
            land_count=land_count,
        )
        if request is None or not allowed:
            return SemanticChoiceCompletion(
                intents=(
                    FiresOfInventionFreeCastIntent(
                        controller=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        card_ref=card_ref,
                        mana_value=mana_value,
                        land_count=land_count,
                        use_free_cast=False,
                        allowed=allowed,
                        reason=reason,
                    ),
                ),
                prepend_effects=(),
            )
        use_free_cast = _extract_bool(response, "cast_without_paying")
        return SemanticChoiceCompletion(
            intents=(
                FiresOfInventionFreeCastIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    card_ref=card_ref,
                    mana_value=mana_value,
                    land_count=land_count,
                    use_free_cast=use_free_cast,
                    allowed=True,
                    reason=None,
                ),
            ),
            prepend_effects=(),
        )


class LuckyCloverChoiceHandler:
    handler_id: str = LUCKY_CLOVER_HANDLER_ID
    operation: str = LUCKY_CLOVER_OP
    capability: str = LUCKY_CLOVER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 603.2", "CR 707.10", "CR 707.10c", "CR 715.3")
    capability_dependencies: tuple[str, ...] = (LUCKY_CLOVER_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        spell_ref, spell_label, eligible, orig_targets, legal_targets = (
            _resolve_adventure_spell_info(host_or_query, effect, item)
        )
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["spell_ref"] = spell_ref
        cont["spell_label"] = spell_label
        cont["is_adventure_eligible"] = eligible
        cont["original_targets"] = list(orig_targets)
        cont["legal_target_refs"] = list(legal_targets)

        if not eligible:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="not_adventure_instant_or_sorcery"),
                continuation_effect=FrozenMap(cont),
            )
        if not legal_targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_new_targets_available"),
                continuation_effect=FrozenMap(cont),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{LUCKY_CLOVER_NAME}: you may choose a new target for the copy "
                f"of {spell_label}."
            ),
            choice=ObjectChoice(
                field_name="new_target_ref",
                zones=("battlefield", "stack", "graveyard", "exile", "hand"),
                legal_refs=legal_targets,
                minimum=0,
                maximum=min(1, len(legal_targets)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": LUCKY_CLOVER_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "spell_ref": spell_ref,
                    "spell_label": spell_label,
                    "original_targets": orig_targets,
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
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        spell_ref, spell_label, eligible, orig_targets, _legal_targets = (
            _resolve_adventure_spell_info(host_or_query, effect, item)
        )
        base_id = str(getattr(item, "stack_id", "") or source_ref or "clover")
        copy_stack_id = f"{base_id}:lucky_clover_copy"
        copy_ref = f"{source_ref or base_id}:copy"

        if not eligible:
            return SemanticChoiceCompletion(
                intents=(
                    LuckyCloverCopyIntent(
                        controller=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        spell_ref=spell_ref,
                        spell_label=spell_label,
                        copy_stack_id=copy_stack_id,
                        copy_ref=copy_ref,
                        original_targets=orig_targets,
                        chosen_targets=(),
                        changed_targets=False,
                        copied=False,
                        reason="not_adventure_instant_or_sorcery",
                    ),
                ),
                prepend_effects=(),
            )
        if request is None:
            return SemanticChoiceCompletion(
                intents=(
                    LuckyCloverCopyIntent(
                        controller=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        spell_ref=spell_ref,
                        spell_label=spell_label,
                        copy_stack_id=copy_stack_id,
                        copy_ref=copy_ref,
                        original_targets=orig_targets,
                        chosen_targets=orig_targets,
                        changed_targets=False,
                        copied=True,
                        reason="kept_original_targets",
                    ),
                ),
                prepend_effects=(),
            )
        legal_refs = tuple(request.choice.legal_refs)
        selected = _extract_ref_tuple(response, "new_target_ref")
        if len(selected) > 1:
            raise SemanticChoiceError(
                f"Too many target refs for {LUCKY_CLOVER_NAME}: {selected!r}"
            )
        for ref in selected:
            if ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal target ref for {LUCKY_CLOVER_NAME}: {ref!r}"
                )
        chosen_targets = selected if selected else orig_targets
        changed = bool(selected and selected != orig_targets)
        return SemanticChoiceCompletion(
            intents=(
                LuckyCloverCopyIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    spell_ref=spell_ref,
                    spell_label=spell_label,
                    copy_stack_id=copy_stack_id,
                    copy_ref=copy_ref,
                    original_targets=orig_targets,
                    chosen_targets=chosen_targets,
                    changed_targets=changed,
                    copied=True,
                    reason=None,
                ),
            ),
            prepend_effects=(),
        )


P2_B7_29_CHOICE_HANDLERS: tuple[Any, ...] = (
    FiresOfInventionRestrictionChoiceHandler(),
    FiresOfInventionFreeCastChoiceHandler(),
    LuckyCloverChoiceHandler(),
)
