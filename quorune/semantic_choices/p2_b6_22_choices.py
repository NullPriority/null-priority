"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-262``
(``p2-b6-22``).

1. ``ThunderSalvoChoiceHandler`` — Chooses target creature on the battlefield
   and deals X damage where X = 2 + other spells cast by controller this turn.
2. ``AuditoreAmbushModeChoiceHandler`` — Chooses one or both modes:
   ``bounce``, ``search_ezio``, or ``both``.
3. ``AuditoreAmbushBounceChoiceHandler`` — Chooses target creature to return
   to its owner's hand.
4. ``AuditoreAmbushPlayerChoiceHandler`` — Chooses target player to search.
5. ``AuditoreAmbushZonesChoiceHandler`` — Chooses whether to search library,
   graveyard, or both.
6. ``AuditoreAmbushSearchChoiceHandler`` — Selects a card named
   ``Ezio, Blade of Vengeance`` from the chosen zone(s) (or declines to find),
   reveals it, puts it into hand, and shuffles if the library was searched.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_22_runtime import (
    AUDITORE_AMBUSH_BOUNCE_HANDLER_ID,
    AUDITORE_AMBUSH_BOUNCE_OP,
    AUDITORE_AMBUSH_CAPABILITY,
    AUDITORE_AMBUSH_MODE_HANDLER_ID,
    AUDITORE_AMBUSH_NAME,
    AUDITORE_AMBUSH_OP,
    AUDITORE_AMBUSH_PLAYER_HANDLER_ID,
    AUDITORE_AMBUSH_PLAYER_OP,
    AUDITORE_AMBUSH_SEARCH_HANDLER_ID,
    AUDITORE_AMBUSH_SEARCH_OP,
    AUDITORE_AMBUSH_ZONES_HANDLER_ID,
    AUDITORE_AMBUSH_ZONES_OP,
    AUDITORE_MODE_BOTH,
    AUDITORE_MODE_BOUNCE,
    AUDITORE_MODE_SEARCH,
    AUDITORE_OPTION_DECLINE,
    AUDITORE_ZONE_BOTH,
    AUDITORE_ZONE_GRAVEYARD,
    AUDITORE_ZONE_LIBRARY,
    EZIO_BLADE_OF_VENGEANCE_NAME,
    THUNDER_SALVO_CAPABILITY,
    THUNDER_SALVO_HANDLER_ID,
    THUNDER_SALVO_NAME,
    THUNDER_SALVO_OP,
    AuditoreAmbushBounceIntent,
    AuditoreAmbushSearchIntent,
    ThunderSalvoIntent,
    compute_thunder_salvo_damage,
    legal_auditore_modes,
    legal_battlefield_creatures,
    legal_ezio_candidates,
    legal_in_game_players,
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


def _extract_single_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_creature_ref",
            "target_player",
            "selected_card_ref",
            "search_zones",
            "mode",
            "target_ref",
            "object_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
            "target",
        ):
            if key in response:
                return _extract_single_value(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-value response: {type(response).__name__}")


@dataclass(frozen=True)
class ThunderSalvoChoiceHandler:
    handler_id: str = THUNDER_SALVO_HANDLER_ID
    operation: str = THUNDER_SALVO_OP
    capability: str = THUNDER_SALVO_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.1", "CR 608.2h")
    capability_dependencies: tuple[str, ...] = (THUNDER_SALVO_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        creatures = legal_battlefield_creatures(host_or_query)
        if not creatures:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creature_target"),
                continuation_effect=FrozenMap({}),
            )
        damage = compute_thunder_salvo_damage(
            host_or_query,
            controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
        )
        request = SemanticChoiceRequest(
            prompt=f"{THUNDER_SALVO_NAME}: Choose target creature to deal {damage} damage.",
            choice=ObjectChoice(
                field_name="target_creature_ref",
                legal_refs=creatures,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(creatures)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": THUNDER_SALVO_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "damage": damage,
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
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        target_ref = _extract_single_value(response, "target_creature_ref")
        legal = set(legal_battlefield_creatures(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal Thunder Salvo target: {target_ref}")
        damage = compute_thunder_salvo_damage(
            host_or_query,
            controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
        )
        return SemanticChoiceCompletion(
            intents=(
                ThunderSalvoIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_creature_ref=target_ref,
                    damage=damage,
                ),
            )
        )


@dataclass(frozen=True)
class AuditoreAmbushModeChoiceHandler:
    handler_id: str = AUDITORE_AMBUSH_MODE_HANDLER_ID
    operation: str = AUDITORE_AMBUSH_OP
    capability: str = AUDITORE_AMBUSH_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 608.2c", "CR 700.2")
    capability_dependencies: tuple[str, ...] = (AUDITORE_AMBUSH_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        modes = legal_auditore_modes(host_or_query)
        if not modes:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_modes"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{AUDITORE_AMBUSH_NAME}: Choose one or both modes.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=modes,
            ),
            public_context=FrozenMap(
                {
                    "card_name": AUDITORE_AMBUSH_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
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
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        mode = _extract_single_value(response, "mode")
        legal = set(legal_auditore_modes(host_or_query))
        if mode not in legal:
            raise SemanticChoiceError(f"Illegal Auditore Ambush mode: {mode}")
        prepend: list[FrozenMap] = []
        if mode in (AUDITORE_MODE_BOUNCE, AUDITORE_MODE_BOTH):
            prepend.append(
                FrozenMap(
                    {
                        "op": AUDITORE_AMBUSH_BOUNCE_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                    }
                )
            )
        if mode in (AUDITORE_MODE_SEARCH, AUDITORE_MODE_BOTH):
            prepend.append(
                FrozenMap(
                    {
                        "op": AUDITORE_AMBUSH_PLAYER_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                    }
                )
            )
        return SemanticChoiceCompletion(prepend_effects=tuple(prepend))


@dataclass(frozen=True)
class AuditoreAmbushBounceChoiceHandler:
    handler_id: str = AUDITORE_AMBUSH_BOUNCE_HANDLER_ID
    operation: str = AUDITORE_AMBUSH_BOUNCE_OP
    capability: str = AUDITORE_AMBUSH_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.3", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (AUDITORE_AMBUSH_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        creatures = legal_battlefield_creatures(host_or_query)
        if not creatures:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creature_target"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{AUDITORE_AMBUSH_NAME}: Choose target creature to return to its owner's hand.",
            choice=ObjectChoice(
                field_name="target_creature_ref",
                legal_refs=creatures,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(creatures)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": AUDITORE_AMBUSH_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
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
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = _extract_single_value(response, "target_creature_ref")
        legal = set(legal_battlefield_creatures(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal Auditore Ambush creature target: {target_ref}")
        return SemanticChoiceCompletion(
            intents=(
                AuditoreAmbushBounceIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_creature_ref=target_ref,
                ),
            )
        )


@dataclass(frozen=True)
class AuditoreAmbushPlayerChoiceHandler:
    handler_id: str = AUDITORE_AMBUSH_PLAYER_HANDLER_ID
    operation: str = AUDITORE_AMBUSH_PLAYER_OP
    capability: str = AUDITORE_AMBUSH_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 608.2b", "CR 701.19")
    capability_dependencies: tuple[str, ...] = (AUDITORE_AMBUSH_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        players = legal_in_game_players(host_or_query)
        if not players:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_player_target"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{AUDITORE_AMBUSH_NAME}: Choose target player to search for {EZIO_BLADE_OF_VENGEANCE_NAME}.",
            choice=ScalarChoice(
                field_name="target_player",
                legal_values=players,
            ),
            public_context=FrozenMap(
                {
                    "card_name": AUDITORE_AMBUSH_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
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
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_player = _extract_single_value(response, "target_player")
        legal = set(legal_in_game_players(host_or_query))
        if target_player not in legal:
            raise SemanticChoiceError(f"Illegal Auditore Ambush player target: {target_player}")
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap(
                    {
                        "op": AUDITORE_AMBUSH_ZONES_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "target_player": target_player,
                    }
                ),
            )
        )


@dataclass(frozen=True)
class AuditoreAmbushZonesChoiceHandler:
    handler_id: str = AUDITORE_AMBUSH_ZONES_HANDLER_ID
    operation: str = AUDITORE_AMBUSH_ZONES_OP
    capability: str = AUDITORE_AMBUSH_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.19", "CR 701.20")
    capability_dependencies: tuple[str, ...] = (AUDITORE_AMBUSH_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_player = str(effect.get("target_player") or "")
        request = SemanticChoiceRequest(
            prompt=f"{AUDITORE_AMBUSH_NAME}: {target_player}, choose zone(s) to search for {EZIO_BLADE_OF_VENGEANCE_NAME}.",
            choice=ScalarChoice(
                field_name="search_zones",
                legal_values=(AUDITORE_ZONE_LIBRARY, AUDITORE_ZONE_GRAVEYARD, AUDITORE_ZONE_BOTH),
            ),
            public_context=FrozenMap(
                {
                    "card_name": AUDITORE_AMBUSH_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_player": target_player,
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
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_player = str(effect.get("target_player") or "")
        search_zones = _extract_single_value(response, "search_zones")
        if search_zones not in (AUDITORE_ZONE_LIBRARY, AUDITORE_ZONE_GRAVEYARD, AUDITORE_ZONE_BOTH):
            raise SemanticChoiceError(f"Illegal Auditore Ambush search zones: {search_zones}")
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap(
                    {
                        "op": AUDITORE_AMBUSH_SEARCH_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "target_player": target_player,
                        "search_zones": search_zones,
                    }
                ),
            )
        )


@dataclass(frozen=True)
class AuditoreAmbushSearchChoiceHandler:
    handler_id: str = AUDITORE_AMBUSH_SEARCH_HANDLER_ID
    operation: str = AUDITORE_AMBUSH_SEARCH_OP
    capability: str = AUDITORE_AMBUSH_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.19", "CR 701.20")
    capability_dependencies: tuple[str, ...] = (AUDITORE_AMBUSH_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_player = str(effect.get("target_player") or "")
        search_zones = str(effect.get("search_zones") or AUDITORE_ZONE_BOTH)
        candidates = legal_ezio_candidates(host_or_query, target_player, search_zones)
        request = SemanticChoiceRequest(
            prompt=f"{AUDITORE_AMBUSH_NAME}: {target_player}, choose a card named {EZIO_BLADE_OF_VENGEANCE_NAME} (or decline).",
            choice=ScalarChoice(
                field_name="selected_card_ref",
                legal_values=(AUDITORE_OPTION_DECLINE, *candidates),
            ),
            public_context=FrozenMap(
                {
                    "card_name": AUDITORE_AMBUSH_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_player": target_player,
                    "search_zones": search_zones,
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
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_player = str(effect.get("target_player") or "")
        search_zones = str(effect.get("search_zones") or AUDITORE_ZONE_BOTH)
        raw_choice = _extract_single_value(response, "selected_card_ref")
        if raw_choice == AUDITORE_OPTION_DECLINE or raw_choice == "":
            return SemanticChoiceCompletion(
                intents=(
                    AuditoreAmbushSearchIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_player=target_player,
                        search_zones=search_zones,
                        selected_card_ref="",
                    ),
                )
            )
        legal = set(legal_ezio_candidates(host_or_query, target_player, search_zones))
        if raw_choice not in legal:
            raise SemanticChoiceError(
                f"Illegal Auditore Ambush search selection: {raw_choice}"
            )
        return SemanticChoiceCompletion(
            intents=(
                AuditoreAmbushSearchIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_player=target_player,
                    search_zones=search_zones,
                    selected_card_ref=raw_choice,
                ),
            )
        )


P2_B6_22_CHOICE_HANDLERS: tuple[Any, ...] = (
    ThunderSalvoChoiceHandler(),
    AuditoreAmbushModeChoiceHandler(),
    AuditoreAmbushBounceChoiceHandler(),
    AuditoreAmbushPlayerChoiceHandler(),
    AuditoreAmbushZonesChoiceHandler(),
    AuditoreAmbushSearchChoiceHandler(),
)
