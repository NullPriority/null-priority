"""Publish an authorized own-library search without exposing its cards."""

from contextlib import contextmanager

from ..library_search_model import COMMITTED_LIBRARY_SEARCH_VERSION
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap, thaw_value
from .event_subscriptions import event_has_capability_subscriber


LIBRARY_SEARCHED_EVENT = "library.searched"
OPPONENT_OWN_LIBRARY_SEARCH_CAPABILITY = "trigger.event.opponent_own_library_search"
OPPONENT_SEARCH_LIFE_DRAW_CAPABILITY = "trigger.result.opponent_own_library_search_life_draw"
OPPONENT_SEARCH_LIFE_DRAW_DEPENDENCIES = (
    OPPONENT_OWN_LIBRARY_SEARCH_CAPABILITY, OPPONENT_SEARCH_LIFE_DRAW_CAPABILITY,
    "life.change.effect", "zone.draw.library_to_hand",
)
OPPONENT_SEARCH_SACRIFICE_LIFE_CAPABILITY = "trigger.result.opponent_own_library_search_sacrifice_life"
OPPONENT_SEARCH_SACRIFICE_LIFE_DEPENDENCIES = (
    OPPONENT_OWN_LIBRARY_SEARCH_CAPABILITY, OPPONENT_SEARCH_SACRIFICE_LIFE_CAPABILITY,
    "choice.affected_player.fixed_sacrifice", "resolution.event_player.fixed_sacrifice",
    "life.change.effect", "trigger.placement.apnap", "zone.change.destination_replacement",
)
OPPONENT_OWN_LIBRARY_SEARCH_CONDITION = FrozenMap(
    {"field": "player", "op": "ne", "value": "$source.controller"}
)


def committed_library_searches_enabled(host):
    return getattr(host.state, "committed_library_search_version", None) == COMMITTED_LIBRARY_SEARCH_VERSION


def opponent_library_search_counter_draw_effects():
    return (
        {"op": "place_counters", "card": "$source.zone_object", "counter": "+1/+1",
         "amount": 1, "source": "$source"},
        {"op": "draw", "player": "$controller", "count": 1, "private": True},
    )


def opponent_library_search_life_draw_effects():
    return (
        {"op": "life", "player": "$controller", "delta": 1},
        {"op": "draw", "player": "$controller", "count": 1, "private": True},
    )


def opponent_library_search_sacrifice_life_effects():
    return (
        {"op": "choose_cards_apnap", "actor": "$controller", "players": ["$context.player"],
         "zone": "battlefield", "predicate": ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)).to_dict(),
         "count": 1, "then": "sacrifice", "prompt": "Choose a creature to sacrifice."},
        {"op": "life", "player": "$context.player", "delta": -10},
    )


def is_searcher_creature_sacrifice(effect):
    return (effect.get("op") == "choose_cards_apnap" and type(effect.get("count")) is int
            and FrozenMap(effect) == FrozenMap(opponent_library_search_sacrifice_life_effects()[0]))


def opponent_library_search_runtime_dependencies(program):
    declared = program.capability_dependencies
    if (program.event != LIBRARY_SEARCHED_EVENT
            and OPPONENT_OWN_LIBRARY_SEARCH_CAPABILITY not in declared
            and OPPONENT_SEARCH_LIFE_DRAW_CAPABILITY not in declared
            and OPPONENT_SEARCH_SACRIFICE_LIFE_CAPABILITY not in declared):
        return ()
    if ((program.event, program.active_zone) != (LIBRARY_SEARCHED_EVENT, "battlefield")
            or not program.ability_id.startswith("trigger:") or program.target_schema is not None
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or FrozenMap(program.event_condition or {}) != OPPONENT_OWN_LIBRARY_SEARCH_CONDITION):
        raise ValueError("An opponent search observer requires its original own-library event and result")
    effects = thaw_value(program.effects)
    if (effects == list(opponent_library_search_counter_draw_effects())
            and OPPONENT_SEARCH_LIFE_DRAW_CAPABILITY not in declared
            and OPPONENT_SEARCH_SACRIFICE_LIFE_CAPABILITY not in declared):
        return (OPPONENT_OWN_LIBRARY_SEARCH_CAPABILITY,)
    if (effects == list(opponent_library_search_life_draw_effects())
            and OPPONENT_SEARCH_SACRIFICE_LIFE_CAPABILITY not in declared
            and type(effects[0]["delta"]) is int and type(effects[1]["count"]) is int
            and type(effects[1]["private"]) is bool):
        return OPPONENT_SEARCH_LIFE_DRAW_DEPENDENCIES
    if (effects == list(opponent_library_search_sacrifice_life_effects())
            and OPPONENT_SEARCH_LIFE_DRAW_CAPABILITY not in declared
            and is_searcher_creature_sacrifice(effects[0]) and type(effects[1]["delta"]) is int):
        return OPPONENT_SEARCH_SACRIFICE_LIFE_DEPENDENCIES
    raise ValueError("An opponent search observer requires its original own-library event and result")


def _has_observer(host, searcher, owner):
    if searcher != owner or searcher not in host.active_seats:
        return False
    if event_has_capability_subscriber(
        host, LIBRARY_SEARCHED_EVENT, OPPONENT_OWN_LIBRARY_SEARCH_CAPABILITY,
    ):
        return True
    from ..semantic_runtime.draw_library_reverse_river_runtime import has_river_song_spoilers_observer
    return has_river_song_spoilers_observer(host, searcher)


def dispatch_own_library_search(host, *, searcher, owner):
    if _has_observer(host, searcher, owner):
        host._dispatch_semantic_event(LIBRARY_SEARCHED_EVENT, {"player": searcher})


def dispatch_committed_own_library_search(host, *, searcher, owner):
    if committed_library_searches_enabled(host):
        dispatch_own_library_search(host, searcher=searcher, owner=owner)


@contextmanager
def own_library_search_scope(host, *, searcher, owner):
    if not _has_observer(host, searcher, owner):
        yield
        return
    # Snapshot observers before changing the searched cards. A deferred
    # replacement choice rolls back discovery along with the attempted move.
    with host.transaction():
        host._dispatch_semantic_event(LIBRARY_SEARCHED_EVENT, {"player": searcher})
        yield


@contextmanager
def committed_own_library_search_batch(host, *, searchers):
    """Snapshot eligible observers before a simultaneous search result commits."""
    if not committed_library_searches_enabled(host):
        yield
        return
    actors = tuple(seat for seat in searchers if seat in host.active_seats)
    if not actors or not event_has_capability_subscriber(
        host, LIBRARY_SEARCHED_EVENT, OPPONENT_OWN_LIBRARY_SEARCH_CAPABILITY,
    ):
        yield
        return
    with host.transaction():
        for seat in actors:
            host._dispatch_semantic_event(LIBRARY_SEARCHED_EVENT, {"player": seat})
        yield
