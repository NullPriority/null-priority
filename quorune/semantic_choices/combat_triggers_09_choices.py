"""Consolidated P2 Stage B choices module: combat_triggers_09_choices.

Bundles: p2_b1_24_choices, p2_b2_01_choices, p2_b4_25_choices, p2_b5_10_choices, p2_b7_35_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.combat_triggers_13_runtime import (
    LONIS_HANDLER_ID,
    LONIS_NAME,
    LONIS_OP,
    LONIS_RUNTIME_DEPS,
    LonisRevealPutIntent,
    PERMANENT_TYPES,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.combat_triggers_11_runtime import (
    TAGGERDY_BATTALION_HANDLER_ID,
    TAGGERDY_BATTALION_OP,
    TAGGERDY_NAME,
    TAGGERDY_RUNTIME_DEPS,
    TaggerdyBattalionEntryIntent,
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
from .token_destination_plans import legal_attacking_destinations
from .semantic_choice_helpers_01 import shared_row_mana_value_01e1a63a as _row_mana_value
from ..semantic_runtime.combat_triggers_14_runtime import (
    OPEN_INTO_WONDER_CAPABILITY,
    OPEN_INTO_WONDER_HANDLER_ID,
    OPEN_INTO_WONDER_NAME,
    OPEN_INTO_WONDER_OP,
    TROMOKRATIS_ALL_BLOCK_CAPABILITY,
    TROMOKRATIS_ALL_BLOCK_HANDLER_ID,
    TROMOKRATIS_ALL_BLOCK_OP,
    TROMOKRATIS_HEXPROOF_CAPABILITY,
    TROMOKRATIS_HEXPROOF_HANDLER_ID,
    TROMOKRATIS_HEXPROOF_OP,
    TROMOKRATIS_NAME,
    OpenIntoWonderIntent,
    TromokratisAllBlockRestrictionIntent,
    TromokratisConditionalHexproofIntent,
    _current_turn_sequence,
    legal_battlefield_creatures,
)
from .semantic_choice_helpers_01 import shared_extract_selected_refs_0afef171 as _extract_selected_refs
from ..semantic_runtime.combat_triggers_tactical_battle_runtime import (
    BATTLE_SCARRED_GOBLIN_CAPABILITY,
    BATTLE_SCARRED_GOBLIN_DAMAGE,
    BATTLE_SCARRED_GOBLIN_HANDLER_ID,
    BATTLE_SCARRED_GOBLIN_NAME,
    BATTLE_SCARRED_GOBLIN_OP,
    TACTICAL_OFFICER_CAPABILITY,
    TACTICAL_OFFICER_HANDLER_ID,
    TACTICAL_OFFICER_NAME,
    TACTICAL_OFFICER_OP,
    TACTICAL_OFFICER_POWER_THRESHOLD,
    BattleScarredGoblinIntent,
    TacticalOfficerIntent,
    collect_blocking_creature_refs,
)
from .model import (
    AutoContinue,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
)
from ..semantic_runtime.combat_triggers_18_runtime import (
    DEMONFIRE_CAPABILITY,
    DEMONFIRE_HANDLER_ID,
    DEMONFIRE_NAME,
    DEMONFIRE_OP,
    RUBBLEBELT_RAIDERS_CAPABILITY,
    RUBBLEBELT_RAIDERS_HANDLER_ID,
    RUBBLEBELT_RAIDERS_NAME,
    RUBBLEBELT_RAIDERS_OP,
    DemonfireIntent,
    RubblebeltRaidersIntent,
    _resolve_state,
    demonfire_legal_targets,
    is_demonfire_hellbent,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# === p2_b1_24_choices ===
def _row_is_eligible_lonis_pick(row: Any, x_value: int) -> bool:
    types = {str(t).casefold() for t in row.types}
    if "land" in types or not (types & PERMANENT_TYPES):
        return False
    mv = row.mana_value
    if type(mv) is int:
        return mv <= x_value
    if type(mv) is float:
        return int(mv) <= x_value
    return False


@dataclass(frozen=True, slots=True)
class LonisRevealPutChoiceHandler:
    operation: str = LONIS_OP
    handler_id: str = LONIS_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("202.3", "602.2", "608.2b", "701.16", "701.17")
    capability_dependencies: tuple[str, ...] = LONIS_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_24_version",
        "player",
        "x_value",
        "target_player",
        "_fizzled",
        "_revealed_refs",
        "_revealed_logical_ids",
        "_eligible_map",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "target_player",
        "x_value",
        "revealed_refs",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("LonisRevealPutIntent(battlefield|bottom_random)",)
    replay_fixture: str = "lonis-cryptozoologist"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_14",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        x_value = effect.get("x_value")
        target_player = effect.get("target_player")
        fizzled = bool(effect.get("_fizzled", False))
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or type(x_value) is not int
            or x_value < 0
            or type(target_player) is not str
            or not target_player
        ):
            raise SemanticChoiceError("Lonis reveal-put effect is malformed")

        if fizzled or target_player == player or target_player not in context.query.active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="Target opponent is no longer legal; Lonis's ability does nothing.",
                ),
            )

        if x_value == 0:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="X is 0; no cards are revealed.",
                ),
            )

        lib_refs = tuple(context.query.library_refs(target_player, top_first=True)[:x_value])
        if not lib_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason=f"{target_player}'s library is empty; no cards are revealed.",
                ),
            )

        revealed_refs: list[str] = []
        revealed_logical_ids: list[str] = []
        eligible_map: dict[str, str] = {}
        for ref in lib_refs:
            row = context.query.object(ref, zones=("library",))
            if row is None or row.owner != target_player:
                continue
            revealed_refs.append(row.ref)
            revealed_logical_ids.append(row.logical_object_id)
            if _row_is_eligible_lonis_pick(row, x_value):
                eligible_map[row.ref] = row.logical_object_id

        if not revealed_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No cards could be revealed.",
                ),
            )

        reason = LONIS_NAME
        if not eligible_map:
            intent = LonisRevealPutIntent(
                actor=player,
                stack_ref=context.stack_ref,
                target_player=target_player,
                x_value=x_value,
                revealed_refs=tuple(revealed_refs),
                revealed_logical_ids=tuple(revealed_logical_ids),
                chosen_ref=None,
                chosen_logical_id=None,
                reason=reason,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({
                    **dict(effect),
                    "_revealed_refs": list(revealed_refs),
                    "_revealed_logical_ids": list(revealed_logical_ids),
                    "_eligible_map": {},
                }),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=(
                        f"No revealed nonland permanent card had mana value {x_value} or less; "
                        f"all {len(revealed_refs)} revealed card(s) go to the bottom randomly."
                    ),
                ),
            )

        legal_refs = tuple(sorted(eligible_map))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"You may put a nonland permanent card with mana value {x_value} or less "
                    f"from among the revealed cards onto the battlefield under your control. "
                    f"The rest go on the bottom of {target_player}'s library in a random order."
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("library",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="public",
                ),
                public_context=FrozenMap({
                    "target_player": target_player,
                    "x_value": x_value,
                    "revealed_refs": list(revealed_refs),
                }),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "_revealed_refs": list(revealed_refs),
                "_revealed_logical_ids": list(revealed_logical_ids),
                "_eligible_map": eligible_map,
            }),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        x_value = effect.get("x_value")
        target_player = effect.get("target_player")
        revealed_refs = effect.get("_revealed_refs")
        revealed_logical_ids = effect.get("_revealed_logical_ids")
        eligible_map = effect.get("_eligible_map")
        if (
            type(player) is not str
            or player not in query.active_seats
            or type(x_value) is not int
            or x_value < 0
            or type(target_player) is not str
            or not isinstance(revealed_refs, (list, tuple))
            or not isinstance(revealed_logical_ids, (list, tuple))
            or len(revealed_refs) != len(revealed_logical_ids)
            or not isinstance(eligible_map, Mapping)
        ):
            raise SemanticChoiceError("Lonis reveal-put continuation is invalid")

        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose at most one nonland permanent card from the revealed cards")

        chosen_ref: str | None = None
        chosen_logical_id: str | None = None
        if selected:
            ref = selected[0]
            if type(ref) is not str or ref not in eligible_map:
                raise SemanticChoiceError(f"Card {ref!r} is not an eligible Lonis choice")
            chosen_ref = ref
            chosen_logical_id = str(eligible_map[ref])

        intent = LonisRevealPutIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            target_player=target_player,
            x_value=x_value,
            revealed_refs=tuple(str(r) for r in revealed_refs),
            revealed_logical_ids=tuple(str(lid) for lid in revealed_logical_ids),
            chosen_ref=chosen_ref,
            chosen_logical_id=chosen_logical_id,
            reason=LONIS_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# === p2_b2_01_choices ===
def _eligible_hand_creatures(query: Any, player: str, max_mv: int) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("hand",), owner=player):
        types = {str(t).casefold() for t in row.types}
        if "creature" not in types:
            continue
        if _row_mana_value(row) <= max_mv:
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


def _defender_options(query: Any, player: str) -> tuple[tuple[str, str | None], ...]:
    if not getattr(query, "attacking_token_entry_allowed", False):
        return ()
    dests = legal_attacking_destinations(query, player)
    result: list[tuple[str, str | None]] = []
    for ref in dests:
        if ref in query.active_seats:
            result.append((ref, None))
        else:
            row = query.object(ref, zones=("battlefield",))
            if row is not None:
                result.append((ref, row.logical_object_id))
    return tuple(result)


@dataclass(frozen=True, slots=True)
class TaggerdyBattalionEntryChoiceHandler:
    operation: str = TAGGERDY_BATTALION_OP
    handler_id: str = TAGGERDY_BATTALION_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.4", "603.2", "608.2h")
    capability_dependencies: tuple[str, ...] = TAGGERDY_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_01_version",
        "player",
        "max_mana_value",
        "_step",
        "_candidates",
        "_selected_ref",
        "_selected_logical",
        "_defenders",
    )
    private_data: tuple[str, ...] = ("_candidates", "_selected_ref", "_selected_logical")
    projected_fields: tuple[str, ...] = (
        "prompt",
        "max_mana_value",
        "legal_actions.choice_schema.legal_refs",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("ZoneTransitionOwner.move_cards_simultaneously(tapped=True, attacking_entries)",)
    replay_fixture: str = "paladin-elizabeth-taggerdy"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_16",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        max_mv = effect.get("max_mana_value")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or type(max_mv) is not int
        ):
            raise SemanticChoiceError("Paladin Elizabeth Taggerdy Battalion effect is malformed")
        step = effect.get("_step", "select_card")
        if step == "select_defender":
            defenders = effect.get("_defenders") or ()
            if not defenders:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(reason="No legal defending recipient."),
                )
            option_ids = tuple(ref for ref, _ in defenders)
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt="Choose which player, planeswalker, or battle the entering creature is attacking.",
                    choice=ScalarChoice(
                        "defender",
                        option_ids,
                    ),
                    public_context=FrozenMap({"max_mana_value": max_mv}),
                ),
                continuation_effect=FrozenMap(dict(effect)),
            )
        if max_mv < 0:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason=f"No creature card in your hand has mana value {max_mv} or less."),
            )
        candidates = _eligible_hand_creatures(context.query, player, max_mv)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason=f"No creature card in your hand has mana value {max_mv} or less.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"You may put a creature card with mana value {max_mv} or less "
                    f"from your hand onto the battlefield tapped and attacking."
                ),
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("hand",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="actor_private",
                    owner_relation="self",
                ),
                public_context=FrozenMap({"max_mana_value": max_mv}),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "_step": "select_card",
                "_candidates": candidates,
            }),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        max_mv = effect.get("max_mana_value")
        step = effect.get("_step", "select_card")
        if (
            type(player) is not str
            or player not in query.active_seats
            or type(max_mv) is not int
        ):
            raise SemanticChoiceError("Paladin Elizabeth Taggerdy continuation is invalid")
        reason = str(
            continuation.semantic_frame.label
            if hasattr(continuation.semantic_frame, "label")
            else TAGGERDY_NAME
        )
        if step == "select_defender":
            selected_ref = effect.get("_selected_ref")
            selected_logical = effect.get("_selected_logical")
            defenders = effect.get("_defenders") or ()
            chosen_defender = response.get("defender")
            if type(selected_ref) is not str or type(selected_logical) is not str:
                raise SemanticChoiceError("Taggerdy defender step lost its chosen card")
            defender_map = {ref: logical for ref, logical in defenders}
            if type(chosen_defender) is not str or chosen_defender not in defender_map:
                raise SemanticChoiceError(f"Defender {chosen_defender!r} is not a legal attack recipient")
            intent = TaggerdyBattalionEntryIntent(
                actor=player,
                stack_ref=continuation.stack_ref,
                card_ref=selected_ref,
                expected_logical_object_id=selected_logical,
                defender_ref=chosen_defender,
                defender_logical_object_id=defender_map[chosen_defender],
                reason=reason,
            )
            return SemanticChoiceCompletion(intents=(intent,))

        candidates = effect.get("_candidates")
        if not isinstance(candidates, Mapping):
            raise SemanticChoiceError("Paladin Elizabeth Taggerdy continuation is missing candidates")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose at most one creature card from your hand")
        if not selected:
            return SemanticChoiceCompletion()
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal Taggerdy entry card")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("hand",))
        if (
            row is None
            or row.owner != player
            or row.logical_object_id != expected_logical
            or "creature" not in {str(t).casefold() for t in row.types}
            or _row_mana_value(row) > max_mv
        ):
            return SemanticChoiceCompletion()

        defenders = _defender_options(query, player)
        if len(defenders) == 0:
            return SemanticChoiceCompletion(
                intents=(
                    TaggerdyBattalionEntryIntent(
                        actor=player,
                        stack_ref=continuation.stack_ref,
                        card_ref=ref,
                        expected_logical_object_id=expected_logical,
                        defender_ref=None,
                        defender_logical_object_id=None,
                        reason=reason,
                    ),
                )
            )
        if len(defenders) == 1:
            d_ref, d_logical = defenders[0]
            return SemanticChoiceCompletion(
                intents=(
                    TaggerdyBattalionEntryIntent(
                        actor=player,
                        stack_ref=continuation.stack_ref,
                        card_ref=ref,
                        expected_logical_object_id=expected_logical,
                        defender_ref=d_ref,
                        defender_logical_object_id=d_logical,
                        reason=reason,
                    ),
                )
            )
        followup = FrozenMap({
            "op": TAGGERDY_BATTALION_OP,
            "p2_b2_01_version": 1,
            "player": player,
            "max_mana_value": max_mv,
            "_step": "select_defender",
            "_selected_ref": ref,
            "_selected_logical": expected_logical,
            "_defenders": defenders,
        })
        return SemanticChoiceCompletion(prepend_effects=(followup,))


# === p2_b4_25_choices ===
# ---------------------------------------------------------------------------
# 1. Tromokratis — conditional hexproof
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TromokratisConditionalHexproofChoiceHandler:
    operation: str = TROMOKRATIS_HEXPROOF_OP
    handler_id: str = TROMOKRATIS_HEXPROOF_HANDLER_ID
    schema_version: int = 1
    family: str = "static.conditional_hexproof_unless_attacking_or_blocking"
    rule_references: tuple[str, ...] = ("604.1", "613.1f", "702.11")
    capability_dependencies: tuple[str, ...] = (TROMOKRATIS_HEXPROOF_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_25_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = ("players.stats",)
    replay_fixture: str = "tromokratis-conditional-hexproof"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_145",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_25_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_25_version for Tromokratis (conditional hexproof)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": TROMOKRATIS_HEXPROOF_OP,
                    "p2_b4_25_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            preparation_intents=(
                TromokratisConditionalHexproofIntent(
                    actor=actor,
                    source_ref=source_ref,
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{TROMOKRATIS_NAME}: evaluate conditional hexproof",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_25_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_25_version for Tromokratis (conditional hexproof)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        return SemanticChoiceCompletion(
            intents=(
                TromokratisConditionalHexproofIntent(
                    actor=actor,
                    source_ref=source_ref,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Tromokratis — all-or-nothing block restriction
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TromokratisAllBlockRestrictionChoiceHandler:
    operation: str = TROMOKRATIS_ALL_BLOCK_OP
    handler_id: str = TROMOKRATIS_ALL_BLOCK_HANDLER_ID
    schema_version: int = 1
    family: str = "static.cant_be_blocked_unless_all_block"
    rule_references: tuple[str, ...] = ("509.1b", "604.1", "604.2")
    capability_dependencies: tuple[str, ...] = (TROMOKRATIS_ALL_BLOCK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_25_version",
        "_actor",
        "_source_ref",
        "defending_player",
        "assigned_blocker_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "defending_player",
    )
    mutation_path: tuple[str, ...] = ("players.stats",)
    replay_fixture: str = "tromokratis-all-block-restriction"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_145",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_25_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_25_version for Tromokratis (all-block restriction)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        defending_player = str(effect.get("defending_player") or "")
        assigned = tuple(
            str(r) for r in (effect.get("assigned_blocker_refs") or ())
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": TROMOKRATIS_ALL_BLOCK_OP,
                    "p2_b4_25_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "defending_player": defending_player,
                    "assigned_blocker_refs": assigned,
                }
            ),
            preparation_intents=(
                TromokratisAllBlockRestrictionIntent(
                    actor=actor,
                    source_ref=source_ref,
                    defending_player=defending_player,
                    assigned_blocker_refs=assigned,
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{TROMOKRATIS_NAME}: evaluate all-block restriction",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_25_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_25_version for Tromokratis (all-block restriction)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        defending_player = str(effect.get("defending_player") or "")
        assigned = tuple(
            str(r) for r in (effect.get("assigned_blocker_refs") or ())
        )
        return SemanticChoiceCompletion(
            intents=(
                TromokratisAllBlockRestrictionIntent(
                    actor=actor,
                    source_ref=source_ref,
                    defending_player=defending_player,
                    assigned_blocker_refs=assigned,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Open into Wonder
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class OpenIntoWonderChoiceHandler:
    operation: str = OPEN_INTO_WONDER_OP
    handler_id: str = OPEN_INTO_WONDER_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.x_targets_unblockable_combat_draw"
    rule_references: tuple[str, ...] = (
        "107.3a",
        "509.1b",
        "603.2",
        "611.2a",
        "613.1f",
    )
    capability_dependencies: tuple[str, ...] = (OPEN_INTO_WONDER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_25_version",
        "_actor",
        "_source_ref",
        "x_value",
        "target_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "x_value",
        "candidate_refs",
    )
    mutation_path: tuple[str, ...] = ("players.stats", "annotations")
    replay_fixture: str = "open-into-wonder-unblockable-draw"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_145",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_25_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_25_version for Open into Wonder"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        x_raw = effect.get("x_value", 0)
        x_value = max(0, int(x_raw)) if x_raw is not None else 0
        turn_seq = _current_turn_sequence(context)

        preset_targets = tuple(
            str(r) for r in (effect.get("target_refs") or ()) if r
        )
        if x_value == 0:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": OPEN_INTO_WONDER_OP,
                        "p2_b4_25_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "x_value": 0,
                        "target_refs": (),
                    }
                ),
                preparation_intents=(
                    OpenIntoWonderIntent(
                        actor=actor,
                        source_ref=source_ref,
                        x_value=0,
                        target_refs=(),
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{OPEN_INTO_WONDER_NAME}: X is 0 (no targets)",
                    prepend_effects=(),
                ),
            )

        if preset_targets:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": OPEN_INTO_WONDER_OP,
                        "p2_b4_25_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "x_value": x_value,
                        "target_refs": preset_targets[:x_value],
                    }
                ),
                preparation_intents=(
                    OpenIntoWonderIntent(
                        actor=actor,
                        source_ref=source_ref,
                        x_value=x_value,
                        target_refs=preset_targets[:x_value],
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{OPEN_INTO_WONDER_NAME}: targets pre-selected on cast",
                    prepend_effects=(),
                ),
            )

        candidates = legal_battlefield_creatures(context)
        candidate_refs = tuple(str(c.ref) for c in candidates)
        if not candidate_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": OPEN_INTO_WONDER_OP,
                        "p2_b4_25_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "x_value": x_value,
                        "target_refs": (),
                    }
                ),
                preparation_intents=(
                    OpenIntoWonderIntent(
                        actor=actor,
                        source_ref=source_ref,
                        x_value=x_value,
                        target_refs=(),
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{OPEN_INTO_WONDER_NAME}: no legal creature targets",
                    prepend_effects=(),
                ),
            )

        max_select = min(x_value, len(candidate_refs))
        choice = ObjectChoice(
            field_name="target_refs",
            legal_refs=candidate_refs,
            zones=("battlefield",),
            minimum=max_select,
            maximum=max_select,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose {max_select} target creature(s) for {OPEN_INTO_WONDER_NAME}",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": OPEN_INTO_WONDER_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "x_value": x_value,
                    "candidate_refs": candidate_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": OPEN_INTO_WONDER_OP,
                    "p2_b4_25_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "x_value": x_value,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_25_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_25_version for Open into Wonder"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        x_raw = effect.get("x_value", 0)
        x_value = max(0, int(x_raw)) if x_raw is not None else 0
        turn_seq = _current_turn_sequence(context)

        selected = _extract_selected_refs(response, "target_refs")
        legal_refs = {str(c.ref) for c in legal_battlefield_creatures(context)}
        valid_unique: list[str] = []
        seen: set[str] = set()
        for ref in selected:
            if ref in legal_refs and ref not in seen:
                seen.add(ref)
                valid_unique.append(ref)
        if x_value >= 0:
            valid_unique = valid_unique[:x_value]

        return SemanticChoiceCompletion(
            intents=(
                OpenIntoWonderIntent(
                    actor=actor,
                    source_ref=source_ref,
                    x_value=x_value,
                    target_refs=tuple(valid_unique),
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


P2_B4_25_CHOICE_HANDLERS = (
    TromokratisConditionalHexproofChoiceHandler(),
    TromokratisAllBlockRestrictionChoiceHandler(),
    OpenIntoWonderChoiceHandler(),
)


# === p2_b5_10_choices ===
# ---------------------------------------------------------------------------
# 1. Tactical Officer
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TacticalOfficerChoiceHandler:
    operation: str = TACTICAL_OFFICER_OP
    handler_id: str = TACTICAL_OFFICER_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attacks_power_threshold_counter_untap"
    face_names: frozenset[str] = frozenset({TACTICAL_OFFICER_NAME})
    rule_references: tuple[str, ...] = (
        "122.1a",
        "400.7",
        "508.3a",
        "603.2",
        "613.4c",
        "701.21b",
    )
    capability_dependencies: tuple[str, ...] = (TACTICAL_OFFICER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_10_version",
        "_actor",
        "_source_ref",
        "power_at_trigger",
        "condition_met_at_trigger",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "power_at_trigger",
        "condition_met_at_trigger",
    )
    mutation_path: tuple[str, ...] = (
        "cards.counters",
        "cards.tapped",
    )
    replay_fixture: str = "tactical_officer_power_eight_attack_trigger"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_190",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_10_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_10_version for {TACTICAL_OFFICER_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        raw_power = effect.get("power_at_trigger")
        power_at_trigger = int(raw_power) if raw_power is not None else None
        if power_at_trigger is not None:
            condition_met = power_at_trigger >= TACTICAL_OFFICER_POWER_THRESHOLD
        else:
            condition_met = bool(effect.get("condition_met_at_trigger", True))

        intent = TacticalOfficerIntent(
            actor=actor,
            source_ref=source_ref,
            power_at_trigger=power_at_trigger,
            condition_met_at_trigger=condition_met,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": TACTICAL_OFFICER_OP,
                    "p2_b5_10_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "power_at_trigger": power_at_trigger,
                    "condition_met_at_trigger": condition_met,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="tactical_officer_trigger_resolution",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_10_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_10_version for {TACTICAL_OFFICER_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        raw_power = effect.get("power_at_trigger")
        power_at_trigger = int(raw_power) if raw_power is not None else None
        if power_at_trigger is not None:
            condition_met = power_at_trigger >= TACTICAL_OFFICER_POWER_THRESHOLD
        else:
            condition_met = bool(effect.get("condition_met_at_trigger", True))

        return SemanticChoiceCompletion(
            intents=(
                TacticalOfficerIntent(
                    actor=actor,
                    source_ref=source_ref,
                    power_at_trigger=power_at_trigger,
                    condition_met_at_trigger=condition_met,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Battle-Scarred Goblin
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BattleScarredGoblinChoiceHandler:
    operation: str = BATTLE_SCARRED_GOBLIN_OP
    handler_id: str = BATTLE_SCARRED_GOBLIN_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.becomes_blocked_damage_each_blocker"
    face_names: frozenset[str] = frozenset({BATTLE_SCARRED_GOBLIN_NAME})
    rule_references: tuple[str, ...] = (
        "113.7a",
        "120.3",
        "400.7",
        "509.1h",
        "509.3c",
        "603.2",
    )
    capability_dependencies: tuple[str, ...] = (BATTLE_SCARRED_GOBLIN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_10_version",
        "_actor",
        "_source_ref",
        "blocker_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "blocker_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards.marked_damage",
        "cards.counters",
        "players.life",
    )
    replay_fixture: str = "battle_scarred_goblin_blocked_damage_trigger"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_190",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_10_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_10_version for {BATTLE_SCARRED_GOBLIN_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        blocker_refs = collect_blocking_creature_refs(
            context,
            source_ref,
            effect.get("blocker_refs"),
        )
        intent = BattleScarredGoblinIntent(
            actor=actor,
            source_ref=source_ref,
            blocker_refs=blocker_refs,
            damage_amount=BATTLE_SCARRED_GOBLIN_DAMAGE,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": BATTLE_SCARRED_GOBLIN_OP,
                    "p2_b5_10_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "blocker_refs": blocker_refs,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="battle_scarred_goblin_trigger_resolution",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_10_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_10_version for {BATTLE_SCARRED_GOBLIN_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        blocker_refs = collect_blocking_creature_refs(
            context,
            source_ref,
            effect.get("blocker_refs"),
        )
        return SemanticChoiceCompletion(
            intents=(
                BattleScarredGoblinIntent(
                    actor=actor,
                    source_ref=source_ref,
                    blocker_refs=blocker_refs,
                    damage_amount=BATTLE_SCARRED_GOBLIN_DAMAGE,
                ),
            ),
            prepend_effects=(),
        )


P2_B5_10_CHOICE_HANDLERS = (
    TacticalOfficerChoiceHandler(),
    BattleScarredGoblinChoiceHandler(),
)


# === p2_b7_35_choices ===
def _extract_target_choice(response: Any) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in ("target", "value", "choice"):
            if key in response:
                return _extract_target_choice(response[key])
    raise SemanticChoiceError(
        f"Expected target string for '{DEMONFIRE_NAME}', got {response!r}"
    )


def _extract_nonneg_int(val: Any, default: int = 0) -> int:
    if isinstance(val, bool) or val is None:
        return default
    try:
        return max(0, int(val))
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class DemonfireChoiceHandler:
    handler_id: str = DEMONFIRE_HANDLER_ID
    operation: str = DEMONFIRE_OP
    capability: str = DEMONFIRE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.3",
        "CR 115.1a",
        "CR 120.3",
        "CR 207.2c",
        "CR 400.7",
        "CR 614.1a",
        "CR 615.12",
    )
    capability_dependencies: tuple[str, ...] = (DEMONFIRE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_value = _extract_nonneg_int(effect.get("x_value", 0), 0)
        target_ref = str(effect.get("target_ref") or "")
        target_player = str(effect.get("target_player") or "")
        prevent_damage = bool(effect.get("prevent_damage", False))
        hellbent = is_demonfire_hellbent(host_or_query, controller)

        if target_ref or target_player:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason=(
                        "demonfire_resolve_hellbent"
                        if hellbent
                        else "demonfire_resolve"
                    )
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    DemonfireIntent(
                        controller=controller,
                        source_ref=source_ref,
                        x_value=x_value,
                        target_ref=target_ref,
                        target_player=target_player,
                        prevent_damage=prevent_damage,
                    ),
                ),
            )

        legal_targets = demonfire_legal_targets(host_or_query)
        if not legal_targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="demonfire_no_legal_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    DemonfireIntent(
                        controller=controller,
                        source_ref=source_ref,
                        x_value=x_value,
                        prevent_damage=prevent_damage,
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["x_value"] = x_value
        continuation["prevent_damage"] = prevent_damage

        request = SemanticChoiceRequest(
            prompt=f"{DEMONFIRE_NAME}: Choose any target for {x_value} damage.",
            choice=ScalarChoice(
                field_name="target",
                legal_values=legal_targets,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DEMONFIRE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_value,
                    "hellbent": hellbent,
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
        x_value = _extract_nonneg_int(effect.get("x_value", 0), 0)
        prevent_damage = bool(effect.get("prevent_damage", False))
        selected = _extract_target_choice(response)
        legal_targets = demonfire_legal_targets(host_or_query)
        if selected not in legal_targets:
            raise SemanticChoiceError(
                f"Illegal target for {DEMONFIRE_NAME}: {selected!r}"
            )
        state = _resolve_state(host_or_query)
        players = getattr(state, "players", None) or {}
        if selected in players:
            target_player = selected
            target_ref = ""
        else:
            target_player = ""
            target_ref = selected
        return SemanticChoiceCompletion(
            intents=(
                DemonfireIntent(
                    controller=controller,
                    source_ref=source_ref,
                    x_value=x_value,
                    target_ref=target_ref,
                    target_player=target_player,
                    prevent_damage=prevent_damage,
                ),
            ),
        )


@dataclass(frozen=True)
class RubblebeltRaidersChoiceHandler:
    handler_id: str = RUBBLEBELT_RAIDERS_HANDLER_ID
    operation: str = RUBBLEBELT_RAIDERS_OP
    capability: str = RUBBLEBELT_RAIDERS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 122.1a",
        "CR 400.7",
        "CR 508.1",
        "CR 603.2",
        "CR 608.2",
    )
    capability_dependencies: tuple[str, ...] = (RUBBLEBELT_RAIDERS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        explicit_count = effect.get("explicit_attacking_count")
        parsed_count = (
            _extract_nonneg_int(explicit_count, 0)
            if explicit_count is not None
            else None
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="rubblebelt_raiders_add_counters"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                RubblebeltRaidersIntent(
                    controller=controller,
                    source_ref=source_ref,
                    explicit_attacking_count=parsed_count,
                ),
            ),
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
            f"{RUBBLEBELT_RAIDERS_NAME} has no interactive choice to complete"
        )


P2_B7_35_CHOICE_HANDLERS = (
    DemonfireChoiceHandler(),
    RubblebeltRaidersChoiceHandler(),
)


__all__ = [
    "LonisRevealPutChoiceHandler",
    "TaggerdyBattalionEntryChoiceHandler",
]
