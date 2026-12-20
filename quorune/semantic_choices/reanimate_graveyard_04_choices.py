"""Consolidated P2 Stage B choices module: reanimate_graveyard_04_choices.

Bundles: p2_b6_46_choices, p2_b7_16_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.reanimate_graveyard_miraculous_ob_runtime import (
    MIRACULOUS_RECOVERY_CAPABILITY,
    MIRACULOUS_RECOVERY_HANDLER_ID,
    MIRACULOUS_RECOVERY_NAME,
    MIRACULOUS_RECOVERY_OP,
    OB_NIXILISS_CRUELTY_CAPABILITY,
    OB_NIXILISS_CRUELTY_HANDLER_ID,
    OB_NIXILISS_CRUELTY_NAME,
    OB_NIXILISS_CRUELTY_OP,
    MiraculousRecoveryIntent,
    ObNixilissCrueltyIntent,
    _current_turn_sequence,
    legal_battlefield_creatures,
    legal_own_graveyard_creatures,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.reanimate_graveyard_03_runtime import (
    OBLIVIONS_HUNGER_CAPABILITY,
    OBLIVIONS_HUNGER_HANDLER_ID,
    OBLIVIONS_HUNGER_NAME,
    OBLIVIONS_HUNGER_OP,
    WIZARDS_SPELLBOOK_BRANCH_ALL_FREE,
    WIZARDS_SPELLBOOK_CAPABILITY,
    WIZARDS_SPELLBOOK_HANDLER_ID,
    WIZARDS_SPELLBOOK_NAME,
    WIZARDS_SPELLBOOK_OP,
    OblivionsHungerIntent,
    WizardsSpellbookIntent,
    _card_by_ref,
    wizards_spellbook_alt_cost,
    wizards_spellbook_branch,
    wizards_spellbook_exiled_refs,
    wizards_spellbook_is_legal_target,
    wizards_spellbook_roll,
)


# === p2_b6_46_choices ===
def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if (
        isinstance(response, (list, tuple))
        and len(response) == 1
        and isinstance(response[0], str)
    ):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "object_ref",
            "creature_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
            "target",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Unsupported single-ref response: {type(response).__name__}"
    )


@dataclass(frozen=True)
class MiraculousRecoveryChoiceHandler:
    handler_id: str = MIRACULOUS_RECOVERY_HANDLER_ID
    operation: str = MIRACULOUS_RECOVERY_OP
    capability: str = MIRACULOUS_RECOVERY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 400.7", "CR 608.2", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (MIRACULOUS_RECOVERY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        targets = legal_own_graveyard_creatures(host_or_query, controller)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{MIRACULOUS_RECOVERY_NAME}: Choose target creature card in your graveyard.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=targets,
                zones=("graveyard",),
                minimum=1,
                maximum=min(1, len(targets)),
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": MIRACULOUS_RECOVERY_NAME,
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
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        target_ref = _extract_single_ref(response, "target_ref")
        legal = set(legal_own_graveyard_creatures(host_or_query, controller))
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for Miraculous Recovery: {target_ref}"
            )
        intent = MiraculousRecoveryIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class ObNixilissCrueltyChoiceHandler:
    handler_id: str = OB_NIXILISS_CRUELTY_HANDLER_ID
    operation: str = OB_NIXILISS_CRUELTY_OP
    capability: str = OB_NIXILISS_CRUELTY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 608.2b", "CR 613.4c", "CR 614.1a")
    capability_dependencies: tuple[str, ...] = (OB_NIXILISS_CRUELTY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        targets = legal_battlefield_creatures(host_or_query)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{OB_NIXILISS_CRUELTY_NAME}: Choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=targets,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(targets)),
                controller_relation="any",
            ),
            public_context=FrozenMap(
                {
                    "card_name": OB_NIXILISS_CRUELTY_NAME,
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
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        target_ref = _extract_single_ref(response, "target_ref")
        legal = set(legal_battlefield_creatures(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for Ob Nixilis's Cruelty: {target_ref}"
            )
        turn_seq = _current_turn_sequence(host_or_query)
        intent = ObNixilissCrueltyIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_46_CHOICE_HANDLERS: tuple[Any, ...] = (
    MiraculousRecoveryChoiceHandler(),
    ObNixilissCrueltyChoiceHandler(),
)


# === p2_b7_16_choices ===
def _extract_ref_tuple(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        if all(isinstance(r, str) for r in response):
            return tuple(r for r in response if r)
        raise SemanticChoiceError(
            f"Expected list of string refs for '{field_name}', got {response!r}"
        )
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_ref_tuple(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected object ref list for '{field_name}', got {response!r}"
    )


@dataclass(frozen=True)
class WizardsSpellbookChoiceHandler:
    handler_id: str = WIZARDS_SPELLBOOK_HANDLER_ID
    operation: str = WIZARDS_SPELLBOOK_OP
    capability: str = WIZARDS_SPELLBOOK_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 307.5",
        "CR 400.7",
        "CR 406.1",
        "CR 602.2",
        "CR 607.2a",
        "CR 706.1",
        "CR 706.2",
        "CR 707.12",
    )
    capability_dependencies: tuple[str, ...] = (WIZARDS_SPELLBOOK_CAPABILITY,)

    def _resolve_roll(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        controller: str,
        source_ref: str,
    ) -> int:
        override = effect.get("d20_roll_override")
        if override is None:
            item_ctx = getattr(item, "context", None)
            if isinstance(item_ctx, Mapping):
                override = item_ctx.get("d20_roll_override")
        if override is not None:
            if type(override) is not int or not (1 <= override <= 20):
                raise SemanticChoiceError(
                    f"{WIZARDS_SPELLBOOK_NAME} d20_roll_override must be int in 1..20, got {override!r}"
                )
            return override
        stack_ref = str(getattr(item, "ref", "") or "")
        occ = wizards_spellbook_roll(
            host_or_query,
            actor=controller,
            source_ref=source_ref,
            stack_ref=stack_ref,
        )
        return int(occ.results[0])

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(
            effect.get("target_ref") or effect.get("target_card_ref") or ""
        )
        target_card = _card_by_ref(host_or_query, target_ref) if target_ref else None
        if not wizards_spellbook_is_legal_target(host_or_query, target_card):
            intent = WizardsSpellbookIntent(
                controller=controller,
                source_ref=source_ref,
                target_ref=target_ref,
                target_legal=False,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="wizards_spellbook_no_legal_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        roll = self._resolve_roll(host_or_query, item, effect, controller, source_ref)
        branch = wizards_spellbook_branch(roll)
        alt_cost = wizards_spellbook_alt_cost(branch)

        if branch == WIZARDS_SPELLBOOK_BRANCH_ALL_FREE:
            existing = list(
                wizards_spellbook_exiled_refs(host_or_query, controller, source_ref)
            )
            if target_ref not in existing:
                existing.append(target_ref)
            candidate_refs = tuple(existing)
            prompt = (
                f"{WIZARDS_SPELLBOOK_NAME}: Rolled {roll} (20). "
                "Copy each card exiled with this artifact. "
                "You may cast any number of the copies without paying their mana costs."
            )
        elif alt_cost == "pay_1":
            candidate_refs = (target_ref,)
            prompt = (
                f"{WIZARDS_SPELLBOOK_NAME}: Rolled {roll} (10–19). "
                "Copy that card. You may cast the copy by paying {1} rather than paying its mana cost."
            )
        else:
            candidate_refs = (target_ref,)
            prompt = (
                f"{WIZARDS_SPELLBOOK_NAME}: Rolled {roll} (1–9). "
                "Copy that card. You may cast the copy."
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["target_ref"] = target_ref
        continuation["_d20_roll"] = roll
        continuation["_branch"] = branch
        continuation["_alt_cost"] = alt_cost
        continuation["_candidate_refs"] = candidate_refs

        request = SemanticChoiceRequest(
            prompt=prompt,
            choice=ObjectChoice(
                field_name="cast_copy_refs",
                zones=("exile",),
                legal_refs=candidate_refs,
                minimum=0,
                maximum=min(len(candidate_refs), len(candidate_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": WIZARDS_SPELLBOOK_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "d20_roll": roll,
                    "branch": branch,
                    "alt_cost": alt_cost,
                    "candidate_refs": candidate_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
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
        roll = int(effect.get("_d20_roll", 1))
        chosen = _extract_ref_tuple(response, "cast_copy_refs")
        legal = set(request.choice.legal_refs)
        deduped: list[str] = []
        for ref in chosen:
            if ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal copy choice for {WIZARDS_SPELLBOOK_NAME}: {ref!r}"
                )
            if ref not in deduped:
                deduped.append(ref)
        return SemanticChoiceCompletion(
            intents=(
                WizardsSpellbookIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    d20_roll=roll,
                    cast_copy_refs=tuple(deduped),
                    target_legal=True,
                ),
            ),
        )


@dataclass(frozen=True)
class OblivionsHungerChoiceHandler:
    handler_id: str = OBLIVIONS_HUNGER_HANDLER_ID
    operation: str = OBLIVIONS_HUNGER_OP
    capability: str = OBLIVIONS_HUNGER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1",
        "CR 121.1",
        "CR 122.1a",
        "CR 608.2b",
        "CR 702.12b",
    )
    capability_dependencies: tuple[str, ...] = (OBLIVIONS_HUNGER_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(
            effect.get("target_ref") or effect.get("target_creature_ref") or ""
        )
        intent = OblivionsHungerIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="oblivions_hunger_resolve"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(intent,),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            f"{OBLIVIONS_HUNGER_NAME} has no interactive choice to complete"
        )


P2_B7_16_CHOICE_HANDLERS = (
    WizardsSpellbookChoiceHandler(),
    OblivionsHungerChoiceHandler(),
)
