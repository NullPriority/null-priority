"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-199``
(``p2-b5-19``).

1. ``AtlantisAttacksTeamworkChoiceHandler`` — Announces whether Teamwork 4 is
   paid and captures tapped creature identities via ``TeamworkDeclaration``.
2. ``AtlantisAttacksChoiceHandler`` — Selects one mode normally (or both modes
   in printed order when cast using teamwork) and captures the target player /
   one or two nonland permanent targets.
3. ``AuntMayEtbChoiceHandler`` — Auto-continues to gain 1 life and, if the
   entering creature is a Spider, put a +1/+1 counter on it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_19_runtime import (
    ATLANTIS_ATTACKS_CAPABILITY,
    ATLANTIS_ATTACKS_HANDLER_ID,
    ATLANTIS_ATTACKS_MODES,
    ATLANTIS_ATTACKS_NAME,
    ATLANTIS_ATTACKS_OP,
    ATLANTIS_ATTACKS_TEAMWORK_CAPABILITY,
    ATLANTIS_ATTACKS_TEAMWORK_HANDLER_ID,
    ATLANTIS_ATTACKS_TEAMWORK_OP,
    ATLANTIS_ATTACKS_TEAMWORK_THRESHOLD,
    AUNT_MAY_CAPABILITY,
    AUNT_MAY_HANDLER_ID,
    AUNT_MAY_NAME,
    AUNT_MAY_OP,
    MODE_BOUNCE,
    MODE_TOKEN,
    AtlantisAttacksIntent,
    AtlantisAttacksTeamworkIntent,
    AuntMayEtbIntent,
    _current_turn_sequence,
    legal_nonland_permanents_for_atlantis_attacks,
    legal_players_for_atlantis_attacks,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _normalize_modes(raw: Any, *, used_teamwork: bool) -> tuple[str, ...]:
    if used_teamwork:
        return ATLANTIS_ATTACKS_MODES
    if isinstance(raw, str):
        val = raw.strip().lower()
        if val in ATLANTIS_ATTACKS_MODES:
            return (val,)
        raise SemanticChoiceError(f"Illegal mode for {ATLANTIS_ATTACKS_NAME}: {raw!r}")
    if isinstance(raw, (list, tuple)):
        cleaned = tuple(str(m).strip().lower() for m in raw)
        if len(cleaned) != 1 or cleaned[0] not in ATLANTIS_ATTACKS_MODES:
            raise SemanticChoiceError(
                f"{ATLANTIS_ATTACKS_NAME} without teamwork must choose exactly one mode: {raw!r}"
            )
        return cleaned
    raise SemanticChoiceError(f"Unsupported mode selection: {raw!r}")


def _normalize_bounce_refs(raw: Any, legal: tuple[str, ...]) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        items = (raw,) if raw else ()
    elif isinstance(raw, (list, tuple)):
        items = tuple(str(r) for r in raw if r)
    else:
        raise SemanticChoiceError(f"Unsupported bounce target refs: {raw!r}")
    if len(items) < 1 or len(items) > 2:
        raise SemanticChoiceError(
            f"{ATLANTIS_ATTACKS_NAME} bounce mode requires 1 or 2 targets, got {len(items)}"
        )
    if len(set(items)) != len(items):
        raise SemanticChoiceError(
            f"{ATLANTIS_ATTACKS_NAME} bounce targets must be distinct"
        )
    for ref in items:
        if ref not in legal:
            raise SemanticChoiceError(
                f"Illegal nonland permanent target for {ATLANTIS_ATTACKS_NAME}: {ref}"
            )
    return items


def _normalize_identities(raw: Any) -> tuple[tuple[str, str, str], ...]:
    if not raw:
        return ()
    out: list[tuple[str, str, str]] = []
    for item in raw:
        if isinstance(item, Mapping):
            out.append(
                (
                    str(item["object_id"]),
                    str(item["object_ref"]),
                    str(item["logical_object_id"]),
                )
            )
        elif isinstance(item, (list, tuple)) and len(item) == 3:
            out.append((str(item[0]), str(item[1]), str(item[2])))
        else:
            raise SemanticChoiceError(f"Invalid teamwork identity: {item!r}")
    return tuple(out)


# ---------------------------------------------------------------------------
# 1. Atlantis Attacks — Teamwork 4 announcement / payment
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AtlantisAttacksTeamworkChoiceHandler:
    operation: str = ATLANTIS_ATTACKS_TEAMWORK_OP
    handler_id: str = ATLANTIS_ATTACKS_TEAMWORK_HANDLER_ID
    schema_version: int = 1
    family: str = "keyword.teamwork_additional_cost"
    rule_references: tuple[str, ...] = ("118.8", "601.2b", "601.2h")
    capability_dependencies: tuple[str, ...] = (ATLANTIS_ATTACKS_TEAMWORK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_19_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "declared",
        "identities",
        "threshold",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "threshold",
    )
    mutation_path: tuple[str, ...] = ("state.cards.tapped",)
    replay_fixture: str = "atlantis_attacks_teamwork"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_19_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_19_version for {ATLANTIS_ATTACKS_NAME} teamwork"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        threshold = int(effect.get("threshold", ATLANTIS_ATTACKS_TEAMWORK_THRESHOLD))
        turn_seq = _current_turn_sequence(context)

        if "declared" in effect:
            declared = bool(effect["declared"])
            identities = _normalize_identities(effect.get("identities"))
            intent = AtlantisAttacksTeamworkIntent(
                actor=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                declared=declared,
                identities=identities,
                threshold=threshold,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ATLANTIS_ATTACKS_TEAMWORK_OP,
                        "p2_b5_19_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_source_object_id": source_oid,
                        "declared": declared,
                        "identities": tuple(list(row) for row in identities),
                        "threshold": threshold,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_teamwork_declaration",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Pay Teamwork {threshold} for {ATLANTIS_ATTACKS_NAME}?",
            choice=ScalarChoice(
                field_name="declared",
                legal_values=(True, False),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ATLANTIS_ATTACKS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "threshold": threshold,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": ATLANTIS_ATTACKS_TEAMWORK_OP,
                    "p2_b5_19_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                    "threshold": threshold,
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
        if effect.get("p2_b5_19_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_19_version for {ATLANTIS_ATTACKS_NAME} teamwork"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        threshold = int(effect.get("threshold", ATLANTIS_ATTACKS_TEAMWORK_THRESHOLD))
        if isinstance(response, Mapping):
            declared = bool(response.get("declared", False))
            identities = _normalize_identities(response.get("identities"))
        elif isinstance(response, bool):
            declared = response
            identities = ()
        else:
            raise SemanticChoiceError(f"Unsupported teamwork response: {response!r}")
        intent = AtlantisAttacksTeamworkIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            declared=declared,
            identities=identities,
            threshold=threshold,
            turn_sequence=_current_turn_sequence(context),
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Atlantis Attacks — modal resolution
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AtlantisAttacksChoiceHandler:
    operation: str = ATLANTIS_ATTACKS_OP
    handler_id: str = ATLANTIS_ATTACKS_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.teamwork_modal_token_or_bounce"
    rule_references: tuple[str, ...] = ("608.2c", "700.2", "700.2c", "111.1", "702.11")
    capability_dependencies: tuple[str, ...] = (ATLANTIS_ATTACKS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_19_version",
        "_actor",
        "_source_ref",
        "used_teamwork",
        "modes",
        "token_target_player",
        "bounce_target_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "used_teamwork",
        "legal_players",
        "legal_nonland_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.hand",
        "state.cards",
    )
    replay_fixture: str = "atlantis_attacks_modal"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_19_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_19_version for {ATLANTIS_ATTACKS_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        used_teamwork = bool(effect.get("used_teamwork", False))
        legal_players = legal_players_for_atlantis_attacks(context)
        legal_nonlands = legal_nonland_permanents_for_atlantis_attacks(context)
        turn_seq = _current_turn_sequence(context)

        if used_teamwork or "modes" in effect:
            modes = _normalize_modes(effect.get("modes"), used_teamwork=used_teamwork)
            token_target = effect.get("token_target_player")
            if MODE_TOKEN in modes:
                token_target = str(token_target or actor)
                if legal_players and token_target not in legal_players:
                    raise SemanticChoiceError(
                        f"Illegal target player for {ATLANTIS_ATTACKS_NAME}: {token_target}"
                    )
            else:
                token_target = None

            if MODE_BOUNCE in modes and "bounce_target_refs" in effect:
                bounce_refs = _normalize_bounce_refs(
                    effect.get("bounce_target_refs"), legal_nonlands
                )
            elif MODE_BOUNCE in modes and not legal_nonlands:
                bounce_refs = ()
            elif MODE_BOUNCE not in modes:
                bounce_refs = ()
            else:
                bounce_refs = ()

            intent = AtlantisAttacksIntent(
                actor=actor,
                source_ref=source_ref,
                used_teamwork=used_teamwork,
                modes=modes,
                token_target_player=token_target,
                bounce_target_refs=bounce_refs,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ATLANTIS_ATTACKS_OP,
                        "p2_b5_19_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "used_teamwork": used_teamwork,
                        "modes": modes,
                        "token_target_player": token_target,
                        "bounce_target_refs": bounce_refs,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_modal_selection",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose one mode for {ATLANTIS_ATTACKS_NAME}.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=ATLANTIS_ATTACKS_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": ATLANTIS_ATTACKS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "used_teamwork": used_teamwork,
                    "legal_players": legal_players,
                    "legal_nonland_refs": legal_nonlands,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": ATLANTIS_ATTACKS_OP,
                    "p2_b5_19_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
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
        if effect.get("p2_b5_19_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_19_version for {ATLANTIS_ATTACKS_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        used_teamwork = bool(effect.get("used_teamwork", False))
        legal_players = legal_players_for_atlantis_attacks(context)
        legal_nonlands = legal_nonland_permanents_for_atlantis_attacks(context)

        if isinstance(response, Mapping):
            raw_modes = response.get("modes", response.get("mode"))
            token_target = response.get("token_target_player")
            raw_bounce = response.get("bounce_target_refs")
        else:
            raw_modes = response
            token_target = None
            raw_bounce = None

        modes = _normalize_modes(raw_modes, used_teamwork=used_teamwork)
        if MODE_TOKEN in modes:
            token_target = str(token_target or actor)
            if legal_players and token_target not in legal_players:
                raise SemanticChoiceError(
                    f"Illegal target player for {ATLANTIS_ATTACKS_NAME}: {token_target}"
                )
        else:
            token_target = None

        bounce_refs = (
            _normalize_bounce_refs(raw_bounce, legal_nonlands)
            if MODE_BOUNCE in modes and raw_bounce is not None
            else ()
        )

        intent = AtlantisAttacksIntent(
            actor=actor,
            source_ref=source_ref,
            used_teamwork=used_teamwork,
            modes=modes,
            token_target_player=token_target,
            bounce_target_refs=bounce_refs,
            turn_sequence=_current_turn_sequence(context),
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Aunt May — ETB life gain + optional Spider +1/+1 counter
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AuntMayEtbChoiceHandler:
    operation: str = AUNT_MAY_OP
    handler_id: str = AUNT_MAY_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.etb.gain_life_spider_counter"
    rule_references: tuple[str, ...] = ("603.2", "603.6a", "119.3", "122.1a")
    capability_dependencies: tuple[str, ...] = (AUNT_MAY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_19_version",
        "_actor",
        "_source_ref",
        "entering_ref",
        "entering_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "entering_ref",
    )
    mutation_path: tuple[str, ...] = (
        "players.life",
        "state.cards.counters",
    )
    replay_fixture: str = "aunt_may_etb_spider"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_19_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_19_version for {AUNT_MAY_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        entering_ref = str(effect.get("entering_ref") or "") or None
        entering_oid = str(effect.get("entering_object_id") or "") or None
        intent = AuntMayEtbIntent(
            actor=actor,
            source_ref=source_ref,
            entering_ref=entering_ref,
            entering_object_id=entering_oid,
            turn_sequence=_current_turn_sequence(context),
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": AUNT_MAY_OP,
                    "p2_b5_19_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "entering_ref": entering_ref,
                    "entering_object_id": entering_oid,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="aunt_may_etb_gain_life",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        entering_ref = str(effect.get("entering_ref") or "") or None
        entering_oid = str(effect.get("entering_object_id") or "") or None
        intent = AuntMayEtbIntent(
            actor=actor,
            source_ref=source_ref,
            entering_ref=entering_ref,
            entering_object_id=entering_oid,
            turn_sequence=_current_turn_sequence(context),
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_19_CHOICE_HANDLERS = (
    AtlantisAttacksTeamworkChoiceHandler(),
    AtlantisAttacksChoiceHandler(),
    AuntMayEtbChoiceHandler(),
)
