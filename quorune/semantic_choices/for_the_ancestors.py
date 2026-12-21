"""Semantic choice handler for For the Ancestors (CMM Sliver Swarm).

Two-stage resolution flow:
1. ``choose_type``: controller chooses a canonical CR 205.3m creature type.
2. ``reveal_subset``: controller privately looks at the top six cards of their
   library and chooses any subset (0..N) of cards matching the chosen creature
   type (including Creature, Kindred, Tribal, and Changeling cards) to reveal
   and put into their hand; the rest go on the bottom of their library in a
   deterministic seeded random order.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from ..creature_subtypes import CREATURE_SUBTYPES, canonical_creature_subtype
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.for_the_ancestors import (
    FOR_THE_ANCESTORS_CAPABILITY,
    FOR_THE_ANCESTORS_HANDLER_ID,
    FOR_THE_ANCESTORS_LOOK_COUNT,
    FOR_THE_ANCESTORS_OP,
)
from .model import (
    AutoContinue,
    ReferenceSetChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)

_CREATURE_SUBTYPE_CARRIERS: frozenset[str] = frozenset({"creature", "kindred", "tribal"})
_LEGAL_CREATURE_TYPES: tuple[str, ...] = tuple(sorted(CREATURE_SUBTYPES))


def _query_obj_matches_creature_type(obj: Any, chosen_type: str) -> bool:
    canonical = canonical_creature_subtype(chosen_type)
    if canonical is None or obj is None:
        return False
    keywords = getattr(obj, "keywords", ()) or ()
    if isinstance(keywords, Sequence) and not isinstance(keywords, (str, bytes)):
        if any(str(k).casefold() == "changeling" for k in keywords):
            return True
    oracle = str(getattr(obj, "oracle_text", "") or "").casefold()
    for line in oracle.splitlines():
        stripped = line.strip()
        if stripped == "changeling" or stripped.startswith("changeling ("):
            return True
    raw_types = tuple(getattr(obj, "types", ()) or ())
    raw_subtypes = tuple(getattr(obj, "subtypes", ()) or ())
    tl = str(getattr(obj, "type_line", "") or "")
    if not raw_types and tl:
        t_parts, s_parts, _sup = type_parts(tl)
        raw_types = tuple(t_parts)
        raw_subtypes = tuple(s_parts)
    lowered_types = {str(t).casefold() for t in raw_types}
    # Legacy "Tribal" prints (renamed "Kindred" in CR 205.3m) may be omitted by type_parts.
    if tl:
        left_of_dash = tl.split("—", 1)[0].split(" - ", 1)[0].casefold().split()
        lowered_types.update(tok for tok in left_of_dash if tok in _CREATURE_SUBTYPE_CARRIERS)
    if lowered_types.isdisjoint(_CREATURE_SUBTYPE_CARRIERS):
        return False
    canonical_subtypes = {
        sub
        for raw in raw_subtypes
        if (sub := canonical_creature_subtype(str(raw))) is not None
    }
    return canonical in canonical_subtypes


def _private_top_refs(query: Any, actor: str, count: int) -> tuple[str, ...]:
    if query is None or not hasattr(query, "library_refs"):
        return ()
    refs = tuple(str(r) for r in query.library_refs(actor, top_first=True))
    return refs[: max(0, count)]


@dataclass(frozen=True, slots=True)
class ForTheAncestorsChoiceHandler:
    operation: str = FOR_THE_ANCESTORS_OP
    handler_id: str = FOR_THE_ANCESTORS_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("205.3m", "608.2", "701.20", "702.34a", "702.73a")
    capability_dependencies: tuple[str, ...] = (FOR_THE_ANCESTORS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "schema_version",
        "player",
        "stage",
        "look_count",
        "chosen_type",
        "_looked_refs",
        "_eligible_refs",
    )
    private_data: tuple[str, ...] = ("_looked_refs", "_eligible_refs")
    projected_fields: tuple[str, ...] = ("chosen_type", "looked_count")
    mutation_path: tuple[str, ...] = ("private_look_top", "reveal_to_hand", "random_bottom")
    replay_fixture: str = "for-the-ancestors-choose-type-look-six"
    test_modules: tuple[str, ...] = ("tests.test_for_the_ancestors",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = effect.get("player") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("For the Ancestors requires a resolved controller seat")
        look_count = effect.get("look_count", FOR_THE_ANCESTORS_LOOK_COUNT)
        if type(look_count) is not int or look_count < 0:
            raise SemanticChoiceError(f"Invalid look_count {look_count!r} for For the Ancestors")

        stage = str(effect.get("stage") or "choose_type")
        if stage == "choose_type":
            continuation = FrozenMap(
                {
                    "op": FOR_THE_ANCESTORS_OP,
                    "schema_version": 1,
                    "player": actor,
                    "stage": "choose_type",
                    "look_count": look_count,
                }
            )
            request = SemanticChoiceRequest(
                prompt="Choose a creature type for For the Ancestors.",
                choice=ScalarChoice(
                    field_name="creature_type",
                    value_type="str",
                    legal_values=_LEGAL_CREATURE_TYPES,
                ),
                public_context=FrozenMap({"look_count": look_count}),
            )
            return SemanticChoicePreparation(request, continuation)

        if stage == "reveal_subset":
            chosen_type = canonical_creature_subtype(str(effect.get("chosen_type") or ""))
            if chosen_type is None:
                raise SemanticChoiceError("For the Ancestors reveal stage requires a valid creature type")
            query = getattr(context, "query", None)
            looked_refs = _private_top_refs(query, actor, look_count)
            eligible: list[str] = []
            for ref in looked_refs:
                obj = query.object(ref, zones=("library",)) if query is not None and hasattr(query, "object") else None
                if obj is not None and _query_obj_matches_creature_type(obj, chosen_type):
                    eligible.append(ref)
            eligible_refs = tuple(eligible)
            continuation = FrozenMap(
                {
                    "op": FOR_THE_ANCESTORS_OP,
                    "schema_version": 1,
                    "player": actor,
                    "stage": "reveal_subset",
                    "look_count": look_count,
                    "chosen_type": chosen_type,
                    "_looked_refs": looked_refs,
                    "_eligible_refs": eligible_refs,
                }
            )
            if not eligible_refs:
                return SemanticChoicePreparation(
                    None,
                    continuation,
                    auto_continue=AutoContinue(
                        reason="No looked-at cards match the chosen creature type.",
                        prepend_effects=(
                            FrozenMap(
                                {
                                    "op": FOR_THE_ANCESTORS_OP,
                                    "player": actor,
                                    "chosen_type": chosen_type,
                                    "reveal_refs": (),
                                    "look_count": look_count,
                                }
                            ),
                        ),
                    ),
                )
            request = SemanticChoiceRequest(
                prompt=f"You may reveal any number of {chosen_type} cards and put them into your hand.",
                choice=ReferenceSetChoice(
                    field_name="reveal_refs",
                    legal_refs=eligible_refs,
                    minimum=0,
                    maximum=len(eligible_refs),
                    distinct=True,
                ),
                # Public context strictly omits unrevealed card identities (private look).
                public_context=FrozenMap(
                    {
                        "chosen_type": chosen_type,
                        "looked_count": len(looked_refs),
                    }
                ),
            )
            return SemanticChoicePreparation(request, continuation)

        raise SemanticChoiceError(f"Unknown For the Ancestors stage: {stage!r}")

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any = None,
    ) -> SemanticChoiceCompletion:
        del query
        eff = continuation.effect if hasattr(continuation, "effect") else continuation.continuation_effect
        actor = str(eff["player"])
        stage = str(eff["stage"])
        look_count = int(eff.get("look_count", FOR_THE_ANCESTORS_LOOK_COUNT))

        if stage == "choose_type":
            raw_type = response.get("creature_type")
            chosen_type = canonical_creature_subtype(raw_type) if isinstance(raw_type, str) else None
            if chosen_type is None:
                raise SemanticChoiceError(
                    f"Must choose a valid CR 205.3m creature type, got {raw_type!r}"
                )
            return SemanticChoiceCompletion(
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": FOR_THE_ANCESTORS_OP,
                            "player": actor,
                            "stage": "reveal_subset",
                            "chosen_type": chosen_type,
                            "look_count": look_count,
                        }
                    ),
                )
            )

        if stage == "reveal_subset":
            chosen_type = str(eff["chosen_type"])
            eligible = tuple(str(r) for r in eff.get("_eligible_refs", ()))
            eligible_set = set(eligible)
            raw_refs = response.get("reveal_refs", ())
            if not isinstance(raw_refs, Sequence) or isinstance(raw_refs, (str, bytes)):
                raise SemanticChoiceError("reveal_refs must be a sequence of card refs")
            chosen_refs: list[str] = []
            seen: set[str] = set()
            for raw_ref in raw_refs:
                if type(raw_ref) is not str or not raw_ref:
                    raise SemanticChoiceError(f"Invalid card ref {raw_ref!r} in reveal_refs")
                if raw_ref in seen:
                    raise SemanticChoiceError(f"Duplicate card ref {raw_ref!r} in reveal_refs")
                if raw_ref not in eligible_set:
                    raise SemanticChoiceError(
                        f"Card ref {raw_ref!r} is not an eligible {chosen_type} card among looked-at cards"
                    )
                seen.add(raw_ref)
                chosen_refs.append(raw_ref)
            return SemanticChoiceCompletion(
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": FOR_THE_ANCESTORS_OP,
                            "player": actor,
                            "chosen_type": chosen_type,
                            "reveal_refs": tuple(chosen_refs),
                            "look_count": look_count,
                        }
                    ),
                )
            )

        raise SemanticChoiceError(f"Unknown For the Ancestors stage: {stage!r}")


FOR_THE_ANCESTORS_CHOICE_HANDLERS = (ForTheAncestorsChoiceHandler(),)
