"""Stage B semantic choice handlers for P2 Batch 2 ``p2-sb-56``
(``p2-b2-45`` + ``p2-b2-46``).

1. ``PrisonersDilemmaSecretChoiceHandler`` — Each opponent secretly chooses
   ``"silence"`` or ``"snitch"`` (stored strictly in server-side continuation
   state, never in ``public_context``). Once all active opponents have chosen,
   the choices are revealed simultaneously via ``RecordChoiceIntent`` and damage
   is dealt using ``damage_fixed_set``:
   - All chose ``"silence"``: 4 damage to each opponent.
   - All chose ``"snitch"``: 8 damage to each opponent.
   - Otherwise (mixed): 12 damage to each opponent who chose ``"silence"``.
2. ``TheFiveDoctorsSearchChoiceHandler`` — Searches controller's library and/or
   graveyard for up to five Doctor cards (creature subtype ``Doctor``, NOT
   cards with "Doctor" in the name per ruling 69546), reveals them, puts them
   into hand (or onto the battlefield if kicked), and shuffles the library if
   it was searched.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..fixed_damage_set_model import TargetPlayerDamageGroup
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import RecordChoiceIntent
from ..semantic_runtime.p2_b2_45_runtime import (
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

__all__ = [
    "P2_B2_45_CHOICE_HANDLERS",
    "PrisonersDilemmaSecretChoiceHandler",
    "TheFiveDoctorsSearchChoiceHandler",
]
