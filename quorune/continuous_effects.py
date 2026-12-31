from __future__ import annotations

from .native_rules import native as _quorune_rules_native
from .qualified_hexproof import keyword_is_removed as ordinary_keyword_is_removed, keyword_type_terms
from .landwalk_vocabulary import LANDWALK_KEYWORDS

from dataclasses import dataclass, field, replace
from typing import Any, Iterable, Mapping, Sequence

from .continuous_effect_model import (
    CONTINUOUS_DEPENDENCY_ORDER_FIELD,
    CONTINUOUS_DEPENDENCY_ORDER_VERSION,
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectError,
    ContinuousEffectOrigin,
    ContinuousEffectRelation,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
    TextTransfer, text_transfer_binding,
)
from .object_predicate import ObjectQuerySpec
from .object_query import ObjectQueryResult, object_matches_query
from .ability_fragments import (
    ProtectionQualityKind,
    ProtectionSpec,
    StaticComponentSpec,
    StaticAbilityFragment,
    ability_fragment_from_dict,
    canonical_ability_fragment_dicts,
    canonical_ability_fragments,
    toxic_specs,
)
from .abilities import ActivatedAbility, snapshot_activation_models
from .replacement.immutable import thaw_value
from .creature_subtypes import CREATURE_SUBTYPES, canonical_creature_subtype
from .intrinsic_land_abilities import intrinsic_land_mana_abilities
from .basic_land_types import LAND_SUBTYPES
from .continuous_stat_operations import PowerToughness, advance_stat_baseline, is_expiring_resolution
from .linked_exile_characteristic_model import MODIFIER_OPERATION as LINKED_STAT_MODIFIER


_SUBLAYER_ORDER = {
    (Layer.COPY, "1a"): 0,
    (Layer.COPY, "1b"): 1,
    (Layer.POWER_TOUGHNESS, "7a"): 0,
    (Layer.POWER_TOUGHNESS, "7b"): 1,
    (Layer.POWER_TOUGHNESS, "7c"): 2,
    (Layer.POWER_TOUGHNESS, "7d"): 3,
}


@dataclass(slots=True)
class CharacteristicState:
    name: str
    controller: str | None = None
    mana_cost: str = ""
    mana_value: float = 0.0
    text: str = ""
    executable_text: str = ""
    supertypes: set[str] = field(default_factory=set)
    card_types: set[str] = field(default_factory=set)
    subtypes: set[str] = field(default_factory=set)
    colors: set[str] = field(default_factory=set)
    abilities: list[str] = field(default_factory=list)
    ability_fragments: list[StaticAbilityFragment] = field(
        default_factory=list
    )
    activated_abilities: list[ActivatedAbility] = field(
        default_factory=list
    )
    power: int | None = None
    toughness: int | None = None
    loyalty: int | None = None
    defense: int | None = None
    copiable_values: dict[str, Any] = field(default_factory=dict)
    prohibited_keywords: set[str] = field(default_factory=set)
    additional_rules_names: tuple[str, ...] = ()
    color_indicator: tuple[str, ...] = ()
    _display_only: bool = field(default=False, repr=False, compare=False)
    # Ephemeral provenance, excluded from public snapshots and constructor data.
    _intrinsic_mana_abilities: tuple[ActivatedAbility, ...] = field(
        default=(), init=False, repr=False, compare=False
    )
    _copied_static_tracking: bool = field(default=False,init=False,repr=False,compare=False)
    _unresolved_power: bool = field(default=False, init=False, repr=False, compare=False)
    _unresolved_toughness: bool = field(default=False, init=False, repr=False, compare=False)

    def snapshot(
        self, *, _ordered_categories=None, _ordered_prohibited=None, _retain_activated_models=False,
    ) -> dict[str, Any]:
        if _ordered_categories is None:
            card_types, subtypes, supertypes, colors = map(
                sorted, (self.card_types, self.subtypes, self.supertypes, self.colors),
            )
        else:
            card_types, subtypes, supertypes, colors = map(list, _ordered_categories)
        result = {
            "name": self.name,
            "controller": self.controller,
            "mana_cost": self.mana_cost,
            "mana_value": self.mana_value,
            "text": self.text,
            "executable_text": self.executable_text,
            "supertypes": supertypes,
            "card_types": card_types,
            "subtypes": subtypes,
            "colors": colors,
            "abilities": list(self.abilities),
            "ability_fragments": canonical_ability_fragment_dicts(self.ability_fragments),
            "activated_abilities": snapshot_activation_models(
                self.activated_abilities, retain=_retain_activated_models,
            ),
            "power": self.power,
            "toughness": self.toughness,
            "loyalty": self.loyalty,
            "defense": self.defense,
            "copiable_values": dict(self.copiable_values),
        }
        if self.additional_rules_names:
            result["additional_rules_names"] = list(self.additional_rules_names)
        if self.prohibited_keywords:
            result['prohibited_keywords'] = (
                sorted(self.prohibited_keywords) if _ordered_prohibited is None else list(_ordered_prohibited)
            )
        return result


@dataclass(frozen=True, slots=True)
class ContinuousEvaluation:
    characteristics: Mapping[str, Any]
    applied_effects: tuple[str, ...]
    dependency_cycles: tuple[tuple[str, ...], ...]
    inapplicable_effects: tuple[str, ...]
    base_power: int | None
    temporary_pt: PowerToughness | None = None
    base_toughness: int | None = None


def _stat_snapshot(snapshot, effects, applied):
    """Preserve the permutation of deferred layer 7c modifiers for both evaluators."""
    from .object_query import SwitchedStats

    switched = False
    for effect in effects:
        if effect.layer is Layer.POWER_TOUGHNESS and effect.effect_id in applied:
            for operation in effect.operations:
                if operation.op == "switch_power_toughness":
                    switched = not switched
    return SwitchedStats(snapshot) if switched else snapshot


def _is_meld_result(record):
    """CR 612.7 excludes backs. CR 713.2 identifies roles across printings."""
    from .meld_model import MeldPairSpec

    parts = record.raw.get("all_parts")
    if not isinstance(parts, list) or not all(isinstance(p, dict) for p in parts):
        raise ContinuousEffectError("Missing meld components")
    matches = [p for p in parts if p.get("name") == record.name]
    if len(matches) != 1:
        raise ContinuousEffectError("Ambiguous meld identity")
    # Related cards can cite another printing, but a printing cannot
    # identify two different components.
    ids = [p["id"] for p in parts if "id" in p]
    printing = record.raw.get("id")
    if (any(not isinstance(i, str) or not i for i in ids) or len(ids) != len(set(ids))
            or (printing is not None and (not isinstance(printing, str) or not printing
                                          or not matches[0].get("id")
                                          or printing in ids and printing != matches[0]["id"]))):
        raise ContinuousEffectError("Conflicting meld printing identity")
    fronts = [p.get("name") for p in parts if p.get("component") == "meld_part"]
    backs = [p.get("name") for p in parts if p.get("component") == "meld_result"]
    if (len(fronts) != 2 or len(backs) != 1
            or not all(isinstance(name, str) for name in fronts + backs)
            or record.name not in fronts + backs
            or MeldPairSpec.from_names(*fronts, backs[0]) is None):
        raise ContinuousEffectError("Invalid meld roles")
    return record.name == backs[0]


@dataclass(frozen=True, slots=True, init=False)
class OracleNameIndex:
    """Compile once from complete Oracle (id, name, type line) rows, independent of the match."""
    digest: str
    names: tuple[str, ...]

    @classmethod
    def from_catalog(cls, database):
        """Read the entire source-verified projection, including illegal cards."""
        from .carddb import CardDatabase

        if type(database) is not CardDatabase or not database._expected_oracle_sha256:
            raise ContinuousEffectError("Oracle names require a pinned catalog")

        def rows():
            for record in database.iter_cards():
                # Outside the game use the front / primary characteristics.
                # A creature token or art insert is not a creature card.
                if record.layout in {"token", "double_faced_token", "art_series", "emblem"}:
                    continue
                if record.layout == "meld" and _is_meld_result(record):
                    continue
                if record.faces and record.layout != "split":
                    face = record.faces[0]
                    yield record.oracle_id, face["name"], face["type_line"]
                else:
                    yield record.oracle_id, record.name, record.type_line

        with database.pinned_reads():
            version = database.trust_cache_version()
            if version is None:
                raise ContinuousEffectError("Unverified Oracle snapshot")
            # Reader-owned, one entry per SQLite worker. close() resets
            # the local storage and version includes the connection itself.
            local = database._thread_local
            key = (cls, database._expected_oracle_sha256, version)
            cached = getattr(local, "oracle_name_index", None)
            index = cached[1] if cached and cached[0] == key else cls(rows())
            if version != database.trust_cache_version():
                raise ContinuousEffectError("Oracle snapshot changed during name compilation")
            local.oracle_name_index = (key, index)
            return index

    def __init__(self, rows):
        import hashlib
        import json
        from .characteristic_evaluation import type_parts

        canonical = {}
        eligible = set()
        for oracle_id, name, line in rows:
            if (not all(type(x) is str and x and x == x.strip() and len(x.splitlines()) == 1
                        for x in (oracle_id, name, line)) or oracle_id in canonical):
                raise ContinuousEffectError("Invalid or duplicate Oracle row")
            canonical[oracle_id] = (name, line)
            # Name eligibility reads only card types and supertypes. Preserve
            # each face and hash the complete row, including catalog subtypes
            # outside the gameplay vocabulary.
            headers = "//".join(face.replace("\u2013", "-").replace("\u2014", "-").partition("-")[0]
                                for face in line.split("//"))
            types, _, supers = type_parts(headers)
            if "creature" in types and "legendary" not in supers:
                eligible.add(name)
        if not eligible:
            raise ContinuousEffectError("Missing creature inventory")
        wire = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()
        object.__setattr__(self, "digest", hashlib.sha256(wire).hexdigest())
        object.__setattr__(self, "names", tuple(sorted(eligible)))


class VisibleTextSubjects(dict):
    """Public pre-text views with their own query facts."""

    def __init__(self, states, contexts):
        super().__init__(states)
        self.contexts = contexts


def project_text_transfer(
    subjects: Mapping[ContinuousObjectIdentity, CharacteristicState],
    recipient: ContinuousObjectIdentity,
    donor: ContinuousObjectIdentity,
    operation: TextTransfer,
) -> dict[ContinuousObjectIdentity, CharacteristicState]:
    """Project current, already visible layer-three inputs without mutating either.

    The caller resolves identity and visibility before supplying this snapshot.
    An empty update means a subject is gone. A successful exchange returns both
    projections together, ready for subsequent layers.
    """
    from copy import deepcopy

    if (not isinstance(operation, TextTransfer)
            or not isinstance(recipient, ContinuousObjectIdentity)
            or not isinstance(donor, ContinuousObjectIdentity)
            or recipient.object_id == donor.object_id):
        raise ContinuousEffectError("Text transfer requires distinct typed objects and a field mask")
    if donor not in subjects or recipient not in subjects:
        return {}
    pairs = [(recipient, donor)]
    if operation is TextTransfer.EXCHANGE_BOXES:
        pairs.append((donor, recipient))
    result = {}
    for target, source in pairs:
        view = deepcopy(subjects[target])
        for name in operation.fields:
            setattr(view, name, deepcopy(getattr(subjects[source], name)))
        result[target] = view
    return result


def _live_query_keywords(condition: ObjectQuerySpec, state: CharacteristicState) -> tuple[str, ...]:
    keywords = tuple(sorted(value.casefold() for value in state.abilities))
    if "toxic" not in condition.keywords_all and "toxic" not in condition.keywords_none:
        return keywords
    ordinary = tuple(value for value in keywords if value != "toxic")
    return (*ordinary, "toxic") if toxic_specs(state.ability_fragments) else ordinary


def _matches(
    condition: ObjectQuerySpec,
    state: CharacteristicState,
    context: Mapping[str, Any],
    *, stat_boundary=False,
) -> bool:
    if condition.numeric_characteristic is not None and not stat_boundary:
        raise ContinuousEffectError("Live numeric characteristic queries require a represented layer boundary")
    row = ObjectQueryResult(
        object_id=str(context.get("object_id") or "unrepresented"),
        ref=str(context.get("ref") or "unrepresented"),
        printed_name=state.name,
        owner=str(context.get("owner") or state.controller or "unrepresented"),
        controller=str(state.controller or context.get("controller") or ""),
        zone=str(context.get("zone") or "battlefield"),
        types=tuple(sorted(value.casefold() for value in state.card_types)),
        subtypes=tuple(sorted(value.casefold() for value in state.subtypes)),
        supertypes=tuple(
            sorted(value.casefold() for value in state.supertypes)
        ),
        colors=tuple(sorted(value.upper() for value in state.colors)),
        keywords=_live_query_keywords(condition, state),
        effective_power=state.power if stat_boundary else None,
        effective_toughness=state.toughness if stat_boundary else None,
        mana_value=int(state.mana_value),
        token=bool(context.get("token", False)),
        commander=bool(context.get("commander",False)),
        tapped=bool(context.get("tapped", False)),
        face_down=context.get("face_down") is True,
        phased_out=bool(context.get("phased_out", False)),
        known_to_actor=bool(context.get("known_to_actor", True)),
        counters=context.get("counters", {}),
        attacking=bool(context.get("attacking", False)),
        blocking=bool(context.get("blocking", False)),
        enchanted=bool(context.get("enchanted", False)),
        equipped=bool(context.get("equipped", False)),
        modified=bool(context.get("modified", False)),
        monstrous_value=(0 if context.get("monstrous", False) else None),
    )
    return object_matches_query(row, condition)


def _ability_presence_dependency_ids(
    effect: ContinuousEffect,
    candidates: Sequence[ContinuousEffect],
    *,
    _live_state_probed: bool = True,
) -> frozenset[str]:
    """Order one ability-qualified component after same-layer ability changes."""

    if not (effect.applies.keywords_all or effect.applies.keywords_none):
        return frozenset()
    required = {value.casefold() for value in (*effect.applies.keywords_all,*effect.applies.keywords_none)}
    negative_query = bool(effect.applies.keywords_none)
    from .rules.opponent_defensive_removal import removes_any

    def changes_required_ability(
        source: ContinuousEffect,
        wanted: set[str],
        *,
        include_additions: bool,
    ) -> bool:
        return any(
            operation.op == "remove_all_abilities"
            or (operation.op == "remove_defensive_keyword_families" and removes_any(wanted))
            or (operation.op == "remove_landwalk_abilities"
                and (wanted.intersection(LANDWALK_KEYWORDS) or "landwalk" in wanted))
            or (
                operation.op in {"add_ability", "remove_ability", "prohibit_ability"}
                and (operation.op != "add_ability" or include_additions)
                and bool(keyword_type_terms((operation.value,)) & wanted
                    or operation.op != "add_ability" and any(keyword_is_removed(item, operation.value) for item in wanted))
            )
            for operation in source.operations
        )

    def addition_needed(candidate: ContinuousEffect) -> bool:
        # When live layer-6 probing already evaluated the candidate against the
        # current object (CR 613.8a), suppress redundant non-mutual positive
        # addition edges so unchanged keyword scopes create no false edge.
        # Keep board-wide edges for negative-keyword queries (e.g. Chaosphere)
        # and mutual keyword-qualified cycles (e.g. flying <-> menace).
        if not _live_state_probed or negative_query:
            return True
        peer_required = {
            value.casefold()
            for value in (*candidate.applies.keywords_all, *candidate.applies.keywords_none)
        }
        return bool(peer_required) and changes_required_ability(
            effect, peer_required, include_additions=True,
        )

    return frozenset(
        candidate.effect_id
        for candidate in candidates
        if candidate.effect_id != effect.effect_id
        and changes_required_ability(
            candidate, required, include_additions=addition_needed(candidate),
        )
    )


def order_continuous_effects(
    effects: Iterable[ContinuousEffect],
    *,
    dependency_order_version: int | None = CONTINUOUS_DEPENDENCY_ORDER_VERSION,
) -> tuple[list[ContinuousEffect], list[tuple[str, ...]]]:
    """Bind live ability dependencies and order them in the shared layer owner."""
    values = tuple(effects)
    effect_ids = tuple(effect.effect_id for effect in values)
    if len(set(effect_ids)) != len(effect_ids):
        raise ContinuousEffectError(
            "Continuous effect IDs must be unique during evaluation"
        )
    if not values:
        return [], []
    groups: dict[tuple[int, int], list[ContinuousEffect]] = {}
    for effect in values:
        position = int(effect.layer), _SUBLAYER_ORDER.get((effect.layer, effect.sublayer), 0)
        groups.setdefault(position, []).append(effect)
    grouped_effects = []
    rows = []
    for position, group in sorted(groups.items()):
        grouped_effects.extend(group)
        rows.extend(
            (*position, effect.characteristic_defining, effect.timestamp, effect.effect_id,
             (*effect.depends_on, *_ability_presence_dependency_ids(effect, group, _live_state_probed=False)))
            for effect in group
        )
    return _order_layer_rows(grouped_effects, rows, legacy=dependency_order_version is None)


def _simultaneous_setters(effects):
    """CR 613.7n only breaks ties with a locked recipient's own static effect."""
    if len(effects) < 2:
        return set()
    resolutions = [effect for effect in effects
                   if isinstance(effect, ContinuousEffect)
                   and effect.origin is ContinuousEffectOrigin.RESOLUTION]
    if not resolutions:
        return set()
    own = set()
    for effect in effects:
        if isinstance(effect, ContinuousEffect) and effect.origin is ContinuousEffectOrigin.STATIC_ABILITY:
            # Only the self relation identifies the source incarnation.
            source = effect.related_object if effect.relation is ContinuousEffectRelation.SOURCE_OBJECT else effect.source_id
            own.add((effect.timestamp, effect.layer, effect.sublayer, source))
    return {effect.effect_id for effect in resolutions
            if any((effect.timestamp, effect.layer, effect.sublayer, source) in own
                   for target in effect.locked_objects for source in (target, target.object_id))}


def _order_layer_rows(grouped_effects, rows, *, legacy=False):
    """One native owner for immutable batches and each live graph's first step."""
    # Synthetic ranks belong only to the ordering rows. Real timestamps
    # remain intact for grants, recipient membership and replay. A timestamp
    # tie is not a dependency edge and cannot create a cycle.
    later = _simultaneous_setters(grouped_effects)
    if later:
        rows = [(layer, sublayer, defining, 2 * stamp + (key in later), key, edges)
                for layer, sublayer, defining, stamp, key, edges in rows]
    native_order = _quorune_rules_native.order_layer_effects
    try:
        result = native_order(rows, legacy)
    except (OverflowError, UnicodeEncodeError):
        # Rank fields that exceed the native row's range in their original order.
        effect_ids = (row[4] for row in rows)
        timestamps = {stamp: i for i, stamp in enumerate(sorted({row[3] for row in rows}))}
        identifiers = {key: f"{i:016x}" for i, key in enumerate(sorted(effect_ids))}
        result = native_order([
            (layer, sublayer, defining, timestamps[stamp], identifiers[key],
             tuple(identifiers[item] for item in depends if item in identifiers))
            for layer, sublayer, defining, stamp, key, depends in rows
        ], legacy)
    if result is None:
        raise ContinuousEffectError("Continuous effect IDs must be unique during evaluation")
    ordered, cycles = result
    return [grouped_effects[index] for index in ordered], [
        tuple(grouped_effects[index].effect_id for index in cycle) for cycle in cycles
    ]


def _as_words(value: Any) -> set[str]:
    if value is None:
        return set()
    if isinstance(value, str):
        return {value}
    return {str(item) for item in value}


def _apply_copy_values(
    state: CharacteristicState,
    value: Any,
    *, effect_timestamp: int | None=None,
) -> None:
    if not isinstance(value, Mapping):
        raise ContinuousEffectError("copy_values requires an object")
    from .composition_characteristics import tracks_copied_static_instances
    state._copied_static_tracking=(state._copied_static_tracking
        or tracks_copied_static_instances(state.ability_fragments)
        or tracks_copied_static_instances(value.get('ability_fragments',())))
    has_explicit_executable_text = "executable_text" in value
    if "text" in value or has_explicit_executable_text:
        state._display_only = has_explicit_executable_text and not value["executable_text"]
    for key, replacement in value.items():
        if key == "name":
            state.additional_rules_names = ()
        if key == "text":
            state.text = str(replacement)
            if not has_explicit_executable_text:
                state.executable_text = state.text
        elif key in {"supertypes", "card_types", "subtypes", "colors"}:
            setattr(state, key, _as_words(replacement))
        elif key == "abilities":
            state.abilities = [str(item) for item in replacement]
        elif key == "ability_fragments":
            from .composition_characteristics import copied_static_fragments
            state.ability_fragments = list(copied_static_fragments(replacement,effect_timestamp,
                participating=state._copied_static_tracking))
        elif key == "activated_abilities":
            if not isinstance(replacement, (list, tuple)):
                raise ContinuousEffectError(
                    "copy_values.activated_abilities must be an array"
                )
            state.activated_abilities = [
                value
                if isinstance(value, ActivatedAbility)
                else ActivatedAbility.from_dict(thaw_value(value))
                for value in replacement
            ]
        elif hasattr(state, key):
            setattr(state, key, replacement)
        else:
            raise ContinuousEffectError(
                f"Unknown copiable field {key!r}"
            )


def _apply_face_down(
    state: CharacteristicState,
    value: Any,
) -> None:
    values = dict(value or {})
    state.additional_rules_names = ()
    state.name = str(values.get("name") or "")
    state.mana_cost = str(values.get("mana_cost") or "")
    state.mana_value = float(values.get("mana_value") or 0)
    state._display_only = False
    state.text = str(values.get("text") or "")
    state.executable_text = state.text
    state.supertypes = _as_words(values.get("supertypes"))
    state.card_types = _as_words(
        values.get("card_types", ["Creature"])
    )
    state.subtypes = _as_words(values.get("subtypes"))
    state.colors = _as_words(values.get("colors"))
    state.abilities = [
        str(item) for item in values.get("abilities", [])
    ]
    state.ability_fragments = list(
        canonical_ability_fragments(
            ability_fragment_from_dict(item)
            for item in values.get("ability_fragments", [])
        )
    )
    state.activated_abilities = []
    state.power = int(values.get("power", 2))
    state.toughness = int(values.get("toughness", 2))
    state.loyalty = None
    state.defense = None


def _numbered_absorb(keyword):
    if not isinstance(keyword, str) or not keyword.casefold().startswith("absorb "):
        return False
    from .damage_prevention_scope import AbsorbLimit

    return AbsorbLimit.number(keyword) is not None


def keyword_is_removed(actual, requested):
    term = str(requested).casefold()
    keyword = str(actual).casefold()
    return (ordinary_keyword_is_removed(actual, requested)
            or term == "bushido" and keyword.startswith("bushido ")
            or term == "absorb" and _numbered_absorb(actual)
            or term == "banding" and keyword.startswith("bands with other "))


def _apply_ability_operation(
    state: CharacteristicState,
    operation: ContinuousOperation,
    *, effect_timestamp: int | None = None,
) -> bool:
    op = operation.op
    value = operation.value
    if op == "add_ability":
        ability = str(value)
        if any(keyword_is_removed(ability, term) for term in state.prohibited_keywords):
            return True
        if _numbered_absorb(ability) or all(ability.casefold() != item.casefold() for item in state.abilities):
            state.abilities.append(ability)
    elif op in {"remove_ability", "prohibit_ability", "remove_landwalk_abilities"}:
        if op == "prohibit_ability":
            state.prohibited_keywords.add(str(value).casefold())
        prior = state.abilities
        if op == "remove_landwalk_abilities":
            state.abilities = [ability for ability in prior if ability.casefold() not in LANDWALK_KEYWORDS]
            removes_landwalk = True
        else:
            state.abilities = [ability for ability in prior if not keyword_is_removed(ability, value)]
            removes_landwalk = str(value).casefold() in LANDWALK_KEYWORDS
        # A printed Landwalk category label describes the named variants. It
        # cannot remain as an unsupported standalone ability after the last one leaves.
        if (removes_landwalk and len(state.abilities) < len(prior)
                and not any(ability.casefold().endswith("walk") and ability.casefold() != "landwalk"
                            for ability in state.abilities)):
            state.abilities = [ability for ability in state.abilities if ability.casefold() != "landwalk"]
    elif op == "remove_defensive_keyword_families":
        from .rules.opponent_defensive_removal import apply_layer
        apply_layer(state)
    elif op == "remove_color_protection":
        prior_fragments = state.ability_fragments
        state.ability_fragments = [fragment for fragment in prior_fragments if not (
            isinstance(fragment, ProtectionSpec) and fragment.quality_kind is ProtectionQualityKind.COLOR
            and fragment.quality == value
        )]
        if (len(state.ability_fragments) < len(prior_fragments)
                and not any(isinstance(fragment, ProtectionSpec) for fragment in state.ability_fragments)):
            state.abilities = [ability for ability in state.abilities if ability.casefold() != "protection"]
    elif op == "add_rules_text":
        line = str(value).strip()
        existing = [item.strip() for item in state.text.splitlines()]
        if line not in existing:
            state.text = "\n".join(
                item for item in (state.text.strip(), line) if item
            )
    elif op == "add_ability_fragment":
        fragment = ability_fragment_from_dict(value)
        if state.prohibited_keywords:
            from .keyword_abilities import trigger_keyword_matches

            if any(trigger_keyword_matches(fragment, term) for term in state.prohibited_keywords):
                return True
        if isinstance(fragment, StaticComponentSpec) and fragment.schema_version == 3:
            if effect_timestamp is None:
                raise ContinuousEffectError('A granted characteristic requires its owning continuous effect timestamp')
            fragment = replace(fragment, grant_timestamp=effect_timestamp)
        state.ability_fragments = list(
            canonical_ability_fragments(
                (*state.ability_fragments, fragment)
            )
        )
    elif op == "remove_ability_fragment":
        fragment = ability_fragment_from_dict(value)
        state.ability_fragments = [
            candidate
            for candidate in state.ability_fragments
            if candidate != fragment
        ]
        if isinstance(fragment, StaticComponentSpec):
            # Static components are the shared layer-6 applicability identity
            # for every typed consumer.  Removing one also removes the
            # activation materialized from that same program; trigger and
            # continuous discovery consult the surviving fragment directly.
            state.activated_abilities = [
                ability
                for ability in state.activated_abilities
                if ability.builtin_semantic_key != fragment.semantic_key
            ]
    elif op == "remove_all_abilities":
        state.abilities = []
        state.ability_fragments = []
        state.activated_abilities = []
    else:
        return False
    if op in {"remove_ability", "prohibit_ability"} and state.ability_fragments:
        from .keyword_abilities import trigger_keyword_matches

        state.ability_fragments = [
            fragment for fragment in state.ability_fragments
            if not trigger_keyword_matches(fragment, value)
        ]
    if op in {'remove_ability', 'prohibit_ability'} and str(value).casefold() == 'reconfigure':
        state.activated_abilities = [ability for ability in state.activated_abilities if not ability.reconfigure]
    return True


def _apply_creature_subtype_change(state, operation, value):
    if not any(kind.casefold() in {"creature", "kindred"} for kind in state.card_types):
        return
    if operation == 'set_creature_subtypes' and tuple(value) == ('borg',):
        from .type_subtype_vocabulary import correlated_subtypes
        noncreature = tuple(kind for kind in state.card_types if kind.casefold() not in {'creature','kindred'})
        state.subtypes = correlated_subtypes(state.subtypes, noncreature)
    else:
        state.subtypes = {word for word in state.subtypes if canonical_creature_subtype(word) is None}
    if operation == "set_creature_subtype":
        state.subtypes.add(value.title())
    elif operation == "set_creature_subtypes":
        state.subtypes.update(word.title() for word in value)
    elif value == "all":
        state.subtypes.update(word.title() for word in CREATURE_SUBTYPES)


def _remove_card_types(state: CharacteristicState, values) -> None:
    from .type_subtype_vocabulary import correlated_subtypes

    removed = {kind.casefold() for kind in values}
    lost = {kind for kind in state.card_types if kind.casefold() in removed}
    state.card_types.difference_update(lost)
    affected = correlated_subtypes(state.subtypes, lost)
    state.subtypes.difference_update(affected - correlated_subtypes(affected, state.card_types))


def _text_domain(old: str, new: str):
    """Distinguish word changes from literal edits such as cleave."""
    for domain in (LAND_SUBTYPES, CREATURE_SUBTYPES, {"white", "blue", "black", "red", "green"}):
        if old.casefold() in domain and new.casefold() in domain:
            return domain
    return None


def _edit_printed_text(state: CharacteristicState, old: str, new: str) -> None:
    import re

    domain = _text_domain(old, new)
    if domain is None:
        def edit(line):
            return line.replace(old, new)
    else:
        # Keep name matches local to a single instruction. A newline
        # starts a new ability even when both words are capitalized.
        # Protect self references, explicit token names and names after "named".
        # Implicit token names follow their creature type in the creation clause.
        title = r"[A-Z][\w'’-]*(?:[ \t]+(?:(?:of|the|and|in|to|from|on|at|for)[ \t]+)*[A-Z][\w'’-]*)*"
        names = [r"\b(?i:named|called|partner with|melds with)[ \t]+" + title
                 + r"(?:,[ \t]+(?:the[ \t]+)?" + title + r")+",
                 r"\b(?:(?i:named|called|partner with|melds with))[ \t]+" + title,
                 r"\b[Cc]reate (?:a |an )?" + title + r"(?:,[ \t]+(?:the[ \t]+)?"
                 + title + r")*(?=, (?:a|an) )",
                 r"\b(?i:named|called)[ \t]+[“\"][^”\"\r\n]+[”\"]"]
        if state.name:
            names.append(r"(?<!\w)" + re.escape(state.name) + r"(?!\w)")
        pattern = re.compile("|".join(names) + r"|(?P<term>(?<![\w-])(?i:" + re.escape(old) + r")(?![\w-]))")

        def edit(line):
            def substitute(match):
                word = match["term"]
                if word is None:
                    return match[0]
                return new.capitalize() if word[0].isupper() else new.lower()

            return pattern.sub(substitute, line)

        if domain is LAND_SUBTYPES or domain is CREATURE_SUBTYPES:
            state.subtypes = {(new.lower() if term.islower() else new.title()) if term.casefold() == old.casefold() else term
                              for term in state.subtypes}

    # A layer-six grant may already be appended to a projected display.
    # Only the executable prefix belongs to the underlying printed program.
    if state._display_only and not state.executable_text:
        if domain is None:
            state.text = edit(state.text)
        return
    if state.executable_text and state.text.startswith(state.executable_text + "\n"):
        executable = edit(state.executable_text)
        changed = executable + state.text[len(state.executable_text):], executable
    elif state.executable_text and state.text != state.executable_text:
        # A display can interleave grants with the original bound lines.
        # Match whole lines in order, never rewrite an unmatched grant.
        display = state.text.split("\n")
        cursor = 0
        for line in state.executable_text.split("\n"):
            try:
                position = display.index(line, cursor)
            except ValueError:
                # Custom display and executable programs may be unrelated.
                break
            display[position] = edit(line)
            cursor = position + 1
        changed = "\n".join(display), edit(state.executable_text)
    else:
        changed = edit(state.text), edit(state.executable_text)
    if changed != (state.text, state.executable_text):
        from .abilities import parse_activated_abilities

        if state.executable_text != changed[1]:
            # Rebind only a printed protection line already represented by
            # the native parser. Consume one instance per quality, preserving
            # equal grants and never matching newly substituted fragments.
            from .ability_fragments import parse_protection_line

            remaining = list(state.ability_fragments)
            rebound = []
            for line in state.executable_text.splitlines():
                if not line.casefold().startswith("protection from ") or line == edit(line):
                    continue
                before = parse_protection_line(line)
                if not before:
                    continue
                unbound = remaining.copy()
                for fragment in before:
                    if fragment not in unbound:
                        break
                    unbound.remove(fragment)
                else:
                    after = parse_protection_line(edit(line))
                    if not after:
                        raise ContinuousEffectError("Unsupported edited protection quality")
                    remaining = unbound
                    rebound.extend(after)
            if rebound:
                state.ability_fragments = list(canonical_ability_fragments(remaining + rebound))

            # Reparse only previously bound printed lines. A word edit must
            # not enable an unrelated, unsupported activated instruction.
            if state.activated_abilities:
                def parsed(program):
                    return {(a.line_index, a.oracle_line): a for a in parse_activated_abilities(
                        card_name=state.name, oracle_text=program, keywords=state.abilities,
                    )}
                old_lines = parsed(state.executable_text)
                replacements = parsed(changed[1])
                bound = []
                for ability in state.activated_abilities:
                    key = ability.line_index, ability.oracle_line
                    if key in old_lines and edit(ability.oracle_line) != ability.oracle_line:
                        del old_lines[key]
                        ability = replacements.get((ability.line_index, edit(ability.oracle_line)))
                        if ability is None:
                            raise ContinuousEffectError("Unsupported edited activated ability")
                    bound.append(ability)
                state.activated_abilities = bound
        state.text, state.executable_text = changed


def _apply_operation(
    state: CharacteristicState,
    operation: ContinuousOperation,
    context: Mapping[str, Any],
    *, effect_timestamp: int | None = None,
) -> None:
    op = operation.op
    value = operation.value
    if op == "copy_values":
        _apply_copy_values(state,value,effect_timestamp=effect_timestamp)
        return
    if op == "face_down":
        _apply_face_down(state, value)
        return
    if op == "set_controller":
        state.controller = str(value)
        return
    if op == "set_captured_text_box":
        from .text_box_exchange_model import apply_captured_text_box

        apply_captured_text_box(state, value)
        return
    if op == "add_oracle_names":
        index = context.get("oracle_name_index")
        if type(index) is not OracleNameIndex or index.digest != value:
            raise ContinuousEffectError("Missing or stale Oracle name index")
        state.additional_rules_names = tuple(sorted(set(state.additional_rules_names).union(index.names)))
        return
    if op == "set_name":
        state.additional_rules_names = ()
        state.name = value
        return
    if op == "insert_name_sticker":
        from .rules.name_stickers import name_with_sticker

        state.name = name_with_sticker(state.name, value["text"], value["position"])
        return
    if op == "replace_text":
        if not isinstance(value, Mapping):
            raise ContinuousEffectError(
                "replace_text requires from/to"
            )
        _edit_printed_text(state, value["from"], value["to"])
        return
    if op in {"remove_planeswalker_card_type", "remove_creature_card_type"}:
        _remove_card_types(state, ("creature" if op == "remove_creature_card_type" else "planeswalker",))
        return
    if op == 'set_basic_land_types':
        if not any(kind.casefold()=='land' for kind in state.card_types):
            return
        state.subtypes={subtype for subtype in state.subtypes
            if subtype.casefold().replace('’',"'") not in LAND_SUBTYPES}|set(value)
        state.abilities=[]
        state.ability_fragments=[]
        state.activated_abilities=[]
        return
    if op == LINKED_STAT_MODIFIER:
        from .continuous_stat_operations import apply_stat_operation

        resolver = context.get("linked_exile_characteristics")
        if not callable(resolver):
            raise ContinuousEffectError("A linked adjustment requires the current exile reader")
        delta = resolver(value, statistics=True)
        apply_stat_operation(state, ContinuousOperation("modify_power_toughness", delta), context)
        return
    if op in {"set_linked_exile_creature_subtypes", "set_linked_exile_creature_stats"}:
        resolver = context.get("linked_exile_characteristics")
        if not callable(resolver):
            raise ContinuousEffectError("Linked exile characteristics require a public-state resolver")
        statistics = op == "set_linked_exile_creature_stats"
        values = resolver(value, statistics=statistics)
        if values is not None and statistics:
            from .continuous_stat_operations import apply_stat_operation

            apply_stat_operation(state, ContinuousOperation("set_power_toughness", values), context)
        elif values is not None:
            _apply_creature_subtype_change(state, "set_creature_subtypes", values)
        return
    if op == "add_creature_for_enchantment_threshold":
        state.card_types.add("Creature")
        return
    if op in {"set_creature_subtype", "set_creature_subtypes", "set_creature_subtype_set"}:
        _apply_creature_subtype_change(state, op, value)
        return
    if op in {"set_types", "add_types", "remove_types"}:
        target = (
            "card_types"
            if operation.field in {None, "card_types"}
            else str(operation.field)
        )
        if target not in {"supertypes", "card_types", "subtypes"}:
            raise ContinuousEffectError(
                f"Invalid type field {target!r}"
            )
        from .type_subtype_vocabulary import correlated_subtypes

        values = _as_words(value)
        if target == "subtypes" and op in {"set_types", "add_types"}:
            requested = values
            values = correlated_subtypes(requested, state.card_types)
            if op == "set_types" and requested:
                # Replace only the subtype families named by this instruction.
                # An explicit empty array remains a complete reset.
                families = {
                    kind for kind in state.card_types if correlated_subtypes(values, (kind,))
                }
                state.subtypes.difference_update(correlated_subtypes(state.subtypes, families))
                state.subtypes.update(values)
                return
        current = getattr(state, target)
        if op == "set_types":
            if target == "card_types":
                # 205.1b. Creature subtype replacement remains a separate operation.
                if {kind.casefold() for kind in values} == {"artifact", "creature"}:
                    current.update(values)
                    return
                values.update(kind for kind in current if kind.casefold() in {'instant','sorcery'})
                state.subtypes=correlated_subtypes(state.subtypes,values)
            setattr(state, target, values)
        elif op == "add_types":
            if target == "subtypes":
                from .type_subtype_vocabulary import validate_planar_subtypes
                validate_planar_subtypes(current | values, state.card_types)
            current.update(values)
        elif target == "subtypes":
            removed = {word.casefold().replace("’", "'") for word in values}
            current.difference_update({
                word for word in current
                if word.casefold().replace("’", "'") in removed
            })
        else:
            if target == "card_types":
                _remove_card_types(state, values)
            else:
                current.difference_update(values)
        return
    if op in {"set_colors", "add_colors", "remove_colors"}:
        values = {item.upper() for item in _as_words(value)}
        if op == "set_colors":
            state.colors = values
        elif op == "add_colors":
            state.colors.update(values)
        else:
            state.colors.difference_update(values)
        return
    if op == "remove_all_colors":
        state.colors.clear()
        return
    if _apply_ability_operation(state, operation, effect_timestamp=effect_timestamp):
        return
    from .continuous_stat_operations import apply_stat_operation
    if apply_stat_operation(state,operation,context):return
    raise ContinuousEffectError(
        f"Unsupported continuous operation {op!r}"
    )


def _materialize_intrinsic_mana(state: CharacteristicState) -> None:
    state._intrinsic_mana_abilities = intrinsic_land_mana_abilities(
        state.card_types, state.subtypes,
        existing_abilities=state.activated_abilities,
    )
    state.activated_abilities.extend(state._intrinsic_mana_abilities)


def _validate_recipient_scope_plan(effects: Sequence[ContinuousEffect]) -> None:
    members = [effect for effect in effects if effect.recipient_scope_anchor is not None]
    if not members:
        return
    anchors = {effect.effect_id: effect for effect in members
               if effect.effect_id == effect.recipient_scope_anchor}
    for effect in members:
        anchor = anchors.get(effect.recipient_scope_anchor)
        if (anchor is None or effect.source_id != anchor.source_id or effect.timestamp != anchor.timestamp
                or effect.applies != anchor.applies):
            raise ContinuousEffectError("A later effect must share its earlier recipient scope")


def _recipient_identity_matches(effect, context):
    """Use identical incarnation checks for dependency previews and application."""
    if effect.related_object is None and not effect.locked_objects:
        return True
    identity = (str(context.get("object_id") or ""), str(context.get("logical_object_id") or ""))
    if not all(identity):
        return False
    if effect.related_object is not None:
        return identity == (effect.related_object.object_id, effect.related_object.logical_object_id)
    return ContinuousObjectIdentity(*identity) in effect.locked_objects


def _matches_effect_recipient(effect, state, context, memberships):
    if effect.operations[0].op == "modify_power_toughness_if_no_abilities":
        if state.abilities or state.ability_fragments or state.activated_abilities:
            return False
    anchor = effect.recipient_scope_anchor
    if anchor is not None and anchor != effect.effect_id:
        return memberships[anchor]
    if effect.layer is Layer.POWER_TOUGHNESS:
        matched = _matches(effect.applies, state, context, stat_boundary=True)
    else:
        matched = _matches(effect.applies, state, context)
    if anchor is not None:
        memberships[anchor] = matched
    return matched


def _recipient_operations(effect, context):
    """Use the same locked exclusions in eligibility probes and application."""
    if effect.operations[0].op == "modify_power_toughness_if_no_abilities":
        # Eligibility already checked by _matches_effect_recipient. Probes and
        # application must perform the same scalar operation.
        yield ContinuousOperation("modify_power_toughness", tuple(effect.operations[0].value))
        return
    if not effect.denied_keyword_grants:
        yield from effect.operations
        return
    identity = (str(context.get("object_id") or ""), str(context.get("logical_object_id") or ""))
    for operation in effect.operations:
        if operation.op == "add_ability":
            keyword = operation.value.casefold()
        elif operation.op == "add_ability_fragment":
            from .keyword_abilities import trigger_keyword

            keyword = trigger_keyword(ability_fragment_from_dict(operation.value))
        else:
            keyword = None
        if keyword is not None and (*identity, keyword) in effect.denied_keyword_grants:
            continue
        yield operation


_STANDARD_LAYER_OWNERS = (
    _matches, _matches_effect_recipient, _apply_operation, order_continuous_effects, object_matches_query,
)


def evaluate_continuous_effects(
    base: CharacteristicState,
    effects: Iterable[ContinuousEffect],
    *,
    context: Mapping[str, Any] | None = None,
    type_order=None,
    track_temporary_pt: bool = False,
    _retain_activated_models: bool = False,
) -> ContinuousEvaluation:
    # Reusing a state must rebuild derived abilities at the layer boundary.
    # Remove only descriptors this evaluator actually created, preserving the
    # factory's rejection of caller-supplied reserved IDs.
    previous_intrinsic = base._intrinsic_mana_abilities
    base.activated_abilities[:] = [
        ability for ability in base.activated_abilities
        if not any(ability is previous for previous in previous_intrinsic)
    ]
    base._intrinsic_mana_abilities = ()
    base.prohibited_keywords.clear()
    context = dict(context or {})
    present: list[ContinuousEffect] = []
    inapplicable: list[str] = []
    for effect in effects:
        if (
            effect.duration
            is ContinuousEffectDuration.WHILE_SOURCE_PRESENT
            and not effect.source_present
        ):
            inapplicable.append(effect.effect_id)
            continue
        present.append(effect)

    from .continuous_type_dependencies import live_scope_layers

    order = type_order if type_order is not None else context.get("type_order")
    live_layers = live_scope_layers(present, context, order)
    from .continuous_type_dependencies import reads_live_stats
    if Layer.POWER_TOUGHNESS not in live_layers and any(
        effect.layer is Layer.POWER_TOUGHNESS and reads_live_stats(effect.applies)
        for effect in present
    ):
        raise ContinuousEffectError("Live numeric characteristic queries require current dependency ordering")
    # Native bulk rows carry keyword labels separately from trigger fragments.
    # Keep both representations together when a trigger is removed or denied.
    from .keyword_abilities import is_trigger_keyword

    needs_keyword_fold = any(
        (operation.op in {"remove_ability", "prohibit_ability"}
         and (is_trigger_keyword(operation.value) or operation.value.casefold() == "absorb"))
        or (operation.op == "add_ability" and _numbered_absorb(operation.value))
        for effect in present if effect.layer is Layer.ABILITY
        for operation in effect.operations
    )
    needs_subtype_check = any(
        (op.op in {"set_types", "add_types"} and op.field == "subtypes")
        or (op.op in {"remove_types", "set_types"} and op.field in {None, "card_types"})
        or op.op in {"remove_planeswalker_card_type", "remove_creature_card_type"}
        for effect in present if effect.layer is Layer.TYPE
        for op in effect.operations
    )
    # Empty, unordered evaluations always fall through the native evaluator.
    text_program = any(op.op in {"replace_text", "transfer_text", "add_oracle_names", "set_captured_text_box"}
                       for effect in present if effect.layer is Layer.TEXT for op in effect.operations)
    if (not text_program and not base.additional_rules_names and not live_layers and not needs_keyword_fold and not needs_subtype_check
            and (present or order is not None)
            # Bulk evaluation encodes only plain timestamps. Route exceptional
            # ties through the shared native row planner used by live layers.
            and not _simultaneous_setters(present)
            and all(owner is standard for owner, standard in zip(
                (_matches, _matches_effect_recipient, _apply_operation, order_continuous_effects, object_matches_query),
                _STANDARD_LAYER_OWNERS,
            ))):
        from .continuous_native import evaluate_static_layers

        native_result = evaluate_static_layers(
            base, present, context, inapplicable, track_temporary_pt=track_temporary_pt,
            type_order=type_order if type_order is not None else context.get("type_order"),
            _retain_activated_models=_retain_activated_models,
        )
        if native_result is not None:
            return native_result
    from .continuous_type_dependencies import (
        bind_type_applicability_dependencies, effects_with_live_type_recipient_scopes,
        retain_active_type_recipient_scopes,
    )
    present = list(retain_active_type_recipient_scopes(present, order))
    ordered, cycles = order_continuous_effects(
        present if Layer.TYPE in live_layers else bind_type_applicability_dependencies(present, base, context),
        dependency_order_version=context.get(CONTINUOUS_DEPENDENCY_ORDER_FIELD, CONTINUOUS_DEPENDENCY_ORDER_VERSION),
    )
    _validate_recipient_scope_plan(present)
    memberships: dict[str, bool] = {}
    applied: list[str] = []
    intrinsic_ready=False
    base_stats = None
    stat_baseline = None
    uncertain_stat_baseline = False
    # Per-evaluation only. Each reader still checks both public identities
    # before a previous transfer can supply fields to a later one.
    transferred = {}
    prior_text = []
    for effect in effects_with_live_type_recipient_scopes(
        ordered, present, base, context, cycles, order, live_layers=live_layers, memberships=memberships,
    ):
        # Capture before filtering for the current recipient. A locked
        # donor-only edit must still follow the donor into a transfer.
        if effect.layer is Layer.TEXT and all(op.op != "transfer_text" for op in effect.operations):
            prior_text.append(effect)
        if base_stats is None and effect.sublayer in {"7c", "7d"}:
            _apply_operation(base, ContinuousOperation("default_creature_stats"), context)
            base_stats = (base.power, base.toughness)
        if not intrinsic_ready and effect.layer>Layer.TYPE:
            _materialize_intrinsic_mana(base)
            intrinsic_ready=True
        if (stat_baseline is not None and effect.layer is Layer.POWER_TOUGHNESS
                and reads_live_stats(effect.applies)):
            # An expiring change may also change eligibility or dependency order.
            uncertain_stat_baseline = True
        if not _recipient_identity_matches(effect, context):
            inapplicable.append(effect.effect_id)
            continue
        # Applicability is evaluated against the characteristics produced by
        # earlier layers, not the object's unmodified starting values.
        if not _matches_effect_recipient(effect, base, context, memberships):
            inapplicable.append(effect.effect_id)
            continue
        transfers = [op for op in effect.operations if op.op == "transfer_text"]
        if transfers:
            if len(effect.operations) != 1:
                raise ContinuousEffectError("Text transfers require a standalone operation")
            mode, recipient, donor = text_transfer_binding(transfers[0].value)
            # The host supplies one immutable visible pre-effect snapshot for
            # both evaluations. Never resolve a donor from raw hidden state.
            subjects = context.get("visible_text_subjects")
            if subjects is None:
                reader = context.get("text_subject_reader")
                subjects = reader(mode, recipient, donor) if reader else {}
                if subjects and (prior_text or transferred):
                    # The host reader stops at control. Explicit caller
                    # snapshots already represent the pre-transfer instant.
                    from copy import deepcopy

                    facts = subjects.contexts if isinstance(subjects, VisibleTextSubjects) else {}
                    subjects = dict(subjects)
                    for key, subject in subjects.items():
                        if (key.object_id == context.get("object_id")
                                and key.logical_object_id == context.get("logical_object_id")):
                            subjects[key] = base
                            continue
                        snapshot, offset = transferred.get(key, (subject, 0))
                        view = deepcopy(snapshot)
                        donor_context = {**facts.get(key, {}), **key.to_dict()}
                        if "oracle_name_index" in context:
                            donor_context["oracle_name_index"] = context["oracle_name_index"]
                        # Recompute local dependencies on the donor face.
                        # A subtype change can enable an older edit only there.
                        segment = prior_text[offset:]
                        for prior in effects_with_live_type_recipient_scopes(
                            segment, segment, view, donor_context, [],
                            live_layers=live_scope_layers(segment, donor_context, None),
                        ):
                            query = prior.applies
                            if key not in facts:
                                from dataclasses import replace
                                if replace(query, zones=(), owner=None, token=None, commander=None,
                                           tapped=None, exclude_ref=None, controlled_by_nonowner=False,
                                           known_to_actor=None) != query:
                                    continue
                                if query.state_predicate or query.any_of:
                                    continue
                            if query.numeric_characteristic:
                                continue
                            if (_recipient_identity_matches(prior, donor_context)
                                    and _matches(query, view, donor_context)):
                                for op in _recipient_operations(prior, donor_context):
                                    _apply_operation(view, op, donor_context, effect_timestamp=prior.timestamp)
                        subjects[key] = view
            updates = project_text_transfer(subjects, recipient, donor, mode)
            if context.get("visible_text_subjects") is None:
                # A transfer between two other objects can affect our next
                # donor. Keep both sides of an exchange before filtering.
                transferred.update((key, (view, len(prior_text))) for key, view in updates.items())
            current = next((key for key in updates if key.object_id == context.get("object_id")
                            and key.logical_object_id == context.get("logical_object_id")), None)
            if current is None:
                inapplicable.append(effect.effect_id)
                continue
            for name in mode.fields:
                setattr(base, name, getattr(updates[current], name))
            applied.append(effect.effect_id)
            continue
        advance_baseline = False
        if track_temporary_pt:
            expiring = is_expiring_resolution(effect)
            if effect.layer is Layer.POWER_TOUGHNESS:
                if expiring and stat_baseline is None:
                    stat_baseline = (base.power, base.toughness)
                advance_baseline = stat_baseline is not None and not expiring
            elif expiring and (
                effect.layer is not Layer.ABILITY
                or any(operation.op != "add_ability" for operation in effect.operations)
            ):
                # An earlier transformation can change the available static
                # stat abilities as well as the selected scalar operations.
                uncertain_stat_baseline = True
        for operation in _recipient_operations(effect, context):
            if advance_baseline:
                before_stats = (base.power, base.toughness)
            _apply_operation(base, operation, context, effect_timestamp=effect.timestamp)
            if advance_baseline:
                stat_baseline = advance_stat_baseline(stat_baseline, operation, before_stats, (base.power, base.toughness))
        if effect.layer == Layer.COPY:
            # 613.2c includes face-down changes. Never retain a nested
            # snapshot of an overwritten or concealed identity.
            base.copiable_values = {}
            base.copiable_values = base.snapshot()
        applied.append(effect.effect_id)
    if not intrinsic_ready:
        _materialize_intrinsic_mana(base)
    if base_stats is None:
        _apply_operation(base, ContinuousOperation("default_creature_stats"), context)
    temporary_pt = None
    if stat_baseline is not None:
        temporary_pt = (None, None) if uncertain_stat_baseline else (
            base.power - stat_baseline[0] if base.power is not None and stat_baseline[0] is not None else None,
            base.toughness - stat_baseline[1] if base.toughness is not None and stat_baseline[1] is not None else None,
        )
    return ContinuousEvaluation(
        characteristics=_stat_snapshot(
            base.snapshot(_retain_activated_models=_retain_activated_models), present, applied,
        ),
        applied_effects=tuple(applied),
        dependency_cycles=tuple(cycles),
        inapplicable_effects=tuple(inapplicable),
        base_power=base.power if base_stats is None else base_stats[0],
        base_toughness=base.toughness if base_stats is None else base_stats[1],
        temporary_pt=temporary_pt,
    )
