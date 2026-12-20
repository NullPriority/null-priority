"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-198``
(``p2-b5-18``).

1. ``UnstableExperimentChoiceHandler`` — Target player draws a card, then up to
   one target creature you control connives (CR 701.50).
2. ``WeSayTheeNayTeamworkChoiceHandler`` — Optional Teamwork 2 additional cost
   declaration (tap any number of untapped creatures you control with total
   power 2 or more).
3. ``WeSayTheeNayChoiceHandler`` — Counter target spell unless its controller
   pays {2}, or {4} instead if cast using teamwork.
4. ``WeSayTheeNayTaxChoiceHandler`` — Optional payment choice by the targeted
   spell's controller to pay {2} or {4}.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..connive import CONNIVE_CAPABILITY
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_18_runtime import (
    UNSTABLE_EXPERIMENT_CAPABILITY,
    UNSTABLE_EXPERIMENT_HANDLER_ID,
    UNSTABLE_EXPERIMENT_NAME,
    UNSTABLE_EXPERIMENT_OP,
    WE_SAY_THEE_NAY_CAPABILITY,
    WE_SAY_THEE_NAY_HANDLER_ID,
    WE_SAY_THEE_NAY_NAME,
    WE_SAY_THEE_NAY_OP,
    WE_SAY_THEE_NAY_TAX_HANDLER_ID,
    WE_SAY_THEE_NAY_TAX_OP,
    WE_SAY_THEE_NAY_TEAMWORK_CAPABILITY,
    WE_SAY_THEE_NAY_TEAMWORK_HANDLER_ID,
    WE_SAY_THEE_NAY_TEAMWORK_OP,
    WE_SAY_THEE_NAY_TEAMWORK_THRESHOLD,
    UnstableExperimentIntent,
    WeSayTheeNayIntent,
    WeSayTheeNayTaxIntent,
    WeSayTheeNayTeamworkIntent,
    _current_turn_sequence,
    legal_creatures_for_unstable_experiment,
    legal_players_for_unstable_experiment,
    legal_target_spells_on_stack,
    we_say_thee_nay_tax,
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


def _extract_optional_str(response: Any, *field_names: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        for item in response:
            if item is not None and str(item):
                return str(item)
        return None
    if isinstance(response, Mapping):
        for key in (*field_names, "value", "choice", "selected", "selected_refs", "target_refs", "refs"):
            if key in response:
                return _extract_optional_str(response[key], *field_names)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_bool(response: Any, *field_names: str) -> bool:
    if isinstance(response, bool):
        return response
    if isinstance(response, str):
        low = response.strip().lower()
        if low in ("true", "yes", "1", "pay", "teamwork"):
            return True
        if low in ("false", "no", "0", "decline", "skip"):
            return False
    if isinstance(response, Mapping):
        for key in (*field_names, "value", "choice"):
            if key in response:
                return _extract_bool(response[key], *field_names)
    raise SemanticChoiceError(f"Unsupported boolean response: {response!r}")


def _extract_ref_tuple(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        return tuple(str(item) for item in response if item is not None and str(item))
    if isinstance(response, Mapping):
        for key in (field_name, "tap_refs", "selected_refs", "refs"):
            if key in response:
                return _extract_ref_tuple(response[key], field_name)
    return ()


# ---------------------------------------------------------------------------
# 1. Unstable Experiment — target player draws, up to one creature connives
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class UnstableExperimentChoiceHandler:
    operation: str = UNSTABLE_EXPERIMENT_OP
    handler_id: str = UNSTABLE_EXPERIMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.target_draw_optional_connive"
    rule_references: tuple[str, ...] = ("121.1", "608.2c", "701.50a", "701.50b")
    capability_dependencies: tuple[str, ...] = (
        UNSTABLE_EXPERIMENT_CAPABILITY,
        CONNIVE_CAPABILITY,
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_18_version",
        "_actor",
        "_source_ref",
        "target_player",
        "target_creature_ref",
        "discard_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_players",
        "legal_creatures",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.hand",
        "players.zones.graveyard",
        "state.cards.counters",
    )
    replay_fixture: str = "unstable_experiment_draw_connive"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_18_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_18_version for {UNSTABLE_EXPERIMENT_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_players = legal_players_for_unstable_experiment(context, actor)
        legal_creatures = legal_creatures_for_unstable_experiment(context, actor)

        raw_creature = effect.get("target_creature_ref")
        target_creature_ref = str(raw_creature) if raw_creature else None
        if target_creature_ref is not None and target_creature_ref not in legal_creatures:
            raise SemanticChoiceError(
                f"Illegal creature target for {UNSTABLE_EXPERIMENT_NAME}: {target_creature_ref}"
            )
        raw_discard = effect.get("discard_ref")
        discard_ref = str(raw_discard) if raw_discard else None

        if "target_player" in effect:
            raw_player = effect.get("target_player")
            target_player = str(raw_player) if raw_player else None
            if target_player is not None and legal_players and target_player not in legal_players:
                raise SemanticChoiceError(
                    f"Illegal player target for {UNSTABLE_EXPERIMENT_NAME}: {target_player}"
                )
            intent = UnstableExperimentIntent(
                actor=actor,
                source_ref=source_ref,
                target_player=target_player,
                target_creature_ref=target_creature_ref,
                discard_ref=discard_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": UNSTABLE_EXPERIMENT_OP,
                        "p2_b5_18_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_player": target_player,
                        "target_creature_ref": target_creature_ref,
                        "discard_ref": discard_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target_player",
                    prepend_effects=(),
                ),
            )

        if not legal_players:
            intent = UnstableExperimentIntent(
                actor=actor,
                source_ref=source_ref,
                target_player=None,
                target_creature_ref=target_creature_ref,
                discard_ref=discard_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": UNSTABLE_EXPERIMENT_OP,
                        "p2_b5_18_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_player": None,
                        "target_creature_ref": target_creature_ref,
                        "discard_ref": discard_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_players",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target player to draw a card for {UNSTABLE_EXPERIMENT_NAME}.",
            choice=ScalarChoice(
                field_name="target_player",
                legal_values=legal_players,
            ),
            public_context=FrozenMap(
                {
                    "card_name": UNSTABLE_EXPERIMENT_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_players": legal_players,
                    "legal_creatures": legal_creatures,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": UNSTABLE_EXPERIMENT_OP,
                    "p2_b5_18_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "target_creature_ref": target_creature_ref,
                    "discard_ref": discard_ref,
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
        if effect.get("p2_b5_18_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_18_version for {UNSTABLE_EXPERIMENT_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal_players = legal_players_for_unstable_experiment(context, actor)
        legal_creatures = legal_creatures_for_unstable_experiment(context, actor)

        target_player = _extract_optional_str(response, "target_player", "player", "seat")
        if target_player is None or (legal_players and target_player not in legal_players):
            raise SemanticChoiceError(
                f"Illegal player target for {UNSTABLE_EXPERIMENT_NAME}: {target_player}"
            )

        if isinstance(response, Mapping) and "target_creature_ref" in response:
            raw_creature = response.get("target_creature_ref")
        else:
            raw_creature = effect.get("target_creature_ref")
        target_creature_ref = str(raw_creature) if raw_creature else None
        if target_creature_ref is not None and target_creature_ref not in legal_creatures:
            raise SemanticChoiceError(
                f"Illegal creature target for {UNSTABLE_EXPERIMENT_NAME}: {target_creature_ref}"
            )

        discard_ref = (
            str(response["discard_ref"])
            if isinstance(response, Mapping) and response.get("discard_ref")
            else (str(effect["discard_ref"]) if effect.get("discard_ref") else None)
        )
        turn_seq = _current_turn_sequence(context)
        intent = UnstableExperimentIntent(
            actor=actor,
            source_ref=source_ref,
            target_player=target_player,
            target_creature_ref=target_creature_ref,
            discard_ref=discard_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. We Say Thee Nay! — Teamwork 2 declaration
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WeSayTheeNayTeamworkChoiceHandler:
    operation: str = WE_SAY_THEE_NAY_TEAMWORK_OP
    handler_id: str = WE_SAY_THEE_NAY_TEAMWORK_HANDLER_ID
    schema_version: int = 1
    family: str = "cast.teamwork_declaration"
    rule_references: tuple[str, ...] = ("601.2f", "601.2h")
    capability_dependencies: tuple[str, ...] = (WE_SAY_THEE_NAY_TEAMWORK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_18_version",
        "_actor",
        "_source_ref",
        "declared",
        "tap_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "threshold",
    )
    mutation_path: tuple[str, ...] = (
        "state.cards.tapped",
    )
    replay_fixture: str = "we_say_thee_nay_teamwork"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_18_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_18_version for {WE_SAY_THEE_NAY_NAME} (teamwork)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        if "declared" in effect and effect["declared"] is not None:
            declared = bool(effect["declared"])
            raw_taps = effect.get("tap_refs") or ()
            tap_refs = tuple(str(r) for r in raw_taps if r)
            intent = WeSayTheeNayTeamworkIntent(
                actor=actor,
                source_ref=source_ref,
                declared=declared,
                tap_refs=tap_refs,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": WE_SAY_THEE_NAY_TEAMWORK_OP,
                        "p2_b5_18_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "declared": declared,
                        "tap_refs": tap_refs,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_teamwork_declaration",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Declare Teamwork {WE_SAY_THEE_NAY_TEAMWORK_THRESHOLD} for "
                f"{WE_SAY_THEE_NAY_NAME}?"
            ),
            choice=ScalarChoice(
                field_name="declared",
                legal_values=(True, False),
            ),
            public_context=FrozenMap(
                {
                    "card_name": WE_SAY_THEE_NAY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "threshold": WE_SAY_THEE_NAY_TEAMWORK_THRESHOLD,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": WE_SAY_THEE_NAY_TEAMWORK_OP,
                    "p2_b5_18_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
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
        if effect.get("p2_b5_18_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_18_version for {WE_SAY_THEE_NAY_NAME} (teamwork)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        declared = _extract_bool(response, "declared", "used_teamwork")
        tap_refs = _extract_ref_tuple(response, "tap_refs") if declared else ()
        turn_seq = _current_turn_sequence(context)
        intent = WeSayTheeNayTeamworkIntent(
            actor=actor,
            source_ref=source_ref,
            declared=declared,
            tap_refs=tap_refs,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. We Say Thee Nay! — counter target spell unless controller pays {2} / {4}
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WeSayTheeNayChoiceHandler:
    operation: str = WE_SAY_THEE_NAY_OP
    handler_id: str = WE_SAY_THEE_NAY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.counter_unless_pay_teamwork"
    rule_references: tuple[str, ...] = ("115.1", "608.2", "701.5a")
    capability_dependencies: tuple[str, ...] = (WE_SAY_THEE_NAY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_18_version",
        "_actor",
        "_source_ref",
        "target_spell_ref",
        "used_teamwork",
        "tax_paid",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_spells",
        "used_teamwork",
        "tax",
    )
    mutation_path: tuple[str, ...] = (
        "state.stack",
        "players.zones.graveyard",
        "players.mana_pool",
    )
    replay_fixture: str = "we_say_thee_nay_counter"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_18_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_18_version for {WE_SAY_THEE_NAY_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        used_teamwork = bool(effect.get("used_teamwork", False))
        raw_paid = effect.get("tax_paid")
        tax_paid = bool(raw_paid) if raw_paid is not None else None
        legal_spells = legal_target_spells_on_stack(context, exclude_source_ref=source_ref)

        if "target_spell_ref" in effect:
            raw_target = effect.get("target_spell_ref")
            target_spell_ref = str(raw_target) if raw_target else None
            if target_spell_ref is not None and legal_spells and target_spell_ref not in legal_spells:
                raise SemanticChoiceError(
                    f"Illegal spell target for {WE_SAY_THEE_NAY_NAME}: {target_spell_ref}"
                )
            intent = WeSayTheeNayIntent(
                actor=actor,
                source_ref=source_ref,
                target_spell_ref=target_spell_ref,
                used_teamwork=used_teamwork,
                tax_paid=tax_paid,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": WE_SAY_THEE_NAY_OP,
                        "p2_b5_18_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_spell_ref": target_spell_ref,
                        "used_teamwork": used_teamwork,
                        "tax_paid": tax_paid,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_spell_target",
                    prepend_effects=(),
                ),
            )

        if not legal_spells:
            intent = WeSayTheeNayIntent(
                actor=actor,
                source_ref=source_ref,
                target_spell_ref=None,
                used_teamwork=used_teamwork,
                tax_paid=tax_paid,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": WE_SAY_THEE_NAY_OP,
                        "p2_b5_18_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_spell_ref": None,
                        "used_teamwork": used_teamwork,
                        "tax_paid": tax_paid,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_spell_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target spell for {WE_SAY_THEE_NAY_NAME}.",
            choice=ObjectChoice(
                field_name="target_spell_ref",
                legal_refs=legal_spells,
                zones=("stack",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": WE_SAY_THEE_NAY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_spells": legal_spells,
                    "used_teamwork": used_teamwork,
                    "tax": we_say_thee_nay_tax(used_teamwork),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": WE_SAY_THEE_NAY_OP,
                    "p2_b5_18_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "used_teamwork": used_teamwork,
                    "tax_paid": tax_paid,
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
        if effect.get("p2_b5_18_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_18_version for {WE_SAY_THEE_NAY_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal_spells = legal_target_spells_on_stack(context, exclude_source_ref=source_ref)
        target_spell_ref = _extract_optional_str(response, "target_spell_ref", "target_ref")
        if target_spell_ref is None or (legal_spells and target_spell_ref not in legal_spells):
            raise SemanticChoiceError(
                f"Illegal spell target for {WE_SAY_THEE_NAY_NAME}: {target_spell_ref}"
            )
        used_teamwork = bool(
            response.get("used_teamwork")
            if isinstance(response, Mapping) and "used_teamwork" in response
            else effect.get("used_teamwork", False)
        )
        raw_paid = (
            response.get("tax_paid")
            if isinstance(response, Mapping) and "tax_paid" in response
            else effect.get("tax_paid")
        )
        tax_paid = bool(raw_paid) if raw_paid is not None else None
        turn_seq = _current_turn_sequence(context)
        intent = WeSayTheeNayIntent(
            actor=actor,
            source_ref=source_ref,
            target_spell_ref=target_spell_ref,
            used_teamwork=used_teamwork,
            tax_paid=tax_paid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 4. We Say Thee Nay! — target spell controller optional tax payment
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WeSayTheeNayTaxChoiceHandler:
    operation: str = WE_SAY_THEE_NAY_TAX_OP
    handler_id: str = WE_SAY_THEE_NAY_TAX_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.counter_unless_pay_decision"
    rule_references: tuple[str, ...] = ("608.2", "701.5a")
    capability_dependencies: tuple[str, ...] = (WE_SAY_THEE_NAY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_18_version",
        "_actor",
        "_source_ref",
        "target_spell_ref",
        "used_teamwork",
        "tax_paid",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "target_spell_ref",
        "tax",
        "used_teamwork",
    )
    mutation_path: tuple[str, ...] = (
        "state.stack",
        "players.zones.graveyard",
        "players.mana_pool",
    )
    replay_fixture: str = "we_say_thee_nay_tax_decision"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_18_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_18_version for {WE_SAY_THEE_NAY_NAME} (tax)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_spell_ref = str(effect.get("target_spell_ref") or "") or None
        used_teamwork = bool(effect.get("used_teamwork", False))
        tax = we_say_thee_nay_tax(used_teamwork)
        turn_seq = _current_turn_sequence(context)

        if "tax_paid" in effect and effect["tax_paid"] is not None:
            tax_paid = bool(effect["tax_paid"])
            intent = WeSayTheeNayTaxIntent(
                actor=actor,
                source_ref=source_ref,
                target_spell_ref=target_spell_ref,
                used_teamwork=used_teamwork,
                tax_paid=tax_paid,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": WE_SAY_THEE_NAY_TAX_OP,
                        "p2_b5_18_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_spell_ref": target_spell_ref,
                        "used_teamwork": used_teamwork,
                        "tax_paid": tax_paid,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_tax_decision",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Pay {{{tax}}} to prevent {WE_SAY_THEE_NAY_NAME} from countering your spell?",
            choice=ScalarChoice(
                field_name="tax_paid",
                legal_values=(True, False),
            ),
            public_context=FrozenMap(
                {
                    "card_name": WE_SAY_THEE_NAY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "target_spell_ref": target_spell_ref,
                    "tax": tax,
                    "used_teamwork": used_teamwork,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": WE_SAY_THEE_NAY_TAX_OP,
                    "p2_b5_18_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "target_spell_ref": target_spell_ref,
                    "used_teamwork": used_teamwork,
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
        if effect.get("p2_b5_18_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_18_version for {WE_SAY_THEE_NAY_NAME} (tax)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_spell_ref = str(effect.get("target_spell_ref") or "") or None
        used_teamwork = bool(effect.get("used_teamwork", False))
        tax_paid = _extract_bool(response, "tax_paid", "paid")
        turn_seq = _current_turn_sequence(context)
        intent = WeSayTheeNayTaxIntent(
            actor=actor,
            source_ref=source_ref,
            target_spell_ref=target_spell_ref,
            used_teamwork=used_teamwork,
            tax_paid=tax_paid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_18_CHOICE_HANDLERS = (
    UnstableExperimentChoiceHandler(),
    WeSayTheeNayTeamworkChoiceHandler(),
    WeSayTheeNayChoiceHandler(),
    WeSayTheeNayTaxChoiceHandler(),
)
