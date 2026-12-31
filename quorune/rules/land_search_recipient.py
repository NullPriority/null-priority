"""Neutral runtime and capability owner for optional land-subtype search to a target player.

CR 101.2, 115.1, 205.3i, 400.2, 603.5, 608.2b, 608.2c, 611.2, 701.23a, 701.23b, 701.24:
"When this creature enters, you may search your library for a <land_subtype> card,
put it onto the battlefield tapped under target player's control, then shuffle."
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..library_search_selectors import SEARCH_LAND_SUBTYPES
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import contains_nested_key


FIELD = "land_search_recipient_version"
VERSION = 1
SPEC_FIELD = "land_search_recipient"
OPERATION = "land_search_recipient"
CAPABILITY = "library.search.land_subtype_to_target_player_tapped"
MECHANIC = "land-subtype-search-to-target-player-tapped"
TEMPLATE = "optional-land-subtype-search-target-player-tapped-v1"

DEPENDENCIES = (
    CAPABILITY,
    "library.shuffle.fixed_controller",
    "continuous.control.fixed_resolution",
    "target.revalidate_resolution",
    "zone.change.destination_replacement",
    "effect.choice.optional_fixed",
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset(
    {"controller", "target_player", "land_subtype", "optional", "tapped"}
)
_PUBLIC_ZONES = frozenset({"battlefield", "graveyard", "exile", "command"})
_EXPECTED_PLAYER_TARGET_SCHEMA = FrozenMap(
    {
        "zones": ["player"],
        "categories": ["player"],
        "player_relation": "any",
        "count": 1,
    }
)


@dataclass(frozen=True, slots=True)
class LandSearchRecipientSpec:
    """Closed specification for searching for a land subtype and putting it onto the
    battlefield tapped under a target player's control."""

    controller: str = "$controller"
    target_player: str = "$target.0"
    land_subtype: str = "forest"
    optional: bool = True
    tapped: bool = True

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("Land-search-recipient controller must be a nonempty string")
        if type(self.target_player) is not str or not self.target_player.strip():
            raise ValueError("Land-search-recipient target_player must be a nonempty string")
        if (
            type(self.land_subtype) is not str
            or not self.land_subtype
            or self.land_subtype != self.land_subtype.casefold()
            or self.land_subtype not in SEARCH_LAND_SUBTYPES
        ):
            raise ValueError(
                f"Unsupported land subtype for land-search-recipient: {self.land_subtype!r}"
            )
        if type(self.optional) is not bool:
            raise ValueError("Land-search-recipient optional flag must be a boolean")
        if type(self.tapped) is not bool or self.tapped is not True:
            raise ValueError("Land-search-recipient requires tapped=True")

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "target_player": self.target_player,
            "land_subtype": self.land_subtype,
            "optional": self.optional,
            "tapped": self.tapped,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> LandSearchRecipientSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Land-search-recipient spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Land-search-recipient spec has invalid keys")
        return cls(
            controller=data["controller"],
            target_player=data["target_player"],
            land_subtype=data["land_subtype"],
            optional=data["optional"],
            tapped=data["tapped"],
        )


@dataclass(frozen=True, slots=True)
class LandSearchRecipientResult:
    """Committed outcome of resolving one land-search-recipient instruction."""

    accepted: bool
    fizzled: bool
    prohibited: bool
    searched: bool
    shuffled: bool
    target_player: str
    found_ref: str | None
    object_id: str | None
    logical_object_id: str | None
    destination: str | None
    controller: str | None
    tapped: bool | None
    fail_to_find: bool


def land_search_recipient_effect(
    *,
    controller: str = "$controller",
    target_player: str = "$target.0",
    land_subtype: str = "forest",
    optional: bool = True,
    tapped: bool = True,
) -> dict[str, Any]:
    """Build the closed effect dict for a land-search-recipient instruction."""
    spec = LandSearchRecipientSpec(
        controller=controller,
        target_player=target_player,
        land_subtype=land_subtype,
        optional=optional,
        tapped=tapped,
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def parse_land_search_recipient_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
    expected_target_player: str | None = None,
) -> LandSearchRecipientSpec:
    """Validate and decode one closed land-search-recipient effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("Land-search-recipient effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("Land-search-recipient effect has an invalid shape or version")
    spec = LandSearchRecipientSpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError(
            "Land-search-recipient effect controller does not match expected controller"
        )
    if expected_target_player is not None and spec.target_player != expected_target_player:
        raise ValueError(
            "Land-search-recipient effect target_player does not match expected target role"
        )
    return spec


def _is_expected_player_target_schema(target_schema: Any) -> bool:
    if not isinstance(target_schema, Mapping):
        return False
    count = target_schema.get("count")
    if type(count) is not int or count != 1:
        return False
    try:
        return FrozenMap(thaw_value(target_schema)) == _EXPECTED_PLAYER_TARGET_SCHEMA
    except (TypeError, ValueError):
        return False


def land_search_recipient_node_capabilities(
    effects: Any,
    target_schema: Any,
) -> tuple[str, ...]:
    """Return required capabilities when effects/target_schema match this owner exactly."""
    if (
        not _is_expected_player_target_schema(target_schema)
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
    ):
        return ()
    try:
        parse_land_search_recipient_effect(
            effects[0],
            expected_controller="$controller",
            expected_target_player="$target.0",
        )
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def _program_shape_valid(program: Any) -> bool:
    if (
        getattr(program, "cost_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "handlers", ())
    ):
        return False
    event = getattr(program, "event", None)
    active_zone = getattr(program, "active_zone", None)
    return event == "permanent.enter.self" and active_zone == "battlefield"


def land_search_recipient_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching program."""
    deps = getattr(program, "capability_dependencies", ()) or ()
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    if CAPABILITY not in deps and not contains_nested_key((effects, handlers), FIELD):
        return ()
    required = land_search_recipient_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
    )
    if not required or not _program_shape_valid(program):
        raise ValueError(
            "Land-search-recipient requires its exact targeted battlefield self-entry trigger program"
        )
    return required


def target_player_is_legal_recipient(
    host: Any,
    *,
    actor: str,
    recipient: str,
    source_ref: str | None = None,
    stack_item: Any | None = None,
) -> bool:
    """Revalidate that ``recipient`` is still in the game and legally targetable by ``actor``.

    Handles:
    - Player who left the game / was eliminated (no longer in ``active_seats``).
    - Player shroud (blocks everyone including self).
    - Player hexproof / hexproof from color / turn-scoped hexproof / protection
      via canonical ``target_protection_verdict_for_row``.
    """
    from ..model import StackItem
    from ..target_protection import TargetProtectionVerdict
    from ..target_protection_engine_adapter import target_protection_verdict_for_row
    from ..target_source import stack_targeting_source

    if type(recipient) is not str or not recipient:
        return False
    if recipient not in host.active_seats:
        return False
    players = getattr(getattr(host, "state", None), "players", None) or {}
    player = players.get(recipient)
    if player is None:
        return False
    if (
        getattr(player, "in_game", True) is False
        or bool(getattr(player, "has_lost", False))
        or bool(getattr(player, "eliminated", False))
    ):
        return False
    stats = getattr(player, "stats", None) or {}
    if bool(stats.get("shroud")) or bool(getattr(player, "shroud", False)):
        return False
    if recipient != actor and (
        bool(stats.get("hexproof")) or bool(getattr(player, "hexproof", False))
    ):
        return False

    acting_source = None
    effective_source_ref = source_ref
    if isinstance(stack_item, StackItem):
        acting_source = stack_targeting_source(host, stack_item)
        if effective_source_ref is None:
            effective_source_ref = stack_item.ref

    verdict = target_protection_verdict_for_row(
        host,
        acting_controller=actor,
        row={
            "category": "player",
            "ref": recipient,
            "zone": "player",
            "controller": recipient,
        },
        source_ref=effective_source_ref,
        acting_source=acting_source,
    )
    return verdict is TargetProtectionVerdict.ALLOWED


def _card_has_land_subtype(host: Any, card: Any, land_subtype: str) -> bool:
    """CR 205.3i: match land subtype strictly (includes nonbasic duals/snow/land creatures),
    never by printed card name or basic supertype."""
    data = host._effective_card_data(card)
    if not isinstance(data, Mapping):
        return False
    card_types, subtypes, _ = host._type_parts(str(data.get("type_line") or ""))
    return (
        "land" in {str(item).casefold() for item in card_types}
        and land_subtype in {str(item).casefold() for item in subtypes}
    )


def eligible_land_search_cards(
    host: Any,
    *,
    actor: str,
    land_subtype: str,
) -> tuple[Any, ...]:
    """Return matching cards within ``actor``'s currently searchable library window.

    Respects static/resolution search prohibitions and top-N restrictions through
    ``library_search_object_ids``.
    """
    from .library_search_rules import library_search_object_ids

    if land_subtype not in SEARCH_LAND_SUBTYPES:
        raise ValueError(f"Unsupported land subtype: {land_subtype!r}")
    object_ids = library_search_object_ids(host, actor, "library", searching_player=actor)
    candidates: list[Any] = []
    for object_id in object_ids:
        card = host.state.cards.get(object_id)
        if card is None or card.zone != "library" or card.owner != actor:
            continue
        if _card_has_land_subtype(host, card, land_subtype):
            candidates.append(card)
    candidates.sort(key=lambda entry: (entry.ref, entry.object_id))
    return tuple(candidates)


def _resolve_target_player(
    spec: LandSearchRecipientSpec,
    *,
    target_player: str | None,
    stack_item: Any | None,
) -> str:
    if target_player is not None:
        if type(target_player) is not str or not target_player:
            raise ValueError("Target player must be a nonempty seat string")
        return target_player
    if spec.target_player == "$target.0" and stack_item is not None:
        targets = tuple(getattr(stack_item, "targets", ()) or ())
        if targets and type(targets[0]) is str and targets[0]:
            return targets[0]
    if spec.target_player != "$target.0" and not spec.target_player.startswith("$"):
        return spec.target_player
    raise ValueError("Land-search-recipient requires a bound target player")


def _log_search_outcome(
    host: Any,
    *,
    actor: str,
    recipient: str,
    source_ref: str,
    moved_card: Any | None,
) -> None:
    """Publish public count/destination facts without leaking hidden library contents."""
    moved = (moved_card,) if moved_card is not None else ()
    public_cards = tuple(
        card
        for card in moved
        if card.zone in _PUBLIC_ZONES and not getattr(card, "face_down", False)
    )
    public_details: dict[str, Any] = {
        "source": source_ref,
        "destination": "battlefield",
        "controller": recipient,
        "count": len(public_cards),
        "revealed": False,
        "objects": [card.ref for card in public_cards],
    }
    if len(public_cards) == 1:
        public_details["object"] = public_cards[0].ref

    private_details: dict[str, Any] = {
        **public_details,
        "count": len(moved),
        "objects": [card.ref for card in moved],
    }
    host._log(
        actor,
        "library.search",
        f"{actor} searched library and found {len(public_cards)} card(s).",
        public_details,
        importance=2,
        changed_objects=[card.object_id for card in public_cards],
        changed_players=sorted({actor, recipient}),
    )
    host._log(
        actor,
        "library.search.private",
        f"{actor} selected {len(moved)} private search object(s).",
        private_details,
        visibility=[actor, "analyst"],
        importance=0,
        changed_objects=[card.object_id for card in moved],
        changed_players=[actor],
    )


def _no_search_result(
    target_player: str,
    *,
    accepted: bool,
    fizzled: bool = False,
    prohibited: bool = False,
) -> LandSearchRecipientResult:
    """Build a result for a search that did not look through or shuffle the library."""
    return LandSearchRecipientResult(
        accepted=accepted,
        fizzled=fizzled,
        prohibited=prohibited,
        searched=False,
        shuffled=False,
        target_player=target_player,
        found_ref=None,
        object_id=None,
        logical_object_id=None,
        destination=None,
        controller=None,
        tapped=None,
        fail_to_find=False,
    )


def _validate_land_search_recipient_inputs(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    target_player: str | None,
    accept: bool,
    selected_ref: str | None,
    stack_item: Any | None,
) -> tuple[LandSearchRecipientSpec, str]:
    """Validate actor, effect spec, flags, and target player before any mutation."""
    from ..errors import GameRuleError

    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Land-search-recipient requires an active acting player")
    try:
        spec = parse_land_search_recipient_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    resolved_controller = actor if spec.controller == "$controller" else spec.controller
    if resolved_controller != actor:
        raise GameRuleError("Only the controlling player may resolve land-search-recipient")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving ability")
    if type(accept) is not bool:
        raise GameRuleError("Land-search-recipient accept flag must be a boolean")
    if not accept and selected_ref is not None:
        raise GameRuleError("Cannot select a card when declining the search")

    try:
        recipient = _resolve_target_player(
            spec,
            target_player=target_player,
            stack_item=stack_item,
        )
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    return spec, recipient


def _select_land_search_card(
    host: Any,
    *,
    actor: str,
    land_subtype: str,
    selected_ref: str | None,
) -> Any | None:
    """Validate and return the chosen library card before mutating state."""
    from ..errors import GameRuleError

    if selected_ref is None:
        return None
    if type(selected_ref) is not str or not selected_ref:
        raise GameRuleError("Selected card reference must be a nonempty string")
    candidates = eligible_land_search_cards(
        host,
        actor=actor,
        land_subtype=land_subtype,
    )
    chosen = {card.ref: card for card in candidates}.get(selected_ref)
    if chosen is None:
        raise GameRuleError(
            f"Selected card is not an eligible {land_subtype} land card in your library"
        )
    return chosen


def resolve_land_search_recipient(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    target_player: str | None = None,
    accept: bool = True,
    selected_ref: str | None = None,
    source_card: Any | None = None,
    source_ref: str | None = None,
    reason: str = OPERATION,
    replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
    stack_item: Any | None = None,
) -> LandSearchRecipientResult:
    """Resolve one optional/mandatory land-subtype search onto the battlefield tapped
    under a target player's control, then shuffle the searcher's library.

    Fails closed before mutation on invalid inputs/selections, fizzles cleanly if the
    target player is illegal (CR 608.2b), leaves the library untouched on decline or
    search prohibition, supports fail-to-find (CR 701.23b), and keeps library contents
    private to ``[actor, "analyst"]``.
    """
    from ..errors import GameRuleError
    from ..zone_transitions import ZoneTransitionOwner
    from .library_search_rules import library_search_constraint
    from .opponent_library_search import own_library_search_scope

    spec, recipient = _validate_land_search_recipient_inputs(
        host,
        effect,
        actor=actor,
        target_player=target_player,
        accept=accept,
        selected_ref=selected_ref,
        stack_item=stack_item,
    )
    effective_source_ref = (
        source_ref
        if source_ref is not None
        else (
            getattr(stack_item, "ref", None)
            if stack_item is not None
            else getattr(source_card, "ref", None)
        )
    ) or OPERATION

    # CR 608.2b: revalidate target player before any choice/search/shuffle occurs.
    if not target_player_is_legal_recipient(
        host,
        actor=actor,
        recipient=recipient,
        source_ref=effective_source_ref,
        stack_item=stack_item,
    ):
        return _no_search_result(recipient, accepted=False, fizzled=True)

    # CR 603.5: declining an optional search leaves the library untouched and unshuffled.
    if not accept:
        if not spec.optional:
            raise GameRuleError("Mandatory land-search-recipient cannot be declined")
        return _no_search_result(recipient, accepted=False)

    # CR 101.2 / 701.23: prohibited searches do nothing and do not shuffle.
    if library_search_constraint(host, actor, library_owner=actor).prohibited:
        return _no_search_result(recipient, accepted=True, prohibited=True)

    chosen = _select_land_search_card(
        host,
        actor=actor,
        land_subtype=spec.land_subtype,
        selected_ref=selected_ref,
    )

    owner = ZoneTransitionOwner(host)
    moved_card = None
    with own_library_search_scope(host, searcher=actor, owner=actor):
        if chosen is not None:
            moved_card = owner.move_card(
                chosen.object_id,
                "battlefield",
                controller=recipient,
                putting_player=actor,
                tapped=spec.tapped,
                reason=reason,
                log=False,
                replacement_selections=replacement_selections,
            )
        _log_search_outcome(
            host,
            actor=actor,
            recipient=recipient,
            source_ref=effective_source_ref,
            moved_card=moved_card,
        )
        owner.shuffle_library(actor, reason=f"{reason} resolved")

    return LandSearchRecipientResult(
        accepted=True,
        fizzled=False,
        prohibited=False,
        searched=True,
        shuffled=True,
        target_player=recipient,
        found_ref=moved_card.ref if moved_card is not None else None,
        object_id=moved_card.object_id if moved_card is not None else None,
        logical_object_id=moved_card.logical_object_id if moved_card is not None else None,
        destination=moved_card.zone if moved_card is not None else None,
        controller=moved_card.controller if moved_card is not None else None,
        tapped=moved_card.tapped if moved_card is not None else None,
        fail_to_find=moved_card is None,
    )


def _target_player_from_context(context: Any) -> str | None:
    targets = tuple(getattr(context, "targets", ()) or ())
    if targets and type(targets[0]) is str and targets[0]:
        return targets[0]
    stack_item = getattr(context, "stack_item", None)
    if stack_item is not None:
        item_targets = tuple(getattr(stack_item, "targets", ()) or ())
        if item_targets and type(item_targets[0]) is str and item_targets[0]:
            return item_targets[0]
    return None


def prepare_land_search_recipient(effect: Mapping[str, Any], context: Any) -> Any:
    """Prepare the private search-or-decline choice without exposing library contents publicly."""
    from ..semantic_choices.model import (
        ObjectChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )

    try:
        spec = parse_land_search_recipient_effect(
            effect,
            expected_controller="$controller",
            expected_target_player="$target.0",
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc

    recipient = _target_player_from_context(context)
    if not recipient:
        raise SemanticChoiceError("Land-search-recipient requires a bound target player")

    host = getattr(context.query, "host", None)
    if host is not None:
        stack_item = getattr(context, "stack_item", None)
        if not target_player_is_legal_recipient(
            host,
            actor=context.actor,
            recipient=recipient,
            source_ref=getattr(context, "stack_ref", None),
            stack_item=stack_item,
        ):
            return automatic_preparation(
                continuation_effect=FrozenMap(dict(effect)),
                reason="target player is no longer legal",
            )
        from .library_search_rules import library_search_constraint

        if library_search_constraint(host, context.actor, library_owner=context.actor).prohibited:
            return automatic_preparation(
                continuation_effect=FrozenMap(dict(effect)),
                reason="library search is prohibited",
            )
        candidates = eligible_land_search_cards(
            host,
            actor=context.actor,
            land_subtype=spec.land_subtype,
        )
        candidate_refs = tuple(card.ref for card in candidates)
    else:
        rows = context.query.objects(zones=("library",), owner=context.actor)
        candidate_refs = tuple(
            sorted(
                row.ref
                for row in rows
                if "land" in {str(t).casefold() for t in row.types}
                and spec.land_subtype in {str(s).casefold() for s in row.subtypes}
            )
        )

    # Privacy: public_context NEVER contains library refs, names, or counts.
    article = "an" if spec.land_subtype == "island" else "a"
    return requested_preparation(
        prompt=(
            f"Search your library for {article} {spec.land_subtype.capitalize()} card to put onto "
            f"the battlefield tapped under {recipient}'s control."
        ),
        choice=ObjectChoice(
            field_name="objects",
            legal_refs=candidate_refs,
            zones=("library",),
            minimum=0,
            maximum=1 if candidate_refs else 0,
            optional=spec.optional,
            visibility="actor_private",
            owner_relation="actor",
            controller_relation="any",
            schema_extras=FrozenMap({"allow_decline": spec.optional}),
        ),
        public_context=FrozenMap(
            {
                "stack": context.stack_ref,
                "operation": effect["op"],
                "target_player": recipient,
            }
        ),
        continuation_effect=FrozenMap(
            {
                **dict(effect),
                "_choice_actor": context.actor,
                "_stack_label": context.stack_label,
                "_target_player": recipient,
                "_candidate_refs": candidate_refs,
                "_source_ref": getattr(context, "stack_ref", None),
            }
        ),
    )


def complete_land_search_recipient(
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate the actor's private choice and emit the atomic domain resolution intent."""
    from ..semantic_choices.model import (
        SemanticChoiceCompletion,
        SemanticChoiceError,
        intent_completion,
    )
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    effect = continuation.effect
    expected_keys = {
        "op",
        FIELD,
        SPEC_FIELD,
        "_choice_actor",
        "_stack_label",
        "_target_player",
        "_candidate_refs",
        "_source_ref",
    }
    if set(effect) != expected_keys:
        raise SemanticChoiceError("Land-search-recipient continuation is malformed")

    actor = effect["_choice_actor"]
    if actor not in query.active_seats:
        raise SemanticChoiceError("Land-search-recipient actor is no longer active")

    spec = parse_land_search_recipient_effect(
        {"op": effect["op"], FIELD: effect[FIELD], SPEC_FIELD: effect[SPEC_FIELD]},
        expected_controller="$controller",
        expected_target_player="$target.0",
    )
    recipient = effect["_target_player"]
    legal = set(thaw_value(effect["_candidate_refs"]))

    selected = response.get("objects", ())
    if not isinstance(selected, (list, tuple)) or len(selected) > 1:
        raise SemanticChoiceError("Land-search-recipient selection is outside its sealed bounds")
    if any(type(ref) is not str or ref not in legal for ref in selected):
        raise SemanticChoiceError("Land-search-recipient selection is not an eligible candidate")

    raw_accept = response.get("accept")
    if raw_accept is None:
        accept = bool(selected) or not spec.optional
    elif type(raw_accept) is bool:
        accept = raw_accept
    else:
        raise SemanticChoiceError("Land-search-recipient accept flag must be a boolean")

    if not accept:
        if selected:
            raise SemanticChoiceError("Cannot select a card when declining the search")
        if not spec.optional:
            raise SemanticChoiceError("Mandatory land-search-recipient cannot be declined")
        return SemanticChoiceCompletion()

    domain_effect = {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: thaw_value(effect[SPEC_FIELD]),
        "target_player": recipient,
        "accept": True,
        "selected_ref": selected[0] if selected else None,
        "source_ref": effect["_source_ref"],
    }
    return intent_completion(
        intent=DomainEffectIntent(
            actor=actor,
            operation=OPERATION,
            effect=domain_effect,
            reason=effect["_stack_label"],
        ),
    )


__all__ = [
    "CAPABILITY",
    "DEPENDENCIES",
    "FIELD",
    "LandSearchRecipientResult",
    "LandSearchRecipientSpec",
    "MECHANIC",
    "OPERATION",
    "SPEC_FIELD",
    "TEMPLATE",
    "VERSION",
    "complete_land_search_recipient",
    "eligible_land_search_cards",
    "land_search_recipient_effect",
    "land_search_recipient_node_capabilities",
    "land_search_recipient_runtime_dependencies",
    "parse_land_search_recipient_effect",
    "prepare_land_search_recipient",
    "resolve_land_search_recipient",
    "target_player_is_legal_recipient",
]
