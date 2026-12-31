from __future__ import annotations

"""A public prefix scan delegates its complete partition to existing owners."""

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .rules.library_selection import LibrarySelectionObjectIdentity

from .object_predicate import ObjectQuerySpec
from .object_query import object_matches_query
from .replacement.immutable import FrozenMap

REVEAL_UNTIL_OPERATION = 'reveal_until_library_selection'
REVEAL_UNTIL_MECHANIC = 'reveal-until-library-selection'
REVEAL_UNTIL_CAPABILITY = 'library.select.reveal_until_controller'
REVEAL_UNTIL_REFLEXIVE_VERSION = 2
REVEAL_UNTIL_REFLEXIVE_CAPABILITY = 'trigger.reflexive.revealed_creature_mana_value_counters'
PLAYER_CAPPED_LAND_REVEAL_VERSION = 3
CHOSEN_NAME_REVEAL_VERSION = 4
CHOSEN_NAME_REVEAL_CAPABILITY = "library.select.chosen_name_after_top_exile"


GROUPED_ASSIMILATION_TEXT = (
    "Each opponent reveals cards from the top of their library until they reveal a creature card. "
    "Assimilate one of the creature cards revealed this way. Then each opponent puts the other cards "
    "they revealed this way on the bottom of their library in a random order."
)


GROUPED_ASSIMILATION_VERSION = 7
GROUPED_ASSIMILATION_FIELD = "grouped_assimilation"
GROUPED_RECEIPT_FIELD = "grouped_reveal_receipt"
GROUPED_ASSIMILATION_CAPABILITY = "spell.library.reveal_creature_assimilate_borg_bottom_random"
GROUPED_ASSIMILATION_TEMPLATE = "reveal-until-library-selection-v7"
GROUPED_ASSIMILATION_DEPENDENCIES = (
    GROUPED_ASSIMILATION_CAPABILITY, REVEAL_UNTIL_CAPABILITY, "library.select.fixed_controller",
    "library.select.battlefield_controller", "zone.change.destination_replacement",
    "zone.enter.creature_card_origin_prohibition", "counter.producer.effect_entry",
    "counter.placement.quantity_replacement", "trigger.placement.apnap",
)


def grouped_assimilation_effect(*, player="$controller"):
    return {"op": REVEAL_UNTIL_OPERATION, "schema_version": GROUPED_ASSIMILATION_VERSION,
            "player": player, GROUPED_ASSIMILATION_FIELD: 1}


def uses_grouped_assimilation(effect):
    return isinstance(effect, Mapping) and (
        GROUPED_ASSIMILATION_FIELD in effect or GROUPED_RECEIPT_FIELD in effect
        or effect.get("op") == REVEAL_UNTIL_OPERATION and effect.get("schema_version") == GROUPED_ASSIMILATION_VERSION
    )


def validate_grouped_assimilation_effect(effect, *, player="$controller"):
    if (not isinstance(effect, Mapping) or type(effect.get("schema_version")) is not int
            or type(effect.get(GROUPED_ASSIMILATION_FIELD)) is not int
            or dict(effect) != grouped_assimilation_effect(player=player)):
        raise ValueError("A grouped reveal requires the exact controller instruction")


def _identity_text(value):
    return type(value) is str and bool(value) and value.strip() == value and not value.startswith("$")


@dataclass(frozen=True, slots=True)
class GroupedRevealPrefix:
    """One original library in top-first order, including the stopping creature if present."""
    owner: str
    rows: tuple[LibrarySelectionObjectIdentity, ...]
    hit: bool

    def __post_init__(self):
        from .rules.library_selection import LibrarySelectionObjectIdentity

        if (not _identity_text(self.owner) or type(self.rows) is not tuple or type(self.hit) is not bool
                or self.hit and not self.rows or any(type(row) is not LibrarySelectionObjectIdentity for row in self.rows)):
            raise ValueError("Expected a complete, ordered reveal prefix")

    def to_dict(self):
        return {"owner": self.owner, "rows": [row.to_dict() for row in self.rows], "hit": self.hit}

    @classmethod
    def from_dict(cls, value):
        from .rules.library_selection import LibrarySelectionObjectIdentity

        if (not isinstance(value, Mapping) or set(value) != {"owner", "rows", "hit"}
                or not isinstance(value["rows"], (list, tuple))):
            raise ValueError("Malformed reveal prefix")
        return cls(value["owner"], tuple(LibrarySelectionObjectIdentity.from_dict(row) for row in value["rows"]),
                   value["hit"])


@dataclass(frozen=True, slots=True)
class GroupedRevealReceipt:
    """The controller and one resolving occurrence own all revealed prefixes together."""
    actor: str
    stack_ref: str
    groups: tuple[GroupedRevealPrefix, ...]

    def __post_init__(self):
        if (not _identity_text(self.actor) or not _identity_text(self.stack_ref)
                or type(self.groups) is not tuple or any(type(group) is not GroupedRevealPrefix for group in self.groups)):
            raise ValueError("Invalid grouped reveal authority")
        owners = {self.actor}
        objects, incarnations, refs = set(), set(), set()
        for group in self.groups:
            if group.owner in owners:
                raise ValueError("Each opponent contributes at most one library")
            owners.add(group.owner)
            for row in group.rows:
                if row.object_id in objects or row.logical_object_id in incarnations or row.ref in refs:
                    raise ValueError("Repeated object in a grouped reveal")
                objects.add(row.object_id)
                incarnations.add(row.logical_object_id)
                refs.add(row.ref)

    @property
    def endpoints(self):
        return tuple(group.rows[-1] for group in self.groups if group.hit)

    def endpoint(self, ref):
        if type(ref) is str:
            for row in self.endpoints:
                if row.ref == ref:
                    return row
        raise ValueError("Choose one original revealed creature")

    def to_dict(self):
        return {"actor": self.actor, "stack_ref": self.stack_ref, "groups": [g.to_dict() for g in self.groups]}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {"actor", "stack_ref", "groups"}
                or not isinstance(value["groups"], (tuple, list))):
            raise ValueError("Malformed grouped reveal receipt")
        return cls(value["actor"], value["stack_ref"], tuple(GroupedRevealPrefix.from_dict(g) for g in value["groups"]))


def chosen_name_reveal_effect(*, player="$controller", exile_count):
    if type(exile_count) is not int or exile_count < 1:
        raise ValueError("A named reveal requires a positive fixed initial exile count")
    return {"op": REVEAL_UNTIL_OPERATION, "schema_version": CHOSEN_NAME_REVEAL_VERSION,
            "player": player, "exile_count": exile_count}


def validate_chosen_name_reveal(effect, *, player="$controller"):
    expected = chosen_name_reveal_effect(player=player, exile_count=effect.get("exile_count"))
    if type(effect.get("schema_version")) is not int or effect != expected:
        raise ValueError("A named reveal requires the closed initial exile and its resolving player")

PLAYER_CAPPED_LAND_REVEAL_CAPABILITY = 'library.select.player_capped_announced_land_reveal'
_FIELDS = {'op','schema_version','player','stop_count','predicate_groups','selection',
    'selected_destination','entry_tapped','remainder_destination','remainder_order'}


def player_capped_land_reveal_effect(*, player='$controller', stop_count='$x'):
    predicate = ObjectQuerySpec(zones=('library',), types_any=('land',))
    return {'op': REVEAL_UNTIL_OPERATION, 'schema_version': PLAYER_CAPPED_LAND_REVEAL_VERSION,
            'player': player, 'stop_count': stop_count, 'predicate_groups': [[predicate.to_dict()]],
            'selection': 'matching', 'selected_destination': 'battlefield', 'entry_tapped': True,
            'remainder_destination': 'library_bottom', 'remainder_order': 'random'}


def _valid_stop_count(effect):
    count = effect['stop_count']
    if effect['schema_version'] == PLAYER_CAPPED_LAND_REVEAL_VERSION:
        return count == '$x' or type(count) is int and count >= 0
    return type(count) is int and count > 0


def _fixed_selection(effect, count):
    all_revealed = effect['selection'] == 'all_revealed'
    fixed = {'op':'fixed_library_selection','player':effect['player'],'look_count':count,
        'public_reveal':True,'selected_reveal':True,
        'selection_policy':'fixed_any' if all_revealed else 'all_matching',
        'minimum':count if all_revealed else 0,'maximum':count,
        'predicate_groups':[] if all_revealed else deepcopy(effect['predicate_groups']),
        'remainder_destination':effect['remainder_destination'],'remainder_order':effect['remainder_order']}
    if effect['selected_destination'] == 'battlefield':
        fixed.update(schema_version=3,selected_destination='battlefield',
            entry_tapped=effect['entry_tapped'],mana_value_limit=None)
    return fixed


def validate_reveal_until_selection(effect):
    if (not isinstance(effect,Mapping) or set(effect)!=_FIELDS
            or effect.get('op')!=REVEAL_UNTIL_OPERATION
            or type(effect['schema_version']) is not int
            or effect['schema_version'] not in (1, REVEAL_UNTIL_REFLEXIVE_VERSION, PLAYER_CAPPED_LAND_REVEAL_VERSION)
            or type(effect['player']) is not str or not effect['player'] or effect['player'].strip()!=effect['player']
            or not _valid_stop_count(effect)
            or type(effect['selection']) is not str or effect['selection'] not in {'all_revealed','matching'}
            or type(effect['selected_destination']) is not str or effect['selected_destination'] not in {'hand','battlefield'}
            or type(effect['entry_tapped']) is not bool
            or effect['entry_tapped'] and effect['selected_destination']!='battlefield'
            or effect['selection']=='all_revealed' and (effect['selected_destination']!='hand'
                or effect['remainder_destination']!='graveyard' or effect['remainder_order']!='chosen')):
        raise ValueError('Reveal-until selection has a closed controller prefix schema')
    from .rules.library_selection_capability_shapes import fixed_library_selection_node_capabilities
    announced = effect['stop_count']
    probe = _fixed_selection(effect, max(1, announced) if type(announced) is int else 1)
    probe.update(player='$controller',selection_policy='all_matching',minimum=0,
        predicate_groups=deepcopy(effect['predicate_groups']))
    required = fixed_library_selection_node_capabilities(effects=(probe,),target_schema=None,
        mechanic_ids={'fixed-library-selection'})
    if not required:
        raise ValueError('Reveal-until stop and partition require the existing fixed selection owner')
    predicates = tuple(ObjectQuerySpec.from_dict(raw) for raw in effect['predicate_groups'][0])
    if effect['schema_version'] == REVEAL_UNTIL_REFLEXIVE_VERSION:
        if (effect['stop_count'] != 1 or predicates != (ObjectQuerySpec(zones=('library',), types_any=('creature',)),)
                or len(effect['predicate_groups']) != 1 or effect['selection'] != 'matching'
                or effect['selected_destination'] != 'hand'
                or (effect['remainder_destination'], effect['remainder_order']) != ('library_bottom', 'random')):
            raise ValueError('The reflexive counter result requires one creature stopping a random-bottom partition')
        from .rules.reveal_until_reflexive import reveal_until_reflexive_dependencies
        required = (*required, *reveal_until_reflexive_dependencies())
    if effect['schema_version'] == PLAYER_CAPPED_LAND_REVEAL_VERSION:
        expected = player_capped_land_reveal_effect(player=effect['player'], stop_count=announced)
        if FrozenMap(effect) != FrozenMap(expected):
            raise ValueError('Announced X requires the exact tapped-land and random-bottom partition')
        required = (*required, PLAYER_CAPPED_LAND_REVEAL_CAPABILITY)
    return predicates, required


def read_reveal_until_prefix(query, *, player, predicates=(), stop_count, matches_row=None):
    """Return current card rows and their matches through the stopping card."""
    entries = ((ref, query.object(ref, zones=("library",))) for ref in query.library_refs(player, top_first=True))
    return read_reveal_rows(entries, player=player, predicates=predicates, stop_count=stop_count,
                            matches_row=matches_row)


def read_reveal_rows(entries, *, player, stop_count, matches_row=None, predicates=()):
    """Consume only the authorized prefix, including its final match."""
    rows, matches = [], []
    seen = set()
    for ref, row in entries:
        if (row is None or row.ref!=ref or row.owner!=player or row.token
                or not row.logical_object_id or row.object_id in seen):
            raise ValueError('Reveal-until requires unique current owned physical library cards')
        seen.add(row.object_id)
        rows.append(row)
        if (matches_row(row) if matches_row is not None else
                any(object_matches_query(row, predicate) for predicate in predicates)):
            matches.append(ref)
        if len(matches) == stop_count:
            break
    return tuple(rows), tuple(matches)


def fixed_selection_after_reveal_until(effect, query):
    """Read only through the stopping match, without moving or publishing cards."""
    fixed, _ = reveal_until_partition(effect, query)
    return fixed


def reveal_until_partition(effect, query):
    """Read the exact prefix and its final matching occurrence."""
    predicates, _ = validate_reveal_until_selection(effect)
    stop_count = effect['stop_count']
    if type(stop_count) is not int:
        raise ValueError('Reveal-until requires the committed announced X')
    if stop_count == 0:
        return None, None
    rows, matches = read_reveal_until_prefix(query, player=effect['player'], predicates=predicates, stop_count=stop_count)
    stopping_match = rows[-1] if len(matches) == stop_count else None
    return (_fixed_selection(effect, len(rows)) if rows else None, stopping_match)


def reveal_until_selection_payload_dependencies(value):
    if uses_grouped_assimilation(value):
        validate_grouped_assimilation_effect(value)
        return GROUPED_ASSIMILATION_DEPENDENCIES
    if not isinstance(value,Mapping) or value.get('op')!=REVEAL_UNTIL_OPERATION:return ()
    from .rules.equipped_death_reveal import payload_dependencies, uses_instruction

    if uses_instruction(value):
        return payload_dependencies(value)
    if value.get("schema_version") == CHOSEN_NAME_REVEAL_VERSION:
        validate_chosen_name_reveal(value)
        return (REVEAL_UNTIL_CAPABILITY, "library.select.fixed_controller", CHOSEN_NAME_REVEAL_CAPABILITY)
    _, required = validate_reveal_until_selection(value)
    return (REVEAL_UNTIL_CAPABILITY,*required)
