"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-84``
(``p2-b3-24``).

1. ``VulpineHarvesterReanimateChoiceHandler`` — Auto-continues the batch attack
   trigger, emitting ``VulpineHarvesterReanimateIntent`` to return the targeted
   artifact card from controller's graveyard to the battlefield if its mana
   value is less than or equal to the total power of the attacking Phyrexians.
2. ``ExpandTheSphereChoiceHandler`` — Privately reveals the top six cards of
   controller's library, lets them choose up to two land cards from among them
   to put onto the battlefield tapped, puts the rest on the bottom of the
   library in a random order, and queues ``2 - len(selected)`` sequential
   proliferate choices via ``repeat_effect``.
3. ``ExpandTheSphereProliferateChoiceHandler`` — Offers a native proliferate
   selection (``ReferenceSetChoice`` + ``ProliferateIntent``) for each
   remaining proliferate count, auto-continuing if no permanent or player has
   counters.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import ProliferateIntent, ProliferateSubject
from ..semantic_runtime.p2_b3_24_runtime import (
    EXPAND_THE_SPHERE_CAPABILITY,
    EXPAND_THE_SPHERE_HANDLER_ID,
    EXPAND_THE_SPHERE_LOOK_COUNT,
    EXPAND_THE_SPHERE_MAX_LANDS,
    EXPAND_THE_SPHERE_NAME,
    EXPAND_THE_SPHERE_OP,
    EXPAND_THE_SPHERE_PROLIFERATE_HANDLER_ID,
    EXPAND_THE_SPHERE_PROLIFERATE_OP,
    ExpandTheSphereIntent,
    VULPINE_HARVESTER_CAPABILITY,
    VULPINE_HARVESTER_HANDLER_ID,
    VULPINE_HARVESTER_NAME,
    VULPINE_HARVESTER_OP,
    VulpineHarvesterReanimateIntent,
    is_land_card,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    ReferenceSetChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _normalize_snapshots(raw: Any) -> tuple[tuple[str, str, int], ...]:
    if not raw:
        return ()
    out: list[tuple[str, str, int]] = []
    for entry in raw:
        if isinstance(entry, (list, tuple)) and len(entry) == 3:
            out.append((str(entry[0]), str(entry[1]), int(entry[2])))
    return tuple(out)


def _proliferate_repeat_effect(actor: str, remaining: int) -> FrozenMap:
    return FrozenMap(
        {
            "op": EXPAND_THE_SPHERE_PROLIFERATE_OP,
            "p2_b3_24_version": 1,
            "_actor": actor,
            "_remaining": int(remaining),
        }
    )


# ---------------------------------------------------------------------------
# 1. Vulpine Harvester — batch Phyrexian attack trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class VulpineHarvesterReanimateChoiceHandler:
    operation: str = VULPINE_HARVESTER_OP
    handler_id: str = VULPINE_HARVESTER_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attack_reanimate"
    rule_references: tuple[str, ...] = ("400.7", "508.3a", "603.2", "608.2c")
    capability_dependencies: tuple[str, ...] = (VULPINE_HARVESTER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_24_version",
        "_actor",
        "_target_ref",
        "_target_logical_id",
        "_attacker_snapshots",
        "_source_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("move_object_intent", "change_control")
    replay_fixture: str = "tests.test_p2_sb_84.P2Sb84VulpineHarvesterTests.test_vulpine_harvester_reanimates_artifact_within_total_power_p2_sb_84"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_84",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_24_version") != 1:
            raise SemanticChoiceError("Vulpine Harvester effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Vulpine Harvester requires a valid actor")
        target_ref = effect.get("_target_ref")
        expected_logical_id = effect.get("_target_logical_id")
        if (
            type(target_ref) is not str
            or not target_ref
            or type(expected_logical_id) is not str
            or not expected_logical_id
        ):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="Vulpine Harvester target artifact is unavailable.",
                ),
            )
        snapshots = _normalize_snapshots(effect.get("_attacker_snapshots"))
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(
                VulpineHarvesterReanimateIntent(
                    actor=actor,
                    target_ref=target_ref,
                    expected_target_logical_id=expected_logical_id,
                    attacker_snapshots=snapshots,
                    reason=VULPINE_HARVESTER_NAME,
                ),
            ),
            auto_continue=AutoContinue(
                reason="Vulpine Harvester returns target artifact if mana value <= attacking Phyrexians' total power.",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        raise SemanticChoiceError(
            "Vulpine Harvester auto-continues and takes no selection"
        )


# ---------------------------------------------------------------------------
# 2. Expand the Sphere — look at top 6, put up to 2 lands tapped, bottom rest
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ExpandTheSphereChoiceHandler:
    operation: str = EXPAND_THE_SPHERE_OP
    handler_id: str = EXPAND_THE_SPHERE_HANDLER_ID
    schema_version: int = 1
    family: str = "library.look_put_lands"
    rule_references: tuple[str, ...] = ("400.7", "608.2c", "701.20", "701.27")
    capability_dependencies: tuple[str, ...] = (EXPAND_THE_SPHERE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_24_version",
        "_actor",
        "_looked_refs",
        "_legal_land_refs",
        "_source_object_id",
    )
    private_data: tuple[str, ...] = ("_looked_refs", "_legal_land_refs")
    projected_fields: tuple[str, ...] = ("card_name", "looked_count", "max_lands")
    mutation_path: tuple[str, ...] = ("move_object_intent", "change_control")
    replay_fixture: str = "tests.test_p2_sb_84.P2Sb84ExpandTheSphereTests.test_expand_the_sphere_one_land_proliferates_once_p2_sb_84"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_84",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_24_version") != 1:
            raise SemanticChoiceError("Expand the Sphere effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Expand the Sphere requires a valid actor")

        lib_rows = list(context.query.objects(zones=("library",), owner=actor))
        # In Quorune, query.objects returns library bottom-to-top; top cards are at the end.
        top_rows = list(reversed(lib_rows[-EXPAND_THE_SPHERE_LOOK_COUNT:]))
        looked_refs = tuple(str(row.ref) for row in top_rows)
        legal_land_refs = tuple(
            str(row.ref) for row in top_rows if is_land_card(row)
        )

        if not legal_land_refs:
            # No lands among top 6: put them on bottom in random order and proliferate twice.
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        **dict(effect),
                        "_actor": actor,
                        "_looked_refs": looked_refs,
                        "_legal_land_refs": (),
                    }
                ),
                preparation_intents=(
                    ExpandTheSphereIntent(
                        actor=actor,
                        looked_refs=looked_refs,
                        selected_land_refs=(),
                        reason=EXPAND_THE_SPHERE_NAME,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="No land cards among the top six; bottoming them and proliferating twice.",
                ),
            )

        max_pick = min(EXPAND_THE_SPHERE_MAX_LANDS, len(legal_land_refs))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{EXPAND_THE_SPHERE_NAME}: Choose up to two land cards from "
                    "among the top six cards of your library to put onto the "
                    "battlefield tapped. The rest go on the bottom in a random "
                    "order; proliferate for each fewer than two."
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_land_refs,
                    ("library",),
                    minimum=0,
                    maximum=max_pick,
                    optional=True,
                    visibility="actor_private",
                ),
                public_context=FrozenMap(
                    {
                        "card_name": EXPAND_THE_SPHERE_NAME,
                        "looked_count": len(looked_refs),
                        "max_lands": EXPAND_THE_SPHERE_MAX_LANDS,
                    }
                ),
            ),
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "_actor": actor,
                    "_looked_refs": looked_refs,
                    "_legal_land_refs": legal_land_refs,
                }
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        actor = effect.get("_actor")
        looked_refs = tuple(str(r) for r in (effect.get("_looked_refs") or ()))
        legal_land_refs = set(str(r) for r in (effect.get("_legal_land_refs") or ()))
        if (
            effect.get("p2_b3_24_version") != 1
            or type(actor) is not str
            or not actor
        ):
            raise SemanticChoiceError("Expand the Sphere continuation is invalid")

        raw_selected = response.get("cards", ())
        if raw_selected is None:
            raw_selected = ()
        if not isinstance(raw_selected, (list, tuple)):
            raise SemanticChoiceError("Expand the Sphere cards selection must be a list or tuple")
        selected_refs = tuple(str(r) for r in raw_selected)
        if len(selected_refs) > EXPAND_THE_SPHERE_MAX_LANDS:
            raise SemanticChoiceError(
                "Expand the Sphere allows putting at most two land cards onto the battlefield"
            )
        if len(set(selected_refs)) != len(selected_refs):
            raise SemanticChoiceError(
                "Expand the Sphere selected land cards must be distinct"
            )
        for ref in selected_refs:
            if ref not in legal_land_refs:
                raise SemanticChoiceError(
                    f"Card {ref!r} is not an eligible land card among the top six"
                )

        return SemanticChoiceCompletion(
            intents=(
                ExpandTheSphereIntent(
                    actor=actor,
                    looked_refs=looked_refs,
                    selected_land_refs=selected_refs,
                    reason=EXPAND_THE_SPHERE_NAME,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 3. Expand the Sphere — sequential proliferate step(s)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ExpandTheSphereProliferateChoiceHandler:
    operation: str = EXPAND_THE_SPHERE_PROLIFERATE_OP
    handler_id: str = EXPAND_THE_SPHERE_PROLIFERATE_HANDLER_ID
    schema_version: int = 1
    family: str = "choice.proliferate"
    rule_references: tuple[str, ...] = ("701.27",)
    capability_dependencies: tuple[str, ...] = (EXPAND_THE_SPHERE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_24_version",
        "_actor",
        "_remaining",
        "_legal_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "remaining")
    mutation_path: tuple[str, ...] = ("ProliferateIntent",)
    replay_fixture: str = "tests.test_p2_sb_84.P2Sb84ExpandTheSphereTests.test_expand_the_sphere_zero_lands_proliferates_twice_p2_sb_84"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_84",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_24_version") != 1:
            raise SemanticChoiceError(
                "Expand the Sphere proliferate effect version is invalid"
            )
        actor = effect.get("_actor") or getattr(context, "actor", None)
        remaining = int(effect.get("_remaining", 0))
        if type(actor) is not str or not actor:
            raise SemanticChoiceError(
                "Expand the Sphere proliferate requires a valid actor"
            )
        if remaining <= 0:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No proliferates remaining."),
            )

        objects = tuple(
            sorted(
                row.ref
                for row in context.query.objects(zones=("battlefield",))
                if any(int(amount) > 0 for amount in row.counters.values())
            )
        )
        players = tuple(
            seat
            for seat in context.query.active_seats
            if context.query.player_counters(seat)
        )
        refs = (*objects, *players)
        if not refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No permanents or players with counters to proliferate.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{EXPAND_THE_SPHERE_NAME}: Choose any number of permanents "
                    f"and/or players with counters to proliferate ({remaining} remaining)."
                ),
                choice=ReferenceSetChoice(
                    field_name="objects",
                    legal_refs=refs,
                    minimum=0,
                    maximum=len(refs),
                ),
                public_context=FrozenMap(
                    {
                        "card_name": EXPAND_THE_SPHERE_NAME,
                        "remaining": remaining,
                    }
                ),
            ),
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "_actor": actor,
                    "_remaining": remaining,
                    "_legal_refs": refs,
                }
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        actor = effect.get("_actor")
        remaining = int(effect.get("_remaining", 0))
        legal_refs = tuple(str(r) for r in (effect.get("_legal_refs") or ()))
        legal_set = set(legal_refs)
        if (
            effect.get("p2_b3_24_version") != 1
            or type(actor) is not str
            or not actor
            or remaining <= 0
        ):
            raise SemanticChoiceError(
                "Expand the Sphere proliferate continuation is invalid"
            )

        raw_selected = response.get("objects", response.get("choices", ()))
        if raw_selected is None:
            raw_selected = ()
        submitted = tuple(str(value) for value in raw_selected)
        if len(set(submitted)) != len(submitted):
            raise SemanticChoiceError("Proliferate targets must be distinct")
        for ref in submitted:
            if ref not in legal_set:
                raise SemanticChoiceError(
                    f"Target {ref!r} is not a legal proliferate target"
                )

        active_seats = set(query.active_seats)
        subjects: list[ProliferateSubject] = []
        for ref in submitted:
            if ref in active_seats:
                counter_names = tuple(sorted(query.player_counters(ref).keys()))
                if not counter_names:
                    raise SemanticChoiceError(
                        f"Selected player {ref!r} has no counters"
                    )
                subjects.append(
                    ProliferateSubject(
                        subject_kind="player",
                        subject_id=ref,
                        ref=ref,
                        counter_names=counter_names,
                    )
                )
            else:
                row = next(
                    (
                        item
                        for item in query.objects(zones=("battlefield",))
                        if str(item.ref) == ref
                    ),
                    None,
                )
                counter_names = (
                    tuple(
                        sorted(
                            name
                            for name, amount in row.counters.items()
                            if int(amount) > 0
                        )
                    )
                    if row is not None
                    else ()
                )
                if row is None or not counter_names:
                    raise SemanticChoiceError(
                        f"Selected permanent {ref!r} has no counters"
                    )
                subjects.append(
                    ProliferateSubject(
                        subject_kind="permanent",
                        subject_id=row.object_id,
                        ref=row.ref,
                        counter_names=counter_names,
                        logical_object_id=row.logical_object_id,
                    )
                )

        next_remaining = remaining - 1
        repeat = (
            _proliferate_repeat_effect(actor, next_remaining)
            if next_remaining > 0
            else None
        )
        intents = (
            (
                ProliferateIntent(
                    actor=actor,
                    subjects=tuple(subjects),
                    reason=EXPAND_THE_SPHERE_NAME,
                ),
            )
            if subjects
            else ()
        )
        return SemanticChoiceCompletion(intents=intents, repeat_effect=repeat)


P2_B3_24_CHOICE_HANDLERS: tuple[Any, ...] = (
    VulpineHarvesterReanimateChoiceHandler(),
    ExpandTheSphereChoiceHandler(),
    ExpandTheSphereProliferateChoiceHandler(),
)

__all__ = [
    "ExpandTheSphereChoiceHandler",
    "ExpandTheSphereProliferateChoiceHandler",
    "P2_B3_24_CHOICE_HANDLERS",
    "VulpineHarvesterReanimateChoiceHandler",
]
