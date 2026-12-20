"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-141``
(``p2-b4-21``).

1. ``PyromancersGogglesManaChoiceHandler`` — Auto-continues with
   ``PyromancersGogglesManaIntent`` to tap Pyromancer's Goggles, add ``{R}``,
   and record the delayed copy trigger rider on ``PlayerState.stats``.
2. ``PyromancersGogglesCopyChoiceHandler`` — Optional target-reselection choice
   for the delayed copy trigger; completes with ``PyromancersGogglesCopyIntent``.
3. ``ReconstructHistoryChoiceHandler`` — Prompts controller via ``ObjectChoice``
   to return up to one artifact, enchantment, instant, sorcery, and planeswalker
   card from their graveyard to their hand; then exiles Reconstruct History.
   Auto-continues if no legal targets exist in the controller's graveyard.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_21_runtime import (
    PYROMANCERS_GOGGLES_CAPABILITY,
    PYROMANCERS_GOGGLES_COPY_HANDLER_ID,
    PYROMANCERS_GOGGLES_COPY_OP,
    PYROMANCERS_GOGGLES_MANA_HANDLER_ID,
    PYROMANCERS_GOGGLES_MANA_OP,
    PYROMANCERS_GOGGLES_NAME,
    RECONSTRUCT_HISTORY_CAPABILITY,
    RECONSTRUCT_HISTORY_HANDLER_ID,
    RECONSTRUCT_HISTORY_NAME,
    RECONSTRUCT_HISTORY_OP,
    RECONSTRUCT_HISTORY_SLOTS,
    PyromancersGogglesCopyIntent,
    PyromancersGogglesManaIntent,
    ReconstructHistoryIntent,
    legal_reconstruct_history_candidates,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_selected_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if isinstance(response, Mapping):
        if field_name in response:
            raw = response[field_name]
        elif "selected_refs" in response:
            raw = response["selected_refs"]
        elif "refs" in response:
            raw = response["refs"]
        else:
            raw = ()
    elif isinstance(response, (list, tuple)):
        raw = response
    elif isinstance(response, str):
        raw = (response,)
    elif response is None:
        raw = ()
    else:
        raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if raw is None:
        return ()
    return tuple(str(ref) for ref in raw if ref is not None and str(ref))


# ---------------------------------------------------------------------------
# 1. Pyromancer's Goggles — mana ability
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PyromancersGogglesManaChoiceHandler:
    operation: str = PYROMANCERS_GOGGLES_MANA_OP
    handler_id: str = PYROMANCERS_GOGGLES_MANA_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.add_r_delayed_copy_red_instant_or_sorcery"
    rule_references: tuple[str, ...] = ("400.7", "603.7", "605.1a", "707.10")
    capability_dependencies: tuple[str, ...] = (PYROMANCERS_GOGGLES_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_21_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = ("players.mana_pool", "players.stats", "annotations")
    replay_fixture: str = "pyromancers-goggles-mana"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_141",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_21_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_21_version for Pyromancer's Goggles"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Pyromancer's Goggles requires an actor")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(
                PyromancersGogglesManaIntent(
                    actor=actor,
                    source_ref=source_ref,
                ),
            ),
            auto_continue=AutoContinue(reason="pyromancers_goggles_mana_auto_add"),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            "Pyromancer's Goggles mana ability has no interactive choice step"
        )


# ---------------------------------------------------------------------------
# 2. Pyromancer's Goggles — delayed copy trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PyromancersGogglesCopyChoiceHandler:
    operation: str = PYROMANCERS_GOGGLES_COPY_OP
    handler_id: str = PYROMANCERS_GOGGLES_COPY_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.delayed_copy_red_instant_or_sorcery"
    rule_references: tuple[str, ...] = ("400.7", "603.7", "707.10")
    capability_dependencies: tuple[str, ...] = (PYROMANCERS_GOGGLES_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_21_version",
        "_actor",
        "_source_ref",
        "spell_ref",
        "original_targets",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "spell_ref",
        "original_targets",
    )
    mutation_path: tuple[str, ...] = ("stack", "annotations")
    replay_fixture: str = "pyromancers-goggles-copy"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_141",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_21_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_21_version for Pyromancer's Goggles copy trigger"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        spell_ref = str(effect.get("spell_ref") or "")
        original_targets = tuple(str(t) for t in (effect.get("original_targets") or ()) if t)
        if not actor or not spell_ref:
            raise SemanticChoiceError(
                "Pyromancer's Goggles copy trigger requires actor and spell_ref"
            )

        cont = dict(effect)
        cont["original_targets"] = list(original_targets)

        request = SemanticChoiceRequest(
            prompt="You may choose new targets for the Pyromancer's Goggles copy (leave empty to keep original targets).",
            choice=ObjectChoice(
                field_name="new_targets",
                legal_refs=original_targets,
                zones=("battlefield", "stack", "players"),
                minimum=0,
                maximum=len(original_targets),
                optional=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": PYROMANCERS_GOGGLES_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "spell_ref": spell_ref,
                    "original_targets": original_targets,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_21_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_21_version for Pyromancer's Goggles copy trigger"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        spell_ref = str(effect.get("spell_ref") or "")
        new_targets = _extract_selected_refs(response, "new_targets")
        return SemanticChoiceCompletion(
            intents=(
                PyromancersGogglesCopyIntent(
                    actor=actor,
                    source_ref=source_ref,
                    spell_ref=spell_ref,
                    new_targets=new_targets,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 3. Reconstruct History
# ---------------------------------------------------------------------------

def _assign_selected_to_slots(
    selected_refs: tuple[str, ...],
    slot_candidates: Mapping[str, tuple[str, ...]],
) -> dict[str, str]:
    """Validate and assign flat selected refs to at most one slot each using
    exact backtracking so multi-type cards fill an available matching slot."""
    if len(selected_refs) != len(set(selected_refs)):
        raise SemanticChoiceError(
            f"Reconstruct History cannot target the same card multiple times: {selected_refs!r}"
        )
    all_candidates = {ref for refs in slot_candidates.values() for ref in refs}
    for ref in selected_refs:
        if ref not in all_candidates:
            raise SemanticChoiceError(
                f"Reconstruct History target is not a legal card in your graveyard: {ref!r}"
            )

    eligible: list[tuple[str, tuple[str, ...]]] = []
    for ref in selected_refs:
        slots = tuple(
            slot for slot in RECONSTRUCT_HISTORY_SLOTS if ref in slot_candidates.get(slot, ())
        )
        eligible.append((ref, slots))
    # Assign most-constrained cards first for fast backtracking.
    eligible.sort(key=lambda item: len(item[1]))

    assignment: dict[str, str] = {}

    def _backtrack(idx: int) -> bool:
        if idx == len(eligible):
            return True
        ref, slots = eligible[idx]
        for slot in slots:
            if slot in assignment:
                continue
            assignment[slot] = ref
            if _backtrack(idx + 1):
                return True
            del assignment[slot]
        return False

    if not _backtrack(0):
        raise SemanticChoiceError(
            f"Reconstruct History selection exceeds one target per card type: {selected_refs!r}"
        )
    return assignment


@dataclass(frozen=True, slots=True)
class ReconstructHistoryChoiceHandler:
    operation: str = RECONSTRUCT_HISTORY_OP
    handler_id: str = RECONSTRUCT_HISTORY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.return_typed_graveyard_cards_exile_self"
    rule_references: tuple[str, ...] = ("115.3", "608.2b", "701.10")
    capability_dependencies: tuple[str, ...] = (RECONSTRUCT_HISTORY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_21_version",
        "_actor",
        "_source_ref",
        "_slot_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "slot_candidates",
        "candidate_refs",
    )
    mutation_path: tuple[str, ...] = ("zones.graveyard", "zones.hand", "zones.exile")
    replay_fixture: str = "reconstruct-history-return-and-exile"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_141",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_21_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_21_version for Reconstruct History"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Reconstruct History requires an actor")

        slot_candidates = legal_reconstruct_history_candidates(context, actor)
        all_candidates = tuple(
            sorted({ref for refs in slot_candidates.values() for ref in refs})
        )
        if not all_candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    ReconstructHistoryIntent(
                        actor=actor,
                        source_ref=source_ref,
                    ),
                ),
                auto_continue=AutoContinue(reason="no_legal_graveyard_targets_exile_self"),
            )

        cont = dict(effect)
        cont["_slot_candidates"] = {
            slot: list(refs) for slot, refs in slot_candidates.items()
        }
        request = SemanticChoiceRequest(
            prompt=(
                "Choose up to one artifact, enchantment, instant, sorcery, and "
                "planeswalker card from your graveyard to return to your hand."
            ),
            choice=ObjectChoice(
                field_name="selected_refs",
                legal_refs=all_candidates,
                zones=("graveyard",),
                minimum=0,
                maximum=min(len(RECONSTRUCT_HISTORY_SLOTS), len(all_candidates)),
                optional=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": RECONSTRUCT_HISTORY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "slot_candidates": {
                        slot: tuple(refs) for slot, refs in slot_candidates.items()
                    },
                    "candidate_refs": all_candidates,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_21_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_21_version for Reconstruct History"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")

        raw_slots = effect.get("_slot_candidates")
        if isinstance(raw_slots, Mapping):
            slot_candidates: dict[str, tuple[str, ...]] = {
                slot: tuple(str(r) for r in raw_slots.get(slot, ()))
                for slot in RECONSTRUCT_HISTORY_SLOTS
            }
        else:
            slot_candidates = legal_reconstruct_history_candidates(context, actor)

        # Accept either explicit per-slot mapping OR flat selected_refs list.
        assignment: dict[str, str] = {}
        if isinstance(response, Mapping) and any(
            f"{slot}_ref" in response or slot in response
            for slot in RECONSTRUCT_HISTORY_SLOTS
        ):
            seen: set[str] = set()
            for slot in RECONSTRUCT_HISTORY_SLOTS:
                val = response.get(f"{slot}_ref")
                if val is None and slot in response:
                    val = response.get(slot)
                if val is None or val == "":
                    continue
                ref = str(val)
                if ref not in slot_candidates.get(slot, ()):
                    raise SemanticChoiceError(
                        f"Reconstruct History {slot} target {ref!r} is not legal"
                    )
                if ref in seen:
                    raise SemanticChoiceError(
                        f"Reconstruct History cannot target {ref!r} multiple times"
                    )
                seen.add(ref)
                assignment[slot] = ref
        else:
            selected = _extract_selected_refs(response, "selected_refs")
            assignment = _assign_selected_to_slots(selected, slot_candidates)

        return SemanticChoiceCompletion(
            intents=(
                ReconstructHistoryIntent(
                    actor=actor,
                    source_ref=source_ref,
                    artifact_ref=assignment.get("artifact"),
                    enchantment_ref=assignment.get("enchantment"),
                    instant_ref=assignment.get("instant"),
                    sorcery_ref=assignment.get("sorcery"),
                    planeswalker_ref=assignment.get("planeswalker"),
                ),
            ),
        )


P2_B4_21_CHOICE_HANDLERS = (
    PyromancersGogglesManaChoiceHandler(),
    PyromancersGogglesCopyChoiceHandler(),
    ReconstructHistoryChoiceHandler(),
)
