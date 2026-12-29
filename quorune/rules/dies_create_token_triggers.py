"""Neutral owner for dies-triggers that create tokens with follow-up Aura entry or upkeep return-named.

Covers two closed, card-name-agnostic triggered-ability shapes:

1. ``MULTI_TOKEN_AURA_TEMPLATE`` (CR 111.1, 303.4f, 603.6c, 614.1a):
   "When this creature dies, create <2-or-3-fixed-tokens>. For each of those tokens,
   you may put an Aura card from your hand and/or graveyard onto the battlefield
   attached to it."
   - Multiplicity-safe: iterates over every actually created token (including
     tokens added by replacement effects such as Doubling Season).
   - Non-targeting Aura entry: ignores hexproof/shroud, enforces enchant restriction
     and protection; an Aura that cannot legally attach does not enter the
     battlefield and remains in its previous zone.

2. ``TOKEN_UPKEEP_RETURN_NAMED_TEMPLATE`` (CR 111.1, 201.4b, 603.3d, 608.2b, 702.10):
   "When this creature dies, create a <p>/<t> <colors> <subtypes> creature token with
   \"At the beginning of your upkeep, sacrifice this token and return target card named
   <source_name> from your graveyard to the battlefield. It gains haste until end of turn.\""
   - Neutral self-name binding: stores ``$source.card_name`` at compile time and
     captures the dying source's effective copiable card name when the token is
     created (so copies retain the copied card's name, never a clone's printed name).
   - Upkeep target gating: if no matching card is in the controller's graveyard at
     upkeep trigger time (CR 603.3d), the trigger does not stay on the stack and
     the token is not sacrificed; if the target becomes illegal before resolution
     (CR 608.2b), the trigger fizzles and the token is not sacrificed.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
import re
from typing import Any

from ..errors import GameRuleError
from ..fixed_token_production import TYPED_TOKEN_ABILITY_CAPABILITY_ID
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import contains_nested_key


MECHANIC = "dies-create-token-triggers"
MULTI_TOKEN_AURA_MECHANIC = "dies-create-token-batch-optional-aura-attach"
TOKEN_UPKEEP_RETURN_NAMED_MECHANIC = "dies-create-token-upkeep-sac-return-named"

MULTI_TOKEN_AURA_TEMPLATE = "dies-create-token-batch-optional-aura-attach-v1"
TOKEN_UPKEEP_RETURN_NAMED_TEMPLATE = "dies-create-token-upkeep-sac-return-named-v1"

MULTI_TOKEN_AURA_OP = "dies_create_tokens_optional_aura_attach"
TOKEN_UPKEEP_RETURN_NAMED_OP = "dies_create_token_with_upkeep_return_named"
UPKEEP_SAC_RETURN_NAMED_OP = "upkeep_sacrifice_self_return_named_haste"

MULTI_TOKEN_AURA_FIELD = "dies_create_tokens_aura_attach_v1"
TOKEN_UPKEEP_RETURN_NAMED_FIELD = "dies_create_token_upkeep_return_named_v1"
UPKEEP_RETURN_NAMED_FIELD = "upkeep_sac_return_named_v1"

SCHEMA_VERSION = 1
EVENT = "creature.dies.self"
UPKEEP_EVENT = "step.begin"
ACTIVE_ZONE = "battlefield"
SOURCE_CARD_NAME_REF = "$source.card_name"
SOURCE_CARD_NAME_CONTEXT_FIELD = "dies_create_token_source_card_name"
SEARCH_ZONES = ("hand", "graveyard")
UPKEEP_CONDITION = {"phase": "beginning", "step": "upkeep", "active_player": "$source.controller"}

# Reuses only existing trusted capabilities (0 new capabilities).
MULTI_TOKEN_AURA_DEPENDENCIES: tuple[str, ...] = (
    "token.creation.fixed_definition",
    "trigger.event.normalized_zone_change",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "zone.composition.destination_result",
    "attachment.action.controlled_aura_or_equipment",
    "attachment.aura.simple_object",
)
TOKEN_UPKEEP_RETURN_NAMED_DEPENDENCIES: tuple[str, ...] = (
    "token.creation.fixed_definition",
    TYPED_TOKEN_ABILITY_CAPABILITY_ID,
    "trigger.event.normalized_zone_change",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "zone.composition.destination_result",
    "combat.attack.haste",
    "target.revalidate_resolution",
)
DEPENDENCIES: tuple[str, ...] = tuple(
    dict.fromkeys((*MULTI_TOKEN_AURA_DEPENDENCIES, *TOKEN_UPKEEP_RETURN_NAMED_DEPENDENCIES))
)

_COLOR_NAME_BY_SYMBOL = {
    "w": "white",
    "u": "blue",
    "b": "black",
    "r": "red",
    "g": "green",
}

_MULTI_TOKEN_AURA_RE = re.compile(
    r"^When this creature dies, (?P<create>create .+?)\.\s+"
    r"For each of those tokens, you may put an Aura card from your hand and/or graveyard "
    r"onto the battlefield attached to it\.?$",
    re.IGNORECASE,
)

_TOKEN_UPKEEP_RETURN_NAMED_RE = re.compile(
    r"^When this creature dies, (?P<create>create .+?) with "
    r'["\u201c]At the beginning of your upkeep, sacrifice this token and return '
    r"target card named (?P<target_name>[^\"'\u201d]+) from your graveyard to the battlefield\. "
    r'It gains haste until end of turn\.["\u201d]\.?$',
    re.IGNORECASE,
)


def _normalize_text(text: str) -> str:
    return " ".join(text.replace("\u2019", "'").split())


def _normalize_name(name: str) -> str:
    return " ".join(name.split()).casefold()


def _capitalize_create(clause: str) -> str:
    stripped = clause.strip().rstrip(".")
    return stripped[0].upper() + stripped[1:] + "." if stripped else ""


def _compile_token_effect(create_clause: str):
    from ..compiler.token_templates import fixed_token_creation_effect_template

    return fixed_token_creation_effect_template(_capitalize_create(create_clause))


def _token_effect_snapshot(template) -> dict[str, Any]:
    return thaw_value(template.effect)


def compile_dies_multi_token_aura_trigger(
    text: str,
    *,
    source_is_permanent: bool = True,
) -> tuple[str, tuple[dict[str, Any], ...], None, tuple[str, ...]] | None:
    """Compile a self-death fixed token batch with optional per-token Aura attachment."""
    if not source_is_permanent:
        return None
    normalized = _normalize_text(text)
    match = _MULTI_TOKEN_AURA_RE.fullmatch(normalized)
    if match is None:
        return None
    token_template = _compile_token_effect(match.group("create"))
    if token_template is None or token_template.target_schema is not None:
        return None
    effect_data = _token_effect_snapshot(token_template)
    if effect_data.get("op") != "create_token_batch":
        return None
    tokens = effect_data.get("tokens")
    if not isinstance(tokens, (list, tuple)) or not 2 <= len(tokens) <= 3:
        return None
    effect = {
        "op": MULTI_TOKEN_AURA_OP,
        "controller": "$controller",
        "tokens": tokens,
        MULTI_TOKEN_AURA_FIELD: {
            "schema_version": SCHEMA_VERSION,
            "aura_zones": list(SEARCH_ZONES),
            "optional": True,
            "targeted": False,
            "for_each_created_token": True,
        },
    }
    mechanics = tuple(
        dict.fromkeys(
            (
                "cr-111-tokens",
                "cr-303-enchantments",
                "cr-603-handling-triggered-abilities",
                "trigger-event-normalized-zone-change",
                MULTI_TOKEN_AURA_MECHANIC,
                *token_template.mechanics,
            )
        )
    )
    return (MULTI_TOKEN_AURA_TEMPLATE, (effect,), None, mechanics)


def compile_dies_token_upkeep_return_named_trigger(
    text: str,
    *,
    source_card_name: str,
    source_is_permanent: bool = True,
) -> tuple[str, tuple[dict[str, Any], ...], None, tuple[str, ...]] | None:
    """Compile a self-death token with upkeep sacrifice + return target card named self with haste.

    Uses ``$source.card_name`` so production rules never dispatch by hardcoded card name.
    """
    if not source_is_permanent or not source_card_name or not source_card_name.strip():
        return None
    normalized = _normalize_text(text)
    match = _TOKEN_UPKEEP_RETURN_NAMED_RE.fullmatch(normalized)
    if match is None:
        return None
    printed_target = " ".join(match.group("target_name").split())
    if _normalize_name(printed_target) != _normalize_name(source_card_name):
        return None
    token_template = _compile_token_effect(match.group("create"))
    if token_template is None or token_template.target_schema is not None:
        return None
    effect_data = _token_effect_snapshot(token_template)
    if effect_data.get("op") != "create_token" or effect_data.get("quantity") != 1:
        return None
    token_def = {k: v for k, v in effect_data.items() if k not in {"op", "controller"}}
    effect = {
        "op": TOKEN_UPKEEP_RETURN_NAMED_OP,
        "controller": "$controller",
        "token": token_def,
        TOKEN_UPKEEP_RETURN_NAMED_FIELD: {
            "schema_version": SCHEMA_VERSION,
            "granted_event": UPKEEP_EVENT,
            "granted_condition": dict(UPKEEP_CONDITION),
            "target_zone": "graveyard",
            "target_owner": "controller",
            "target_name_binding": SOURCE_CARD_NAME_REF,
            "sacrifice_token": True,
            "grant_keyword": "haste",
            "grant_duration": "until_end_of_turn",
        },
    }
    mechanics = tuple(
        dict.fromkeys(
            (
                "cr-111-tokens",
                "cr-603-handling-triggered-abilities",
                "trigger-event-normalized-zone-change",
                "haste",
                TOKEN_UPKEEP_RETURN_NAMED_MECHANIC,
                *token_template.mechanics,
            )
        )
    )
    return (TOKEN_UPKEEP_RETURN_NAMED_TEMPLATE, (effect,), None, mechanics)


def _validate_multi_token_spec(spec: Any) -> None:
    expected = {
        "schema_version": SCHEMA_VERSION,
        "aura_zones": list(SEARCH_ZONES),
        "optional": True,
        "targeted": False,
        "for_each_created_token": True,
    }
    if not isinstance(spec, Mapping) or FrozenMap(thaw_value(spec)) != FrozenMap(expected):
        raise ValueError("Multi-token Aura attachment spec does not match the closed schema")


def _validate_upkeep_return_spec(spec: Any, *, resolved_actor: str | None = None) -> None:
    expected = {
        "schema_version": SCHEMA_VERSION,
        "granted_event": UPKEEP_EVENT,
        "granted_condition": dict(UPKEEP_CONDITION),
        "target_zone": "graveyard",
        "target_owner": "controller",
        "target_name_binding": SOURCE_CARD_NAME_REF,
        "sacrifice_token": True,
        "grant_keyword": "haste",
        "grant_duration": "until_end_of_turn",
    }
    if not isinstance(spec, Mapping):
        raise ValueError("Token upkeep return-named spec does not match the closed schema")
    actual = thaw_value(spec)
    if resolved_actor is not None and isinstance(actual, Mapping):
        gc = actual.get("granted_condition")
        if isinstance(gc, Mapping) and gc.get("active_player") == resolved_actor:
            actual = {**actual, "granted_condition": {**gc, "active_player": "$source.controller"}}
    if FrozenMap(actual) != FrozenMap(expected):
        raise ValueError("Token upkeep return-named spec does not match the closed schema")


def dies_create_token_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Any,
    mechanic_ids: Iterable[str],
    cost_schema: Any = None,
) -> tuple[str, ...] | None:
    """Return trusted capability dependencies for owned dies-create-token trigger shapes."""
    if cost_schema is not None or target_schema is not None or len(effects) != 1:
        return None
    effect = effects[0]
    if not isinstance(effect, Mapping):
        return None
    mechs = set(mechanic_ids)
    op = effect.get("op")
    try:
        if op == MULTI_TOKEN_AURA_OP:
            if MULTI_TOKEN_AURA_MECHANIC not in mechs or MULTI_TOKEN_AURA_FIELD not in effect:
                return ()
            _validate_multi_token_spec(effect[MULTI_TOKEN_AURA_FIELD])
            tokens = effect.get("tokens")
            if not isinstance(tokens, (list, tuple)) or not 2 <= len(tokens) <= 3:
                return ()
            return MULTI_TOKEN_AURA_DEPENDENCIES
        if op == TOKEN_UPKEEP_RETURN_NAMED_OP:
            if (
                TOKEN_UPKEEP_RETURN_NAMED_MECHANIC not in mechs
                or TOKEN_UPKEEP_RETURN_NAMED_FIELD not in effect
            ):
                return ()
            _validate_upkeep_return_spec(effect[TOKEN_UPKEEP_RETURN_NAMED_FIELD])
            if not isinstance(effect.get("token"), Mapping):
                return ()
            return TOKEN_UPKEEP_RETURN_NAMED_DEPENDENCIES
    except (TypeError, ValueError):
        return ()
    return None


def dies_create_token_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate a compiled trigger program and return its exact trusted dependencies."""
    has_multi = contains_nested_key((program.effects,), MULTI_TOKEN_AURA_FIELD)
    has_upkeep = contains_nested_key((program.effects,), TOKEN_UPKEEP_RETURN_NAMED_FIELD)
    if not has_multi and not has_upkeep:
        return ()
    if (
        (program.event, program.active_zone) != (EVENT, ACTIVE_ZONE)
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.event_condition is not None
        or program.handlers
    ):
        raise ValueError("Dies-create-token trigger must be an untargeted self-death trigger")
    deps = dies_create_token_node_capabilities(
        effects=program.effects,
        target_schema=program.target_schema,
        mechanic_ids=program.coverage,
        cost_schema=program.cost_schema,
    )
    if not deps:
        raise ValueError("Dies-create-token trigger has an invalid payload or missing mechanics")
    return deps


def capture_dies_create_token_source_context(
    source: Any,
    program: Any,
    event: str,
    occurrence: Mapping[str, Any],
) -> dict[str, Any]:
    """Capture the dying source's effective copiable card name before zone departure (CR 201.4b, 400.7)."""
    if not contains_nested_key((program.effects,), TOKEN_UPKEEP_RETURN_NAMED_FIELD):
        return {}
    if not dies_create_token_runtime_dependencies(program):
        return {}
    if event != "creature.dies" or occurrence.get("card") != source.ref:
        return {}
    if occurrence.get("from") != ACTIVE_ZONE or occurrence.get("to") != "graveyard":
        return {}
    data = getattr(source, "effective_data", None)
    effective_name = None
    if isinstance(data, Mapping):
        effective_name = data.get("name")
    if not (type(effective_name) is str and effective_name.strip()):
        effective_name = getattr(source, "name", None) or getattr(source, "printed_name", None)
    if type(effective_name) is not str or not effective_name.strip():
        raise ValueError("Cannot capture effective copiable card name for dying token-creator trigger")
    return {SOURCE_CARD_NAME_CONTEXT_FIELD: effective_name.strip()}


def _find_card_by_ref(host: Any, ref: str, *, zones: tuple[str, ...] | None = None) -> Any | None:
    for card in host.state.cards.values():
        if card.ref == ref and (zones is None or card.zone in zones):
            return card
    return None


def _is_aura_card(host: Any, card: Any) -> bool:
    data = host._effective_card_data(card)
    types, subtypes, _supertypes = host._type_parts(str(data.get("type_line") or ""))
    return "enchantment" in types and "aura" in subtypes


def legal_aura_for_token(host: Any, aura_card: Any, token_card: Any, *, controller: str) -> bool:
    """Return True iff ``aura_card`` can legally attach to ``token_card`` without targeting (CR 303.4f)."""
    if token_card is None or token_card.zone != "battlefield" or token_card.phased_out:
        return False
    if not _is_aura_card(host, aura_card):
        return False
    from ..aura import legal_aura_target_refs

    spec = host._compiled_enchant_spec(aura_card)
    if spec is not None:
        legal_refs = legal_aura_target_refs(
            host,
            aura_card,
            spec,
            controller=controller,
            as_target=False,
        )
        return token_card.ref in legal_refs
    # Fallback strictly obeying protection from enchantment/aura/color (ignores hexproof/shroud).
    token_data = host._effective_card_data(token_card)
    types, _sub, _sup = host._type_parts(str(token_data.get("type_line") or ""))
    if "creature" not in types:
        return False
    protected = {str(x).casefold() for x in token_data.get("protection_from", ())}
    aura_data = host._effective_card_data(aura_card)
    colors = {
        _COLOR_NAME_BY_SYMBOL.get(str(c).casefold(), str(c).casefold())
        for c in aura_data.get("colors", ())
    }
    return not ({"enchantment", "aura"} & protected or (colors & protected))


def apply_dies_multi_token_aura_attach(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    aura_choices: Mapping[str, Mapping[str, str]] | None = None,
    reason: str = "dies-create-token-batch-optional-aura-attach",
    replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Create the token batch and optionally attach one Aura from hand/graveyard per created token.

    ``aura_choices`` maps ``created_token_ref -> {"card": aura_ref, "origin": "hand" | "graveyard"}``.
    Declined tokens are omitted. Any illegal choice raises ``GameRuleError`` before moving that
    Aura so the Aura stays in its previous zone (Scryfall ruling 2023-09-01).
    """
    from ..token_creation import TokenCreationError, create_token_batch
    from ..zone_transitions import ZoneTransitionOwner

    spec = effect.get(MULTI_TOKEN_AURA_FIELD)
    try:
        _validate_multi_token_spec(spec)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    raw_controller = effect.get("controller")
    controller = actor if not raw_controller or raw_controller == "$controller" else str(raw_controller)
    if controller != actor:
        raise GameRuleError("Only the trigger's controller may choose Auras to attach")
    if aura_choices is not None and not isinstance(aura_choices, Mapping):
        raise GameRuleError("Aura choices must be a mapping keyed by created token ref")

    # Snapshot only when validating optional Aura choices so any rejected
    # choice rolls back token creation atomically (leaving state hash unchanged).
    import copy

    rollback_state = copy.deepcopy(host.state) if aura_choices else None
    try:
        try:
            created_refs = create_token_batch(
                host,
                controller,
                tokens=effect.get("tokens") or (),
                reason=reason,
                replacement_selections=tuple(replacement_selections),
            )
        except TokenCreationError as exc:
            raise GameRuleError(str(exc)) from exc

        attached: list[dict[str, str]] = []
        skipped: list[dict[str, str]] = []
        if aura_choices:
            unknown = sorted(set(aura_choices) - set(created_refs))
            if unknown:
                raise GameRuleError(f"Aura choice references unknown created token(s): {unknown}")
            used_auras: set[str] = set()
            transitions = ZoneTransitionOwner(host)
            for token_ref in created_refs:
                choice = aura_choices.get(token_ref)
                if choice is None:
                    continue
                if not isinstance(choice, Mapping):
                    raise GameRuleError(f"Aura choice for {token_ref!r} must be a mapping")
                aura_ref = choice.get("card")
                origin = choice.get("origin")
                if type(aura_ref) is not str or not aura_ref or origin not in SEARCH_ZONES:
                    raise GameRuleError(f"Malformed Aura choice for {token_ref!r}")
                if aura_ref in used_auras:
                    raise GameRuleError(f"Aura {aura_ref!r} cannot be chosen for multiple tokens")
                aura_card = _find_card_by_ref(host, aura_ref, zones=(origin,))
                if aura_card is None or aura_card.owner != controller:
                    raise GameRuleError(f"Aura {aura_ref!r} is not in {controller}'s {origin}")
                token_card = _find_card_by_ref(host, token_ref, zones=("battlefield",))
                if not legal_aura_for_token(host, aura_card, token_card, controller=controller):
                    # Ruling: if the Aura can't legally attach to the token, it stays in its previous zone.
                    skipped.append({"token_ref": token_ref, "aura_ref": aura_ref, "origin": origin})
                    continue
                used_auras.add(aura_ref)
                transitions.move_card(
                    aura_card.object_id,
                    "battlefield",
                    controller=controller,
                    putting_player=controller,
                    aura_target_ref=token_ref,
                    reason=reason,
                    semantic_events=True,
                )
                after = host.state.cards.get(aura_card.object_id)
                if after is not None and after.zone == "battlefield" and after.attached_to == token_card.object_id:
                    attached.append({"token_ref": token_ref, "aura_ref": after.ref, "origin": origin})
                else:
                    skipped.append({"token_ref": token_ref, "aura_ref": aura_ref, "origin": origin})
    except BaseException:
        if rollback_state is not None:
            host.state = rollback_state
        raise
    return {
        "created_token_refs": tuple(created_refs),
        "attached": tuple(attached),
        "skipped": tuple(skipped),
        "targeted": False,
    }


def _resolve_source_copiable_name(host: Any, source_card: Any | None, fallback_name: str | None) -> str:
    if source_card is not None:
        data = host._effective_card_data(source_card)
        effective = data.get("name") or getattr(source_card, "printed_name", None)
        if type(effective) is str and effective.strip():
            return effective.strip()
    if type(fallback_name) is str and fallback_name.strip():
        return fallback_name.strip()
    raise GameRuleError("Cannot bind upkeep return-named token without the dying source's copiable name")


def apply_dies_token_upkeep_return_named(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    source_card: Any | None = None,
    source_card_name: str | None = None,
    reason: str = "dies-create-token-upkeep-sac-return-named",
    replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Create a token bearing the upkeep sacrifice + return target named card with haste trigger."""
    from ..token_creation import TokenCreationError, create_tokens

    spec = effect.get(TOKEN_UPKEEP_RETURN_NAMED_FIELD)
    try:
        _validate_upkeep_return_spec(spec, resolved_actor=actor)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    raw_controller = effect.get("controller")
    controller = actor if not raw_controller or raw_controller == "$controller" else str(raw_controller)
    if controller != actor:
        raise GameRuleError("Only the trigger's controller may create the return token")
    token_def = effect.get("token")
    if not isinstance(token_def, Mapping):
        raise GameRuleError("Token upkeep return-named effect requires a token definition")

    # Capture the dying source's copiable name (CR 201.4b) rather than hardcoding a card name.
    bound_name = _resolve_source_copiable_name(host, source_card, source_card_name)
    characteristics = thaw_value(token_def.get("characteristics") or {})
    granted_record = {
        "op": UPKEEP_SAC_RETURN_NAMED_OP,
        "schema_version": SCHEMA_VERSION,
        "event": UPKEEP_EVENT,
        "condition": dict(UPKEEP_CONDITION),
        "target_card_name": bound_name,
        "target_zone": "graveyard",
        "target_owner": "controller",
        "sacrifice_token": True,
        "grant_keyword": "haste",
        "grant_duration": "until_end_of_turn",
    }
    try:
        created_refs = create_tokens(
            host,
            controller,
            name=str(token_def.get("name") or "Token"),
            quantity=int(token_def.get("quantity", 1)),
            tapped=bool(token_def.get("tapped", False)),
            characteristics=characteristics,
            reason=reason,
            replacement_selections=tuple(replacement_selections),
        )
    except TokenCreationError as exc:
        raise GameRuleError(str(exc)) from exc

    for token_ref in created_refs:
        token_card = _find_card_by_ref(host, token_ref, zones=("battlefield",))
        if token_card is not None:
            token_card.annotations[UPKEEP_RETURN_NAMED_FIELD] = dict(granted_record)

    return {
        "created_token_refs": tuple(created_refs),
        "bound_target_name": bound_name,
        "granted_trigger": granted_record,
    }


def legal_upkeep_return_named_targets(host: Any, token_card: Any) -> tuple[str, ...]:
    """Return all graveyard card refs legally targetable by ``token_card``'s upkeep ability."""
    if token_card is None or token_card.zone != "battlefield" or token_card.phased_out:
        return ()
    record = token_card.annotations.get(UPKEEP_RETURN_NAMED_FIELD)
    if not isinstance(record, Mapping):
        return ()
    target_name = record.get("target_card_name")
    if type(target_name) is not str or not target_name.strip():
        return ()
    wanted = _normalize_name(target_name)
    controller = token_card.controller
    matches: list[str] = []
    for card in host.state.cards.values():
        if card.zone != "graveyard" or card.owner != controller:
            continue
        card_data = host._effective_card_data(card)
        cname = str(card_data.get("name") or card.printed_name or "")
        if _normalize_name(cname) == wanted:
            matches.append(card.ref)
    return tuple(sorted(matches))


def should_put_upkeep_return_trigger_on_stack(host: Any, token_card: Any, *, active_player: str) -> bool:
    """CR 603.3d: only place the upkeep trigger on the stack if a legal named target exists."""
    if token_card is None or token_card.zone != "battlefield" or token_card.phased_out:
        return False
    if token_card.controller != active_player:
        return False
    return bool(legal_upkeep_return_named_targets(host, token_card))


def apply_upkeep_sacrifice_return_named_haste(
    host: Any,
    *,
    token_ref: str,
    target_card_ref: str,
    actor: str,
    expected_target_zcc: int | None = None,
    reason: str = "upkeep-sacrifice-token-return-named-with-haste",
) -> dict[str, Any]:
    """Resolve the token's upkeep trigger: verify target, sacrifice token, return card with haste EOT.

    Per CR 608.2b / Scryfall ruling 2018-01-19: if the target is missing or illegal on
    resolution, the ability fizzles and the token is NOT sacrificed.
    """
    from ..zone_transitions import ZoneTransitionOwner

    token_card = _find_card_by_ref(host, token_ref, zones=("battlefield",))
    if token_card is None or token_card.phased_out:
        return {"resolved": False, "reason": "token_absent", "sacrificed": False, "returned_ref": None}
    if token_card.controller != actor:
        raise GameRuleError("Only the token's controller may resolve its upkeep trigger")
    record = token_card.annotations.get(UPKEEP_RETURN_NAMED_FIELD)
    if not isinstance(record, Mapping) or record.get("op") != UPKEEP_SAC_RETURN_NAMED_OP:
        raise GameRuleError("Token lacks a valid upkeep return-named trigger binding")

    wanted_name = _normalize_name(str(record.get("target_card_name") or ""))
    target_card = _find_card_by_ref(host, target_card_ref, zones=("graveyard",))
    if target_card is None or target_card.owner != actor:
        return {"resolved": False, "reason": "target_illegal", "sacrificed": False, "returned_ref": None}
    if expected_target_zcc is not None and target_card.zone_change_counter != expected_target_zcc:
        return {"resolved": False, "reason": "target_changed_zone", "sacrificed": False, "returned_ref": None}
    tdata = host._effective_card_data(target_card)
    actual_name = _normalize_name(str(tdata.get("name") or target_card.printed_name or ""))
    if actual_name != wanted_name:
        return {"resolved": False, "reason": "target_name_mismatch", "sacrificed": False, "returned_ref": None}

    transitions = ZoneTransitionOwner(host)
    from ..continuous_effect_state import (
        ResolutionEffectSource,
        create_resolution_continuous_effect,
    )
    from ..continuous_effects import ContinuousEffectDuration, ContinuousOperation, Layer

    effect_source = ResolutionEffectSource(
        stack_ref=str(reason),
        object_id=token_card.object_id,
        logical_object_id=token_card.logical_object_id,
        card_ref=token_card.ref,
    )
    transitions.move_card(
        token_card.object_id,
        "graveyard",
        controller=actor,
        reason=reason,
        semantic_events=True,
    )
    transitions.move_card(
        target_card.object_id,
        "battlefield",
        controller=actor,
        putting_player=actor,
        reason=reason,
        semantic_events=True,
    )
    returned = host.state.cards.get(target_card.object_id)
    returned_ref = returned.ref if returned is not None and returned.zone == "battlefield" else None
    haste_effect_id = None
    if returned is not None and returned.zone == "battlefield":
        # Grant real haste until end of turn via Layer 6 continuous effect (CR 613.1f, 702.10).
        grant = create_resolution_continuous_effect(
            host,
            source=effect_source,
            targets=(returned,),
            layer=Layer.ABILITY,
            sublayer="6",
            operations=(ContinuousOperation("add_ability", "Haste"),),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
        if grant is None:
            raise GameRuleError("Cannot grant until-end-of-turn haste without the continuous-effect owner")
        haste_effect_id = grant.effect_id
    return {
        "resolved": True,
        "reason": None,
        "sacrificed": True,
        "returned_ref": returned_ref,
        "granted_haste_until_eot": haste_effect_id is not None,
        "haste_effect_id": haste_effect_id,
    }


def discover_token_upkeep_return_triggers(
    host: Any,
    *,
    active_player: str,
) -> tuple[Any, ...]:
    """Discover live upkeep triggers owned by battlefield tokens bearing ``UPKEEP_RETURN_NAMED_FIELD``.

    Intended to be called from ``_intrinsic_trigger_items`` in ``quorune/trigger_processing.py``
    during ``step.begin`` (upkeep). Enforces CR 603.3d: omits the trigger completely if no
    matching card named ``target_card_name`` exists in the controller's graveyard.
    """
    from ..model import StackItem

    player = host.state.players.get(active_player)
    if player is None:
        return ()
    items: list[StackItem] = []
    for object_id in tuple(player.zones.get("battlefield", ())):
        token_card = host.state.cards.get(object_id)
        if token_card is None or token_card.zone != "battlefield" or token_card.phased_out:
            continue
        if token_card.controller != active_player:
            continue
        record = token_card.annotations.get(UPKEEP_RETURN_NAMED_FIELD)
        if not isinstance(record, Mapping) or record.get("op") != UPKEEP_SAC_RETURN_NAMED_OP:
            continue
        bound_name = record.get("target_card_name")
        if type(bound_name) is not str or not bound_name.strip():
            continue
        # CR 603.3d: only put the trigger on the stack if a legal named target exists.
        if not legal_upkeep_return_named_targets(host, token_card):
            continue
        ref = host._next_ref("S")
        items.append(
            StackItem(
                stack_id=host._stable_runtime_id("stack", ref),
                ref=ref,
                kind="triggered_ability",
                controller=active_player,
                label=(
                    f"At the beginning of your upkeep, sacrifice {token_card.ref} and "
                    f"return target card named {bound_name} from your graveyard to the "
                    "battlefield. It gains haste until end of turn."
                ),
                source_object_id=token_card.object_id,
                visibility=list(host.seats),
                semantic_key=None,
                context={
                    "source_logical_object_id": token_card.logical_object_id,
                    "target_schema_override": {
                        "groups": [
                            {
                                "id": "g1",
                                "zones": ["graveyard"],
                                "categories": ["card"],
                                "owner": "you",
                                "required_rules_name": bound_name,
                                "min": 1,
                                "max": 1,
                            }
                        ]
                    },
                    "trigger_target_selection_pending": True,
                    "dynamic_effects": [
                        {
                            "op": UPKEEP_SAC_RETURN_NAMED_OP,
                            "token_ref": token_card.ref,
                            "target_card_ref": "$target.0",
                        }
                    ],
                },
                referred_object_ids=[token_card.object_id],
            )
        )
    return tuple(items)


def commit_single_aura_attach(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    reason: str = "dies-create-token-batch-optional-aura-attach",
) -> dict[str, Any]:
    """Commit one optional non-targeting Aura entry from hand/graveyard onto a created token (CR 303.4f)."""
    from ..zone_transitions import ZoneTransitionOwner

    token_ref = effect.get("token_ref")
    token_logical_id = effect.get("token_logical_id")
    aura_ref = effect.get("aura_ref")
    aura_logical_id = effect.get("aura_logical_id")
    origin = effect.get("origin")
    if (
        type(token_ref) is not str or not token_ref
        or type(aura_ref) is not str or not aura_ref
        or origin not in SEARCH_ZONES
    ):
        raise GameRuleError("Malformed single Aura attachment commit")
    token_card = _find_card_by_ref(host, token_ref, zones=("battlefield",))
    aura_card = _find_card_by_ref(host, aura_ref, zones=(origin,))
    if token_card is None or (token_logical_id and token_card.logical_object_id != token_logical_id):
        return {"attached": (), "skipped": ({"token_ref": token_ref, "aura_ref": aura_ref, "origin": origin},)}
    if aura_card is None or aura_card.owner != actor or (aura_logical_id and aura_card.logical_object_id != aura_logical_id):
        raise GameRuleError(f"Aura {aura_ref!r} is not in {actor}'s {origin}")
    if not legal_aura_for_token(host, aura_card, token_card, controller=actor):
        # Ruling 2023-09-01: illegal Aura stays in its previous zone.
        return {"attached": (), "skipped": ({"token_ref": token_ref, "aura_ref": aura_ref, "origin": origin},)}
    transitions = ZoneTransitionOwner(host)
    transitions.move_card(
        aura_card.object_id,
        "battlefield",
        controller=actor,
        putting_player=actor,
        aura_target_ref=token_ref,
        reason=reason,
        semantic_events=True,
    )
    after = host.state.cards.get(aura_card.object_id)
    if after is not None and after.zone == "battlefield" and after.attached_to == token_card.object_id:
        return {"attached": ({"token_ref": token_ref, "aura_ref": after.ref, "origin": origin},), "skipped": ()}
    return {"attached": (), "skipped": ({"token_ref": token_ref, "aura_ref": aura_ref, "origin": origin},)}


def _normalize_positional_aura_choices(
    host: Any,
    created_refs: Sequence[str],
    raw_choices: Any,
) -> dict[str, dict[str, str]]:
    if raw_choices is None:
        return {}
    if isinstance(raw_choices, Mapping):
        return dict(raw_choices)
    if isinstance(raw_choices, (list, tuple)):
        if len(raw_choices) > len(created_refs):
            raise GameRuleError("Aura choices exceed the number of actually created tokens")
        mapped: dict[str, dict[str, str]] = {}
        for token_ref, entry in zip(created_refs, raw_choices):
            if entry is None:
                continue
            if not isinstance(entry, Mapping):
                raise GameRuleError(f"Aura choice for {token_ref!r} must be a mapping")
            mapped[token_ref] = dict(entry)
        return mapped
    raise GameRuleError("Aura choices must be a mapping or sequence")


def execute_dies_multi_token_aura_attach(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str = MULTI_TOKEN_AURA_OP,
    reason: str = "dies-create-token-batch-optional-aura-attach",
) -> dict[str, Any]:
    """Domain runtime adapter for ``dies_create_tokens_optional_aura_attach``."""
    del operation
    if effect.get("_stage") == "attach_commit":
        return commit_single_aura_attach(host, effect, actor=actor, reason=reason)
    from ..token_creation import TokenCreationError, create_token_batch
    from ..zone_transitions import ZoneTransitionOwner

    raw_choices = effect.get("aura_choices")
    selected_entries = effect.get("selected_aura_refs")
    if isinstance(raw_choices, Mapping) or raw_choices is None:
        if not selected_entries:
            return apply_dies_multi_token_aura_attach(
                host,
                effect,
                actor=actor,
                aura_choices=raw_choices,
                reason=reason,
                replacement_selections=effect.get("_replacement_selections") or effect.get("replacement_selections") or (),
            )
    # Handle positional choice list produced by the side-effect-free choice handler.
    spec = effect.get(MULTI_TOKEN_AURA_FIELD)
    try:
        _validate_multi_token_spec(spec)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    raw_controller = effect.get("controller")
    controller = actor if not raw_controller or raw_controller == "$controller" else str(raw_controller)
    if controller != actor:
        raise GameRuleError("Only the trigger's controller may choose Auras to attach")
    import copy

    rollback_state = copy.deepcopy(host.state)
    try:
        try:
            created_refs = create_token_batch(
                host,
                controller,
                tokens=effect.get("tokens") or (),
                reason=reason,
                replacement_selections=tuple(
                    effect.get("_replacement_selections") or effect.get("replacement_selections") or ()
                ),
            )
        except TokenCreationError as exc:
            raise GameRuleError(str(exc)) from exc
        entries = selected_entries if selected_entries is not None else raw_choices
        mapped = _normalize_positional_aura_choices(host, created_refs, entries)
        attached: list[dict[str, str]] = []
        skipped: list[dict[str, str]] = []
        used_auras: set[str] = set()
        transitions = ZoneTransitionOwner(host)
        for token_ref in created_refs:
            choice = mapped.get(token_ref)
            if choice is None:
                continue
            aura_ref = choice.get("card")
            origin = choice.get("origin")
            if type(aura_ref) is not str or not aura_ref or origin not in SEARCH_ZONES:
                raise GameRuleError(f"Malformed Aura choice for {token_ref!r}")
            if aura_ref in used_auras:
                raise GameRuleError(f"Aura {aura_ref!r} cannot be chosen for multiple tokens")
            aura_card = _find_card_by_ref(host, aura_ref, zones=(origin,))
            if aura_card is None or aura_card.owner != controller:
                raise GameRuleError(f"Aura {aura_ref!r} is not in {controller}'s {origin}")
            token_card = _find_card_by_ref(host, token_ref, zones=("battlefield",))
            if not legal_aura_for_token(host, aura_card, token_card, controller=controller):
                skipped.append({"token_ref": token_ref, "aura_ref": aura_ref, "origin": origin})
                continue
            used_auras.add(aura_ref)
            transitions.move_card(
                aura_card.object_id,
                "battlefield",
                controller=controller,
                putting_player=controller,
                aura_target_ref=token_ref,
                reason=reason,
                semantic_events=True,
            )
            after = host.state.cards.get(aura_card.object_id)
            if after is not None and after.zone == "battlefield" and after.attached_to == token_card.object_id:
                attached.append({"token_ref": token_ref, "aura_ref": after.ref, "origin": origin})
            else:
                skipped.append({"token_ref": token_ref, "aura_ref": aura_ref, "origin": origin})
    except BaseException:
        host.state = rollback_state
        raise
    return {
        "created_token_refs": tuple(created_refs),
        "attached": tuple(attached),
        "skipped": tuple(skipped),
        "targeted": False,
    }


def execute_dies_token_upkeep_return_named(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str = TOKEN_UPKEEP_RETURN_NAMED_OP,
    reason: str = "dies-create-token-upkeep-sac-return-named",
) -> dict[str, Any]:
    """Domain runtime adapter for ``dies_create_token_with_upkeep_return_named``."""
    del operation
    context = effect.get("_runtime_context") if isinstance(effect.get("_runtime_context"), Mapping) else {}
    fallback_name = (
        effect.get("source_card_name")
        or context.get(SOURCE_CARD_NAME_CONTEXT_FIELD)
    )
    source_obj = effect.get("source_card")
    if source_obj is None and isinstance(effect.get("_runtime_source"), Mapping):
        sid = effect["_runtime_source"].get("object_id")
        if type(sid) is str and sid:
            source_obj = host.state.cards.get(sid)
    return apply_dies_token_upkeep_return_named(
        host,
        effect,
        actor=actor,
        source_card=source_obj,
        source_card_name=fallback_name,
        reason=reason,
        replacement_selections=effect.get("_replacement_selections") or effect.get("replacement_selections") or (),
    )


def execute_upkeep_sacrifice_return_named_haste(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str = UPKEEP_SAC_RETURN_NAMED_OP,
    reason: str = "upkeep-sacrifice-token-return-named-with-haste",
) -> dict[str, Any]:
    """Domain runtime adapter for ``upkeep_sacrifice_self_return_named_haste``."""
    del operation
    token_ref = effect.get("token_ref")
    target_card_ref = effect.get("target_card_ref")
    if type(token_ref) is not str or not token_ref or type(target_card_ref) is not str or not target_card_ref:
        raise GameRuleError("Upkeep sacrifice/return requires token_ref and target_card_ref")
    return apply_upkeep_sacrifice_return_named_haste(
        host,
        token_ref=token_ref,
        target_card_ref=target_card_ref,
        actor=actor,
        expected_target_zcc=effect.get("expected_target_zcc"),
        reason=reason,
    )


__all__ = [
    "ACTIVE_ZONE",
    "DEPENDENCIES",
    "EVENT",
    "MECHANIC",
    "MULTI_TOKEN_AURA_DEPENDENCIES",
    "MULTI_TOKEN_AURA_FIELD",
    "MULTI_TOKEN_AURA_MECHANIC",
    "MULTI_TOKEN_AURA_OP",
    "MULTI_TOKEN_AURA_TEMPLATE",
    "SCHEMA_VERSION",
    "SEARCH_ZONES",
    "SOURCE_CARD_NAME_CONTEXT_FIELD",
    "SOURCE_CARD_NAME_REF",
    "TOKEN_UPKEEP_RETURN_NAMED_DEPENDENCIES",
    "TOKEN_UPKEEP_RETURN_NAMED_FIELD",
    "TOKEN_UPKEEP_RETURN_NAMED_MECHANIC",
    "TOKEN_UPKEEP_RETURN_NAMED_OP",
    "TOKEN_UPKEEP_RETURN_NAMED_TEMPLATE",
    "UPKEEP_CONDITION",
    "UPKEEP_EVENT",
    "UPKEEP_RETURN_NAMED_FIELD",
    "UPKEEP_SAC_RETURN_NAMED_OP",
    "apply_dies_multi_token_aura_attach",
    "apply_dies_token_upkeep_return_named",
    "apply_upkeep_sacrifice_return_named_haste",
    "capture_dies_create_token_source_context",
    "commit_single_aura_attach",
    "compile_dies_multi_token_aura_trigger",
    "compile_dies_token_upkeep_return_named_trigger",
    "dies_create_token_node_capabilities",
    "dies_create_token_runtime_dependencies",
    "discover_token_upkeep_return_triggers",
    "execute_dies_multi_token_aura_attach",
    "execute_dies_token_upkeep_return_named",
    "execute_upkeep_sacrifice_return_named_haste",
    "legal_aura_for_token",
    "legal_upkeep_return_named_targets",
    "should_put_upkeep_return_trigger_on_stack",
]
