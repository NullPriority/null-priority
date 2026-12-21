"""Semantic choice handlers for:
- Sudden Reclamation ({3}{G}, Instant): mill four cards, then return a creature
  card and a land card from your graveyard to your hand (non-targeting).
- Write into Being ({2}{U}, Sorcery): look privately at the top two cards of
  your library, manifest one of them face down as a 2/2 creature, then put the
  other on the top or bottom of your library.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.mill_regrow_pair_and_library_manifest import (
    SUDDEN_RECLAMATION_CAPABILITY,
    SUDDEN_RECLAMATION_HANDLER_ID,
    SUDDEN_RECLAMATION_MILL_COUNT,
    SUDDEN_RECLAMATION_NAME,
    SUDDEN_RECLAMATION_OP,
    SuddenReclamationMillIntent,
    SuddenReclamationRegrowIntent,
    WRITE_INTO_BEING_CAPABILITY,
    WRITE_INTO_BEING_HANDLER_ID,
    WRITE_INTO_BEING_LOOK_COUNT,
    WRITE_INTO_BEING_NAME,
    WRITE_INTO_BEING_OP,
    WriteIntoBeingManifestIntent,
    graveyard_creature_refs,
    graveyard_land_refs,
    top_library_refs,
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
)


def _require_legal_single_ref(
    response: Mapping[str, Any] | None,
    *,
    field_name: str,
    legal_refs: tuple[str, ...],
    label: str,
) -> str:
    picked = _extract_single_ref(response, field_name)
    if not picked or picked not in legal_refs:
        raise SemanticChoiceError(
            f"{label}: illegal {field_name} {picked!r} (expected one of {legal_refs!r})"
        )
    return picked


def _base_continuation(
    effect: Mapping[str, Any],
    *,
    controller: str,
    source_ref: str,
    op: str,
) -> dict[str, Any]:
    data = dict(effect)
    data["op"] = op
    data["controller"] = controller
    data["source_ref"] = source_ref
    return data


# ---------------------------------------------------------------------------
# Sudden Reclamation
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SuddenReclamationChoiceHandler:
    handler_id: str = SUDDEN_RECLAMATION_HANDLER_ID
    operation: str = SUDDEN_RECLAMATION_OP
    capability: str = SUDDEN_RECLAMATION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 608.2c",
        "CR 701.17a",
        "CR 701.17b",
    )
    capability_dependencies: tuple[str, ...] = (SUDDEN_RECLAMATION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        if not controller:
            raise SemanticChoiceError(f"{SUDDEN_RECLAMATION_NAME}: controller is required")

        milled = bool(effect.get("milled", False))
        mill_intents: tuple[Any, ...] = ()
        if not milled:
            mill_intents = (
                SuddenReclamationMillIntent(
                    controller=controller,
                    source_ref=source_ref,
                    count=SUDDEN_RECLAMATION_MILL_COUNT,
                ),
            )

        creature_done = bool(effect.get("creature_done", False))
        land_done = bool(effect.get("land_done", False))
        chosen_creature = str(effect.get("creature_ref") or "")
        chosen_land = str(effect.get("land_ref") or "")
        milled_refs = tuple(str(r) for r in (effect.get("milled_refs") or ()))

        # When mill has not yet executed, defer graveyard choice inspection until
        # after the mill preparation intent runs so newly milled cards are legal.
        if not milled:
            cont = _base_continuation(
                effect,
                controller=controller,
                source_ref=source_ref,
                op=self.operation,
            )
            cont["milled"] = True
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(cont),
                preparation_intents=mill_intents,
                auto_continue=AutoContinue(reason="mill_before_graveyard_choice"),
            )

        if not creature_done:
            legal_creatures = graveyard_creature_refs(host_or_query, controller)
            if legal_creatures:
                cont = _base_continuation(
                    effect,
                    controller=controller,
                    source_ref=source_ref,
                    op=self.operation,
                )
                cont["milled"] = True
                cont["milled_refs"] = milled_refs
                cont["creature_done"] = False
                return SemanticChoicePreparation(
                    request=SemanticChoiceRequest(
                        prompt=f"{SUDDEN_RECLAMATION_NAME}: choose a creature card from your graveyard to return to your hand.",
                        choice=ObjectChoice(
                            field_name="creature_ref",
                            legal_refs=legal_creatures,
                            zones=("graveyard",),
                            minimum=1,
                            maximum=1,
                        ),
                        public_context={
                            "card": SUDDEN_RECLAMATION_NAME,
                            "step": "choose_creature",
                        },
                        simultaneous_actors=(),
                    ),
                    continuation_effect=FrozenMap(cont),
                    preparation_intents=(),
                    auto_continue=None,
                )
            creature_done = True

        if not land_done:
            exclude = frozenset({chosen_creature}) if chosen_creature else frozenset()
            legal_lands = graveyard_land_refs(
                host_or_query,
                controller,
                exclude_refs=exclude,
            )
            if legal_lands:
                cont = _base_continuation(
                    effect,
                    controller=controller,
                    source_ref=source_ref,
                    op=self.operation,
                )
                cont["milled"] = True
                cont["milled_refs"] = milled_refs
                cont["creature_done"] = True
                cont["creature_ref"] = chosen_creature
                cont["land_done"] = False
                return SemanticChoicePreparation(
                    request=SemanticChoiceRequest(
                        prompt=f"{SUDDEN_RECLAMATION_NAME}: choose a land card from your graveyard to return to your hand.",
                        choice=ObjectChoice(
                            field_name="land_ref",
                            legal_refs=legal_lands,
                            zones=("graveyard",),
                            minimum=1,
                            maximum=1,
                        ),
                        public_context={
                            "card": SUDDEN_RECLAMATION_NAME,
                            "step": "choose_land",
                        },
                        simultaneous_actors=(),
                    ),
                    continuation_effect=FrozenMap(cont),
                    preparation_intents=(),
                    auto_continue=None,
                )
            land_done = True

        cont = _base_continuation(
            effect,
            controller=controller,
            source_ref=source_ref,
            op=self.operation,
        )
        cont["milled"] = True
        cont["milled_refs"] = milled_refs
        cont["creature_done"] = True
        cont["land_done"] = True
        cont["creature_ref"] = chosen_creature
        cont["land_ref"] = chosen_land
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(cont),
            preparation_intents=(),
            auto_continue=AutoContinue(reason="no_graveyard_regrow_choice_needed"),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation: Mapping[str, Any],
        response: Mapping[str, Any] | None,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(continuation.get("source_ref") or getattr(item, "ref", "") or "")
        milled = bool(continuation.get("milled", False))
        creature_done = bool(continuation.get("creature_done", False))
        land_done = bool(continuation.get("land_done", False))
        chosen_creature = str(continuation.get("creature_ref") or "")
        chosen_land = str(continuation.get("land_ref") or "")
        milled_refs = tuple(str(r) for r in (continuation.get("milled_refs") or ()))

        if not milled:
            next_cont = dict(continuation)
            next_cont["milled"] = True
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(FrozenMap(next_cont),),
                repeat_effect=False,
            )

        if not creature_done:
            legal_creatures = graveyard_creature_refs(host_or_query, controller)
            picked = _require_legal_single_ref(
                response,
                field_name="creature_ref",
                legal_refs=legal_creatures,
                label=SUDDEN_RECLAMATION_NAME,
            )
            next_cont = dict(continuation)
            next_cont["creature_done"] = True
            next_cont["creature_ref"] = picked
            exclude = frozenset({picked}) if picked else frozenset()
            remaining_lands = graveyard_land_refs(
                host_or_query,
                controller,
                exclude_refs=exclude,
            )
            if remaining_lands:
                return SemanticChoiceCompletion(
                    intents=(),
                    prepend_effects=(FrozenMap(next_cont),),
                    repeat_effect=False,
                )
            return SemanticChoiceCompletion(
                intents=(
                    SuddenReclamationRegrowIntent(
                        controller=controller,
                        source_ref=source_ref,
                        creature_ref=picked,
                        land_ref="",
                        milled_refs=milled_refs,
                    ),
                ),
                prepend_effects=(),
                repeat_effect=False,
            )

        if not land_done:
            exclude = frozenset({chosen_creature}) if chosen_creature else frozenset()
            legal_lands = graveyard_land_refs(
                host_or_query,
                controller,
                exclude_refs=exclude,
            )
            picked_land = _require_legal_single_ref(
                response,
                field_name="land_ref",
                legal_refs=legal_lands,
                label=SUDDEN_RECLAMATION_NAME,
            )
            return SemanticChoiceCompletion(
                intents=(
                    SuddenReclamationRegrowIntent(
                        controller=controller,
                        source_ref=source_ref,
                        creature_ref=chosen_creature,
                        land_ref=picked_land,
                        milled_refs=milled_refs,
                    ),
                ),
                prepend_effects=(),
                repeat_effect=False,
            )

        return SemanticChoiceCompletion(
            intents=(
                SuddenReclamationRegrowIntent(
                    controller=controller,
                    source_ref=source_ref,
                    creature_ref=chosen_creature,
                    land_ref=chosen_land,
                    milled_refs=milled_refs,
                ),
            ),
            prepend_effects=(),
            repeat_effect=False,
        )


# ---------------------------------------------------------------------------
# Write into Being
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WriteIntoBeingChoiceHandler:
    handler_id: str = WRITE_INTO_BEING_HANDLER_ID
    operation: str = WRITE_INTO_BEING_OP
    capability: str = WRITE_INTO_BEING_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 401.2",
        "CR 401.3",
        "CR 608.2c",
        "CR 701.40a",
        "CR 701.40b",
        "CR 708.2",
        "CR 708.2a",
    )
    capability_dependencies: tuple[str, ...] = (WRITE_INTO_BEING_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        if not controller:
            raise SemanticChoiceError(f"{WRITE_INTO_BEING_NAME}: controller is required")

        raw_looked = effect.get("looked_refs")
        if raw_looked is not None:
            looked_refs = tuple(str(r) for r in raw_looked if str(r))
        else:
            looked_refs = top_library_refs(host_or_query, controller, WRITE_INTO_BEING_LOOK_COUNT)

        if not looked_refs:
            cont = _base_continuation(
                effect,
                controller=controller,
                source_ref=source_ref,
                op=self.operation,
            )
            cont["looked_refs"] = ()
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(cont),
                preparation_intents=(),
                auto_continue=AutoContinue(reason="mill_before_graveyard_choice"),
            )

        manifest_ref = str(effect.get("manifest_ref") or "")
        if len(looked_refs) == 1:
            cont = _base_continuation(
                effect,
                controller=controller,
                source_ref=source_ref,
                op=self.operation,
            )
            cont["looked_refs"] = looked_refs
            cont["manifest_ref"] = looked_refs[0]
            cont["other_ref"] = ""
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(cont),
                preparation_intents=(),
                auto_continue=AutoContinue(reason="mill_before_graveyard_choice"),
            )

        if not manifest_ref:
            cont = _base_continuation(
                effect,
                controller=controller,
                source_ref=source_ref,
                op=self.operation,
            )
            cont["looked_refs"] = looked_refs
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{WRITE_INTO_BEING_NAME}: choose one of the top two cards of your library to manifest.",
                    choice=ObjectChoice(
                        field_name="manifest_ref",
                        legal_refs=looked_refs,
                        zones=("library",),
                        minimum=1,
                        maximum=1,
                    ),
                    public_context={
                        "card": WRITE_INTO_BEING_NAME,
                        "looked_count": len(looked_refs),
                        "step": "choose_manifest",
                    },
                    simultaneous_actors=(),
                ),
                continuation_effect=FrozenMap(cont),
                preparation_intents=(),
                auto_continue=None,
            )

        if manifest_ref not in looked_refs:
            raise SemanticChoiceError(
                f"{WRITE_INTO_BEING_NAME}: manifest_ref {manifest_ref!r} not in looked_refs"
            )
        remaining = tuple(r for r in looked_refs if r != manifest_ref)
        other_ref = remaining[0] if remaining else ""
        if not other_ref:
            cont = _base_continuation(
                effect,
                controller=controller,
                source_ref=source_ref,
                op=self.operation,
            )
            cont["looked_refs"] = looked_refs
            cont["manifest_ref"] = manifest_ref
            cont["other_ref"] = ""
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(cont),
                preparation_intents=(),
                auto_continue=AutoContinue(reason="mill_before_graveyard_choice"),
            )

        cont = _base_continuation(
            effect,
            controller=controller,
            source_ref=source_ref,
            op=self.operation,
        )
        cont["looked_refs"] = looked_refs
        cont["manifest_ref"] = manifest_ref
        cont["other_ref"] = other_ref
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{WRITE_INTO_BEING_NAME}: put the other looked-at card on the top or bottom of your library.",
                choice=ScalarChoice(
                    field_name="other_placement",
                    legal_values=("top", "bottom"),
                    nonempty=True,
                ),
                public_context={
                    "card": WRITE_INTO_BEING_NAME,
                    "looked_count": len(looked_refs),
                    "step": "choose_other_placement",
                },
                simultaneous_actors=(),
            ),
            continuation_effect=FrozenMap(cont),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation: Mapping[str, Any],
        response: Mapping[str, Any] | None,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(continuation.get("source_ref") or getattr(item, "ref", "") or "")
        looked_refs = tuple(str(r) for r in (continuation.get("looked_refs") or ()) if str(r))

        if not looked_refs:
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(),
                repeat_effect=False,
            )

        if len(looked_refs) == 1:
            return SemanticChoiceCompletion(
                intents=(
                    WriteIntoBeingManifestIntent(
                        controller=controller,
                        source_ref=source_ref,
                        manifest_ref=looked_refs[0],
                        other_ref="",
                        other_placement="",
                        looked_count=1,
                    ),
                ),
                prepend_effects=(),
                repeat_effect=False,
            )

        manifest_ref = str(continuation.get("manifest_ref") or "")
        if not manifest_ref:
            picked = _require_legal_single_ref(
                response,
                field_name="manifest_ref",
                legal_refs=looked_refs,
                label=WRITE_INTO_BEING_NAME,
            )
            remaining = tuple(r for r in looked_refs if r != picked)
            next_cont = dict(continuation)
            next_cont["manifest_ref"] = picked
            next_cont["other_ref"] = remaining[0] if remaining else ""
            if remaining:
                return SemanticChoiceCompletion(
                    intents=(),
                    prepend_effects=(FrozenMap(next_cont),),
                    repeat_effect=False,
                )
            return SemanticChoiceCompletion(
                intents=(
                    WriteIntoBeingManifestIntent(
                        controller=controller,
                        source_ref=source_ref,
                        manifest_ref=picked,
                        other_ref="",
                        other_placement="",
                        looked_count=len(looked_refs),
                    ),
                ),
                prepend_effects=(),
                repeat_effect=False,
            )

        other_ref = str(continuation.get("other_ref") or "")
        if not other_ref:
            return SemanticChoiceCompletion(
                intents=(
                    WriteIntoBeingManifestIntent(
                        controller=controller,
                        source_ref=source_ref,
                        manifest_ref=manifest_ref,
                        other_ref="",
                        other_placement="",
                        looked_count=len(looked_refs),
                    ),
                ),
                prepend_effects=(),
                repeat_effect=False,
            )

        if not isinstance(response, Mapping):
            raise SemanticChoiceError(
                f"{WRITE_INTO_BEING_NAME}: response mapping required for other_placement"
            )
        placement = str(response.get("other_placement") or "")
        if placement not in ("top", "bottom"):
            raise SemanticChoiceError(
                f"{WRITE_INTO_BEING_NAME}: other_placement must be 'top' or 'bottom', got {placement!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                WriteIntoBeingManifestIntent(
                    controller=controller,
                    source_ref=source_ref,
                    manifest_ref=manifest_ref,
                    other_ref=other_ref,
                    other_placement=placement,
                    looked_count=len(looked_refs),
                ),
            ),
            prepend_effects=(),
            repeat_effect=False,
        )


MILL_REGROW_AND_MANIFEST_CHOICE_HANDLERS: tuple[Any, ...] = (
    SuddenReclamationChoiceHandler(),
    WriteIntoBeingChoiceHandler(),
)
