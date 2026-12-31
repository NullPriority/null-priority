"""Lazy-init dict/list mutators for player stats, state/card annotations, and card counters.

True leaf module: imports no other ``quorune.semantic_runtime`` modules.
Preserves exact ``isinstance``, ``is None``, ``setdefault``, live-bucket identity,
assignment-failure propagation, and ``pstate=`` / ``player_state=`` keyword contracts.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    """Ensure ``pstate.stats`` is a ``dict`` and ``stats[key]`` is a ``list`` (live-bucket safe)."""
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    entry = stats.get(key)
    if not isinstance(entry, list):
        entry = []
        stats[key] = entry
    return entry


def ensure_stats_list_for_player(player_state: Any, key: str) -> list[dict[str, Any]]:
    """Wrapper preserving the ``player_state=`` keyword contract of :func:`ensure_stats_list`."""
    return ensure_stats_list(player_state, key)


def ensure_stats_list_setdefault(player_state: Any, key: str) -> list[dict[str, Any]]:
    """Ensure ``player_state.stats`` (if ``None``) and ``stats.setdefault(key, [])`` as a ``list``."""
    stats = getattr(player_state, "stats", None)
    if stats is None:
        stats = {}
        setattr(player_state, "stats", stats)
    bucket = stats.setdefault(key, [])
    if not isinstance(bucket, list):
        bucket = []
        stats[key] = bucket
    return bucket


def ensure_stats_list_if_none(player_state: Any, key: str) -> list[dict[str, Any]]:
    """Ensure ``player_state.stats`` (if ``None``) and ``stats[key]`` is a ``list`` via ``get``."""
    stats = getattr(player_state, "stats", None)
    if stats is None:
        stats = {}
        player_state.stats = stats
    bucket = stats.get(key)
    if not isinstance(bucket, list):
        bucket = []
        stats[key] = bucket
    return bucket


def ensure_stats_dict(pstate: Any, key: str) -> dict[str, Any]:
    """Ensure ``pstate.stats`` is a ``dict`` and ``stats[key]`` is a ``dict``."""
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    entry = stats.get(key)
    if not isinstance(entry, dict):
        entry = {}
        stats[key] = entry
    return entry


def ensure_stats_dict_if_none(player_state: Any, key: str) -> dict[str, Any]:
    """Ensure ``player_state.stats`` (if ``None``) and ``stats[key]`` is a ``dict``."""
    stats = getattr(player_state, "stats", None)
    if stats is None:
        stats = {}
        setattr(player_state, "stats", stats)
    bucket = stats.get(key)
    if not isinstance(bucket, dict):
        bucket = {}
        stats[key] = bucket
    return bucket


def ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    """Ensure ``state.annotations`` is a ``list``, replacing non-list values with ``[]``."""
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        return anns
    anns = []
    setattr(state, "annotations", anns)
    return anns


def ensure_annotations_list_copy(state: Any) -> list[dict[str, Any]]:
    """Ensure ``state.annotations`` is a ``list``, copying truthy non-list iterables."""
    annotations = getattr(state, "annotations", None)
    if not isinstance(annotations, list):
        annotations = list(annotations or ())
        state.annotations = annotations
    return annotations


def ensure_card_annotations_dict(card: Any) -> dict[str, Any]:
    """Ensure ``card.annotations`` is a ``dict``, copying existing ``Mapping`` values."""
    anns = getattr(card, "annotations", None)
    if not isinstance(anns, dict):
        anns = dict(anns) if isinstance(anns, Mapping) else {}
        card.annotations = anns
    return anns


def ensure_counters_dict(card: Any) -> dict[str, int]:
    """Ensure ``card.counters`` is a ``dict``, copying existing ``Mapping`` values."""
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = dict(counters) if isinstance(counters, Mapping) else {}
        card.counters = counters
    return counters


__all__ = [
    "ensure_annotations_list",
    "ensure_annotations_list_copy",
    "ensure_card_annotations_dict",
    "ensure_counters_dict",
    "ensure_stats_dict",
    "ensure_stats_dict_if_none",
    "ensure_stats_list",
    "ensure_stats_list_for_player",
    "ensure_stats_list_if_none",
    "ensure_stats_list_setdefault",
]
