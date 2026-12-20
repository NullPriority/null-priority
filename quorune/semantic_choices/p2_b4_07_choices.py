"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-127``
(``p2-b4-07``).

1. ``CelebrateTheHarvestChoiceHandler`` — Computes X as the number of distinct
   effective powers among creatures the controller controls, then prompts the
   controller via ``ObjectChoice`` (``actor_private``) to select up to X basic
   land cards from their library. Those cards enter the battlefield tapped and
   the library is shuffled (even when X is 0 or no basic lands are found).
2. ``CelestialJudgmentChoiceHandler`` — Snapshots all creatures on the
   battlefield grouped by effective power. Auto-chooses singleton power groups
   and sequentially prompts the controller via ``ObjectChoice`` (non-targeting)
   for each power group with 2+ creatures. Once all distinct powers have a
   chosen creature, destroys each creature not chosen this way.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_07_runtime import (
    CELEBRATE_THE_HARVEST_CAPABILITY,
    CELEBRATE_THE_HARVEST_HANDLER_ID,
    CELEBRATE_THE_HARVEST_NAME,
    CELEBRATE_THE_HARVEST_OP,
    CELEBRATE_THE_HARVEST_SHUFFLE_OP,
    CELESTIAL_JUDGMENT_CAPABILITY,
    CELESTIAL_JUDGMENT_DESTROY_OP,
    CELESTIAL_JUDGMENT_HANDLER_ID,
    CELESTIAL_JUDGMENT_NAME,
    CELESTIAL_JUDGMENT_OP,
    CelebrateTheHarvestIntent,
    CelestialJudgmentDestroyIntent,
    creatures_grouped_by_power,
    distinct_powers_controlled,
    legal_basic_land_library_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# ---------------------------------------------------------------------------
# 1. Celebrate the Harvest — search library for up to X basic lands
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CelebrateTheHarvestChoiceHandler:
    operation: str = CELEBRATE_THE_HARVEST_OP
    handler_id: str = CELEBRATE_THE_HARVEST_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.search_basic_lands_distinct_powers"
    rule_references: tuple[str, ...] = ("205.4c", "613.4", "701.23")
    capability_dependencies: tuple[str, ...] = (CELEBRATE_THE_HARVEST_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_07_version",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_x",
        "_legal_refs",
    )
    private_data: tuple[str, ...] = ("legal_refs",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "distinct_power_count",
        "max_basic_lands",
    )
    mutation_path: tuple[str, ...] = ("zones.library", "zones.battlefield")
    replay_fixture: str = "celebrate-the-harvest-search"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_127",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_07_version") != 1:
            raise SemanticChoiceError("Celebrate the Harvest effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Celebrate the Harvest requires a valid actor")
        source_ref = str(effect.get("_source_ref") or getattr(context, "source_ref", "") or "")
        stack_ref = str(effect.get("_stack_ref") or getattr(context, "stack_ref", "") or source_ref)

        powers = distinct_powers_controlled(context, actor)
        x = len(powers)
        legal_refs = legal_basic_land_library_refs(context, actor)
        max_pick = min(x, len(legal_refs))

        if max_pick <= 0:
            return AutoContinue(
                reason=(
                    f"{CELEBRATE_THE_HARVEST_NAME}: X={x}, "
                    f"{len(legal_refs)} basic land(s) in library; shuffle only"
                ),
                prepend_effects=(
                    {
                        "op": CELEBRATE_THE_HARVEST_SHUFFLE_OP,
                        "p2_b4_07_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_stack_ref": stack_ref,
                        "_x": x,
                    },
                ),
            )

        continuation = FrozenMap(
            {
                "op": CELEBRATE_THE_HARVEST_OP,
                "p2_b4_07_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "_stack_ref": stack_ref,
                "_x": x,
                "_legal_refs": legal_refs,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{CELEBRATE_THE_HARVEST_NAME}: search your library for up to "
                    f"{max_pick} basic land card(s) ({x} different power(s) among "
                    f"creatures you control)."
                ),
                choice=ObjectChoice(
                    field_name="selected_refs",
                    legal_refs=legal_refs,
                    zones=("library",),
                    minimum=0,
                    maximum=max_pick,
                    optional=True,
                    distinct=True,
                    visibility="actor_private",
                    owner_relation="self",
                ),
                public_context=FrozenMap(
                    {
                        "card_name": CELEBRATE_THE_HARVEST_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "distinct_power_count": x,
                        "max_basic_lands": max_pick,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        if not isinstance(response, Mapping):
            raise SemanticChoiceError("Celebrate the Harvest response must be a mapping")
        raw_selected = response.get("selected_refs", ())
        if raw_selected is None:
            raw_selected = ()
        if isinstance(raw_selected, (str, bytes)):
            raise SemanticChoiceError("Celebrate the Harvest 'selected_refs' must be a sequence of card refs")
        selected = tuple(str(r) for r in raw_selected)

        legal_refs = tuple(continuation.get("_legal_refs") or ())
        legal_set = set(legal_refs)
        x = int(continuation.get("_x", 0))
        max_pick = min(x, len(legal_refs))

        if len(selected) > max_pick:
            raise SemanticChoiceError(
                f"Celebrate the Harvest allows at most {max_pick} basic land(s), got {len(selected)}"
            )
        if len(set(selected)) != len(selected):
            raise SemanticChoiceError("Celebrate the Harvest 'selected_refs' must be distinct")
        illegal = [r for r in selected if r not in legal_set]
        if illegal:
            raise SemanticChoiceError(
                f"Celebrate the Harvest received non-legal basic land ref(s): {illegal}"
            )

        actor = str(continuation["_actor"])
        source_ref = str(continuation.get("_source_ref") or "")
        stack_ref = str(continuation.get("_stack_ref") or source_ref)
        intent = CelebrateTheHarvestIntent(
            actor=actor,
            source_ref=source_ref,
            stack_ref=stack_ref,
            selected_refs=selected,
            distinct_power_count=x,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Celestial Judgment — choose one creature per power, destroy the rest
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CelestialJudgmentChoiceHandler:
    operation: str = CELESTIAL_JUDGMENT_OP
    handler_id: str = CELESTIAL_JUDGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.choose_one_per_power_destroy_rest"
    rule_references: tuple[str, ...] = ("613.4", "701.7")
    capability_dependencies: tuple[str, ...] = (CELESTIAL_JUDGMENT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_07_version",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_current_power",
        "_legal_refs",
        "_chosen_refs",
        "_remaining_groups",
        "_all_creature_refs",
        "_distinct_powers",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "power",
        "chosen_refs",
        "remaining_powers",
    )
    mutation_path: tuple[str, ...] = ("zones.battlefield", "zones.graveyard")
    replay_fixture: str = "celestial-judgment-destroy"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_127",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_07_version") != 1:
            raise SemanticChoiceError("Celestial Judgment effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Celestial Judgment requires a valid actor")
        source_ref = str(effect.get("_source_ref") or getattr(context, "source_ref", "") or "")
        stack_ref = str(effect.get("_stack_ref") or getattr(context, "stack_ref", "") or source_ref)

        if "_remaining_groups" in effect and effect.get("_remaining_groups") is not None:
            chosen_refs = list(str(r) for r in (effect.get("_chosen_refs") or ()))
            remaining_groups = [
                (int(item[0]), tuple(str(r) for r in item[1]))
                for item in effect["_remaining_groups"]
            ]
            all_creature_refs = tuple(str(r) for r in (effect.get("_all_creature_refs") or ()))
            distinct_powers = tuple(int(p) for p in (effect.get("_distinct_powers") or ()))
        else:
            groups = creatures_grouped_by_power(context)
            distinct_powers = tuple(sorted(groups.keys()))
            all_refs_list: list[str] = []
            chosen_refs = []
            remaining_groups = []
            for power in distinct_powers:
                refs = groups[power]
                all_refs_list.extend(refs)
                if len(refs) == 1:
                    chosen_refs.append(refs[0])
                elif len(refs) >= 2:
                    remaining_groups.append((power, refs))
            all_creature_refs = tuple(sorted(all_refs_list))

        if not remaining_groups:
            return AutoContinue(
                reason=(
                    f"{CELESTIAL_JUDGMENT_NAME}: no ambiguous power groups; "
                    f"auto-chosen {len(chosen_refs)} creature(s)"
                ),
                prepend_effects=(
                    {
                        "op": CELESTIAL_JUDGMENT_DESTROY_OP,
                        "p2_b4_07_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_stack_ref": stack_ref,
                        "_chosen_refs": chosen_refs,
                        "_all_creature_refs": list(all_creature_refs),
                        "_distinct_powers": list(distinct_powers),
                    },
                ),
            )

        current_power, legal_refs = remaining_groups[0]
        tail_groups = remaining_groups[1:]
        continuation = FrozenMap(
            {
                "op": CELESTIAL_JUDGMENT_OP,
                "p2_b4_07_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "_stack_ref": stack_ref,
                "_current_power": current_power,
                "_legal_refs": legal_refs,
                "_chosen_refs": tuple(chosen_refs),
                "_remaining_groups": tuple((p, refs) for p, refs in tail_groups),
                "_all_creature_refs": all_creature_refs,
                "_distinct_powers": distinct_powers,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{CELESTIAL_JUDGMENT_NAME}: choose a creature with power "
                    f"{current_power} to spare."
                ),
                choice=ObjectChoice(
                    field_name="chosen_ref",
                    legal_refs=legal_refs,
                    zones=("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                    distinct=True,
                    visibility="public",
                ),
                public_context=FrozenMap(
                    {
                        "card_name": CELESTIAL_JUDGMENT_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "power": current_power,
                        "chosen_refs": tuple(chosen_refs),
                        "remaining_powers": tuple(p for p, _ in tail_groups),
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        if not isinstance(response, Mapping) or "chosen_ref" not in response:
            raise SemanticChoiceError("Celestial Judgment requires a 'chosen_ref' response")
        raw = response["chosen_ref"]
        if isinstance(raw, str):
            chosen_ref = raw
        elif isinstance(raw, (list, tuple)) and len(raw) == 1 and isinstance(raw[0], str):
            chosen_ref = raw[0]
        else:
            raise SemanticChoiceError(
                f"Celestial Judgment 'chosen_ref' must be a single creature ref, got {raw!r}"
            )

        legal_refs = tuple(continuation.get("_legal_refs") or ())
        if chosen_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Celestial Judgment choice {chosen_ref!r} is not among legal power candidates {legal_refs!r}"
            )

        actor = str(continuation["_actor"])
        source_ref = str(continuation.get("_source_ref") or "")
        stack_ref = str(continuation.get("_stack_ref") or source_ref)
        chosen_refs = list(str(r) for r in (continuation.get("_chosen_refs") or ()))
        chosen_refs.append(chosen_ref)
        remaining_groups = tuple(continuation.get("_remaining_groups") or ())
        all_creature_refs = tuple(str(r) for r in (continuation.get("_all_creature_refs") or ()))
        distinct_powers = tuple(int(p) for p in (continuation.get("_distinct_powers") or ()))

        if remaining_groups:
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(
                    {
                        "op": CELESTIAL_JUDGMENT_OP,
                        "p2_b4_07_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_stack_ref": stack_ref,
                        "_chosen_refs": chosen_refs,
                        "_remaining_groups": [
                            [int(p), list(refs)] for p, refs in remaining_groups
                        ],
                        "_all_creature_refs": list(all_creature_refs),
                        "_distinct_powers": list(distinct_powers),
                    },
                ),
            )

        intent = CelestialJudgmentDestroyIntent(
            actor=actor,
            source_ref=source_ref,
            stack_ref=stack_ref,
            chosen_refs=tuple(chosen_refs),
            all_creature_refs=all_creature_refs,
            distinct_powers=distinct_powers,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B4_07_CHOICE_HANDLERS: tuple[Any, ...] = (
    CelebrateTheHarvestChoiceHandler(),
    CelestialJudgmentChoiceHandler(),
)

__all__ = [
    "CelebrateTheHarvestChoiceHandler",
    "CelestialJudgmentChoiceHandler",
    "P2_B4_07_CHOICE_HANDLERS",
]
