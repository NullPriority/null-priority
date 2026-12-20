"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-149``
(``p2-b4-29``).

1. ``NetherbornAltarChoiceHandler`` — Prompts controller via ``ObjectChoice``
   to select which commander to put into hand when 2+ commanders are in the
   command zone; auto-continues when 0 or 1 commander is in the command zone
   (or when ``commander_ref`` is already supplied).
2. ``SelectiveAdaptationChoiceHandler`` — Reveals up to 7 cards from the top
   of controller's library, prompts for keyword-slot card choices (and which
   chosen card enters the battlefield), or auto-continues when no matching
   cards exist or choices are already provided.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_29_runtime import (
    NETHERBORN_ALTAR_CAPABILITY,
    NETHERBORN_ALTAR_HANDLER_ID,
    NETHERBORN_ALTAR_NAME,
    NETHERBORN_ALTAR_OP,
    SELECTIVE_ADAPTATION_CAPABILITY,
    SELECTIVE_ADAPTATION_HANDLER_ID,
    SELECTIVE_ADAPTATION_KEYWORDS,
    SELECTIVE_ADAPTATION_NAME,
    SELECTIVE_ADAPTATION_OP,
    SELECTIVE_ADAPTATION_REVEAL_COUNT,
    NetherbornAltarIntent,
    SelectiveAdaptationIntent,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
    card_selective_adaptation_keywords,
    commanders_in_command_zone,
    default_selective_adaptation_assignments,
    top_library_cards,
    validate_selective_adaptation_assignments,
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
        elif "target_refs" in response:
            raw = response["target_refs"]
        elif "refs" in response:
            raw = response["refs"]
        elif "commander_ref" in response:
            raw = (response["commander_ref"],)
        elif "battlefield_ref" in response:
            raw = (response["battlefield_ref"],)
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
# 1. Netherborn Altar
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class NetherbornAltarChoiceHandler:
    operation: str = NETHERBORN_ALTAR_OP
    handler_id: str = NETHERBORN_ALTAR_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.commander_to_hand_soul_counter_life_loss"
    rule_references: tuple[str, ...] = ("122.1", "602.2", "608.2h", "903.3", "903.8")
    capability_dependencies: tuple[str, ...] = (NETHERBORN_ALTAR_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_29_version",
        "_actor",
        "_source_ref",
        "commander_ref",
        "last_known_soul_counters",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "commander_options",
        "last_known_soul_counters",
    )
    mutation_path: tuple[str, ...] = ("players.zones", "players.life", "players.stats")
    replay_fixture: str = "netherborn_altar_commander_to_hand"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_149",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_29_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_29_version for Netherborn Altar"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        lki = effect.get("last_known_soul_counters")
        lki_int = int(lki) if lki is not None else None

        legal = commanders_in_command_zone(context, actor)
        legal_refs = tuple(str(c.ref) for c in legal)

        preselected = str(effect.get("commander_ref") or "")
        if preselected and preselected in legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="commander_already_selected",
                    prepend_effects=(),
                ),
                continuation_effect=dict(effect),
            )

        if len(legal_refs) <= 1:
            chosen = legal_refs[0] if legal_refs else ""
            updated = dict(effect)
            updated["commander_ref"] = chosen
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason=(
                        "single_commander_in_command_zone"
                        if chosen
                        else "no_commander_in_command_zone"
                    ),
                    prepend_effects=(),
                ),
                continuation_effect=updated,
            )

        choice = ObjectChoice(
            choice_id="netherborn_altar_commander",
            prompt="Choose a commander in your command zone to put into your hand.",
            options=legal_refs,
            min_choices=1,
            max_choices=1,
        )
        payload = FrozenMap(
            {
                "card_name": NETHERBORN_ALTAR_NAME,
                "source_ref": source_ref,
                "actor": actor,
                "commander_options": legal_refs,
                "last_known_soul_counters": lki_int,
            }
        )
        request = SemanticChoiceRequest(
            handler_id=self.handler_id,
            actor=actor,
            choice=choice,
            payload=payload,
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=dict(effect),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_29_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_29_version for Netherborn Altar"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        lki = effect.get("last_known_soul_counters")
        lki_int = int(lki) if lki is not None else None

        legal = commanders_in_command_zone(context, actor)
        legal_refs = tuple(str(c.ref) for c in legal)

        chosen_ref = ""
        if response is not None:
            refs = _extract_selected_refs(response, "commander_ref")
            if refs:
                chosen_ref = refs[0]
        if not chosen_ref:
            chosen_ref = str(effect.get("commander_ref") or "")
        if not chosen_ref and len(legal_refs) == 1:
            chosen_ref = legal_refs[0]

        if legal_refs:
            if not chosen_ref:
                raise SemanticChoiceError(
                    "Must choose a commander in the command zone"
                )
            if chosen_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Selected ref {chosen_ref} is not a legal commander in command zone"
                )
        else:
            chosen_ref = ""

        intent = NetherbornAltarIntent(
            actor=actor,
            source_ref=source_ref,
            commander_ref=chosen_ref,
            last_known_soul_counters=lki_int,
            turn_sequence=_current_turn_sequence(context),
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Selective Adaptation
# ---------------------------------------------------------------------------

def _revealed_cards_for_effect(context: Any, actor: str, effect: Mapping[str, Any]) -> tuple[Any, ...]:
    raw_refs = effect.get("revealed_refs")
    if raw_refs:
        cards = []
        for ref in raw_refs:
            card = _card_by_object_id_or_ref(context, str(ref))
            if card is not None:
                cards.append(card)
        return tuple(cards)
    return top_library_cards(context, actor, SELECTIVE_ADAPTATION_REVEAL_COUNT)


@dataclass(frozen=True, slots=True)
class SelectiveAdaptationChoiceHandler:
    operation: str = SELECTIVE_ADAPTATION_OP
    handler_id: str = SELECTIVE_ADAPTATION_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.reveal_seven_keyword_select_split"
    rule_references: tuple[str, ...] = ("400.7", "608.2", "701.16", "702.1")
    capability_dependencies: tuple[str, ...] = (SELECTIVE_ADAPTATION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_29_version",
        "_actor",
        "_source_ref",
        "revealed_refs",
        "keyword_assignments",
        "battlefield_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "revealed_refs",
        "matching_refs",
        "keyword_options",
    )
    mutation_path: tuple[str, ...] = ("players.zones", "players.stats")
    replay_fixture: str = "selective_adaptation_reveal_split"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_149",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_29_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_29_version for Selective Adaptation"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")

        revealed = _revealed_cards_for_effect(context, actor, effect)
        revealed_refs = tuple(str(c.ref) for c in revealed)
        updated = dict(effect)
        updated["revealed_refs"] = revealed_refs

        if not revealed_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="library_empty",
                    prepend_effects=(),
                ),
                continuation_effect=updated,
            )

        keyword_options_pairs: list[tuple[str, tuple[str, ...]]] = []
        matching_refs: list[str] = []
        seen_matching: set[str] = set()
        for kw in SELECTIVE_ADAPTATION_KEYWORDS:
            matches = tuple(
                str(c.ref)
                for c in revealed
                if kw in card_selective_adaptation_keywords(context, c)
            )
            if matches:
                keyword_options_pairs.append((kw, matches))
                for r in matches:
                    if r not in seen_matching:
                        seen_matching.add(r)
                        matching_refs.append(r)

        if not matching_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="no_matching_keyword_cards",
                    prepend_effects=(),
                ),
                continuation_effect=updated,
            )

        if effect.get("keyword_assignments"):
            raw_ka = effect["keyword_assignments"]
            if isinstance(raw_ka, Mapping):
                chosen_refs = tuple(str(v) for v in raw_ka.values() if v)
            else:
                chosen_refs = tuple(str(v) for _k, v in raw_ka if v)
            bf_ref = str(effect.get("battlefield_ref") or "")
            if len(chosen_refs) <= 1 or (bf_ref and bf_ref in chosen_refs):
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(
                        reason="choices_already_supplied",
                        prepend_effects=(),
                    ),
                    continuation_effect=updated,
                )
            choice = ObjectChoice(
                choice_id="selective_adaptation_battlefield",
                prompt="Choose one of the chosen cards to put onto the battlefield.",
                options=chosen_refs,
                min_choices=1,
                max_choices=1,
            )
            payload = FrozenMap(
                {
                    "card_name": SELECTIVE_ADAPTATION_NAME,
                    "source_ref": source_ref,
                    "actor": actor,
                    "stage": "battlefield",
                    "revealed_refs": revealed_refs,
                    "chosen_refs": chosen_refs,
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    handler_id=self.handler_id,
                    actor=actor,
                    choice=choice,
                    payload=payload,
                ),
                auto_continue=None,
                continuation_effect=updated,
            )

        choice = ObjectChoice(
            choice_id="selective_adaptation_keywords",
            prompt="Choose up to one card per listed keyword from the revealed cards.",
            options=tuple(matching_refs),
            min_choices=0,
            max_choices=min(len(SELECTIVE_ADAPTATION_KEYWORDS), len(matching_refs)),
        )
        payload = FrozenMap(
            {
                "card_name": SELECTIVE_ADAPTATION_NAME,
                "source_ref": source_ref,
                "actor": actor,
                "stage": "keywords",
                "revealed_refs": revealed_refs,
                "matching_refs": tuple(matching_refs),
                "keyword_options": FrozenMap({k: v for k, v in keyword_options_pairs}),
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                handler_id=self.handler_id,
                actor=actor,
                choice=choice,
                payload=payload,
            ),
            auto_continue=None,
            continuation_effect=updated,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_29_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_29_version for Selective Adaptation"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")

        revealed = _revealed_cards_for_effect(context, actor, effect)
        revealed_refs = tuple(str(c.ref) for c in revealed)

        stage = ""
        if request is not None and isinstance(request.payload, Mapping):
            stage = str(request.payload.get("stage") or "")

        assignments_pairs: tuple[tuple[str, str], ...] = ()
        battlefield_ref = str(effect.get("battlefield_ref") or "")

        if stage == "battlefield":
            raw_ka = effect.get("keyword_assignments") or ()
            if isinstance(raw_ka, Mapping):
                ka_map = {str(k).strip().lower(): str(v) for k, v in raw_ka.items()}
            else:
                ka_map = {str(k).strip().lower(): str(v) for k, v in raw_ka}
            try:
                assignments_pairs = validate_selective_adaptation_assignments(
                    context,
                    revealed,
                    ka_map,
                )
            except Exception as exc:
                raise SemanticChoiceError(str(exc)) from exc
            chosen_refs = tuple(r for _kw, r in assignments_pairs)
            bf_refs = _extract_selected_refs(response, "battlefield_ref")
            if bf_refs:
                battlefield_ref = bf_refs[0]
            if not battlefield_ref or battlefield_ref not in chosen_refs:
                raise SemanticChoiceError(
                    "battlefield_ref must be one of the chosen cards"
                )
        else:
            raw_assignments: Mapping[str, str] | None = None
            if isinstance(response, Mapping):
                if "battlefield_ref" in response and response["battlefield_ref"]:
                    battlefield_ref = str(response["battlefield_ref"])
                if "keyword_assignments" in response:
                    ka = response["keyword_assignments"]
                    if isinstance(ka, Mapping):
                        raw_assignments = ka
                    elif isinstance(ka, (list, tuple)):
                        raw_assignments = {str(k): str(v) for k, v in ka}

            if raw_assignments is not None:
                try:
                    assignments_pairs = validate_selective_adaptation_assignments(
                        context,
                        revealed,
                        raw_assignments,
                    )
                except Exception as exc:
                    raise SemanticChoiceError(str(exc)) from exc
            elif effect.get("keyword_assignments"):
                raw_ka = effect["keyword_assignments"]
                ka_map = (
                    {str(k): str(v) for k, v in raw_ka.items()}
                    if isinstance(raw_ka, Mapping)
                    else {str(k): str(v) for k, v in raw_ka}
                )
                try:
                    assignments_pairs = validate_selective_adaptation_assignments(
                        context,
                        revealed,
                        ka_map,
                    )
                except Exception as exc:
                    raise SemanticChoiceError(str(exc)) from exc
            elif response is not None:
                selected_refs = _extract_selected_refs(response, "selected_refs")
                if selected_refs:
                    # Validate each selected ref is in revealed and has at least one listed keyword;
                    # assign each card to one unique keyword it possesses.
                    by_ref = {str(c.ref): c for c in revealed}
                    used_kws: set[str] = set()
                    pairs: list[tuple[str, str]] = []
                    seen_refs: set[str] = set()
                    for ref in selected_refs:
                        if ref in seen_refs:
                            raise SemanticChoiceError(
                                f"Card {ref} cannot be chosen multiple times"
                            )
                        card = by_ref.get(ref)
                        if card is None:
                            raise SemanticChoiceError(
                                f"Card {ref} is not among the revealed cards"
                            )
                        kws = card_selective_adaptation_keywords(context, card)
                        available = [kw for kw in kws if kw not in used_kws]
                        if not available:
                            raise SemanticChoiceError(
                                f"Card {ref} has no remaining eligible listed keyword"
                            )
                        used_kws.add(available[0])
                        seen_refs.add(ref)
                        pairs.append((available[0], ref))
                    assignments_pairs = tuple(pairs)
            else:
                assignments_pairs = default_selective_adaptation_assignments(
                    context,
                    revealed,
                )

            chosen_refs = tuple(r for _kw, r in assignments_pairs)
            if chosen_refs:
                if battlefield_ref and battlefield_ref not in chosen_refs:
                    raise SemanticChoiceError(
                        f"battlefield_ref {battlefield_ref} must be one of the chosen cards"
                    )
                if not battlefield_ref:
                    battlefield_ref = chosen_refs[0]
            else:
                battlefield_ref = ""

        intent = SelectiveAdaptationIntent(
            actor=actor,
            source_ref=source_ref,
            revealed_refs=revealed_refs,
            keyword_assignments=assignments_pairs,
            battlefield_ref=battlefield_ref,
            turn_sequence=_current_turn_sequence(context),
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B4_29_CHOICE_HANDLERS: tuple[Any, ...] = (
    NetherbornAltarChoiceHandler(),
    SelectiveAdaptationChoiceHandler(),
)
