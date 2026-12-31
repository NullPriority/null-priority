"""CR 608.2h one-time game-info queries, audited LKI snapshots, and actor attribution."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any, Callable, Mapping

from .context import SemanticNodeError

if TYPE_CHECKING:
    from .values import SemanticValueHost


class InformationSourceKind(str, Enum):
    """Provenance of information returned for a CR 608.2h game-info query."""

    CURRENT = "current"
    LAST_KNOWN = "last_known"
    HIDDEN_WITHHELD = "hidden_withheld"


def _freeze_info_value(value: Any) -> Any:
    from ..replacement.immutable import freeze_value

    if isinstance(value, Mapping):
        return freeze_value(dict(value))
    if isinstance(value, list):
        return tuple(_freeze_info_value(item) for item in value)
    if isinstance(value, set):
        return frozenset(_freeze_info_value(item) for item in value)
    return value


def _require_nonempty_str(value: Any, label: str) -> str:
    if type(value) is not str or not value.strip():
        raise SemanticNodeError(f"{label} must be a nonempty string")
    return value


@dataclass(frozen=True, slots=True)
class GameInfoQuerySpec:
    """CR 608.2h: typed query evaluated once when an effect is applied."""

    query_id: str
    object_id: str | None = None
    logical_object_id: str | None = None
    expected_zone: str | None = None
    moved_to_hidden: bool = False
    fields: tuple[str, ...] = ()
    as_actor: bool = False

    def __post_init__(self) -> None:
        _require_nonempty_str(self.query_id, "Game-info query_id")
        if self.object_id is None:
            if self.logical_object_id is not None:
                raise SemanticNodeError("logical_object_id requires object_id")
            if self.as_actor:
                raise SemanticNodeError("as_actor attribution requires object_id")
            if self.moved_to_hidden:
                raise SemanticNodeError("moved_to_hidden requires object_id")
        else:
            _require_nonempty_str(self.object_id, "Game-info object_id")
            if self.logical_object_id is not None:
                _require_nonempty_str(self.logical_object_id, "Game-info logical_object_id")
        if self.expected_zone is not None:
            _require_nonempty_str(self.expected_zone, "Game-info expected_zone")
        if type(self.moved_to_hidden) is not bool:
            raise SemanticNodeError("Game-info moved_to_hidden must be a boolean")
        if type(self.as_actor) is not bool:
            raise SemanticNodeError("Game-info as_actor must be a boolean")
        if not isinstance(self.fields, (tuple, list)):
            raise SemanticNodeError("Game-info fields must be a sequence of strings")
        normalized: list[str] = []
        seen: set[str] = set()
        for field_name in self.fields:
            _require_nonempty_str(field_name, "Game-info field name")
            if field_name not in seen:
                seen.add(field_name)
                normalized.append(field_name)
        object.__setattr__(self, "fields", tuple(normalized))

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "one_time_game_info",
            "schema_version": 1,
            "query_id": self.query_id,
            "object_id": self.object_id,
            "logical_object_id": self.logical_object_id,
            "expected_zone": self.expected_zone,
            "moved_to_hidden": self.moved_to_hidden,
            "fields": list(self.fields),
            "as_actor": self.as_actor,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> GameInfoQuerySpec:
        expected_keys = {
            "kind",
            "schema_version",
            "query_id",
            "object_id",
            "logical_object_id",
            "expected_zone",
            "moved_to_hidden",
            "fields",
            "as_actor",
        }
        if not isinstance(value, Mapping) or set(value) != expected_keys:
            raise SemanticNodeError("Malformed one_time_game_info query spec")
        if value["kind"] != "one_time_game_info" or type(value["schema_version"]) is not int or value["schema_version"] != 1:
            raise SemanticNodeError("Unsupported one_time_game_info schema version")
        return cls(
            query_id=value["query_id"],
            object_id=value["object_id"],
            logical_object_id=value["logical_object_id"],
            expected_zone=value["expected_zone"],
            moved_to_hidden=value["moved_to_hidden"],
            fields=tuple(value["fields"]) if isinstance(value["fields"], (list, tuple)) else value["fields"],
            as_actor=value["as_actor"],
        )


@dataclass(frozen=True, slots=True)
class OneTimeGameInfoResult:
    """CR 608.2h: audited immutable result of a single game-info evaluation."""

    query_id: str
    source_kind: InformationSourceKind
    value: Any
    logical_object_id: str | None = None
    zone: str | None = None
    actor_object_id: str | None = None
    actor_logical_object_id: str | None = None
    actor_is_last_known: bool = False

    @property
    def used_lki(self) -> bool:
        return self.source_kind is InformationSourceKind.LAST_KNOWN

    def to_dict(self) -> dict[str, Any]:
        from ..replacement.immutable import thaw_value

        return {
            "query_id": self.query_id,
            "source_kind": self.source_kind.value,
            "value": thaw_value(self.value),
            "logical_object_id": self.logical_object_id,
            "zone": self.zone,
            "actor_object_id": self.actor_object_id,
            "actor_logical_object_id": self.actor_logical_object_id,
            "actor_is_last_known": self.actor_is_last_known,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> OneTimeGameInfoResult:
        expected_keys = {
            "query_id",
            "source_kind",
            "value",
            "logical_object_id",
            "zone",
            "actor_object_id",
            "actor_logical_object_id",
            "actor_is_last_known",
        }
        if not isinstance(data, Mapping) or set(data) != expected_keys:
            raise SemanticNodeError("Malformed OneTimeGameInfoResult payload")
        try:
            source_kind = InformationSourceKind(data["source_kind"])
        except ValueError as exc:
            raise SemanticNodeError(f"Unknown information source kind: {data['source_kind']!r}") from exc
        if type(data["actor_is_last_known"]) is not bool:
            raise SemanticNodeError("actor_is_last_known must be a boolean")
        return cls(
            query_id=_require_nonempty_str(data["query_id"], "query_id"),
            source_kind=source_kind,
            value=_freeze_info_value(data["value"]),
            logical_object_id=data["logical_object_id"],
            zone=data["zone"],
            actor_object_id=data["actor_object_id"],
            actor_logical_object_id=data["actor_logical_object_id"],
            actor_is_last_known=data["actor_is_last_known"],
        )


@dataclass(frozen=True, slots=True)
class ObjectActionActor:
    """CR 608.2h / 113.7a: object acting as it exists or most recently existed."""

    object_id: str
    logical_object_id: str | None
    source_kind: InformationSourceKind
    is_last_known: bool
    info: Any


class OneTimeGameInfoCache:
    """CR 608.2h: ensures each game-info query is evaluated only once per effect."""

    def __init__(self, initial: Mapping[str, OneTimeGameInfoResult] | None = None) -> None:
        self._entries: dict[str, OneTimeGameInfoResult] = {}
        if initial is not None:
            for key, result in initial.items():
                _require_nonempty_str(key, "Cache query_id")
                if not isinstance(result, OneTimeGameInfoResult) or result.query_id != key:
                    raise SemanticNodeError("Invalid initial cache entry")
                self._entries[key] = result

    def evaluate(
        self,
        query_id: str,
        evaluator: Callable[[], OneTimeGameInfoResult],
    ) -> OneTimeGameInfoResult:
        _require_nonempty_str(query_id, "Cache query_id")
        if query_id in self._entries:
            return self._entries[query_id]
        result = evaluator()
        if not isinstance(result, OneTimeGameInfoResult) or result.query_id != query_id:
            raise SemanticNodeError("One-time query evaluator returned mismatched result")
        self._entries[query_id] = result
        return result

    def get(self, query_id: str) -> OneTimeGameInfoResult | None:
        return self._entries.get(query_id)

    def keys(self) -> tuple[str, ...]:
        return tuple(self._entries.keys())

    def to_dict(self) -> dict[str, dict[str, Any]]:
        return {key: result.to_dict() for key, result in sorted(self._entries.items())}

    @classmethod
    def from_dict(cls, data: Mapping[str, Mapping[str, Any]]) -> OneTimeGameInfoCache:
        if not isinstance(data, Mapping):
            raise SemanticNodeError("Expected mapping for OneTimeGameInfoCache")
        return cls({
            key: OneTimeGameInfoResult.from_dict(entry)
            for key, entry in data.items()
        })


def _extract_object_snapshot_dict(
    host: SemanticValueHost,
    card: Any,
    *,
    is_public: bool,
) -> dict[str, Any]:
    from ..replacement.immutable import FrozenMap

    base: dict[str, Any] = {
        "object_id": str(card.object_id),
        "logical_object_id": str(card.logical_object_id),
        "ref": str(card.ref),
        "owner": str(card.owner),
        "zone": str(card.zone),
        "zone_change_counter": int(card.zone_change_counter),
        "known_to_actor": is_public,
    }
    if not is_public:
        return base
    effective: Mapping[str, Any] = {}
    if hasattr(host, "_effective_card_data"):
        raw_eff = host._effective_card_data(card)
        if isinstance(raw_eff, Mapping):
            effective = raw_eff
    from ..object_query import exact_numeric_characteristic

    eff_power = exact_numeric_characteristic(card, effective, "power")
    eff_toughness = exact_numeric_characteristic(card, effective, "toughness")
    base.update({
        "controller": getattr(card, "controller", None),
        "tapped": bool(getattr(card, "tapped", False)),
        "phased_out": bool(getattr(card, "phased_out", False)),
        "face_down": getattr(card, "face_down", False) is True,
        "counters": FrozenMap(dict(getattr(card, "counters", {}) or {})),
        "name": effective.get("name", getattr(card, "printed_name", None)),
        "type_line": str(effective.get("type_line") or ""),
        "mana_value": float(effective.get("mana_value", effective.get("cmc", 0)) or 0),
        "colors": tuple(str(c).upper() for c in effective.get("colors", ())),
        "keywords": tuple(str(k).casefold() for k in effective.get("keywords", ())),
        "power": eff_power if eff_power is not None else effective.get("power"),
        "toughness": eff_toughness if eff_toughness is not None else effective.get("toughness"),
    })
    return base


def capture_object_lki(
    host: SemanticValueHost,
    card: Any,
    *,
    fields: tuple[str, ...] | None = None,
) -> Any:
    """CR 608.2h: capture an audited immutable LKI snapshot of a public object."""
    from ..replacement.immutable import FrozenMap
    from ..zone_transition_model import PUBLIC_ZONES

    if card is None:
        raise SemanticNodeError("Cannot capture LKI for missing object")
    is_public = (
        getattr(card, "zone", None) in PUBLIC_ZONES
        and getattr(card, "face_down", False) is not True
    )
    snapshot = _extract_object_snapshot_dict(host, card, is_public=is_public)
    if fields:
        for field_name in fields:
            _require_nonempty_str(field_name, "LKI field name")
        snapshot = {k: v for k, v in snapshot.items() if k in fields or k in ("object_id", "logical_object_id", "zone", "known_to_actor")}
    return FrozenMap(snapshot)


def _lookup_lki_from_item(item: Any, spec: GameInfoQuerySpec) -> Mapping[str, Any] | None:
    if item is None:
        return None
    context = getattr(item, "context", None)
    if not isinstance(context, Mapping):
        return None
    object_lki = context.get("object_lki")
    if isinstance(object_lki, Mapping):
        if spec.logical_object_id is not None and spec.logical_object_id in object_lki:
            entry = object_lki[spec.logical_object_id]
            if isinstance(entry, Mapping):
                return entry
        if spec.object_id is not None and spec.object_id in object_lki:
            entry = object_lki[spec.object_id]
            if isinstance(entry, Mapping):
                return entry
    target_snapshots = context.get("target_snapshots")
    if isinstance(target_snapshots, Mapping):
        for entry in target_snapshots.values():
            if not isinstance(entry, Mapping):
                continue
            if entry.get("object_id") != spec.object_id:
                continue
            if spec.logical_object_id is not None:
                entry_logical = entry.get("logical_object_id")
                if entry_logical is None and type(entry.get("zone_change_counter")) is int:
                    entry_logical = f"{entry['object_id']}@{entry['zone_change_counter']}"
                if entry_logical != spec.logical_object_id:
                    continue
            return entry
    return None


def _project_info_fields(data: Mapping[str, Any], fields: tuple[str, ...]) -> Any:
    if not fields:
        return _freeze_info_value(data)
    return _freeze_info_value({key: data[key] for key in fields if key in data})


def resolve_one_time_game_info(
    host: SemanticValueHost,
    spec: GameInfoQuerySpec,
    *,
    item: Any = None,
    lki_snapshot: Mapping[str, Any] | None = None,
    cache: OneTimeGameInfoCache | None = None,
    evaluator: Callable[[SemanticValueHost], Any] | None = None,
) -> OneTimeGameInfoResult:
    """CR 608.2h: resolve a game-info query once using current public info or audited LKI."""
    if not isinstance(spec, GameInfoQuerySpec):
        raise SemanticNodeError("Expected a GameInfoQuerySpec")

    def _compute() -> OneTimeGameInfoResult:
        from ..zone_transition_model import HIDDEN_ZONES, PUBLIC_ZONES

        # Game-wide query (e.g. number of creatures on the battlefield).
        if spec.object_id is None:
            if evaluator is None:
                raise SemanticNodeError("Game-wide one-time query requires an evaluator")
            return OneTimeGameInfoResult(
                query_id=spec.query_id,
                source_kind=InformationSourceKind.CURRENT,
                value=_freeze_info_value(evaluator(host)),
            )

        card = host.state.cards.get(spec.object_id)
        expected_zone = spec.expected_zone
        in_expected_public = False
        if card is not None and not spec.moved_to_hidden:
            same_logical = (
                spec.logical_object_id is None
                or card.logical_object_id == spec.logical_object_id
            )
            zone_ok = (
                (card.zone == expected_zone and expected_zone in PUBLIC_ZONES)
                if expected_zone is not None
                else card.zone in PUBLIC_ZONES
            )
            visible_active = (
                getattr(card, "face_down", False) is not True
                and getattr(card, "phased_out", False) is not True
            )
            in_expected_public = same_logical and zone_ok and visible_active

        if in_expected_public:
            current_dict = _extract_object_snapshot_dict(host, card, is_public=True)
            value = (
                _freeze_info_value(evaluator(host))
                if evaluator is not None
                else _project_info_fields(current_dict, spec.fields)
            )
            return OneTimeGameInfoResult(
                query_id=spec.query_id,
                source_kind=InformationSourceKind.CURRENT,
                value=value,
                logical_object_id=current_dict["logical_object_id"],
                zone=current_dict["zone"],
                actor_object_id=current_dict["object_id"] if spec.as_actor else None,
                actor_logical_object_id=current_dict["logical_object_id"] if spec.as_actor else None,
                actor_is_last_known=False,
            )

        # Object left expected public zone, changed incarnation, phased out,
        # became face-down, or was moved from a public zone to a hidden zone:
        # consult audited LKI without leaking hidden-zone state.
        candidate_lki = lki_snapshot if lki_snapshot is not None else _lookup_lki_from_item(item, spec)
        if candidate_lki is not None:
            if not isinstance(candidate_lki, Mapping):
                raise SemanticNodeError("Malformed LKI snapshot")
            lki_oid = candidate_lki.get("object_id")
            if lki_oid is not None and lki_oid != spec.object_id:
                raise SemanticNodeError("LKI snapshot object_id does not match query")
            lki_logical = candidate_lki.get("logical_object_id")
            if lki_logical is None and type(candidate_lki.get("zone_change_counter")) is int and lki_oid is not None:
                lki_logical = f"{lki_oid}@{candidate_lki['zone_change_counter']}"
            if spec.logical_object_id is not None and lki_logical is not None and lki_logical != spec.logical_object_id:
                raise SemanticNodeError("LKI snapshot logical_object_id does not match query")
            if candidate_lki.get("known_to_actor") is False:
                return OneTimeGameInfoResult(
                    query_id=spec.query_id,
                    source_kind=InformationSourceKind.HIDDEN_WITHHELD,
                    value=None,
                    logical_object_id=lki_logical,
                    zone=candidate_lki.get("zone"),
                )
            return OneTimeGameInfoResult(
                query_id=spec.query_id,
                source_kind=InformationSourceKind.LAST_KNOWN,
                value=_project_info_fields(candidate_lki, spec.fields),
                logical_object_id=lki_logical,
                zone=candidate_lki.get("zone"),
                actor_object_id=(spec.object_id if spec.as_actor else None),
                actor_logical_object_id=(lki_logical if spec.as_actor else None),
                actor_is_last_known=spec.as_actor,
            )

        # No audited LKI available: withhold hidden info, or fail closed if departed.
        if card is not None and (
            card.zone in HIDDEN_ZONES
            or getattr(card, "face_down", False) is True
            or spec.moved_to_hidden
        ):
            return OneTimeGameInfoResult(
                query_id=spec.query_id,
                source_kind=InformationSourceKind.HIDDEN_WITHHELD,
                value=None,
                logical_object_id=None,
                zone=None,
            )
        raise SemanticNodeError(
            f"No audited last-known information available for {spec.object_id!r}"
        )

    if cache is not None:
        return cache.evaluate(spec.query_id, _compute)
    return _compute()


def resolve_object_action_actor(
    host: SemanticValueHost,
    spec: GameInfoQuerySpec,
    *,
    item: Any = None,
    lki_snapshot: Mapping[str, Any] | None = None,
    cache: OneTimeGameInfoCache | None = None,
) -> ObjectActionActor:
    """CR 608.2h / 113.7a: resolve the object performing an action as it exists or last existed."""
    if not isinstance(spec, GameInfoQuerySpec) or spec.object_id is None:
        raise SemanticNodeError("Object action attribution requires a specific-object query")
    actor_spec = GameInfoQuerySpec(
        query_id=spec.query_id,
        object_id=spec.object_id,
        logical_object_id=spec.logical_object_id,
        expected_zone=spec.expected_zone,
        moved_to_hidden=spec.moved_to_hidden,
        fields=spec.fields,
        as_actor=True,
    )
    result = resolve_one_time_game_info(
        host,
        actor_spec,
        item=item,
        lki_snapshot=lki_snapshot,
        cache=cache,
    )
    if result.source_kind is InformationSourceKind.HIDDEN_WITHHELD:
        raise SemanticNodeError("Cannot attribute an action to an unrecorded hidden object")
    return ObjectActionActor(
        object_id=result.actor_object_id or spec.object_id,
        logical_object_id=result.actor_logical_object_id,
        source_kind=result.source_kind,
        is_last_known=result.actor_is_last_known,
        info=result.value,
    )


__all__ = [
    "GameInfoQuerySpec",
    "InformationSourceKind",
    "ObjectActionActor",
    "OneTimeGameInfoCache",
    "OneTimeGameInfoResult",
    "capture_object_lki",
    "resolve_object_action_actor",
    "resolve_one_time_game_info",
]
