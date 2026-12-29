from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import Any, Protocol

from .team import TeamLedger
from .keyword_abilities import normalized_characteristic_keywords
from .semantic_runtime.player_target_protection import (
    current_player_protection_characteristics, current_player_target_keywords,
)
from .model import CardInstance, GameState
from .protection import (
    ProtectionQueryHost,
    ProtectionSource,
    ProtectionVerdict,
    protection_verdict,
    protection_verdict_for_ref,
)
from .target_protection import (
    TargetProtectionSnapshot,
    TargetProtectionVerdict,
    target_protection_verdict,
)


class TargetProtectionEngineQuery(ProtectionQueryHost, Protocol):
    """Narrow read-only compatibility port for authoritative target rows."""

    state: GameState
    semantics: Any
    active_seats: tuple[str, ...]

    def _effective_ability_fragments(self, card: CardInstance) -> tuple[Any, ...]: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...

    def _source_colors_for_ref(
        self, source_ref: str | None
    ) -> set[str]: ...


def target_protection_verdict_for_row(
    host: TargetProtectionEngineQuery,
    *,
    acting_controller: str,
    row: Mapping[str, Any],
    source_ref: str | None,
    acting_source=None,
    prohibitions=None,
) -> TargetProtectionVerdict:
    """Materialize one immutable target-protection snapshot from a public row."""

    from .target_restrictions import current_target_prohibition
    if current_target_prohibition(host,row=row,acting_controller=acting_controller,acting_source=acting_source,prohibitions=prohibitions):
        return TargetProtectionVerdict.SOURCE_PROHIBITION

    category = str(row.get("category") or "")
    card = row.get("card")
    target_is_player = category == "player"
    if not target_is_player and not (
        row.get("zone") == "battlefield" and isinstance(card, CardInstance)
    ):
        return TargetProtectionVerdict.ALLOWED

    protected_controller = (
        str(row.get("ref") or "")
        if target_is_player
        else str(row.get("controller") or "")
    )
    player = host.state.players.get(protected_controller)
    characteristics = (
        host._effective_card_data(card)
        if isinstance(card, CardInstance)
        else current_player_protection_characteristics(host, protected_controller)
    )
    bound_source = getattr(acting_source, "protection_source", None)
    if (getattr(acting_source, "kind", None) == "ability"
            and characteristics.get("ability_fragments")):
        # Protection from a player tests both the ability and its source.
        # Prefer the pinned incarnation when bound facts are available.
        controller = acting_source.source_controller
        if bound_source is None and controller is not None:
            from .protection import source_characteristics_for_ref

            data = source_characteristics_for_ref(host, source_ref)
            if data is not None:
                bound_source = ProtectionSource.from_characteristics(data)
        if bound_source is not None:
            bound_source = replace(bound_source, source_controller=controller)
    verdict = ProtectionVerdict.ALLOWED
    if not target_is_player or characteristics["ability_fragments"]:
        verdict = (
            protection_verdict(characteristics, bound_source, source_player=acting_controller)
            if bound_source is not None
            else protection_verdict_for_ref(host, characteristics, source_ref, source_player=acting_controller)
        )
    if target_is_player and verdict is not ProtectionVerdict.BLOCKED and player is not None:
        from .rules.extra_turn_player_protection import (
            PROTECTION_FROM_PLAYERS_UNTIL_NEXT_TURN_KEY,
            protection_from_player_verdict_for_player,
        )

        if PROTECTION_FROM_PLAYERS_UNTIL_NEXT_TURN_KEY in (getattr(player, "stats", None) or {}):
            player_source = bound_source
            if player_source is None and source_ref is not None:
                from .protection import source_characteristics_for_ref

                data = source_characteristics_for_ref(host, source_ref)
                if data is not None:
                    player_source = ProtectionSource.from_characteristics(data)
            controller = getattr(acting_source, "source_controller", None)
            if (
                player_source is not None
                and getattr(acting_source, "kind", None) == "ability"
                and controller is not None
                and player_source.source_controller != controller
            ):
                player_source = replace(player_source, source_controller=controller)
            extra_verdict = protection_from_player_verdict_for_player(
                host, protected_controller, player_source, source_player=acting_controller
            )
            if extra_verdict is ProtectionVerdict.BLOCKED or (
                extra_verdict is ProtectionVerdict.UNRESOLVED
                and verdict is ProtectionVerdict.ALLOWED
            ):
                verdict = extra_verdict
    snapshot = TargetProtectionSnapshot(
        acting_controller=acting_controller,
        protected_controller=protected_controller,
        target_is_player=target_is_player,
        acting_is_opponent=TeamLedger.read(host.state).are_opponents(
            acting_controller, protected_controller
        ),
        source_qualities=acting_source,
        target_keywords=(current_player_target_keywords(host,protected_controller) if target_is_player else normalized_characteristic_keywords(characteristics)),
        source_colors=(bound_source.colors if bound_source is not None else frozenset(host._source_colors_for_ref(source_ref))),
        controller_hexproof_colors=frozenset(
            str(value).strip().upper()
            for value in (
                player.stats.get("hexproof_from_colors_until_end", ())
                if player is not None
                else ()
            )
        ),
        # Preserve the public reason priority for protection from everything.
        player_protection_from_everything=bool(
            target_is_player and verdict is ProtectionVerdict.BLOCKED
            and player is not None and player.stats.get("protection_from_everything_until_next_turn")
        ),
        protection_verdict=verdict,
    )
    return target_protection_verdict(snapshot)


def player_protection_allows_attachment(
    host: TargetProtectionEngineQuery,
    seat: str,
    *, aura: CardInstance, controller: str, source_data: Mapping[str, Any] | None = None,
) -> bool:
    """Apply represented player Protection to live attachment legality."""

    player = host.state.players.get(seat)
    if player is None:
        return False
    from .rules.extra_turn_player_protection import (
        PROTECTION_FROM_PLAYERS_UNTIL_NEXT_TURN_KEY,
        protection_from_player_verdict_for_player,
    )

    has_extra = PROTECTION_FROM_PLAYERS_UNTIL_NEXT_TURN_KEY in (getattr(player, "stats", None) or {})
    characteristics = current_player_protection_characteristics(host, seat)
    if not characteristics["ability_fragments"] and not has_extra:
        return True
    source = ProtectionSource.from_characteristics(
        host._effective_card_data(aura) if source_data is None else source_data
    )
    if (
        characteristics["ability_fragments"]
        and protection_verdict(characteristics, source, source_player=controller)
        is not ProtectionVerdict.ALLOWED
    ):
        return False
    if has_extra:
        return (
            protection_from_player_verdict_for_player(
                host, seat, source, source_player=controller
            )
            is ProtectionVerdict.ALLOWED
        )
    return True


__all__ = [
    "TargetProtectionEngineQuery",
    "player_protection_allows_attachment",
    "target_protection_verdict_for_row",
]
