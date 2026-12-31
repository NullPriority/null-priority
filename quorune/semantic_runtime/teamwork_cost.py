"""Teamwork additional tap-cost declaration, read-adapter, and payment helpers."""
from __future__ import annotations

from typing import Any, Mapping as TypingMapping, Sequence as TypingSequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .state_access import resolve_state as shared_resolve_state_87928090
from .card_lookup import card_by_object_id_or_ref as shared_card_by_object_id_or_ref_457fd0d8


# These adapters retain declaration identity and precedence; payment remains separate.


class TeamworkReadHostAdapter:
    """Minimal read-view adapter so :meth:`TeamworkDeclaration.payment` works
    uniformly with both full engine hosts and lightweight test sinks."""

    def __init__(
        self,
        host_or_query: Any,
        *,
        effective_card_data_fn: Any,
        numeric_power_fn: Any,
        numeric_toughness_fn: Any | None = None,
    ) -> None:
        self._inner = host_or_query
        self.state = shared_resolve_state_87928090(host_or_query)
        self.card_db = getattr(host_or_query, "card_db", None)
        self._effective_card_data_fn = effective_card_data_fn
        self._numeric_power_fn = numeric_power_fn
        self._numeric_toughness_fn = numeric_toughness_fn

    def _effective_card_data(self, card: Any) -> dict[str, Any]:
        return self._effective_card_data_fn(self._inner, card)

    def _type_parts(self, type_line: str) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
        types, subtypes, supertypes = type_parts(type_line)
        return tuple(types), tuple(subtypes), tuple(supertypes)

    def _numeric_stat(self, object_id: str, stat: str) -> int:
        card = (getattr(self.state, "cards", None) or {}).get(object_id)
        if card is None:
            return 0
        if stat == "power":
            return self._numeric_power_fn(self._inner, card)
        if stat == "toughness" and self._numeric_toughness_fn is not None:
            return self._numeric_toughness_fn(self._inner, card)
        return 0


def legal_teamwork_tap_candidates(
    host_or_query: Any,
    seat: str,
    source_ref: str = "",
    *,
    is_creature_fn: Any,
    controller_fn: Any | None = None,
) -> tuple[str, ...]:
    """Return sorted refs of untapped creatures controlled by ``seat`` excluding source."""
    state = shared_resolve_state_87928090(host_or_query)
    player = (getattr(state, "players", None) or {}).get(seat)
    if player is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in player.zones.get("battlefield", ()):
        card = cards.get(oid)
        if card is None:
            continue
        if source_ref and str(getattr(card, "ref", "")) == source_ref:
            continue
        if bool(getattr(card, "tapped", False)):
            continue
        ctrl = controller_fn(card) if controller_fn is not None else getattr(card, "controller", None)
        if ctrl != seat:
            continue
        if is_creature_fn(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def build_teamwork_declaration(
    host_or_query: Any,
    seat: str,
    threshold: int,
    selected_refs: TypingSequence[str] = (),
) -> Any:
    """Construct a :class:`TeamworkDeclaration` from chosen creature refs."""
    from ..rules.activation_costs import FixedTapCostCandidate
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

    cleaned = tuple(str(r) for r in selected_refs if r)
    if not cleaned:
        return TeamworkDeclaration(threshold=threshold, declared=False, identities=())
    identities: list[FixedTapCostCandidate] = []
    for ref in cleaned:
        card = shared_card_by_object_id_or_ref_457fd0d8(host_or_query, ref)
        if card is None:
            raise ValueError(f"Unknown teamwork creature: {ref}")
        identities.append(
            FixedTapCostCandidate(
                object_id=str(card.object_id),
                object_ref=str(card.ref),
                logical_object_id=str(getattr(card, "logical_object_id", None) or card.object_id),
            )
        )
    return TeamworkDeclaration(threshold=threshold, declared=True, identities=tuple(identities))


def validate_teamwork_payment(
    host_or_query: Any,
    seat: str,
    source: Any,
    declaration: Any,
    *,
    fallback_adapter: type,
) -> tuple[Any, ...]:
    """Select the existing read host for a declared Teamwork payment."""
    if not declaration.declared:
        return ()
    adapter = (
        host_or_query
        if callable(getattr(host_or_query, "_effective_card_data", None))
        and callable(getattr(host_or_query, "_type_parts", None))
        and callable(getattr(host_or_query, "_numeric_stat", None))
        else fallback_adapter(host_or_query)
    )
    return declaration.payment(adapter, seat, source)


def extract_teamwork_context(item: Any, raw_effect: TypingMapping[str, Any], threshold: int) -> tuple[bool, tuple[str, ...], bool]:
    """Read (used_teamwork, teamwork_refs_or_ids, teamwork_already_paid) from stack item/effect."""
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

    ctx = getattr(item, "context", None) if item is not None else None
    sources: list[TypingMapping[str, Any]] = [raw_effect]
    if isinstance(ctx, TypingMapping):
        sources.append(ctx)

    used_teamwork = False
    teamwork_refs: tuple[str, ...] = ()
    already_paid = False
    for src in sources:
        decl = src.get("teamwork_declaration")
        if isinstance(decl, TeamworkDeclaration):
            if decl.threshold != threshold:
                raise SemanticNodeError(
                    f"TeamworkDeclaration threshold mismatch: expected {threshold}, got {decl.threshold}"
                )
            used_teamwork = decl.declared
            teamwork_refs = tuple(row.object_id for row in decl.identities)
            already_paid = bool(src.get("teamwork_already_paid", False))
            return used_teamwork, teamwork_refs, already_paid
        if "used_teamwork" in src:
            used_teamwork = bool(src["used_teamwork"])
        if "teamwork_refs" in src and src["teamwork_refs"]:
            teamwork_refs = tuple(str(r) for r in src["teamwork_refs"] if r)
        if "teamwork_already_paid" in src:
            already_paid = bool(src["teamwork_already_paid"])
    return used_teamwork, teamwork_refs, already_paid


def build_teamwork_declaration_explicit(
    host_or_query: Any,
    selected_refs: TypingSequence[str],
    *,
    threshold: int,
    declared: bool | None = None,
    reject_duplicates: bool = False,
    error_cls: type[Exception] = ValueError,
    error_message: str = "Unknown teamwork creature: {ref}",
    duplicate_message: str = "Duplicate teamwork creature ref: {ref}",
    skip_empty: bool = False,
) -> Any:
    """Resolve creature refs into a :class:`TeamworkDeclaration` with explicit error/duplicate policy."""
    refs = tuple(str(r) for r in selected_refs if r) if skip_empty else tuple(selected_refs)
    is_declared = bool(refs) if declared is None else declared
    from ..rules.activation_costs import FixedTapCostCandidate
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

    if not is_declared:
        return TeamworkDeclaration(threshold=threshold, declared=False, identities=())
    resolved: list[Any] = []
    seen_ids: set[str] = set()
    for ref in refs:
        card = shared_card_by_object_id_or_ref_457fd0d8(host_or_query, str(ref))
        if card is None:
            raise error_cls(error_message.format(ref=ref))
        if reject_duplicates:
            oid = str(getattr(card, "object_id", "") or "")
            if oid in seen_ids:
                raise error_cls(duplicate_message.format(ref=ref))
            seen_ids.add(oid)
        resolved.append(card)
    identities = tuple(
        FixedTapCostCandidate(
            object_id=str(getattr(card, "object_id", "") or ""),
            object_ref=str(getattr(card, "ref", "") or ""),
            logical_object_id=str(getattr(card, "logical_object_id", "") or getattr(card, "object_id", "") or ""),
        )
        for card in resolved
    )
    return TeamworkDeclaration(threshold=threshold, declared=True, identities=identities)
