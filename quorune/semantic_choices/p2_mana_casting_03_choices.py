"""Consolidated P2 Stage B choices module: p2_mana_casting_03_choices.

Bundles: p2_b2_45_choices, p2_b4_24_choices, p2_b6_12_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..fixed_damage_set_model import TargetPlayerDamageGroup
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import RecordChoiceIntent
from ..semantic_runtime.p2_mana_casting_04_runtime import (
    PRISONERS_DILEMMA_CHOICES,
    PRISONERS_DILEMMA_DEPS,
    PRISONERS_DILEMMA_HANDLER_ID,
    PRISONERS_DILEMMA_NAME,
    PRISONERS_DILEMMA_OP,
    PRISONERS_DILEMMA_REVEAL_EVENT,
    THE_FIVE_DOCTORS_DEPS,
    THE_FIVE_DOCTORS_HANDLER_ID,
    THE_FIVE_DOCTORS_NAME,
    THE_FIVE_DOCTORS_OP,
    TheFiveDoctorsMoveIntent,
    is_doctor_card_row,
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
from ..semantic_runtime.p2_mana_casting_08_runtime import (
    NIKO_CHAPTER_1_CAPABILITY,
    NIKO_CHAPTER_1_HANDLER_ID,
    NIKO_CHAPTER_1_OP,
    NIKO_CHAPTER_2_CAPABILITY,
    NIKO_CHAPTER_2_HANDLER_ID,
    NIKO_CHAPTER_2_OP,
    NIKO_CHAPTER_3_CAPABILITY,
    NIKO_CHAPTER_3_HANDLER_ID,
    NIKO_CHAPTER_3_OP,
    NIKO_DEFIES_DESTINY_NAME,
    ZAFFAI_CAPABILITY,
    ZAFFAI_HANDLER_ID,
    ZAFFAI_NAME,
    ZAFFAI_OP,
    NikoChapter1Intent,
    NikoChapter2Intent,
    NikoChapter3Intent,
    ZaffaiMagecraftIntent,
    legal_graveyard_foretell_cards,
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
from .p2_choice_helpers_1 import shared_extract_selected_refs_895a3c83 as _extract_selected_refs
from ..semantic_runtime.p2_mana_casting_09_runtime import (
    ALANIA_CAPABILITY,
    ALANIA_HANDLER_ID,
    ALANIA_NAME,
    ALANIA_NEW_TARGETS_HANDLER_ID,
    ALANIA_NEW_TARGETS_OP,
    ALANIA_OP,
    ALANIA_OPTION_DECLINE,
    ALANIA_OPTION_KEEP,
    BLACK_SUNS_TWILIGHT_CAPABILITY,
    BLACK_SUNS_TWILIGHT_HANDLER_ID,
    BLACK_SUNS_TWILIGHT_NAME,
    BLACK_SUNS_TWILIGHT_OP,
    BLACK_SUNS_TWILIGHT_REANIMATE_HANDLER_ID,
    BLACK_SUNS_TWILIGHT_REANIMATE_MIN_X,
    BLACK_SUNS_TWILIGHT_REANIMATE_OP,
    AlaniaDivergentStormIntent,
    BlackSunsTwilightIntent,
    _current_turn_sequence,
    legal_battlefield_creatures,
    legal_graveyard_reanimate_candidates,
    legal_opponents,
    resolve_x_value,
)


# === p2_b2_45_choices ===
# ---------------------------------------------------------------------------
# 1. Prisoner's Dilemma — secret silence or snitch choice per opponent
# ---------------------------------------------------------------------------

def _prisoners_dilemma_state(
    effect: Mapping[str, Any],
    query: Any,
) -> tuple[str, int, int, int, tuple[str, ...], tuple[tuple[str, str], ...], str | None]:
    if effect.get("p2_b2_45_version") != 1:
        raise SemanticChoiceError("Prisoner's Dilemma effect version is invalid")
    caster = effect.get("_caster")
    all_silence_dmg = effect.get("all_silence_damage", 4)
    all_snitch_dmg = effect.get("all_snitch_damage", 8)
    mixed_silence_dmg = effect.get("mixed_silence_damage", 12)
    raw_order = effect.get("_order")
    if (
        type(caster) is not str
        or not isinstance(raw_order, (list, tuple))
        or any(type(seat) is not str for seat in raw_order)
        or any(
            type(v) is not int or v < 0
            for v in (all_silence_dmg, all_snitch_dmg, mixed_silence_dmg)
        )
    ):
        raise SemanticChoiceError("Prisoner's Dilemma effect is malformed")
    order = tuple(raw_order)
    if len(set(order)) != len(order) or caster in order:
        raise SemanticChoiceError("Prisoner's Dilemma opponent order is malformed")

    raw_choices = effect.get("_choices", ())
    if not isinstance(raw_choices, (list, tuple)):
        raise SemanticChoiceError("Prisoner's Dilemma choices are malformed")
    choices: list[tuple[str, str]] = []
    seen: set[str] = set()
    for row in raw_choices:
        if (
            not isinstance(row, (list, tuple))
            or len(row) != 2
            or type(row[0]) is not str
            or type(row[1]) is not str
            or row[0] not in order
            or row[1] not in PRISONERS_DILEMMA_CHOICES
            or row[0] in seen
        ):
            raise SemanticChoiceError("Prisoner's Dilemma choice record is malformed")
        seen.add(row[0])
        choices.append((row[0], row[1]))

    active = set(query.active_seats)
    next_opponent = next((seat for seat in order if seat in active and seat not in seen), None)
    return (
        caster,
        all_silence_dmg,
        all_snitch_dmg,
        mixed_silence_dmg,
        order,
        tuple(choices),
        next_opponent,
    )


def _prisoners_dilemma_damage_plan(
    *,
    choices: tuple[tuple[str, str], ...],
    all_silence_dmg: int,
    all_snitch_dmg: int,
    mixed_silence_dmg: int,
    active: set[str],
) -> tuple[str, tuple[tuple[str, int], ...], tuple[FrozenMap, ...]]:
    active_choices = [(seat, pick) for seat, pick in choices if seat in active]
    if not active_choices:
        return "none", (), ()
    picks = {pick for _, pick in active_choices}
    if picks == {"silence"}:
        outcome = "all_silence"
        per_seat = [(seat, all_silence_dmg) for seat, _ in active_choices]
    elif picks == {"snitch"}:
        outcome = "all_snitch"
        per_seat = [(seat, all_snitch_dmg) for seat, _ in active_choices]
    else:
        outcome = "mixed"
        per_seat = [
            (seat, mixed_silence_dmg if pick == "silence" else 0)
            for seat, pick in active_choices
        ]

    prepend: list[FrozenMap] = []
    for seat, dmg in per_seat:
        if dmg <= 0:
            continue
        group = TargetPlayerDamageGroup(
            target=seat,
            schema_version=1,
            allow_controller=False,
        ).to_dict()
        prepend.append(
            FrozenMap(
                {
                    "op": "damage_fixed_set",
                    "source": "$source",
                    "amount": dmg,
                    "groups": (group,),
                }
            )
        )
    return outcome, tuple(per_seat), tuple(prepend)


@dataclass(frozen=True, slots=True)
class PrisonersDilemmaSecretChoiceHandler:
    operation: str = PRISONERS_DILEMMA_OP
    handler_id: str = PRISONERS_DILEMMA_HANDLER_ID
    schema_version: int = 1
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = ("101.4", "120.3", "608.2c", "608.2d", "702.34a")
    capability_dependencies: tuple[str, ...] = PRISONERS_DILEMMA_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_45_version",
        "player",
        "all_silence_damage",
        "all_snitch_damage",
        "mixed_silence_damage",
        "_caster",
        "_order",
        "_choices",
    )
    private_data: tuple[str, ...] = ("_choices",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "chooser",
        "opponent_count",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = (
        "RecordChoiceIntent(choices_revealed)",
        "damage_fixed_set",
    )
    replay_fixture: str = "prisoners-dilemma"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_56",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        (
            caster,
            all_silence_dmg,
            all_snitch_dmg,
            mixed_silence_dmg,
            order,
            choices,
            next_opponent,
        ) = _prisoners_dilemma_state(effect, context.query)
        active = set(context.query.active_seats)
        active_opponents = tuple(seat for seat in order if seat in active)
        if not active_opponents:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No active opponents remain to choose for Prisoner's Dilemma.",
                ),
            )
        if next_opponent is None:
            outcome, per_seat, prepend = _prisoners_dilemma_damage_plan(
                choices=choices,
                all_silence_dmg=all_silence_dmg,
                all_snitch_dmg=all_snitch_dmg,
                mixed_silence_dmg=mixed_silence_dmg,
                active=active,
            )
            reveal = RecordChoiceIntent(
                actor=caster,
                event_code=PRISONERS_DILEMMA_REVEAL_EVENT,
                message=self._reveal_summary(choices, outcome),
                details=FrozenMap(
                    {
                        "outcome": outcome,
                        "choices": choices,
                        "damage_by_player": per_seat,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(reveal,),
                auto_continue=AutoContinue(
                    reason="All secret choices for Prisoner's Dilemma have been revealed.",
                    prepend_effects=prepend,
                ),
            )

        continuation = FrozenMap(
            {
                "op": PRISONERS_DILEMMA_OP,
                "p2_b2_45_version": 1,
                "player": next_opponent,
                "all_silence_damage": all_silence_dmg,
                "all_snitch_damage": all_snitch_dmg,
                "mixed_silence_damage": mixed_silence_dmg,
                "_caster": caster,
                "_order": order,
                "_choices": choices,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{PRISONERS_DILEMMA_NAME} — Secretly choose silence or snitch "
                    "(choices remain hidden until every opponent has chosen)."
                ),
                choice=ScalarChoice(
                    field_name="choice",
                    legal_values=PRISONERS_DILEMMA_CHOICES,
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "chooser": next_opponent,
                        "opponent_count": len(active_opponents),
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
        (
            caster,
            all_silence_dmg,
            all_snitch_dmg,
            mixed_silence_dmg,
            order,
            choices,
            next_opponent,
        ) = _prisoners_dilemma_state(continuation.effect, query)
        if next_opponent is None:
            raise SemanticChoiceError("All Prisoner's Dilemma choices have already been made")
        if set(response) - {"choice", "action_id", "action", "choice_schema"}:
            raise SemanticChoiceError("Unexpected fields in Prisoner's Dilemma response")
        if response.get("action", "choose") != "choose":
            raise SemanticChoiceError("Opponents cannot abstain from Prisoner's Dilemma")
        pick = response.get("choice")
        if type(pick) is not str or pick not in PRISONERS_DILEMMA_CHOICES:
            raise SemanticChoiceError(
                f"Player {next_opponent!r} must choose 'silence' or 'snitch' (got {pick!r})"
            )

        updated_choices = (*choices, (next_opponent, pick))
        chosen_seats = {seat for seat, _ in updated_choices}
        active = set(query.active_seats)
        remaining = next((seat for seat in order if seat in active and seat not in chosen_seats), None)
        if remaining is not None:
            next_effect = FrozenMap(
                {
                    "op": PRISONERS_DILEMMA_OP,
                    "p2_b2_45_version": 1,
                    "player": remaining,
                    "all_silence_damage": all_silence_dmg,
                    "all_snitch_damage": all_snitch_dmg,
                    "mixed_silence_damage": mixed_silence_dmg,
                    "_caster": caster,
                    "_order": order,
                    "_choices": updated_choices,
                }
            )
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        outcome, per_seat, prepend = _prisoners_dilemma_damage_plan(
            choices=updated_choices,
            all_silence_dmg=all_silence_dmg,
            all_snitch_dmg=all_snitch_dmg,
            mixed_silence_dmg=mixed_silence_dmg,
            active=active,
        )
        reveal = RecordChoiceIntent(
            actor=caster,
            event_code=PRISONERS_DILEMMA_REVEAL_EVENT,
            message=self._reveal_summary(updated_choices, outcome),
            details=FrozenMap(
                {
                    "outcome": outcome,
                    "choices": updated_choices,
                    "damage_by_player": per_seat,
                }
            ),
        )
        return SemanticChoiceCompletion(
            intents=(reveal,),
            prepend_effects=prepend,
        )

    @staticmethod
    def _reveal_summary(choices: tuple[tuple[str, str], ...], outcome: str) -> str:
        parts = ", ".join(f"{seat} chose {pick}" for seat, pick in choices)
        return f"Prisoner's Dilemma choices revealed ({outcome}): {parts}."


# ---------------------------------------------------------------------------
# 2. The Five Doctors — search library/graveyard for up to 5 Doctor cards
# ---------------------------------------------------------------------------

def _eligible_doctor_cards(query: Any, player: str) -> tuple[FrozenMap, bool]:
    rows: dict[str, str] = {}
    has_library = False
    for row in query.objects(zones=("library", "graveyard"), owner=player):
        if row.owner != player:
            continue
        if row.zone == "library":
            has_library = True
        if is_doctor_card_row(row):
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows), has_library


@dataclass(frozen=True, slots=True)
class TheFiveDoctorsSearchChoiceHandler:
    operation: str = THE_FIVE_DOCTORS_OP
    handler_id: str = THE_FIVE_DOCTORS_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "205.3m",
        "608.2c",
        "701.19",
        "701.20",
        "701.23",
        "702.33a",
        "702.33d",
    )
    capability_dependencies: tuple[str, ...] = THE_FIVE_DOCTORS_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_45_version",
        "player",
        "max_cards",
        "required_subtype",
        "_kicked",
        "_stack_ref",
        "_candidates",
        "_searched_library",
    )
    private_data: tuple[str, ...] = ("_candidates",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "kicked",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("TheFiveDoctorsMoveIntent",)
    replay_fixture: str = "the-five-doctors"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_56",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        max_cards = effect.get("max_cards", 5)
        kicked = bool(effect.get("_kicked", False))
        stack_ref = str(effect.get("_stack_ref") or context.stack_ref)
        if (
            effect.get("p2_b2_45_version") != 1
            or type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or type(max_cards) is not int
            or max_cards < 1
        ):
            raise SemanticChoiceError("The Five Doctors effect is malformed")

        candidates, has_library = _eligible_doctor_cards(context.query, player)
        if not candidates:
            shuffle_intent = TheFiveDoctorsMoveIntent(
                actor=player,
                stack_ref=stack_ref,
                selected_refs=(),
                expected_logical_ids=FrozenMap({}),
                kicked=kicked,
                searched_library=has_library,
                reason="The Five Doctors — no Doctor cards found; shuffle if library was searched",
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(shuffle_intent,),
                auto_continue=AutoContinue(
                    reason="No Doctor cards in library or graveyard for The Five Doctors.",
                ),
            )

        legal_refs = tuple(sorted(candidates))
        dest_text = "onto the battlefield" if kicked else "into your hand"
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{THE_FIVE_DOCTORS_NAME} — Search your library and/or graveyard for "
                    f"up to {max_cards} Doctor cards, reveal them, and put them {dest_text}."
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("library", "graveyard"),
                    minimum=0,
                    maximum=min(max_cards, len(legal_refs)),
                    optional=True,
                ),
                public_context=FrozenMap({"kicked": kicked}),
            ),
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "_kicked": kicked,
                    "_stack_ref": stack_ref,
                    "_candidates": candidates,
                    "_searched_library": has_library,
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
        player = effect.get("player")
        max_cards = effect.get("max_cards", 5)
        kicked = bool(effect.get("_kicked", False))
        stack_ref = str(effect.get("_stack_ref") or continuation.stack_ref)
        candidates = effect.get("_candidates")
        searched_library = bool(effect.get("_searched_library", True))
        if (
            effect.get("p2_b2_45_version") != 1
            or type(player) is not str
            or player not in query.active_seats
            or type(max_cards) is not int
            or max_cards < 1
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("The Five Doctors continuation is invalid")

        raw_selected = response.get("cards", ())
        if raw_selected is None:
            raw_selected = ()
        if not isinstance(raw_selected, (list, tuple)):
            raise SemanticChoiceError("The Five Doctors card selection must be a list of refs")
        selected = tuple(raw_selected)
        if len(selected) > max_cards:
            raise SemanticChoiceError(f"Select at most {max_cards} Doctor cards")
        if len(set(selected)) != len(selected):
            raise SemanticChoiceError("Cannot select the same Doctor card more than once")

        expected_logical: dict[str, str] = {}
        for ref in selected:
            if type(ref) is not str or ref not in candidates:
                raise SemanticChoiceError(
                    f"Card {ref!r} is not an eligible Doctor card in your library or graveyard"
                )
            expected_logical[ref] = candidates[ref]

        intent = TheFiveDoctorsMoveIntent(
            actor=player,
            stack_ref=stack_ref,
            selected_refs=selected,
            expected_logical_ids=FrozenMap(expected_logical),
            kicked=kicked,
            searched_library=searched_library,
            reason=(
                "The Five Doctors (kicked)"
                if kicked
                else "The Five Doctors"
            ),
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_45_CHOICE_HANDLERS: tuple[Any, ...] = (
    PrisonersDilemmaSecretChoiceHandler(),
    TheFiveDoctorsSearchChoiceHandler(),
)


# === p2_b4_24_choices ===
# ---------------------------------------------------------------------------
# 1. Zaffai, Thunder Conductor — Magecraft
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ZaffaiMagecraftChoiceHandler:
    operation: str = ZAFFAI_OP
    handler_id: str = ZAFFAI_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.magecraft_scry_token_random_damage"
    rule_references: tuple[str, ...] = ("111", "120", "603.2", "701.18", "707.10")
    capability_dependencies: tuple[str, ...] = (ZAFFAI_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_24_version",
        "_actor",
        "_source_ref",
        "_spell_mana_value",
        "_spell_ref",
        "_spell_is_copy",
        "_scry_candidate_refs",
    )
    private_data: tuple[str, ...] = ("_scry_candidate_refs",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "spell_mana_value",
        "spell_is_copy",
        "candidate_refs",
    )
    mutation_path: tuple[str, ...] = ("zones.library", "zones.battlefield", "players.life")
    replay_fixture: str = "zaffai-thunder-conductor-magecraft"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_144",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_24_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_24_version for Zaffai, Thunder Conductor"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Zaffai, Thunder Conductor requires an actor")

        raw_mv = effect.get("_spell_mana_value", effect.get("spell_mana_value", 0))
        spell_mv = int(raw_mv) if isinstance(raw_mv, (int, float)) and not isinstance(raw_mv, bool) else 0
        spell_mv = max(0, spell_mv)
        spell_ref = str(effect.get("_spell_ref") or effect.get("spell_ref") or "")
        spell_is_copy = bool(effect.get("_spell_is_copy", effect.get("spell_is_copy", False)))
        ordinal_raw = effect.get("_ordinal", effect.get("ordinal", 1))
        ordinal = int(ordinal_raw) if isinstance(ordinal_raw, int) and ordinal_raw >= 1 else 1

        top_cards = top_n_library_cards(context, actor, 1)
        candidate_refs = tuple(card.ref for card in top_cards)
        if not candidate_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    ZaffaiMagecraftIntent(
                        actor=actor,
                        source_ref=source_ref,
                        spell_mana_value=spell_mv,
                        top_refs=(),
                        bottom_refs=(),
                        spell_ref=spell_ref,
                        spell_is_copy=spell_is_copy,
                        ordinal=ordinal,
                    ),
                ),
                auto_continue=AutoContinue(reason="empty_library_scry"),
            )

        cont = dict(effect)
        cont["_spell_mana_value"] = spell_mv
        cont["_spell_ref"] = spell_ref
        cont["_spell_is_copy"] = spell_is_copy
        cont["_ordinal"] = ordinal
        cont["_scry_candidate_refs"] = list(candidate_refs)

        request = SemanticChoiceRequest(
            prompt=(
                f"{ZAFFAI_NAME}: scry 1. Choose whether to put the top card on the "
                "bottom of your library (leave unselected to keep on top)."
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
                    "card_name": ZAFFAI_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "spell_mana_value": spell_mv,
                    "spell_is_copy": spell_is_copy,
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
        if effect.get("p2_b4_24_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_24_version for Zaffai, Thunder Conductor"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        raw_mv = effect.get("_spell_mana_value", effect.get("spell_mana_value", 0))
        spell_mv = max(0, int(raw_mv)) if isinstance(raw_mv, (int, float)) and not isinstance(raw_mv, bool) else 0
        spell_ref = str(effect.get("_spell_ref") or effect.get("spell_ref") or "")
        spell_is_copy = bool(effect.get("_spell_is_copy", effect.get("spell_is_copy", False)))
        ordinal_raw = effect.get("_ordinal", effect.get("ordinal", 1))
        ordinal = int(ordinal_raw) if isinstance(ordinal_raw, int) and ordinal_raw >= 1 else 1

        candidate_refs = tuple(effect.get("_scry_candidate_refs") or ())
        candidate_set = set(candidate_refs)

        bottom_selected = _extract_selected_refs(response, "bottom_refs")
        seen: set[str] = set()
        for ref in bottom_selected:
            if ref not in candidate_set:
                raise SemanticChoiceError(
                    f"Zaffai scry choice contains unknown ref: {ref!r}"
                )
            if ref in seen:
                raise SemanticChoiceError(
                    f"Zaffai scry choice contains duplicate ref: {ref!r}"
                )
            seen.add(ref)

        top_refs = tuple(ref for ref in candidate_refs if ref not in seen)
        return SemanticChoiceCompletion(
            intents=(
                ZaffaiMagecraftIntent(
                    actor=actor,
                    source_ref=source_ref,
                    spell_mana_value=spell_mv,
                    top_refs=top_refs,
                    bottom_refs=bottom_selected,
                    spell_ref=spell_ref,
                    spell_is_copy=spell_is_copy,
                    ordinal=ordinal,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 2. Niko Defies Destiny — Chapter I
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class NikoChapter1ChoiceHandler:
    operation: str = NIKO_CHAPTER_1_OP
    handler_id: str = NIKO_CHAPTER_1_HANDLER_ID
    schema_version: int = 1
    family: str = "saga.chapter_1_gain_life_per_foretold"
    rule_references: tuple[str, ...] = ("119", "702.143", "714")
    capability_dependencies: tuple[str, ...] = (NIKO_CHAPTER_1_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_24_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "controller")
    mutation_path: tuple[str, ...] = ("players.life",)
    replay_fixture: str = "niko-defies-destiny-chapter-1"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_144",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_24_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_24_version for Niko Defies Destiny (Chapter I)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Niko Defies Destiny (Chapter I) requires an actor")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(
                NikoChapter1Intent(actor=actor, source_ref=source_ref),
            ),
            auto_continue=AutoContinue(reason="niko_chapter_1_auto_life_gain"),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            "Niko Defies Destiny (Chapter I) has no interactive choice step"
        )


# ---------------------------------------------------------------------------
# 3. Niko Defies Destiny — Chapter II
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class NikoChapter2ChoiceHandler:
    operation: str = NIKO_CHAPTER_2_OP
    handler_id: str = NIKO_CHAPTER_2_HANDLER_ID
    schema_version: int = 1
    family: str = "saga.chapter_2_add_restricted_wu"
    rule_references: tuple[str, ...] = ("106", "702.143", "714")
    capability_dependencies: tuple[str, ...] = (NIKO_CHAPTER_2_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_24_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "controller")
    mutation_path: tuple[str, ...] = ("players.mana_pool", "players.stats")
    replay_fixture: str = "niko-defies-destiny-chapter-2"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_144",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_24_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_24_version for Niko Defies Destiny (Chapter II)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Niko Defies Destiny (Chapter II) requires an actor")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(
                NikoChapter2Intent(actor=actor, source_ref=source_ref),
            ),
            auto_continue=AutoContinue(reason="niko_chapter_2_auto_add_mana"),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            "Niko Defies Destiny (Chapter II) has no interactive choice step"
        )


# ---------------------------------------------------------------------------
# 4. Niko Defies Destiny — Chapter III
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class NikoChapter3ChoiceHandler:
    operation: str = NIKO_CHAPTER_3_OP
    handler_id: str = NIKO_CHAPTER_3_HANDLER_ID
    schema_version: int = 1
    family: str = "saga.chapter_3_return_foretell_from_graveyard"
    rule_references: tuple[str, ...] = ("400.7", "702.143", "714")
    capability_dependencies: tuple[str, ...] = (NIKO_CHAPTER_3_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_24_version",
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
    mutation_path: tuple[str, ...] = ("zones.graveyard", "zones.hand")
    replay_fixture: str = "niko-defies-destiny-chapter-3"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_144",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_24_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_24_version for Niko Defies Destiny (Chapter III)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Niko Defies Destiny (Chapter III) requires an actor")

        candidates = legal_graveyard_foretell_cards(context, actor)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="no_legal_foretell_targets"),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{NIKO_DEFIES_DESTINY_NAME} III: choose target card with foretell "
                "in your graveyard to return to your hand."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=candidates,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": NIKO_DEFIES_DESTINY_NAME,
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
        if effect.get("p2_b4_24_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_24_version for Niko Defies Destiny (Chapter III)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        candidates = set(legal_graveyard_foretell_cards(context, actor))

        selected = _extract_selected_refs(response, "target_ref")
        if len(selected) != 1 or selected[0] not in candidates:
            raise SemanticChoiceError(
                f"Niko Defies Destiny III requires one legal foretell target; got {selected!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                NikoChapter3Intent(
                    actor=actor,
                    source_ref=source_ref,
                    target_ref=selected[0],
                ),
            ),
        )


P2_B4_24_CHOICE_HANDLERS = (
    ZaffaiMagecraftChoiceHandler(),
    NikoChapter1ChoiceHandler(),
    NikoChapter2ChoiceHandler(),
    NikoChapter3ChoiceHandler(),
)


# === p2_b6_12_choices ===
def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "option", "seat", "target"):
            if key in response:
                val = response[key]
                if isinstance(val, str):
                    return val
    raise SemanticChoiceError(
        f"Unsupported scalar response for {field_name}: {type(response).__name__}"
    )


def _extract_optional_ref(response: Any, field_name: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        if len(response) == 0:
            return ""
        if len(response) == 1 and isinstance(response[0], str):
            return response[0]
        raise SemanticChoiceError(
            f"Expected 0 or 1 ref for {field_name}, got {len(response)}"
        )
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
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Unsupported optional-ref response for {field_name}: {type(response).__name__}"
    )


def _extract_single_ref(response: Any, field_name: str) -> str:
    ref = _extract_optional_ref(response, field_name)
    if not ref:
        raise SemanticChoiceError(f"Expected a single non-empty ref for {field_name}")
    return ref


@dataclass(frozen=True)
class AlaniaDivergentStormChoiceHandler:
    handler_id: str = ALANIA_HANDLER_ID
    operation: str = ALANIA_OP
    capability: str = ALANIA_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 201.5",
        "CR 603.2",
        "CR 603.4",
        "CR 603.12",
        "CR 707.10",
    )
    capability_dependencies: tuple[str, ...] = (ALANIA_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        opponents = legal_opponents(host_or_query, controller)
        if not opponents:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_opponent"),
                continuation_effect=None,
            )
        legal_values = (ALANIA_OPTION_DECLINE, *opponents)
        request = SemanticChoiceRequest(
            prompt=(
                f"{ALANIA_NAME}: You may have target opponent draw a card. "
                "If you do, copy that spell."
            ),
            choice=ScalarChoice(
                field_name="opponent_seat",
                legal_values=legal_values,
            ),
            public_context=FrozenMap(
                {
                    "card_name": ALANIA_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "original_spell_ref": str(
                        effect.get("original_spell_ref")
                        or (getattr(item, "context", None) or {}).get(
                            "original_spell_ref", ""
                        )
                    ),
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
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        ctx = getattr(item, "context", None) or {}
        original_spell_ref = str(
            effect.get("original_spell_ref") or ctx.get("original_spell_ref") or ""
        )
        original_spell_label = str(
            effect.get("original_spell_label") or ctx.get("original_spell_label") or ""
        )
        chosen = _extract_scalar(response, "opponent_seat")
        opponents = set(legal_opponents(host_or_query, controller))
        if chosen != ALANIA_OPTION_DECLINE and chosen not in opponents:
            raise SemanticChoiceError(f"Illegal opponent selection for Alania: {chosen!r}")

        if chosen == ALANIA_OPTION_DECLINE:
            return SemanticChoiceCompletion(
                intents=(
                    AlaniaDivergentStormIntent(
                        controller=controller,
                        source_ref=source_ref,
                        opponent_seat=ALANIA_OPTION_DECLINE,
                        original_spell_ref=original_spell_ref,
                        original_spell_label=original_spell_label,
                    ),
                ),
            )

        raw_new_targets = effect.get("legal_new_targets") or ctx.get("legal_new_targets")
        if isinstance(raw_new_targets, (list, tuple)) and len(raw_new_targets) > 0:
            next_effect = FrozenMap(
                {
                    "op": ALANIA_NEW_TARGETS_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "opponent_seat": chosen,
                    "original_spell_ref": original_spell_ref,
                    "original_spell_label": original_spell_label,
                    "legal_new_targets": tuple(str(t) for t in raw_new_targets),
                }
            )
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        return SemanticChoiceCompletion(
            intents=(
                AlaniaDivergentStormIntent(
                    controller=controller,
                    source_ref=source_ref,
                    opponent_seat=chosen,
                    original_spell_ref=original_spell_ref,
                    original_spell_label=original_spell_label,
                ),
            ),
        )


@dataclass(frozen=True)
class AlaniaNewTargetsChoiceHandler:
    handler_id: str = ALANIA_NEW_TARGETS_HANDLER_ID
    operation: str = ALANIA_NEW_TARGETS_OP
    capability: str = ALANIA_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 707.10", "CR 707.10c")
    capability_dependencies: tuple[str, ...] = (ALANIA_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        raw_targets = effect.get("legal_new_targets") or ()
        legal_targets = tuple(str(t) for t in raw_targets if isinstance(t, str) and t)
        if not legal_targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_new_targets"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{ALANIA_NAME}: You may choose a new target for the copy.",
            choice=ScalarChoice(
                field_name="new_target_ref",
                legal_values=(ALANIA_OPTION_KEEP, *legal_targets),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ALANIA_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "opponent_seat": str(effect.get("opponent_seat") or ""),
                    "original_spell_ref": str(effect.get("original_spell_ref") or ""),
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
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        opponent_seat = str(effect.get("opponent_seat") or "")
        original_spell_ref = str(effect.get("original_spell_ref") or "")
        original_spell_label = str(effect.get("original_spell_label") or "")
        raw_targets = effect.get("legal_new_targets") or ()
        legal_targets = {str(t) for t in raw_targets if isinstance(t, str) and t}
        chosen = _extract_scalar(response, "new_target_ref")
        if chosen != ALANIA_OPTION_KEEP and chosen not in legal_targets:
            raise SemanticChoiceError(f"Illegal new target for Alania copy: {chosen!r}")
        new_target_ref = "" if chosen == ALANIA_OPTION_KEEP else chosen
        return SemanticChoiceCompletion(
            intents=(
                AlaniaDivergentStormIntent(
                    controller=controller,
                    source_ref=source_ref,
                    opponent_seat=opponent_seat,
                    original_spell_ref=original_spell_ref,
                    original_spell_label=original_spell_label,
                    new_target_ref=new_target_ref,
                ),
            ),
        )


@dataclass(frozen=True)
class BlackSunsTwilightChoiceHandler:
    handler_id: str = BLACK_SUNS_TWILIGHT_HANDLER_ID
    operation: str = BLACK_SUNS_TWILIGHT_OP
    capability: str = BLACK_SUNS_TWILIGHT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.3",
        "CR 115.1",
        "CR 608.2b",
        "CR 613.4c",
    )
    capability_dependencies: tuple[str, ...] = (BLACK_SUNS_TWILIGHT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_val = resolve_x_value(item, effect)
        creatures = legal_battlefield_creatures(host_or_query)
        if not creatures:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target_creature"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{BLACK_SUNS_TWILIGHT_NAME}: Choose up to one target creature "
                f"to get -{x_val}/-{x_val} until end of turn."
            ),
            choice=ObjectChoice(
                field_name="target_creature_ref",
                legal_refs=creatures,
                zones=("battlefield",),
                minimum=0,
                maximum=min(1, len(creatures)),
                controller_relation="any",
            ),
            public_context=FrozenMap(
                {
                    "card_name": BLACK_SUNS_TWILIGHT_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_val,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap({**dict(effect), "x_value": x_val}),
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
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_val = resolve_x_value(item, effect)
        target_ref = _extract_optional_ref(response, "target_creature_ref")
        if target_ref:
            legal = set(legal_battlefield_creatures(host_or_query))
            if target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target creature for Black Sun's Twilight: {target_ref!r}"
                )

        if x_val >= BLACK_SUNS_TWILIGHT_REANIMATE_MIN_X:
            gy_candidates = legal_graveyard_reanimate_candidates(
                host_or_query, controller, x_val
            )
            if gy_candidates:
                next_effect = FrozenMap(
                    {
                        "op": BLACK_SUNS_TWILIGHT_REANIMATE_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "x_value": x_val,
                        "target_creature_ref": target_ref,
                    }
                )
                return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        return SemanticChoiceCompletion(
            intents=(
                BlackSunsTwilightIntent(
                    controller=controller,
                    source_ref=source_ref,
                    x_value=x_val,
                    target_creature_ref=target_ref,
                    turn_sequence=_current_turn_sequence(host_or_query),
                ),
            ),
        )


@dataclass(frozen=True)
class BlackSunsTwilightReanimateChoiceHandler:
    handler_id: str = BLACK_SUNS_TWILIGHT_REANIMATE_HANDLER_ID
    operation: str = BLACK_SUNS_TWILIGHT_REANIMATE_OP
    capability: str = BLACK_SUNS_TWILIGHT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 107.3", "CR 400.7", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (BLACK_SUNS_TWILIGHT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_val = resolve_x_value(item, effect)
        gy_candidates = legal_graveyard_reanimate_candidates(
            host_or_query, controller, x_val
        )
        if not gy_candidates or x_val < BLACK_SUNS_TWILIGHT_REANIMATE_MIN_X:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_reanimate_candidate"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{BLACK_SUNS_TWILIGHT_NAME}: Return a creature card with mana "
                f"value {x_val} or less from your graveyard to the battlefield tapped."
            ),
            choice=ObjectChoice(
                field_name="reanimate_card_ref",
                legal_refs=gy_candidates,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": BLACK_SUNS_TWILIGHT_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_val,
                    "target_creature_ref": str(
                        effect.get("target_creature_ref") or ""
                    ),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap({**dict(effect), "x_value": x_val}),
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
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_val = resolve_x_value(item, effect)
        target_ref = str(effect.get("target_creature_ref") or "")
        reanimate_ref = _extract_single_ref(response, "reanimate_card_ref")
        legal = set(
            legal_graveyard_reanimate_candidates(host_or_query, controller, x_val)
        )
        if reanimate_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal graveyard creature card for Black Sun's Twilight: {reanimate_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                BlackSunsTwilightIntent(
                    controller=controller,
                    source_ref=source_ref,
                    x_value=x_val,
                    target_creature_ref=target_ref,
                    reanimate_card_ref=reanimate_ref,
                    turn_sequence=_current_turn_sequence(host_or_query),
                ),
            ),
        )


P2_B6_12_CHOICE_HANDLERS = (
    AlaniaDivergentStormChoiceHandler(),
    AlaniaNewTargetsChoiceHandler(),
    BlackSunsTwilightChoiceHandler(),
    BlackSunsTwilightReanimateChoiceHandler(),
)


__all__ = [
    "P2_B2_45_CHOICE_HANDLERS",
    "PrisonersDilemmaSecretChoiceHandler",
    "TheFiveDoctorsSearchChoiceHandler",
]
