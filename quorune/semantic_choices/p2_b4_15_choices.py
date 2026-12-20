"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-135``
(``p2-b4-15``).

1. ``HurlThroughHellChoiceHandler`` — Prompts controller via ``ObjectChoice``
   to choose target creature to exile; on resolution exiles it and grants
   a casting permission rider on ``PlayerState.stats`` until the end of the
   controller's next turn with spend-mana-as-any-color.
2. ``NethereseFocusBeamChoiceHandler`` — Rolls a deterministic d4 via
   ``plan_fixed_die_roll`` and prompts controller via ``ObjectChoice`` to
   select which of the top X cards go to the bottom of the library (unselected
   cards stay on top in order). Auto-continues if the library is empty.
3. ``NetheresePerfectIlluminationChoiceHandler`` — Auto-continues with
   ``NetheresePerfectIlluminationIntent`` to draw a card when the controller
   rolls a die's highest natural result.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_15_runtime import (
    HURL_THROUGH_HELL_CAPABILITY,
    HURL_THROUGH_HELL_HANDLER_ID,
    HURL_THROUGH_HELL_NAME,
    HURL_THROUGH_HELL_OP,
    NETHERESE_FOCUS_BEAM_CAPABILITY,
    NETHERESE_FOCUS_BEAM_HANDLER_ID,
    NETHERESE_FOCUS_BEAM_OP,
    NETHERESE_PERFECT_ILLUMINATION_CAPABILITY,
    NETHERESE_PERFECT_ILLUMINATION_HANDLER_ID,
    NETHERESE_PERFECT_ILLUMINATION_OP,
    NETHERESE_PUZZLE_WARD_NAME,
    HurlThroughHellIntent,
    NethereseFocusBeamIntent,
    NetheresePerfectIlluminationIntent,
    legal_battlefield_creatures,
    roll_netherese_d4,
    top_n_library_cards,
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
        elif "target_ref" in response:
            raw = (response["target_ref"],)
        elif "object_ref" in response:
            raw = (response["object_ref"],)
        elif "selected_ref" in response:
            raw = (response["selected_ref"],)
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
# 1. Hurl Through Hell
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HurlThroughHellChoiceHandler:
    operation: str = HURL_THROUGH_HELL_OP
    handler_id: str = HURL_THROUGH_HELL_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.exile_creature_cast_any_color_until_next_turn"
    rule_references: tuple[str, ...] = ("400.7", "601.2", "611.2b", "701.10")
    capability_dependencies: tuple[str, ...] = (HURL_THROUGH_HELL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_15_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "candidate_refs",
    )
    mutation_path: tuple[str, ...] = ("zones.battlefield", "zones.exile", "players.stats")
    replay_fixture: str = "hurl-through-hell-exile-cast"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_135",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_15_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_15_version for Hurl Through Hell")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Hurl Through Hell requires an actor")

        candidates = legal_battlefield_creatures(context)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="no_legal_creature_targets"),
            )

        request = SemanticChoiceRequest(
            prompt="Choose target creature to exile with Hurl Through Hell.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=candidates,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": HURL_THROUGH_HELL_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "candidate_refs": candidates,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_15_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_15_version for Hurl Through Hell")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        candidates = set(legal_battlefield_creatures(context))

        selected = _extract_selected_refs(response, "target_ref")
        if len(selected) != 1 or selected[0] not in candidates:
            raise SemanticChoiceError(
                f"Hurl Through Hell requires one legal creature target; got {selected!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                HurlThroughHellIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_ref=selected[0],
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 2. Netherese Puzzle-Ward — Focus Beam (roll d4, scry X)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class NethereseFocusBeamChoiceHandler:
    operation: str = NETHERESE_FOCUS_BEAM_OP
    handler_id: str = NETHERESE_FOCUS_BEAM_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.upkeep_roll_d4_scry"
    rule_references: tuple[str, ...] = ("603.2", "701.18", "706.2")
    capability_dependencies: tuple[str, ...] = (NETHERESE_FOCUS_BEAM_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_15_version",
        "_actor",
        "_source_ref",
        "_roll_result",
        "_scry_candidate_refs",
    )
    private_data: tuple[str, ...] = ("_scry_candidate_refs",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "roll_result",
        "sides",
        "candidate_refs",
    )
    mutation_path: tuple[str, ...] = ("zones.library", "annotations")
    replay_fixture: str = "netherese-puzzle-ward-focus-beam"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_135",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_15_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_15_version for Netherese Puzzle-Ward (Focus Beam)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Netherese Puzzle-Ward (Focus Beam) requires an actor")

        raw_roll = effect.get("_roll_result")
        if isinstance(raw_roll, int) and 1 <= raw_roll <= 4:
            roll_result = raw_roll
        else:
            roll_result = roll_netherese_d4(context, seat=actor, source_ref=source_ref)

        top_cards = top_n_library_cards(context, actor, roll_result)
        candidate_refs = tuple(card.ref for card in top_cards)
        if not candidate_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    NethereseFocusBeamIntent(
                        actor=actor,
                        source_ref=source_ref,
                        roll_result=roll_result,
                        sides=4,
                        top_refs=(),
                        bottom_refs=(),
                    ),
                ),
                auto_continue=AutoContinue(reason="empty_library_scry"),
            )

        cont = dict(effect)
        cont["_roll_result"] = roll_result
        cont["_scry_candidate_refs"] = list(candidate_refs)

        request = SemanticChoiceRequest(
            prompt=(
                f"Netherese Puzzle-Ward: rolled {roll_result} on d4. "
                "Choose cards to put on the bottom of your library (unselected stay on top)."
            ),
            choice=ObjectChoice(
                field_name="bottom_refs",
                legal_refs=candidate_refs,
                zones=("library",),
                minimum=0,
                maximum=len(candidate_refs),
                optional=True,
                visibility="actor_private",
            ),
            public_context=FrozenMap(
                {
                    "card_name": NETHERESE_PUZZLE_WARD_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "roll_result": roll_result,
                    "sides": 4,
                    "candidate_refs": candidate_refs,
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
        if effect.get("p2_b4_15_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_15_version for Netherese Puzzle-Ward (Focus Beam)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        roll_result = effect.get("_roll_result")
        if type(roll_result) is not int or not (1 <= roll_result <= 4):
            raise SemanticChoiceError(
                f"Focus Beam continuation requires valid _roll_result in 1..4; got {roll_result!r}"
            )
        candidate_refs = tuple(effect.get("_scry_candidate_refs") or ())
        candidate_set = set(candidate_refs)

        bottom_selected = _extract_selected_refs(response, "bottom_refs")
        seen: set[str] = set()
        for ref in bottom_selected:
            if ref not in candidate_set:
                raise SemanticChoiceError(
                    f"Focus Beam scry choice contains unknown ref: {ref!r}"
                )
            if ref in seen:
                raise SemanticChoiceError(
                    f"Focus Beam scry choice contains duplicate ref: {ref!r}"
                )
            seen.add(ref)

        top_refs = tuple(ref for ref in candidate_refs if ref not in seen)
        return SemanticChoiceCompletion(
            intents=(
                NethereseFocusBeamIntent(
                    actor=actor,
                    source_ref=source_ref,
                    roll_result=roll_result,
                    sides=4,
                    top_refs=top_refs,
                    bottom_refs=bottom_selected,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 3. Netherese Puzzle-Ward — Perfect Illumination (highest natural die -> draw)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class NetheresePerfectIlluminationChoiceHandler:
    operation: str = NETHERESE_PERFECT_ILLUMINATION_OP
    handler_id: str = NETHERESE_PERFECT_ILLUMINATION_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.highest_natural_die_draw"
    rule_references: tuple[str, ...] = ("121.1", "603.2", "706.2")
    capability_dependencies: tuple[str, ...] = (
        NETHERESE_PERFECT_ILLUMINATION_CAPABILITY,
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_15_version",
        "_actor",
        "_source_ref",
        "sides",
        "natural_result",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "sides",
        "natural_result",
    )
    mutation_path: tuple[str, ...] = ("zones.library", "zones.hand")
    replay_fixture: str = "netherese-puzzle-ward-perfect-illumination"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_135",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_15_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_15_version for Netherese Puzzle-Ward (Perfect Illumination)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError(
                "Netherese Puzzle-Ward (Perfect Illumination) requires an actor"
            )
        sides = int(effect.get("sides", 4))
        natural_result = int(effect.get("natural_result", sides))
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(
                NetheresePerfectIlluminationIntent(
                    actor=actor,
                    source_ref=source_ref,
                    sides=sides,
                    natural_result=natural_result,
                ),
            ),
            auto_continue=AutoContinue(reason="perfect_illumination_auto_draw"),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            "Netherese Puzzle-Ward (Perfect Illumination) has no interactive choice step"
        )


P2_B4_15_CHOICE_HANDLERS = (
    HurlThroughHellChoiceHandler(),
    NethereseFocusBeamChoiceHandler(),
    NetheresePerfectIlluminationChoiceHandler(),
)
