"""Consolidated P2 Stage B choices module: draw_library_06_choices.

Bundles: p2_b4_11_choices, p2_b4_15_choices, p2_b4_23_choices, p2_b5_27_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.draw_library_arcane_bag_runtime import (
    ARCANE_ENDEAVOR_CAPABILITY,
    ARCANE_ENDEAVOR_CAST_HANDLER_ID,
    ARCANE_ENDEAVOR_CAST_OP,
    ARCANE_ENDEAVOR_HANDLER_ID,
    ARCANE_ENDEAVOR_NAME,
    ARCANE_ENDEAVOR_OP,
    BAG_OF_TRICKS_CAPABILITY,
    BAG_OF_TRICKS_HANDLER_ID,
    BAG_OF_TRICKS_NAME,
    BAG_OF_TRICKS_OP,
    ArcaneEndeavorCastIntent,
    ArcaneEndeavorDrawIntent,
    BagOfTricksIntent,
    legal_arcane_endeavor_cast_refs,
    roll_arcane_endeavor_d8s,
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
from ..semantic_runtime.draw_library_08_runtime import (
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
from .semantic_choice_helpers_01 import shared_extract_selected_refs_895a3c83 as _extract_selected_refs
from ..semantic_runtime.draw_library_08_runtime import (
    MANA_COLORS,
    SPECTRAL_SEARCHLIGHT_CAPABILITY,
    SPECTRAL_SEARCHLIGHT_HANDLER_ID,
    SPECTRAL_SEARCHLIGHT_NAME,
    SPECTRAL_SEARCHLIGHT_OP,
    WILLOWDUSK_CAPABILITY,
    WILLOWDUSK_HANDLER_ID,
    WILLOWDUSK_NAME,
    WILLOWDUSK_OP,
    SpectralSearchlightIntent,
    WillowduskCountersIntent,
    legal_other_battlefield_creatures,
    legal_players_in_game,
)
from ..semantic_runtime.draw_library_doomsday_doorman_runtime import (
    DOOMSDAY_CAPABILITY,
    DOOMSDAY_CHOOSE_COUNT,
    DOOMSDAY_HANDLER_ID,
    DOOMSDAY_NAME,
    DOOMSDAY_OP,
    DOORMAN_CAPABILITY,
    DOORMAN_FORBIDDEN_SUBTYPES,
    DOORMAN_HANDLER_ID,
    DOORMAN_MAX_BLOCKER_POWER,
    DOORMAN_NAME,
    DOORMAN_OP,
    DoomsdayIntent,
    DoormanIntent,
    _current_turn_sequence,
    legal_creatures_on_battlefield,
    legal_doomsday_pool,
)


# === p2_b4_11_choices ===
# ---------------------------------------------------------------------------
# 1. Arcane Endeavor — step 1: roll two d8 and choose one result to draw
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ArcaneEndeavorRollChoiceHandler:
    operation: str = ARCANE_ENDEAVOR_OP
    handler_id: str = ARCANE_ENDEAVOR_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.roll_two_d8_draw_free_cast"
    rule_references: tuple[str, ...] = ("118.9", "706.2")
    capability_dependencies: tuple[str, ...] = (ARCANE_ENDEAVOR_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_11_version",
        "_actor",
        "_source_ref",
        "_rolls",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "rolls")
    mutation_path: tuple[str, ...] = ("hand", "stack")
    replay_fixture: str = "arcane-endeavor-roll"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_131",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_11_version") != 1:
            raise SemanticChoiceError("Arcane Endeavor effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Arcane Endeavor requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Arcane Endeavor requires a valid source_ref")

        raw_rolls = effect.get("_rolls")
        if (
            isinstance(raw_rolls, (tuple, list))
            and len(raw_rolls) == 2
            and all(type(v) is int and 1 <= v <= 8 for v in raw_rolls)
        ):
            rolls = (int(raw_rolls[0]), int(raw_rolls[1]))
        else:
            rolls = roll_arcane_endeavor_d8s(context, actor=actor, source_ref=source_ref)

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_rolls": rolls,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{ARCANE_ENDEAVOR_NAME}: Rolled {rolls[0]} and {rolls[1]}. "
                    f"Choose result index (0 for {rolls[0]}, 1 for {rolls[1]}) to draw cards."
                ),
                choice=ScalarChoice(
                    field_name="chosen_index",
                    legal_values=(0, 1),
                    value_type="integer",
                ),
                public_context=FrozenMap(
                    {
                        "card_name": ARCANE_ENDEAVOR_NAME,
                        "source_ref": source_ref,
                        "rolls": rolls,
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
        if "chosen_index" not in response:
            raise SemanticChoiceError("Arcane Endeavor requires a 'chosen_index' choice")
        chosen_index = response["chosen_index"]
        if type(chosen_index) is not int or chosen_index not in (0, 1):
            raise SemanticChoiceError("Arcane Endeavor chosen_index must be 0 or 1")

        actor = str(continuation["_actor"])
        source_ref = str(continuation["_source_ref"])
        raw_rolls = continuation["_rolls"]
        rolls = (int(raw_rolls[0]), int(raw_rolls[1]))
        other_result = rolls[1] if chosen_index == 0 else rolls[0]

        draw_intent = ArcaneEndeavorDrawIntent(
            actor=actor,
            source_ref=source_ref,
            rolls=rolls,
            chosen_index=chosen_index,
        )
        cast_followup = FrozenMap(
            {
                "op": ARCANE_ENDEAVOR_CAST_OP,
                "p2_b4_11_version": 1,
                "player": "$controller",
                "_actor": actor,
                "_source_ref": source_ref,
                "_rolls": rolls,
                "_cast_mv_limit": other_result,
            }
        )
        return SemanticChoiceCompletion(
            intents=(draw_intent,),
            prepend_effects=(cast_followup,),
        )


# ---------------------------------------------------------------------------
# 2. Arcane Endeavor — step 2: optionally cast instant/sorcery with MV <= other
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ArcaneEndeavorCastChoiceHandler:
    operation: str = ARCANE_ENDEAVOR_CAST_OP
    handler_id: str = ARCANE_ENDEAVOR_CAST_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.roll_two_d8_draw_free_cast"
    rule_references: tuple[str, ...] = ("118.9", "706.2")
    capability_dependencies: tuple[str, ...] = (ARCANE_ENDEAVOR_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_11_version",
        "_actor",
        "_source_ref",
        "_cast_mv_limit",
        "_legal_refs",
    )
    private_data: tuple[str, ...] = ("legal_refs",)
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "cast_mv_limit")
    mutation_path: tuple[str, ...] = ("hand", "stack")
    replay_fixture: str = "arcane-endeavor-cast"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_131",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_11_version") != 1:
            raise SemanticChoiceError("Arcane Endeavor cast effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Arcane Endeavor cast requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Arcane Endeavor cast requires a valid source_ref")
        mv_limit = effect.get("_cast_mv_limit")
        if type(mv_limit) is not int or mv_limit < 0:
            raise SemanticChoiceError("Arcane Endeavor cast requires a valid _cast_mv_limit")

        legal_refs = legal_arcane_endeavor_cast_refs(
            context, actor=actor, mv_limit=mv_limit
        )
        if not legal_refs:
            intent = ArcaneEndeavorCastIntent(
                actor=actor,
                source_ref=source_ref,
                card_ref=None,
                cast_mv_limit=mv_limit,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(reason="arcane_endeavor_no_legal_spell"),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_cast_mv_limit": mv_limit,
                "_legal_refs": legal_refs,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{ARCANE_ENDEAVOR_NAME}: You may cast an instant or sorcery spell "
                    f"with mana value <= {mv_limit} from your hand without paying its mana cost."
                ),
                choice=ObjectChoice(
                    field_name="card_ref",
                    legal_refs=legal_refs,
                    zones=("hand",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="actor_private",
                    owner_relation="you",
                ),
                public_context=FrozenMap(
                    {
                        "card_name": ARCANE_ENDEAVOR_NAME,
                        "source_ref": source_ref,
                        "cast_mv_limit": mv_limit,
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
        actor = str(continuation["_actor"])
        source_ref = str(continuation["_source_ref"])
        mv_limit = int(continuation["_cast_mv_limit"])
        legal_refs = tuple(continuation.get("_legal_refs", ()))

        raw_ref = response.get("card_ref")
        chosen_ref: str | None = None
        if raw_ref is None or raw_ref == "" or raw_ref == () or raw_ref == []:
            chosen_ref = None
        elif isinstance(raw_ref, str):
            chosen_ref = raw_ref
        elif isinstance(raw_ref, (list, tuple)):
            if len(raw_ref) == 0:
                chosen_ref = None
            elif len(raw_ref) == 1 and isinstance(raw_ref[0], str):
                chosen_ref = raw_ref[0]
            else:
                raise SemanticChoiceError(
                    "Arcane Endeavor allows choosing at most one spell from hand"
                )
        else:
            raise SemanticChoiceError(
                "Arcane Endeavor card_ref must be a string, empty, or None"
            )

        if chosen_ref is not None and chosen_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Chosen spell {chosen_ref!r} is not legal for {ARCANE_ENDEAVOR_NAME}"
            )

        intent = ArcaneEndeavorCastIntent(
            actor=actor,
            source_ref=source_ref,
            card_ref=chosen_ref,
            cast_mv_limit=mv_limit,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 3. Bag of Tricks — roll d8, reveal creature with matching MV, rest bottom
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BagOfTricksChoiceHandler:
    operation: str = BAG_OF_TRICKS_OP
    handler_id: str = BAG_OF_TRICKS_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.roll_d8_reveal_creature_to_battlefield"
    rule_references: tuple[str, ...] = ("602.2", "701.16", "706.2")
    capability_dependencies: tuple[str, ...] = (BAG_OF_TRICKS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_11_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("library", "battlefield")
    replay_fixture: str = "bag-of-tricks"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_131",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_11_version") != 1:
            raise SemanticChoiceError("Bag of Tricks effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Bag of Tricks requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Bag of Tricks requires a valid source_ref")

        intent = BagOfTricksIntent(
            actor=actor,
            source_ref=source_ref,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(effect),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(reason="bag_of_tricks_roll_and_reveal"),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            "Bag of Tricks handler auto-continues and does not accept responses"
        )


P2_B4_11_CHOICE_HANDLERS: tuple[Any, ...] = (
    ArcaneEndeavorRollChoiceHandler(),
    ArcaneEndeavorCastChoiceHandler(),
    BagOfTricksChoiceHandler(),
)


# === p2_b4_15_choices ===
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


# === p2_b4_23_choices ===
def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, Mapping):
        if field_name in response:
            val = response[field_name]
        elif "choice" in response:
            val = response["choice"]
        elif "value" in response:
            val = response["value"]
        else:
            val = None
    elif isinstance(response, str):
        val = response
    else:
        val = None
    if not isinstance(val, str) or not val:
        raise SemanticChoiceError(f"Expected non-empty string for {field_name}; got {response!r}")
    return val


# ---------------------------------------------------------------------------
# 1. Spectral Searchlight
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SpectralSearchlightChoiceHandler:
    operation: str = SPECTRAL_SEARCHLIGHT_OP
    handler_id: str = SPECTRAL_SEARCHLIGHT_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.choose_player_add_any_color_mana"
    rule_references: tuple[str, ...] = ("106.1", "602.2", "605.1a")
    capability_dependencies: tuple[str, ...] = (SPECTRAL_SEARCHLIGHT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_23_version",
        "_actor",
        "_controller",
        "_source_ref",
        "_chosen_player",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "step",
        "chosen_player",
        "legal_players",
        "legal_colors",
    )
    mutation_path: tuple[str, ...] = ("players.mana_pool",)
    replay_fixture: str = "spectral-searchlight-choose-player-add-mana"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_143",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_23_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_23_version for Spectral Searchlight"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        controller = str(effect.get("_controller") or actor)
        source_ref = str(effect.get("_source_ref") or "")
        if not actor or not controller:
            raise SemanticChoiceError("Spectral Searchlight requires an actor")

        chosen_player = effect.get("_chosen_player")
        if isinstance(chosen_player, str) and chosen_player:
            # Step 2: The chosen player chooses a color.
            request = SemanticChoiceRequest(
                prompt=(
                    f"Spectral Searchlight: {chosen_player}, choose one color of mana to add."
                ),
                choice=ScalarChoice(
                    field_name="chosen_color",
                    legal_values=MANA_COLORS,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": SPECTRAL_SEARCHLIGHT_NAME,
                        "source_ref": source_ref,
                        "controller": controller,
                        "step": "choose_color",
                        "chosen_player": chosen_player,
                        "legal_colors": MANA_COLORS,
                    }
                ),
            )
            cont = dict(effect)
            cont["_actor"] = chosen_player
            cont["_controller"] = controller
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(cont),
            )

        # Step 1: Controller chooses a player still in the game.
        players = legal_players_in_game(context)
        if not players:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="no_players_in_game"),
            )

        request = SemanticChoiceRequest(
            prompt="Choose a player to add one mana of any color they choose.",
            choice=ScalarChoice(
                field_name="chosen_player",
                legal_values=players,
            ),
            public_context=FrozenMap(
                {
                    "card_name": SPECTRAL_SEARCHLIGHT_NAME,
                    "source_ref": source_ref,
                    "controller": controller,
                    "step": "choose_player",
                    "legal_players": players,
                }
            ),
        )
        cont = dict(effect)
        cont["_actor"] = controller
        cont["_controller"] = controller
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
        if effect.get("p2_b4_23_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_23_version for Spectral Searchlight"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        controller = str(effect.get("_controller") or actor)
        source_ref = str(effect.get("_source_ref") or "")

        chosen_player = effect.get("_chosen_player")
        if isinstance(chosen_player, str) and chosen_player:
            # Step 2 completion: emit the mana-addition intent.
            chosen_color = _extract_scalar(response, "chosen_color")
            if chosen_color not in MANA_COLORS:
                raise SemanticChoiceError(
                    f"Spectral Searchlight requires a color in {MANA_COLORS}; "
                    f"got {chosen_color!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    SpectralSearchlightIntent(
                        actor=controller,
                        source_ref=source_ref,
                        chosen_player=chosen_player,
                        chosen_color=chosen_color,
                    ),
                ),
            )

        # Step 1 completion: validate chosen player and prepend step 2 for that player.
        players = set(legal_players_in_game(context))
        selected_player = _extract_scalar(response, "chosen_player")
        if selected_player not in players:
            raise SemanticChoiceError(
                f"Spectral Searchlight requires a player in game; got {selected_player!r}"
            )
        next_effect = dict(effect)
        next_effect["_controller"] = controller
        next_effect["_actor"] = selected_player
        next_effect["_chosen_player"] = selected_player
        next_effect["_source_ref"] = source_ref
        return SemanticChoiceCompletion(
            prepend_effects=(FrozenMap(next_effect),),
        )


# ---------------------------------------------------------------------------
# 2. Willowdusk, Essence Seer
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WillowduskChoiceHandler:
    operation: str = WILLOWDUSK_OP
    handler_id: str = WILLOWDUSK_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.sorcery_counters_by_max_life_delta"
    rule_references: tuple[str, ...] = ("122.1a", "307.5", "602.2", "602.5d")
    capability_dependencies: tuple[str, ...] = (WILLOWDUSK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_23_version",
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
    mutation_path: tuple[str, ...] = ("cards.counters",)
    replay_fixture: str = "willowdusk_essence_seer_counters"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_143",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_23_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_23_version for Willowdusk, Essence Seer"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Willowdusk, Essence Seer requires an actor")

        candidates = legal_other_battlefield_creatures(context, source_ref)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="no_legal_other_creature_targets"),
            )

        request = SemanticChoiceRequest(
            prompt="Choose another target creature for Willowdusk, Essence Seer.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=candidates,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": WILLOWDUSK_NAME,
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
        if effect.get("p2_b4_23_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_23_version for Willowdusk, Essence Seer"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        candidates = set(legal_other_battlefield_creatures(context, source_ref))

        selected = _extract_selected_refs(response, "target_ref")
        if len(selected) != 1 or selected[0] not in candidates:
            raise SemanticChoiceError(
                "Willowdusk, Essence Seer requires one legal other creature target; "
                f"got {selected!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                WillowduskCountersIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_ref=selected[0],
                ),
            ),
        )


P2_B4_23_CHOICE_HANDLERS = (
    SpectralSearchlightChoiceHandler(),
    WillowduskChoiceHandler(),
)


# === p2_b5_27_choices ===
def _extract_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        return tuple(str(item) for item in response if item is not None and str(item))
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_refs",
            "chosen_refs",
            "target_refs",
            "refs",
            "target_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_refs(response[key], field_name)
        return ()
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Doomsday — search library & graveyard for 5 cards, exile rest, lose half life
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DoomsdayChoiceHandler:
    operation: str = DOOMSDAY_OP
    handler_id: str = DOOMSDAY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.search_library_graveyard_stack_exile"
    rule_references: tuple[str, ...] = ("107.1a", "119.4", "401.2", "406", "608.2c", "701.19")
    capability_dependencies: tuple[str, ...] = (DOOMSDAY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_27_version",
        "_actor",
        "_source_ref",
        "choose_count",
        "legal_pool_refs",
    )
    reads_paths: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.graveyard",
        "players.zones.exile",
        "players.life",
    )
    replay_fixture: str = "doomsday_search_exile_half_life"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_27_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_27_version for {DOOMSDAY_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        choose_count = int(effect.get("choose_count", DOOMSDAY_CHOOSE_COUNT))
        pool = tuple(effect.get("legal_pool_refs") or legal_doomsday_pool(context, actor))

        continuation = FrozenMap(
            {
                "op": DOOMSDAY_OP,
                "p2_b5_27_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "choose_count": choose_count,
                "legal_pool_refs": pool,
            }
        )

        if not pool:
            intent = DoomsdayIntent(
                source_ref=source_ref,
                controller=actor,
                chosen_refs=(),
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="empty_library_and_graveyard",
                    prepend_effects=(),
                ),
            )

        required = min(choose_count, len(pool))
        request = SemanticChoiceRequest(
            prompt=(
                f"Search your library and graveyard for {required} card(s) in top-to-bottom "
                f"library order for {DOOMSDAY_NAME} (the rest will be exiled)."
            ),
            choice=ObjectChoice(
                field_name="chosen_refs",
                legal_refs=pool,
                zones=("library", "graveyard"),
                minimum=required,
                maximum=required,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DOOMSDAY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "choose_count": required,
                    "pool_size": len(pool),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_27_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_27_version for {DOOMSDAY_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        choose_count = int(effect.get("choose_count", DOOMSDAY_CHOOSE_COUNT))
        pool = tuple(effect.get("legal_pool_refs") or legal_doomsday_pool(context, actor))
        pool_set = set(pool)
        required = min(choose_count, len(pool))

        chosen = _extract_refs(response, "chosen_refs")
        if len(chosen) != required:
            raise SemanticChoiceError(
                f"{DOOMSDAY_NAME}: must choose exactly {required} cards, got {len(chosen)}"
            )
        if len(set(chosen)) != len(chosen):
            raise SemanticChoiceError(f"{DOOMSDAY_NAME}: chosen cards must be distinct")
        for ref in chosen:
            if ref not in pool_set:
                raise SemanticChoiceError(
                    f"{DOOMSDAY_NAME}: illegal card {ref!r} (not in library or graveyard)"
                )

        intent = DoomsdayIntent(
            source_ref=source_ref,
            controller=actor,
            chosen_refs=chosen,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Doorman — target creature can't be blocked by power <= 2 and/or Walls
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DoormanChoiceHandler:
    operation: str = DOORMAN_OP
    handler_id: str = DOORMAN_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.blocking_restriction"
    rule_references: tuple[str, ...] = ("509.1b", "602.2", "608.2b", "611.2a")
    capability_dependencies: tuple[str, ...] = (DOORMAN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_27_version",
        "_actor",
        "_source_ref",
        "max_blocker_power",
        "forbidden_blocker_subtypes",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield",)
    replay_fixture: str = "doorman_blocking_restriction"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_27_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_27_version for {DOORMAN_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        max_power = int(effect.get("max_blocker_power", DOORMAN_MAX_BLOCKER_POWER))
        forbidden_subtypes = tuple(
            str(s).lower()
            for s in (effect.get("forbidden_blocker_subtypes") or DOORMAN_FORBIDDEN_SUBTYPES)
        )
        legal = tuple(effect.get("legal_creature_refs") or legal_creatures_on_battlefield(context))

        continuation = FrozenMap(
            {
                "op": DOORMAN_OP,
                "p2_b5_27_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "max_blocker_power": max_power,
                "forbidden_blocker_subtypes": forbidden_subtypes,
            }
        )

        if not legal:
            intent = DoormanIntent(
                source_ref=source_ref,
                controller=actor,
                target_ref="",
                max_blocker_power=max_power,
                forbidden_blocker_subtypes=forbidden_subtypes,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creature_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target creature for {DOORMAN_NAME}.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DOORMAN_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                    "max_blocker_power": max_power,
                    "forbidden_blocker_subtypes": forbidden_subtypes,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_27_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_27_version for {DOORMAN_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        max_power = int(effect.get("max_blocker_power", DOORMAN_MAX_BLOCKER_POWER))
        forbidden_subtypes = tuple(
            str(s).lower()
            for s in (effect.get("forbidden_blocker_subtypes") or DOORMAN_FORBIDDEN_SUBTYPES)
        )
        legal = set(effect.get("legal_creature_refs") or legal_creatures_on_battlefield(context))

        chosen = _extract_refs(response, "target_ref")
        if len(chosen) != 1:
            raise SemanticChoiceError(
                f"{DOORMAN_NAME}: must choose exactly 1 target creature, got {len(chosen)}"
            )
        target_ref = chosen[0]
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"{DOORMAN_NAME}: illegal target creature {target_ref!r}"
            )

        intent = DoormanIntent(
            source_ref=source_ref,
            controller=actor,
            target_ref=target_ref,
            max_blocker_power=max_power,
            forbidden_blocker_subtypes=forbidden_subtypes,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_27_CHOICE_HANDLERS = (
    DoomsdayChoiceHandler(),
    DoormanChoiceHandler(),
)
