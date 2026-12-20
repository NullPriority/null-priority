"""Semantic choice handlers for Creeping Dread (simultaneous upkeep discard
with shared-card-type life loss) and Sparkmage's Gambit (up to two target
creatures, 1 damage and can't block this turn).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.upkeep_discard_and_cant_block_ping import (
    CREEPING_DREAD_CAPABILITY,
    CREEPING_DREAD_HANDLER_ID,
    CREEPING_DREAD_NAME,
    CREEPING_DREAD_OP,
    CreepingDreadDiscardIntent,
    SPARKMAGES_GAMBIT_CAPABILITY,
    SPARKMAGES_GAMBIT_HANDLER_ID,
    SPARKMAGES_GAMBIT_MAX_TARGETS,
    SPARKMAGES_GAMBIT_NAME,
    SPARKMAGES_GAMBIT_OP,
    SparkmagesGambitIntent,
    hand_refs_for,
    legal_creature_refs_on_battlefield,
    ordered_players_from_controller,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .semantic_choice_helpers_01 import (
    shared_extract_selected_refs_895a3c83 as _extract_selected_refs,
    shared_extract_single_ref_da9b516e as _extract_single_ref,
)


# ---------------------------------------------------------------------------
# Creeping Dread
# ---------------------------------------------------------------------------


def _normalize_discard_choices(raw: Any) -> dict[str, str]:
    if not raw:
        return {}
    if isinstance(raw, Mapping):
        return {str(k): str(v or "") for k, v in raw.items() if str(k)}
    if isinstance(raw, (list, tuple)):
        out: dict[str, str] = {}
        for entry in raw:
            if isinstance(entry, (list, tuple)) and len(entry) == 2:
                out[str(entry[0])] = str(entry[1] or "")
        return out
    raise SemanticChoiceError(
        f"{CREEPING_DREAD_NAME}: discard_choices must be a mapping or pair sequence"
    )


@dataclass(frozen=True)
class CreepingDreadChoiceHandler:
    handler_id: str = CREEPING_DREAD_HANDLER_ID
    operation: str = CREEPING_DREAD_OP
    capability: str = CREEPING_DREAD_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 101.4",
        "CR 603.2",
        "CR 701.8",
    )
    capability_dependencies: tuple[str, ...] = (CREEPING_DREAD_CAPABILITY,)

    def _validate_choice_for_player(
        self,
        seat: str,
        chosen_ref: str,
        hand_refs: tuple[str, ...],
    ) -> str:
        if not hand_refs:
            return ""
        if not chosen_ref:
            raise SemanticChoiceError(
                f"{CREEPING_DREAD_NAME}: player {seat!r} must discard a card"
            )
        if chosen_ref not in hand_refs:
            raise SemanticChoiceError(
                f"{CREEPING_DREAD_NAME}: illegal discard ref {chosen_ref!r} for player {seat!r}"
            )
        return chosen_ref

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        turn_order = ordered_players_from_controller(host_or_query, controller)
        if not turn_order and controller:
            turn_order = (controller,)
        choices = _normalize_discard_choices(effect.get("discard_choices"))

        # Validate any already-supplied choices and determine the next player
        # with a non-empty hand who has not yet chosen.
        resolved_pairs: list[tuple[str, str]] = []
        for seat in turn_order:
            hand_refs = hand_refs_for(host_or_query, seat)
            if not hand_refs:
                resolved_pairs.append((seat, ""))
                continue
            if seat in choices:
                validated = self._validate_choice_for_player(seat, choices[seat], hand_refs)
                resolved_pairs.append((seat, validated))
                continue

            # Prompt this player privately without revealing earlier choices.
            continuation = {
                "op": CREEPING_DREAD_OP,
                "controller": controller,
                "source_ref": source_ref,
                "actor": seat,
                "legal_refs": hand_refs,
                "turn_order": turn_order,
                "discard_choices": tuple(resolved_pairs),
            }
            request = SemanticChoiceRequest(
                prompt=f"{CREEPING_DREAD_NAME}: Player {seat}, choose a card in your hand to discard.",
                choice=ObjectChoice(
                    field_name="discard_ref",
                    legal_refs=hand_refs,
                    zones=("hand",),
                    minimum=1,
                    maximum=1,
                    visibility="actor_private",
                    owner_relation="self",
                ),
                public_context=FrozenMap(
                    {
                        "controller": controller,
                        "actor": seat,
                        "phase": "choose_discard",
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                auto_continue=None,
                continuation_effect=FrozenMap(continuation),
                preparation_intents=(),
            )

        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="creeping_dread_all_discards_chosen"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                CreepingDreadDiscardIntent(
                    controller=controller,
                    source_ref=source_ref,
                    discard_by_player=tuple(resolved_pairs),
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        actor = str(continuation_effect.get("actor") or "")
        legal_refs = tuple(str(r) for r in (continuation_effect.get("legal_refs") or ()) if str(r))
        turn_order = tuple(str(s) for s in (continuation_effect.get("turn_order") or ()) if str(s))
        prior = _normalize_discard_choices(continuation_effect.get("discard_choices"))

        chosen = _extract_single_ref(response, "discard_ref")
        validated = self._validate_choice_for_player(actor, chosen, legal_refs)
        prior[actor] = validated

        # Check if any subsequent player still needs to choose a card to discard.
        for seat in turn_order:
            if seat in prior:
                continue
            if hand_refs_for(host_or_query, seat):
                next_effect = {
                    "op": CREEPING_DREAD_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "discard_choices": tuple((s, prior[s]) for s in turn_order if s in prior),
                }
                return SemanticChoiceCompletion(
                    prepend_effects=(FrozenMap(next_effect),),
                )
            prior[seat] = ""

        final_pairs = tuple((seat, prior.get(seat, "")) for seat in turn_order)
        return SemanticChoiceCompletion(
            intents=(
                CreepingDreadDiscardIntent(
                    controller=controller,
                    source_ref=source_ref,
                    discard_by_player=final_pairs,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Sparkmage's Gambit
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SparkmagesGambitChoiceHandler:
    handler_id: str = SPARKMAGES_GAMBIT_HANDLER_ID
    operation: str = SPARKMAGES_GAMBIT_OP
    capability: str = SPARKMAGES_GAMBIT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 115.3",
        "CR 120.3",
        "CR 509.1b",
        "CR 608.2b",
    )
    capability_dependencies: tuple[str, ...] = (SPARKMAGES_GAMBIT_CAPABILITY,)

    def _validate_targets(
        self,
        raw_refs: tuple[str, ...],
        legal_refs: tuple[str, ...],
        *,
        require_legal: bool,
    ) -> tuple[str, ...]:
        legal_set = set(legal_refs)
        seen: set[str] = set()
        out: list[str] = []
        for ref in raw_refs:
            ref_s = str(ref or "")
            if not ref_s:
                continue
            if ref_s in seen:
                raise SemanticChoiceError(
                    f"{SPARKMAGES_GAMBIT_NAME}: duplicate target ref {ref_s!r}"
                )
            if require_legal and ref_s not in legal_set:
                raise SemanticChoiceError(
                    f"{SPARKMAGES_GAMBIT_NAME}: illegal target ref {ref_s!r} (must be a creature on the battlefield)"
                )
            seen.add(ref_s)
            out.append(ref_s)
        if len(out) > SPARKMAGES_GAMBIT_MAX_TARGETS:
            raise SemanticChoiceError(
                f"{SPARKMAGES_GAMBIT_NAME}: at most {SPARKMAGES_GAMBIT_MAX_TARGETS} targets allowed"
            )
        return tuple(out)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        prevented = tuple(
            str(r) for r in (effect.get("damage_prevented_refs") or ()) if str(r)
        )
        turn_seq_raw = effect.get("turn_sequence")
        turn_seq = (
            int(turn_seq_raw)
            if isinstance(turn_seq_raw, int) and not isinstance(turn_seq_raw, bool)
            else None
        )
        legal_refs = legal_creature_refs_on_battlefield(host_or_query)

        if "target_refs" in effect or bool(effect.get("targets_explicit")):
            raw = effect.get("target_refs") or ()
            if not isinstance(raw, (list, tuple)):
                raise SemanticChoiceError(
                    f"{SPARKMAGES_GAMBIT_NAME}: target_refs must be a sequence"
                )
            had_targets_override = (
                bool(effect["had_targets"]) if "had_targets" in effect else None
            )
            chosen = self._validate_targets(
                tuple(str(r) for r in raw if r is not None and str(r)),
                legal_refs,
                require_legal=had_targets_override is None,
            )
            had_targets = (
                had_targets_override if had_targets_override is not None else bool(chosen)
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="sparkmages_gambit_explicit_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    SparkmagesGambitIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_refs=chosen,
                        had_targets=had_targets,
                        damage_prevented_refs=prevented,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="sparkmages_gambit_no_legal_creatures"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    SparkmagesGambitIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_refs=(),
                        had_targets=False,
                        damage_prevented_refs=prevented,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        continuation = {
            "controller": controller,
            "source_ref": source_ref,
            "legal_refs": legal_refs,
            "damage_prevented_refs": prevented,
            "turn_sequence": turn_seq,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{SPARKMAGES_GAMBIT_NAME}: Choose up to {SPARKMAGES_GAMBIT_MAX_TARGETS} "
                "target creatures to deal 1 damage to (they can't block this turn)."
            ),
            choice=ObjectChoice(
                field_name="target_refs",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=0,
                maximum=min(SPARKMAGES_GAMBIT_MAX_TARGETS, len(legal_refs)),
                distinct=True,
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        legal_refs = tuple(str(r) for r in (continuation_effect.get("legal_refs") or ()) if str(r))
        prevented = tuple(
            str(r) for r in (continuation_effect.get("damage_prevented_refs") or ()) if str(r)
        )
        turn_seq_raw = continuation_effect.get("turn_sequence")
        turn_seq = (
            int(turn_seq_raw)
            if isinstance(turn_seq_raw, int) and not isinstance(turn_seq_raw, bool)
            else None
        )
        chosen = self._validate_targets(
            _extract_selected_refs(response, "target_refs"),
            legal_refs,
            require_legal=True,
        )
        return SemanticChoiceCompletion(
            intents=(
                SparkmagesGambitIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_refs=chosen,
                    had_targets=bool(chosen),
                    damage_prevented_refs=prevented,
                    turn_sequence=turn_seq,
                ),
            ),
        )


UPKEEP_DISCARD_AND_CANT_BLOCK_PING_CHOICE_HANDLERS: tuple[Any, ...] = (
    CreepingDreadChoiceHandler(),
    SparkmagesGambitChoiceHandler(),
)


def register_upkeep_discard_and_cant_block_ping_choices(registry: Any) -> None:
    """Register Creeping Dread and Sparkmage's Gambit choice handlers."""
    for handler in UPKEEP_DISCARD_AND_CANT_BLOCK_PING_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "CreepingDreadChoiceHandler",
    "SparkmagesGambitChoiceHandler",
    "UPKEEP_DISCARD_AND_CANT_BLOCK_PING_CHOICE_HANDLERS",
    "register_upkeep_discard_and_cant_block_ping_choices",
)
