"""Shared session, card-instance, lookup, and registration helpers for tests."""

from __future__ import annotations

from typing import Any, Callable


def make_default_test_session(
    case: Any,
    *,
    make_session_fn: Callable[..., Any],
    players: Any,
    seed: int,
    auto_pass_empty: bool | None = None,
    keep_all_fn: Callable[[Any], Any] | None = None,
) -> Any:
    """Build a test session using ``case.db``, ``case.mishra``, and ``case.zimone``.

    When ``auto_pass_empty`` is provided, it is forwarded explicitly to
    ``make_session_fn``. When ``keep_all_fn`` is provided, it is called and the
    engine's current permissions and pending decision are cleared.
    """
    kwargs: dict[str, Any] = {"players": players, "seed": seed}
    if auto_pass_empty is not None:
        kwargs["auto_pass_empty"] = auto_pass_empty
    session = make_session_fn(case.db, case.mishra, case.zimone, **kwargs)
    if keep_all_fn is not None:
        keep_all_fn(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
    return session


def make_battlefield_card_instance(
    engine: Any,
    record: Any,
    seat: str,
    ref: str,
    *,
    card_cls: type[Any],
) -> Any:
    """Construct a battlefield fixture ``CardInstance`` visible to all seats."""
    return card_cls(
        object_id=f"fixture:{ref}",
        ref=ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone="battlefield",
        zone_timestamp=engine.state.event_sequence + 1,
        known_to=list(engine.seats),
        revealed_to=list(engine.seats),
    )


def find_owned_printed_card(engine: Any, owner: str, name: str) -> Any:
    """Return the first card owned by ``owner`` with printed name ``name``."""
    return next(
        card
        for card in engine.state.cards.values()
        if card.owner == owner and card.printed_name == name
    )


def register_fixture_card(
    case: Any,
    engine: Any,
    *names: str,
    register_fn: Callable[..., Any],
) -> None:
    """Register provisional generated programs for ``names`` on ``engine``."""
    register_fn(
        case.db,
        engine.semantics,
        tuple(case.db.lookup(name) for name in names),
        trust_level="provisional",
        capability_registry=case.capabilities,
        capability_profile=engine.state.config.review_profile,
        promote_exact_runtime_handlers=True,
        promote_exact_trigger_programs=True,
        promote_exact_effect_programs=True,
        promote_exact_capability_declarations=True,
    )


def place_source_on_battlefield(
    engine: Any,
    source: Any,
    seat: str = "A",
    *,
    power: Any,
    toughness: Any,
) -> Any:
    """Place ``source`` on ``seat``'s battlefield and create a Station Worker token."""
    engine.state.cards[source.object_id] = source
    engine.state.players[seat].zones["battlefield"].append(source.object_id)
    worker_ref = engine.create_token(
        seat,
        name="Station Worker",
        characteristics={
            "type_line": "Token Creature \u2014 Construct",
            "power": str(power),
            "toughness": str(toughness),
        },
    )[0]
    return engine._resolve_object(seat, worker_ref, zones={"battlefield"})
