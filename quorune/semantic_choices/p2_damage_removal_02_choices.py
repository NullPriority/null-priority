"""Consolidated P2 Stage B choices module: p2_damage_removal_02_choices.

Bundles: p2_b3_09_choices, p2_b5_25_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..creature_subtypes import CREATURE_SUBTYPES
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_damage_removal_04_runtime import (
    CANONICAL_CREATURE_TYPES,
    GUFF_REWRITES_HISTORY_HANDLER_ID,
    GUFF_REWRITES_HISTORY_NAME,
    GUFF_REWRITES_HISTORY_OP,
    GuffRewritesHistoryFreeCastIntent,
    GuffRewritesHistoryShuffleExileIntent,
    HARSH_MERCY_HANDLER_ID,
    HARSH_MERCY_NAME,
    HARSH_MERCY_OP,
    HarshMercyDestroyIntent,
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
from ..semantic_runtime.p2_damage_removal_05_runtime import (
    TEAMWORK_KEYWORD_CAPABILITY,
    VISION_OF_LOVE_CAPABILITY,
    VISION_OF_LOVE_DISCARD_HANDLER_ID,
    VISION_OF_LOVE_DISCARD_OP,
    VISION_OF_LOVE_HANDLER_ID,
    VISION_OF_LOVE_NAME,
    VISION_OF_LOVE_OP,
    VISION_OF_LOVE_SACRIFICE_HANDLER_ID,
    VISION_OF_LOVE_SACRIFICE_OP,
    VISION_OPTION_DECLINE,
    VISION_OPTION_DISCARD_CARD,
    VISION_OPTION_SACRIFICE_ARTIFACT,
    WIDOWS_BITE_CAPABILITY,
    WIDOWS_BITE_DEATHTOUCH_HANDLER_ID,
    WIDOWS_BITE_DEATHTOUCH_OP,
    WIDOWS_BITE_HANDLER_ID,
    WIDOWS_BITE_KEYWORD_HANDLER_ID,
    WIDOWS_BITE_KEYWORD_OP,
    WIDOWS_BITE_MINUS_TWO_HANDLER_ID,
    WIDOWS_BITE_MINUS_TWO_OP,
    WIDOWS_BITE_NAME,
    WIDOWS_BITE_OP,
    WIDOWS_BITE_THRESHOLD,
    WIDOWS_MODE_DEATHTOUCH,
    WIDOWS_MODE_MINUS_TWO,
    WIDOWS_MODES,
    VisionOfLoveDiscardCardIntent,
    VisionOfLoveSacrificeArtifactIntent,
    WidowsBiteDeathtouchIntent,
    WidowsBiteMinusTwoIntent,
    _current_turn_sequence,
    legal_artifacts_controlled_by,
    legal_creatures_on_battlefield,
    legal_hand_card_refs,
)
from .p2_choice_helpers_1 import shared_extract_teamwork_fields_30ac214a as _extract_teamwork_fields


# === p2_b3_09_choices ===
# ---------------------------------------------------------------------------
# 1. Guff Rewrites History
# ---------------------------------------------------------------------------

def _guff_eligible_for_player(query: Any, seat: str) -> dict[str, str]:
    """Return ``{ref: logical_object_id}`` for eligible permanents controlled by ``seat``."""
    results: dict[str, str] = {}
    for row in query.objects(zones=("battlefield",), controller=seat):
        if getattr(row, "phased_out", False):
            continue
        types_lower = {str(t).casefold() for t in (getattr(row, "types", ()) or ())}
        if "enchantment" in types_lower or "land" in types_lower:
            continue
        results[row.ref] = row.logical_object_id
    return results


def _guff_exiled_queue(effect: Mapping[str, Any]) -> tuple[dict[str, str], ...]:
    raw = effect.get("_exiled_queue", ())
    if not isinstance(raw, (list, tuple)):
        return ()
    queue: list[dict[str, str]] = []
    for entry in raw:
        if not isinstance(entry, Mapping):
            continue
        player = entry.get("player")
        ref = entry.get("ref")
        logical = entry.get("logical_object_id")
        name = entry.get("name", "")
        if all(type(v) is str and v for v in (player, ref, logical)):
            queue.append(
                {
                    "player": player,
                    "ref": ref,
                    "logical_object_id": logical,
                    "name": str(name),
                }
            )
    return tuple(queue)


def _guff_find_next_castable(
    query: Any,
    queue: tuple[dict[str, str], ...],
    start_index: int,
) -> tuple[int, dict[str, str] | None]:
    active = set(query.active_seats)
    for idx in range(start_index, len(queue)):
        entry = queue[idx]
        seat = entry["player"]
        if seat not in active:
            continue
        row = query.object(entry["ref"], zones=("exile",))
        if row is None or row.zone != "exile" or row.logical_object_id != entry["logical_object_id"]:
            continue
        return idx, entry
    return len(queue), None


@dataclass(frozen=True, slots=True)
class GuffRewritesHistoryChoiceHandler:
    operation: str = GUFF_REWRITES_HISTORY_OP
    handler_id: str = GUFF_REWRITES_HISTORY_HANDLER_ID
    schema_version: int = 1
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = ("101.4", "118.9", "608.2c", "701.20")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "p2_b3_09_version",
        "player",
        "_caster",
        "_stack_ref",
        "_phase",
        "_order",
        "_chosen",
        "_target_player",
        "_eligible",
        "_cast_index",
        "_entry",
        "_exiled_queue",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "phase",
        "target_player",
        "exiled_card_ref",
        "exiled_card_name",
    )
    mutation_path: tuple[str, ...] = (
        "GuffRewritesHistoryShuffleExileIntent",
        "GuffRewritesHistoryFreeCastIntent",
    )
    replay_fixture: str = "guff-rewrites-history"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_69",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_09_version") != 1:
            raise SemanticChoiceError("Guff Rewrites History effect version is invalid")
        query = context.query
        caster = str(effect.get("_caster") or effect.get("player") or context.controller)
        stack_ref = str(effect.get("_stack_ref") or context.stack_ref)
        phase = str(effect.get("_phase") or "choose_targets")
        order = tuple(str(s) for s in effect.get("_order", ()) if type(s) is str)
        active = set(query.active_seats)

        if phase == "choose_targets":
            chosen: list[tuple[str, str, str]] = []
            chosen_controllers: set[str] = set()
            for row in effect.get("_chosen", ()):
                if isinstance(row, (list, tuple)) and len(row) == 3:
                    ref, logical, ctrl = row
                    if all(type(x) is str and x for x in (ref, logical, ctrl)):
                        chosen.append((ref, logical, ctrl))
                        chosen_controllers.add(ctrl)

            for seat in order:
                if seat not in active or seat in chosen_controllers:
                    continue
                eligible = _guff_eligible_for_player(query, seat)
                if not eligible:
                    continue
                legal_refs = tuple(sorted(eligible))
                continuation = FrozenMap(
                    {
                        "op": GUFF_REWRITES_HISTORY_OP,
                        "p2_b3_09_version": 1,
                        "player": caster,
                        "_caster": caster,
                        "_stack_ref": stack_ref,
                        "_phase": "choose_targets",
                        "_order": order,
                        "_chosen": tuple(chosen),
                        "_target_player": seat,
                        "_eligible": FrozenMap(eligible),
                    }
                )
                return SemanticChoicePreparation(
                    request=SemanticChoiceRequest(
                        prompt=(
                            f"{GUFF_REWRITES_HISTORY_NAME} — Choose a nonenchantment, "
                            f"nonland permanent controlled by {seat}."
                        ),
                        choice=ObjectChoice(
                            "cards",
                            legal_refs,
                            ("battlefield",),
                            minimum=1,
                            maximum=1,
                            optional=False,
                        ),
                        public_context=FrozenMap(
                            {
                                "card_name": GUFF_REWRITES_HISTORY_NAME,
                                "phase": "choose_targets",
                                "target_player": seat,
                            }
                        ),
                    ),
                    continuation_effect=continuation,
                )

            # All eligible players have been targeted: shuffle & exile now, then offer free casts.
            shuffle_exile = GuffRewritesHistoryShuffleExileIntent(
                actor=caster,
                stack_ref=stack_ref,
                targets=tuple(chosen),
                reason=f"{GUFF_REWRITES_HISTORY_NAME}:{stack_ref}",
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(shuffle_exile,),
                auto_continue=AutoContinue(
                    reason="Shuffled chosen permanents and exiled until nonland for each affected player.",
                    prepend_effects=(
                        {
                            "op": GUFF_REWRITES_HISTORY_OP,
                            "p2_b3_09_version": 1,
                            "player": caster,
                            "_caster": caster,
                            "_stack_ref": stack_ref,
                            "_phase": "cast_exiled",
                            "_order": order,
                            "_cast_index": 0,
                        },
                    ),
                ),
            )

        if phase == "cast_exiled":
            cast_index = int(effect.get("_cast_index", 0))
            queue = _guff_exiled_queue(effect)
            next_idx, entry = _guff_find_next_castable(query, queue, cast_index)
            if entry is None:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(
                        reason="All exiled nonland cards from Guff Rewrites History have been offered.",
                    ),
                )
            seat = entry["player"]
            continuation = FrozenMap(
                {
                    "op": GUFF_REWRITES_HISTORY_OP,
                    "p2_b3_09_version": 1,
                    "player": seat,
                    "_caster": caster,
                    "_stack_ref": stack_ref,
                    "_phase": "cast_exiled",
                    "_order": order,
                    "_cast_index": next_idx,
                    "_entry": FrozenMap(entry),
                    "_exiled_queue": tuple(FrozenMap(e) for e in queue),
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{GUFF_REWRITES_HISTORY_NAME} — {seat}: You may cast "
                        f"{entry['name']} without paying its mana cost."
                    ),
                    choice=ScalarChoice(
                        field_name="choice",
                        legal_values=("cast", "decline"),
                        value_type="string",
                        nonempty=True,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": GUFF_REWRITES_HISTORY_NAME,
                            "phase": "cast_exiled",
                            "exiled_card_ref": entry["ref"],
                            "exiled_card_name": entry["name"],
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        raise SemanticChoiceError(f"Unknown Guff Rewrites History phase: {phase!r}")

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        caster = str(effect.get("_caster") or effect.get("player"))
        stack_ref = str(effect.get("_stack_ref") or continuation.stack_ref)
        order = tuple(str(s) for s in effect.get("_order", ()) if type(s) is str)
        phase = str(effect.get("_phase") or "")

        if phase == "choose_targets":
            target_player = str(effect.get("_target_player") or "")
            eligible = effect.get("_eligible")
            if not target_player or not isinstance(eligible, Mapping):
                raise SemanticChoiceError("Guff Rewrites History target continuation is invalid")
            raw_cards = response.get("cards", ())
            if not isinstance(raw_cards, (list, tuple)) or len(raw_cards) != 1:
                raise SemanticChoiceError("Choose exactly one permanent for Guff Rewrites History")
            chosen_ref = raw_cards[0]
            if type(chosen_ref) is not str or chosen_ref not in eligible:
                raise SemanticChoiceError(
                    f"Permanent {chosen_ref!r} is not an eligible nonenchantment, nonland permanent"
                )
            prev_chosen = list(effect.get("_chosen", ()))
            prev_chosen.append((chosen_ref, str(eligible[chosen_ref]), target_player))
            return SemanticChoiceCompletion(
                prepend_effects=(
                    {
                        "op": GUFF_REWRITES_HISTORY_OP,
                        "p2_b3_09_version": 1,
                        "player": caster,
                        "_caster": caster,
                        "_stack_ref": stack_ref,
                        "_phase": "choose_targets",
                        "_order": order,
                        "_chosen": tuple(prev_chosen),
                    },
                ),
            )

        if phase == "cast_exiled":
            pick = response.get("choice")
            if type(pick) is not str or pick not in {"cast", "decline"}:
                raise SemanticChoiceError(
                    f"Expected 'cast' or 'decline' for Guff Rewrites History (got {pick!r})"
                )
            cast_index = int(effect.get("_cast_index", 0))
            entry = effect.get("_entry")
            if not isinstance(entry, Mapping):
                raise SemanticChoiceError("Guff Rewrites History free-cast continuation is missing entry")
            intents: tuple[Any, ...] = ()
            if pick == "cast":
                intents = (
                    GuffRewritesHistoryFreeCastIntent(
                        actor=str(entry["player"]),
                        stack_ref=stack_ref,
                        card_ref=str(entry["ref"]),
                        expected_logical_object_id=str(entry["logical_object_id"]),
                        reason=f"{GUFF_REWRITES_HISTORY_NAME}:{stack_ref}:free-cast",
                    ),
                )
            return SemanticChoiceCompletion(
                intents=intents,
                prepend_effects=(
                    {
                        "op": GUFF_REWRITES_HISTORY_OP,
                        "p2_b3_09_version": 1,
                        "player": caster,
                        "_caster": caster,
                        "_stack_ref": stack_ref,
                        "_phase": "cast_exiled",
                        "_order": order,
                        "_cast_index": cast_index + 1,
                        "_exiled_queue": tuple(effect.get("_exiled_queue", ())),
                    },
                ),
            )

        raise SemanticChoiceError(f"Unknown Guff Rewrites History completion phase: {phase!r}")


# ---------------------------------------------------------------------------
# 2. Harsh Mercy
# ---------------------------------------------------------------------------

def _harsh_mercy_state(
    effect: Mapping[str, Any],
    query: Any,
) -> tuple[str, str, tuple[str, ...], tuple[tuple[str, str], ...], str | None]:
    if effect.get("p2_b3_09_version") != 1:
        raise SemanticChoiceError("Harsh Mercy effect version is invalid")
    caster = effect.get("_caster")
    stack_ref = effect.get("_stack_ref")
    raw_order = effect.get("_order", ())
    if type(caster) is not str or type(stack_ref) is not str:
        raise SemanticChoiceError("Harsh Mercy effect is malformed")
    order = tuple(str(s) for s in raw_order if type(s) is str)
    raw_chosen = effect.get("_chosen_types", ())
    chosen: list[tuple[str, str]] = []
    seen: set[str] = set()
    for row in raw_chosen:
        if (
            not isinstance(row, (list, tuple))
            or len(row) != 2
            or type(row[0]) is not str
            or type(row[1]) is not str
            or row[1].casefold() not in CREATURE_SUBTYPES
        ):
            raise SemanticChoiceError("Harsh Mercy chosen creature types are malformed")
        seen.add(row[0])
        chosen.append((row[0], row[1].casefold()))

    active = set(query.active_seats)
    next_player = next((seat for seat in order if seat in active and seat not in seen), None)
    return caster, stack_ref, order, tuple(chosen), next_player


@dataclass(frozen=True, slots=True)
class HarshMercyChoiceHandler:
    operation: str = HARSH_MERCY_OP
    handler_id: str = HARSH_MERCY_HANDLER_ID
    schema_version: int = 1
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = ("101.4", "205.3m", "608.2c", "701.7", "701.15")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "p2_b3_09_version",
        "player",
        "_caster",
        "_stack_ref",
        "_order",
        "_chosen_types",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "choosing_player",
        "chosen_types",
    )
    mutation_path: tuple[str, ...] = ("HarshMercyDestroyIntent",)
    replay_fixture: str = "harsh-mercy"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_69",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        caster, stack_ref, order, chosen, next_player = _harsh_mercy_state(effect, context.query)
        if next_player is None:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    HarshMercyDestroyIntent(
                        actor=caster,
                        stack_ref=stack_ref,
                        chosen_types=chosen,
                        reason=f"{HARSH_MERCY_NAME}:{stack_ref}",
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="All players chose a creature type for Harsh Mercy.",
                ),
            )

        continuation = FrozenMap(
            {
                "op": HARSH_MERCY_OP,
                "p2_b3_09_version": 1,
                "player": next_player,
                "_caster": caster,
                "_stack_ref": stack_ref,
                "_order": order,
                "_chosen_types": chosen,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{HARSH_MERCY_NAME} — {next_player}: Choose a creature type.",
                choice=ScalarChoice(
                    field_name="choice",
                    legal_values=CANONICAL_CREATURE_TYPES,
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": HARSH_MERCY_NAME,
                        "choosing_player": next_player,
                        "chosen_types": FrozenMap({seat: ctype for seat, ctype in chosen}),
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
        caster, stack_ref, order, chosen, next_player = _harsh_mercy_state(
            continuation.effect, query
        )
        if next_player is None:
            raise SemanticChoiceError("All Harsh Mercy choices have already been made")
        pick = response.get("choice")
        if type(pick) is not str:
            raise SemanticChoiceError("Harsh Mercy creature type choice must be a string")
        normalized = pick.strip().casefold()
        if normalized not in CREATURE_SUBTYPES:
            raise SemanticChoiceError(f"Invalid creature type for Harsh Mercy: {pick!r}")
        updated_chosen = (*chosen, (next_player, normalized))
        return SemanticChoiceCompletion(
            prepend_effects=(
                {
                    "op": HARSH_MERCY_OP,
                    "p2_b3_09_version": 1,
                    "player": caster,
                    "_caster": caster,
                    "_stack_ref": stack_ref,
                    "_order": order,
                    "_chosen_types": updated_chosen,
                },
            ),
        )


P2_B3_09_CHOICE_HANDLERS: tuple[Any, ...] = (
    GuffRewritesHistoryChoiceHandler(),
    HarshMercyChoiceHandler(),
)


# === p2_b5_25_choices ===
def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "artifact_ref",
            "card_ref",
            "object_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-ref response: {type(response).__name__}")


def _extract_scalar_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "mode", "option"):
            if key in response:
                val = response[key]
                if isinstance(val, str):
                    return val
    raise SemanticChoiceError(f"Unsupported scalar choice response: {type(response).__name__}")




def _widows_followup(
    *,
    mode: str,
    actor: str,
    source_ref: str,
    threshold: int,
    used_teamwork: bool,
    teamwork_refs: tuple[str, ...],
    teamwork_already_paid: bool,
    turn_sequence: int,
) -> FrozenMap:
    op = WIDOWS_BITE_DEATHTOUCH_OP if mode == WIDOWS_MODE_DEATHTOUCH else WIDOWS_BITE_MINUS_TWO_OP
    return FrozenMap(
        {
            "op": op,
            "p2_b5_25_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
            "threshold": threshold,
            "used_teamwork": used_teamwork,
            "teamwork_refs": teamwork_refs,
            "teamwork_already_paid": teamwork_already_paid,
            "turn_sequence": turn_sequence,
        }
    )


# ---------------------------------------------------------------------------
# 1. Vision of Love — optional sacrifice artifact or discard card, draw 2
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class VisionOfLoveChoiceHandler:
    operation: str = VISION_OF_LOVE_OP
    handler_id: str = VISION_OF_LOVE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.optional_cost_draw"
    rule_references: tuple[str, ...] = ("121.1", "603.5", "608.2", "701.8", "701.17")
    capability_dependencies: tuple[str, ...] = (VISION_OF_LOVE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_25_version",
        "_actor",
        "_source_ref",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.hand",
        "players.zones.library",
    )
    replay_fixture: str = "vision_of_love_choice"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_25_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_25_version for {VISION_OF_LOVE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))

        artifact_refs = tuple(
            effect.get("legal_artifact_refs")
            if "legal_artifact_refs" in effect
            else legal_artifacts_controlled_by(context, actor)
        )
        hand_refs = tuple(
            effect.get("legal_hand_refs")
            if "legal_hand_refs" in effect
            else legal_hand_card_refs(context, actor)
        )

        options: list[str] = [VISION_OPTION_DECLINE]
        if artifact_refs:
            options.append(VISION_OPTION_SACRIFICE_ARTIFACT)
        if hand_refs:
            options.append(VISION_OPTION_DISCARD_CARD)

        continuation = FrozenMap(
            {
                "op": VISION_OF_LOVE_OP,
                "p2_b5_25_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "turn_sequence": turn_seq,
            }
        )

        if len(options) == 1:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="no_artifact_or_hand_card_to_pay",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"{VISION_OF_LOVE_NAME}: you may sacrifice an artifact or discard a card to draw two cards.",
            choice=ScalarChoice(
                field_name="option",
                legal_values=tuple(options),
            ),
            public_context=FrozenMap(
                {
                    "card_name": VISION_OF_LOVE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "options": tuple(options),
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
        if effect.get("p2_b5_25_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_25_version for {VISION_OF_LOVE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))

        option = _extract_scalar_value(response, "option")
        if option == VISION_OPTION_DECLINE:
            return SemanticChoiceCompletion(intents=(), prepend_effects=())

        if option == VISION_OPTION_SACRIFICE_ARTIFACT:
            artifact_refs = tuple(
                effect.get("legal_artifact_refs")
                if "legal_artifact_refs" in effect
                else legal_artifacts_controlled_by(context, actor)
            )
            if not artifact_refs:
                raise SemanticChoiceError(
                    f"{VISION_OF_LOVE_NAME}: no legal artifact available to sacrifice"
                )
            followup = FrozenMap(
                {
                    "op": VISION_OF_LOVE_SACRIFICE_OP,
                    "p2_b5_25_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "turn_sequence": turn_seq,
                }
            )
            return SemanticChoiceCompletion(intents=(), prepend_effects=(followup,))

        if option == VISION_OPTION_DISCARD_CARD:
            hand_refs = tuple(
                effect.get("legal_hand_refs")
                if "legal_hand_refs" in effect
                else legal_hand_card_refs(context, actor)
            )
            if not hand_refs:
                raise SemanticChoiceError(
                    f"{VISION_OF_LOVE_NAME}: no card available in hand to discard"
                )
            followup = FrozenMap(
                {
                    "op": VISION_OF_LOVE_DISCARD_OP,
                    "p2_b5_25_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "turn_sequence": turn_seq,
                }
            )
            return SemanticChoiceCompletion(intents=(), prepend_effects=(followup,))

        raise SemanticChoiceError(f"{VISION_OF_LOVE_NAME}: invalid option {option!r}")


@dataclass(frozen=True, slots=True)
class VisionOfLoveSacrificeArtifactChoiceHandler:
    operation: str = VISION_OF_LOVE_SACRIFICE_OP
    handler_id: str = VISION_OF_LOVE_SACRIFICE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.optional_cost_draw"
    rule_references: tuple[str, ...] = ("121.1", "608.2", "701.17")
    capability_dependencies: tuple[str, ...] = (VISION_OF_LOVE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_25_version",
        "_actor",
        "_source_ref",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield", "players.zones.library", "players.zones.hand")
    replay_fixture: str = "vision_of_love_sac_artifact"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_25_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_25_version for {VISION_OF_LOVE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = tuple(
            effect.get("legal_artifact_refs")
            if "legal_artifact_refs" in effect
            else legal_artifacts_controlled_by(context, actor)
        )

        if not legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="no_legal_artifact_to_sacrifice",
                    prepend_effects=(),
                ),
            )

        continuation = FrozenMap(
            {
                "op": VISION_OF_LOVE_SACRIFICE_OP,
                "p2_b5_25_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "turn_sequence": turn_seq,
            }
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose an artifact you control to sacrifice for {VISION_OF_LOVE_NAME}.",
            choice=ObjectChoice(
                field_name="artifact_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": VISION_OF_LOVE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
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
        if effect.get("p2_b5_25_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_25_version for {VISION_OF_LOVE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = set(
            effect.get("legal_artifact_refs")
            if "legal_artifact_refs" in effect
            else legal_artifacts_controlled_by(context, actor)
        )
        artifact_ref = _extract_single_ref(response, "artifact_ref")
        if artifact_ref not in legal:
            raise SemanticChoiceError(
                f"{VISION_OF_LOVE_NAME}: illegal artifact {artifact_ref!r}"
            )
        intent = VisionOfLoveSacrificeArtifactIntent(
            source_ref=source_ref,
            controller=actor,
            artifact_ref=artifact_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


@dataclass(frozen=True, slots=True)
class VisionOfLoveDiscardCardChoiceHandler:
    operation: str = VISION_OF_LOVE_DISCARD_OP
    handler_id: str = VISION_OF_LOVE_DISCARD_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.optional_cost_draw"
    rule_references: tuple[str, ...] = ("121.1", "608.2", "701.8")
    capability_dependencies: tuple[str, ...] = (VISION_OF_LOVE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_25_version",
        "_actor",
        "_source_ref",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players.zones.hand", "players.zones.library")
    replay_fixture: str = "vision_of_love_discard_card"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_25_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_25_version for {VISION_OF_LOVE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = tuple(
            effect.get("legal_hand_refs")
            if "legal_hand_refs" in effect
            else legal_hand_card_refs(context, actor)
        )

        if not legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="no_card_in_hand_to_discard",
                    prepend_effects=(),
                ),
            )

        continuation = FrozenMap(
            {
                "op": VISION_OF_LOVE_DISCARD_OP,
                "p2_b5_25_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "turn_sequence": turn_seq,
            }
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose a card from your hand to discard for {VISION_OF_LOVE_NAME}.",
            choice=ObjectChoice(
                field_name="card_ref",
                legal_refs=legal,
                zones=("hand",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": VISION_OF_LOVE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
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
        if effect.get("p2_b5_25_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_25_version for {VISION_OF_LOVE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = set(
            effect.get("legal_hand_refs")
            if "legal_hand_refs" in effect
            else legal_hand_card_refs(context, actor)
        )
        card_ref = _extract_single_ref(response, "card_ref")
        if card_ref not in legal:
            raise SemanticChoiceError(
                f"{VISION_OF_LOVE_NAME}: illegal hand card {card_ref!r}"
            )
        intent = VisionOfLoveDiscardCardIntent(
            source_ref=source_ref,
            controller=actor,
            card_ref=card_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Widow's Bite — Teamwork 3 keyword node (auto-continue)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WidowsBiteKeywordChoiceHandler:
    operation: str = WIDOWS_BITE_KEYWORD_OP
    handler_id: str = WIDOWS_BITE_KEYWORD_HANDLER_ID
    schema_version: int = 1
    family: str = "keyword.teamwork"
    rule_references: tuple[str, ...] = ("702.194",)
    capability_dependencies: tuple[str, ...] = (TEAMWORK_KEYWORD_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ()
    replay_fixture: str = "widows_bite_keyword"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            auto_continue=AutoContinue(
                reason="teamwork_keyword_cast_time_cost",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        return SemanticChoiceCompletion(intents=(), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Widow's Bite — modal spell (choose one, or both with teamwork)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WidowsBiteChoiceHandler:
    operation: str = WIDOWS_BITE_OP
    handler_id: str = WIDOWS_BITE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.modal_teamwork"
    rule_references: tuple[str, ...] = ("608.2", "700.2", "702.194")
    capability_dependencies: tuple[str, ...] = (WIDOWS_BITE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_25_version",
        "_actor",
        "_source_ref",
        "threshold",
        "used_teamwork",
        "teamwork_refs",
        "teamwork_already_paid",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield",)
    replay_fixture: str = "widows_bite_modal"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_25_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_25_version for {WIDOWS_BITE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        threshold, used_teamwork, teamwork_refs, already_paid = _extract_teamwork_fields(
            effect, WIDOWS_BITE_THRESHOLD
        )

        if used_teamwork:
            # Teamwork replaces "choose one" with "choose both".
            # Only the first follow-up executes any deferred teamwork tap payment.
            first_followup = _widows_followup(
                mode=WIDOWS_MODE_DEATHTOUCH,
                actor=actor,
                source_ref=source_ref,
                threshold=threshold,
                used_teamwork=True,
                teamwork_refs=teamwork_refs,
                teamwork_already_paid=already_paid,
                turn_sequence=turn_seq,
            )
            second_followup = _widows_followup(
                mode=WIDOWS_MODE_MINUS_TWO,
                actor=actor,
                source_ref=source_ref,
                threshold=threshold,
                used_teamwork=True,
                teamwork_refs=teamwork_refs,
                teamwork_already_paid=True,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="teamwork_choose_both",
                    prepend_effects=(first_followup, second_followup),
                ),
            )

        continuation = FrozenMap(
            {
                "op": WIDOWS_BITE_OP,
                "p2_b5_25_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "threshold": threshold,
                "used_teamwork": used_teamwork,
                "teamwork_refs": teamwork_refs,
                "teamwork_already_paid": already_paid,
                "turn_sequence": turn_seq,
            }
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose a mode for {WIDOWS_BITE_NAME}.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=WIDOWS_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": WIDOWS_BITE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "modes": WIDOWS_MODES,
                    "used_teamwork": False,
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
        if effect.get("p2_b5_25_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_25_version for {WIDOWS_BITE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        threshold, used_teamwork, teamwork_refs, already_paid = _extract_teamwork_fields(
            effect, WIDOWS_BITE_THRESHOLD
        )

        mode = _extract_scalar_value(response, "mode")
        if mode not in WIDOWS_MODES:
            raise SemanticChoiceError(f"{WIDOWS_BITE_NAME}: invalid mode {mode!r}")

        followup = _widows_followup(
            mode=mode,
            actor=actor,
            source_ref=source_ref,
            threshold=threshold,
            used_teamwork=used_teamwork,
            teamwork_refs=teamwork_refs,
            teamwork_already_paid=already_paid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(), prepend_effects=(followup,))


# ---------------------------------------------------------------------------
# 4. Widow's Bite mode 1 — target creature gains deathtouch until EOT
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WidowsBiteDeathtouchChoiceHandler:
    operation: str = WIDOWS_BITE_DEATHTOUCH_OP
    handler_id: str = WIDOWS_BITE_DEATHTOUCH_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.modal_teamwork"
    rule_references: tuple[str, ...] = ("608.2b", "613.1f", "702.2")
    capability_dependencies: tuple[str, ...] = (WIDOWS_BITE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_25_version",
        "_actor",
        "_source_ref",
        "threshold",
        "used_teamwork",
        "teamwork_refs",
        "teamwork_already_paid",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield",)
    replay_fixture: str = "widows_bite_deathtouch"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_25_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_25_version for {WIDOWS_BITE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        threshold, used_teamwork, teamwork_refs, already_paid = _extract_teamwork_fields(
            effect, WIDOWS_BITE_THRESHOLD
        )
        legal = tuple(effect.get("legal_creature_refs") or legal_creatures_on_battlefield(context))

        continuation = FrozenMap(
            {
                "op": WIDOWS_BITE_DEATHTOUCH_OP,
                "p2_b5_25_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "threshold": threshold,
                "used_teamwork": used_teamwork,
                "teamwork_refs": teamwork_refs,
                "teamwork_already_paid": already_paid,
                "turn_sequence": turn_seq,
            }
        )

        if not legal:
            intent = WidowsBiteDeathtouchIntent(
                source_ref=source_ref,
                controller=actor,
                target_ref="",
                teamwork_threshold=threshold,
                used_teamwork=used_teamwork,
                teamwork_refs=teamwork_refs,
                teamwork_already_paid=already_paid,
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
            prompt=f"Choose target creature to gain deathtouch until end of turn ({WIDOWS_BITE_NAME}).",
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
                    "card_name": WIDOWS_BITE_NAME,
                    "mode": WIDOWS_MODE_DEATHTOUCH,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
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
        if effect.get("p2_b5_25_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_25_version for {WIDOWS_BITE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        threshold, used_teamwork, teamwork_refs, already_paid = _extract_teamwork_fields(
            effect, WIDOWS_BITE_THRESHOLD
        )
        legal = set(effect.get("legal_creature_refs") or legal_creatures_on_battlefield(context))

        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"{WIDOWS_BITE_NAME}: illegal target creature {target_ref!r}"
            )
        intent = WidowsBiteDeathtouchIntent(
            source_ref=source_ref,
            controller=actor,
            target_ref=target_ref,
            teamwork_threshold=threshold,
            used_teamwork=used_teamwork,
            teamwork_refs=teamwork_refs,
            teamwork_already_paid=already_paid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 5. Widow's Bite mode 2 — target creature gets -2/-2 until EOT
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WidowsBiteMinusTwoChoiceHandler:
    operation: str = WIDOWS_BITE_MINUS_TWO_OP
    handler_id: str = WIDOWS_BITE_MINUS_TWO_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.modal_teamwork"
    rule_references: tuple[str, ...] = ("608.2b", "613.4c")
    capability_dependencies: tuple[str, ...] = (WIDOWS_BITE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_25_version",
        "_actor",
        "_source_ref",
        "threshold",
        "used_teamwork",
        "teamwork_refs",
        "teamwork_already_paid",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield",)
    replay_fixture: str = "widows_bite_minus_two"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_25_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_25_version for {WIDOWS_BITE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        threshold, used_teamwork, teamwork_refs, already_paid = _extract_teamwork_fields(
            effect, WIDOWS_BITE_THRESHOLD
        )
        legal = tuple(effect.get("legal_creature_refs") or legal_creatures_on_battlefield(context))

        continuation = FrozenMap(
            {
                "op": WIDOWS_BITE_MINUS_TWO_OP,
                "p2_b5_25_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "threshold": threshold,
                "used_teamwork": used_teamwork,
                "teamwork_refs": teamwork_refs,
                "teamwork_already_paid": already_paid,
                "turn_sequence": turn_seq,
            }
        )

        if not legal:
            intent = WidowsBiteMinusTwoIntent(
                source_ref=source_ref,
                controller=actor,
                target_ref="",
                teamwork_threshold=threshold,
                used_teamwork=used_teamwork,
                teamwork_refs=teamwork_refs,
                teamwork_already_paid=already_paid,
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
            prompt=f"Choose target creature to get -2/-2 until end of turn ({WIDOWS_BITE_NAME}).",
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
                    "card_name": WIDOWS_BITE_NAME,
                    "mode": WIDOWS_MODE_MINUS_TWO,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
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
        if effect.get("p2_b5_25_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_25_version for {WIDOWS_BITE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        threshold, used_teamwork, teamwork_refs, already_paid = _extract_teamwork_fields(
            effect, WIDOWS_BITE_THRESHOLD
        )
        legal = set(effect.get("legal_creature_refs") or legal_creatures_on_battlefield(context))

        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"{WIDOWS_BITE_NAME}: illegal target creature {target_ref!r}"
            )
        intent = WidowsBiteMinusTwoIntent(
            source_ref=source_ref,
            controller=actor,
            target_ref=target_ref,
            teamwork_threshold=threshold,
            used_teamwork=used_teamwork,
            teamwork_refs=teamwork_refs,
            teamwork_already_paid=already_paid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_25_CHOICE_HANDLERS = (
    VisionOfLoveChoiceHandler(),
    VisionOfLoveSacrificeArtifactChoiceHandler(),
    VisionOfLoveDiscardCardChoiceHandler(),
    WidowsBiteKeywordChoiceHandler(),
    WidowsBiteChoiceHandler(),
    WidowsBiteDeathtouchChoiceHandler(),
    WidowsBiteMinusTwoChoiceHandler(),
)


__all__ = [
    "GuffRewritesHistoryChoiceHandler",
    "HarshMercyChoiceHandler",
    "P2_B3_09_CHOICE_HANDLERS",
]
