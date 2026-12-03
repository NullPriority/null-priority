"""Explicit role separation for mandatory unqualified target-library exile searches."""
from collections.abc import Mapping
from dataclasses import dataclass
from ..replacement.immutable import FrozenMap
from ..errors import GameRuleError
from ..public_library_piles_model import is_public_search_split
from ..library_search_model import (
    TARGET_NAME_MULTIZONE_EXILE_VERSION, TARGET_OPPONENT_EXILE_LIFE_SEARCH_VERSION,
    TARGET_OPPONENT_PRIVATE_PLAY_SEARCH_VERSION,
)
from .library_selection import LibrarySelectionObjectIdentity


class TargetedLibrarySearchError(GameRuleError, ValueError):
    """A targeted private search cannot legally begin or resume."""

TARGET_LIBRARY_EXILE_CAPABILITY = 'library.search.targeted_fixed_exile'
TARGET_LIBRARY_EXILE_VERSION = 9
TARGETED_CREATURE_ENTRY_FIELD = "targeted_library_creature_entry_version"
TARGETED_CREATURE_ENTRY_CAPABILITY = "library.search.targeted_creature_entry"
TARGETED_CREATURE_ENTRY_MECHANIC = "targeted-library-creature-entry"
PRIVATE_TARGET_LIBRARY_PLAY_CAPABILITY = "library.search.target_opponent_private_exile_play"
TARGET_OPPONENT_EXILE_LIFE_CAPABILITY = "library.search.target_opponent_exile_mana_value_life"
OPPONENT_LIBRARY_EXILE_SEARCH_CAPABILITIES = {
    TARGET_OPPONENT_PRIVATE_PLAY_SEARCH_VERSION: PRIVATE_TARGET_LIBRARY_PLAY_CAPABILITY,
    TARGET_OPPONENT_EXILE_LIFE_SEARCH_VERSION: TARGET_OPPONENT_EXILE_LIFE_CAPABILITY,
}
TARGET_FIXED_LIBRARY_EXILE_VERSIONS = frozenset({
    TARGET_LIBRARY_EXILE_VERSION, *OPPONENT_LIBRARY_EXILE_SEARCH_CAPABILITIES,
})
TARGET_NAME_MULTIZONE_EXILE_CAPABILITY = "library.search.target_name_multizone_exile"
TARGET_NAME_MULTIZONE_CAPTURE = "_target_name_exile_capture"
_TARGET_NAME_MULTIZONE_MATCHES = "_target_name_exile_matches"
_TARGET_NAME_MULTIZONE_ZONES = ("graveyard", "hand", "library")
_TARGET_NAME_MULTIZONE_QUALIFIERS = frozenset(("artifact", "nonblack creature", "nonbasic land", "enchantment"))


@dataclass(frozen=True, slots=True)
class TargetNameMultizoneExileSpec:
    qualifier: str

    def __post_init__(self):
        if type(self.qualifier) is not str or self.qualifier not in _TARGET_NAME_MULTIZONE_QUALIFIERS:
            raise TargetedLibrarySearchError("Name exile requires a closed permanent target")

    def target_schema(self):
        schema = {"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
                  "types_any": [self.qualifier.split()[-1]]}
        if self.qualifier == "nonblack creature":
            schema["colors_none"] = ["B"]
        elif self.qualifier == "nonbasic land":
            schema["supertypes_none"] = ["basic"]
        return schema

    def effect(self, *, searching_player="$controller", target="$target.0"):
        return {"op": "search", "schema_version": TARGET_NAME_MULTIZONE_EXILE_VERSION,
                "searching_player": searching_player, "name_target": target, "target_qualifier": self.qualifier}

    @classmethod
    def from_effect(cls, effect, *, actor=None):
        if not isinstance(effect, Mapping):
            raise TargetedLibrarySearchError("Name exile requires its exact typed instruction")
        if type(effect.get("schema_version")) is not int:
            raise TargetedLibrarySearchError("Name exile requires its explicit version")
        target = "$target.0" if actor is None else effect.get("name_target")
        searcher = "$controller" if actor is None else actor
        spec = cls(effect.get("target_qualifier"))
        if (type(target) is not str or not target or (actor is not None and target.startswith("$"))
                or FrozenMap(effect) != FrozenMap(spec.effect(searching_player=searcher, target=target))):
            raise TargetedLibrarySearchError("Name exile requires its original resolving controller and target")
        return spec

    def capabilities(self):
        shared = (
            TARGET_NAME_MULTIZONE_EXILE_CAPABILITY, "library.search.fixed_counted",
            "library.search.restriction.static", "zone.change.destination_replacement",
            "permanent.exile.effect", "target.revalidate_resolution",
        )
        if self.qualifier in {"nonblack creature", "nonbasic land"}:
            return (*shared, "target.permanent.characteristic_predicate")
        return shared


def _target_name_search_effect(actor, owner, capture, zones):
    return {
        "op": "search", "schema_version": TARGET_NAME_MULTIZONE_EXILE_VERSION,
        "searching_player": actor, "library_player": owner,
        "zone": list(zones), "selector": {},
        "count": {"minimum": 0, "maximum": "all_eligible"}, "optional": True,
        "destination": "exile", "reveal": False, "shuffle_after": True,
        TARGET_NAME_MULTIZONE_CAPTURE: capture,
    }


def prepare_target_name_multizone_exile(host, item, effect):
    from ..carddb_characteristics import public_object_rules_names
    from .library_selection import LibrarySelectionObjectIdentity

    actor = item.controller
    TargetNameMultizoneExileSpec.from_effect(effect, actor=actor)
    target = host._resolve_object(actor, effect["name_target"], zones={"battlefield"})
    if target.phased_out:
        raise TargetedLibrarySearchError("The original name-exile target is unavailable")
    names = public_object_rules_names(target, host._effective_card_data(target), host.card_record(target))
    capture = {
        "target": LibrarySelectionObjectIdentity(target.object_id, target.logical_object_id, target.ref).to_dict(),
        "names": sorted(set(names)), "stack": item.ref,
    }
    return (
        {"op": "exile_permanent", "card": target.ref},
        _target_name_search_effect(actor, target.controller, capture, _TARGET_NAME_MULTIZONE_ZONES),
    )


def _target_name_multizone_scope(effect, actor):
    from .library_selection import LibrarySelectionObjectIdentity

    base = {key: value for key, value in effect.items()
            if key not in _SEARCH_RESUME_FIELDS | {_TARGET_NAME_MULTIZONE_MATCHES}}
    capture = base.get(TARGET_NAME_MULTIZONE_CAPTURE)
    zones = base.get("zone")
    owner = base.get("library_player")
    if (not isinstance(capture, Mapping) or set(capture) != {"target", "names", "stack"}
            or type(capture.get("stack")) is not str or not capture["stack"]
            or not isinstance(zones, (list, tuple))
            or tuple(zones) not in (_TARGET_NAME_MULTIZONE_ZONES, _TARGET_NAME_MULTIZONE_ZONES[:-1])
            or any(type(value) is not str or not value or value.startswith("$") for value in (actor, owner))):
        raise TargetedLibrarySearchError("The bound name search lost its original scope")
    names = capture["names"]
    if (not isinstance(names, (list, tuple)) or any(type(name) is not str or not name for name in names)
            or tuple(names) != tuple(sorted(set(names)))):
        raise TargetedLibrarySearchError("The bound name search requires current canonical rules names")
    try:
        LibrarySelectionObjectIdentity.from_dict(capture["target"])
    except (TypeError, ValueError, KeyError) as exc:
        raise TargetedLibrarySearchError("The captured name-search target identity is malformed") from exc
    if (type(base.get("schema_version")) is not int or base.get("optional") is not True
            or base.get("shuffle_after") is not True or base.get("reveal") is not False
            or not isinstance(base.get("count"), Mapping) or type(base["count"].get("minimum")) is not int
            or FrozenMap(base) != FrozenMap(_target_name_search_effect(actor, owner, capture, zones))):
        raise TargetedLibrarySearchError("The bound name search changed its actor, disposition or shuffle")
    return owner, tuple(zones), tuple(names), capture["stack"]


def validate_bound_target_name_multizone_search(effect):
    _target_name_multizone_scope(effect, effect.get("searching_player"))


def _target_name_multizone_entries(host, actor, effect):
    from ..carddb_characteristics import library_card_rules_names
    from .library_search_rules import library_search_constraint, library_search_object_ids
    from .library_selection import LibrarySelectionObjectIdentity

    owner, zones, names, _stack = _target_name_multizone_scope(effect, actor)
    if actor not in host.state.active_seats() or owner not in host.state.active_seats():
        raise TargetedLibrarySearchError("Name search requires its active searcher and target controller")
    expected = _TARGET_NAME_MULTIZONE_ZONES
    if library_search_constraint(host, actor).prohibited:
        expected = expected[:-1]
    if zones != expected:
        raise TargetedLibrarySearchError("The authorized name-search window changed")
    names = frozenset(names)
    entries = []
    for zone in zones:
        for object_id in library_search_object_ids(host, owner, zone, searching_player=actor):
            card = host.state.cards[object_id]
            record = host.card_record(card)
            if card.zone != zone or card.owner != owner:
                raise TargetedLibrarySearchError("A name search card left the instructed zone or player")
            if record is not None and not names.isdisjoint(library_card_rules_names(record)):
                identity = LibrarySelectionObjectIdentity(card.object_id, card.logical_object_id, card.ref)
                entries.append({"zone": zone, "identity": identity.to_dict()})
    return tuple(entries)


def bind_target_name_multizone_search(host, actor, effect, stack_ref):
    from .library_search_rules import library_search_constraint

    _, zones, _, stack = _target_name_multizone_scope(effect, actor)
    if (_TARGET_NAME_MULTIZONE_MATCHES in effect or _SEARCH_RESUME_FIELDS & set(effect)
            or zones != _TARGET_NAME_MULTIZONE_ZONES or stack != stack_ref):
        raise TargetedLibrarySearchError("A fresh name search must follow its original target exile")
    if library_search_constraint(host, actor).prohibited:
        effect = {**effect, "zone": list(zones[:-1])}
    return {**effect, _TARGET_NAME_MULTIZONE_MATCHES: _target_name_multizone_entries(host, actor, effect)}


def bind_resolving_targeted_library_search(host, item, effect, *, actor):
    """Bind the applicable version without sharing its original actor authority."""
    if is_targeted_library_creature_entry(effect):
        require_targeted_library_creature_entry(host, item, effect, actor)
        return bind_targeted_library_exile(host, actor, effect)
    if effect.get("schema_version") != TARGET_NAME_MULTIZONE_EXILE_VERSION:
        version = effect.get("schema_version")
        if version == TARGET_OPPONENT_PRIVATE_PLAY_SEARCH_VERSION:
            require_private_target_library_play(host, item, effect, actor)
        elif version == TARGET_OPPONENT_EXILE_LIFE_SEARCH_VERSION:
            require_opponent_target_library_search(host, item, effect, actor)
        return bind_targeted_library_exile(host, actor, effect)
    if actor != item.controller:
        raise GameRuleError("The private name search changed its resolving controller")
    return bind_target_name_multizone_search(host, actor, effect, item.ref)


def _target_name_multizone_card_groups(host, actor, effect):
    current = _target_name_multizone_entries(host, actor, effect)
    raw = effect.get(_TARGET_NAME_MULTIZONE_MATCHES)
    if not isinstance(raw, (list, tuple)) or FrozenMap({"entries": raw}) != FrozenMap({"entries": current}):
        raise TargetedLibrarySearchError("The captured public and hidden name candidates changed")
    mandatory, optional = [], []
    for row in current:
        card = host.state.cards[row["identity"]["object_id"]]
        (mandatory if row["zone"] == "graveyard" else optional).append(card)
    return tuple(mandatory), tuple(optional)


def target_name_multizone_search_view(host, actor, effect):
    from .library_search_rules import library_search_object_ids

    owner, zones, _, _ = _target_name_multizone_scope(effect, actor)
    result = {}
    for zone, field in (("hand", "searched_hand"), ("library", "search_window")):
        if zone in zones:
            cards = (host.state.cards[oid] for oid in library_search_object_ids(host, owner, zone, searching_player=actor))
            result[field] = [{"id": card.ref, "name": card.printed_name} for card in cards]
    return result


@dataclass(frozen=True, slots=True)
class TargetLibraryExileSpec:
    count: int
    schema_version: int = TARGET_LIBRARY_EXILE_VERSION

    def __post_init__(self):
        if (type(self.schema_version) is not int
                or self.schema_version not in TARGET_FIXED_LIBRARY_EXILE_VERSIONS
                or type(self.count) is not int or self.count < 1 or self.opponent_only and self.count != 1):
            raise ValueError("Target-library exile requires its exact version and fixed count")

    @property
    def private_play(self):
        return self.schema_version == TARGET_OPPONENT_PRIVATE_PLAY_SEARCH_VERSION

    @property
    def opponent_only(self):
        return self.schema_version in OPPONENT_LIBRARY_EXILE_SEARCH_CAPABILITIES

    def target_schema(self):
        schema = {'zones': ['player'], 'categories': ['player'], 'count': 1}
        if self.opponent_only:
            schema["player_relation"] = "opponent"
        return schema

    def effect(self, *, searching_player='$controller', library_player='$target.0'):
        if any(type(value) is not str or not value for value in (searching_player, library_player)):
            raise ValueError('Target-library search requires separate explicit searching and library players')
        return {'op': 'search', 'schema_version': self.schema_version,
            'searching_player': searching_player, 'library_player': library_player,
            'zone': 'library', 'selector': {},
            'count': {'minimum': self.count, 'maximum': self.count},
            'optional': False, 'destination': 'exile', 'reveal': False, 'shuffle_after': True}

    @classmethod
    def from_effect(cls, effect, *, searching_player='$controller', library_player='$target.0'):
        if not isinstance(effect, Mapping):
            raise ValueError('Target-library exile instruction must be a mapping')
        counts = effect.get('count')
        if not isinstance(counts, Mapping) or set(counts) != {'minimum', 'maximum'}:
            raise ValueError('Target-library exile requires exact count bounds')
        if type(counts['minimum']) is not int or any(type(effect.get(key)) is not bool for key in ('optional', 'reveal', 'shuffle_after')):
            raise ValueError('Search counts and flags must retain their exact scalar types')
        spec = cls(counts['maximum'], effect.get('schema_version'))
        if FrozenMap(effect) != FrozenMap(spec.effect(searching_player=searching_player, library_player=library_player)):
            raise ValueError('Target-library exile roles and fields are closed')
        return spec


@dataclass(frozen=True, slots=True)
class TargetLibraryCreatureEntrySpec:
    """One qualified member of the originally targeted opponent's library."""

    def target_schema(self):
        return {"zones": ["player"], "categories": ["player"], "count": 1, "player_relation": "opponent"}

    def effect(self, *, searching_player="$controller", library_player="$target.0"):
        base = TargetLibraryExileSpec(1).effect(searching_player=searching_player, library_player=library_player)
        return {
            **base, TARGETED_CREATURE_ENTRY_FIELD: 1, "selector": {"types": ["creature"]},
            "count": {"minimum": 0, "maximum": 1}, "destination": "battlefield",
        }

    @classmethod
    def from_effect(cls, effect, *, searching_player="$controller", library_player="$target.0"):
        if not isinstance(effect, Mapping):
            raise TargetedLibrarySearchError("Targeted creature entry instruction must be a mapping")
        counts = effect.get("count")
        spec = cls()
        if (
            type(effect.get(TARGETED_CREATURE_ENTRY_FIELD)) is not int
            or type(effect.get("schema_version")) is not int
            or not isinstance(counts, Mapping)
            or any(type(counts.get(field)) is not int for field in ("minimum", "maximum"))
            or any(type(effect.get(flag)) is not bool for flag in ("optional", "reveal", "shuffle_after"))
            or FrozenMap(effect) != FrozenMap(spec.effect(searching_player=searching_player, library_player=library_player))
        ):
            raise TargetedLibrarySearchError("Targeted creature entry requires the closed opponent search and entry")
        return spec


def is_targeted_library_creature_entry(effect):
    # Presence claims this owner even when the discriminator value is malformed.
    return TARGETED_CREATURE_ENTRY_FIELD in effect


TARGET_LIBRARY_IDENTITIES = '_target_library_identities'
_SEARCH_RESUME_FIELDS = frozenset({'_search_completion', '_replacement_selections'})


def bound_target_library_exile(effect, actor):
    if not isinstance(effect, Mapping):
        raise TargetedLibrarySearchError('Target-library search effect must be a mapping')
    base = {key: value for key, value in effect.items()
        if key not in _SEARCH_RESUME_FIELDS | {TARGET_LIBRARY_IDENTITIES}}
    owner = base.get('library_player')
    try:
        if is_targeted_library_creature_entry(base):
            spec = TargetLibraryCreatureEntrySpec.from_effect(base, searching_player=actor, library_player=owner)
        else:
            spec = TargetLibraryExileSpec.from_effect(base, searching_player=actor, library_player=owner)
    except (ValueError, TypeError, KeyError) as exc:
        raise TargetedLibrarySearchError(str(exc)) from exc
    if (isinstance(spec, TargetLibraryCreatureEntrySpec) or spec.opponent_only) and owner == actor:
        raise TargetedLibrarySearchError("Opponent search requires a distinct opponent library")
    return spec, owner


def require_opponent_target_library_search(host, item, effect, actor):
    spec, owner = bound_target_library_exile(effect, actor)
    capability = OPPONENT_LIBRARY_EXILE_SEARCH_CAPABILITIES.get(spec.schema_version)
    program = host.semantics.get(item.semantic_key)
    if (
        capability is None or item.controller != actor or item.kind not in {"spell", "spell_copy"}
        or item.context.get("targets_revalidated") is not True or tuple(item.targets) != (owner,)
        or item.context.get("currently_resolving") is not True or program is None
        or (program.event, program.active_zone) != ("resolve", "stack")
        or not host.semantic_program_is_current_trusted(program)
        or capability not in program.capability_dependencies
        or capability not in targeted_library_exile_node_capabilities(
            effects=program.effects, target_schema=program.target_schema,
        )
    ):
        raise TargetedLibrarySearchError("Opponent search requires its exact trusted resolving program")
    return owner


def require_targeted_library_creature_entry(host, item, effect, actor):
    spec, owner = bound_target_library_exile(effect, actor)
    program = host.semantics.get(item.semantic_key)
    if (
        not isinstance(spec, TargetLibraryCreatureEntrySpec)
        or item.controller != actor or item.kind not in {"spell", "spell_copy"}
        or item.context.get("targets_revalidated") is not True or tuple(item.targets) != (owner,)
        or item.context.get("currently_resolving") is not True or program is None
        or (program.event, program.active_zone) != ("resolve", "stack")
        or not host.semantic_program_is_current_trusted(program)
        or TARGETED_CREATURE_ENTRY_CAPABILITY not in program.capability_dependencies
        or TARGETED_CREATURE_ENTRY_CAPABILITY not in targeted_library_exile_node_capabilities(
            effects=program.effects, target_schema=program.target_schema,
        )
    ):
        raise TargetedLibrarySearchError("Creature entry requires its original trusted resolving player target")
    return owner


def targeted_creature_entry_replacement_is_private(required, *, actor, selected):
    return (
        required.pending.choice.chooser == actor
        and len(selected) == len(required.batch.events) == 1
        and required.batch.events[0].kind == "zone.change"
        and required.batch.events[0].payload.get("object_ref") == selected[0]
    )


def require_private_target_library_play(host, item, effect, actor):
    if effect.get("schema_version") != TARGET_OPPONENT_PRIVATE_PLAY_SEARCH_VERSION:
        raise TargetedLibrarySearchError("Private play requires its original search instruction")
    return require_opponent_target_library_search(host, item, effect, actor)


def target_library_entries(host, actor, effect):
    from .library_search_rules import library_search_object_ids
    from .library_selection import LibrarySelectionObjectIdentity
    _spec, owner = bound_target_library_exile(effect, actor)
    if actor not in host.state.active_seats() or owner not in host.state.active_seats():
        raise TargetedLibrarySearchError('Target-library search requires its active searcher and library owner')
    ids = library_search_object_ids(host, owner, 'library', searching_player=actor)
    return tuple(LibrarySelectionObjectIdentity(host.state.cards[key].object_id,
        host.state.cards[key].logical_object_id, host.state.cards[key].ref) for key in ids)


def bind_targeted_library_exile(host, actor, effect):
    if TARGET_LIBRARY_IDENTITIES in effect or _SEARCH_RESUME_FIELDS & set(effect):
        raise TargetedLibrarySearchError('A fresh targeted search cannot contain a saved completion')
    entries = target_library_entries(host, actor, effect)
    return {**dict(effect), TARGET_LIBRARY_IDENTITIES: tuple(entry.to_dict() for entry in entries)}


def targeted_library_exile_cards(host, actor, effect, selected=None):
    from .library_selection import LibrarySelectionObjectIdentity
    spec, owner = bound_target_library_exile(effect, actor)
    raw = effect.get(TARGET_LIBRARY_IDENTITIES)
    if not isinstance(raw, (list, tuple)):
        raise TargetedLibrarySearchError('Target-library search has no pinned private identities')
    try:
        saved = tuple(LibrarySelectionObjectIdentity.from_dict(value) for value in raw)
    except (ValueError, TypeError, KeyError) as exc:
        raise TargetedLibrarySearchError(str(exc)) from exc
    current = target_library_entries(host, actor, effect)
    if saved != current:
        raise TargetedLibrarySearchError('Target-library search window or incarnation changed')
    by_ref = {entry.ref: host.state.cards[entry.object_id] for entry in current}
    creature_entry = isinstance(spec, TargetLibraryCreatureEntrySpec)
    if creature_entry:
        by_ref = {ref: card for ref, card in by_ref.items()
                  if host._search_candidate_matches(card, effect["selector"])}
    if selected is not None and (
        not isinstance(selected, (list, tuple)) or any(type(ref) is not str for ref in selected)
        or (len(selected) > 1 if creature_entry else len(selected) != min(spec.count, len(current)))
    ):
        if creature_entry:
            raise TargetedLibrarySearchError("Choose zero or one creature from the original target library")
        raise TargetedLibrarySearchError('An unqualified search must select its full available fixed count')
    refs = tuple(by_ref) if selected is None else tuple(selected)
    if len(refs) != len(set(refs)) or any(ref not in by_ref for ref in refs):
        raise TargetedLibrarySearchError('Target-library search selected foreign or repeated references')
    if any(by_ref[ref].zone != 'library' or by_ref[ref].owner != owner for ref in refs):
        raise TargetedLibrarySearchError('Target-library search object left the instructed owner library')
    return tuple(by_ref[ref] for ref in refs)


def targeted_library_owner(host, actor, effect):
    if effect.get("schema_version") == TARGET_NAME_MULTIZONE_EXILE_VERSION:
        owner, _, _, _ = _target_name_multizone_scope(effect, actor)
    else:
        _spec, owner = bound_target_library_exile(effect, actor)
    if actor not in host.state.players or owner not in host.state.players:
        raise TargetedLibrarySearchError('Target-library search requires known player roles')
    return owner


def targeted_library_departed(host, actor, effect):
    return targeted_library_owner(host, actor, effect) not in host.state.active_seats()


def continue_departed_target_search(host, context):
    host._continue_resolution(stack_ref=context.stack_ref,
        effects=[dict(value) for value in context.continuation.get('remaining', ())],
        destination=context.continuation.get('destination'),
        note=str(context.continuation.get('note') or ''),
        instruction_pointer=int(context.frame.get('instruction_pointer', 0)) + 1)


def targeted_library_search_options(host, actor, effect):
    if targeted_library_departed(host, actor, effect):
        return []
    if effect.get("schema_version") == TARGET_NAME_MULTIZONE_EXILE_VERSION:
        _, cards = _target_name_multizone_card_groups(host, actor, effect)
    else:
        cards = targeted_library_exile_cards(host, actor, effect)
    return [{"id": card.ref, "name": card.printed_name} for card in cards]


@dataclass(frozen=True, slots=True)
class TargetedLibraryCreatureEntryJournal:
    """Authorize the existing hidden replacement journal for one selected object."""

    actor: str
    owner: str
    stack_ref: str
    identity: LibrarySelectionObjectIdentity

    def validate_batch(self, changes, controllers, putting_players):
        object_id = self.identity.object_id
        if (
            tuple(changes) != ((object_id, "battlefield"),)
            or controllers != {object_id: self.actor} or putting_players != {object_id: self.actor}
        ):
            raise TargetedLibrarySearchError("Targeted creature entry journal requires the single selected move")

    def viewer_for_move(self, host, card, *, destination, controller):
        item = next((item for item in host.state.stack if item.ref == self.stack_ref), None)
        identity = LibrarySelectionObjectIdentity(card.object_id, card.logical_object_id, card.ref)
        if (
            item is None or self.identity != identity or card.zone != "library" or card.owner != self.owner
            or destination != "battlefield" or controller != self.actor
        ):
            raise TargetedLibrarySearchError("Targeted creature entry journal lost its original move identity")
        effect = TargetLibraryCreatureEntrySpec().effect(searching_player=self.actor, library_player=self.owner)
        require_targeted_library_creature_entry(host, item, effect, self.actor)
        if not host._search_candidate_matches(card, effect["selector"]):
            raise TargetedLibrarySearchError("Targeted creature entry journal requires the selected creature")
        return self.actor


def move_targeted_library_creature_entry(host, context, values, replacement_selections):
    from ..zone_transitions import ZoneTransitionOwner

    actor = context.seat
    owner = require_targeted_library_creature_entry(host, context.item, context.effect, actor)
    cards = targeted_library_exile_cards(host, actor, context.effect, values)
    if not cards:
        return []
    card, = cards
    controllers = {card.object_id: actor}
    journal = TargetedLibraryCreatureEntryJournal(
        actor, owner, context.stack_ref, LibrarySelectionObjectIdentity(card.object_id, card.logical_object_id, card.ref),
    )
    return ZoneTransitionOwner(host).move_cards_simultaneously(
        ((card.object_id, "battlefield"),), destination_controllers=controllers,
        putting_players=controllers, reason=context.item.label + " search", log=False,
        replacement_selections=replacement_selections, targeted_library_entry_journal=journal,
    )


def move_targeted_library_exile(host, context, values, replacement_selections=()):
    from ..zone_transitions import ZoneTransitionOwner
    if context.effect.get("schema_version") == TARGET_OPPONENT_EXILE_LIFE_SEARCH_VERSION:
        require_opponent_target_library_search(host, context.item, context.effect, context.seat)
    if context.effect.get("schema_version") == TARGET_NAME_MULTIZONE_EXILE_VERSION:
        _, _, _, stack = _target_name_multizone_scope(context.effect, context.seat)
        if stack != context.stack_ref or context.seat != context.item.controller:
            raise TargetedLibrarySearchError("The name search changed its original stack occurrence or actor")
        required, optional = _target_name_multizone_card_groups(host, context.seat, context.effect)
        legal = {card.ref: card for card in optional}
        if len(values) != len(set(values)) or any(ref not in legal for ref in values):
            raise TargetedLibrarySearchError("The name search selected a foreign or repeated hidden candidate")
        cards = (*required, *(legal[ref] for ref in values))
    else:
        cards = targeted_library_exile_cards(host, context.seat, context.effect, values)
    if not cards:
        return []
    if context.effect.get("schema_version") == TARGET_OPPONENT_PRIVATE_PLAY_SEARCH_VERSION:
        from ..private_opponent_library_cast_model import PrivateLibrarySearchPlaySource

        require_private_target_library_play(host, context.item, context.effect, context.seat)
        card, = cards
        source = PrivateLibrarySearchPlaySource(context.stack_ref, card.owner, card.logical_object_id)
        return [ZoneTransitionOwner(host).move_card(
            card.object_id, "exile", reason=context.item.label + " search", log=False,
            private_library_exile_viewer=context.seat, private_library_cast_source=source,
            private_replacement_journal=True, replacement_selections=replacement_selections,
        )]
    return ZoneTransitionOwner(host).move_cards_simultaneously(
        tuple((card.object_id, 'exile') for card in cards),
        reason=context.item.label + ' search', log=False,
        replacement_selections=replacement_selections)


def targeted_library_exile_life_followups(host, context, moved):
    """Resolve a selected card's mana value before the opponent shuffles."""
    from ..library_order_model import fixed_shuffle_effect
    from .target_library_shuffle import TARGET_SHUFFLE_FIELD

    owner = require_opponent_target_library_search(host, context.item, context.effect, context.seat)
    shuffle = {**fixed_shuffle_effect(owner), TARGET_SHUFFLE_FIELD: 1}
    if not moved:
        return [shuffle]
    card, = moved
    value = float(host._effective_card_data(card)["mana_value"])
    if not value.is_integer() or value < 0:
        raise TargetedLibrarySearchError("The current search result requires an integer mana value")
    if value == 0:
        return [shuffle]
    return [{"op": "life", "player": context.seat, "delta": int(value)}, shuffle]


TARGET_LIBRARY_EXILE_MECHANIC = 'targeted-fixed-library-exile'
_SHARED_TARGETED_SEARCH_DEPENDENCIES = (
    "library.search.fixed_counted", "library.search.restriction.static",
    "zone.change.destination_replacement", "target.revalidate_resolution",
)
TARGET_LIBRARY_EXILE_DEPENDENCIES = (TARGET_LIBRARY_EXILE_CAPABILITY, *_SHARED_TARGETED_SEARCH_DEPENDENCIES)

def is_targeted_library_exile_search(effect):
    if is_targeted_library_creature_entry(effect):
        return effect.get("op") == "search"
    version = effect.get("schema_version")
    return effect.get("op") == "search" and type(version) is int and (
        version == TARGET_NAME_MULTIZONE_EXILE_VERSION
        or (version in TARGET_FIXED_LIBRARY_EXILE_VERSIONS and not is_public_search_split(effect))
    )


def targeted_library_exile_payload_dependencies(effect):
    if not isinstance(effect, Mapping):
        return ()
    if is_targeted_library_creature_entry(effect):
        TargetLibraryCreatureEntrySpec.from_effect(effect)
        return (*_SHARED_TARGETED_SEARCH_DEPENDENCIES, TARGETED_CREATURE_ENTRY_CAPABILITY)
    if effect.get('op') != 'search':
        return ()
    version = effect.get('schema_version')
    if type(version) is int and version == TARGET_NAME_MULTIZONE_EXILE_VERSION:
        return TargetNameMultizoneExileSpec.from_effect(effect).capabilities()
    if is_public_search_split(effect):
        return ()
    if type(version) is int and version in TARGET_FIXED_LIBRARY_EXILE_VERSIONS:
        spec = TargetLibraryExileSpec.from_effect(effect)
        if spec.opponent_only:
            return (*TARGET_LIBRARY_EXILE_DEPENDENCIES, OPPONENT_LIBRARY_EXILE_SEARCH_CAPABILITIES[version])
        return TARGET_LIBRARY_EXILE_DEPENDENCIES
    if 'library_player' in effect or TARGET_LIBRARY_IDENTITIES in effect:
        raise TargetedLibrarySearchError('Legacy search cannot declare targeted-library authority')
    return ()

def targeted_library_creature_entry_program_dependencies(program):
    from .effect_shape_walkers import contains_nested_key

    other_inputs = (program.handlers, program.event_condition, program.cost_schema, program.target_schema)
    if not contains_nested_key((program.effects, *other_inputs), TARGETED_CREATURE_ENTRY_FIELD):
        return ()
    if (
        (program.event, program.active_zone) != ("resolve", "stack") or program.requires_arbiter
        or program.event_condition is not None or contains_nested_key(other_inputs, TARGETED_CREATURE_ENTRY_FIELD)
        or len(program.effects) != 1
        or not is_targeted_library_creature_entry(program.effects[0])
    ):
        raise TargetedLibrarySearchError("Targeted creature entry requires its original spell resolution")
    capabilities = targeted_library_exile_node_capabilities(effects=program.effects, target_schema=program.target_schema)
    if TARGETED_CREATURE_ENTRY_CAPABILITY not in capabilities:
        raise TargetedLibrarySearchError("Targeted creature entry requires its exact opponent target")
    return capabilities


def targeted_library_exile_node_capabilities(*, effects, target_schema, mechanic_ids=()):
    if len(effects) != 1:
        return ()
    try:
        effect = effects[0]
        named = effect.get("schema_version") == TARGET_NAME_MULTIZONE_EXILE_VERSION
        if is_targeted_library_creature_entry(effect):
            spec = TargetLibraryCreatureEntrySpec.from_effect(effect)
        elif named:
            spec = TargetNameMultizoneExileSpec.from_effect(effect)
        else:
            spec = TargetLibraryExileSpec.from_effect(effect)
    except (ValueError, TypeError, KeyError):
        return ()
    if FrozenMap(target_schema or {}) != FrozenMap(spec.target_schema()):
        return ()
    return spec.capabilities() if named else targeted_library_exile_payload_dependencies(effects[0])
