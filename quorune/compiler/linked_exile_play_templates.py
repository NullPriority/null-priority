"""Lower exact CR 607 normal-cost linked exile play pairs and persistent ETB grants."""

from dataclasses import replace
from hashlib import sha256

from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..linked_exile_return_model import LINKED_ABILITY_BINDING_PREFIX
from ..rules.linked_death_upkeep import SOURCE_COMBAT_DAMAGE, UPKEEP_CONDITION
from ..rules.linked_exile_play import (
    ACTIVATED_EXILE_DEPENDENCIES,
    ACTIVATED_RETURN_DEPENDENCIES,
    COMBAT_EXILE_DEPENDENCIES,
    GRAVEYARD_PLAY_DEPENDENCIES,
    LINKED_EXILE_PLAY_EVENT,
    MODE_COMBAT_DAMAGE_PLAYER_TOP,
    MODE_UPKEEP_OWN_TOP,
    OWN_BATTLEFIELD_PERMANENT_TARGET,
    PERMISSION_BASE_DEPENDENCIES,
    PERMISSION_OPPONENT_LIFE_DEPENDENCIES,
    PERMISSION_PER_PLAYER_DRAW_DEPENDENCIES,
    UPKEEP_EXILE_DEPENDENCIES,
    LinkedExilePlaySpec,
    linked_exile_activated_exile_effect,
    linked_exile_activated_return_effect,
    linked_exile_play_graveyard_effect,
    linked_exile_play_top_effect,
    own_graveyard_permanent_target_schema,
)
from ..replacement.immutable import FrozenMap
from ..rules.source_references import SourceReferenceSpec
from ..semantic_runtime.draw_exile_play import (
    LINKED_DRAW_EXILE_PLAY_DEPENDENCIES,
    linked_draw_exile_play_descriptor,
)

_UPKEEP_TOP_EXILE = "at the beginning of your upkeep, exile the top card of your library."
_DRAW_EXILE_FACE_UP = (
    "if a player would draw a card, that player exiles that card face up instead."
)
_PER_PLAYER_EXILE_PLAY_STATIC = re.compile(
    r"each player may play lands and cast spells from among cards they exiled with (?P<source>[^.]+) this turn\."
)
_COMBAT_PLAYER_TOP_EXILE = (
    "whenever {source} deals combat damage to a player, that player exiles the top card of their library."
)
_ETB_OWN_GY_PERMANENT_PLAY = (
    "when {source} enters, exile target permanent card from your graveyard. "
    "you may play that card for as long as it remains exiled."
)
_PLAY_STATIC = re.compile(
    r"(?P<own_turn>during your turn, )?"
    r"(?P<opp_life>if an opponent lost life this turn, )?"
    r"you may play lands and cast spells from among cards exiled with (?P<source>[^.]+)\."
)


def _normalize(text: str) -> str:
    return " ".join(text.casefold().replace("’", "'").split())


def _matches_source(token: str, source_name: str, default_tokens: tuple[str, ...]) -> bool:
    return token in default_tokens or SourceReferenceSpec(source_name).matches(token)


def _match_top_producer(node, source_name: str) -> str | None:
    if node.kind != "triggered_ability" or node.active_zone != "battlefield":
        return None
    text = _normalize(node.text)
    if text == _UPKEEP_TOP_EXILE:
        return MODE_UPKEEP_OWN_TOP
    for prefix, suffix in (("whenever ", " deals combat damage to a player, that player exiles the top card of their library."),):
        if text.startswith(prefix) and text.endswith(suffix):
            source = text[len(prefix):-len(suffix)]
            if _matches_source(source, source_name, ("this creature", "this permanent")):
                return MODE_COMBAT_DAMAGE_PLAYER_TOP
    return None


def _match_static_reader(node, source_name: str) -> tuple[bool, bool] | None:
    if node.kind != "static_ability" or node.active_zone != "battlefield":
        return None
    match = _PLAY_STATIC.fullmatch(_normalize(node.text))
    if match is None:
        return None
    if not _matches_source(
        match["source"], source_name, ("this creature", "this enchantment", "this artifact", "this permanent"),
    ):
        return None
    own_turn = bool(match["own_turn"])
    opp_life = bool(match["opp_life"])
    if opp_life and not own_turn:
        return None
    return own_turn, opp_life


def _match_etb_graveyard_play(node, source_name: str) -> bool:
    if node.kind != "triggered_ability" or node.active_zone != "battlefield":
        return False
    text = _normalize(node.text)
    prefix = "when "
    suffix = " enters, exile target permanent card from your graveyard. you may play that card for as long as it remains exiled."
    if not (text.startswith(prefix) and text.endswith(suffix)):
        return False
    source = text[len(prefix):-len(suffix)]
    return _matches_source(source, source_name, ("this creature", "this permanent"))


def _binding_id(oracle_id: str, face_id: str, *lines: int) -> str:
    identity = f"linked-exile-play:{oracle_id}:{face_id}:" + ":".join(str(line) for line in lines)
    return LINKED_ABILITY_BINDING_PREFIX + sha256(identity.encode("utf-8")).hexdigest()[:24]


def _gate(deps, *, capability_registry, capability_profile):
    return explicit_capabilities_gate(
        deps, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def _lower_paired_nodes(nodes, residuals, *, source_name, oracle_id, face_id,
                        capability_registry, capability_profile):
    producers = [(node, mode) for node in nodes if (mode := _match_top_producer(node, source_name)) is not None]
    readers = [(node, flags) for node in nodes if (flags := _match_static_reader(node, source_name)) is not None]
    if len(producers) != 1 or len(readers) != 1:
        return nodes
    (producer, mode), = producers
    (reader, (own_turn_only, require_opponent_lost_life)), = readers
    binding = _binding_id(oracle_id, face_id, producer.span.line, reader.span.line)
    spec = LinkedExilePlaySpec(
        binding,
        own_turn_only=own_turn_only,
        require_opponent_lost_life=require_opponent_lost_life,
    )
    producer_deps = UPKEEP_EXILE_DEPENDENCIES if mode == MODE_UPKEEP_OWN_TOP else COMBAT_EXILE_DEPENDENCIES
    reader_deps = (
        PERMISSION_OPPONENT_LIFE_DEPENDENCIES
        if require_opponent_lost_life
        else PERMISSION_BASE_DEPENDENCIES
    )
    producer_gate = _gate(producer_deps, capability_registry=capability_registry, capability_profile=capability_profile)
    reader_gate = _gate(reader_deps, capability_registry=capability_registry, capability_profile=capability_profile)
    if (
        producer_gate.blockers or producer_gate.closure is None
        or reader_gate.blockers or reader_gate.closure is None
    ):
        return nodes
    event, condition = (
        ("step.begin", UPKEEP_CONDITION)
        if mode == MODE_UPKEEP_OWN_TOP
        else ("damage.dealt", SOURCE_COMBAT_DAMAGE)
    )
    retired = set(producer.residual_ids).union(reader.residual_ids)
    residuals[:] = [value for value in residuals if value.residual_id not in retired]
    lowered = {
        producer.node_id: replace(
            producer,
            lowerable=True,
            exact=True,
            residual_ids=(),
            event=event,
            event_condition=condition,
            target_schema=None,
            effects=(linked_exile_play_top_effect(binding, mode),),
            handlers=(),
            template_id=f"linked-exile-play-{mode.replace('_', '-')}-v1",
            capability_dependencies=producer_gate.capabilities,
            capability_closure=producer_gate.closure.reachable,
            capability_profile=producer_gate.closure.profile,
            capability_fingerprint=producer_gate.closure.fingerprint,
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            mechanics=("cr-607-linked-abilities",),
        ),
        reader.node_id: replace(
            reader,
            lowerable=True,
            exact=True,
            residual_ids=(),
            event=LINKED_EXILE_PLAY_EVENT,
            event_condition=None,
            target_schema=None,
            effects=(),
            handlers=(spec.descriptor(),),
            template_id="linked-exile-play-permission-v1",
            capability_dependencies=reader_gate.capabilities,
            capability_closure=reader_gate.closure.reachable,
            capability_profile=reader_gate.closure.profile,
            capability_fingerprint=reader_gate.closure.fingerprint,
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            mechanics=("cr-607-linked-abilities",),
        ),
    }
    return [lowered.get(node.node_id, node) for node in nodes]


def _lower_etb_graveyard_play(nodes, residuals, *, source_name, oracle_id, face_id,
                              capability_registry, capability_profile):
    updated = []
    retired = set()
    for node in nodes:
        if not _match_etb_graveyard_play(node, source_name):
            updated.append(node)
            continue
        gate = _gate(
            GRAVEYARD_PLAY_DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        if gate.blockers or gate.closure is None:
            updated.append(node)
            continue
        binding = _binding_id(oracle_id, face_id, node.span.line)
        retired.update(node.residual_ids)
        updated.append(replace(
            node,
            lowerable=True,
            exact=True,
            residual_ids=(),
            event="permanent.enter.self",
            event_condition=None,
            target_schema=own_graveyard_permanent_target_schema(),
            effects=(linked_exile_play_graveyard_effect(binding),),
            handlers=(),
            template_id="linked-exile-play-etb-graveyard-permanent-v1",
            capability_dependencies=gate.capabilities,
            capability_closure=gate.closure.reachable,
            capability_profile=gate.closure.profile,
            capability_fingerprint=gate.closure.fingerprint,
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            mechanics=("cr-607-linked-abilities",),
        ))
    if retired:
        residuals[:] = [value for value in residuals if value.residual_id not in retired]
    return updated


def _match_draw_exile_producer(node) -> bool:
    return (
        node.kind == "replacement_effect"
        and node.active_zone == "battlefield"
        and _normalize(node.text) == _DRAW_EXILE_FACE_UP
    )


def _match_per_player_static_reader(node, source_name: str) -> bool:
    if node.kind != "static_ability" or node.active_zone != "battlefield":
        return False
    match = _PER_PLAYER_EXILE_PLAY_STATIC.fullmatch(_normalize(node.text))
    if match is None:
        return False
    return _matches_source(
        match["source"], source_name, ("this artifact", "this enchantment", "this creature", "this permanent"),
    )


def _lower_draw_exile_pair(nodes, residuals, *, source_name, oracle_id, face_id,
                           capability_registry, capability_profile):
    producers = [node for node in nodes if _match_draw_exile_producer(node)]
    readers = [node for node in nodes if _match_per_player_static_reader(node, source_name)]
    if len(producers) != 1 or len(readers) != 1:
        return nodes
    (producer,) = producers
    (reader,) = readers
    producer_gate = _gate(
        LINKED_DRAW_EXILE_PLAY_DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    reader_gate = _gate(
        PERMISSION_PER_PLAYER_DRAW_DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    if (
        producer_gate.blockers or producer_gate.closure is None
        or reader_gate.blockers or reader_gate.closure is None
    ):
        return nodes
    binding = _binding_id(oracle_id, face_id, producer.span.line, reader.span.line)
    spec = LinkedExilePlaySpec(binding, per_player_same_turn=True)
    retired = set(producer.residual_ids).union(reader.residual_ids)
    residuals[:] = [value for value in residuals if value.residual_id not in retired]
    lowered = {
        producer.node_id: replace(
            producer,
            lowerable=True,
            exact=True,
            residual_ids=(),
            event="draw",
            event_condition=None,
            target_schema=None,
            effects=(),
            handlers=(linked_draw_exile_play_descriptor(binding),),
            template_id="linked-draw-exile-play-replacement-v1",
            capability_dependencies=producer_gate.capabilities,
            capability_closure=producer_gate.closure.reachable,
            capability_profile=producer_gate.closure.profile,
            capability_fingerprint=producer_gate.closure.fingerprint,
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            mechanics=("cr-607-linked-abilities", "cr-614-replacement-effects"),
        ),
        reader.node_id: replace(
            reader,
            lowerable=True,
            exact=True,
            residual_ids=(),
            event=LINKED_EXILE_PLAY_EVENT,
            event_condition=None,
            target_schema=None,
            effects=(),
            handlers=(spec.descriptor(),),
            template_id="linked-exile-play-per-player-turn-permission-v1",
            capability_dependencies=reader_gate.capabilities,
            capability_closure=reader_gate.closure.reachable,
            capability_profile=reader_gate.closure.profile,
            capability_fingerprint=reader_gate.closure.fingerprint,
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            mechanics=("cr-607-linked-abilities",),
        ),
    }
    return [lowered.get(node.node_id, node) for node in nodes]


def _lower_activated_exile_return_pair(nodes, residuals, *, source_name, oracle_id, face_id,
                                        capability_registry, capability_profile):
    exilers = [
        node for node in nodes
        if (
            node.kind == "activated_ability"
            and node.active_zone == "battlefield"
            and node.exact
            and node.event == "activate"
            and isinstance(node.target_schema, dict)
            and FrozenMap(node.target_schema) == OWN_BATTLEFIELD_PERMANENT_TARGET
            and tuple(node.effects) == ({"op": "exile_permanent", "card": "$target.0"},)
        )
    ]
    return_pattern = re.compile(
        r"return all cards exiled with (?P<source>[^.]+) to the battlefield under your control\."
    )
    returners = []
    for node in nodes:
        if (
            node.kind != "activated_ability"
            or node.active_zone != "battlefield"
            or node.exact
            or not isinstance(node.cost, dict)
            or node.cost.get("sacrifice_source") is not True
            or node.cost.get("uncompiled_costs")
        ):
            continue
        _cost_text, sep, effect_text = _normalize(node.text).partition(": ")
        if not sep:
            continue
        match = return_pattern.fullmatch(effect_text)
        if match is not None and _matches_source(
            match["source"], source_name, ("this artifact", "this permanent", "this enchantment", "this creature"),
        ):
            returners.append(node)
    if len(exilers) != 1 or len(returners) != 1:
        return nodes
    (exiler,) = exilers
    (returner,) = returners
    exile_gate = _gate(
        ACTIVATED_EXILE_DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    return_gate = _gate(
        ACTIVATED_RETURN_DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    if (
        exile_gate.blockers or exile_gate.closure is None
        or return_gate.blockers or return_gate.closure is None
    ):
        return nodes
    binding = _binding_id(oracle_id, face_id, exiler.span.line, returner.span.line)
    retired = set(returner.residual_ids)
    residuals[:] = [value for value in residuals if value.residual_id not in retired]
    lowered = {
        exiler.node_id: replace(
            exiler,
            effects=(linked_exile_activated_exile_effect(binding),),
            template_id="linked-exile-activated-own-permanent-v1",
            capability_dependencies=exile_gate.capabilities,
            capability_closure=exile_gate.closure.reachable,
            capability_profile=exile_gate.closure.profile,
            capability_fingerprint=exile_gate.closure.fingerprint,
            mechanics=tuple(dict.fromkeys((*exiler.mechanics, "cr-607-linked-abilities"))),
        ),
        returner.node_id: replace(
            returner,
            lowerable=True,
            exact=True,
            residual_ids=(),
            event="activate",
            event_condition=None,
            target_schema=None,
            effects=(linked_exile_activated_return_effect(binding),),
            handlers=(),
            template_id="linked-exile-activated-return-battlefield-v1",
            capability_dependencies=return_gate.capabilities,
            capability_closure=return_gate.closure.reachable,
            capability_profile=return_gate.closure.profile,
            capability_fingerprint=return_gate.closure.fingerprint,
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            mechanics=("cr-607-linked-abilities",),
        ),
    }
    return [lowered.get(node.node_id, node) for node in nodes]


def paired_linked_exile_play(nodes, residuals, *, source_name, oracle_id, face_id,
                             capability_registry, capability_profile):
    nodes = _lower_paired_nodes(
        nodes, residuals, source_name=source_name, oracle_id=oracle_id, face_id=face_id,
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    nodes = _lower_draw_exile_pair(
        nodes, residuals, source_name=source_name, oracle_id=oracle_id, face_id=face_id,
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    nodes = _lower_activated_exile_return_pair(
        nodes, residuals, source_name=source_name, oracle_id=oracle_id, face_id=face_id,
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    return _lower_etb_graveyard_play(
        nodes, residuals, source_name=source_name, oracle_id=oracle_id, face_id=face_id,
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
